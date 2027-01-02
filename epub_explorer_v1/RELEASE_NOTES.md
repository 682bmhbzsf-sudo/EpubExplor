# EPUB Explorer 1.0.6 — Fenêtre aimantée et paquet propre

**Date :** 2027-01-02  
**Paquet Debian :** `epub-explorer_1.0.6_all.deb`  
**Cible :** Debian 13 (Trixie) — compatible Python 3.11+

Mise à jour corrective de la 1.0.5 (aucune migration de base, données utilisateur conservées) :

- **fenêtre aimantée sur une moitié d'écran** (ou redimensionnée d'un coup à 1024 px) : elle passe directement en barre latérale compacte, au lieu de rester bloquée vers 1045 px sur un grand écran ;
- **paquet sans avertissement lintian** : journal `changelog.gz`, script `prerm` vide retiré, description à 80 colonnes ;
- intégration continue GitHub Actions vérifiée, lintian bloquant.

Mise à jour d'une installation 1.0.x :

```bash
sudo apt install ./epub-explorer_1.0.6_all.deb
```

L'environnement virtuel existant (`~/.local/share/epub-explorer/venv`) reste valable : `requirements.txt` est inchangé.

---

# EPUB Explorer 1.0.5 — Thème sombre et voix à la carte

**Date :** 2027-01-01  
**Paquet Debian :** `epub-explorer_1.0.5_all.deb`  
**Cible :** Debian 13 (Trixie) — compatible Python 3.11+

Mise à jour de la 1.0.4 (aucune migration de base, données utilisateur conservées) :

- **thème sombre** (Clair / Sombre / Système) et **raccourcis clavier** (F1 pour la liste) ;
- **voix gérées dans les Paramètres** : liste, suppression, téléchargement à la demande de 16 voix, voix multi-locuteurs, langue choisie d'après le livre, voix et vitesse mémorisées par langue ;
- **livres issus d'un PDF lus dans le bon ordre** (colonnes, légendes et notes écartées) et **phrase entière surlignée** pendant la lecture ;
- fenêtre utilisable dès 888 px de large, disposition des zones mémorisée ;
- livres déplacés relocalisables, filtres éditeur et année, export des favoris (Markdown, CSV, JSON), polices obscurcies affichées ;
- page de manuel `man epub-explorer`.

Mise à jour d'une installation 1.0.x :

```bash
sudo apt install ./epub-explorer_1.0.5_all.deb
```

L'environnement virtuel existant (`~/.local/share/epub-explorer/venv`) reste valable : `requirements.txt` est inchangé.

---

# EPUB Explorer 1.0.4 — Voix à la bonne vitesse

**Date :** 2027-01-01  
**Paquet Debian :** `epub-explorer_1.0.4_all.deb`  
**Cible :** Debian 13 (Trixie) — compatible Python 3.11+

Mise à jour corrective de la 1.0.3 (aucune migration de base, données utilisateur conservées) :

- chaque voix Piper est lue à sa propre fréquence (16 000, 22 050 ou 44 100 Hz) : plus de voix accélérée ou ralentie ;
- Piper installé dans `~/.local/bin` (par `pipx`) est trouvé même quand l'application est lancée depuis le menu du bureau ;
- documentation complète des voix (français, anglais, allemand, espagnol, italien) dans le README.

Mise à jour d'une installation 1.0.x :

```bash
sudo apt install ./epub-explorer_1.0.4_all.deb
```

L'environnement virtuel existant (`~/.local/share/epub-explorer/venv`) reste valable : `requirements.txt` est inchangé.

---

# EPUB Explorer 1.0.3 — Nouvelle interface

**Date :** 2026-12-31  
**Paquet Debian :** `epub-explorer_1.0.3_all.deb`  
**Cible :** Debian 13 (Trixie) — compatible Python 3.11+

Mise à jour de la 1.0.2 (aucune migration de base, données utilisateur conservées) :

- interface modernisée : icônes, contrôles harmonisés, barre du lecteur en groupes ;
- le dock affiche le logo d'EPUB Explorer au lieu de celui de Python ;
- les voix Piper de niveau « high » sont choisies par défaut.

Mise à jour d'une installation 1.0.x :

```bash
sudo apt install ./epub-explorer_1.0.3_all.deb
```

L'environnement virtuel existant (`~/.local/share/epub-explorer/venv`) reste valable : `requirements.txt` est inchangé.

---

