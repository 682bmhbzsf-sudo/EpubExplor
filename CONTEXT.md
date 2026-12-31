# CONTEXT — EPUB Explorer

> **Dernière mise à jour :** 2026-12-31 (fin de session)  
> **Version courante :** `1.0.3` — paquet `releases/v1.0.3/epub-explorer_1.0.3_all.deb`, **installé et vérifié** sur le poste Debian 13 de développement  
> **Dernière version publiée sur GitHub :** `v1.0.1` (tag + Release avec `.deb`) — 1.0.2 et 1.0.3 sont sur la branche `release/1.0.2`, **pas encore fusionnées dans `main` ni publiées**  
> **Environnement :** Debian 13 (Trixie), GNOME Shell 48.7 sous **Wayland**, Python 3.13.5, PySide6 6.9.3, SQLite 3.46.1 (FTS5 `unicode61 remove_diacritics 2`), Node v22.24.0  
> **Tests :** **64 réussis, 4 ignorés** (`pytest`, interface hors écran `QT_QPA_PLATFORM=offscreen`)

Ce document est la **mémoire technique exhaustive** du projet : tout ce qui a été conçu, implémenté, corrigé et vérifié, l’état exact du dépôt et de la machine, et **tout** ce qu’il reste à faire. **Ne rien omettre lors des futures mises à jour.** Les copies `CONTEXT.md` (racine) et `epub_explorer_v1/CONTEXT.md` doivent rester identiques.

---

## 0. Pour reprendre demain (checklist rapide)

1. `git switch release/1.0.2 && git pull` — tout le travail 1.0.2 + 1.0.3 + documentation est sur cette branche (poussée).
2. Vérifier dans l’application installée (1.0.3) : logo dans le dock GNOME (après reconnexion si besoin), nouveau design, voix anglaise Lessac (high) par défaut, lecture fluide de l’*Atlas historique du climat*.
3. **Construire la 1.0.4** : le code de la branche contient deux correctifs **postérieurs** au paquet 1.0.3 installé (fréquence audio par voix, Piper trouvé dans `~/.local/bin`) — voir `CHANGELOG.md`, section *Non publié*.
4. Ouvrir la PR `release/1.0.2` → `main`, fusionner, taguer et publier la Release GitHub (voir § 6, priorité 0).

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

### 3.6 Git, GitHub et releases

- Dépôt : `https://github.com/682bmhbzsf-sudo/EpubExplor` (remote `origin`), branche par défaut `main`.
- PR #1 `release/1.0.1` → `main` : fusionnée (`bf41bf6`), branche supprimée ; tag annoté `v1.0.1` ; Release GitHub publiée (`.deb` + `SHA256SUMS`).
- PR #2 `fix/tts-phrases-pdf` → `main` : fusionnée (`f795258`), branche supprimée.
- Branche `release/1.0.2` (poussée) : `8fc2a31` (1.0.2) puis le commit de fin de session (1.0.3 + correctifs + documentation). **Pas de PR ouverte.**
- Pas d’intégration continue : aucune vérification automatique sur GitHub.

---

## 4. État technique de la machine et de l’environnement

- **Poste de développement réel** : Debian 13 (Trixie), GNOME 48.7 / Wayland. (Les sections héritées mentionnant un « sandbox AI Studio » sans dépôt Git sont obsolètes : le dépôt est cloné localement dans `~/claude-workspace/EpubExplor` avec remote GitHub.)
- **Application installée** : paquet `epub-explorer` 1.0.3 (`/usr/lib/epub-explorer`, `/usr/bin/epub-explorer`, `/usr/share/applications/epub-explorer.desktop`, icône hicolor).
- **Venv utilisateur** : `~/.local/share/epub-explorer/venv` (Python 3.13.5, PySide6 6.9.3) — utilisé aussi pour lancer les tests (`QT_QPA_PLATFORM=offscreen …/venv/bin/python -m pytest -q tests`).
- **Données utilisateur** : `~/.local/share/epub-explorer/library.db` (bibliothèque réelle, dont l’*Atlas historique du climat*), `backups/`, `logs/`, `voices/` ; cache `~/.cache/epub-explorer/qss-icons/`.
- **Atelier web** : `node_modules` **absent** dans le clone actuel → `npm install` nécessaire avant `npm run lint`, `npm run test:ui-logic`, `npm run dev`. Les numéros de version de `server.ts`, `src/App.tsx` et `src/components/SettingsView.tsx` ont été modifiés sans vérification `tsc` (changement de chaînes uniquement).
- Paquets système utiles présents : `dpkg-deb`, `aplay`, `wget`, `curl`, `gh` (authentifié).

---

