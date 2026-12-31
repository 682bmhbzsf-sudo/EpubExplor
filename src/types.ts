export type NavSection =
  | 'search'
  | 'library'
  | 'scanner'
  | 'reader'
  | 'favorites'
  | 'history'
  | 'settings';

export type SearchMode = 'all' | 'exact' | 'any' | 'boolean';
export type SearchEngineMode = 'fts5' | 'semantic' | 'hybrid';
export type LibraryShelf =
  | 'all'
  | 'recent_opened'
  | 'in_progress'
  | 'finished'
  | 'favorites'
  | 'unread'
  | 'recently_added';

export interface ShelfCounts {
  all: number;
  recent_opened: number;
  in_progress: number;
  finished: number;
  favorites: number;
  unread: number;
  recently_added: number;
}

export interface SemanticStatus {
  available: boolean;
  has_sentence_transformers?: boolean;
  has_numpy?: boolean;
  model_name?: string;
  local_only_default?: boolean;
  description: string;
  index_stats?: {
    total_chapters: number;
    indexed_chapters: number;
    pending_chapters: number;
    models: string[];
  };
  recommended_models?: Array<{
    id: string;
    dimension: number;
    size_approx: string;
    note: string;
  }>;
}

export interface AppStats {
  books_count: number;
  chapters_count: number;
  total_words: number;
  favorites_count: number;
  duplicates_count: number;
  missing_count: number;
  db_size_bytes: number;
  db_path: string;
  sqlite_version: string;
}

export interface StatsResponse {
  stats: AppStats;
  semantic: SemanticStatus;
  languages: string[];
  indexedVolumes?: string[];
  indexedFolders?: string[];
  shelves?: ShelfCounts;
  sampleLibraryDir: string;
  uploadsDir: string;
}

export interface BookLocation {
  id: number;
  book_id: number;
  file_path: string;
  volume_id: string;
  last_seen: string;
  file_size: number;
  status: string;
}

export interface ChapterSummary {
  id: number;
  book_id: number;
  chapter_order: number;
  chapter_title: string;
  source_href: string;
  word_count: number;
}

export interface PageListEntry {
  label: string;
  href: string;
  chapter_id: number | null;
  chapter_order: number | null;
}

export interface BookRecord {
  id: number;
  title: string;
  authors: string;
  publisher: string;
  language: string;
  publication_date: string;
  isbn: string;
  description?: string;
  file_size: number;
  sha256: string;
  word_count: number;
  chapter_count: number;
  last_indexed: string;
  status: string;
  primary_path?: string;
  primary_volume_id?: string;
  location_status?: string;
  location_count?: number;
  favorite_count?: number;
  is_finished?: number;
  last_opened?: string | null;
  last_chapter_id?: number | null;
  locations?: BookLocation[];
  chapters?: ChapterSummary[];
  reading_position?:
    | number
    | {
        chapter_id: number | null;
        reading_position: number;
        last_opened: string;
        is_finished?: number;
      }
    | null;
}

export interface SearchHit {
  book_id: number;
  chapter_id: number;
  chapter_order: number;
  title: string;
  authors: string;
  language: string;
  chapter_title: string;
  source_href: string;
  snippet_html: string;
  plain_excerpt: string;
  occurrence_count: number;
  rank: number;
  file_path: string;
  volume_id: string;
  book_status: string;
  description?: string;
  origin?: 'fts5' | 'semantic' | 'hybrid';
  fts_score?: number | null;
  semantic_score?: number | null;
  hybrid_score?: number | null;
  chapters_matched_in_book?: number;
}

export interface SearchResponse {
  hits: SearchHit[];
  total_results: number;
  total_books: number;
  page: number;
  page_size: number;
  fts_expression: string;
  elapsed_ms: number;
  warnings: string[];
  search_engine?: SearchEngineMode;
  semantic_available?: boolean;
  semantic_model?: string;
}

export interface OccurrenceItem {
  index: number;
  total: number;
  start: number;
  end: number;
  matched_text: string;
  snippet_html: string;
  plain_excerpt: string;
}

export interface OccurrencesResponse {
  chapter_id: number;
  book_id: number;
  query: string;
  total: number;
  returned: number;
  occurrences: OccurrenceItem[];
}

export interface VolumeInfo {
  volume_id: string;
  mount_point: string;
  device: string;
  fs_type: string;
  label: string;
  is_external: boolean;
  accessible: boolean;
  total_bytes: number | null;
  free_bytes: number | null;
}

export interface ScanHistoryEntry {
  id: number;
  volume_path: string;
  started_at: string;
  finished_at: string | null;
  discovered_count: number;
  indexed_count: number;
  error_count: number;
  status: string;
}

export interface ResumableScanEntry {
  id: number;
  volume_path: string;
  started_at: string;
  status: string;
  discovered_count: number;
  indexed_count: number;
  pending_count: number;
  done_count: number;
  queue_error_count: number;
}

export interface ScanErrorEntry {
  id?: number;
  scan_history_id?: number;
  file_path: string;
  message: string;
  stage: string;
  created_at?: string;
}

export interface FavoriteEntry {
  id: number;
  book_id: number;
  chapter_id: number | null;
  passage: string;
  created_at: string;
  book_title: string;
  book_authors: string;
  chapter_title: string | null;
  chapter_order: number | null;
}

export interface ReadingHistoryEntry {
  id: number;
  book_id: number;
  chapter_id: number | null;
  reading_position: number;
  last_opened: string;
  is_finished?: number;
  book_title: string;
  book_authors: string;
  chapter_count: number;
  chapter_title: string | null;
  chapter_order: number | null;
}

export interface ReaderPayload {
  book: {
    id: number;
    title: string;
    authors: string;
    language: string;
    description?: string;
    chapter_count: number;
    word_count: number;
  };
  chapters: ChapterSummary[];
  page_list?: PageListEntry[];
  active_chapter: ChapterSummary & {extracted_text: string};
  rendered_body_html: string | null;
  rendered_body_attrs?: string;
  rendered_css: string;
  rendered_reader_css?: string;
  speech_text?: string;
  is_fixed_layout?: boolean;
  effective_layout?: 'fixed' | 'reflowable';
  page_width?: number | null;
  page_height?: number | null;
  reading_position: {
    chapter_id: number | null;
    reading_position: number;
    last_opened: string;
    is_finished?: number;
  } | null;
  source_available: boolean;
}
