import type {
  BookRecord,
  FavoriteEntry,
  ReaderPayload,
  ReadingHistoryEntry,
  ScanErrorEntry,
  ScanHistoryEntry,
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
    page?: number;
    pageSize?: number;
    bookId?: number | null;
    author?: string;
    title?: string;
    language?: string;
  }) => {
    const sp = new URLSearchParams();
    sp.set('q', params.q);
    sp.set('mode', params.mode);
    sp.set('page', String(params.page ?? 1));
    sp.set('pageSize', String(params.pageSize ?? 20));
    if (params.bookId) sp.set('bookId', String(params.bookId));
    if (params.author) sp.set('author', params.author);
    if (params.title) sp.set('title', params.title);
    if (params.language) sp.set('language', params.language);
    return requestJson<SearchResponse>(`/api/search?${sp.toString()}`);
  },

  listBooks: (params?: {title?: string; author?: string; language?: string; sort?: string; dir?: string}) => {
    const sp = new URLSearchParams();
    if (params?.title) sp.set('title', params.title);
    if (params?.author) sp.set('author', params.author);
    if (params?.language) sp.set('language', params.language);
    if (params?.sort) sp.set('sort', params.sort);
    if (params?.dir) sp.set('dir', params.dir);
    return requestJson<{books: BookRecord[]}>(`/api/books?${sp.toString()}`);
  },

  getBook: (id: number) => requestJson<{book: BookRecord}>(`/api/books/${id}`),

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
      managedFolders: Array<{label: string; path: string; volumeId: string}>;
    }>('/api/volumes'),

  runScan: (target: 'sample' | 'uploads') =>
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
      error_count: number;
      status: string;
      error_details?: ScanErrorEntry[];
      scan_history_id?: number;
    }>('/api/scan', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({target}),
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

  listProjectFiles: () => requestJson<{files: Array<{path: string; size: number}>}>('/api/project/files'),

  getProjectFile: (filePath: string) =>
    requestJson<{path: string; content: string}>(`/api/project/file?path=${encodeURIComponent(filePath)}`),

  runTests: () =>
    requestJson<{ok: boolean; elapsedMs: number; output: string}>('/api/tests/run', {method: 'POST'}),
};
