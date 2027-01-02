# CONTEXT — EPUB Explorer

> **Dernière mise à jour :** 2027-01-02 (publication de la 1.0.6)  
> **Version courante :** `1.0.6` — paquet `releases/v1.0.6/epub-explorer_1.0.6_all.deb` (SHA-256 `8568ff4c9a02306067ed184f1d503c93634a00da709d09f83b70fe29365b8219`), publié sur GitHub (tag `v1.0.6`, Release « latest ») ; **à installer** sur le poste (le 1.0.3 y est encore installé)  
> **Versions publiées :** tags `v1.0.1` → `v1.0.6` ; Releases GitHub `v1.0.1`, `v1.0.4`, `v1.0.5`, `v1.0.6`  
> **Travail en cours :** aucun ; `main` contient tout, aucune branche ouverte. Prochaine étape : feuille de route § 6 à partir de la priorité 1  
> **Environnement :** Debian 13 (Trixie), GNOME Shell 48.7 sous **Wayland**, Python 3.13.5, PySide6 6.9.3, SQLite 3.46.1 (FTS5 `unicode61 remove_diacritics 2`), Node v22.24.0, Piper 1.4.1 (`~/.local/bin/piper`)  
> **Tests :** **95 réussis, 5 ignorés** en local (`pytest`, interface hors écran `QT_QPA_PLATFORM=offscreen`) ; atelier web 12 / 12 ; CI GitHub Actions : 123 cas JUnit, 0 échec, 5 ignorés (le rapport JUnit compte aussi les sous-suites `unittest`)  
> **Note :** la suite `pytest` se termine par une *erreur de segmentation* **après** le rapport (fermeture de Qt WebEngine hors écran) ; elle existait avant la 1.0.5 et n’affecte pas les résultats. La CI juge donc sur le rapport JUnit.

Ce document est la **mémoire technique exhaustive** du projet : tout ce qui a été conçu, implémenté, corrigé et vérifié, l’état exact du dépôt et de la machine, et **tout** ce qu’il reste à faire. **Ne rien omettre lors des futures mises à jour.** Les copies `CONTEXT.md` (racine) et `epub_explorer_v1/CONTEXT.md` doivent rester identiques.

---

## 0. Pour reprendre demain (checklist rapide)

