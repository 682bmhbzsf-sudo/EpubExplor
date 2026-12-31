# Rapport de corrections P2 — EPUB Explorer 1.0.0

- **Commit de référence :** `947e46ae9631982138dd725f1f0fba616fb7162a` (branche `main`, arbre propre au départ)
- **Date :** 2026-12-31
- **Périmètre :** les deux anomalies P2, plus un défaut bloquant préexistant découvert en cours de validation (§ B.0). Aucun commit ni push n'a été effectué.

---

## Audit préalable (phase 1)

| Élément | Constat |
|---|---|
| Point d'entrée principal | Interface native **PySide6** : `epub-explorer.desktop` → `run.sh` / `/usr/bin/epub-explorer` → `python -m epub_explorer.main` → `ui/main_window.py`. L'interface **React** (`server.ts` + `src/`) est l'interface web « studio » ; elle appelle la même CLI Python. Les deux interfaces ont été traitées. |
| Surlignage | `EpubReaderService._highlight_term_in_html` est utilisée par `load_chapter_html` (web, QTextBrowser) et `read_archive_resource` (Qt WebEngine `epub://`). |
| Navigation Qt | `QStackedWidget` à 7 pages exclusives ; `_open_chapter_in_reader` changeait systématiquement de page (`nav.setCurrentRow(3)`). |
| Navigation web | `App.tsx` : une section affichée à la fois (`section === 'search' \| 'library' \| 'reader'`) ; `ReaderView` était démonté et remonté à chaque changement de section. |
| Tests initiaux | `tests/test_epub_explorer.py` : **28/28 réussis** (Python 3.13.5 système). |

---

## A. Anomalie 1 — Surlignage insensible aux accents

### Cause identifiée

L'ancienne implémentation (`reader_service.py`) faisait :

```python
escaped_re = re.compile(re.escape(term), re.IGNORECASE)
… escaped_re.sub(lambda m: f"<mark>{m.group(0)}</mark>", segment_html)
```

Cinq défauts en découlaient :

1. **Accents** : la comparaison littérale ne rapproche pas `liberte` de `liberté` (cas principal signalé).
2. **Entités HTML** : la recherche portait sur le HTML brut. `libert&eacute;` ou `libert&#233;` n'étaient jamais trouvés, et une marque pouvait même être insérée **à l'intérieur** d'une entité (`&<mark>eac</mark>ute;`), ce qui cassait le document.
3. **Limites de mots** : `liberte` surlignait aussi le début de `libertés`, et `ete` surlignait l'intérieur de `complètement`.
4. **Plusieurs mots** : toute la requête était traitée comme un seul bloc littéral. `liberté égalité` ne surlignait rien si les deux mots n'étaient pas collés, alors que FTS5 (mode « tous les mots ») trouve le chapitre.
5. **Opérateurs** : `AND`, `OR`, `NOT`, `-mot` et les guillemets n'étaient pas interprétés comme le fait `compile_fts_query`.

### Solution implémentée

La nouvelle fonction est `highlight_query_in_html()`, dans `reader_service.py`. La méthode `_highlight_term_in_html` est conservée et lui délègue, si bien que les appelants sont inchangés.

