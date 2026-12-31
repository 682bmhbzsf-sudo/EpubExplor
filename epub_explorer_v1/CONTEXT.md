# CONTEXT — EPUB Explorer

> **Dernière mise à jour :** 2026-12-31  
> **Version courante :** `1.0.0` (Prompt 1 + Prompt 2 + Prompt 3)  
> **Environnement cible principal :** Debian 13 (Trixie), Python 3.11+, SQLite 3.40+ avec FTS5 (`unicode61 remove_diacritics 2`)  
> **Statut global :** Prompt 3 finalisé (refus FS virtuels, navigation d’occurrences par chapitre sans re-recherche FTS5, filtres volume/dossier/doublons et badge `Doublon ×N`, lecteur 3 zones repliables, `benchmark_load.py` jusqu’à 50 000 livres, paquet `.deb` mis à jour), testé (**28/28 suites `unittest`**).

Ce document constitue la **mémoire technique exhaustive** du projet : tout ce qui a été conçu, implémenté, corrigé et vérifié jusqu’à présent, ainsi que tout ce qu’il reste à faire pour les prochaines versions. **Ne rien omettre lors des futures mises à jour.**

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

## 2. Tout ce qui a été réalisé jusqu’à présent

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
| `main.py` | Point d’entrée desktop PySide6 chargeant `ConfigManager`, le logging, la feuille de style et `MainWindow`. |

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

## 3. État technique de la machine / environnement actuel

- **Dépôt Git** : l’environnement sandbox AI Studio ne contient actuellement **aucun dépôt `.git` ni remote configuré** ; la synchronisation/commit vers GitHub doit être effectuée via le panneau **GitHub** d’AI Studio (ou localement après export des sources).
- **Dépendances installées dans la sandbox** : Python 3.11.2, SQLite 3.40.1 (FTS5 `remove_diacritics 2` actif), `dpkg-deb`, `tar`, `gzip`, `convert` (ImageMagick sans délégué `rsvg-convert`), Node v22.24.0.
- **Paquets Python absents de la sandbox (normal)** : `PySide6`, `EbookLib`, `beautifulsoup4`, `lxml`, `pytest` (à installer sur Debian 13 via `install.sh` ou `epub-explorer-setup`).
- **Base web actuelle** : `data/library.db` générée automatiquement au démarrage à partir de `data/sample_library/` (4 livres, 11 chapitres).

---

## 4. Tout ce qu’il reste à faire (Feuille de route complète)

### Priorité 1 — Validation réelle sur poste Debian 13 physique / VM
1. Installer `releases/v1.0.0/epub-explorer_1.0.0_all.deb` sur une vraie machine **Debian 13 (Trixie)** (X11 et Wayland).
2. Exécuter `epub-explorer-setup` et vérifier le téléchargement/installation propre des wheels `PySide6`, `PySide6-Addons`, `EbookLib`, `beautifulsoup4`, `lxml` sans conflit système.
3. Vérifier `epub-explorer` en conditions réelles :
   - Ouverture de gros EPUB réels (romans, livres illustrés, EPUB 2 anciens, EPUB 3 complexes, encodages `cp1252`).
   - Rendu réel **Qt WebEngine** (images, CSS, polices embarquées, plein écran, blocage JS/réseau vérifié).
   - Comportement du fallback `QTextBrowser` si Qt WebEngine est désactivé.
   - Montage/démontage à chaud de clés USB et disques externes (`/media/$USER/...`).
   - Vérification de l’icône `epub-explorer.svg` dans GNOME / KDE / XFCE.
4. Prendre une **vraie capture d’écran desktop PySide6** sur Debian 13 (et des captures du Lecteur, de la Bibliothèque et du Scanner) pour remplacer/compléter la capture vectorielle `docs/assets/screenshot-search.svg`.
5. Vérifier le paquet `.deb` avec `lintian epub-explorer_1.0.0_all.deb` sur Debian 13 et corriger tout avertissement mineur (ex: `maintainer` réel, changelog Debian compressé `changelog.Debian.gz`, manpage `man/man1/`).

