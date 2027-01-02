/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import {useCallback, useEffect, useState} from 'react';
import {
  Bookmark,
  BookOpen,
  Clock,
  Download,
  HardDrive,
  Library,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  X,
} from 'lucide-react';
import {api} from './api';
import {FavoritesView} from './components/FavoritesView';
import {HistoryView} from './components/HistoryView';
import {LibraryView} from './components/LibraryView';
import {ReaderView} from './components/ReaderView';
import {ScannerView} from './components/ScannerView';
import {SearchView} from './components/SearchView';
import {SettingsView} from './components/SettingsView';
import {WorkspaceLayout} from './components/WorkspaceLayout';
import type {PaneId} from './lib/workspaceLayout';
import type {
  BookRecord,
  FavoriteEntry,
  NavSection,
  ReadingHistoryEntry,
  StatsResponse,
} from './types';

const NAV_ITEMS: Array<{id: NavSection; label: string; icon: typeof Search}> = [
  {id: 'search', label: 'Recherche', icon: Search},
  {id: 'library', label: 'Bibliothèque', icon: Library},
  {id: 'scanner', label: 'Disques et indexation', icon: HardDrive},
  {id: 'reader', label: 'Lecteur', icon: BookOpen},
  {id: 'favorites', label: 'Favoris', icon: Bookmark},
  {id: 'history', label: 'Historique', icon: Clock},
  {id: 'settings', label: 'Paramètres', icon: Settings},
];

// Recherche, Bibliothèque et Lecteur partagent un espace de travail à trois zones simultanées :
// l'entrée de navigation met simplement la zone correspondante en avant.
const WORKSPACE_PANE: Partial<Record<NavSection, PaneId>> = {
  search: 'results',
  library: 'library',
  reader: 'reader',
};