1. **Découpage du HTML.** Il reprend la même expression `_HIGHLIGHT_TOKEN_RE` qu'avant : balises, `<style>`, `<script>`, `<title>` et commentaires ne sont jamais modifiés. Le texte de `<svg>` et `<math>` est également exclu.
2. **Flux normalisé avec table de correspondance.** Chaque caractère visible est décodé, entités comprises. Il est ensuite replié par **NFD**, suppression des diacritiques combinants, puis passage en minuscules. Il garde l'intervalle exact `(début, fin)` qu'il occupe dans le HTML source. On ne compare donc jamais des positions décalées par la normalisation.
3. **Tokenisation équivalente à `unicode61`.** Les jetons sont les suites `[^\W_]+`. Les termes sont extraits par **`compile_fts_query`**, la fonction déjà utilisée par la recherche : mots, expressions entre guillemets, `-mot` et opérande de `NOT` ignorés, mode booléen détecté si `AND`/`OR`/`NOT` apparaissent en majuscules. Une expression doit correspondre à des jetons consécutifs.
4. **Reprojection sur le texte d'origine.** Les correspondances sont converties en intervalles du HTML source. Les diacritiques combinants qui suivent la fin d'un mot (`e` + U+0301) sont inclus dans la marque. Seules des balises `<mark>` et `</mark>` sont insérées, **toujours à l'intérieur d'un nœud texte**. Une correspondance qui traverse une balise en ligne (`lib<em>er</em>té`) produit plusieurs marques correctement imbriquées.
5. **Normalisation de la requête.** Elle est mise en **NFC** avant découpage, pour qu'une saisie décomposée ne soit pas fragmentée.
6. **Aucune injection possible.** Le texte recherché n'est jamais écrit dans le document. Une marque ne contient que des fragments du HTML d'origine.

**Ligatures (`cœur` / `coeur`) — comportement vérifié et documenté.** SQLite FTS5 `unicode61 remove_diacritics 2` **ne rapproche pas** `œ` et `oe`, ni `ﬁ` et `fi`, ni `ß` et `ss`. Cela a été vérifié directement : la requête `coeur` ne trouve pas `cœur`. Le surlignage applique **exactement la même règle**, pour ne pas surligner ce que la recherche ne peut pas trouver. `cœur` surligne `cœur` (et `Cœur`), `coeur` surligne `coeur`. Le test `test_ligature_behaviour_matches_fts5` compare automatiquement les deux comportements.

**Performances.** Environ 0,3 s pour un chapitre de 1,15 Mo et 24 000 occurrences, quelques millisecondes pour un chapitre courant de 20 à 100 Ko. Les caractères repliés sont mis en cache.

### Fichiers modifiés

| Fichier | Modification |
|---|---|
| `epub_explorer_v1/epub_explorer/reader_service.py` | Ajout de `highlight_query_in_html`, `extract_highlight_phrases` et `_hl_fold_char` ; `_highlight_term_in_html` délègue désormais à la nouvelle fonction ; import `unicodedata`. |
| `epub_explorer_v1/tests/test_highlight_accents.py` | **Nouveau** : 14 tests. |

### Tests ajoutés (`tests/test_highlight_accents.py`)

| Exigence | Test(s) |
|---|---|
| 1. Accentué dans accentué | `test_accented_query_in_accented_text` |
| 2. Non accentué dans accentué (`liberte`, `ete`, `deja`, `garcon`, majuscules) | `test_unaccented_query_in_accented_text` |
| 3. Accentué dans non accentué (`été`→`ete`, `déjà`→`deja`, `liberté`, `garçon`) | `test_accented_query_in_unaccented_text` |
| 4. Plusieurs occurrences (et entités `&eacute;`, `&#233;`, `&#xE9;`) | `test_multiple_occurrences_and_entities` |
| 5. Caractères combinés NFD (texte et requête) | `test_combining_characters` |
| 6. Plusieurs mots, expression exacte, `OR`, `NOT`, `-mot`, expression à travers `<em>` | `test_multiple_words_phrase_and_operators` |
| 7. Limites de mots (`libertés`, `complètement`, `l’été`, `Été-Hiver`, balise bloc) | `test_word_boundaries` |
| 8. Conservation du HTML (structure identique, commentaires, `<style>`, SVG, tableaux) | `test_original_html_preserved` |
| 9. Attributs non modifiés (`title`, `alt`, `href`, `data-*`, `class`) | `test_attributes_untouched` |
| 10. Absence d'injection (`<script>`, `onerror`, `</mark>`, guillemets, vide) | `test_no_html_injection_from_query` |
| Ligatures alignées sur FTS5 | `test_ligature_behaviour_matches_fts5` |
| Extraction des termes | `test_extract_phrases_matches_fts_terms` |
| Gros chapitre | `test_large_chapter_performance` |
| Bout en bout : EPUB fictif, recherche FTS5, puis `load_chapter_html` **et** `read_archive_resource` (Qt `epub://`) | `TestAccentHighlightEndToEnd.test_fts_and_reader_highlight_are_consistent` |

