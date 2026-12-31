# Journal des modifications — EPUB Explorer

Toutes les modifications notables de ce projet sont documentées dans ce fichier.  
Le format suit les principes de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et du [Gestionnaire sémantique de version](https://semver.org/lang/fr/).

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
