import {useCallback, useEffect, useRef, useState, type ChangeEvent} from 'react';
import {BookOpen, Check, RefreshCw, Trash2, Upload} from 'lucide-react';
import {api} from '../api';
import type {BookRecord, LibraryShelf, ShelfCounts} from '../types';

interface LibraryViewProps {
  books: BookRecord[];
  languages: string[];
  volumes?: string[];
  folders?: string[];
  shelves?: ShelfCounts;
  onRefresh: () => void;
  onOpenBook: (bookId: number) => void;
}

const SHELF_TABS: Array<{id: LibraryShelf; label: string}> = [
  {id: 'all', label: 'Tous'},
  {id: 'recent_opened', label: 'Récents'},
  {id: 'in_progress', label: 'En cours'},
  {id: 'finished', label: 'Terminés'},
  {id: 'favorites', label: 'Favoris'},
  {id: 'unread', label: 'Non lus'},
  {id: 'recently_added', label: 'Ajoutés récemment'},
];

const PAGE_SIZE = 25;

function formatBytes(bytes: number): string {
  if (!bytes) return '0 o';
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} Kio`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} Mio`;
}

export function LibraryView({
  books,
  languages,
  volumes = [],
  folders = [],
  shelves,
  onRefresh,
  onOpenBook,
}: LibraryViewProps) {
  const [shelf, setShelf] = useState<LibraryShelf>('all');
  const [page, setPage] = useState(1);
  const [pagedBooks, setPagedBooks] = useState<BookRecord[]>(books);
  const [totalBooks, setTotalBooks] = useState<number>(books.length);
  const [loadingList, setLoadingList] = useState(false);
  const [titleFilter, setTitleFilter] = useState('');
  const [authorFilter, setAuthorFilter] = useState('');
  const [languageFilter, setLanguageFilter] = useState('');
  const [volumeFilter, setVolumeFilter] = useState('');
  const [folderFilter, setFolderFilter] = useState('');
  const [duplicatesOnly, setDuplicatesOnly] = useState(false);
  const [sortBy, setSortBy] = useState<'title' | 'authors' | 'word_count' | 'last_indexed'>('title');
  const [selectedBook, setSelectedBook] = useState<BookRecord | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadBooksPage = useCallback(
    async (targetPage = page, targetShelf = shelf) => {
      setLoadingList(true);
      try {
        const res = await api.listBooks({
          title: titleFilter.trim() || undefined,
          author: authorFilter.trim() || undefined,
          language: languageFilter || undefined,
          volume: volumeFilter || undefined,
          folder: folderFilter || undefined,
          duplicatesOnly: duplicatesOnly || undefined,
          shelf: targetShelf,
          sort: sortBy,
          dir: sortBy === 'word_count' || sortBy === 'last_indexed' ? 'desc' : 'asc',
          page: targetPage,
          pageSize: PAGE_SIZE,
        });
        setPagedBooks(res.books);
        setTotalBooks(res.total ?? res.books.length);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Erreur lors du chargement de la bibliothèque.');
      } finally {
        setLoadingList(false);
      }
    },
    [authorFilter, duplicatesOnly, folderFilter, languageFilter, page, shelf, sortBy, titleFilter, volumeFilter],
  );

  useEffect(() => {
    void loadBooksPage(page, shelf);
  }, [loadBooksPage, page, shelf]);

  useEffect(() => {
    setPage(1);
  }, [shelf, titleFilter, authorFilter, languageFilter, volumeFilter, folderFilter, duplicatesOnly, sortBy]);

  const filtered = pagedBooks;
  const totalPages = Math.max(1, Math.ceil(totalBooks / PAGE_SIZE));

  async function inspectBook(id: number) {
    setError(null);
    try {
      const data = await api.getBook(id);
      setSelectedBook(data.book);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible de charger les métadonnées.');
    }
  }

  async function handleReindex(id: number) {
    setMessage(null);
    setError(null);
    try {
      const res = await api.reindexBook(id);
      setMessage(`Réindexation terminée : ${res.outcome}`);
      onRefresh();
      await loadBooksPage(page, shelf);
      await inspectBook(id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors de la réindexation.');
    }
  }

  async function handleToggleFinished(book: BookRecord) {
    setError(null);
    setMessage(null);
    const nextFinished = !book.is_finished;
    try {
      await api.setBookFinished(book.id, nextFinished);
      setMessage(nextFinished ? 'Livre marqué comme terminé.' : 'Livre replacé en cours.');
      onRefresh();
      await loadBooksPage(page, shelf);
      await inspectBook(book.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible de mettre à jour le statut de lecture.');
    }
  }

  async function handleDelete(id: number) {
    setMessage(null);
    setError(null);
    try {
      await api.removeBook(id);
      setConfirmDeleteId(null);
      if (selectedBook?.id === id) setSelectedBook(null);
      setMessage('Livre retiré de la base SQLite (le fichier EPUB d’origine est conservé).');
      onRefresh();
      await loadBooksPage(page, shelf);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur suppression.');
    }
  }

  async function handleUploadChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setMessage(null);
    setError(null);
    try {
      const buffer = await file.arrayBuffer();
      const bytes = new Uint8Array(buffer);
      let binary = '';
      for (let i = 0; i < bytes.length; i += 0x8000) {
        binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      }
      const b64 = btoa(binary);
      const res = await api.uploadEpub(file.name, b64);
      setMessage(`Fichier « ${file.name} » traité : ${res.outcome}.`);
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Échec de l’import EPUB.');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  }

  return (
    <div className="@container mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="font-display text-3xl font-semibold tracking-tight text-slate-900">
            Bibliothèque
          </h1>
          <p className="text-sm text-slate-600">
            Parcourez les ouvrages indexés, inspectez leurs métadonnées et importez vos propres fichiers EPUB.
          </p>
        </div>

        <div>
          <input
            ref={fileInputRef}
            type="file"
            accept=".epub,.EPUB"
            className="hidden"
            onChange={(e) => void handleUploadChange(e)}
          />
          <button
            type="button"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-lg bg-[#1F4E5F] px-4 py-2 text-sm font-medium whitespace-nowrap text-white transition-colors hover:bg-[#173C4A] disabled:opacity-60"
          >
            <Upload className="h-4 w-4" />
            {uploading ? 'Indexation…' : 'Importer un EPUB'}
          </button>
        </div>
      </div>

      {message && (
        <div className="rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-sm text-slate-800">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
          {error}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-1 rounded-lg bg-slate-100 p-1">
        {SHELF_TABS.map((tab) => {
          const count = shelves?.[tab.id];
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setShelf(tab.id)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium whitespace-nowrap transition-colors tabular-nums ${
                shelf === tab.id
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {tab.label}
              {typeof count === 'number' ? ` (${count})` : ''}
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-3 @md:grid-cols-2 @4xl:grid-cols-4">
        <input
          type="text"
          value={titleFilter}
          onChange={(e) => setTitleFilter(e.target.value)}
          placeholder="Filtrer par titre…"
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm placeholder:text-slate-400 focus:border-[#1F4E5F] focus:outline-none"
        />
        <input
          type="text"
          value={authorFilter}
          onChange={(e) => setAuthorFilter(e.target.value)}
          placeholder="Filtrer par auteur…"
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm placeholder:text-slate-400 focus:border-[#1F4E5F] focus:outline-none"
        />
        <select
          value={languageFilter}
          onChange={(e) => setLanguageFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 focus:border-[#1F4E5F] focus:outline-none"
        >
          <option value="">Toutes les langues</option>
          {languages.map((l) => (
            <option key={l} value={l}>
              {l.toUpperCase()}
            </option>
          ))}
        </select>
        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 focus:border-[#1F4E5F] focus:outline-none"
        >
          <option value="title">Tri : Titre</option>
          <option value="authors">Tri : Auteur</option>
          <option value="word_count">Tri : Nombre de mots</option>
          <option value="last_indexed">Tri : Indexé récemment</option>
        </select>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <select
          aria-label="Filtrer par disque ou volume"
          value={volumeFilter}
          onChange={(e) => setVolumeFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 focus:border-[#1F4E5F] focus:outline-none"
        >
          <option value="">Tous les disques / volumes</option>
          {volumes.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>

        <select
          aria-label="Filtrer par dossier"
          value={folderFilter}
          onChange={(e) => setFolderFilter(e.target.value)}
          className="min-w-[220px] max-w-full flex-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 focus:border-[#1F4E5F] focus:outline-none"
        >
          <option value="">Tous les dossiers</option>
          {folders.map((f) => (
            <option key={f} value={f}>
              {f}
            </option>
          ))}
        </select>

        <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 whitespace-nowrap">
          <input
            type="checkbox"
            checked={duplicatesOnly}
            onChange={(e) => setDuplicatesOnly(e.target.checked)}
            className="h-3.5 w-3.5 rounded border-slate-300 text-[#1F4E5F] focus:ring-[#1F4E5F]"
          />
          Doublons uniquement
        </label>
      </div>

      <div className="grid grid-cols-1 gap-6 @5xl:grid-cols-3">
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white @5xl:col-span-2">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-medium text-slate-500">
                <th className="px-4 py-3">Titre</th>
                <th className="px-4 py-3">Auteur(s)</th>
                <th className="px-4 py-3">Langue</th>
                <th className="px-4 py-3 text-right">Chapitres</th>
                <th className="px-4 py-3 text-right">Mots</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((book) => (
                <tr
                  key={book.id}
                  onClick={() => void inspectBook(book.id)}
                  className={`cursor-pointer transition-colors hover:bg-slate-50 ${
                    selectedBook?.id === book.id ? 'bg-[#1F4E5F]/5' : ''
                  }`}
                >
                  <td className="px-4 py-3 font-medium text-slate-900">
                    {book.title}
                    {book.is_finished ? (
                      <span className="ml-2 text-[11px] font-normal text-emerald-700">Terminé</span>
                    ) : null}
                    {typeof book.location_count === 'number' && book.location_count > 1 ? (
                      <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[10px] font-medium text-amber-900">
                        Doublon ×{book.location_count}
                      </span>
                    ) : null}
                  </td>
                  <td className="px-4 py-3 text-slate-600">{book.authors || '—'}</td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {book.language ? book.language.toUpperCase() : '—'}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-xs text-slate-600 tabular-nums">
                    {book.chapter_count}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-xs text-slate-600 tabular-nums">
                    {book.word_count.toLocaleString('fr-FR')}
                  </td>
                </tr>
              ))}
              {!loadingList && filtered.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-sm text-slate-500">
                    Aucun livre ne correspond aux filtres sélectionnés.
                  </td>
                </tr>
              )}
              {loadingList && (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-sm text-slate-500">
                    Chargement de la page…
                  </td>
                </tr>
              )}
            </tbody>
          </table>
          <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2.5 text-xs text-slate-600">
            <span className="tabular-nums">
              {totalBooks} livre{totalBooks > 1 ? 's' : ''} · Page {page} / {totalPages}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded border border-slate-200 px-2.5 py-1 font-medium hover:bg-slate-50 disabled:opacity-40"
              >
                Précédent
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="rounded border border-slate-200 px-2.5 py-1 font-medium hover:bg-slate-50 disabled:opacity-40"
              >
                Suivant
              </button>
            </div>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5">
          {selectedBook ? (
            <div className="space-y-4">
              <div>
                <h2 className="font-display text-xl font-semibold text-slate-900">
                  {selectedBook.title}
                </h2>
                <p className="mt-0.5 text-sm text-slate-600">{selectedBook.authors || 'Auteur inconnu'}</p>
              </div>

              {selectedBook.description && (
                <p className="line-clamp-5 text-xs leading-relaxed text-slate-600">
                  {selectedBook.description}
                </p>
              )}

              <dl className="space-y-2 border-y border-slate-100 py-3 text-xs">
                <div className="flex justify-between gap-4">
                  <dt className="text-slate-500">Éditeur</dt>
                  <dd className="text-right text-slate-800">{selectedBook.publisher || '—'}</dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-slate-500">Publication</dt>
                  <dd className="text-right text-slate-800 tabular-nums">{selectedBook.publication_date || '—'}</dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-slate-500">ISBN</dt>
                  <dd className="text-right font-mono text-slate-800">{selectedBook.isbn || '—'}</dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-slate-500">Taille</dt>
                  <dd className="text-right font-mono text-slate-800 tabular-nums">
                    {formatBytes(selectedBook.file_size)}
                  </dd>
                </div>
                <div className="flex flex-col gap-0.5 pt-1">
                  <dt className="text-slate-500">Empreinte SHA-256</dt>
                  <dd className="break-all font-mono text-[11px] text-slate-700">{selectedBook.sha256}</dd>
                </div>
              </dl>

              {selectedBook.locations && selectedBook.locations.length > 0 && (
                <div className="space-y-1">
                  <h3 className="text-xs font-semibold text-slate-700">
                    Emplacement(s) ({selectedBook.locations.length})
                  </h3>
                  <ul className="space-y-1">
                    {selectedBook.locations.map((loc) => (
                      <li key={loc.id} className="break-all font-mono text-[11px] text-slate-500">
                        {loc.file_path} · {loc.status}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="flex flex-wrap gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => onOpenBook(selectedBook.id)}
                  className="inline-flex items-center gap-1.5 rounded-md bg-[#1F4E5F] px-3 py-2 text-xs font-medium whitespace-nowrap text-white hover:bg-[#173C4A]"
                >
                  <BookOpen className="h-3.5 w-3.5" />
                  Ouvrir dans le lecteur
                </button>
                <button
                  type="button"
                  onClick={() => void handleToggleFinished(selectedBook)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
                >
                  <Check className="h-3.5 w-3.5" />
                  {selectedBook.is_finished ? 'Marquer en cours' : 'Marquer terminé'}
                </button>
                <button
                  type="button"
                  onClick={() => void handleReindex(selectedBook.id)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Réindexer
                </button>
                {confirmDeleteId === selectedBook.id ? (
                  <button
                    type="button"
                    onClick={() => void handleDelete(selectedBook.id)}
                    className="inline-flex items-center gap-1.5 rounded-md bg-red-600 px-3 py-2 text-xs font-medium whitespace-nowrap text-white hover:bg-red-700"
                  >
                    Confirmer la suppression
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => setConfirmDeleteId(selectedBook.id)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-red-50 hover:text-red-700"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Retirer
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div className="flex h-full min-h-[200px] items-center justify-center text-center text-sm text-slate-500">
              Sélectionnez un livre dans le tableau pour consulter ses métadonnées et chapitres.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
