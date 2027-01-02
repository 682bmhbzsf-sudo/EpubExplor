# Journal des modifications — EPUB Explorer

Toutes les modifications notables de ce projet sont documentées dans ce fichier.  
Le format suit les principes de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et du [Gestionnaire sémantique de version](https://semver.org/lang/fr/).

## [1.0.6] — 2027-01-02 (Fenêtre aimantée et paquet propre)

Paquet `releases/v1.0.6/epub-explorer_1.0.6_all.deb`. Mise à jour de la 1.0.5 sans migration de base.

### Corrigé
- **Fenêtre bloquée à ~1045 px** sur un grand écran lors d'un redimensionnement direct à 1024 px (aimantation, mosaïque de fenêtres) : la largeur minimale est désormais celle de la barre latérale compacte. Défaut relevé par le premier passage de la CI.

### Paquet
- Avertissements lintian corrigés (0 erreur déjà en 1.0.5) : journal `changelog.gz` (nom attendu pour un paquet natif), script `prerm` vide supprimé, description limitée à 80 colonnes.

### Tests
- `test_resizable_splitters_and_window` part désormais de la barre latérale complète, comme sur un grand écran : il échoue sans le correctif de largeur minimale et passe avec (95 réussis, 5 ignorés).

### Documentation
- README : badge et section « Intégration continue » (tâches bureau et web, rapport JUnit), mention du défaut de redimensionnement de la 1.0.5.
- CONTEXT : diagnostic du premier passage de la CI, PR #5, checklist de reprise et feuille de route mises à jour.

### Intégration continue
- Premier passage de GitHub Actions analysé : les deux tâches (bureau et web) passent, lintian ne signale plus ni erreur ni avertissement.
- lintian est désormais **bloquant** dans la CI (`--fail-on error,warning`).
- `pnpm-lock.yaml` et `pnpm-workspace.yaml` ignorés par Git (le projet utilise `npm`).

## [1.0.5] — 2027-01-01 (Thème sombre et voix à la carte)

Paquet `releases/v1.0.5/epub-explorer_1.0.5_all.deb`.

### Ajouté
- **Voix multi-locuteurs** : chaque locuteur d'un modèle Piper (`num_speakers`, `speaker_id_map`) devient une voix à part (« Upmc · Jessica »), lue avec `--speaker N` (12 locuteurs au plus par modèle).
- **Gestion des voix dans les Paramètres** : liste des voix installées (langue, qualité, fréquence, taille), suppression vers la corbeille, ouverture du dossier, et téléchargement **uniquement sur clic** de 16 voix recommandées (FR, EN, DE, ES, IT) depuis le dépôt public `rhasspy/piper-voices` (HTTPS, domaines `huggingface.co` / `hf.co` seulement, fichier `.part` puis renommage, annulation possible).
- **Langue de lecture d'après le livre** (option), **voix et vitesse mémorisées par langue**.
- **Thème sombre** : choix Clair / Sombre / Système dans Paramètres › Apparence, appliqué sans redémarrer ; en mode Système, suit le bureau (Qt ≥ 6.5).
- **Raccourcis clavier** : Ctrl+K, Ctrl+F, ← / → et Alt+← / Alt+→, Espace, Échap, F11, Ctrl+ / Ctrl−, Ctrl+1 / 2 / 3, Ctrl+, et F1 (liste des raccourcis). Les touches seules restent au champ de saisie qui a le focus.
- **Disposition mémorisée** : largeurs et zones repliées de l'espace de travail retrouvées au démarrage.
- **Fichiers introuvables** (Bibliothèque) : relocaliser un livre déplacé ou renommé (vérification SHA-256) ou le retirer de la base.
- **Filtres Éditeur et Année de publication** (décennies puis années) et tri par date de publication.
- **Export des passages favoris** en Markdown, CSV (formules de tableur neutralisées) ou JSON.
- **Option « Suivre les liens symboliques »** dans Paramètres › Scan des dossiers.
- **Polices obscurcies** (IDPF EPUB 3 et Adobe) désobscurcies à la lecture, d'après `META-INF/encryption.xml` ; les ressources protégées par un vrai DRM ne sont pas touchées.

### Modifié
- **Livres issus d'un PDF (pdf2htmlEX)** : texte remis dans l'ordre de lecture d'après la mise en page (bandes horizontales, colonnes, exposants recollés) ; légendes, notes et fragments de figures écartés. Sur un atlas de 192 pages : 10 876 → 4 863 phrases, colonnes lues dans l'ordre.
- **Surlignage de la phrase entière** dans le lecteur (API CSS Custom Highlight, script isolé du livre : le JavaScript des EPUB reste désactivé), y compris à cheval sur plusieurs blocs.
- **Fenêtre plus étroite** : sous 1180 px, la barre latérale ne garde que ses icônes ; largeur minimale 1045 → 888 px.
- Bouton **Filtres** à icône ; **titres longs de la table des matières** affichés en entier.
- **Atelier web** : mêmes couleurs que l'application de bureau (accent `#1F5C70`) ; recollage des lignes PDF porté dans `src/lib/sentences.ts` ; `esbuild ^0.28` (aligné sur Vite 8, `npm install` échouait).

### Corrigé
- **Recherche** : un accent saisi en NFD (e + accent combinant) ne coupe plus le mot en deux.

### Paquet et outillage
- Page de manuel `epub-explorer(1)`, `changelog.Debian.gz`, copyright DEP-5 complet, champ `Homepage`, droits normalisés, lanceurs en `#!/bin/bash`, `build_deb.sh` exécutable.
- **Intégration continue GitHub Actions** : compilation, ruff, pytest offscreen, construction du `.deb` et lintian ; atelier web : lint, tests, build.

### Tests
- `test_voices.py`, `test_pdf_layout.py`, `test_robustness.py` ; thème, disposition et raccourcis dans `test_workspace_ui.py`. **95 réussis, 5 ignorés** ; atelier web 12 / 12.

## [1.0.4] — 2027-01-01 (Voix à la bonne vitesse)

Paquet `releases/v1.0.4/epub-explorer_1.0.4_all.deb`.

### Corrigé
- **Fréquence audio des voix Piper** (`tts_engine.py`) : chaque modèle est lu à sa propre fréquence (`audio.sample_rate` de son `.onnx.json`), transmise à `aplay`, `pw-cat` ou `pacat`. Auparavant 22 050 Hz étaient imposés : `fr_FR-tom-medium` (44 100 Hz) passait au ralenti, `de_DE-kerstin-low` et `de_DE-ramona-low` (16 000 Hz) en accéléré.
- **Piper introuvable depuis le menu du bureau** : `~/.local/bin` (installation `pipx` ou `pip --user`) est aussi exploré quand il manque au `PATH` de la session.

### Documentation
- **Section « 🔊 Voix » complète dans les deux README** : installation de Piper avec `pipx`, fonction `piper_voice` de téléchargement, voix recommandées en **français, anglais, allemand, espagnol et italien** (qualité, fréquence, taille), utilisation dans le lecteur, voix multi-locuteurs non prises en charge, licences et dépannage audio.
- README modernisés : icônes de sections, admonitions GitHub, badges à jour (64 tests, voix Piper), tableau des suites de tests, capture réelle de l'interface Qt 1.0.3 (`docs/assets/screenshot-qt-workspace.png`), arborescence mise à jour.
- `CONTEXT.md` réécrit : historique complet 1.0.0 → 1.0.3, état du dépôt, de GitHub et de la machine, procédure de release et feuille de route exhaustive.

### Tests
- `find_piper_binary` trouve Piper dans `~/.local/bin` hors du `PATH` ; fréquences 16 000 Hz (lue dans le `.onnx.json`) et 22 050 Hz (repli) transmises au lecteur audio. **64 réussis, 4 ignorés.**

## [1.0.3] — 2026-12-31 (Nouvelle interface)

### Modifié
- **Interface PySide6 modernisée** : style Fusion, palette et feuille de style centralisées (`ui/theme.py`), contrôles de hauteur uniforme aux coins arrondis, vrais chevrons dans les listes déroulantes et compteurs, barres de défilement fines, cartes blanches pour les résultats et les réglages.
- **Icônes vectorielles** (`ui/icons.py`) dans la barre latérale, les boutons et la pagination, à la place des caractères ⏮ ■ ↻ − +.
- **Barre du lecteur en groupes** (navigation et recherche · mise en page et thème · taille et zoom · lecture audio · voix et vitesse), qui passent à la ligne d'un bloc en zone étroite (`ui/widgets.py`).
- **Barre latérale** avec logo, sous-titre et version.
- **Voix par défaut** : à qualité égale, un modèle Piper `high` est préféré à `medium`, puis `low` et `x_low`.

### Corrigé
- **Logo de Python dans le dock** au lieu de celui d'EPUB Explorer : la fenêtre déclare son identifiant de bureau (`setDesktopFileName`, Wayland) et son icône ; `StartupWMClass=epub-explorer` ajouté aux entrées `.desktop` (X11) ; ligne `Icon=` ajoutée au lanceur d'installation depuis les sources.

### Tests
- `tests/test_app_identity.py` (identité de bureau et icône) ; classement des voix par niveau de modèle.

## [1.0.2] — 2026-12-31 (Lecture vocale fluide)

### Corrigé
- **Lecture vocale hachée sur les EPUB issus d'un PDF** (`tts_engine.py`) : les conversions PDF (pdf2htmlEX) placent chaque ligne visuelle dans son propre bloc, et chaque ligne était lue comme une phrase. Les lignes d'une même phrase sont désormais recollées avant le découpage (ligne suivante en minuscule ou commençant par une ponctuation, ligne finissant par une virgule, un trait d'union ou un mot-outil comme « sur », « de », « vers »). Exposants détachés recollés (`XIVe`, `40es`) ; titres, numéros de section et libellés de carte lettre par lettre laissés à part.
- Caractères invisibles (`\ufeff`, `\u200b`…) et glyphes de police privés qui masquaient des fins de phrase.
- Surlignage dans la page d'une phrase recollée : recherche de son premier morceau visible (`Sentence.highlight_text`).

### Tests
- 5 tests de découpage (`tests/test_tts_line_fragments.py`).

## [1.0.1] — 2026-12-31 (Corrections P2)

### Corrigé
- **Surlignage du lecteur insensible aux accents** (`reader_service.py`) : `liberte` surligne `liberté` (et inversement), entités HTML (`&eacute;`, `&#233;`) et caractères combinés NFD pris en compte, limites de mots respectées, plusieurs mots / expressions / `AND`·`OR`·`NOT`·`-mot` interprétés comme par FTS5 (`compile_fts_query`). Balisage, attributs, `<style>`, `<script>`, commentaires et SVG jamais modifiés ; aucune injection depuis la requête. Ligatures (`œ`/`oe`) non dépliées, comme FTS5.
- **Démarrage de l'interface PySide6** : `SearchView` et `SettingsView` passaient `local_only=` au lieu de `local_files_only=` à `create_default_semantic_backend` (`TypeError` à l'ouverture).
- **Cartes de résultats Qt** : le bouton « Ouvrir le chapitre » n'était plus lisible (style de carte appliqué aux boutons).

### Modifié
- **Espace de travail à trois zones simultanées** (Bibliothèque | Résultats | Lecteur) dans l'interface PySide6 (`ui/workspace_view.py`) et l'interface web (`WorkspaceLayout.tsx`) : séparateurs redimensionnables, repli / réouverture de la bibliothèque et des résultats sans perte de contenu, maximisation temporaire du lecteur, réinitialisation. Ouvrir un livre ou un résultat ne change plus d'écran ; le lecteur se positionne sur l'occurrence sélectionnée.
- Barres de filtres et d'actions en disposition fluide (`ui/flow_layout.py`) et mode compact de la bibliothèque en zone étroite.

### Tests
- 14 tests de surlignage (`tests/test_highlight_accents.py`), 19 tests d'interface hors écran (`tests/test_workspace_ui.py`, ignorés sans PySide6), 6 tests de logique web (`npm run test:ui-logic`). Les 28 tests 1.0.0 sont inchangés et réussis. Détail : `RAPPORT_CORRECTIONS_P2.md`.

## [1.0.0] — 2026-12-28 (Première release V1)

### Ajouté
- **Détection des volumes Linux** (`volume_scanner.py`) : identification des volumes internes et externes via `/proc/mounts` et `lsblk -J`, gestion des volumes déconnectés sans suppression des données.
- **Parcours récursif résilient** (`folder_crawler.py`) : détection `.epub`/`.EPUB`, chemins avec espaces et accents, exclusions configurables, protection anti-boucles sur les liens symboliques, gestion des erreurs de permissions, contrôleur `CrawlController` (pause / reprise / annulation).
- **Sécurité & détection EPUB** (`epub_detector.py`) : calcul SHA-256 par blocs, validation anti zip-bomb, anti *path traversal*, détection et refus des DRM.
- **Extraction EPUB 2 & 3** (`metadata_extractor.py`, `chapter_extractor.py`, `text_processor.py`) : métadonnées complètes (titre, auteur(s), éditeur, langue, date, ISBN), table des matières NAV/NCX, chapitres ordonnés selon le *spine*, support EbookLib/BeautifulSoup avec repli stdlib Python.
- **Base de données SQLite persistante** (`database.py`) : mode WAL, migrations de schéma, tables `books`, `locations`, `chapters`, `favorites`, `reading_history`, `scan_history`, `schema_migrations`, et table virtuelle FTS5 `chapters_fts` (`unicode61 remove_diacritics 2`).
- **Indexation incrémentale** (`indexer.py`) : gestion des livres nouveaux, inchangés, modifiés, déplacés, doublons et absents sans suppression automatique.
- **Moteur de recherche plein texte** (`search_engine.py`) : modes *Tous les mots*, *Expression exacte*, *Au moins un mot*, *Booléen (`AND`/`OR`/`NOT`)*, insensibilité à la casse et aux accents, classement BM25, filtres auteur/titre/langue/livre, pagination, extraits surlignés.
- **Lecteur EPUB intégré sécurisé** (`reader_service.py`, `ui/reader_widget.py`) : Qt WebEngine avec JavaScript désactivé, CSP stricte, réseau bloqué, images locales embarquées en `data:` URI, repli automatique vers `QTextBrowser`, table des matières, thèmes, taille de police, plein écran et position de lecture persistée.
- **Interface desktop PySide6** (`ui/`) : 7 rubriques complètes (*Recherche*, *Bibliothèque*, *Disques et indexation*, *Lecteur*, *Favoris*, *Historique*, *Paramètres*) + workers `QThread` non bloquants (`workers.py`).
- **Interface CLI JSON** (`cli.py`) et **interface abstraite de recherche sémantique** (`semantic_search.py`, désactivée en V1 sans téléchargement de modèle).
- **Tests automatisés** (`tests/test_epub_explorer.py`, `sample_epubs_generator.py`) : 9 suites `unittest` couvrant les 14 cas obligatoires (9/9 réussies).
- **Empaquetage Debian 13** (`build_deb.sh`, `releases/v1.0.0/epub-explorer_1.0.0_all.deb`, `SHA256SUMS`) avec commandes `epub-explorer`, `epub-explorer-setup`, `epub-explorer-cli` et `epub-explorer-backup`, plus `RELEASE_NOTES.md`.
- **Atelier web interactif** (Express + React + Tailwind v4) connecté au moteur Python/SQLite FTS5 réel avec import `.epub`, lecteur sandboxé `<iframe sandbox="">`, téléchargement du `.deb`/sources/sauvegarde, explorateur de code et exécuteur `unittest`.
- **Identité visuelle et documentation** :
  - Logo officiel `assets/logo.png` (512×512) et icône vectorielle `epub-explorer.svg`.
  - Capture d’écran vectorielle de l’interface (`assets/screenshot-search.svg`).
  - `README.md` complet (racine et paquet) avec badges, icônes, capture, procédures d’installation `.deb` et `venv`.
  - `CONTEXT.md` exhaustif détaillant tout l’existant et la feuille de route complète des étapes suivantes.

### Corrigé
- **Déplacement de fichier dans `indexer.py`** : mise à jour directe en place d’un ancien emplacement manquant avant toute insertion, évitant l’erreur `sqlite3.IntegrityError: UNIQUE constraint failed: locations.file_path`.
- **Erreurs d’indexation cliquables (`models.py`, `folder_crawler.py`, `indexer.py`, `database.py`, `cli.py`, `ui/scanner_view.py`, `ScannerView.tsx`)** : persistance des erreurs détaillées dans la nouvelle table SQLite `scan_errors` (migration v2), lien cliquable sur le compteur d’erreurs et bouton **Voir les erreurs** ouvrant `ScanErrorsDialog` (ouvrir le dossier, ouvrir le fichier, copier le chemin, copier le rapport).
- **Contraste de la barre de progression (`ui/scanner_view.py`)** : texte automatiquement blanc sur fond sombre à partir de 55 % pour une meilleure lisibilité du `100%`.
- **Refonte du lecteur EPUB (`reader_service.py`, `text_processor.py`, `main.py`, `ui/reader_widget.py`, `cli.py`, `ReaderView.tsx`)** :
  - Prise en charge de `<link>` quel que soit l’ordre des attributs (`href` avant `rel`), des blocs `<style>` inline, des `@import` locaux, des `url(...)` CSS (images de fond, polices `@font-face`), des attributs `srcset`, des `<image href/xlink:href>` dans les SVG et des attributs `<html>`/`<body>`.
  - Schéma local personnalisé `epub://` pour Qt WebEngine supprimant la limite de 2 Mo de `setHtml()` tout en gardant JavaScript désactivé et tout accès réseau bloqué.
  - Détection automatique des pages fixes / atlas (`rendition:layout="pre-paginated"`, `viewport`, heuristique CSS `position: absolute`) avec mode **Auto / Original / Texte adapté**, zoom/ajustement automatique et CSS lecteur à spécificité nulle (`:where(...)`).
  - Développement des balises XHTML auto-fermées non vides (`<a/>`, `<div/>`, `<span/>`) hors `<svg>`/`<style>` et correction de `extract_text_from_html` pour garder `sup`, `sub`, `span`, `em`, `a` en ligne (`H2O`, `XIVe siècle`).
  - Correction de la surbrillance pour ignorer `<style>`/`<script>`/`<title>`, barre d’outils lecteur en deux lignes sans troncature et table des matières avec retour à la ligne.
  - Suite de tests passée à 10/10 (`test_reader_atlas_css_svg_fixed_layout_and_inline_text`).
- **Lecture audio française et surlignage synchronisé phrase par phrase (repris de LibreLector)** :
  - Nouveau module hors ligne `epub_explorer/tts_engine.py` : détection automatique des voix locales (Piper `.onnx` dans `~/.local/share/epub-explorer/voices` et `~/.local/share/LibreLector/voices`, Speech Dispatcher `spd-say`, eSpeak NG), tri par qualité et langue, découpage en phrases respectant les abréviations françaises (`M.`, `Mme.`, `Dr.`, `cf.`, `p.`, `J.-C.`), exécution sécurisée sans shell avec séparateur `--`.
  - Barre de lecture audio intégrée dans `ui/reader_widget.py` avec sélecteur de langue, détection auto de la meilleure voix, vitesse (`0.75×` à `2.0×`), passage automatique au chapitre suivant et **surlignage synchronisé en temps réel** (nativement dans Qt WebEngine via `findText` sans JavaScript + panneau cliquable de suivi phrase par phrase).
  - Portage de `src/lib/sentences.ts` et `src/tts/WebSpeechEngine.ts` (Web Speech API) dans l’atelier web `ReaderView.tsx` avec sélecteur de langue/voix classées (`Améliorée` / `Réseau` / `Standard`) et vue cliquable synchronisée.
  - Suite de tests passée à 11/11 (`test_tts_sentence_splitter_voice_ranking_and_safe_commands`) et ajout de `Suggests: speech-dispatcher, espeak-ng, alsa-utils` au paquet `.deb`.
- **Correctif mots découpés en lecture audio et boutons compacts du lecteur (`reader_service.py`, `ui/reader_widget.py`, `ui/theme.py`, `cli.py`, `ReaderView.tsx`)** :
  - Extraction directe du texte propre depuis le XHTML de l’archive EPUB (`extract_chapter_plain_text`) lors du chargement des phrases TTS, évitant la lecture saccadée (`gl / aciai / re`) sur les livres déjà indexés avant la correction des balises inline (`<span>` de crénage InDesign, `<sup>`, `<sub>`).
  - Style dédié `QPushButton#IconButton` (marges horizontales compactes) pour afficher nettement les icônes `−`, `+`, `⏮`, `⏹`, `⏭`, `↻` dans la barre d’outils.
- **Audit et fiabilisation (Prompt 1)** :
  - **Scans partiels et erreurs (`folder_crawler.py`, `indexer.py`, `database.py`, `models.py`, `ui/scanner_view.py`, `ScannerView.tsx`)** : suivi de `root_accessible`, `failed_dirs`, `error_total` et `errors_truncated` ; distinction `completed` / `partial` / `failed` / `cancelled` ; les livres situés dans des dossiers inaccessibles ou lors d’un scan échoué/tronqué ne sont jamais marqués `missing` ; échappement SQLite `LIKE` (`%`, `_`, `\`) dans `mark_missing_locations_in_root()`.
  - **SQLite, migrations et sauvegardes (`database.py`, `backup.sh`, `cli.py`)** : verrou `threading.RLock()`, `PRAGMA busy_timeout = 30000`, sauvegarde vérifiée atomique (`.tmp` + `PRAGMA integrity_check` + `os.replace`, nettoyage des sidecars `-wal`/`-shm`), sauvegarde automatique avant toute migration de schéma (`0 < current < SCHEMA_VERSION`), méthode `restore_from()` et commande CLI `restore`.
  - **Position de lecture réelle (`ui/reader_widget.py`, `ReaderView.tsx`)** : suppression des écrasements systématiques à `0.0` et de la constante `0.1`, sauvegarde débouclée de la progression réelle (scroll `QWebEnginePage` / `QTextBrowser` / panneau audio ou index de phrase TTS) et reprise du chapitre et de la phrase/position enregistrés.
  - **Sécurité serveur Express (`server.ts`, `.env.example`, `.gitignore`)** : écoute locale par défaut sur `127.0.0.1` (`HOST` / `ALLOW_LAN=true` / `K_SERVICE`), en-têtes `nosniff` et `no-referrer`, protection d’origine et jeton `EPUB_EXPLORER_API_TOKEN` optionnel sur les mutations (obligatoire si exposé hors loopback), validation magic bytes ZIP et anti-écrasement sur `/api/upload-epub`, vérification `realpathSync` sur `/api/project/file`, `.gitignore` complété (Python, venv, SQLite, WAL/SHM, sauvegardes, uploads) sans suppression de données.
  - **Distinction voix TTS (`WebSpeechEngine.ts`, `ReaderView.tsx`, `ui/reader_widget.py`)** : libellés explicites *Locale · hors ligne* vs *Réseau · peut nécessiter Internet* côté navigateur, et rappel que la version desktop Debian 13 utilise des moteurs strictement hors ligne.
  - Suite de tests passée à **14/14 OK** (`test_partial_and_failed_scans_preserve_inaccessible_books`, `test_like_wildcard_escape_in_missing_reconciliation`, `test_pre_migration_backup_and_verified_restore`).
- **Performances, recherche avancée et évolutions fonctionnelles (Prompt 2)** :
  - **Schéma SQLite v3 non destructif (`database.py`)** : correctif atomique `BEGIN IMMEDIATE` + `_execute_statements()` sur les migrations concurrentes ; ajout de `books.description`, `reading_history.is_finished`, `scan_queue`, `chapter_embeddings`, index `idx_books_last_indexed`, et reconstruction FTS5 incluant `book_description` avec sauvegarde pré-migration automatique.
  - **Indexation par lots et reprise persistante (`indexer.py`, `cli.py`, `server.ts`, `ScannerView.tsx`)** : mise en file persistante dans `scan_queue`, traitement par lots configurables (`batch_size`), reprise après interruption (`resume_scan` / bouton **Reprendre**), support `max_items`.
  - **Recherche FTS5 enrichie (`search_engine.py`, `SearchView.tsx`, `ui/search_view.py`)** : correction SQLite CTE isolant `bm25()` des fonctions de fenêtrage (`OVER`), recherche dans `dc:description`, filtres `volume` et `status`, tri (`relevance`, `title`, `date`, `occurrences`), regroupement par livre (`group_by_book`), échappement `LIKE` (`%`, `_`, `\`).
  - **Recherche sémantique locale & hybride RRF (`semantic_search.py`, `requirements-semantic.txt`, `docs/SEMANTIC_SEARCH.md`, `SettingsView.tsx`, `ui/settings_view.py`)** : adaptateur `SentenceTransformersProvider` strictement local (`local_files_only=True`), stockage vectoriel `float32` normalisé L2 en SQLite, indexation progressive par lots, reconstruction complète, fusion RRF (`FTS5` / `Sémantique` / `Hybride`), et repli honnête sur FTS5 si absent.
  - **Lecteur & étagères de bibliothèque (`metadata_extractor.py`, `reader_service.py`, `ReaderView.tsx`, `LibraryView.tsx`, `HistoryView.tsx`, `ui/library_view.py`)** : extraction `dc:description` et `page-list` EPUB 3 / NCX `pageList`, sélecteur de saut de page dans le lecteur web, étagères (`Tous`, `Récents`, `En cours`, `Terminés`, `Favoris`, `Non lus`, `Ajoutés récemment`) avec compteurs et pagination côté SQLite, bouton *Marquer terminé / En cours*.
  - **Correctif sérialisation CLI (`cli.py`)** : `_to_jsonable()` récursif sur `dict`/`list`/`tuple`/`set`/`Path`/dataclasses corrigeant l’erreur HTTP 500 sur `GET /api/volumes`.
  - **Tests et charge (`tests/test_epub_explorer.py`)** : suite passée à **22/22 OK** (`1.333s`), incluant benchmarks à **200 livres** (`fts5=4.01 ms`, `page=1.79 ms`) et **1 000 livres** (`fts5=5.01 ms`, `page=1.91 ms`).
- **Finalisation fonctionnelle, audit de conformité et tests d’acceptation (Prompt 3)** :
  - **Refus des systèmes de fichiers virtuels (`folder_crawler.py`)** : `_is_virtual_mount_path()` bloque inconditionnellement `/proc`, `/sys`, `/dev`, `/run/user`, `/run/lock`, `/snap`, `/boot/efi` (via `abspath` et `realpath`), y compris lors d’un scan manuel direct.
  - **Navigation entre occurrences d’un chapitre (`text_processor.py`, `cli.py`, `server.ts`, `src/components/SearchView.tsx`, `ui/search_view.py`)** : extraction dédiée `find_chapter_occurrences()`, sous-commande CLI `occurrences`, endpoint `GET /api/occurrences` et boutons précédent/suivant (`i / N`) mis en cache sans re-recherche FTS5 complète, avec surbrillance active `<mark class="occ-active">`.
  - **Filtres disque/volume, dossier et doublons (`database.py`, `cli.py`, `server.ts`, `LibraryView.tsx`, `ui/library_view.py`)** : sous-commande `library-facets`, `indexedVolumes` / `indexedFolders` dans `/api/stats`, paramètre `duplicatesOnly`, badge `Doublon ×N` et contrôles UI associés (desktop et web).
  - **Ergonomie lecteur 3 zones repliables (`ReaderView.tsx`, `App.tsx`)** : repli/dépli du sommaire et de la barre latérale desktop pour maximiser la zone de lecture.
  - **Paquet Debian & benchmark (`build_deb.sh`, `benchmark_load.py`)** : inclusion de `requirements-semantic.txt`, `benchmark_load.py` et `docs/` (dont `SEMANTIC_SEARCH.md`) dans le `.deb` ; mesure réelle de charge de 100 à **50 000 livres** (avec `wal_checkpoint(TRUNCATE)` pour mesurer la taille réelle `.db` + `-wal`).
  - **Tests d’acceptation (`tests/test_epub_explorer.py`)** : suite portée à **28/28 OK** (blocage FS virtuels, 8 requêtes Module 3, navigation occurrences Module 5, filtres volume/dossier/doublons Module 7, reprise `scan_queue` après crash `processing` Module 8, restauration intégrale sauvegarde Module 9).

