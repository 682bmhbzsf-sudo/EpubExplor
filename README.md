<div align="center">

<img src="docs/assets/logo.png" alt="Logo EPUB Explorer" width="128" height="128" />

# EPUB Explorer

**Recherche plein texte locale, indexation SQLite FTS5, lecture sécurisée et lecture à voix haute de bibliothèques EPUB pour Debian 13.**

[![Version](https://img.shields.io/badge/version-1.0.5-1F5C70?style=flat-square)](CHANGELOG.md)
[![OS](https://img.shields.io/badge/OS-Debian%2013%20(Trixie)-A81D33?style=flat-square&logo=debian&logoColor=white)](#-installation)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#-installation)
[![Qt](https://img.shields.io/badge/PySide6-Qt%206-41CD52?style=flat-square&logo=qt&logoColor=white)](#-aperçu)
[![SQLite](https://img.shields.io/badge/SQLite-FTS5%20%7C%20WAL-003B57?style=flat-square&logo=sqlite&logoColor=white)](#-architecture)
[![CI](https://github.com/682bmhbzsf-sudo/EpubExplor/actions/workflows/ci.yml/badge.svg)](https://github.com/682bmhbzsf-sudo/EpubExplor/actions/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/tests-95%20OK-2E7D32?style=flat-square)](#-tests-automatisés)
[![Voix](https://img.shields.io/badge/voix-Piper%20neuronal-7C3AED?style=flat-square)](#-voix-de-lecture-à-voix-haute-100--hors-ligne)
[![Local](https://img.shields.io/badge/100%25-Local%20%26%20Hors%20ligne-334155?style=flat-square)](#-sécurité-et-confidentialité)

[📦 Installation](#-installation) •
[🖼️ Aperçu](#-aperçu) •
[🔊 Voix](#-voix-de-lecture-à-voix-haute-100--hors-ligne) •
[✨ Fonctionnalités](#-fonctionnalités) •
[⌨️ Commandes](#️-commandes-fournies) •
[🏗️ Architecture](#-architecture) •
[🧭 Contexte & feuille de route](CONTEXT.md) •
[📝 Changelog](CHANGELOG.md)

</div>

---

## 🖼️ Aperçu

<div align="center">
  <img src="docs/assets/screenshot-qt-workspace.png" alt="Espace de travail d'EPUB Explorer : bibliothèque, recherche plein texte et lecteur avec lecture audio et suivi des phrases" width="100%" />
  <br/>
  <sub>Espace de travail à trois zones (Bibliothèque · Résultats · Lecteur) avec lecture à voix haute et suivi des phrases — interface PySide6 1.0.5, thème clair.</sub>
  <br/><br/>
  <img src="docs/assets/screenshot-qt-workspace-dark.png" alt="Le même espace de travail avec le thème sombre" width="100%" />
  <br/>
  <sub>Thème sombre (Paramètres › Apparence : Clair, Sombre ou Système).</sub>
</div>

> [!NOTE]
> **EPUB Explorer** fonctionne intégralement en local : aucun serveur distant, aucun abonnement, aucune télémétrie et aucune transmission de fichiers sur Internet.

---

## 📦 Installation

### Option 1 — Paquet Debian 13 (`.deb`) *(recommandé)*

> [!IMPORTANT]
> Le paquet `.deb` ne modifie **jamais** les paquets Python système de Debian. Chaque utilisateur crée son environnement virtuel isolé avec `epub-explorer-setup`.

1. **Récupérer le paquet** `epub-explorer_1.0.5_all.deb` et son `SHA256SUMS` dans [`releases/v1.0.5/`](releases/v1.0.5/), ou le reconstruire :
   ```bash
   ./epub_explorer_v1/build_deb.sh releases/v1.0.5
   ```
2. **Vérifier l'empreinte SHA-256** :
   ```bash
   cd releases/v1.0.5 && sha256sum -c SHA256SUMS
   # Attendu : epub-explorer_1.0.5_all.deb: Réussi (ou OK)
   ```
3. **Installer le paquet** et ses dépendances système (Python 3, venv, bibliothèques Qt WebEngine) :
   ```bash
   sudo apt update
   sudo apt install ./epub-explorer_1.0.5_all.deb
   ```
4. **Créer l'environnement virtuel Python utilisateur** (sans `sudo`, une seule fois) :
   ```bash
   epub-explorer-setup
   ```
5. **Lancer l'application** : `epub-explorer`, ou depuis le menu des applications (**EPUB Explorer**).
6. *(Facultatif, recommandé)* **Installer des voix humaines** pour la lecture à voix haute : voir [🔊 Voix](#-voix-de-lecture-à-voix-haute-100--hors-ligne).

> [!TIP]
> Mise à jour depuis une version 1.0.x : `sudo apt install ./epub-explorer_<version>_all.deb` suffit. Votre bibliothèque, vos favoris, votre historique et votre environnement virtuel sont conservés.

### Option 2 — Depuis les sources (venv isolé)

1. **Dépendances système Debian 13** :
   ```bash
   sudo apt update
   sudo apt install -y \
     python3 python3-venv python3-pip \
     libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 \
     libnss3 libnspr4 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 \
     libcups2 libdrm2 libgbm1 libasound2t64 libxcomposite1 \
     libxdamage1 libxfixes3 libxrandr2 libpango-1.0-0 libcairo2
   ```
2. **Environnement virtuel local `.venv/`** :
   ```bash
   cd epub_explorer_v1
   chmod +x install.sh run.sh backup.sh build_deb.sh
   ./install.sh
   ```
3. **Lancer** : `./run.sh`

> [!NOTE]
> Si Qt WebEngine n'est pas disponible sur une architecture, le lecteur bascule automatiquement sur `QTextBrowser` (toujours sans exécution JavaScript).

### Option 3 — Atelier web interactif (Express + React)

Studio web local branché sur le même moteur Python / SQLite FTS5 (`epub_explorer.cli`) :

```bash
npm install
npm run dev
# http://localhost:3000 (écoute sur 127.0.0.1 par défaut)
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

## ✨ Fonctionnalités

### 🖥️ Interface desktop (PySide6)

- **Espace de travail à trois zones simultanées** — Bibliothèque | Résultats | Lecteur — avec séparateurs redimensionnables, repli/réouverture de chaque zone, maximisation du lecteur et réinitialisation de la disposition.
- **Design 1.0.3** : style Fusion, palette et feuille de style centralisées, icônes vectorielles au trait, contrôles de hauteur uniforme, barre du lecteur organisée en groupes qui passent à la ligne en zone étroite.
- **Thème Clair / Sombre / Système** (1.0.5), appliqué sans redémarrer ; en mode Système, il suit le réglage du bureau.
- **Raccourcis clavier** : `Ctrl+K` recherche, `Ctrl+F` recherche dans le livre, `←` / `→` chapitres, `Espace` lire / pause, `Échap`, `F11` plein écran, `Ctrl+` / `Ctrl−` taille du texte, `Ctrl+1/2/3` zones, `F1` liste complète.
- **Fenêtre dès 888 px de large** (barre latérale réduite aux icônes sous 1180 px) ; largeurs et zones repliées **mémorisées** entre deux sessions.
  > [!NOTE]
  > En 1.0.5, sur un grand écran, un redimensionnement direct à 1024 px (aimantation, mosaïque) s'arrêtait vers 1045 px ; corrigé dans la prochaine version (la souris fonctionnait déjà).
- **Logo de l'application** affiché dans le dock et le sélecteur de fenêtres (identifiant de bureau `epub-explorer`, Wayland et X11).
- 7 rubriques : *Recherche*, *Bibliothèque*, *Disques et indexation*, *Lecteur*, *Favoris*, *Historique*, *Paramètres*.

### 🔍 Indexation et recherche

- **Détection des disques Linux** : volumes internes et externes (`/proc/mounts`, `lsblk`), volumes déconnectés conservés en base, refus des systèmes de fichiers virtuels (`/proc`, `/sys`, `/dev`, `/run/user`, `/snap`…).
- **Parcours récursif résilient** : `.epub` / `.EPUB`, espaces et accents, exclusions configurables, anti-boucles sur liens symboliques, erreurs de permissions cliquables, pause / reprise / annulation, statuts `completed` / `partial` / `failed` / `cancelled`.
- **Extraction EPUB 2 & 3** : titre, auteur(s), éditeur, langue, date, ISBN, `dc:description`, table des matières NAV / NCX, `page-list`, chapitres dans l'ordre du *spine*.
- **Indexation incrémentale SHA-256 par lots** avec file persistante `scan_queue` et reprise après interruption : nouveaux, inchangés, modifiés, déplacés, doublons, absents (jamais supprimés automatiquement).
- **SQLite FTS5** (`unicode61 remove_diacritics 2`, BM25) : *Tous les mots*, *Expression exacte*, *Au moins un mot*, *Booléen* (`AND` / `OR` / `NOT` / `-mot`), filtres auteur / titre / langue / volume / dossier / statut / doublons, tri, regroupement par livre, navigation entre occurrences d'un chapitre, pagination côté base.
- **Recherche sémantique & hybride (optionnelle)** : `sentence-transformers` strictement local (`local_files_only=True`), fusion RRF BM25 + cosinus. Voir [SEMANTIC_SEARCH.md](epub_explorer_v1/docs/SEMANTIC_SEARCH.md).

### 📖 Lecteur

- Lecteur **Qt WebEngine sandboxé** (JavaScript désactivé, réseau bloqué, schéma local `epub://`), repli `QTextBrowser`.
- Modes **Auto / Original / Texte adapté** (atlas et pages fixes détectés), zoom et ajustement à la largeur, thèmes *Papier* / *Sépia* / *Sombre*, taille du texte, plein écran, recherche dans le livre.
- **Surlignage insensible aux accents** (`liberte` ↔ `liberté`), cohérent avec FTS5.
- **Polices obscurcies** (IDPF, Adobe) affichées correctement ; les fichiers protégés par DRM restent refusés.
- **Progression réelle** sauvegardée et reprise (chapitre, défilement, phrase lue).

### 🔊 Lecture à voix haute

- Voix **Piper neuronales** prioritaires, puis Speech Dispatcher et eSpeak NG ; modèles `high` préférés.
- **Phrases entières**, y compris sur les EPUB convertis depuis un PDF : ordre de lecture reconstitué d'après la mise en page (colonnes, légendes et notes écartées), lignes recollées, exposants `XIVe` / `40es` rattachés, abréviations françaises respectées (`M.`, `Dr.`, `cf.`, `J.-C.`).
- **Surlignage de la phrase entière** dans la page (même à cheval sur plusieurs blocs, sans activer le JavaScript du livre) et panneau **Suivi** cliquable, vitesse de 0,75× à 2×, passage automatique au chapitre suivant.
- Fréquence audio propre à chaque voix (16 / 22,05 / 44,1 kHz).

### ⭐ Bibliothèque, favoris et maintenance

- Étagères (*Tous*, *Récents*, *En cours*, *Terminés*, *Favoris*, *Non lus*, *Ajoutés récemment*), marquage terminé / en cours, badge `Doublon ×N`.
- Favoris avec saut direct au passage, **export Markdown / CSV / JSON**, historique de lecture.
- Filtres **éditeur** et **année de publication**, tri par date de publication.
- **Fichiers introuvables** : un livre déplacé ou renommé se relocalise (même empreinte SHA-256) ou se retire de la base.
- `PRAGMA integrity_check`, reconstruction FTS5, sauvegarde atomique vérifiée (automatique avant toute migration) et restauration vérifiée.

---

## ⌨️ Commandes fournies

| Commande | Rôle |
| :--- | :--- |
| `epub-explorer` | Lance l'interface desktop **PySide6** depuis le venv utilisateur |
| `epub-explorer-setup` | Crée ou met à jour `~/.local/share/epub-explorer/venv` |
| `epub-explorer-cli` | Interface CLI JSON (stdlib Python 3, utilisable sans venv) |
| `epub-explorer-backup` | Sauvegarde SQLite en ligne (compatible WAL) + `PRAGMA integrity_check` |

```bash
# Détecter les volumes Linux montés
epub-explorer-cli volumes

# Scanner un dossier et indexer en incrémental
epub-explorer-cli --db ~/.local/share/epub-explorer/library.db scan --path ~/Livres

# Recherche insensible aux accents et à la casse
epub-explorer-cli --db ~/.local/share/epub-explorer/library.db search --query "bibliotheque" --mode all
```

---

## 🔒 Sécurité et confidentialité

- Contenus EPUB traités comme **non fiables** : JavaScript désactivé (Qt WebEngine et `<iframe sandbox="">`), CSP stricte, requêtes réseau externes et accès arbitraire aux fichiers locaux bloqués.
- **Archives ZIP malveillantes** : 250 Mio max par EPUB, 10 000 entrées, 25 Mio par entrée, 500 Mio décompressés, ratio anti zip-bomb, rejet des chemins `..` ou absolus.
- **DRM refusés** : détection de `META-INF/encryption.xml` sans tentative de contournement (seule l'obfuscation standard des polices est tolérée).
- Requêtes SQLite 100 % paramétrées, compilateur FTS5 sûr, commandes externes (Piper, `aplay`, `spd-say`, `espeak-ng`) sans shell, avec séparateur `--`.
- Atelier web : écoute sur `127.0.0.1` par défaut, jeton `EPUB_EXPLORER_API_TOKEN` obligatoire hors boucle locale.

---

## 🧪 Tests automatisés

```bash
cd epub_explorer_v1
QT_QPA_PLATFORM=offscreen ~/.local/share/epub-explorer/venv/bin/python -m pytest -q tests
# ou, sans PySide6 (les tests d'interface sont alors ignorés) :
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

**95 tests réussis, 5 ignorés** (version 1.0.5) :

| Fichier | Contenu |
| :--- | :--- |
| `test_epub_explorer.py` | 28 suites : détection, métadonnées, sécurité ZIP/DRM, incrémental, FTS5, lecteur, TTS, scans partiels, sauvegardes, sémantique, étagères, `scan_queue`… |
| `test_highlight_accents.py` | 14 tests de surlignage insensible aux accents |
| `test_workspace_ui.py` | 17 tests d'interface hors écran (trois zones, redimensionnement, plein écran, thème, disposition mémorisée, raccourcis) |
| `test_voices.py` | 10 tests : voix multi-locuteurs, catalogue, téléchargement sûr, langue et voix mémorisées |
| `test_pdf_layout.py` | 7 tests d'ordre de lecture des pages pdf2htmlEX et de surlignage isolé |
| `test_robustness.py` | 9 tests : polices obscurcies, export des favoris, requête NFD, filtres, relocalisation |
| `test_tts_line_fragments.py` | 5 tests de découpage en phrases des EPUB issus d'un PDF |
| `test_app_identity.py` | 2 tests d'identité de bureau (logo, `StartupWMClass`) |

Côté web : `npm run lint` (TypeScript) et `npm run test:ui-logic`.

### 🤖 Intégration continue

Chaque push et chaque pull request lancent [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (GitHub Actions, Ubuntu 24.04) :

| Tâche | Étapes |
| :--- | :--- |
| **Application de bureau** (Python 3.12) | bibliothèques Qt système, `pip install -r requirements.txt`, compilation, `ruff` (erreurs `F`), `pytest` hors écran jugé sur le rapport JUnit, construction du `.deb` et vérification de la page de manuel, `lintian` (0 erreur, 0 avertissement), paquet joint comme artefact |
| **Atelier web** (Node 22) | `npm ci`, `npm run lint`, `npm run test:ui-logic`, `npm run build` |

> [!NOTE]
> La suite `pytest` provoque une erreur de segmentation **après** son rapport (fermeture de Qt WebEngine hors écran). La CI lit donc le rapport JUnit plutôt que le code de sortie. Le script `benchmark_load.py` mesure la montée en charge jusqu'à **50 000 livres**.

---

## 💾 Sauvegarde, mise à jour et désinstallation

```bash
# Sauvegarde vérifiée (dans ~/.local/share/epub-explorer/backups/)
epub-explorer-backup

# Mise à jour : sauvegarder, puis installer le nouveau paquet
sudo apt install ./epub-explorer_<version>_all.deb

# Désinstallation (vos données sont conservées)
sudo apt remove epub-explorer

# Suppression optionnelle des données locales, du venv et des voix
rm -rf ~/.local/share/epub-explorer ~/.config/epub-explorer ~/.cache/epub-explorer
```

---

## 🏗️ Architecture

```text
.
├── CONTEXT.md                    # Mémoire du projet : réalisé + feuille de route complète
├── CHANGELOG.md                  # Journal des versions
├── README.md                     # Ce document
├── RAPPORT_CORRECTIONS_P2.md     # Rapport détaillé des corrections P2 (1.0.1)
├── .github/workflows/ci.yml      # Intégration continue (bureau + web)
├── docs/assets/                  # Logo, captures (Qt 1.0.5 clair et sombre, SVG historique)
├── epub_explorer_v1/             # Application Python / PySide6 / Debian 13
│   ├── epub_explorer/            # Modules métier, CLI, moteur TTS, workers
│   │   └── ui/                   # Vues PySide6, thème, icônes, composants partagés
│   │       ├── theme.py          # Jetons de design, palette, feuille de style
│   │       ├── icons.py          # Icônes vectorielles teintées + logo embarqué
│   │       ├── widgets.py        # Boutons à icône et groupes de barre d'outils
│   │       └── assets/           # epub-explorer.svg (logo de fenêtre)
│   ├── docs/                     # epub-explorer.1 (page de manuel), SEMANTIC_SEARCH.md
│   ├── tests/                    # Suite automatisée (unittest / pytest)
│   ├── build_deb.sh              # Générateur reproductible du paquet .deb
│   ├── install.sh / run.sh / backup.sh
│   ├── epub-explorer.desktop     # Lanceur bureau (installation depuis les sources)
│   └── CHANGELOG.md / RELEASE_NOTES.md / CONTEXT.md / README.md
├── releases/v1.0.x/              # Paquets .deb publiés + SHA256SUMS
├── server.ts                     # Pont Express local vers epub_explorer.cli
└── src/                          # Atelier web React + Tailwind v4
```

---

## 📚 Documentation associée

- 🧭 [CONTEXT.md](CONTEXT.md) — bilan complet de ce qui a été réalisé et feuille de route détaillée.
- 📝 [CHANGELOG.md](CHANGELOG.md) — historique des modifications.
- 🚀 [RELEASE_NOTES.md](epub_explorer_v1/RELEASE_NOTES.md) — notes de la release 1.0.5.
- 🧠 [SEMANTIC_SEARCH.md](epub_explorer_v1/docs/SEMANTIC_SEARCH.md) — recherche sémantique locale optionnelle.
- 🩹 [RAPPORT_CORRECTIONS_P2.md](RAPPORT_CORRECTIONS_P2.md) — corrections P2 (surlignage, trois zones).
