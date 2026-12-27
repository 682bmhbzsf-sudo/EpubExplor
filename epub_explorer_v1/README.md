# EPUB Explorer V1

Application desktop locale de recherche plein texte, d'indexation SQLite FTS5 et de lecture sécurisée pour bibliothèques EPUB sur **Debian 13**.

Fonctionne intégralement en local : aucun serveur distant, aucun abonnement, aucune transmission de fichiers sur Internet.

## Dépendances système Debian 13

Avant de lancer `install.sh`, installez uniquement les bibliothèques système nécessaires à Python venv et Qt WebEngine (sans installer de paquets pip dans le système) :

```bash
sudo apt update
sudo apt install -y \
  python3 python3-venv python3-pip \
  libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 \
  libnss3 libnspr4 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 \
  libcups2 libdrm2 libgbm1 libasound2t64 libxcomposite1 \
  libxdamage1 libxfixes3 libxrandr2 libpango-1.0-0 libcairo2
```

*Note :* si Qt WebEngine n'est pas disponible sur une architecture spécifique, le lecteur bascule automatiquement sur un mode de repli sécurisé (`QTextBrowser`).

## Installation

```bash
chmod +x install.sh
./install.sh
```

Le script crée un environnement virtuel isolé dans `.venv/`, vérifie la présence de SQLite FTS5 (`unicode61 remove_diacritics 2`), installe `requirements.txt` et ajoute un lanceur dans `~/.local/share/applications/epub-explorer.desktop`.

## Lancement

Depuis le terminal :

```bash
./run.sh
```

Ou depuis le menu d'applications du bureau (**EPUB Explorer**).

## Tests automatisés

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Sauvegarde de la base SQLite

```bash
./backup.sh
```

Les sauvegardes cohérentes (compatibles WAL) sont enregistrées dans `~/.local/share/epub-explorer/backups/` et vérifiées par `PRAGMA integrity_check`.

## Mise à jour

1. Sauvegardez votre base avec `./backup.sh`.
2. Remplacez les fichiers sources du dossier du projet (en conservant vos données dans `~/.local/share/epub-explorer/`).
3. Relancez `./install.sh`.

## Désinstallation

```bash
rm -rf .venv
rm -f ~/.local/share/applications/epub-explorer.desktop
# Optionnel : supprimer aussi les données utilisateur et l'index
# rm -rf ~/.local/share/epub-explorer ~/.config/epub-explorer
```

## Fonctionnalités V1 réellement implémentées

- Détection des volumes internes/externes sous Linux (`/proc/mounts` + `lsblk`).
- Parcours récursif résilient (espaces, accents, exclusions, protection contre les boucles de liens symboliques et erreurs de permissions).
- Extraction EPUB 2 et EPUB 3 (métadonnées, table des matières, chapitres ordonnés selon le spine, protection ZIP-bomb, path traversal et refus des DRM).
- Base SQLite persistante (`books`, `locations`, `chapters`, `favorites`, `reading_history`, `scan_history`, `schema_migrations`, `chapters_fts`).
- Indexation incrémentale via SHA-256 (nouveau, inchangé, modifié, déplacé, doublon, absent).
- Moteur de recherche FTS5 (`tous les mots`, `expression exacte`, `au moins un mot`, `booléen AND/OR/NOT`, insensible à la casse et aux accents, pagination, extraits surlignés).
- Lecteur EPUB intégré sandboxé (JavaScript désactivé, réseau distant bloqué, ressources locales embarquées, table des matières, taille du texte, thèmes, plein écran, persistance de la position de lecture).
- Sauvegarde en ligne SQLite et contrôle d'intégrité.

## Fonctionnalités reportées après la V1

- Recherche sémantique locale par embeddings (`sentence-transformers` + index vectoriel local) : seule l'interface abstraite `SemanticSearchBackend` est fournie en V1 (`DisabledSemanticSearchBackend`), sans téléchargement automatique de modèle.
- Reprise d'état de scan après fermeture brutale de l'application (file d'attente persistée).
- Détection fine de numéros de pages lorsqu'un EPUB 3 embarque une `page-list`.

## Limitations connues

- Les livres protégés par DRM sont volontairement ignorés et signalés comme non pris en charge.
- Les fichiers EPUB dépassant 250 Mio ou présentant un ratio de compression suspect sont rejetés par sécurité.
- La recherche sémantique n'est pas active dans cette V1.
