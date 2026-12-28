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
