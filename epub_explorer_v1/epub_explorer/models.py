"""Modèles de données partagés entre les modules d'EPUB Explorer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class VolumeInfo:
    """Volume ou point de montage détecté sur Linux."""

    volume_id: str
    mount_point: str
    device: str
    fs_type: str
    label: str
    is_external: bool
    accessible: bool
    total_bytes: Optional[int] = None
    free_bytes: Optional[int] = None


@dataclass
class DiscoveredFile:
    """Fichier EPUB identifié lors du parcours d'un volume."""

    path: str
    volume_id: str
    size: int
    mtime: float


@dataclass
class TocEntry:
    """Entrée de table des matières."""

    title: str
    href: str
    level: int = 0


@dataclass
class ChapterData:
    """Chapitre extrait dans l'ordre du spine EPUB."""

    chapter_order: int
    chapter_title: str
    source_href: str
    extracted_text: str
    word_count: int


@dataclass
class PageListEntry:
    """Entrée de pagination imprimée (EPUB 3 page-list ou EPUB 2 NCX pageList)."""

    label: str
    href: str


@dataclass
class BookMetadata:
    """Métadonnées bibliographiques extraites d'un fichier EPUB."""

    title: str
    authors: str = ""
    publisher: str = ""
    language: str = ""
    publication_date: str = ""
    isbn: str = ""
    description: str = ""
    toc: List[TocEntry] = field(default_factory=list)
    page_list: List[PageListEntry] = field(default_factory=list)
    spine_hrefs: List[str] = field(default_factory=list)
    epub_version: str = ""


@dataclass
class ExtractedBook:
    """Résultat complet de l'extraction d'un livre EPUB."""

    metadata: BookMetadata
    chapters: List[ChapterData]
    word_count: int
    chapter_count: int
    warnings: List[str] = field(default_factory=list)


@dataclass
class SearchQuery:
    """Requête utilisateur structurée pour le moteur FTS5 ou hybride."""

    raw_query: str
    mode: str = "all"  # all | exact | any | boolean
    book_id: Optional[int] = None
    author_filter: str = ""
    title_filter: str = ""
    language_filter: str = ""
    volume_filter: str = ""
    status_filter: str = ""  # indexed | missing | in_progress | finished | unread | favorites
    sort_by: str = "relevance"  # relevance | title | date | occurrences
    group_by_book: bool = False
    page: int = 1
    page_size: int = 20


@dataclass
class SearchHit:
    """Résultat individuel retourné par la recherche plein texte, sémantique ou hybride."""

    book_id: int
    chapter_id: int
    chapter_order: int
    title: str
    authors: str
    language: str
    chapter_title: str
    source_href: str
    snippet_html: str
    plain_excerpt: str
    occurrence_count: int
    rank: float
    file_path: str
    volume_id: str
    book_status: str
    description: str = ""
    origin: str = "fts5"  # fts5 | semantic | hybrid
    fts_score: Optional[float] = None
    semantic_score: Optional[float] = None
    hybrid_score: Optional[float] = None
    chapters_matched_in_book: int = 1


@dataclass
class SearchResponse:
    """Réponse paginée du moteur de recherche."""

    hits: List[SearchHit]
    total_results: int
    total_books: int
    page: int
    page_size: int
    fts_expression: str
    elapsed_ms: float
    warnings: List[str] = field(default_factory=list)
    search_engine: str = "fts5"  # fts5 | semantic | hybrid
    semantic_available: bool = False
    semantic_model: str = ""


@dataclass
class ScanError:
    """Erreur détaillée rattachée à un fichier ou dossier précis."""

    file_path: str
    message: str
    stage: str = "indexing"


@dataclass
class ScanSummary:
    """Bilan d'une opération de scan et d'indexation."""

    volume_path: str
    discovered_count: int = 0
    indexed_count: int = 0
    updated_count: int = 0
    moved_count: int = 0
    unchanged_count: int = 0
    duplicate_count: int = 0
    missing_count: int = 0
    preserved_count: int = 0
    failed_dirs_count: int = 0
    error_count: int = 0
    batch_size: int = 25
    resumed_from_queue: bool = False
    pending_queue_count: int = 0
    status: str = "completed"
    errors: List[str] = field(default_factory=list)
    error_details: List[ScanError] = field(default_factory=list)
    scan_history_id: Optional[int] = None
