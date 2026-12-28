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

- 9 suites `unittest` réussies (0 erreur) couvrant l’extraction EPUB 2/3, la sécurité archive/DRM, l’indexation incrémentale, FTS5 exact/sans accents/booléen, les doublons, les volumes déconnectés, les favoris, la position de lecture et les sauvegardes.
- Aucun appel réseau, aucune télémétrie, aucun modèle téléchargé automatiquement.
- La recherche sémantique reste volontairement reportée après la V1 (interface abstraite préparée uniquement).
