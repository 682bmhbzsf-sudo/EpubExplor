import type {
  BookRecord,
  FavoriteEntry,
  LibraryShelf,
  OccurrencesResponse,
  ReaderPayload,
  ReadingHistoryEntry,
  ResumableScanEntry,
  ScanErrorEntry,
  ScanHistoryEntry,
  SearchEngineMode,
  SearchMode,
  SearchResponse,
  StatsResponse,
  VolumeInfo,
} from './types';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(typeof data?.error === 'string' ? data.error : `Erreur HTTP ${res.status}`);
  }
  return data as T;
}

export const api = {
  getStats: () => requestJson<StatsResponse>('/api/stats'),

  search: (params: {
    q: string;
    mode: SearchMode;
    engine?: SearchEngineMode;
    sort?: 'relevance' | 'title' | 'date' | 'occurrences';
    groupByBook?: boolean;
    page?: number;
    pageSize?: number;
    bookId?: number | null;
    author?: string;
    title?: string;
    language?: string;
    volume?: string;
    status?: string;
  }) => {
    const sp = new URLSearchParams();
    sp.set('q', params.q);
    sp.set('mode', params.mode);
    if (params.engine) sp.set('engine', params.engine);
    if (params.sort) sp.set('sort', params.sort);
    if (params.groupByBook) sp.set('groupByBook', 'true');
    sp.set('page', String(params.page ?? 1));
    sp.set('pageSize', String(params.pageSize ?? 20));
    if (params.bookId) sp.set('bookId', String(params.bookId));
    if (params.author) sp.set('author', params.author);
    if (params.title) sp.set('title', params.title);
    if (params.language) sp.set('language', params.language);
    if (params.volume) sp.set('volume', params.volume);
    if (params.status) sp.set('status', params.status);
    return requestJson<SearchResponse>(`/api/search?${sp.toString()}`);
  },

  listBooks: (params?: {
    title?: string;
    author?: string;
    language?: string;
    folder?: string;
    volume?: string;
    shelf?: LibraryShelf;
    duplicatesOnly?: boolean;
    sort?: string;
    dir?: string;
    page?: number;
    pageSize?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.title) sp.set('title', params.title);
    if (params?.author) sp.set('author', params.author);
    if (params?.language) sp.set('language', params.language);
    if (params?.folder) sp.set('folder', params.folder);
    if (params?.volume) sp.set('volume', params.volume);
    if (params?.shelf) sp.set('shelf', params.shelf);
    if (params?.duplicatesOnly) sp.set('duplicatesOnly', 'true');
    if (params?.sort) sp.set('sort', params.sort);
    if (params?.dir) sp.set('dir', params.dir);
    if (params?.page) sp.set('page', String(params.page));
    if (params?.pageSize) sp.set('pageSize', String(params.pageSize));
    return requestJson<{books: BookRecord[]; total?: number; page?: number; page_size?: number}>(
      `/api/books?${sp.toString()}`,
    );
  },

  getChapterOccurrences: (chapterId: number, q: string, mode: SearchMode) => {
    const sp = new URLSearchParams({chapterId: String(chapterId), q, mode});
    return requestJson<OccurrencesResponse>(`/api/occurrences?${sp.toString()}`);
  },

  getBook: (id: number) => requestJson<{book: BookRecord}>(`/api/books/${id}`),

  setBookFinished: (id: number, finished: boolean) =>
    requestJson<{ok: boolean; is_finished: boolean}>(`/api/books/${id}/finished`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({finished}),
    }),

  reindexBook: (id: number) =>
    requestJson<{outcome: string}>(`/api/books/${id}/reindex`, {method: 'POST'}),

  removeBook: (id: number) =>
    requestJson<{ok: boolean}>(`/api/books/${id}`, {method: 'DELETE'}),

  uploadEpub: (filename: string, contentBase64: string) =>
    requestJson<{outcome: string; path: string}>('/api/upload-epub', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({filename, contentBase64}),
    }),

  readChapter: (params: {
    bookId: number;
    chapterId?: number;
    fontSize?: number;
    theme?: 'paper' | 'sepia' | 'dark';
    highlight?: string;
    layoutMode?: 'auto' | 'original' | 'reflowable';
  }) => {
    const sp = new URLSearchParams();
    if (params.chapterId) sp.set('chapterId', String(params.chapterId));
    if (params.fontSize) sp.set('fontSize', String(params.fontSize));
    if (params.theme) sp.set('theme', params.theme);
    if (params.highlight) sp.set('highlight', params.highlight);
    if (params.layoutMode) sp.set('layoutMode', params.layoutMode);
    return requestJson<ReaderPayload>(`/api/reader/${params.bookId}?${sp.toString()}`);
  },

  saveReadingPosition: (bookId: number, chapterId: number, position: number) =>
    requestJson<{ok: boolean}>('/api/reading-position', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({bookId, chapterId, position}),
    }),

  getVolumes: () =>
    requestJson<{
      volumes: VolumeInfo[];
      scanHistory: ScanHistoryEntry[];
      resumableScans?: ResumableScanEntry[];
      managedFolders: Array<{label: string; path: string; volumeId: string}>;
    }>('/api/volumes'),

  runScan: (target: 'sample' | 'uploads', batchSize = 25) =>
    requestJson<{
      discovered_count: number;
      indexed_count: number;
      updated_count: number;
      unchanged_count: number;
      moved_count: number;
      duplicate_count: number;
      missing_count: number;
      preserved_count?: number;
      failed_dirs_count?: number;
      pending_queue_count?: number;
      batch_size?: number;
      error_count: number;
      status: string;
      error_details?: ScanErrorEntry[];
      scan_history_id?: number;
    }>('/api/scan', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({target, batchSize}),
    }),

  resumeScan: (scanId: number, batchSize = 25) =>
    requestJson<{
      discovered_count: number;
      indexed_count: number;
      updated_count: number;
      unchanged_count: number;
      pending_queue_count?: number;
      error_count: number;
      status: string;
    }>('/api/scan/resume', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({scanId, batchSize}),
    }),

  getScanErrors: (scanId?: number) => {
    const qs = scanId ? `?scanId=${encodeURIComponent(String(scanId))}` : '';
    return requestJson<{errors: ScanErrorEntry[]}>(`/api/scan-errors${qs}`);
  },

  listFavorites: () => requestJson<{favorites: FavoriteEntry[]}>('/api/favorites'),

  addFavorite: (bookId: number, chapterId: number | null, passage: string) =>
    requestJson<{id: number}>('/api/favorites', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({bookId, chapterId, passage}),
    }),

  removeFavorite: (id: number) =>
    requestJson<{ok: boolean}>(`/api/favorites/${id}`, {method: 'DELETE'}),

  listHistory: () => requestJson<{history: ReadingHistoryEntry[]}>('/api/history'),

  checkIntegrity: () =>
    requestJson<{ok: boolean; result: string}>('/api/maintenance/integrity', {method: 'POST'}),

  rebuildFts: () =>
    requestJson<{reindexed_chapters: number}>('/api/maintenance/rebuild-fts', {method: 'POST'}),

  indexSemantic: (batchSize = 16) =>
    requestJson<{ok: boolean; error?: string; indexed_now?: number; indexed_chapters?: number; total_chapters?: number}>(
      '/api/semantic/index',
      {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({batchSize}),
      },
    ),

  rebuildSemantic: (batchSize = 16) =>
    requestJson<{ok: boolean; error?: string; indexed_now?: number; cleared_previous?: number}>(
      '/api/semantic/rebuild',
      {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({batchSize}),
      },
    ),

  listProjectFiles: () => requestJson<{files: Array<{path: string; size: number}>}>('/api/project/files'),

  getProjectFile: (filePath: string) =>
    requestJson<{path: string; content: string}>(`/api/project/file?path=${encodeURIComponent(filePath)}`),

  runTests: () =>
    requestJson<{ok: boolean; elapsedMs: number; output: string}>('/api/tests/run', {method: 'POST'}),
};