### Résultats

**14/14 réussis.** Les 28 tests existants restent réussis ; aucun n'a été modifié ni désactivé.

### Limites

- Une **expression** (plusieurs mots consécutifs) peut se poursuivre au-delà d'une fin de paragraphe, comme dans FTS5, qui indexe le texte concaténé.
- Les ligatures et `ß` ne sont pas dépliés, comme dans FTS5 (choix délibéré, voir ci-dessus).
- Défaut **préexistant hors périmètre** observé : dans `search_engine.compile_fts_query`, `_SAFE_WORD_RE` fragmente une requête saisie en **NFD**. Côté surlignage, la requête est normalisée en NFC ; le moteur de recherche lui-même n'a pas été modifié.

---

## B. Anomalie 2 — Trois zones simultanées

### B.0 Défaut bloquant préexistant découvert (corrigé, hors périmètre P2)

Au commit de référence, l'interface Qt **ne pouvait pas démarrer** : `SearchView.__init__` (et deux boutons de `SettingsView`) appelaient `create_default_semantic_backend(..., local_only=...)`, alors que le paramètre s'appelle `local_files_only`. Le démarrage échouait avec `TypeError: create_default_semantic_backend() got an unexpected keyword argument 'local_only'`.

- La version installée (`/usr/lib/epub-explorer`, paquet 1.0.0) n'est **pas** concernée : elle ne contient pas ce code.
- Correction minimale : renommage de l'argument sur 3 appels (`ui/search_view.py:44`, `ui/settings_view.py:138` et `:151`). Sans elle, aucune validation de l'interface Qt n'était possible.

### État initial constaté

- **Qt** : 7 pages exclusives dans un `QStackedWidget`. Ouvrir un résultat ou un livre basculait sur la page « Lecteur » et masquait les résultats.
- **Web** : une seule section affichée à la fois. Le lecteur avait des panneaux repliables internes (sommaire, plein écran), mais la bibliothèque et les résultats n'étaient jamais visibles en même temps que lui. Ouvrir un résultat changeait d'écran et remontait le lecteur.

### Architecture retenue

Les trois vues existantes sont **réutilisées telles quelles, en une seule instance chacune**. Il n'y a ni seconde application, ni duplication du moteur, ni changement d'API Python ou HTTP.

**Interface native PySide6**

- `ui/workspace_view.py` (**nouveau**) : `WorkspaceView` place les instances existantes `LibraryView`, `SearchView` et `ReaderWidget` dans un `QSplitter` horizontal. Il ajoute une barre d'outils : Bibliothèque ✓, Résultats ✓, « Maximiser le lecteur », « Réinitialiser la disposition ».
  - Largeurs initiales proportionnelles (24 / 32 / 44 %), sans largeur fixe.
  - Replier une zone la **masque** : son contenu est conservé, l'espace libéré revient au lecteur et la largeur est restaurée à la réouverture.
  - Le lecteur ne se replie pas, mais il peut être maximisé ; la disposition précédente est alors restaurée à l'identique.
