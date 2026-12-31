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

- 14 suites `unittest` réussies (0 erreur) couvrant l’extraction EPUB 2/3, la sécurité archive/DRM, l’indexation incrémentale, la préservation lors des scans partiels/échoués/tronqués, l’échappement `LIKE`, FTS5 exact/sans accents/booléen, les doublons, les volumes déconnectés, les favoris, la position de lecture réelle, le rendu lecteur (CSS/SVG/fixed-layout), le TTS, les sauvegardes pré-migration et la restauration vérifiée.
- Serveur Express local écoutant sur `127.0.0.1` par défaut (avec protection d’origine et jeton `EPUB_EXPLORER_API_TOKEN` optionnel pour tout accès réseau).
- Aucun appel réseau requis pour le cœur desktop, aucune télémétrie, aucun modèle téléchargé automatiquement.
- La recherche sémantique reste volontairement reportée après la V1 (interface abstraite préparée uniquement).