1. `git switch main && git pull`. La 1.0.6 est fusionnée (PR #5 correctif, puis PR de release `release/1.0.6`), taguée `v1.0.6` et publiée ; les branches sont supprimées.
2. **Installer la 1.0.6** (mot de passe sudo nécessaire, à faire par l’utilisateur) : `sudo apt install ./releases/v1.0.6/epub-explorer_1.0.6_all.deb` (le poste a encore la 1.0.3). Vérifier ensuite sur le vrai bureau :
   - le thème sombre (Paramètres › Apparence) ;
   - les raccourcis (`F1`) ;
   - les voix Tom (44,1 kHz) et Kerstin (16 kHz), qui doivent être lues à la bonne vitesse ;
   - la lecture de l’*Atlas historique du climat* dans l’ordre des colonnes, avec la phrase entière surlignée ;
   - l’aimantation de la fenêtre sur une moitié d’écran, qui doit la faire passer directement en barre latérale compacte.
3. Choisir le prochain chantier dans la feuille de route (§ 6, priorité 1 : minutage exact de la phrase surlignée).

---

## 1. Objectif et principes non négociables

- Construire une application desktop locale appelée **EPUB Explorer** pour Debian 13.
- Rechercher dans l’intégralité des fichiers EPUB présents sur les disques durs internes et externes de l’utilisateur.
- **100 % local** : aucun serveur distant, aucun abonnement, aucune télémétrie, aucun envoi de fichiers sur Internet, aucun téléchargement automatique de modèle IA.
- **Respect du système Debian 13** : utilisation obligatoire d’un environnement virtuel Python (`venv`) — aucun `pip install` dans les paquets système.
- **Sécurité par défaut** : traiter les EPUB comme des contenus non fiables (pas de JS actif, pas de réseau externe, pas de path traversal, pas de zip-bomb, pas de contournement DRM).
- **Honnêteté fonctionnelle** : ne jamais simuler de fonctionnalités non implémentées (notamment la recherche sémantique en V1).
- **Conservation des données** : ne jamais supprimer de livres de la base SQLite lorsqu’un volume est déconnecté ou sans confirmation explicite.

---

## 2. Socle 1.0.0 (Prompts 1 à 3) — inventaire d’origine

> Inventaire rédigé lors de la release 1.0.0, conservé tel quel. Les évolutions ultérieures sont décrites en § 3 ; quand les deux diffèrent, **le § 3 fait foi** (par exemple `theme.py`, la barre du lecteur ou le nombre de tests).

### 2.1 Architecture modulaire Python (`/epub_explorer_v1/epub_explorer/`)

| Module | Rôle exact et état |
| :--- | :--- |
| `__init__.py` | Métadonnées du paquet (`__app_name__ = "EPUB Explorer"`, `__version__ = "1.0.0"`). |
| `config.py` | Chemins XDG (`~/.local/share/epub-explorer`, `~/.config/epub-explorer/settings.json`), `AppConfig`, `ConfigManager` atomique (écriture `.tmp` + `replace`), constantes de sécurité (250 Mio max/EPUB, 10 000 entrées ZIP max, 25 Mio max/entrée, 500 Mio décompressé total, ratio max 120×), listes des FS virtuels et dossiers exclus par défaut. |
| `logging_utils.py` | Journalisation locale rotative (`RotatingFileHandler`, 2 Mio × 3 backups) dans `log_dir/epub_explorer.log`. |
| `models.py` | Dataclasses partagées : `VolumeInfo`, `DiscoveredFile`, `TocEntry`, `ChapterData`, `BookMetadata`, `ExtractedBook`, `SearchQuery`, `SearchHit`, `SearchResponse`, `ScanSummary`. |
| `volume_scanner.py` | Détection des volumes montés Linux via `/proc/mounts` (décodage octal `\040`, `\011`, `\012`, `\134`) + métadonnées `lsblk -J` (`LABEL`, `UUID`, `RM`, `HOTPLUG`, `TRAN`). Ignore les FS virtuels (`proc`, `sysfs`, `tmpfs`, `squashfs`, etc.). Calcul stable de `volume_id` (SHA-1 tronqué), détection interne/externe, espace disque libre/total, vérification de disponibilité (`is_volume_available`), fallback dossier personnel. |
| `folder_crawler.py` | Parcours itératif récursif (évite les dépassements de pile), détection `.epub` / `.EPUB`, gestion des accents/espaces/caractères spéciaux, exclusions par chemin exact et par nom de dossier, protection anti-boucles via `(st_dev, st_ino)` et désactivation des symlinks par défaut, capture des `PermissionError` et `OSError` sans arrêt global, `CrawlController` coopératif (`pause`, `resume`, `cancel`, `checkpoint`). |
| `epub_detector.py` | `is_epub_extension`, `compute_sha256` par blocs de 1 Mio, `is_safe_zip_member_path` (refuse absolus, `~`, lettres de lecteur Windows, `\x00`, `..`), `validate_epub_archive` (vérifie non-vide, taille, ZIP valide, présence `META-INF/container.xml`, anti zip-bomb, refus DRM via `META-INF/encryption.xml` en tolérant uniquement l’obfuscation de polices CSS standard). |
| `text_processor.py` | Extraction HTML/XHTML avec `BeautifulSoup` (`lxml` ou `html.parser`) si installé, sinon fallback `_FallbackTextExtractor` stdlib Python. Suppression des balises actives (`script`, `style`, `iframe`, `object`, `embed`, `svg`, etc.), conservation des paragraphes, normalisation accents (`strip_accents`, `normalize_for_match`), décodage encodages (`utf-8`, `utf-8-sig`, `cp1252`, `iso-8859-1`), comptage des mots, `build_highlighted_snippet` (alignement des offsets sans accents + échappement HTML + balises `<mark>` sûres + compte d’occurrences), `sanitize_epub_html_for_reader`. |
| `metadata_extractor.py` | Parse OPF (`META-INF/container.xml` → `rootfile`), compatible EPUB 2 et EPUB 3. Extrait : titre, auteur(s), éditeur, langue, date, ISBN (normalisation 10/13), manifest, spine, TOC (`nav.xhtml` EPUB 3 prioritaire, sinon `toc.ncx` EPUB 2). Complété par `EbookLib` si disponible sur Debian 13. |
| `chapter_extractor.py` | Validation sécurité complète, résolution insensible à la casse/suffixe des chemins ZIP, parcours strict dans l’ordre du *spine*, association des titres TOC puis `h1`/`h2`/`h3`, déduplication de `source_href`, tolérance aux chapitres décoratifs vides, avertissements tracés sans interrompre l’indexation globale. |
| `database.py` | Gestion SQLite (`WAL`, `foreign_keys = ON`, `synchronous = NORMAL`, `temp_store = MEMORY`, timeout 30s), table `schema_migrations` (version 1). Tables créées : `books`, `locations`, `chapters`, `favorites`, `reading_history`, `scan_history`, et table virtuelle FTS5 `chapters_fts` (`tokenize = 'unicode61 remove_diacritics 2'`). Index SQL sur `title`, `authors`, `language`, `status`, `book_id`, `volume_id`, `last_opened`. Opérations transactionnelles, sauvegarde en ligne (`conn.backup`), `PRAGMA integrity_check`, `rebuild_fts_index`, `mark_volume_disconnected`, `mark_missing_locations_in_root`, statistiques globales. |
| `search_engine.py` | `compile_fts_query` transformant de manière sûre la saisie utilisateur en expression FTS5 valide (modes `all`, `exact`, `any`, `boolean` avec `AND`/`OR`/`NOT` et préfixe `-mot`). Empêche un `NOT` en tête non supporté par FTS5. Recherche classée par `bm25(...)` pondéré (`book_title=2.0`, `chapter_title=1.8`, `book_authors=1.5`, `extracted_text=1.0`). Filtres `book_id`, `author`, `title`, `language`, pagination, temps de réponse en ms, extraits surlignés. |
| `semantic_search.py` | Interface abstraite `SemanticSearchBackend` (`is_available`, `status_description`, `index_chapter`, `search`), exception `SemanticSearchUnavailableError`, dataclass `SemanticResult`, implémentation honnête `DisabledSemanticSearchBackend` documentant la préparation future (`sentence-transformers` + index vectoriel local, aucun téléchargement). |
| `indexer.py` | Orchestrateur `LibraryIndexer` gérant le cycle incrémental complet : nouveau → `indexed`, inchangé (optimisation `size` + `mtime` évitant le recalcul SHA-256) → `unchanged`, modifié → `updated`, déplacé (ancien emplacement absent sur disque → mise à jour en place de `locations` sans violer la contrainte `UNIQUE`) → `moved`, doublon (contenu SHA-256 identique avec autre fichier encore présent) → `duplicate`, absent → `missing` sans suppression de la base. Réindexation individuelle (`reindex_book`). |
| `workers.py` | Workers `QThread` PySide6 (`ScanWorker` avec `pause`/`resume`/`cancel`, `RebuildIndexWorker`) évitant tout blocage de l’interface graphique. |
| `reader_service.py` | Service indépendant de rendu de chapitre : sanitisation HTML, inlining sécurisé des CSS locaux (retrait `@import` et URLs externes), embarquement des images locales en `data:` URI (limite 5 Mio/image), neutralisation des URLs distantes/`file://`/`javascript:`, surbrillance optionnelle dans les nœuds texte uniquement, génération d’un document HTML avec `<meta http-equiv="Content-Security-Policy">` stricte et 3 thèmes (`paper`, `sepia`, `dark`). |
| `cli.py` | Interface CLI JSON autonome (`python3 -m epub_explorer.cli`) exposant toutes les commandes : `volumes`, `stats`, `semantic-status`, `integrity`, `rebuild-fts`, `scan-history`, `favorites`, `history`, `languages`, `scan`, `index-file`, `search`, `books`, `book`, `reindex-book`, `remove-book`, `read-chapter`, `add-favorite`, `remove-favorite`, `save-position`, `backup`. |
| `main.py` | Point d’entrée desktop PySide6 chargeant `ConfigManager`, le logging, la feuille de style et `MainWindow`. *(1.0.3 : `configure_application()` — identité de bureau, logo, thème ; voir § 3.4.)* |
| `tts_engine.py` | Moteur de synthèse vocale hors ligne : découpage en phrases, découverte et classement des voix (Piper, Speech Dispatcher, eSpeak NG), lecteur `LocalTTSPlayer` (thread, pause/reprise, rappel par phrase). *(Ligne ajoutée en 1.0.3 : le module existait depuis 1.0.0 mais manquait à cet inventaire.)* |

### 2.2 Interface graphique PySide6 (`/epub_explorer_v1/epub_explorer/ui/`)

- `theme.py` : feuille de style sobre claire/haute lisibilité (`#F6F7F8`, `#FFFFFF`, accent `#1F4E5F`).
- `main_window.py` : fenêtre principale redimensionnable (1280×820) avec barre latérale et `QStackedWidget` reliant les 7 vues et signaux croisés + mode plein écran lecteur.
- `search_view.py` : barre de recherche, 4 modes, filtres livre/auteur/titre/langue, cartes de résultats riches (titre, auteur, chapitre, extrait `<mark>`, occurrences, chemin), copier, favoris, ouvrir chapitre, pagination.
- `library_view.py` : tableau triable/filtrable, ouverture lecteur, réindexation individuelle, suppression avec confirmation.
- `scanner_view.py` : liste cochable des volumes détectés, scan de dossier personnalisé, barre de progression, boutons Lancer / Pause-Reprendre / Arrêter.
- `reader_widget.py` : lecteur **Qt WebEngine** sandboxé (`JavascriptEnabled=False`, `LocalContentCanAccessRemoteUrls=False`, `LocalContentCanAccessFileUrls=False`, `PluginsEnabled=False`, navigation filtrée par `_SandboxedEpubPage`), **fallback automatique `QTextBrowser`**, table des matières, précédent/suivant, taille police, thème, recherche dans le livre, ajout favori, plein écran, sauvegarde de position.
- `favorites_view.py` : liste des passages sauvegardés, saut direct au chapitre, suppression.
- `history_view.py` : livres récemment consultés avec position et reprise directe.
- `settings_view.py` : chemin base SQLite, contrôle intégrité, sauvegarde `.db`, reconstruction FTS5, gestion des dossiers exclus persistée en JSON, statut honnête du module sémantique.

### 2.3 Bug critique détecté et corrigé pendant les tests

- **Bug corrigé (`indexer.py`)** : lors du déplacement d’un fichier EPUB, `register_location` insérait la nouvelle ligne avant de tenter un `UPDATE` sur l’ancienne ligne absente, provoquant une `sqlite3.IntegrityError: UNIQUE constraint failed: locations.file_path`.  
  **Correction** : recherche préalable d’un emplacement manquant (`missing_old`) pour le même `book_id` et `UPDATE` direct en place dans une transaction avant tout `INSERT`.

### 2.4 Tests automatisés (`/epub_explorer_v1/tests/test_epub_explorer.py` + `sample_epubs_generator.py`)

- Générateur de 4 EPUB 2/3 originaux libres de droits avec illustrations SVG embarquées, CSS, chapitres multiples, espaces et accents dans les chemins :
  1. *Carnets d’architecture méridionale* (Claire Delacroix, FR, EPUB 3)
  2. *Mémoire des océans et courants* (Henri Moreau & Nadia Benali, FR, EPUB 3)
  3. *Systèmes locaux et bases durables* (Laurent Girard, FR, EPUB 2)
  4. *Notes on Alpine Typography* (Thomas Weber, EN, EPUB 3)
- **14 suites `unittest` exécutées et validées (0 erreur)** :
  1. Détection `.epub`/`.EPUB` et chemins avec espaces/accents.
  2. Métadonnées complètes, TOC et ordre du *spine*.
  3. EPUB corrompu, attaque *path traversal* (`../../etc/passwd`) et fichier DRM (l’indexation continue malgré l’erreur, erreur persistée dans `scan_errors`).
  4. Détection des doublons sans duplication du contenu indexé.
  5. Cycle incrémental complet (nouveau, inchangé, déplacé, modifié, absent sans suppression).
  6. Recherche exacte, insensible aux accents/casse, opérateurs booléens `AND`/`OR`/`NOT`, assainissement requête malformée et extraits `<mark>`.
  7. Persistance de la position de lecture et des favoris.
  8. Volumes déconnectés et préservation des données de la bibliothèque.
  9. Sanitisation du lecteur, intégrité SQLite, sauvegarde en ligne et refus explicite du module sémantique désactivé.
  10. Fidélité lecteur : CSS attribut inversé, `@import`, `url()`, SVG `<image>`, fixed-layout, développement balises auto-fermées, texte inline (`H2O`, `XIVe siècle`), flux `epub://`.
  11. TTS hors ligne : découpage de phrases françaises, tri qualité des voix, commandes `shell=False` sûres (`--`), extraction sans coupures InDesign (`glaciaires`).
  12. Scans partiels, dossiers inaccessibles (`PermissionError`), racine inaccessible (`failed`), reprise après erreur et troncature > 500 erreurs.
  13. Échappement SQLite `LIKE` (`%` / `_` / `\`) dans `mark_missing_locations_in_root()`.
  14. Sauvegarde pré-migration automatique v1 → v2, rejet d’une sauvegarde corrompue et restauration vérifiée `restore_from()`.

### 2.5 Scripts, empaquetage Debian 13 et release `1.0.0`

- `requirements.txt` (`PySide6`, `PySide6-Addons`, `EbookLib`, `beautifulsoup4`, `lxml`, `pytest`).
- `install.sh` (vérifie SQLite FTS5 `remove_diacritics=2`, crée `.venv/`, installe `requirements.txt`, installe `.desktop`).
- `run.sh`, `backup.sh` (sauvegarde WAL-safe + `PRAGMA integrity_check`), `epub-explorer.desktop`, `epub-explorer.svg`.
- `build_deb.sh` : générateur reproductible du paquet **`releases/v1.0.0/epub-explorer_1.0.0_all.deb`** (`Architecture: all`, propriétaires `root:root`, dépendances Debian 13 compatibles `libasound2t64 | libasound2`, commandes installées : `epub-explorer`, `epub-explorer-setup`, `epub-explorer-cli`, `epub-explorer-backup`, icône SVG hicolor, doc complète dans `/usr/share/doc/epub-explorer/`, `postinst` sans appel réseau, `prerm` préservant les données utilisateur).
- `SHA256SUMS` généré et vérifié (`sha256sum -c`).
- Paquet `.deb` **extrait et retesté** en répertoire isolé (`9/9 unittest OK`).
- `CHANGELOG.md` et `RELEASE_NOTES.md` rédigés.

### 2.6 Identité visuelle et documentation

- Logo officiel **EPUB Explorer** généré (`docs/assets/logo.png`, `epub_explorer_v1/assets/logo.png`, format 512×512) et icône vectorielle assortie (`epub_explorer_v1/epub-explorer.svg`).
- Capture vectorielle fidèle de l’interface en français (`docs/assets/screenshot-search.svg`, `epub_explorer_v1/assets/screenshot-search.svg`). *(Remarque : la tentative de génération IA d’une capture d’écran comportait du texte déformé ; elle a été écartée au profit d’un rendu vectoriel net et fidèle aux vrais livres de test.)*
- `README.md` complet (racine et `epub_explorer_v1/`) avec logo, badges/icônes Markdown, capture, procédures d’installation (`.deb` + sources `venv`), CLI, sécurité, tests, sauvegarde, mise à jour, désinstallation et architecture.

### 2.7 Atelier web interactif (React + Express + SQLite FTS5)

- `server.ts` : serveur Express utilisant `execFile` (aucune interpolation shell) pour exécuter `epub_explorer.cli` sur `data/library.db` peuplée par `sample_epubs_generator.py`.
- Endpoints : `/api/stats`, `/api/search`, `/api/books`, `/api/books/:id`, `/api/books/:id/reindex`, `DELETE /api/books/:id`, `/api/upload-epub` (import réel d’un `.epub`), `/api/reader/:bookId`, `/api/reading-position`, `/api/volumes`, `/api/scan`, `/api/favorites`, `/api/history`, `/api/maintenance/integrity`, `/api/maintenance/rebuild-fts`, `/api/download/backup`, `/api/project/files`, `/api/project/file`, `/api/download/project`, `/api/release`, `/api/download/deb`, `/api/download/checksums`, `/api/tests/run`.
- Interface React (`src/App.tsx` + 7 vues dans `src/components/`) : rendu JSX sûr des balises `<mark>` (pas de `dangerouslySetInnerHTML`), lecteur EPUB dans `<iframe sandbox="" />` avec CSP stricte, téléchargement direct du `.deb` et des sources, explorateur du code source Python, exécuteur de tests `unittest`.

---

## 3. Évolutions depuis la 1.0.0 (sessions du 31/12/2026)

### 3.1 Version 1.0.1 — Corrections P2 *(publiée : tag `v1.0.1`, Release GitHub « EPUB Explorer 1.0.1 — Corrections P2 »)*

Détail complet : [`RAPPORT_CORRECTIONS_P2.md`](RAPPORT_CORRECTIONS_P2.md).

- **Surlignage du lecteur insensible aux accents** (`reader_service.py`) : `liberte` surligne `liberté` et inversement ; entités HTML (`&eacute;`, `&#233;`) et caractères combinés NFD pris en compte ; limites de mots respectées ; requêtes multi-mots, expressions, `AND` / `OR` / `NOT` / `-mot` interprétées comme FTS5 (`compile_fts_query`). Balisage, attributs, `<style>`, `<script>`, commentaires et SVG jamais modifiés. Ligatures (`œ` / `oe`) et `ß` volontairement non dépliés, comme FTS5.
- **Espace de travail à trois zones simultanées** : Bibliothèque | Résultats | Lecteur dans l’interface PySide6 (`ui/workspace_view.py`) et dans l’interface web (`src/components/WorkspaceLayout.tsx`, logique pure `src/lib/workspaceLayout.ts`). Séparateurs redimensionnables, repli / réouverture sans perte de contenu, maximisation temporaire du lecteur, réinitialisation. Ouvrir un livre ou un résultat ne change plus d’écran ; le lecteur se positionne sur l’occurrence choisie. Les trois vues sont réutilisées en une seule instance chacune.
- **Défaut bloquant découvert et corrigé** : l’interface Qt ne démarrait plus (`local_only=` au lieu de `local_files_only=` dans `create_default_semantic_backend`, 3 appels dans `search_view.py` et `settings_view.py`).
- **Cartes de résultats Qt** : bouton « Ouvrir le chapitre » à nouveau lisible (le style de carte s’appliquait aux boutons).
- Barres de filtres et d’actions en disposition fluide (`ui/flow_layout.py`) ; mode compact de la bibliothèque en zone étroite.
- `build_deb.sh` : `${VERSION}` utilisé pour le fichier `copyright` et le message `postinst` (au lieu de `1.0.0` en dur).
- Tests : `tests/test_highlight_accents.py` (14), `tests/test_workspace_ui.py` (14 tests d’interface hors écran), `npm run test:ui-logic` (6 tests de logique web).
- Paquet : `releases/v1.0.1/epub-explorer_1.0.1_all.deb`, SHA-256 `e09bdad29ce705353781eb083fb7dba1db7c9317bc5f769f804e1357c6cf18ba`. `releases/v1.0.0/` conservé.
- Limites connues (rapport P2) : sous 960 px utiles, le web affiche une zone à la fois (onglets) ; repérage de la N-ième occurrence approximatif si un mot est coupé par une balise en ligne ; la disposition des zones n’est pas enregistrée dans `settings.json` ; `_SAFE_WORD_RE` de `compile_fts_query` fragmente une requête saisie en NFD (moteur non modifié).

### 3.2 Version 1.0.2 — Lecture vocale fluide *(paquet construit et installé ; PR #2 fusionnée dans `main` ; release non publiée)*

- **Problème** : sur les EPUB convertis depuis un PDF (pdf2htmlEX, ex. *Atlas historique du climat*), chaque ligne visuelle est un `<div>` positionné ; `split_sentences` prenait chaque ligne pour un paragraphe et Piper marquait une pause à chaque fin de ligne (« Ensuite, » / « l’existence de vastes calottes… »).
- **Correctif** (`tts_engine.py`) : `_merge_line_fragments()` + `_join_fragment()` recollent les fragments d’une même phrase avant le découpage :
  - ligne suivante commençant par une minuscule ou une ponctuation (`: ; , . ) »`…) ;
  - ligne finissant par une virgule, un tiret, un trait d’union, une apostrophe ou un mot-outil (`_FR_LINKING_WORDS` : « sur », « de », « vers »…, et quelques mots anglais) ;
  - nombre suivi d’un mot en minuscule (« Vers » / « 34 millions d’années ») ;
  - exposants détachés : `XIV` + `e` → `XIVe`, `40` + `es` → `40es` ;
  - restent séparés : titres, numéros de section (`2.2.3`), libellés de carte écrits lettre par lettre (`V e n t`).
- Caractères invisibles supprimés (`\ufeff`, `\u200b`, `\u00ad`…), glyphes de la zone d’usage privé (`\ue000`–`\uf8ff`) et espaces fines remplacés par une espace.
- `Sentence.anchor` / `Sentence.highlight_text` : le surlignage dans la page (`findText` de Qt WebEngine) cherche le premier morceau visible d’une phrase recollée, la recherche ne traversant pas plusieurs blocs.
- Vérification : chapitres de l’Atlas (phrases entières) et échantillon de recollages sur des livres « normaux » de la bibliothèque réelle (règles resserrées après les premiers essais : titres, numéros de section et guillemets ouvrants ne sont plus recollés ; cas discutables restants : pointillés de table des matières, index).
- Tests : `tests/test_tts_line_fragments.py` (5).
- Paquet : `releases/v1.0.2/epub-explorer_1.0.2_all.deb`, SHA-256 `f7cf820e9b6edf35b323aac9cb72b93e070335fc1d212aaa636b701f70f99626` (commit `8fc2a31`). **Jamais tagué ni publié** sur GitHub.
- Non fait : l’atelier web garde son propre découpeur (`src/lib/sentences.ts`), non modifié ; écoute réelle avec Piper non vérifiée par l’assistant (seulement la liste de suivi).

### 3.3 Voix Piper installées sur le poste (hors dépôt)

- Piper `piper-tts` 1.4.1 installé dans `~/.local/bin/piper` (installation `pip --user` ; la documentation recommande désormais `pipx install piper-tts`).
- `~/.local/share/LibreLector/voices/` : `fr_FR-siwis-medium`.
- `~/.local/share/epub-explorer/voices/` : `en_US-lessac-high`, `en_US-ryan-high`, `en_GB-alba-medium` (téléchargées le 31/12/2026 depuis `rhasspy/piper-voices`).
- Détection vérifiée avec le code installé : 4 voix Piper (`Siwis`, `Alba`, `Lessac`, `Ryan`).

### 3.4 Version 1.0.3 — Nouvelle interface *(paquet construit et installé ; sur la branche `release/1.0.2`, non fusionné, non publié)*

- **Logo de Python dans le dock** (cause : sous Wayland, GNOME rattache la fenêtre au lanceur par son `app_id` ; la fenêtre s’annonçait « python3 ») :
  - `main.py` : `configure_application()` → `setDesktopFileName("epub-explorer")`, `setWindowIcon(app_icon())`, `RESOURCE_NAME=epub-explorer` (instance `WM_CLASS` sous X11) ;
  - `StartupWMClass=epub-explorer` dans l’entrée `.desktop` du paquet (`build_deb.sh`) et dans `epub-explorer.desktop` (sources), qui gagne aussi `Icon=__APP_DIR__/epub-explorer.svg` (absente auparavant) ;
  - logo embarqué dans le paquet Python : `epub_explorer/ui/assets/epub-explorer.svg` (copie de `epub-explorer.svg`).
- **Design** :
  - `ui/theme.py` réécrit : jetons (couleurs, rayon 8 px, hauteur de contrôle 32 px, accent `#1F5C70`), style **Fusion**, `QPalette`, feuille de style complète (champs, listes déroulantes avec chevrons SVG, compteurs, cases à cocher, listes, tableaux, cartes `#Card` / `#HitCard`, `QGroupBox` à titre intérieur, barres de défilement fines, séparateurs, infobulles) ; seuls les conteneurs de premier niveau peignent le fond ; rôles de libellés `role="h1|h2|muted|caption|accent|danger|empty"` ;
  - `ui/icons.py` (nouveau) : ~30 icônes vectorielles au trait (style Lucide) teintées à la volée, états désactivé / actif / sélectionné, variante `icon_with_gap()` (marge icône-texte), `app_icon()` (thème système puis fichier embarqué), flèches de la feuille de style écrites dans `~/.cache/epub-explorer/qss-icons/` ;
  - `ui/widgets.py` (nouveau) : `tool_button()`, `set_button_icon()`, `tool_group()` (pastille de contrôles), `tool_separator()` ;
  - barre latérale : logo, sous-titre « Bibliothèque locale », icônes de navigation, version en pied ;
  - barre de l’espace de travail : icônes, actions à droite ;
  - **lecteur** : titre + favori + plein écran sur une ligne ; groupes *navigation* + *recherche dans le livre* · *mise en page + thème* · *taille + zoom* · *lecture audio (⏮ Lire ⏹ ⏭ · Suivi)* · *langue + voix + ↻ + vitesse* ; boutons à icônes avec infobulles ; listes déroulantes rétrécissables (largeurs minimales explicites) ; langue en largeur fixe 108 px ;
  - pagination Bibliothèque / Recherche en groupes à chevrons ; navigation d’occurrences des cartes en groupe ; icônes sur Rechercher, Ouvrir, Copier, Favoris ;
  - styles codés en dur supprimés de toutes les vues (seule exception : couleur du texte de la barre de progression du scanner, calculée selon l’avancement).
- **Largeur minimale** : les premiers groupes imposaient 1266 px à la fenêtre (4 tests d’interface en échec) ; après scission et listes rétrécissables : **1045 px** (926 px en 1.0.1 ; limite du test : 1060 px).
- **Voix par défaut** : `_piper_tier_rank()` — à qualité égale, `high` > `medium` > `low` > `x_low` (`pick_best_voice`). En anglais : Lessac (high) au lieu d’Alba (medium).
- Tests : `tests/test_app_identity.py` (2 ; le test des fichiers d’empaquetage est ignoré dans le paquet installé), classement des voix par niveau dans `test_epub_explorer.py`.
- Paquet : `releases/v1.0.3/epub-explorer_1.0.3_all.deb`, SHA-256 `39ba70510bf3c5f12a0930ab907bb8bbe94dffefe5897740420675210bd227b1` ; installé par l’utilisateur (`1.0.2 → 1.0.3`) ; capture hors écran : `docs/assets/screenshot-qt-workspace.png`.

### 3.5 Après le paquet 1.0.3 *(dans le code de la branche, pas encore dans un paquet)*

- **Fréquence audio par voix** : `piper_sample_rate()` lit `audio.sample_rate` dans le `.onnx.json` du modèle ; `find_audio_player(sample_rate)` passe cette fréquence à `aplay` / `pw-cat` / `pacat` (auparavant 22 050 Hz forcés : `fr_FR-tom-medium` à 44 100 Hz aurait été lu au ralenti, `de_DE-kerstin-low` et `de_DE-ramona-low` à 16 000 Hz en accéléré).
- **Piper trouvé dans `~/.local/bin`** même si ce dossier manque au `PATH` (application lancée depuis le menu du bureau, installation `pipx`).
- **Documentation** : section complète « 🔊 Voix » dans les deux README (installation de Piper par `pipx`, fonction `piper_voice`, voix recommandées en français, anglais, allemand, espagnol et italien avec qualité, fréquence et taille relevées sur le dépôt `rhasspy/piper-voices`, utilisation, limites, dépannage) ; README modernisés (icônes, admonitions GitHub, tableaux, capture Qt) ; ce CONTEXT ; CHANGELOG.
- Les 18 adresses de voix ont été vérifiées (réponse HTTP valide), ainsi que la fréquence et le nombre de locuteurs des 14 voix recommandées.

### 3.6 Version 1.0.4 — Voix à la bonne vitesse *(publiée : PR #3 `release/1.0.2` → `main` fusionnée `f5ced59`, tags `v1.0.2` `8fc2a31`, `v1.0.3` `bf2c541`, `v1.0.4` `f5ced59`, Release GitHub avec `.deb` + `SHA256SUMS`)*

- Contenu du § 3.5 mis en paquet (fréquence audio par voix, Piper dans `~/.local/bin`). Vérifié par synthèse réelle : Tom 44 100 Hz → 4,35 s (8,71 s avec l’ancien 22 050 Hz), Kerstin 16 000 Hz → 4,61 s (3,34 s avant).
- Atelier web : `npm install` échouait (`esbuild ^0.25` contre Vite 8 qui exige `^0.27 || ^0.28`) → `esbuild ^0.28`, `package-lock.json` versionné (commit `877d494`).

### 3.7 Version 1.0.5 — Thème sombre et voix à la carte *(branche `release/1.0.5`, PR vers `main`, tag `v1.0.5`, Release GitHub)*

**Lecture à voix haute**
- `tts_engine.py` : `PiperModelInfo` / `piper_model_info()` (fréquence, `num_speakers`, `speaker_id_map`, langue) ; une voix par locuteur (`piper:<modèle>#<id>`, libellé « Upmc · Jessica », `MAX_LISTED_SPEAKERS = 12`) ; `--speaker N` transmis à Piper.
- Nouveau `voice_catalog.py` : 16 voix recommandées (FR, EN, DE, ES, IT), voix installées (supprimables seulement dans `~/.local/share/epub-explorer/voices`), téléchargement **sur clic** : HTTPS, domaines `huggingface.co` / `hf.co` (redirections CDN comprises) uniquement, `.onnx.json` validé avant le modèle, fichiers `.part` puis `os.replace`, annulation, nettoyage.
- Paramètres › *Voix de lecture* : état de Piper, tableau (langue, qualité, fréquence, taille), suppression vers la corbeille (`QFile.moveToTrash`), dossier, actualisation, téléchargement avec progression, option « langue d’après le livre ».
- `config.py` : `tts_voice_by_lang`, `tts_speed_by_lang`, `tts_auto_language`, `ui_theme`, `workspace_state` (assainis au chargement).
- Nouveau `pdf_layout.py` : pour les pages pdf2htmlEX, lecture des classes `x*` / `y*` / `fs*` / `m*` du CSS, découpage XY (bandes séparées de plus de 2,6 × la taille du corps), colonnes regroupées par abscisse, exposants rattachés ; titres conservés, légendes / notes / fragments de figures écartés. *Atlas* (192 pages) : 10 876 → 4 863 phrases. Limites : ~10 pages perdent des mots (nuages de mots), ligatures en police privée (« e ectue »), « […] » coupe les phrases.
- Surlignage de la **phrase entière** : `TTS_HIGHLIGHT_JS` exécuté dans le monde isolé `ApplicationWorld` (le JavaScript du livre reste désactivé), API *CSS Custom Highlight* ; `text_skeleton()` / `locate_sentence()` pour le repli `QTextBrowser`. Le minutage de la phrase reste estimé (`estimate_sentence_duration_s`).
- `src/lib/sentences.ts` : recollage des lignes PDF porté côté web (`mergeLineFragments`, `joinFragment`, `anchor`).

**Interface**
- `ui/theme.py` : jetons `LIGHT` / `DARK`, `token()`, `apply_theme(app, "system" | "light" | "dark")`, `resolve_mode()` ; `widgets.refresh_icons()` recolore les boutons (propriétés `ee_icon`, `ee_icon_primary`) ; chevrons de feuille de style générés par thème.
- Paramètres › *Apparence* (Clair / Sombre / Système, suivi de `colorSchemeChanged`) et bouton *Raccourcis clavier…*.
- Raccourcis (`main_window.py`, `SHORTCUTS`) : `Ctrl+K`, `Ctrl+F`, `Alt+←/→`, `F11`, `Ctrl+`/`Ctrl−`, `Ctrl+1/2/3`, `Ctrl+,`, `F1` ; les touches seules (`←`, `→`, `Espace`, `Échap`) passent par `keyPressEvent` et ne s’appliquent que si le widget qui a le focus ne les a pas consommées. *Un filtre d’événements Python sur toute l’application faisait planter Qt : à ne pas réintroduire.*
- Barre latérale compacte sous 1180 px (largeur minimale 1045 → 888 px), aussi au démarrage sur petit écran ; `WorkspaceView.layout_state()` / `restore_layout_state()` enregistrés à la fermeture.
- Bouton *Filtres* à icône, titres de table des matières sans élision, fond de la vue web vide aux couleurs du thème.
- Atelier web : mêmes couleurs que la version de bureau (`#1F5C70`, `#184A5B`, `#F3F4F6`, `#101828`), police Inter en tête.

**Robustesse et fonctions**
- `ui/missing_files_dialog.py` : livres `missing`, relocalisation vérifiée par SHA-256 (`DatabaseManager.relink_book`), retrait confirmé.
- Filtres éditeur et année (`list_publishers`, `list_publication_years`, `publisher_filter`, `year_from` / `year_to`), tri par date de publication.
- `export.py` : favoris en Markdown, CSV (formules neutralisées) ou JSON (bouton *Exporter…* des Favoris). Il n’y a pas d’annotations libres : les passages favoris en tiennent lieu.
- Option « Suivre les liens symboliques » (Paramètres › *Scan des dossiers*).
- `compile_fts_query` normalise la requête en NFC.
- `font_obfuscation.py` : polices IDPF (SHA-1 de l’identifiant unique, 1040 octets) et Adobe (UUID, 1024 octets) désobscurcies à la lecture ; autres algorithmes (DRM) ignorés.

**Distribution**
- `build_deb.sh` exécutable ; page de manuel `docs/epub-explorer.1` (+ renvois `.so`), `changelog.gz`, copyright DEP-5 complet, `Homepage`, droits normalisés, lanceurs `#!/bin/bash`.
- `.github/workflows/ci.yml` : compilation, ruff, pytest offscreen (jugé sur le rapport JUnit), construction du `.deb`, lintian informatif ; web : `npm ci`, lint, tests, build.
- Captures README refaites sur le vrai bureau (Wayland) à partir de la bibliothèque fictive des tests : `docs/assets/screenshot-qt-workspace.png` (clair) et `screenshot-qt-workspace-dark.png` (sombre). La capture hors écran ne rend pas Qt WebEngine (zone blanche).

### 3.8 Git, GitHub et releases

- Dépôt : `https://github.com/682bmhbzsf-sudo/EpubExplor` (remote `origin`), branche par défaut `main`.
- PR #1 `release/1.0.1` → `main` : fusionnée (`bf41bf6`), branche supprimée ; tag annoté `v1.0.1` ; Release GitHub publiée (`.deb` + `SHA256SUMS`).
- PR #2 `fix/tts-phrases-pdf` → `main` : fusionnée (`f795258`), branche supprimée.
- Branche `release/1.0.2` (poussée) : `8fc2a31` (1.0.2) puis le commit de fin de session (1.0.3 + correctifs + documentation). **Pas de PR ouverte.**
- PR #3 `release/1.0.2` → `main` fusionnée (`f5ced59`) ; tags `v1.0.2`, `v1.0.3`, `v1.0.4` ; Release `v1.0.4`.
- Branche `release/1.0.5` créée depuis `main` : 1.0.5, puis PR vers `main`, tag `v1.0.5` et Release.
- PR #4 `release/1.0.5` → `main` fusionnée (`726ecc7`) ; tag `v1.0.5` ; Release `v1.0.5` (« latest »).
- Intégration continue GitHub Actions depuis la 1.0.5 (`.github/workflows/ci.yml`) ; premiers passages en échec, voir § 3.9.
- PR #5 `fix/compact-resize` → `main` : fusionnée (`e0566fe`), branche supprimée (commits `63a3191`, `2639c3a`, `7b8477c`).
- Branche `release/1.0.6` : version 1.0.6, lintian bloquant, fichiers pnpm ignorés ; PR vers `main` fusionnée, tag `v1.0.6`, Release GitHub avec `.deb` + `SHA256SUMS`.
- Conventions Git : commits de fusion (pas de rebase ni de force-push), messages de commit en français au format *Conventional Commits* (`fix(ui): …`, `build(deb): …`, `chore(release): …`), terminés par la ligne `Co-Authored-By` de l’assistant ; descriptions de PR terminées par la mention « Generated with Claude Code ».

### 3.9 Après la 1.0.5 — Premier passage de la CI et PR #5 *(fusionnée dans `main`, publiée en 1.0.6)*

**Diagnostic de la CI**
- Les premiers passages de la CI (sur `release/1.0.5`, la PR #4 et `main`) ont **tous échoué** dans la tâche *Application de bureau* ; la tâche *Atelier web* passait.
- Test en échec : `test_resizable_splitters_and_window` (`tests/test_workspace_ui.py`) — après `resize(1024, 700)`, la fenêtre mesurait **1066 px** (limite du test : 1060).
- **Cause réelle (un vrai défaut de la 1.0.5, pas un problème de CI)** : sur un écran large, la fenêtre démarre avec la barre latérale complète (224 px). La largeur minimale qu’elle imposait (~1045 px en local, 1066 sur la CI avec d’autres polices) empêchait Qt d’appliquer un redimensionnement direct à 1024 px. `resizeEvent` ne se déclenchait donc jamais sous le seuil de 1180 px et la barre ne passait pas en mode compact. Au redimensionnement à la souris, la fenêtre passe par des largeurs intermédiaires et le problème n’apparaît pas ; il se voit lors d’une aimantation sur une moitié d’écran ou d’une mosaïque.
- Localement, le test passait parce que l’écran virtuel `offscreen` (800 px) faisait démarrer l’application déjà en mode compact ; reproduit en forçant la barre complète : 1045 px.

**Correctif (commit `63a3191`, `ui/main_window.py`, `MainWindow.__init__`)**
```python
self._sidebar_compact = False
self._set_sidebar_compact(True)
self.centralWidget().setMinimumWidth(self.centralWidget().minimumSizeHint().width())
self._set_sidebar_compact(False)
```
La largeur minimale de la fenêtre est désormais celle du mode compact (~888 px). Le vérificateur de petit écran existant s’applique ensuite. Vérifié : 1045 → 1024 px, barre compacte.
- Test renforcé : `self.win._set_sidebar_compact(False)` avant `resize(1024, 700)`, puis assertions `width() <= 1024` et `_sidebar_compact`. Il échoue sans le correctif (2 échecs : classes avec et sans livre) et passe avec.

**Avertissements lintian (commit `2639c3a`, `build_deb.sh`)** — la 1.0.5 avait 0 erreur et 3 avertissements :
- `wrong-name-for-changelog-of-native-package` → `usr/share/doc/epub-explorer/changelog.gz` (au lieu de `changelog.Debian.gz`) ;
- `maintainer-script-empty prerm` → script `prerm` supprimé (il ne faisait rien ; les données utilisateur ne sont de toute façon jamais touchées) ;
- `extended-description-line-too-long` → description longue reformatée à 80 colonnes au plus.

**Résultats**
- CI `53188676309` (correctif seul) : succès ; CI `53188930991` (sur `2639c3a`) : succès des deux tâches, 123 cas, 0 échec, 5 ignorés, **aucune ligne E: ni W: de lintian**.
- Tests locaux : 95 réussis, 5 ignorés. Construction locale vérifiée : `changelog.gz` présent, pas de `prerm`.
- CHANGELOG : section `## [Non publié]` (Corrigé + Paquet) ; l’entrée 1.0.5 n’a pas été modifiée (elle décrit le paquet publié).
- README : badge de la CI, section « Intégration continue », mention du défaut de la 1.0.5.

### 3.10 Version 1.0.6 — Fenêtre aimantée et paquet propre *(publiée : tag `v1.0.6`, Release GitHub)*

- Contenu du § 3.9 mis en paquet : largeur minimale de la barre compacte, paquet sans avertissement lintian (`changelog.gz`, plus de `prerm`, description à 80 colonnes).
- CI : lintian désormais **bloquant** (`lintian --no-tag-display-limit --fail-on error,warning`, l’ancien `|| true` est retiré).
- `.gitignore` : `pnpm-lock.yaml` et `pnpm-workspace.yaml` (restes d’un essai `pnpm`, laissés sur le disque mais ignorés ; le projet utilise `npm`).
- Versions passées à 1.0.6 : `__init__.py`, `server.ts`, `src/App.tsx`, `src/components/SettingsView.tsx`, deux README (badge, commandes d’installation), `RELEASE_NOTES.md`, deux CHANGELOG (la section « Non publié » devient `[1.0.6] — 2027-01-02`).
- Vérifications : 95 réussis / 5 ignorés dans le dépôt ; code extrait du `.deb` : 94 réussis / 6 ignorés (le test des fichiers d’empaquetage est ignoré hors dépôt) ; propriétaires `root/root`, aucun `__pycache__` / `.pyc` ; seule différence de liste de fichiers avec la 1.0.5 : `changelog.Debian.gz` → `changelog.gz` ; `sha256sum -c` réussi ; atelier web : lint, 12 / 12, build.
- Paquet : `releases/v1.0.6/epub-explorer_1.0.6_all.deb`, SHA-256 `8568ff4c9a02306067ed184f1d503c93634a00da709d09f83b70fe29365b8219`.

---

## 4. État technique de la machine et de l’environnement

- **Poste de développement réel** : Debian 13 (Trixie), GNOME 48.7 / Wayland. (Les sections héritées mentionnant un « sandbox AI Studio » sans dépôt Git sont obsolètes : le dépôt est cloné localement dans `~/claude-workspace/EpubExplor` avec remote GitHub.)
- **Application installée** : paquet `epub-explorer` 1.0.3 (1.0.4, 1.0.5 et 1.0.6 construits mais pas encore installés : `sudo` demande le mot de passe de l’utilisateur, qui doit lancer la commande lui-même) (`/usr/lib/epub-explorer`, `/usr/bin/epub-explorer`, `/usr/share/applications/epub-explorer.desktop`, icône hicolor).
- **Venv utilisateur** : `~/.local/share/epub-explorer/venv` (Python 3.13.5, PySide6 6.9.3) — utilisé aussi pour lancer les tests (`QT_QPA_PLATFORM=offscreen …/venv/bin/python -m pytest -q tests`).
- **Données utilisateur** : `~/.local/share/epub-explorer/library.db` (bibliothèque réelle, dont l’*Atlas historique du climat*), `backups/`, `logs/`, `voices/` ; cache `~/.cache/epub-explorer/qss-icons/`.
- **Atelier web** : `node_modules` installé par `npm install` (lint, tests et build vérifiés en 1.0.5). Un ancien `node_modules` incomplet créé par `pnpm` a été déplacé hors du dépôt.
- **Voix Piper** : `fr_FR-siwis-medium` (partagée avec LibreLector), `fr_FR-tom-medium`, `de_DE-kerstin-low`, `en_GB-alba-medium`, `en_US-lessac-high`… dans `~/.local/share/epub-explorer/voices`.
- `lintian` **absent** du poste (installation impossible sans sudo) : il tourne dans la CI (lire ses lignes `E:` / `W:` dans le journal de l’étape *lintian* ; depuis la 1.0.6 l’étape fait échouer la CI sur toute erreur ou tout avertissement).
- `ruff` : `~/.local/bin/ruff`. Captures d’écran réelles : lancer l’application avec `QT_QPA_PLATFORM=wayland` (la capture `offscreen` rend la zone WebEngine blanche).
- Paquets système utiles présents : `dpkg-deb`, `aplay`, `wget`, `curl`, `gh` (authentifié).

---

## 5. Procédure de release (telle qu’appliquée pour 1.0.1 → 1.0.6)

1. Passer `__version__` (`epub_explorer/__init__.py`), les deux README, `server.ts` (`/api/release` : dossier, nom de fichier, version), `src/App.tsx` (bouton « Paquet .deb »), `src/components/SettingsView.tsx` à la nouvelle version.
2. Ajouter l’entrée dans `CHANGELOG.md` **et** `epub_explorer_v1/CHANGELOG.md` (identiques), et en tête de `epub_explorer_v1/RELEASE_NOTES.md`.
3. Lancer les tests ; supprimer les `__pycache__` ; construire avec `(umask 022 && ./build_deb.sh ../releases/vX.Y.Z)` depuis `epub_explorer_v1/`.
4. Vérifier : `dpkg-deb -f … Version`, propriétaires `root/root`, aucun `__pycache__` / `.pyc`, différence de liste de fichiers avec la version précédente, extraction (`dpkg-deb -x`) et tests sur le code extrait, `sha256sum -c SHA256SUMS`.
5. **Ne jamais reconstruire un numéro déjà installé ou publié** : apt refuse de réinstaller une version identique ; incrémenter le numéro.
6. Commit `chore(release): version X.Y.Z …`, push, PR vers `main`, **attendre la CI verte** (`gh pr checks <n>` ; lintian sans ligne `E:` / `W:`), fusion, tag annoté `vX.Y.Z`, Release GitHub avec `.deb` + `SHA256SUMS` (`gh release create vX.Y.Z --verify-tag …`).
7. Mettre à jour le badge du nombre de tests des deux README, le CONTEXT et la checklist § 0.

---

## 6. Tout ce qu’il reste à faire (feuille de route complète)

> Les points 1 à 38 de la feuille de route de la 1.0.4 ont été traités en 1.0.5, sauf ceux repris ci-dessous.

### Priorité 0 — Immédiat
1. ~~Fusionner la PR #5 et publier la 1.0.6~~ : fait (§ 3.9, § 3.10).
2. Installer la 1.0.6 et la vérifier sur le vrai bureau (voir § 0), notamment le thème sombre (le thème du lecteur *Papier* reste clair : choisir *Sombre* dans la barre du lecteur) et la barre latérale compacte avec une fenêtre aimantée sur une moitié d’écran (1024 px ou moins).
- *CI* : ~~lintian bloquant~~ fait en 1.0.6. Reste à corriger l’erreur de segmentation de fin de `pytest` (fermeture de Qt WebEngine hors écran) pour pouvoir juger la CI sur le code de sortie plutôt que sur le rapport JUnit.

### Priorité 1 — Lecture à voix haute
3. Minutage exact de la phrase surlignée (aujourd’hui estimé d’après la longueur) : lire la durée réelle du WAV produit par Piper.
4. Pages issues d’un PDF : ligatures dessinées par une police privée (ff, fi, fl → caractère PUA ou espace), « […] » qui coupe une phrase, nuages de mots écartés.
5. Autres langues Piper dans le catalogue (portugais, néerlandais, polonais…) ; modèles de plus de 12 locuteurs (`libritts`) : choisir les locuteurs affichés.
6. Thème du lecteur synchronisé avec le thème de l’interface (option).

### Priorité 2 — Interface
7. Persistance de la case cochée des volumes dans `scanner_view.py`.
8. **Disques et indexation** : vérifier sur la machine réelle qu’aucun montage technique (`fuse`, `overlayfs`…) n’apparaît.
9. Paramètres complets dans l’UI : emplacement de la base, police et thème par défaut du lecteur, taille de page.
10. Liste complète des occurrences d’un chapitre dans la carte de résultat.
11. Captures supplémentaires pour le README (Bibliothèque, Scanner, Paramètres, thème sombre du lecteur).

### Priorité 3 — Validation réelle (à faire sur d’autres machines)
12. Sous **X11** (`StartupWMClass` / `WM_CLASS`), KDE et XFCE : thème Système, raccourcis, icônes.
13. Gros EPUB réels (illustrés, EPUB 2 anciens, `cp1252`), EPUB mal formés (`toc.ncx` cassé, images manquantes), polices obscurcies réelles.
14. Branchement / débranchement à chaud de disques USB (`/media/$USER/...`) pendant un scan ; relocalisation d’un livre déplacé vers un autre disque.

### Priorité 4 — Fonctionnalités
15. Annotations libres (note attachée à un passage) et leur export.
16. Suggestions d’auteurs dans la recherche.
17. Recherche sémantique : installation pas à pas du modèle local, progression de l’indexation vectorielle.

### Priorité 5 — Distribution
18. `Maintainer` réel dans `build_deb.sh` (aujourd’hui `release@local.invalid`, à remplacer par l’adresse que le mainteneur choisit de publier) et fichier `LICENSE` à la racine (le paquet déclare Apache-2.0 mais le dépôt n’a pas de fichier de licence).
19. Signature GPG du `.deb` et de `SHA256SUMS` (nécessite la clé du mainteneur) ; dépôt APT éventuel.
20. Publication automatique sur GitHub Releases au tag, depuis la CI.
21. Badge du nombre de tests mis à jour automatiquement (écrit à la main : 95).
22. AppImage ou Flatpak (optionnel) : WebEngine et Piper rendent l’empaquetage lourd ; à évaluer.

---

## 7. Conventions de maintien de ce fichier

- Mettre à jour `CONTEXT.md` (racine **et** `epub_explorer_v1/CONTEXT.md`, identiques) et les deux `CHANGELOG.md` (identiques) à chaque jalon ou correction.
- Garder alignés sur le même numéro de version : `epub_explorer/__init__.py`, les deux `README.md`, `RELEASE_NOTES.md`, `server.ts` (`/api/release`), `src/App.tsx`, `src/components/SettingsView.tsx`.
- Les couleurs de l’interface Qt ne se définissent que dans `ui/theme.py` (jetons `LIGHT` et `DARK`, lus par `token()` au moment de l’usage) ; les vues utilisent `objectName` et la propriété `role`, et posent leurs icônes avec `set_button_icon` pour qu’elles suivent le thème.
- Les icônes s’ajoutent dans `ui/icons.py` (`_PATHS`, tracés 24×24 au trait).
- Aucun téléchargement automatique (modèles d’IA, voix) : toute récupération réseau est déclenchée explicitement par l’utilisateur.
- Ne jamais publier de secrets, clés API, données personnelles ou livres protégés par droits d’auteur dans le dépôt.