- `ui/main_window.py` : la pile contient désormais [Espace de travail, Disques, Favoris, Historique, Paramètres]. Les 7 entrées de navigation sont conservées : « Recherche », « Bibliothèque » et « Lecteur » affichent l'espace de travail et mettent en avant la zone correspondante (rouverte si elle était repliée). Ouvrir un résultat ou un livre **ne change plus d'écran**. Depuis Favoris ou Historique, l'application revient à l'espace de travail. Le plein écran du lecteur maximise la zone lecteur, puis restaure la disposition.
- `ui/reader_widget.py` : `reveal_occurrence(book_id, chapter_id, index)` positionne le lecteur sur la N-ième occurrence avec `findText` de Chromium, qui fonctionne JavaScript désactivé (repli `QTextBrowser.find`). Quand on ouvre un chapitre depuis un résultat, le passage recherché **prime** sur la restauration de la position sauvegardée. Une fois le passage affiché, la position de lecture continue d'être enregistrée normalement.
- `ui/search_view.py` : nouveau signal `occurrence_selected(book, chapter, index)`. « Ouvrir le chapitre » ouvre l'occurrence affichée dans la carte. Naviguer entre les occurrences (← Occ. / Occ. →) déplace aussi le lecteur voisin s'il affiche ce chapitre.
- **Ergonomie en zone étroite** (réutilisation des vues existantes) :
  - `ui/flow_layout.py` (**nouveau**, adapté de l'exemple Qt « Flow Layout ») remplace les rangées `QHBoxLayout` de filtres et de boutons : passage à la ligne quand la place manque, apparence inchangée sinon.
  - Bibliothèque sous 560 px : colonnes secondaires masquées, libellés de boutons abrégés, filtres secondaires derrière un bouton « Filtres ▾ ». Ils restent tous accessibles et sont toujours affichés en zone large.
  - La ligne d'état du lecteur et la synthèse des résultats passent à la ligne. Sans cela, elles imposaient une largeur minimale de 608 px qui élargissait la fenêtre d'elle-même.
  - Correctif d'affichage préexistant : la feuille de style des cartes de résultat, sans sélecteur, s'appliquait aussi aux boutons ; « Ouvrir le chapitre » était blanc sur blanc. Elle est désormais limitée à `#HitCard`.

**Interface web React**

- `src/components/WorkspaceLayout.tsx` (**nouveau**) avec sa logique pure dans `src/lib/workspaceLayout.ts` (**nouveau**) :
  - trois zones montées en permanence ; replier une zone la masque (`display: none`), état et défilement conservés ;
  - séparateurs redimensionnables à la souris (pointer events) **et au clavier** (`role="separator"`, flèches ←/→), minimum de 260 px par zone ;
  - boutons replier / déplier, « Maximiser le lecteur » (avec restauration à l'identique) et « Réinitialiser ».
  - Sous 960 px de largeur utile, une seule zone est affichée à la fois, par onglets, sans perte de contenu. Replier le menu latéral suffit à retrouver les trois zones sur un écran de 1024 px.
- `src/App.tsx` : les sections Recherche, Bibliothèque et Lecteur affichent l'espace de travail. Ouvrir un chapitre ne change pas d'écran, ou bascule sur l'onglet Lecteur en écran étroit. Favoris et Historique ramènent à l'espace de travail.
- `src/components/ReaderView.tsx` :
  - nouvelles props optionnelles `embedded`, `openRequestId` et `initialOccurrence` (rétrocompatibles) ;
  - les trois effets d'ouverture sont remplacés par **un seul effet par demande d'ouverture**. Une fois le lecteur monté en permanence, les anciens effets auraient chargé le chapitre deux fois, parfois l'identifiant de chapitre d'un autre livre, et ignoré un second clic sur le même résultat ;
  - positionnement sur le passage : l'occurrence visée reçoit `id="ee-occ"` et le document est servi par une URL `blob:` suivie de `#ee-occ`. **L'iframe reste `sandbox=""` et la CSP du chapitre est inchangée** ; aucun script n'est ajouté. Sans occurrence visée, le rendu `srcDoc` d'origine est utilisé ;
  - sommaire empilé limité en hauteur en zone étroite ;
  - option « Choisir un livre… » tant qu'aucun livre n'est ouvert.
- `SearchView.tsx` / `LibraryView.tsx` : les points de rupture liés à la fenêtre (`sm:`, `lg:`) deviennent des **requêtes de conteneur** Tailwind v4 (`@md:`, `@4xl:`…), pour que chaque vue s'adapte à la largeur de sa zone. `SearchView` transmet l'index de l'occurrence affichée.
- `package.json` : ajout du script `test:ui-logic` (aucune dépendance ajoutée).

### Description du fonctionnement (scénario de l'exigence)

1. L'utilisateur sélectionne un livre à gauche (double-clic ou « Ouvrir ») : il s'ouvre à droite, sans changement d'écran.
2. Il lance une recherche au centre : les résultats y apparaissent, avec titre, auteur, chapitre, extrait surligné et navigation entre occurrences.
3. Il clique sur « Ouvrir le chapitre » : le lecteur, à droite, affiche le passage (occurrence N encadrée et termes surlignés, accents compris).
4. Il poursuit sa lecture (chapitres suivants, sommaire) : sa position est enregistrée.
5. Il revient aux résultats, restés intacts au centre (requête, liste, occurrence courante), et peut ouvrir un autre résultat.

### Captures d'écran

Prises sur EPUB fictifs et base temporaire. Fichiers dans `docs/assets/p2/` :

| Capture | Contenu |
|---|---|
| `qt_trois_zones_resultat.png` | Qt 1280 × 820 : Bibliothèque, Résultats et Lecteur simultanés, résultat ouvert sur le passage (occurrence active en orange, termes en jaune). |
| `qt_bibliotheque_repliee.png` | Qt : bibliothèque repliée, espace redistribué. |
| `qt_lecteur_maximise.png` | Qt : lecteur maximisé. |
| `web_trois_zones_resultat.jpg` | Web 1440 × 900 : trois zones, résultat ouvert à droite. |
| `web_trois_zones_occurrence.jpg` | Web : chapitre long positionné sur l'occurrence 2/2 (`liberte` trouve `liberté`/`liberte`), résultats conservés au centre. |

### Tests et vérifications

**Tests automatisés Qt** (`tests/test_workspace_ui.py`, hors écran, EPUB fictifs et base temporaire) :

| Exigence | Test(s) |
|---|---|
| 1. Trois zones simultanées, ordre et largeur ; la fenêtre ne s'élargit pas d'elle-même | `test_three_zones_simultaneous` |
| 2. Sélection d'un livre dans la bibliothèque, puis ouverture sur place | `test_select_book_from_library_opens_reader_in_place` |
| 3 & 4. Recherche, résultats et ouverture dans le lecteur (occurrence affichée) | `test_search_and_open_result_in_reader` |
| 5. Contexte conservé (résultats, requête, position de lecture, livre et chapitre lors des replis) | `test_context_preserved_between_results_and_reader` |
| 6. Repli et réouverture de chaque zone, maximisation, réinitialisation, plein écran | `test_fold_unfold_and_maximize`, `test_reader_fullscreen_maximizes_and_restores_layout` |
| 7. Séparateurs et fenêtre redimensionnés (1024 × 700 à 1600 × 900), mode compact | `test_resizable_splitters_and_window`, `test_library_compact_mode_keeps_all_filters_reachable` |
| 8. Non-régression de la navigation latérale (7 entrées, Disques, Paramètres, Historique, Favoris → lecteur) | `test_sidebar_navigation_non_regression` |
| 9. Bibliothèque vide et résultats vides | `TestThreeZoneWorkspaceEmpty.test_empty_library_and_results` (plus les tests 1, 6 et 7 rejoués sur base vide) |

**Résultat : 15 tests exécutés et réussis, 4 ignorés volontairement** (tests qui exigent des livres, rejoués sur base vide). Sans PySide6 (Python système), ces 19 tests sont ignorés proprement.

**Tests automatisés web** (`npm run test:ui-logic`, `src/lib/workspaceLayout.test.ts`) : **6/6 réussis**. Ils couvrent les trois zones par défaut, le repli et la réouverture avec restauration exacte des largeurs, la maximisation, le glissement borné des séparateurs, le redimensionnement de 500 à 2560 px et le marquage de l'occurrence visée.

**Vérification visuelle et fonctionnelle web** (navigateur intégré, serveur lancé depuis une **copie temporaire** du projet sur `127.0.0.1`, mesures relevées dans le DOM) :

- trois zones à 285 / 380 / 523 px (fenêtre de 1440 px) ;
- repli puis réouverture : retour exact à 285 / 380 / 523 ;
- maximisation : lecteur à 1200 px, puis restauration à l'identique ;
- saisie de recherche conservée ;
- glissement de +120 px borné au minimum (405 / 260) ; flèche du clavier : −32 px ; réinitialisation ;
- ouverture depuis la bibliothèque et depuis un résultat ; même résultat rouvert : repositionnement ; navigation dans le sommaire : retour au rendu `srcDoc` ;
- Favoris / Historique → « Reprendre » : retour à l'espace de travail, lecteur ouvert ;
- 1024 px : une zone à la fois, l'ouverture d'un résultat affiche le lecteur, les résultats sont conservés ; menu latéral replié : trois zones (260 / 308 / 396) ;
- résultats vides (« 0 résultat ») ; bibliothèque vide (seconde copie, base vidée) : trois zones et messages vides corrects ;
- console du navigateur sans erreur ;
- API : `/api/stats`, `/api/books`, `/api/search` (dont `mode=exact`) et `/api/reader?highlight=liberte` répondent `200` ; ce dernier renvoie bien les marques `liberté` et `liberte`.

### Limites

- **Web, écran étroit** : sous 960 px de largeur utile (par exemple 1024 px avec le menu latéral déplié), une seule zone est affichée à la fois, par onglets. Trois zones de 260 px minimum n'y tiennent pas lisiblement. Replier le menu latéral rend les trois zones simultanées.
- **Web, position dans l'occurrence** : l'occurrence N est repérée parmi les marques `<mark>` du chapitre rendu, et l'index vient du texte extrait. Si un mot est coupé par une balise en ligne (plusieurs marques pour une seule occurrence), le repère peut être décalé d'une occurrence. Les termes restent tous surlignés.
- **Qt** : `findText` atteint la N-ième occurrence de la forme exacte du mot (`Liberté` ou `liberte`). Si Chromium regroupe différemment des variantes accentuées, la position peut être approximative ; le passage reste surligné.
- **Persistance de la disposition** : les largeurs et les replis sont conservés pendant la session, mais pas enregistrés dans `settings.json`, pour ne modifier aucune configuration existante. C'est une amélioration possible.
- **Vérification visuelle Qt** : effectuée sur rendu hors écran (`QT_QPA_PLATFORM=offscreen`), pas sur un affichage réel.

---

## C. Non-régression

| Suite | Interpréteur | Résultat |
|---|---|---|
| 28 tests existants (`test_epub_explorer.py`) | Python 3.13.5 système **et** venv PySide6 | **28/28 réussis** dans les deux cas, aucun test modifié ni désactivé |
| Nouveaux tests du surlignage (`test_highlight_accents.py`) | les deux | **14/14 réussis** |
| Nouveaux tests de l'interface Qt (`test_workspace_ui.py`) | venv PySide6 (hors écran) | **15 réussis, 4 ignorés volontairement** (base vide) ; 19 ignorés avec le Python système (PySide6 absent) |
| Logique de l'espace de travail web (`npm run test:ui-logic`) | Node 22 + tsx | **6/6 réussis** |
| Total `unittest discover` | système : `Ran 61 … OK (skipped=19)` · venv : `Ran 61 … OK (skipped=4)` | **0 échec, 0 erreur** |
| Compilation TypeScript (`tsc --noEmit`) | — | **0 erreur** |
| Build Vite (`vite build`) | — | **Réussi** (JS 324 Ko, gzip 95 Ko) |
| API HTTP (stats, livres, recherche, lecteur avec surlignage) | serveur de la copie temporaire | **200**, réponses conformes |

**Régressions détectées :** aucune. Les défauts trouvés pendant les travaux (argument `clicked(bool)`, largeur minimale excessive, espace non redistribué, double chargement du lecteur web, mauvais onglet en écran étroit) ont été corrigés avant la validation finale.

**Note d'environnement :** `npm install` échoue avec le `package.json` actuel (conflit `esbuild ^0.25` / `vite 8`, préexistant, sans fichier de verrouillage). L'installation a été faite **dans la copie temporaire** avec `--legacy-peer-deps` ; `package.json` n'a pas été modifié pour cela.

---

## D. Protection des données

Toutes les vérifications ont été faites sur des EPUB fictifs (générateur `sample_epubs_generator.py`, copies temporaires) et des bases SQLite temporaires, avec `HOME` et `XDG_*` redirigés vers un dossier temporaire de session. L'interface web a été lancée depuis une **copie** du projet, jamais depuis le dépôt. Le Python du venv personnel a été utilisé **en lecture seule**, avec autorisation (`python -B`, sans écriture de `.pyc`).

Contrôle final (`find -newermt "2026-12-31 19:00"`) : **0 fichier modifié** dans `~/.local/share/epub-explorer`, `~/.config/epub-explorer` et `/usr/lib/epub-explorer`. `library.db` personnelle datée du 2026-12-28 14:05.

- ✅ Aucune base personnelle modifiée.
- ✅ Aucun EPUB personnel modifié, déplacé ou renommé.
- ✅ Aucune bibliothèque personnelle réindexée.
- ✅ Aucune installation personnelle remplacée ; paquet Debian non reconstruit ni réinstallé.
- ✅ Aucun historique, favori ou position de lecture supprimé.
- ✅ Données d'exemple du dépôt (`data/`) et `releases/` inchangées.
- ✅ Aucun commit, aucun push, aucune publication.

---

## E. Conclusion

| Anomalie | Statut |
|---|---|
| **P2 n°1 — Surlignage insensible aux accents** | **CORRIGÉE ET VALIDÉE** : 14 tests dédiés, bout en bout FTS5 → lecteur (web et Qt `epub://`), structure HTML préservée, aucune injection. |
| **P2 n°2 — Trois zones simultanées** | **CORRIGÉE ET VALIDÉE** dans les deux interfaces : 15 tests Qt hors écran, 6 tests de logique web, vérification visuelle et fonctionnelle web dans un navigateur réel, captures jointes. Réserves dans « Limites » : onglets sous 960 px côté web, repère d'occurrence approximatif dans un cas limite, disposition non persistée. |

### Fichiers modifiés et créés

Modifiés (11) :

- `epub_explorer_v1/epub_explorer/reader_service.py`
- `epub_explorer_v1/epub_explorer/ui/library_view.py`
- `epub_explorer_v1/epub_explorer/ui/main_window.py`
- `epub_explorer_v1/epub_explorer/ui/reader_widget.py`
- `epub_explorer_v1/epub_explorer/ui/search_view.py`
- `epub_explorer_v1/epub_explorer/ui/settings_view.py` (§ B.0)
- `package.json`
- `src/App.tsx`
- `src/components/LibraryView.tsx`
- `src/components/ReaderView.tsx`
- `src/components/SearchView.tsx`

Créés (8, plus 5 captures) :

- `epub_explorer_v1/epub_explorer/ui/workspace_view.py`
- `epub_explorer_v1/epub_explorer/ui/flow_layout.py`
- `epub_explorer_v1/tests/test_highlight_accents.py`
- `epub_explorer_v1/tests/test_workspace_ui.py`
- `src/components/WorkspaceLayout.tsx`
- `src/lib/workspaceLayout.ts`
- `src/lib/workspaceLayout.test.ts`
- `RAPPORT_CORRECTIONS_P2.md`
- `docs/assets/p2/*.png|jpg`

### Commandes de vérification

```bash
cd epub_explorer_v1 && python3 -m unittest discover -s tests -t .
```

```bash
cd epub_explorer_v1 && QT_QPA_PLATFORM=offscreen ~/.local/share/epub-explorer/venv/bin/python -B -m unittest discover -s tests -t .
```

```bash
npm run lint && npm run build && npm run test:ui-logic
```