export default function App() {
  const [section, setSection] = useState<NavSection>('search');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [statsData, setStatsData] = useState<StatsResponse | null>(null);
  const [books, setBooks] = useState<BookRecord[]>([]);
  const [favorites, setFavorites] = useState<FavoriteEntry[]>([]);
  const [history, setHistory] = useState<ReadingHistoryEntry[]>([]);
  const [readerBookId, setReaderBookId] = useState<number | null>(null);
  const [readerChapterId, setReaderChapterId] = useState<number | null>(null);
  const [readerHighlight, setReaderHighlight] = useState('');
  const [readerOccurrence, setReaderOccurrence] = useState<number | null>(null);
  const [readerRequestId, setReaderRequestId] = useState(0);
  const [workspaceFocus, setWorkspaceFocus] = useState<PaneId>('results');
  const [workspaceFocusNonce, setWorkspaceFocusNonce] = useState(0);
  const [bootError, setBootError] = useState<string | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      const [stats, bookRes, favRes, histRes] = await Promise.all([
        api.getStats(),
        api.listBooks(),
        api.listFavorites(),
        api.listHistory(),
      ]);
      setStatsData(stats);
      setBooks(bookRes.books);
      setFavorites(favRes.favorites);
      setHistory(histRes.history);
      setBootError(null);
    } catch (err) {
      setBootError(err instanceof Error ? err.message : 'Impossible de joindre le moteur Python SQLite.');
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  function openChapterInReader(
    bookId: number,
    chapterId: number | null,
    highlight = '',
    occurrenceIndex: number | null = null,
  ) {
    setReaderBookId(bookId);
    setReaderChapterId(chapterId && chapterId > 0 ? chapterId : null);
    setReaderHighlight(highlight);
    setReaderOccurrence(occurrenceIndex);
    setReaderRequestId((n) => n + 1);
    // Depuis Favoris / Historique : retour à l'espace de travail. Depuis l'espace de travail : aucun
    // changement d'écran (les trois zones restent affichées ; en écran étroit, l'onglet Lecteur s'affiche).
    if (!WORKSPACE_PANE[section]) setSection('reader');
    setWorkspaceFocus('reader');
    setWorkspaceFocusNonce((n) => n + 1);
    setMobileMenuOpen(false);
  }

  function selectSection(next: NavSection) {
    setSection(next);
    const pane = WORKSPACE_PANE[next];
    if (pane) {
      setWorkspaceFocus(pane);
      setWorkspaceFocusNonce((n) => n + 1);
    }
    setMobileMenuOpen(false);
  }

  const workspacePane = WORKSPACE_PANE[section];

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div className="space-y-6">
        <div className="flex items-center gap-3 px-2 pt-1">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-[#1F5C70]">
            <img
              src="/src/assets/images/epub_explorer_logo_1798453541604.jpg"
              alt="Logo EPUB Explorer"
              referrerPolicy="no-referrer"
              className="h-full w-full object-cover"
            />
          </div>
          <div className="min-w-0">
            <div className="font-display text-lg leading-tight font-semibold tracking-tight text-slate-900 whitespace-nowrap">
              EPUB Explorer
            </div>
            <div className="mt-0.5 text-xs text-slate-500 tabular-nums">
              {statsData ? (
                <>
                  {statsData.stats.books_count} livre{statsData.stats.books_count > 1 ? 's' : ''}
                  <span className="mx-1.5 text-slate-300" aria-hidden="true">·</span>
                  {statsData.stats.chapters_count} chapitres
                </>
              ) : (
                'Base locale SQLite FTS5'
              )}
            </div>
          </div>
        </div>

        <nav className="space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = section === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => selectSection(item.id)}
                className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm whitespace-nowrap transition-colors ${
                  active
                    ? 'bg-slate-100 font-semibold text-slate-900'
                    : 'font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                }`}
              >
                <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-[#1F5C70]' : 'text-slate-400'}`} />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="space-y-2 border-t border-slate-100 pt-4">
        <a
          href="/api/download/deb"
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-[#1F5C70] px-3 py-2 text-xs font-medium whitespace-nowrap text-white transition-colors hover:bg-[#184A5B]"
        >
          <Download className="h-3.5 w-3.5 shrink-0" />
          Paquet .deb (1.0.6)
        </a>
        <div className="px-2 text-[11px] leading-snug text-slate-400">
          Exécution 100 % locale sur SQLite FTS5.
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#F3F4F6] text-slate-900">
      {/* Sidebar desktop */}
      {!sidebarCollapsed ? (
        <aside className="sticky top-0 hidden h-screen w-[240px] shrink-0 border-r border-slate-200 bg-white md:block">
          <button
            type="button"
            onClick={() => setSidebarCollapsed(true)}
            title="Replier le menu latéral"
            aria-label="Replier le menu latéral"
            className="absolute top-3 right-2.5 rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <PanelLeftClose className="h-4 w-4" />
          </button>
          {sidebarContent}
        </aside>
      ) : (
        <div className="sticky top-0 hidden h-screen shrink-0 flex-col items-center border-r border-slate-200 bg-white py-3 md:flex md:w-12">
          <button
            type="button"
            onClick={() => setSidebarCollapsed(false)}
            title="Déplier le menu latéral"
            aria-label="Déplier le menu latéral"
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
          >
            <PanelLeftOpen className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Mobile overlay drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="fixed inset-0 bg-slate-900/30" onClick={() => setMobileMenuOpen(false)} />
          <aside className="relative z-10 h-full w-[260px] bg-white shadow-xl">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(false)}
              aria-label="Fermer le menu"
              className="absolute top-3 right-3 rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
            >
              <X className="h-5 w-5" />
            </button>
            {sidebarContent}
          </aside>
        </div>
      )}

      <div className={`flex min-w-0 flex-1 flex-col ${workspacePane ? 'h-screen' : ''}`}>
        {/* Barre mobile compacte */}
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 md:hidden">
          <span className="font-display text-lg font-semibold text-slate-900 whitespace-nowrap">
            EPUB Explorer
          </span>
          <button
            type="button"
            onClick={() => setMobileMenuOpen(true)}
            aria-label="Ouvrir le menu"
            className="rounded-md border border-slate-200 p-1.5 text-slate-700"
          >
            <Menu className="h-5 w-5" />
          </button>
        </header>

        {bootError && (
          <div className="mx-5 mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            {bootError}
          </div>
        )}

        {/* Espace de travail : Bibliothèque | Résultats | Lecteur, montés en permanence (état conservé) */}
        <div className={workspacePane ? 'flex min-h-0 flex-1 flex-col' : 'hidden'}>
          <WorkspaceLayout
            focus={workspaceFocus}
            focusNonce={workspaceFocusNonce}
            library={
              <LibraryView
                books={books}
                languages={statsData?.languages ?? []}
                volumes={statsData?.indexedVolumes ?? []}
                folders={statsData?.indexedFolders ?? []}
                shelves={statsData?.shelves}
                onRefresh={() => void refreshAll()}
                onOpenBook={(bookId) => openChapterInReader(bookId, null, '')}
              />
            }
            results={
              <SearchView
                books={books}
                languages={statsData?.languages ?? []}
                onOpenChapter={(bookId, chapterId, q, occ) => openChapterInReader(bookId, chapterId, q, occ ?? 0)}
                onFavoriteAdded={() => void refreshAll()}
              />
            }
            reader={
              <ReaderView
                embedded
                books={books}
                initialBookId={readerBookId}
                initialChapterId={readerChapterId}
                initialHighlight={readerHighlight}
                initialOccurrence={readerOccurrence}
                openRequestId={readerRequestId}
                onFavoriteAdded={() => void refreshAll()}
                onHistoryUpdated={() => void refreshAll()}
              />
            }
          />
        </div>

        <main className={workspacePane ? 'hidden' : 'flex-1 px-5 py-6 sm:px-8 sm:py-8'}>
          {section === 'scanner' && <ScannerView onIndexUpdated={() => void refreshAll()} />}

          {section === 'favorites' && (
            <FavoritesView
              favorites={favorites}
              onOpenChapter={(bookId, chapterId) => openChapterInReader(bookId, chapterId, '')}
              onChanged={() => void refreshAll()}
            />
          )}

          {section === 'history' && (
            <HistoryView
              history={history}
              onResume={(bookId, chapterId) => openChapterInReader(bookId, chapterId, '')}
            />
          )}

          {section === 'settings' && (
            <SettingsView statsData={statsData} onRefreshStats={() => void refreshAll()} />
          )}
        </main>
      </div>
    </div>
  );
}