### Priorité 2 — Robustesse, indexation et grandes bibliothèques (10 000+ livres)
6. **Reprise après interruption de scan** : persister une file d’attente des fichiers découverts dans SQLite (table `scan_queue`) pour reprendre exactement au livre suivant après fermeture brutale ou coupure de courant.
7. **Indexation par lots optimisée** : regrouper les commits SQLite par lots configurables (`batch_size` de `config.py`, déjà défini à 25 mais à exploiter dans `indexer.py`) pour accélérer drastiquement les scans initiaux sur de gros disques.
8. **Pagination côté base dans `Bibliothèque`** : éviter de charger tous les livres en mémoire lorsqu’une bibliothèque dépasse plusieurs dizaines de milliers d’entrées (`LIMIT`/`OFFSET` + `COUNT(*)` dans `database.py` et `library_view.py`).
9. **Gestion UI des fichiers absents et doublons** : ajouter un onglet/filtre dédié *Absents* et *Doublons* avec actions assistées (re-lier vers un nouveau chemin, supprimer l’entrée orpheline après confirmation).
10. **Sauvegarde exacte du défilement pixel dans `iframe sandbox=""` (web) et Qt WebEngine** : la position réelle est désormais enregistrée et restaurée sans écrasement à `0.0` ni constante `0.1` (scroll natif `QWebEnginePage` / `QTextBrowser` / panneau audio + index de phrase TTS + ancre `findText` sans JS). Une précision au pixel près côté `<iframe sandbox="">` web reste volontairement exclue tant que JavaScript reste désactivé dans le bac à sable.
11. **Action « Consulter les autres occurrences »** : afficher la liste complète de tous les passages correspondants dans le même chapitre (actuellement seule la première fenêtre d’extrait est affichée dans la carte de résultat).
12. **Export / édition des paramètres complets dans l’UI PySide6** : rendre configurables le répertoire de stockage de la base, la taille de police/thème par défaut du lecteur, la pagination, et les volumes sélectionnés (persistance automatique de la case cochée dans `scanner_view.py`).
13. **Tests d’intégration GUI & charge** : ajouter des tests `pytest-qt` sur Debian 13, un test de benchmark sur 1 000–5 000 EPUB synthétiques et un test sur des fichiers EPUB mal formés issus du terrain (encodages variés, `toc.ncx` cassé, images manquantes).

### Priorité 3 — Fonctionnalités éditoriales avancées (V1.1 / V1.2)
14. **Pagination EPUB 3 (`page-list`)** : extraire les marqueurs `epub:type="page-list"` lorsqu’ils sont présents dans un EPUB 3 sans jamais inventer de numéro de page lorsqu’ils sont absents.
15. **Recherche par métadonnées / facettes enrichies** : filtres par plage d’années de publication, éditeur, volume source, dossier racine, et suggestions d’auteurs.
16. **Obfuscation de polices CSS (IDPF / Adobe)** : décoder proprement les polices embarquées obfusquées lors du chargement dans `reader_service.py` (hors DRM textuel, toujours strictement refusé).
17. **Export des favoris et annotations** : exporter la liste des favoris en Markdown, CSV ou JSON localement.
18. **Thème sombre complet de l’interface PySide6** : ajouter un sélecteur Clair / Sombre cohérent avec le lecteur.
19. **Raccourcis clavier** : `Ctrl+K` / `Ctrl+F` (recherche), `←` / `→` (chapitres), `F11` (plein écran), `Ctrl++` / `Ctrl+-` (taille du texte).

### Priorité 4 — Recherche sémantique locale (V2.0)
20. Implémenter un adaptateur concret de `SemanticSearchBackend` (`semantic_search.py`) **strictement optionnel** et désactivé par défaut :
    - Dépendances optionnelles (`requirements-semantic.txt`) : `sentence-transformers` (modèle multilingue local type `paraphrase-multilingual-MiniLM-L12-v2`) + index vectoriel local (`sqlite-vec` ou `FAISS` CPU).
    - **Aucun téléchargement automatique** : import ou activation manuelle par l’utilisateur depuis un dossier de modèle local.
    - Stockage séparé des vecteurs (ex. `semantic_index.db`) pour ne jamais impacter la base FTS5.
    - Découpage en chunks de paragraphes, indexation incrémentale par worker en arrière-plan, mode hybride optionnel BM25 + sémantique (RRF).

### Priorité 5 — Distribution, CI et qualité industrielle
21. **Signature & dépôt Debian** : remplacer le champ `Maintainer` générique, ajouter `man/man1/epub-explorer.1`, générer `changelog.Debian.gz`, vérifier `lintian` à 0 erreur, signer le `.deb` / `SHA256SUMS` avec GPG.
22. **Intégration continue (GitHub Actions)** : workflow exécutant à chaque push `compileall`, `unittest`/`pytest`, `tsc --noEmit`, `npm run build`, construction de `epub-explorer_<version>_all.deb` et publication automatique sur GitHub Releases.
23. **Format AppImage ou Flatpak (optionnel)** : si besoin d’une distribution multi-distributions au-delà de Debian 13.
24. **Synchronisation Git** : connecter le dépôt GitHub, committer le code, créer le tag `v1.0.0`, et attacher `releases/v1.0.0/epub-explorer_1.0.0_all.deb` + `SHA256SUMS` à la Release GitHub.

---

## 5. Conventions de maintien de ce fichier

- Mettre à jour `CONTEXT.md` (racine **et** `epub_explorer_v1/CONTEXT.md`) et `CHANGELOG.md` à chaque jalon majeur ou correction de bug.
- Garder `epub_explorer/__init__.py` (`__version__`), `build_deb.sh`, `README.md`, `RELEASE_NOTES.md`, `server.ts` (`/api/release`) et `src/components/SettingsView.tsx` alignés sur le même numéro de version.
- Ne jamais publier de secrets, clés API, données personnelles ou livres protégés par droits d’auteur dans le dépôt.
