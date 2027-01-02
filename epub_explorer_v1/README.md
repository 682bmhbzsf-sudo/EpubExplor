<div align="center">

<img src="assets/logo.png" alt="Logo EPUB Explorer" width="120" height="120" />

# EPUB Explorer

**Application desktop locale de recherche plein texte, d’indexation SQLite FTS5, de lecture sécurisée et de lecture à voix haute pour bibliothèques EPUB sur Debian 13.**

[![Version](https://img.shields.io/badge/version-1.0.5-1F5C70?style=flat-square)](CHANGELOG.md)
[![OS](https://img.shields.io/badge/OS-Debian%2013%20(Trixie)-A81D33?style=flat-square&logo=debian&logoColor=white)](#-installation)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#-installation)
[![SQLite](https://img.shields.io/badge/SQLite-FTS5%20%7C%20WAL-003B57?style=flat-square&logo=sqlite&logoColor=white)](#-fonctionnalités)
[![CI](https://github.com/682bmhbzsf-sudo/EpubExplor/actions/workflows/ci.yml/badge.svg)](https://github.com/682bmhbzsf-sudo/EpubExplor/actions/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/tests-95%20OK-2E7D32?style=flat-square)](#-tests-automatisés)
[![Voix](https://img.shields.io/badge/voix-Piper%20neuronal-7C3AED?style=flat-square)](#-voix-de-lecture-à-voix-haute-100--hors-ligne)

</div>

<div align="center">
  <img src="assets/screenshot-qt-workspace.png" alt="Espace de travail EPUB Explorer : bibliothèque, recherche et lecteur avec lecture audio" width="100%" />
  <br/><br/>
  <img src="assets/screenshot-qt-workspace-dark.png" alt="Le même espace de travail avec le thème sombre" width="100%" />
</div>

> [!NOTE]
> Fonctionne **100 % en local** : aucun serveur distant, aucun abonnement, aucune transmission de fichiers sur Internet.

---

## 📦 Installation

### 1️⃣ Depuis le paquet `.deb` *(Debian 13 — recommandé)*

```bash
# 1. Vérifier l'intégrité du paquet (si SHA256SUMS est présent)
sha256sum -c SHA256SUMS

# 2. Installer le paquet et ses dépendances système Debian
sudo apt update
sudo apt install ./epub-explorer_1.0.5_all.deb

# 3. Créer le venv utilisateur isolé (ne modifie pas les paquets Python système)
epub-explorer-setup

# 4. Lancer l'application
epub-explorer
```

### 2️⃣ Depuis les sources (environnement virtuel `.venv/`)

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

## 🔊 Voix de lecture à voix haute (100 % hors ligne)

Le lecteur lit les livres à voix haute, phrase par phrase, avec surlignage synchronisé. Tout se passe **sur votre machine** : aucun texte n'est envoyé sur Internet.

EPUB Explorer choisit automatiquement la meilleure voix disponible pour la langue sélectionnée, dans cet ordre :

| Priorité | Moteur | Rendu | Installation |
| :---: | :--- | :--- | :--- |
| 🥇 | **Piper** (modèles `.onnx`) | 🧑 Voix **neuronales**, enregistrées à partir de vraies voix humaines | `piper-tts` + un modèle par voix (voir ci-dessous) |
| 🥈 | **Speech Dispatcher** (`spd-say`) | 🤖 Voix de synthèse système | `sudo apt install speech-dispatcher` |
| 🥉 | **eSpeak NG** | 🤖 Voix robotique, très légère | `sudo apt install espeak-ng` |

Entre deux voix Piper, les modèles **`high`** sont préférés aux `medium`, puis aux `low` et `x_low`.

> [!TIP]
> Si vous n'entendez qu'une voix « d'ordinateur », c'est qu'aucune voix Piper n'est installée pour cette langue : l'application se rabat sur Speech Dispatcher ou eSpeak NG.

### 1️⃣ Installer le moteur Piper et la sortie audio

```bash
# Lecteur audio brut (aplay) et moteurs de repli
sudo apt install alsa-utils speech-dispatcher espeak-ng pipx

# Moteur Piper, isolé dans son propre environnement (ne modifie pas Python système)
pipx install piper-tts
pipx ensurepath
```

Fermez puis rouvrez votre session (ou votre terminal) pour que `~/.local/bin` soit dans le `PATH`, puis vérifiez :

```bash
piper --help
```

> [!IMPORTANT]
> Lancée depuis le menu du bureau, l'application ne trouve `piper` que si `~/.local/bin` est dans le `PATH` **de la session**. Sur Debian, c'est le cas après une reconnexion, dès que le dossier existe.

### 2️⃣ Télécharger les voix

Chaque voix se compose de **deux fichiers** à placer côte à côte : le modèle `.onnx` et sa configuration `.onnx.json`. Gardez leurs noms d'origine (`langue_RÉGION-nom-qualité.onnx`) : l'application en déduit la langue, le nom et la qualité de la voix, et lit la fréquence audio dans le `.onnx.json`.

Les voix viennent du dépôt public [`rhasspy/piper-voices`](https://huggingface.co/rhasspy/piper-voices) sur Hugging Face. Vous pouvez les **écouter avant de choisir** sur la [page d'échantillons Piper](https://rhasspy.github.io/piper-samples/).

> [!TIP]
> **Le plus simple (1.0.5)** : *Paramètres › Voix de lecture*, choisissez une voix recommandée puis cliquez sur **Télécharger**. Rien n'est téléchargé sans ce clic ; les deux fichiers viennent du dépôt `rhasspy/piper-voices` (HTTPS, Hugging Face uniquement).

En ligne de commande, créez d'abord le dossier des voix et définissez une petite fonction de téléchargement (à coller une fois dans le terminal) :

```bash
mkdir -p ~/.local/share/epub-explorer/voices

piper_voice() {  # usage : piper_voice <langue>/<langue_RÉGION>/<nom>/<qualité>/<langue_RÉGION-nom-qualité>
  local base="https://huggingface.co/rhasspy/piper-voices/resolve/main/$1"
  wget -nc -P ~/.local/share/epub-explorer/voices "$base.onnx" "$base.onnx.json"
}
```

Puis installez les voix de votre choix, langue par langue :

#### 🇫🇷 Français

| Voix | Qualité | Fréquence | Taille |
| :--- | :---: | :---: | ---: |
| `fr_FR-siwis-medium` ⭐ | medium | 22 050 Hz | ~60 Mo |
| `fr_FR-tom-medium` | medium | 44 100 Hz | ~60 Mo |

```bash
piper_voice fr/fr_FR/siwis/medium/fr_FR-siwis-medium
piper_voice fr/fr_FR/tom/medium/fr_FR-tom-medium
```

#### 🇬🇧 🇺🇸 Anglais

| Voix | Accent | Qualité | Fréquence | Taille |
| :--- | :--- | :---: | :---: | ---: |
| `en_US-lessac-high` ⭐ | américain | **high** | 22 050 Hz | ~110 Mo |
| `en_US-ryan-high` | américain | **high** | 22 050 Hz | ~115 Mo |
| `en_GB-cori-high` | britannique | **high** | 22 050 Hz | ~110 Mo |
| `en_GB-alba-medium` | britannique | medium | 22 050 Hz | ~60 Mo |

```bash
piper_voice en/en_US/lessac/high/en_US-lessac-high
piper_voice en/en_US/ryan/high/en_US-ryan-high
piper_voice en/en_GB/cori/high/en_GB-cori-high
piper_voice en/en_GB/alba/medium/en_GB-alba-medium
```

#### 🇩🇪 Allemand

| Voix | Qualité | Fréquence | Taille |
| :--- | :---: | :---: | ---: |
| `de_DE-thorsten-high` ⭐ | **high** | 22 050 Hz | ~110 Mo |
| `de_DE-thorsten-medium` | medium | 22 050 Hz | ~60 Mo |
| `de_DE-kerstin-low` | low | 16 000 Hz | ~60 Mo |
| `de_DE-ramona-low` | low | 16 000 Hz | ~60 Mo |

```bash
piper_voice de/de_DE/thorsten/high/de_DE-thorsten-high
piper_voice de/de_DE/thorsten/medium/de_DE-thorsten-medium
piper_voice de/de_DE/kerstin/low/de_DE-kerstin-low
piper_voice de/de_DE/ramona/low/de_DE-ramona-low
```

#### 🇪🇸 🇲🇽 Espagnol

| Voix | Variante | Qualité | Fréquence | Taille |
| :--- | :--- | :---: | :---: | ---: |
| `es_ES-davefx-medium` ⭐ | Espagne | medium | 22 050 Hz | ~60 Mo |
| `es_MX-claude-high` | Mexique | **high** | 22 050 Hz | ~60 Mo |
| `es_MX-ald-medium` | Mexique | medium | 22 050 Hz | ~60 Mo |

```bash
piper_voice es/es_ES/davefx/medium/es_ES-davefx-medium
piper_voice es/es_MX/claude/high/es_MX-claude-high
piper_voice es/es_MX/ald/medium/es_MX-ald-medium
```

> [!NOTE]
> En espagnol, `es_MX-claude-high` (accent mexicain) sera choisie par défaut parce qu'elle est en qualité `high`. Pour un accent d'Espagne, sélectionnez `Davefx (medium)` dans la liste des voix.

#### 🇮🇹 Italien

| Voix | Qualité | Fréquence | Taille |
| :--- | :---: | :---: | ---: |
| `it_IT-paola-medium` ⭐ | medium | 22 050 Hz | ~60 Mo |

```bash
piper_voice it/it_IT/paola/medium/it_IT-paola-medium
```

⭐ = voix recommandée pour commencer. Les tailles et fréquences ont été relevées sur le dépôt `rhasspy/piper-voices` le 31/12/2026.

### 3️⃣ Utiliser les voix dans le lecteur

1. Ouvrez un livre dans le **Lecteur**.
2. La **langue** de lecture suit celle du livre (option dans les Paramètres) ; vous pouvez la changer dans la barre audio. La voix et la vitesse choisies sont mémorisées pour chaque langue.
3. Cliquez sur **↻** pour actualiser la liste des voix (ou relancez l'application) : les voix Piper apparaissent sous la forme `Lessac (high) — Piper neuronal [en-US]`.
4. Cliquez sur **▶ Lire**. Le bouton **Suivi** affiche le panneau des phrases : un clic sur une phrase reprend la lecture à cet endroit.

### 🧩 Bon à savoir

- **Dossiers lus** : `~/.local/share/epub-explorer/voices` et, pour compatibilité, `~/.local/share/LibreLector/voices`.
- **Voix multi-locuteurs** (1.0.5) : chaque locuteur d'un modèle (`fr_FR-upmc-medium`, `es_ES-sharvard-medium`…) apparaît comme une voix à part, par exemple `Upmc · Jessica` (12 locuteurs au plus par modèle).
- **Fréquence audio** : chaque modèle est lu à sa propre fréquence (16 000, 22 050 ou 44 100 Hz), lue dans son `.onnx.json`. Sans ce fichier, la voix est lue à 22 050 Hz et peut sembler accélérée ou ralentie.
- **Licences** : chaque voix a sa propre licence (voir le fichier `MODEL_CARD` de la voix sur Hugging Face). Vérifiez-la avant toute diffusion d'enregistrements.
- **Supprimer une voix** : *Paramètres › Voix de lecture › Supprimer la voix…* (les deux fichiers partent à la corbeille), ou effacez-les à la main puis cliquez sur **↻**.
- **Espace disque** : de 25 à 130 Mo par voix.

### 🛠️ Dépannage audio

| Symptôme | Cause probable | Solution |
| :--- | :--- | :--- |
| « Aucune voix locale » | Ni Piper, ni Speech Dispatcher, ni eSpeak NG | Suivre l'étape 1️⃣ |
| Seulement des voix robotiques | Aucune voix Piper pour la langue choisie | Télécharger une voix (étape 2️⃣), puis **↻** |
| Les voix Piper n'apparaissent pas | `piper` introuvable dans le `PATH` de la session, ou pas de lecteur audio | `which piper aplay` ; se reconnecter après `pipx ensurepath` ; `sudo apt install alsa-utils` |
| Voix accélérée, ralentie ou trop aiguë | `.onnx.json` absent ou renommé | Télécharger aussi le `.onnx.json`, avec exactement le même nom que le `.onnx` |
| Lecture hachée, ligne par ligne | EPUB converti depuis un PDF, avec une version antérieure à 1.0.2 | Mettre à jour en 1.0.2 ou plus : les lignes coupées par la mise en page sont recollées en phrases |

---

## ⌨️ Commandes & scripts

| Commande / Script | Rôle |
| :--- | :--- |
| `epub-explorer` / `./run.sh` | Lance l’interface graphique **PySide6** |
| `epub-explorer-setup` / `./install.sh` | Crée/met à jour l’environnement virtuel Python isolé |
| `epub-explorer-cli` | Interface CLI JSON (stdlib Python 3) |
| `epub-explorer-backup` / `./backup.sh` | Sauvegarde SQLite en ligne vérifiée (`PRAGMA integrity_check`) |
| `./build_deb.sh [dossier_sortie]` | Construit le paquet Debian `epub-explorer_1.0.5_all.deb` et `SHA256SUMS` |

---

## 🧪 Tests automatisés

```bash
# Avec le venv installé
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests   # 95 réussis, 5 ignorés (1.0.5)

# Ou avec Python 3 système (moteur stdlib compatible)
PYTHONPATH=. python3 -m unittest discover -s tests -v

# Benchmark de montée en charge (100 à 50 000 livres)
PYTHONPATH=. python3 benchmark_load.py --counts 100 1000 10000 50000 --with-real-scan 100
```

L’intégration continue GitHub Actions (`../.github/workflows/ci.yml`) rejoue à chaque push : compilation, `ruff`, `pytest` hors écran (jugé sur le rapport JUnit, car Qt WebEngine provoque une erreur de segmentation à la fermeture), construction du `.deb`, `lintian` (0 erreur, 0 avertissement) ; et pour l’atelier web `npm ci`, lint, tests et build.

---

## 💾 Sauvegarde, mise à jour et désinstallation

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

## ✨ Fonctionnalités

- Détection des volumes internes/externes sous Linux (`/proc/mounts` + `lsblk`).
- Parcours récursif résilient (espaces, accents, exclusions, refus des systèmes de fichiers virtuels `/proc`, `/sys`, `/dev`, etc., protection contre les boucles de liens symboliques et erreurs de permissions, pause/reprise, statuts `completed`/`partial`/`failed`/`cancelled` préservant les livres des dossiers inaccessibles).
- Extraction EPUB 2 et EPUB 3 (métadonnées dont `dc:description`, `page-list` EPUB 3 / NCX, table des matières, chapitres ordonnés selon le *spine*, protection ZIP-bomb, *path traversal* et refus des DRM).
- Base SQLite persistante v3 en mode WAL (`books`, `locations`, `chapters`, `favorites`, `reading_history`, `scan_history`, `scan_errors`, `scan_queue`, `chapter_embeddings`, `schema_migrations`, `chapters_fts`), verrou `RLock`, `busy_timeout = 30s`, sauvegarde pré-migration automatique.
- Indexation incrémentale via SHA-256 par lots avec file persistante `scan_queue` et reprise après interruption (nouveau, inchangé, modifié, déplacé, doublon, absent uniquement sur parcours réussi du dossier parent).
- Moteur de recherche FTS5 (`unicode61 remove_diacritics 2`, classement BM25, modes tous les mots / expression exacte / au moins un mot / booléen `AND`/`OR`/`NOT`, filtres auteur/titre/langue/volume/statut, tri, groupement par livre, navigation entre occurrences d’un chapitre sans re-recherche FTS5, pagination, extraits surlignés).
- Bibliothèque avec étagères paginées SQL, filtres disque/volume, dossier et doublons (badge `Doublon ×N`).
- Lecteur EPUB intégré sandboxé (JavaScript désactivé, réseau bloqué, schéma local `epub://`, mode Auto/Original/Texte adapté, table des matières, taille du texte, thèmes, plein écran, persistance de la progression réelle de lecture et lecture audio locale hors ligne Piper / Speech Dispatcher / eSpeak NG).
- Sauvegarde en ligne SQLite atomique (`PRAGMA integrity_check`) et restauration vérifiée (`epub-explorer-cli restore`).
- Interface 1.0.3 : espace de travail à trois zones (Bibliothèque | Résultats | Lecteur), style Fusion, icônes vectorielles, barre du lecteur en groupes, logo de l’application dans le dock (identifiant de bureau `epub-explorer`).
- Lecture à voix haute par phrases entières (y compris EPUB issus d’un PDF), voix Piper `high` préférées, fréquence audio propre à chaque voix.
- **1.0.5** :
  - thème Clair / Sombre / Système ; raccourcis clavier (`F1` pour la liste) ;
  - fenêtre dès 888 px de large ; disposition des zones mémorisée ;
  - voix gérées dans les Paramètres (liste, suppression, téléchargement à la demande, voix multi-locuteurs), langue choisie d’après le livre, voix et vitesse mémorisées par langue ;
  - ordre de lecture des pages issues d’un PDF (colonnes, légendes, notes) et surlignage de la phrase entière ;
  - fichiers introuvables relocalisables, filtres éditeur et année, export des favoris (Markdown / CSV / JSON), polices obscurcies (IDPF / Adobe), option de suivi des liens symboliques, page de manuel `epub-explorer(1)`.

## 🧭 Feuille de route

Voir le détail exhaustif dans [CONTEXT.md](CONTEXT.md).

## ⚠️ Limitations connues

- Les livres protégés par DRM sont volontairement ignorés et signalés comme non pris en charge.
- Les fichiers EPUB dépassant 250 Mio ou présentant un ratio de compression suspect sont rejetés par sécurité.
- 1.0.5 : sur un grand écran, un redimensionnement direct de la fenêtre à 1024 px (aimantation, mosaïque) s’arrête vers 1045 px ; corrigé pour la prochaine version.
- Les modèles Piper de plus de 12 locuteurs (`libritts`) n’exposent que leurs 12 premiers locuteurs.
- Pages issues d’un PDF : les nuages de mots et schémas de texte sont écartés de la lecture à voix haute ; les ligatures dessinées par une police privée (« ff », « fi ») peuvent apparaître comme une espace.
- La recherche sémantique locale est optionnelle (`requirements-semantic.txt`, `docs/SEMANTIC_SEARCH.md`) et n’effectue **aucun téléchargement automatique** (`local_files_only=True`). Sans `sentence-transformers` ni modèle local, le moteur bascule proprement sur FTS5.
