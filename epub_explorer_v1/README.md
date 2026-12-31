<div align="center">

<img src="assets/logo.png" alt="Logo EPUB Explorer" width="120" height="120" />

# EPUB Explorer V1

**Application desktop locale de recherche plein texte, d’indexation SQLite FTS5 et de lecture sécurisée pour bibliothèques EPUB sur Debian 13.**

[![Version](https://img.shields.io/badge/version-1.0.2-1F4E5F?style=flat-square)](CHANGELOG.md)
[![OS](https://img.shields.io/badge/OS-Debian%2013%20(Trixie)-A81D33?style=flat-square&logo=debian&logoColor=white)](#installation)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#installation)
[![SQLite](https://img.shields.io/badge/SQLite-FTS5%20%7C%20WAL-003B57?style=flat-square&logo=sqlite&logoColor=white)](#fonctionnalités-v1)
[![Tests](https://img.shields.io/badge/unittest-28%2F28%20OK-2E7D32?style=flat-square)](#tests-automatisés)

</div>

<div align="center">
  <img src="assets/screenshot-search.svg" alt="Interface de recherche plein texte EPUB Explorer" width="100%" />
</div>

Fonctionne **100 % en local** : aucun serveur distant, aucun abonnement, aucune transmission de fichiers sur Internet.

---

## Installation

### 1. Depuis le paquet `.deb` *(Debian 13 — recommandé)*

```bash
# 1. Vérifier l'intégrité du paquet (si SHA256SUMS est présent)
sha256sum -c SHA256SUMS

# 2. Installer le paquet et ses dépendances système Debian
sudo apt update
sudo apt install ./epub-explorer_1.0.2_all.deb

# 3. Créer le venv utilisateur isolé (ne modifie pas les paquets Python système)
epub-explorer-setup

# 4. Lancer l'application
epub-explorer
```

### 2. Depuis les sources (environnement virtuel `.venv/`)

#### Dépendances système Debian 13

```bash
sudo apt update
sudo apt install -y \
  python3 python3-venv python3-pip \
  libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 \
  libnss3 libnspr4 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 \
  libcups2 libdrm2 libgbm1 libasound2t64 libxcomposite1 \
  libxdamage1 libxfixes3 libxrandr2 libpango-1.0-0 libcairo2
```

*Note :* si Qt WebEngine n’est pas disponible sur une architecture spécifique, le lecteur bascule automatiquement sur `QTextBrowser` (sans exécution JavaScript).

#### Création du venv et lancement

```bash
chmod +x install.sh run.sh backup.sh build_deb.sh
./install.sh
./run.sh
```

---

## Commandes & scripts

| Commande / Script | Rôle |
| :--- | :--- |
| `epub-explorer` / `./run.sh` | Lance l’interface graphique **PySide6** |
| `epub-explorer-setup` / `./install.sh` | Crée/met à jour l’environnement virtuel Python isolé |
| `epub-explorer-cli` | Interface CLI JSON (stdlib Python 3) |
| `epub-explorer-backup` / `./backup.sh` | Sauvegarde SQLite en ligne vérifiée (`PRAGMA integrity_check`) |
| `./build_deb.sh [dossier_sortie]` | Construit le paquet Debian `epub-explorer_1.0.2_all.deb` et `SHA256SUMS` |

---

## Tests automatisés

```bash
# Avec le venv installé
.venv/bin/python -m unittest discover -s tests -v

# Ou avec Python 3 système (moteur stdlib compatible)
PYTHONPATH=. python3 -m unittest discover -s tests -v

# Benchmark de montée en charge (100 à 50 000 livres)
PYTHONPATH=. python3 benchmark_load.py --counts 100 1000 10000 50000 --with-real-scan 100
```

---

## Sauvegarde, mise à jour et désinstallation

### Sauvegarde
```bash
./backup.sh
# Les sauvegardes sont enregistrées dans ~/.local/share/epub-explorer/backups/
```

### Mise à jour
1. Sauvegardez votre base avec `./backup.sh` (ou `epub-explorer-backup`).
2. Installez le nouveau `.deb` ou remplacez les fichiers sources (en conservant `~/.local/share/epub-explorer/`).
3. Relancez `epub-explorer-setup` (ou `./install.sh`).

### Désinstallation
```bash
# Si installé par .deb :
sudo apt remove epub-explorer

# Si installé depuis les sources :
rm -rf .venv ~/.local/share/applications/epub-explorer.desktop

# Optionnel : supprimer aussi vos données locales, sauvegardes et configuration :
rm -rf ~/.local/share/epub-explorer ~/.config/epub-explorer
```

---

## Fonctionnalités V1

- Détection des volumes internes/externes sous Linux (`/proc/mounts` + `lsblk`).
- Parcours récursif résilient (espaces, accents, exclusions, refus des systèmes de fichiers virtuels `/proc`, `/sys`, `/dev`, etc., protection contre les boucles de liens symboliques et erreurs de permissions, pause/reprise, statuts `completed`/`partial`/`failed`/`cancelled` préservant les livres des dossiers inaccessibles).
- Extraction EPUB 2 et EPUB 3 (métadonnées dont `dc:description`, `page-list` EPUB 3 / NCX, table des matières, chapitres ordonnés selon le *spine*, protection ZIP-bomb, *path traversal* et refus des DRM).
- Base SQLite persistante v3 en mode WAL (`books`, `locations`, `chapters`, `favorites`, `reading_history`, `scan_history`, `scan_errors`, `scan_queue`, `chapter_embeddings`, `schema_migrations`, `chapters_fts`), verrou `RLock`, `busy_timeout = 30s`, sauvegarde pré-migration automatique.
- Indexation incrémentale via SHA-256 par lots avec file persistante `scan_queue` et reprise après interruption (nouveau, inchangé, modifié, déplacé, doublon, absent uniquement sur parcours réussi du dossier parent).
- Moteur de recherche FTS5 (`unicode61 remove_diacritics 2`, classement BM25, modes tous les mots / expression exacte / au moins un mot / booléen `AND`/`OR`/`NOT`, filtres auteur/titre/langue/volume/statut, tri, groupement par livre, navigation entre occurrences d’un chapitre sans re-recherche FTS5, pagination, extraits surlignés).
- Bibliothèque avec étagères paginées SQL, filtres disque/volume, dossier et doublons (badge `Doublon ×N`).
- Lecteur EPUB intégré sandboxé (JavaScript désactivé, réseau bloqué, schéma local `epub://`, mode Auto/Original/Texte adapté, table des matières, taille du texte, thèmes, plein écran, persistance de la progression réelle de lecture et lecture audio locale hors ligne Piper / Speech Dispatcher / eSpeak NG).
- Sauvegarde en ligne SQLite atomique (`PRAGMA integrity_check`) et restauration vérifiée (`epub-explorer-cli restore`).

## Fonctionnalités reportées après la V1

Voir le détail exhaustif dans [CONTEXT.md](CONTEXT.md).

## Limitations connues

- Les livres protégés par DRM sont volontairement ignorés et signalés comme non pris en charge.
- Les fichiers EPUB dépassant 250 Mio ou présentant un ratio de compression suspect sont rejetés par sécurité.
- La recherche sémantique locale est optionnelle (`requirements-semantic.txt`, `docs/SEMANTIC_SEARCH.md`) et n’effectue **aucun téléchargement automatique** (`local_files_only=True`). Sans `sentence-transformers` ni modèle local, le moteur bascule proprement sur FTS5.
