<div align="center">

<img src="docs/assets/logo.png" alt="Logo EPUB Explorer" width="128" height="128" />

# EPUB Explorer

**Recherche plein texte locale, indexation SQLite FTS5 et lecture sécurisée de bibliothèques EPUB pour Debian 13.**

[![Version](https://img.shields.io/badge/version-1.0.2-1F4E5F?style=flat-square)](CHANGELOG.md)
[![OS](https://img.shields.io/badge/OS-Debian%2013%20(Trixie)-A81D33?style=flat-square&logo=debian&logoColor=white)](#installation)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#installation)
[![SQLite](https://img.shields.io/badge/SQLite-FTS5%20%7C%20WAL-003B57?style=flat-square&logo=sqlite&logoColor=white)](#architecture)
[![Tests](https://img.shields.io/badge/unittest-28%2F28%20OK-2E7D32?style=flat-square)](#tests-automatisés)
[![Local](https://img.shields.io/badge/100%25-Local%20%26%20Hors%20ligne-334155?style=flat-square)](#sécurité-et-confidentialité)

[Installation](#installation) •
[Aperçu](#aperçu-de-lapplication) •
[Fonctionnalités](#fonctionnalités-v1) •
[Commandes](#commandes-fournies) •
[Architecture](#architecture) •
[Contexte & Roadmap](CONTEXT.md) •
[Changelog](CHANGELOG.md)

</div>

---

## Aperçu de l'application

<div align="center">
  <img src="docs/assets/screenshot-search.svg" alt="Capture d'écran de l'interface Recherche plein texte d'EPUB Explorer" width="100%" />
</div>

> **EPUB Explorer** fonctionne intégralement en local : aucun serveur distant, aucun abonnement, aucune télémétrie et aucune transmission de fichiers sur Internet.

---

## Installation

### Option 1 — Paquet Debian 13 (`.deb`) *(Recommandé)*

> **Important :** Le paquet `.deb` ne modifie **jamais** les paquets Python système de Debian. Chaque utilisateur crée son environnement virtuel isolé via `epub-explorer-setup`.

1. **Télécharger le paquet** `epub-explorer_1.0.2_all.deb` (ainsi que `SHA256SUMS`) depuis l’interface web (**Paquet .deb (1.0.2)** ou **Paramètres**), ou le reconstruire localement :
   ```bash
   ./epub_explorer_v1/build_deb.sh
   ```

2. **Vérifier l’empreinte SHA-256** *(recommandé)* :
   ```bash
   sha256sum -c SHA256SUMS
   # Attendu : epub-explorer_1.0.2_all.deb: OK
   ```

3. **Installer le paquet Debian** et ses dépendances système (Python 3, venv, bibliothèques Qt WebEngine) :
   ```bash
   sudo apt update
   sudo apt install ./epub-explorer_1.0.2_all.deb
   ```

4. **Créer l’environnement virtuel Python utilisateur** (sans `sudo`) :
   ```bash
   epub-explorer-setup
   ```

5. **Lancer l’application** :
   ```bash
   epub-explorer
   ```
   *(Ou depuis le menu d’applications du bureau : **EPUB Explorer**.)*

---

### Option 2 — Installation depuis les sources (venv isolé)

1. **Installer les dépendances système Debian 13** :
   ```bash
   sudo apt update
   sudo apt install -y \
     python3 python3-venv python3-pip \
     libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 \
     libnss3 libnspr4 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 \
     libcups2 libdrm2 libgbm1 libasound2t64 libxcomposite1 \
     libxdamage1 libxfixes3 libxrandr2 libpango-1.0-0 libcairo2
   ```

2. **Installer dans un environnement virtuel local `.venv/`** :
   ```bash
   cd epub_explorer_v1
   chmod +x install.sh run.sh backup.sh
   ./install.sh
   ```

3. **Lancer** :
   ```bash
   ./run.sh
   ```

> **Note de repli :** si Qt WebEngine n’est pas disponible sur une architecture spécifique, le lecteur bascule automatiquement sur `QTextBrowser` (toujours sans exécution JavaScript).

---

### Option 3 — Atelier web interactif (Express + React)

Le dépôt inclut également un studio web local branché directement sur le moteur Python/SQLite FTS5 (`epub_explorer.cli`) :

```bash
npm install
npm run dev
# Accessible sur http://localhost:3000
```

---

## Commandes fournies

| Commande | Rôle |
| :--- | :--- |
| `epub-explorer` | Lance l’interface desktop **PySide6** depuis le venv utilisateur |
| `epub-explorer-setup` | Crée ou met à jour `~/.local/share/epub-explorer/venv` |
| `epub-explorer-cli` | Interface CLI JSON (stdlib Python 3, utilisable sans venv) |
| `epub-explorer-backup` | Sauvegarde SQLite en ligne (WAL-safe) + `PRAGMA integrity_check` |

Exemples CLI :

```bash
# Détecter les volumes Linux montés
epub-explorer-cli volumes

# Scanner un dossier et indexer en incrémental
epub-explorer-cli --db ~/.local/share/epub-explorer/library.db scan --path ~/Livres

# Recherche insensible aux accents et à la casse
epub-explorer-cli --db ~/.local/share/epub-explorer/library.db search --query "bibliotheque" --mode all
```

---

## Fonctionnalités V1

- **Détection des disques Linux** : volumes internes et externes (`/proc/mounts`, `lsblk`), détection des volumes déconnectés sans suppression des données.
- **Parcours récursif résilient** : gestion `.epub` / `.EPUB`, chemins avec espaces et accents, exclusions configurables, protection anti-boucles sur les liens symboliques, gestion des erreurs de permissions, pause/reprise/annulation. Distinction explicite entre scan `completed`, `partial` (livres des dossiers inaccessibles préservés), `failed` (racine inaccessible) et `cancelled`.
- **Extraction EPUB 2 & 3** : titre, auteur(s), éditeur, langue, date, ISBN, table des matières (NAV / NCX), chapitres strictement ordonnés selon le *spine*, nombre de mots.
- **Indexation incrémentale SHA-256** : nouveaux, inchangés (cache `size` + `mtime`), modifiés, déplacés (mise à jour en place sans doublon), doublons (table `locations`), absents signalés uniquement après parcours complet du dossier parent (échappement des jokers `LIKE` `%`/`_`).
- **Moteur SQLite FTS5** : `unicode61 remove_diacritics 2`, classement BM25, modes *Tous les mots*, *Expression exacte*, *Au moins un mot*, *Booléen (`AND`/`OR`/`NOT`)*, filtres auteur/titre/langue/livre, pagination, extraits surlignés.
- **Lecteur EPUB intégré sécurisé** : table des matières, précédent/suivant, thèmes *Papier* / *Sépia* / *Sombre*, taille de police, plein écran, recherche dans le chapitre, mode *Auto / Original / Texte adapté*, schéma local `epub://`, sauvegarde et reprise de la progression réelle de lecture (sans écrasement à `0.0` ni constante `0.1`).
- **Lecture audio & suivi synchronisé** : sur l’application desktop Debian 13, synthèse **100 % locale hors ligne** (Piper `.onnx`, Speech Dispatcher, eSpeak NG) ; dans l’atelier web, Web Speech API du navigateur avec distinction claire entre voix *Locale · hors ligne* et *Réseau · peut nécessiter Internet*.
- **Favoris & Historique** : passages sauvegardés avec saut direct au chapitre source, reprise de lecture persistée.
- **Maintenance** : contrôle `PRAGMA integrity_check`, reconstruction complète de l’index FTS5, sauvegarde cohérente atomique (avec sauvegarde automatique vérifiée avant toute migration de schéma) et restauration vérifiée (`epub-explorer-cli restore`).
- **Recherche sémantique locale & hybride (optionnelle)** : stockage vectoriel `float32` normalisé L2 dans SQLite (`chapter_embeddings`, schéma v3), intégration `sentence-transformers` strictement hors ligne (`local_files_only=True`, aucun téléchargement automatique), fusion hybride RRF (BM25 + cosinus) annotant l’origine (`FTS5`, `Sémantique`, `Hybride`), indexation par lots et reconstruction complète. Voir [epub_explorer_v1/docs/SEMANTIC_SEARCH.md](epub_explorer_v1/docs/SEMANTIC_SEARCH.md).
- **Grandes bibliothèques, étagères & EPUB 3** : file d’attente persistante `scan_queue` avec indexation par lots et reprise après interruption (y compris récupération des entrées `processing`), recherche FTS5 étendue aux descriptions (`dc:description`), filtres combinables (volume, dossier, doublons, statut, auteur, titre, langue), tri, regroupement par livre, navigation entre occurrences dans un chapitre (`← i / N →` sans re-recherche FTS5), pagination SQL côté base, étagères (`Tous`, `Récents`, `En cours`, `Terminés`, `Favoris`, `Non lus`, `Ajoutés récemment`), marquage terminé/en cours et navigation `page-list` EPUB 3 / NCX.

---

## Sécurité et confidentialité

- Contenus EPUB traités comme **non fiables** : JavaScript désactivé (Qt WebEngine & iframe `sandbox=""`), CSP stricte, blocage des requêtes réseau externes et de l’accès arbitraire aux fichiers locaux.
- Protection contre les **archives ZIP malveillantes** : limites de taille par fichier (250 Mio), nombre d’entrées (10 000), taille décompressée (25 Mio / entrée, 500 Mio total), ratio anti zip-bomb et rejet strict des chemins `..` ou absolus (*path traversal*).
- **Refus des DRM** : détection de `META-INF/encryption.xml` sans aucune tentative de contournement (seule l’obfuscation de polices CSS standard est tolérée).
- Requêtes SQLite 100 % paramétrées et compilateur de syntaxe FTS5 sûr.

---

## Tests automatisés

```bash
cd epub_explorer_v1
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

Couverture actuelle : **28 suites / 28 OK** (incluant blocage des systèmes de fichiers virtuels, 8 requêtes FTS5 d’acceptation, navigation d’occurrences par chapitre, filtres volume/dossier/doublons, récupération des entrées `processing` dans `scan_queue`, restauration intégrale de sauvegarde, recherche sémantique/hybride RRF avec embedder de test et repli honnête sans modèle, `page-list` EPUB 3 & NCX, étagères + pagination SQL). Un script dédié `benchmark_load.py` mesure la montée en charge jusqu’à **50 000 livres**.

---

## Sauvegarde, mise à jour et désinstallation

### Sauvegarde
```bash
epub-explorer-backup
# ou depuis les sources :
./epub_explorer_v1/backup.sh
```
Les sauvegardes vérifiées sont placées dans `~/.local/share/epub-explorer/backups/`.

### Mise à jour
1. Sauvegardez la base avec `epub-explorer-backup`.
2. Installez la nouvelle version du paquet `.deb` (`sudo apt install ./epub-explorer_<version>_all.deb`) ou remplacez les sources.
3. Relancez `epub-explorer-setup` (ou `./install.sh`).

### Désinstallation
```bash
# Via paquet .deb (préserve vos données utilisateur)
sudo apt remove epub-explorer

# Suppression optionnelle des données locales et du venv utilisateur
rm -rf ~/.local/share/epub-explorer ~/.config/epub-explorer
```

---

## Architecture

```text
.
├── CONTEXT.md                    # État complet du projet et feuille de route exhaustive
├── CHANGELOG.md                  # Journal des versions
├── README.md                     # Documentation principale
├── docs/assets/
│   ├── logo.png                  # Logo officiel (512×512)
│   └── screenshot-search.svg     # Capture vectorielle de l'interface
├── epub_explorer_v1/             # Projet Python / PySide6 / Debian 13 complet
│   ├── epub_explorer/            # 12 modules métier + 7 vues PySide6 + CLI + workers
│   ├── tests/                    # Suite automatisée unittest
│   ├── assets/                   # Logo et aperçu embarqués
│   ├── build_deb.sh              # Générateur reproductible du paquet .deb
│   ├── install.sh / run.sh / backup.sh
│   ├── epub-explorer.svg         # Icône vectorielle XDG
│   ├── epub-explorer.desktop     # Lanceur bureau
│   ├── requirements.txt
│   ├── CHANGELOG.md / RELEASE_NOTES.md / CONTEXT.md / README.md
│   └── sample_epubs_generator.py
├── releases/v1.0.2/
│   ├── epub-explorer_1.0.2_all.deb
│   └── SHA256SUMS
├── server.ts                     # Pont Express local vers epub_explorer.cli
└── src/                          # Interface web interactive React + Tailwind v4
```

---

## Documentation associée

- [CONTEXT.md](CONTEXT.md) — **Bilan complet de tout ce qui a été réalisé et feuille de route détaillée des étapes suivantes.**
- [CHANGELOG.md](CHANGELOG.md) — **Historique des modifications.**
- [epub_explorer_v1/RELEASE_NOTES.md](epub_explorer_v1/RELEASE_NOTES.md) — **Notes de la release 1.0.2.**
