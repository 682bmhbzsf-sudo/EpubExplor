export type NavSection =
  | 'search'
  | 'library'
  | 'scanner'
  | 'reader'
  | 'favorites'
  | 'history'
  | 'settings';

export type SearchMode = 'all' | 'exact' | 'any' | 'boolean';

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
  semantic: {
    available: boolean;
    description: string;
  };
  languages: string[];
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

export interface BookRecord {
  id: number;
  title: string;
  authors: string;
  publisher: string;
  language: string;
  publication_date: string;
  isbn: string;
  file_size: number;
  sha256: string;
  word_count: number;
  chapter_count: number;
  last_indexed: string;
  status: string;
  primary_path?: string;
  location_status?: string;
  location_count?: number;
  locations?: BookLocation[];
  chapters?: ChapterSummary[];
  reading_position?: {
    chapter_id: number | null;
    reading_position: number;
    last_opened: string;
  } | null;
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
    chapter_count: number;
    word_count: number;
  };
  chapters: ChapterSummary[];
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
  } | null;
  source_available: boolean;
}