## 5. Procédure de release (telle qu’appliquée pour 1.0.1 → 1.0.3)

1. Passer `__version__` (`epub_explorer/__init__.py`), les deux README, `server.ts` (`/api/release` : dossier, nom de fichier, version), `src/App.tsx` (bouton « Paquet .deb »), `src/components/SettingsView.tsx` à la nouvelle version.
2. Ajouter l’entrée dans `CHANGELOG.md` **et** `epub_explorer_v1/CHANGELOG.md` (identiques), et en tête de `epub_explorer_v1/RELEASE_NOTES.md`.
3. Lancer les tests ; supprimer les `__pycache__` ; construire avec `(umask 022 && bash ./build_deb.sh ../releases/vX.Y.Z)` depuis `epub_explorer_v1/` (le script n’est pas exécutable : `bash` explicite).
4. Vérifier : `dpkg-deb -f … Version`, propriétaires `root/root`, aucun `__pycache__` / `.pyc`, différence de liste de fichiers avec la version précédente, extraction (`dpkg-deb -x`) et tests sur le code extrait, `sha256sum -c SHA256SUMS`.
5. **Ne jamais reconstruire un numéro déjà installé ou publié** : apt refuse de réinstaller une version identique ; incrémenter le numéro.
6. Commit `chore(release): version X.Y.Z …`, push, PR vers `main`, fusion, tag annoté `vX.Y.Z`, Release GitHub avec `.deb` + `SHA256SUMS` (`gh release create vX.Y.Z --verify-tag …`).

---

## 6. Tout ce qu’il reste à faire (feuille de route complète)

### Priorité 0 — Immédiat (prochaine session)
1. **Vérifier la 1.0.3 installée** : logo d’EPUB Explorer dans le dock GNOME et le sélecteur de fenêtres (se reconnecter si l’ancienne association persiste) ; nouveau design sur un vrai affichage (les captures n’ont été faites que hors écran) ; voix Lessac (high) par défaut en anglais ; lecture fluide de l’Atlas avec Piper et surlignage du premier morceau de chaque phrase recollée.
2. **Construire et installer la 1.0.4** avec les correctifs du § 3.5 (fréquence audio par voix, Piper dans `~/.local/bin`) ; tester une voix 16 kHz (`de_DE-kerstin-low`) et une voix 44,1 kHz (`fr_FR-tom-medium`).
3. **Ouvrir la PR `release/1.0.2` → `main`**, la fusionner, taguer `v1.0.2` (sur `8fc2a31`), `v1.0.3` et `v1.0.4`, et publier les Releases GitHub (au minimum la dernière, avec `.deb` + `SHA256SUMS`). Décider s’il faut garder dans le dépôt les `.deb` jamais publiés (`releases/v1.0.2`, `releases/v1.0.3`) : chaque paquet pèse ~340 Ko.
4. `npm install` puis `npm run lint`, `npm run test:ui-logic` et `npm run build` pour revalider l’atelier web.

### Priorité 1 — Lecture à voix haute
5. **Voix multi-locuteurs** (`en_US-libritts-high`, `fr_FR-upmc-medium`, `es_ES-sharvard-medium`…) : lire `num_speakers` / `speaker_id_map` dans le `.onnx.json`, proposer chaque locuteur comme une voix distincte et passer `--speaker` à Piper.
6. **Gestion des voix dans l’application** (Paramètres) : liste des voix installées, ouverture du dossier, suppression, et téléchargement **déclenché explicitement par l’utilisateur** depuis `rhasspy/piper-voices` (jamais automatique, conformément aux principes), avec taille affichée et vérification des deux fichiers.
7. **Langues de la liste** : ajouter les autres langues Piper (portugais, néerlandais, polonais…) ou dériver la liste des voix installées ; sélectionner automatiquement la langue à partir de `dc:language` du livre.
8. Mémoriser la voix et la vitesse choisies par langue dans `settings.json`.
9. Porter le recollage des lignes (§ 3.2) dans `src/lib/sentences.ts` (atelier web).
10. Écouter et affiner les règles de recollage sur d’autres conversions PDF (colonnes multiples, légendes de figures, notes de bas de page intercalées) ; envisager l’ordre de lecture par position (`top` / `left` des blocs pdf2htmlEX) pour les mises en page en colonnes.
11. Lecture de la phrase en cours avec mise en évidence plus précise dans la page (au-delà du premier morceau), sans activer JavaScript.