# EPUB Explorer 1.0.2 — Lecture vocale fluide

**Date :** 2026-12-31  
**Paquet Debian :** `epub-explorer_1.0.2_all.deb`  
**Cible :** Debian 13 (Trixie) — compatible Python 3.11+

Mise à jour corrective de la 1.0.1 (aucune migration de base, données utilisateur conservées) :

- lecture vocale par phrases entières sur les EPUB convertis depuis un PDF, au lieu d'une pause à chaque fin de ligne ;
- exposants détachés recollés (« XIVe siècle », « 40es rugissants ») ;
- surlignage de la phrase lue retrouvé dans ces mises en page.

Mise à jour d'une installation 1.0.x :

```bash
sudo apt install ./epub-explorer_1.0.2_all.deb
```

L'environnement virtuel existant (`~/.local/share/epub-explorer/venv`) reste valable : `requirements.txt` est inchangé.

---

# EPUB Explorer 1.0.1 — Corrections P2

**Date :** 2026-12-31  
**Paquet Debian :** `epub-explorer_1.0.1_all.deb`  
**Cible :** Debian 13 (Trixie) — compatible Python 3.11+

Mise à jour corrective de la 1.0.0 (aucune migration de base, données utilisateur conservées) :

- surlignage du lecteur insensible aux accents, cohérent avec la recherche FTS5 ;
- espace de travail à trois zones simultanées : Bibliothèque | Résultats | Lecteur ;
- correction du démarrage de l'interface PySide6 (argument `local_files_only`).

Mise à jour d'une installation 1.0.0 :

```bash
sudo apt install ./epub-explorer_1.0.1_all.deb
```

L'environnement virtuel existant (`~/.local/share/epub-explorer/venv`) reste valable : `requirements.txt` est inchangé.

---

# EPUB Explorer 1.0.0 — Première release

**Date :** 2026-12-28  
**Paquet Debian :** `epub-explorer_1.0.0_all.deb`  
**Cible :** Debian 13 (Trixie) — compatible Python 3.11+

## Installation rapide du paquet `.deb`

```bash
sudo apt install ./epub-explorer_1.0.0_all.deb
```

Puis, en tant qu’utilisateur normal (afin de créer l’environnement virtuel isolé sans modifier les paquets système Debian) :

```bash
epub-explorer-setup
epub-explorer
```

## Commandes fournies

- `epub-explorer` : lance l’interface graphique PySide6.
- `epub-explorer-setup` : crée ou met à jour `~/.local/share/epub-explorer/venv` avec `requirements.txt`.
- `epub-explorer-cli` : interface en ligne de commande JSON (fonctionne immédiatement avec Python 3 système).
- `epub-explorer-backup` : sauvegarde cohérente en ligne de la base SQLite avec contrôle `PRAGMA integrity_check`.

## Contenu vérifié

- **28 suites `unittest` réussies (0 erreur)** couvrant : blocage des systèmes de fichiers virtuels (`/proc`, `/sys`, `/dev`, etc.), extraction EPUB 2/3 et `page-list`, sécurité archive/DRM, indexation incrémentale et reprise persistante `scan_queue` (y compris entrées `processing`), préservation lors des scans partiels/échoués/tronqués, échappement `LIKE`, 8 requêtes FTS5 d’acceptation + `dc:description`, navigation entre occurrences d’un chapitre, filtres volume/dossier/doublons et étagères paginées, volumes déconnectés, favoris, position de lecture réelle, rendu lecteur (CSS/SVG/fixed-layout), TTS, sauvegardes pré-migration et restauration intégrale vérifiée.
- **Montée en charge mesurée** via `benchmark_load.py` (100, 1 000, 10 000 et 50 000 livres synthétiques + scan réel de 100 EPUB ZIP).
- Serveur Express local écoutant sur `127.0.0.1` par défaut (avec protection d’origine et jeton `EPUB_EXPLORER_API_TOKEN` optionnel pour tout accès réseau).
- Aucun appel réseau requis pour le cœur desktop, aucune télémétrie, aucun modèle téléchargé automatiquement.
- **Recherche sémantique locale (optionnelle)** : architecture vectorielle `chapter_embeddings` + fusion hybride RRF + `SentenceTransformersProvider` (`local_files_only=True`) intégrée ; modèle neuronal multilingue non exécuté dans le conteneur sans `sentence-transformers`/`numpy`. Voir `docs/SEMANTIC_SEARCH.md`.
