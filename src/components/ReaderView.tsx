import {useEffect, useMemo, useState, type FormEvent} from 'react';
import {Bookmark, ChevronLeft, ChevronRight, Maximize2, Minimize2, Search, Check} from 'lucide-react';
import {api} from '../api';
import type {BookRecord, ReaderPayload} from '../types';

interface ReaderViewProps {
  books: BookRecord[];
  initialBookId: number | null;
  initialChapterId: number | null;
  initialHighlight: string;
  onFavoriteAdded: () => void;
  onHistoryUpdated: () => void;
}

type ReaderTheme = 'paper' | 'sepia' | 'dark';
type LayoutMode = 'auto' | 'original' | 'reflowable';

function escapeHtmlText(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function buildSandboxedSrcDoc(
  bodyHtml: string,
  chapterCss: string,
  readerCss: string,
  bodyAttrs: string,
  fontSize: number,
  theme: ReaderTheme,
  effectiveLayout: 'fixed' | 'reflowable',
): string {
  const palette = {
    paper: {bg: '#FCFBFA', desk: '#E8ECEF', fg: '#1F2328', muted: '#5E6570', markBg: '#FDE68A', border: '#D0D7DE'},
    sepia: {bg: '#F4EDE1', desk: '#E3D9C7', fg: '#2F261D', muted: '#6F6252', markBg: '#F0CE7D', border: '#D4C6B0'},
    dark: {bg: '#161A20', desk: '#0D1014', fg: '#E6E4DF', muted: '#9CA3AF', markBg: '#6B5416', border: '#2C333C'},
  }[theme];

  const fallbackReaderCss =
    effectiveLayout === 'fixed'
      ? `
:where(html) { background-color: ${palette.desk}; margin: 0; padding: 16px 0; }
:where(body) { background-color: #FFFFFF; margin: 0 auto; position: relative; box-shadow: 0 2px 18px rgba(15, 23, 42, 0.14); }
mark { background: ${palette.markBg}; color: inherit; border-radius: 2px; }`
      : `
:where(html) { background-color: ${palette.bg}; color: ${palette.fg}; }
:where(body) {
  background-color: ${palette.bg};
  color: ${palette.fg};
  font-family: Georgia, "Liberation Serif", serif;
  font-size: ${fontSize}px;
  line-height: 1.68;
  margin: 0 auto;
  padding: 2.25rem 2rem 3.5rem;
  max-width: 72ch;
  overflow-wrap: break-word;
}
:where(h1, h2, h3, h4) { line-height: 1.25; margin-top: 1.2em; margin-bottom: 0.6em; break-after: avoid; }
:where(p) { margin: 0 0 0.85em 0; }
:where(img, svg) { max-width: 100%; height: auto; }
:where(figure) { margin: 1.2em auto; text-align: center; break-inside: avoid; }
:where(sup, sub) { font-size: 0.74em; line-height: 0; position: relative; vertical-align: baseline; }
:where(sup) { top: -0.45em; }
:where(sub) { bottom: -0.22em; }
:where(table) { border-collapse: collapse; max-width: 100%; margin: 1em 0; }
:where(th, td) { border: 1px solid ${palette.border}; padding: 0.35em 0.55em; }
mark { background: ${palette.markBg}; color: inherit; padding: 0 2px; border-radius: 2px; }
:where(a) { color: inherit; text-decoration: underline; }`;

  return `<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8" />
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:;" />
<style>
${chapterCss}
${readerCss || fallbackReaderCss}
</style>
</head>
<body${bodyAttrs || ''}>${bodyHtml}</body>
</html>`;
}

export function ReaderView({
  books,
  initialBookId,
  initialChapterId,
  initialHighlight,
  onFavoriteAdded,
  onHistoryUpdated,
}: ReaderViewProps) {
  const [activeBookId, setActiveBookId] = useState<number | null>(initialBookId ?? books[0]?.id ?? null);
  const [payload, setPayload] = useState<ReaderPayload | null>(null);
  const [fontSize, setFontSize] = useState(17);
  const [theme, setTheme] = useState<ReaderTheme>('paper');
  const [layoutMode, setLayoutMode] = useState<LayoutMode>('auto');
  const [highlight, setHighlight] = useState(initialHighlight);
  const [searchInput, setSearchInput] = useState(initialHighlight);
  const [fullscreen, setFullscreen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [favSaved, setFavSaved] = useState(false);

  useEffect(() => {
    if (initialBookId !== null) {
      setActiveBookId(initialBookId);
    }
  }, [initialBookId]);

  useEffect(() => {
    setHighlight(initialHighlight);
    setSearchInput(initialHighlight);
  }, [initialHighlight]);

  async function loadChapter(
    bookId: number,
    chapterId?: number,
    nextHighlight = highlight,
    nextLayoutMode: LayoutMode = layoutMode,
    nextTheme: ReaderTheme = theme,
    nextFontSize: number = fontSize,
  ) {
    setLoading(true);
    setError(null);
    try {
      const data = await api.readChapter({
        bookId,
        chapterId,
        fontSize: nextFontSize,
        theme: nextTheme,
        highlight: nextHighlight,
        layoutMode: nextLayoutMode,
      });
      setPayload(data);
      const cid = data.active_chapter.id;
      await api.saveReadingPosition(bookId, cid, 0.1);
      onHistoryUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur d’ouverture du chapitre.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (activeBookId !== null) {
      void loadChapter(activeBookId, initialChapterId ?? undefined, initialHighlight);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeBookId, initialChapterId]);

  const currentIdx = useMemo(() => {
    if (!payload) return -1;
    return payload.chapters.findIndex((c) => c.id === payload.active_chapter.id);
  }, [payload]);

  const effectiveLayout: 'fixed' | 'reflowable' =
    layoutMode === 'original'
      ? 'fixed'
      : layoutMode === 'reflowable'
        ? 'reflowable'
        : payload?.effective_layout === 'fixed'
          ? 'fixed'
          : 'reflowable';

  const srcDoc = useMemo(() => {
    if (!payload) return '';
    if (payload.rendered_body_html) {
      return buildSandboxedSrcDoc(
        payload.rendered_body_html,
        payload.rendered_css || '',
        payload.rendered_reader_css || '',
        payload.rendered_body_attrs || '',
        fontSize,
        theme,
        effectiveLayout,
      );
    }
    const escapedText = escapeHtmlText(payload.active_chapter.extracted_text)
      .split('\n\n')
      .map((p) => `<p>${p}</p>`)
      .join('');
    return buildSandboxedSrcDoc(
      `<h1>${escapeHtmlText(payload.active_chapter.chapter_title)}</h1>${escapedText}`,
      '',
      '',
      '',
      fontSize,
      theme,
      'reflowable',
    );
  }, [payload, fontSize, theme, effectiveLayout]);

  function handleSearchInChapter(e: FormEvent) {
    e.preventDefault();
    setHighlight(searchInput);
    if (activeBookId !== null && payload) {
      void loadChapter(activeBookId, payload.active_chapter.id, searchInput);
    }
  }

  async function handleSaveFavorite() {
    if (!payload) return;
    const excerpt = payload.active_chapter.extracted_text.slice(0, 240);
    await api.addFavorite(payload.book.id, payload.active_chapter.id, excerpt);
    setFavSaved(true);
    onFavoriteAdded();
    window.setTimeout(() => setFavSaved(false), 1800);
  }

  if (books.length === 0) {
    return (
      <div className="mx-auto max-w-4xl rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-600">
        Aucun livre indexé. Importez un EPUB ou lancez un scan depuis l&apos;onglet « Disques et indexation ».
      </div>
    );
  }

  return (
    <div
      className={
        fullscreen
          ? 'fixed inset-0 z-50 flex flex-col bg-[#F5F6F8] p-4'
          : 'mx-auto flex h-[calc(100vh-5.5rem)] max-w-7xl flex-col gap-3'
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-3">
          <select
            value={activeBookId ?? ''}
            onChange={(e) => {
              const id = Number(e.target.value);
              setActiveBookId(id);
              void loadChapter(id, undefined, '');
            }}
            className="max-w-[260px] truncate rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-sm font-medium text-slate-900 focus:border-[#1F4E5F] focus:outline-none"
          >
            {books.map((b) => (
              <option key={b.id} value={b.id}>
                {b.title}
              </option>
            ))}
          </select>

          <form onSubmit={handleSearchInChapter} className="relative hidden sm:block">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Surligner dans le chapitre…"
              className="w-48 rounded-md border border-slate-200 py-1.5 pr-2.5 pl-8 text-xs focus:border-[#1F4E5F] focus:outline-none"
            />
          </form>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Mode de mise en page"
            value={layoutMode}
            onChange={(e) => {
              const nextMode = e.target.value as LayoutMode;
              setLayoutMode(nextMode);
              if (activeBookId !== null && payload) {
                void loadChapter(activeBookId, payload.active_chapter.id, searchInput, nextMode, theme, fontSize);
              }
            }}
            className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-700 focus:border-[#1F4E5F] focus:outline-none"
          >
            <option value="auto">Auto</option>
            <option value="original">Original (schémas)</option>
            <option value="reflowable">Texte adapté</option>
          </select>

          <div className="flex items-center gap-1 rounded-md bg-slate-100 p-0.5 text-xs">
            {(['paper', 'sepia', 'dark'] as ReaderTheme[]).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => {
                  setTheme(t);
                  if (activeBookId !== null && payload) {
                    void loadChapter(activeBookId, payload.active_chapter.id, searchInput, layoutMode, t, fontSize);
                  }
                }}
                className={`rounded px-2.5 py-1 font-medium whitespace-nowrap ${
                  theme === t ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {t === 'paper' ? 'Papier' : t === 'sepia' ? 'Sépia' : 'Sombre'}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5 text-xs text-slate-600">
            <button
              type="button"
              onClick={() => {
                const next = Math.max(13, fontSize - 1);
                setFontSize(next);
                if (activeBookId !== null && payload) {
                  void loadChapter(activeBookId, payload.active_chapter.id, searchInput, layoutMode, theme, next);
                }
              }}
              className="rounded border border-slate-200 px-2 py-1 hover:bg-slate-50"
            >
              A−
            </button>
            <span className="w-8 text-center font-mono tabular-nums">{fontSize}</span>
            <button
              type="button"
              onClick={() => {
                const next = Math.min(28, fontSize + 1);
                setFontSize(next);
                if (activeBookId !== null && payload) {
                  void loadChapter(activeBookId, payload.active_chapter.id, searchInput, layoutMode, theme, next);
                }
              }}
              className="rounded border border-slate-200 px-2 py-1 hover:bg-slate-50"
            >
              A+
            </button>
          </div>

          <button
            type="button"
            onClick={() => void handleSaveFavorite()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
          >
            {favSaved ? <Check className="h-3.5 w-3.5" /> : <Bookmark className="h-3.5 w-3.5" />}
            {favSaved ? 'Enregistré' : 'Favori'}
          </button>

          <button
            type="button"
            onClick={() => setFullscreen((f) => !f)}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
          >
            {fullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            {fullscreen ? 'Réduire' : 'Plein écran'}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
          {error}
        </div>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 lg:grid-cols-[260px_1fr]">
        <aside className="flex min-h-0 flex-col rounded-xl border border-slate-200 bg-white">
          <div className="border-b border-slate-100 px-4 py-3 text-xs font-semibold text-slate-700">
            Table des matières
          </div>
          <nav className="flex-1 overflow-y-auto p-2">
            {payload?.chapters.map((ch) => {
              const active = ch.id === payload.active_chapter.id;
              return (
                <button
                  key={ch.id}
                  type="button"
                  onClick={() => {
                    if (activeBookId !== null) void loadChapter(activeBookId, ch.id, searchInput);
                  }}
                  className={`block w-full rounded-md px-3 py-2 text-left text-xs transition-colors ${
                    active
                      ? 'bg-[#1F4E5F]/10 font-semibold text-[#1F4E5F]'
                      : 'text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <span className="mr-1.5 font-mono text-slate-400 tabular-nums">{ch.chapter_order}.</span>
                  {ch.chapter_title}
                </button>
              );
            })}
          </nav>
          <div className="flex items-center justify-between border-t border-slate-100 p-2">
            <button
              type="button"
              disabled={!payload || currentIdx <= 0}
              onClick={() => {
                if (payload && currentIdx > 0 && activeBookId !== null) {
                  void loadChapter(activeBookId, payload.chapters[currentIdx - 1].id, searchInput);
                }
              }}
              className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-35"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Précédent
            </button>
            <button
              type="button"
              disabled={!payload || currentIdx < 0 || currentIdx >= payload.chapters.length - 1}
              onClick={() => {
                if (payload && currentIdx < payload.chapters.length - 1 && activeBookId !== null) {
                  void loadChapter(activeBookId, payload.chapters[currentIdx + 1].id, searchInput);
                }
              }}
              className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-35"
            >
              Suivant
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </aside>

        <div className="relative min-h-[460px] overflow-hidden rounded-xl border border-slate-200 bg-white">
          {loading && (
            <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/80 text-sm text-slate-500">
              Chargement du chapitre…
            </div>
          )}
          <iframe
            title={payload?.active_chapter.chapter_title ?? 'Lecteur EPUB sécurisé'}
            sandbox=""
            srcDoc={srcDoc}
            className="h-full w-full border-0"
          />
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
        <span>
          Contenu EPUB affiché dans un bac à sable strict (JavaScript désactivé, requêtes réseau externes bloquées).
        </span>
        {payload && (
          <span className="tabular-nums">
            {effectiveLayout === 'fixed'
              ? `Original / page fixe${payload.page_width && payload.page_height ? ` (${payload.page_width}×${payload.page_height}px)` : ''}`
              : 'Texte adapté'}{' '}
            · Chapitre {payload.active_chapter.chapter_order} / {payload.chapters.length} ·{' '}
            {payload.active_chapter.word_count.toLocaleString('fr-FR')} mots
          </span>
        )}
      </div>
    </div>
  );
}