### Priorité 2 — Interface
12. **Thème sombre de l’interface** (les jetons de `theme.py` sont prêts : dupliquer la palette et la feuille de style, sélecteur Clair / Sombre / Système dans Paramètres, synchronisé avec le thème du lecteur).
13. Remplacer les derniers indicateurs texte (`Filtres ▾` / `Filtres ▴`) par des icônes chevron.
14. Table des matières : éviter la troncature des titres longs en zone étroite (infobulle avec le titre complet, ou retour à la ligne sans élision).
15. Réduire encore la largeur minimale de la fenêtre (1045 px) pour les écrans de 1024 px ; mémoriser largeurs et replis des zones dans `settings.json` (limite P2).
16. Persistance de la case cochée des volumes dans `scanner_view.py`.
17. **Disques et indexation** : vérifier sur la machine réelle que la liste ne montre aucun montage technique (AppImage `fuse`, couches `overlayfs`…) et les filtrer si besoin.
18. Raccourcis clavier : `Ctrl+K` / `Ctrl+F` (recherche), `←` / `→` (chapitres), `F11` (plein écran), `Ctrl++` / `Ctrl+-` (taille), `Espace` (lecture / pause).
19. Harmoniser le design de l’atelier web avec la 1.0.3 (mêmes couleurs, icônes Lucide déjà disponibles côté React).
20. Captures d’écran réelles (affichage GNOME, pas seulement hors écran) du Lecteur, de la Bibliothèque, du Scanner et des Paramètres pour le README.

### Priorité 3 — Validation réelle et robustesse
21. Tester l’application installée sous **X11** (vérifier `StartupWMClass` / `WM_CLASS`), sur KDE et XFCE.
22. Gros EPUB réels (romans, illustrés, EPUB 2 anciens, `cp1252`), montage / démontage à chaud de disques USB (`/media/$USER/...`), repli `QTextBrowser`.
23. **Liens symboliques** : le parcours ignore les symlinks par défaut (`folder_crawler.py`) ; proposer une option documentée dans l’interface.
24. Gestion UI des fichiers absents (re-lier vers un nouveau chemin, supprimer l’entrée orpheline après confirmation).
25. Liste complète des occurrences d’un chapitre dans la carte de résultat.
26. Paramètres complets dans l’UI : emplacement de la base, police / thème par défaut du lecteur, taille de page.
27. Corriger la fragmentation des requêtes saisies en NFD dans `compile_fts_query` (`_SAFE_WORD_RE`, limite P2).
28. Tests de charge et d’EPUB mal formés issus du terrain (`toc.ncx` cassé, images manquantes, encodages variés).

### Priorité 4 — Fonctionnalités éditoriales
29. Recherche par facettes enrichies : plage d’années, éditeur, suggestions d’auteurs.
30. Décodage des polices obfusquées IDPF / Adobe dans `reader_service.py` (jamais de contournement de DRM textuel).
31. Export des favoris et annotations (Markdown, CSV, JSON) ; annotations libres.
32. Recherche sémantique : documentation d’installation du modèle local pas à pas, indicateur de progression de l’indexation vectorielle.

### Priorité 5 — Distribution et qualité
33. `lintian` à 0 erreur : `Maintainer` réel, `changelog.Debian.gz`, page de manuel `man/man1/epub-explorer.1`, `copyright` complet.
34. Signature GPG du `.deb` et de `SHA256SUMS` ; dépôt APT éventuel.
35. **Intégration continue GitHub Actions** : `compileall`, tests Python (hors écran), `tsc --noEmit`, `npm run build`, construction du `.deb`, publication automatique sur GitHub Releases au tag.
36. Rendre `build_deb.sh` exécutable dans le dépôt (`chmod +x`, actuellement non exécutable).
37. Mettre à jour automatiquement le badge du nombre de tests (actuellement écrit à la main : 64).
38. AppImage ou Flatpak (optionnel) pour d’autres distributions.

---

## 7. Conventions de maintien de ce fichier

- Mettre à jour `CONTEXT.md` (racine **et** `epub_explorer_v1/CONTEXT.md`, identiques) et les deux `CHANGELOG.md` (identiques) à chaque jalon ou correction.
- Garder alignés sur le même numéro de version : `epub_explorer/__init__.py`, les deux `README.md`, `RELEASE_NOTES.md`, `server.ts` (`/api/release`), `src/App.tsx`, `src/components/SettingsView.tsx`.
- Les couleurs de l’interface Qt ne se définissent que dans `ui/theme.py` ; les vues utilisent `objectName` et la propriété `role`.
- Les icônes s’ajoutent dans `ui/icons.py` (`_PATHS`, tracés 24×24 au trait).
- Aucun téléchargement automatique (modèles d’IA, voix) : toute récupération réseau est déclenchée explicitement par l’utilisateur.
- Ne jamais publier de secrets, clés API, données personnelles ou livres protégés par droits d’auteur dans le dépôt.
