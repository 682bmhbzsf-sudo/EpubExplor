# Guide de la recherche sémantique locale — EPUB Explorer

La recherche sémantique d’EPUB Explorer est **strictement locale et optionnelle**. Elle complète SQLite FTS5 pour retrouver des passages par **idée ou proximité de sens** (ex. *« un personnage qui regrette son passé »*, *« une histoire qui parle de solitude »*).

## 1. Principes garantis

- **Zéro cloud, zéro télémétrie** : aucun texte n’est envoyé sur Internet.
- **Zéro téléchargement automatique** : `local_files_only=True` est actif par défaut.
- **Repli propre** : sans `sentence-transformers` ni modèle local, la recherche FTS5 classique reste 100 % fonctionnelle et un avertissement explicite s’affiche si un mode hybride ou sémantique est sélectionné.
- **Fusion hybride transparente (RRF)** : chaque résultat indique clairement son origine (`FTS5`, `Sémantique` ou `Hybride`) ainsi que ses scores (`BM25`, `cos`, `RRF`).

## 2. Architecture technique

- **Table SQLite dédiée** : `chapter_embeddings` (migration de schéma **v3**, non destructive et sauvegardée automatiquement avant migration).
- **Format de stockage** : vecteurs `float32` normalisés L2 sérialisés en `BLOB` compact little-endian (`dimension * 4` octets par chapitre).
- **Indexation progressive** : par lots configurables (`semantic_batch_size = 16`), incrémentale (les chapitres déjà vectorisés pour le même modèle et la même empreinte sont ignorés).
- **Reconstruction complète** : disponible dans l’interface web (*Paramètres*), l’interface desktop PySide6 (*Paramètres*) et en CLI (`epub-explorer-cli semantic-rebuild`).

## 3. Modèles multilingues recommandés (compatibles français)

| Modèle | Dimension | Taille approx. | Remarque |
| :--- | :---: | :---: | :--- |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 384 | ~470 Mio | Bon compromis français / CPU (défaut) |
| `intfloat/multilingual-e5-small` | 384 | ~470 Mio | Performant sur requêtes courtes |

## 4. Configuration matérielle et logicielle (Debian 13)

- **Minimum** : CPU x86_64/arm64 4 cœurs, 4 Gio RAM, ~1,5 Gio d’espace disque libre (dépendances PyTorch CPU + modèle local).
- **Recommandé (grandes bibliothèques > 5 000 livres)** : 8 Gio RAM, SSD.
- **Version Python** : 3.11+ dans l’environnement virtuel `.venv/`.

## 5. Installation manuelle hors ligne (Debian 13)

```bash
# 1. Installer les dépendances optionnelles dans le venv isolé
.venv/bin/pip install -r requirements-semantic.txt

# 2. Placer un modèle localement (ex. dans ~/.cache/huggingface/hub/ ou un dossier local)
#    puis vérifier son état sans aucun téléchargement réseau :
epub-explorer-cli --db ~/.local/share/epub-explorer/library.db semantic-status

# 3. Indexer les chapitres par lots
epub-explorer-cli --db ~/.local/share/epub-explorer/library.db semantic-index --batch-size 16

# 4. Lancer une recherche hybride (FTS5 + sémantique via RRF)
epub-explorer-cli --db ~/.local/share/epub-explorer/library.db search "une histoire qui parle de solitude" --engine hybrid

# 5. Reconstruire intégralement l'index vectoriel si besoin
epub-explorer-cli --db ~/.local/share/epub-explorer/library.db semantic-rebuild --batch-size 16
```

## 6. Limites actuelles

- La recherche cosinus lit les vecteurs en flux depuis SQLite en Python pur (`struct.unpack`). Pour quelques milliers de chapitres, les temps de réponse restent courts ; au-delà de plusieurs dizaines de milliers de chapitres, un index vectoriel spécialisé (`sqlite-vec` ou `FAISS` CPU) pourra être ajouté ultérieurement sans changer le contrat `SemanticSearchBackend`.
- Seuls les premiers `semantic_max_chars` (2 400 caractères) de chaque chapitre sont encodés par défaut afin de limiter la charge CPU/RAM. Un découpage par paragraphes (*chunking*) est une évolution prévue pour une phase ultérieure.
