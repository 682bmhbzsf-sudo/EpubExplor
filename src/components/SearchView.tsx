import {useState, type FormEvent, type ReactNode} from 'react';
import {Bookmark, ChevronLeft, ChevronRight, Copy, Check, BookOpen, Search} from 'lucide-react';
import {api} from '../api';
import type {BookRecord, OccurrenceItem, SearchEngineMode, SearchHit, SearchMode, SearchResponse} from '../types';

interface SearchViewProps {
  books: BookRecord[];
  languages: string[];
  /** occurrenceIndex : occurrence affichée dans la carte (0-based), pour positionner le lecteur. */
  onOpenChapter: (bookId: number, chapterId: number, highlightQuery: string, occurrenceIndex?: number) => void;
  onFavoriteAdded: () => void;
}

const MODE_OPTIONS: Array<{value: SearchMode; label: string}> = [
  {value: 'all', label: 'Tous les mots'},
  {value: 'exact', label: 'Expression exacte'},
  {value: 'any', label: 'Au moins un mot'},
  {value: 'boolean', label: 'Booléen (AND / OR / NOT)'},
];

const ENGINE_OPTIONS: Array<{value: SearchEngineMode; label: string}> = [
  {value: 'fts5', label: 'Mots-clés (FTS5)'},
  {value: 'hybrid', label: 'Hybride (RRF)'},
  {value: 'semantic', label: 'Sémantique local'},
];

const EXAMPLE_QUERIES: Array<{label: string; q: string; mode: SearchMode}> = [
  {label: 'bibliotheque', q: 'bibliotheque', mode: 'all'},
  {label: 'pierre sèche', q: 'pierre sèche', mode: 'exact'},
  {label: 'courants AND salinite', q: 'courants AND salinite', mode: 'boolean'},
  {label: 'bibliotheque NOT provence', q: 'bibliotheque NOT provence', mode: 'boolean'},
];

function originLabel(origin?: SearchHit['origin']): string {
  switch (origin) {
    case 'hybrid':
      return 'Hybride';
    case 'semantic':
      return 'Sémantique';
    default:
      return 'FTS5';
  }
}

function renderHighlightedExcerpt(snippetHtml: string): ReactNode {
  // Décode les entités échappées par Python et rend uniquement <mark> en JSX sûr (aucune injection HTML brute)
  const unescape = (s: string) =>
    s
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
      .replace(/&quot;/g, '"')
      .replace(/&#x27;/g, "'")
      .replace(/&amp;/g, '&');

  const parts = snippetHtml.split(/(<mark(?:\s+class="occ-active")?>.*?<\/mark>)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('<mark class="occ-active">') && part.endsWith('</mark>')) {
      return (
        <mark key={idx} className="rounded bg-amber-300 px-0.5 font-semibold text-slate-950 ring-1 ring-amber-500/70">
          {unescape(part.slice(25, -7))}
        </mark>
      );
    }
    if (part.startsWith('<mark>') && part.endsWith('</mark>')) {
      return (
        <mark key={idx} className="rounded bg-amber-100 px-0.5 text-slate-900">
          {unescape(part.slice(6, -7))}
        </mark>
      );
    }
    return <span key={idx}>{unescape(part)}</span>;
  });
}

export function SearchView({books, languages, onOpenChapter, onFavoriteAdded}: SearchViewProps) {
  const [query, setQuery] = useState('');
  const [mode, setMode] = useState<SearchMode>('all');
  const [engine, setEngine] = useState<SearchEngineMode>('fts5');
  const [sortBy, setSortBy] = useState<'relevance' | 'title' | 'date' | 'occurrences'>('relevance');
  const [statusFilter, setStatusFilter] = useState('');
  const [groupByBook, setGroupByBook] = useState(false);
  const [bookId, setBookId] = useState<number | null>(null);
  const [authorFilter, setAuthorFilter] = useState('');
  const [titleFilter, setTitleFilter] = useState('');
  const [languageFilter, setLanguageFilter] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [savedFavKey, setSavedFavKey] = useState<string | null>(null);
  const [occCache, setOccCache] = useState<Record<string, {items: OccurrenceItem[]; index: number}>>({});
  const [occLoadingKey, setOccLoadingKey] = useState<string | null>(null);

  async function executeSearch(
    nextQuery = query,
    nextMode = mode,
    nextPage = 1,
    overrides?: {
      engine?: SearchEngineMode;
      sort?: 'relevance' | 'title' | 'date' | 'occurrences';
      status?: string;
      groupByBook?: boolean;
    },
  ) {
    const trimmed = nextQuery.trim();
    if (!trimmed) {
      setResponse(null);
      setError('Veuillez saisir un mot ou une expression à rechercher.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await api.search({
        q: trimmed,
        mode: nextMode,
        engine: overrides?.engine ?? engine,
        sort: overrides?.sort ?? sortBy,
        status: overrides?.status ?? statusFilter,
        groupByBook: overrides?.groupByBook ?? groupByBook,
        page: nextPage,
        pageSize: 20,
        bookId,
        author: authorFilter,
        title: titleFilter,
        language: languageFilter,
      });
      setResponse(data);
      setOccCache({});
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors de la recherche.');
    } finally {
      setLoading(false);
    }
  }

  async function handleStepOccurrence(hit: SearchHit, delta: number) {
    const key = `${hit.book_id}-${hit.chapter_id}`;
    const cached = occCache[key];
    if (cached && cached.items.length > 0) {
      const nextIdx = (cached.index + delta + cached.items.length) % cached.items.length;
      setOccCache((prev) => ({...prev, [key]: {items: cached.items, index: nextIdx}}));
      return;
    }
    const activeQuery = query.trim();
    if (!activeQuery) return;
    setOccLoadingKey(key);
    try {
      const res = await api.getChapterOccurrences(hit.chapter_id, activeQuery, mode);
      if (res.occurrences.length === 0) return;
      const nextIdx = delta >= 0 ? Math.min(1, res.occurrences.length - 1) : res.occurrences.length - 1;
      setOccCache((prev) => ({...prev, [key]: {items: res.occurrences, index: nextIdx}}));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible de charger les occurrences.');
    } finally {
      setOccLoadingKey(null);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void executeSearch(query, mode, 1);
  }

  async function handleCopy(hit: SearchHit, excerptOverride?: string) {
    const key = `${hit.book_id}-${hit.chapter_id}`;
    try {
      await navigator.clipboard.writeText(excerptOverride ?? hit.plain_excerpt);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 1600);
    } catch {
      // Clipboard indisponible dans certains contextes sandboxés
    }
  }

  async function handleAddFavorite(hit: SearchHit, excerptOverride?: string) {
    const key = `${hit.book_id}-${hit.chapter_id}`;
    try {
      await api.addFavorite(hit.book_id, hit.chapter_id, excerptOverride ?? hit.plain_excerpt);
      setSavedFavKey(key);
      onFavoriteAdded();
      window.setTimeout(() => setSavedFavKey(null), 2000);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible d’ajouter aux favoris.');
    }
  }

  const totalPages = response ? Math.max(1, Math.ceil(response.total_results / response.page_size)) : 1;

  return (
    <div className="@container mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <h1 className="font-display text-3xl font-semibold tracking-tight text-slate-900">
          Recherche plein texte
        </h1>
        <p className="text-sm text-slate-600">
          Interroge l&apos;index SQLite FTS5 sans distinction de casse ni d&apos;accents sur l&apos;ensemble des chapitres locaux.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <div className="flex flex-col gap-3 @lg:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Rechercher un mot, une expression exacte ou AND / OR / NOT…"
              className="w-full rounded-lg border border-slate-300 bg-white py-2.5 pr-4 pl-10 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#1F4E5F] focus:ring-2 focus:ring-[#1F4E5F]/15 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="shrink-0 rounded-lg bg-[#1F4E5F] px-5 py-2.5 text-sm font-medium whitespace-nowrap text-white transition-colors hover:bg-[#173C4A] disabled:opacity-60"
          >
            {loading ? 'Recherche…' : 'Rechercher'}
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1 rounded-lg bg-slate-100 p-1">
            {MODE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => {
                  setMode(opt.value);
                  if (query.trim()) void executeSearch(query, opt.value, 1);
                }}
                className={`rounded-md px-3 py-1.5 text-xs font-medium whitespace-nowrap transition-colors ${
                  mode === opt.value
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1 rounded-lg bg-slate-100 p-1">
            {ENGINE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => {
                  setEngine(opt.value);
                  if (query.trim()) void executeSearch(query, mode, 1, {engine: opt.value});
                }}
                className={`rounded-md px-2.5 py-1.5 text-xs font-medium whitespace-nowrap transition-colors ${
                  engine === opt.value
                    ? 'bg-white text-[#1F4E5F] shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 @md:grid-cols-2 @4xl:grid-cols-4">
          <select
            value={bookId ?? ''}
            onChange={(e) => setBookId(e.target.value ? Number(e.target.value) : null)}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 focus:border-[#1F4E5F] focus:outline-none"
          >
            <option value="">Toute la bibliothèque</option>
            {books.map((b) => (
              <option key={b.id} value={b.id}>
                {b.title}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={authorFilter}
            onChange={(e) => setAuthorFilter(e.target.value)}
            placeholder="Filtrer par auteur…"
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 placeholder:text-slate-400 focus:border-[#1F4E5F] focus:outline-none"
          />
          <input
            type="text"
            value={titleFilter}
            onChange={(e) => setTitleFilter(e.target.value)}
            placeholder="Filtrer par titre…"
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 placeholder:text-slate-400 focus:border-[#1F4E5F] focus:outline-none"
          />
          <select
            value={languageFilter}
            onChange={(e) => setLanguageFilter(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 focus:border-[#1F4E5F] focus:outline-none"
          >
            <option value="">Toutes les langues</option>
            {languages.map((lang) => (
              <option key={lang} value={lang}>
                {lang.toUpperCase()}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filtrer par statut de lecture"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                if (query.trim()) void executeSearch(query, mode, 1, {status: e.target.value});
              }}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 focus:border-[#1F4E5F] focus:outline-none"
            >
              <option value="">Tous statuts</option>
              <option value="in_progress">En cours</option>
              <option value="finished">Terminés</option>
              <option value="favorites">Favoris</option>
              <option value="unread">Non lus</option>
              <option value="missing">Emplacements absents</option>
            </select>

            <select
              aria-label="Trier les résultats"
              value={sortBy}
              onChange={(e) => {
                const nextSort = e.target.value as typeof sortBy;
                setSortBy(nextSort);
                if (query.trim()) void executeSearch(query, mode, 1, {sort: nextSort});
              }}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 focus:border-[#1F4E5F] focus:outline-none"
            >
              <option value="relevance">Tri : Pertinence</option>
              <option value="title">Tri : Titre</option>
              <option value="date">Tri : Date d&apos;indexation</option>
              <option value="occurrences">Tri : Occurrences (page)</option>
            </select>
          </div>

          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={groupByBook}
              onChange={(e) => {
                setGroupByBook(e.target.checked);
                if (query.trim()) void executeSearch(query, mode, 1, {groupByBook: e.target.checked});
              }}
              className="h-3.5 w-3.5 rounded border-slate-300 text-[#1F4E5F] focus:ring-[#1F4E5F]"
            />
            Regrouper par livre
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
          <span>Exemples :</span>
          {EXAMPLE_QUERIES.map((ex) => (
            <button
              key={ex.label}
              type="button"
              onClick={() => {
                setQuery(ex.q);
                setMode(ex.mode);
                void executeSearch(ex.q, ex.mode, 1);
              }}
              className="font-mono text-[#1F4E5F] underline-offset-2 hover:underline"
            >
              {ex.label}
            </button>
          ))}
        </div>
      </form>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {response && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-200 pb-3 text-sm text-slate-600">
            <div className="tabular-nums">
              <strong className="font-semibold text-slate-900">{response.total_results}</strong> résultat{response.total_results > 1 ? 's' : ''} dans{' '}
              <strong className="font-semibold text-slate-900">{response.total_books}</strong> livre{response.total_books > 1 ? 's' : ''}
              <span className="mx-2 text-slate-300" aria-hidden="true">·</span>
              <span>{response.elapsed_ms.toFixed(1)} ms</span>
              <span className="mx-2 text-slate-300" aria-hidden="true">·</span>
              <span className="text-xs text-slate-500">
                Moteur : {response.search_engine === 'hybrid' ? 'Hybride (RRF)' : response.search_engine === 'semantic' ? 'Sémantique local' : 'FTS5'}
              </span>
            </div>
            {response.fts_expression && (
              <div className="font-mono text-xs text-slate-500">
                Expression FTS5 : {response.fts_expression}
              </div>
            )}
          </div>

          {response.warnings.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
              {response.warnings.join(' · ')}
            </div>
          )}

          {response.hits.length === 0 ? (
            <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-500">
              Aucun passage correspondant trouvé dans l&apos;index actuel.
            </div>
          ) : (
            <div className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
              {response.hits.map((hit) => {
                const key = `${hit.book_id}-${hit.chapter_id}`;
                const occState = occCache[key];
                const activeOcc = occState && occState.items[occState.index] ? occState.items[occState.index] : null;
                const displaySnippet = activeOcc ? activeOcc.snippet_html : hit.snippet_html;
                const displayExcerpt = activeOcc ? activeOcc.plain_excerpt : hit.plain_excerpt;
                const occCurrent = activeOcc ? activeOcc.index : 1;
                const occTotal = activeOcc ? activeOcc.total : hit.occurrence_count;
                const scoreParts: string[] = [];
                if (typeof hit.hybrid_score === 'number') scoreParts.push(`RRF ${hit.hybrid_score.toFixed(4)}`);
                if (typeof hit.semantic_score === 'number') scoreParts.push(`cos ${hit.semantic_score.toFixed(3)}`);
                if (typeof hit.fts_score === 'number') scoreParts.push(`BM25 ${hit.fts_score.toFixed(2)}`);
                return (
                  <article key={key} className="space-y-2.5 p-5">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h2 className="font-display text-lg font-semibold text-slate-900">
                        {hit.title}
                      </h2>
                      <div className="text-xs text-slate-500 tabular-nums">
                        <span className="font-medium text-[#1F4E5F]">{originLabel(hit.origin)}</span>
                        {scoreParts.length > 0 && (
                          <>
                            <span className="mx-1.5 text-slate-300" aria-hidden="true">·</span>
                            <span className="font-mono text-[11px]">{scoreParts.join(' · ')}</span>
                          </>
                        )}
                        <span className="mx-1.5 text-slate-300" aria-hidden="true">·</span>
                        {occTotal} occurrence{occTotal > 1 ? 's' : ''}
                        {hit.chapters_matched_in_book && hit.chapters_matched_in_book > 1 ? (
                          <>
                            <span className="mx-1.5 text-slate-300" aria-hidden="true">·</span>
                            {hit.chapters_matched_in_book} chap. correspondants
                          </>
                        ) : null}
                        {hit.language ? (
                          <>
                            <span className="mx-1.5 text-slate-300" aria-hidden="true">·</span>
                            {hit.language.toUpperCase()}
                          </>
                        ) : null}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-slate-500">
                      <span className="font-medium text-slate-700">{hit.authors || 'Auteur inconnu'}</span>
                      <span aria-hidden="true">·</span>
                      <span>
                        Chapitre {hit.chapter_order} : {hit.chapter_title}
                      </span>
                    </div>

                    <p className="max-w-3xl text-sm leading-relaxed text-slate-800">
                      {renderHighlightedExcerpt(displaySnippet)}
                    </p>

                    <div className="truncate font-mono text-xs text-slate-400" title={hit.file_path}>
                      {hit.file_path}
                    </div>

                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => onOpenChapter(hit.book_id, hit.chapter_id, query, occState ? occState.index : 0)}
                        className="inline-flex items-center gap-1.5 rounded-md bg-[#1F4E5F] px-3 py-1.5 text-xs font-medium whitespace-nowrap text-white transition-colors hover:bg-[#173C4A]"
                      >
                        <BookOpen className="h-3.5 w-3.5" />
                        Ouvrir le chapitre
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleCopy(hit, displayExcerpt)}
                        className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium whitespace-nowrap text-slate-700 transition-colors hover:bg-slate-50"
                      >
                        {copiedKey === key ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                        {copiedKey === key ? 'Copié' : 'Copier le passage'}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleAddFavorite(hit, displayExcerpt)}
                        className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium whitespace-nowrap text-slate-700 transition-colors hover:bg-slate-50"
                      >
                        {savedFavKey === key ? <Check className="h-3.5 w-3.5" /> : <Bookmark className="h-3.5 w-3.5" />}
                        {savedFavKey === key ? 'Ajouté aux favoris' : 'Ajouter aux favoris'}
                      </button>
                      {hit.occurrence_count > 1 && (
                        <div className="ml-auto flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-1 py-0.5 text-xs">
                          <button
                            type="button"
                            disabled={occLoadingKey === key}
                            onClick={() => void handleStepOccurrence(hit, -1)}
                            title="Occurrence précédente dans ce chapitre"
                            className="rounded p-1 text-slate-700 hover:bg-white disabled:opacity-40"
                          >
                            <ChevronLeft className="h-3.5 w-3.5" />
                          </button>
                          <span className="px-1.5 font-mono text-[11px] font-medium text-[#1F4E5F] tabular-nums">
                            {occCurrent} / {occTotal}
                          </span>
                          <button
                            type="button"
                            disabled={occLoadingKey === key}
                            onClick={() => void handleStepOccurrence(hit, 1)}
                            title="Occurrence suivante dans ce chapitre"
                            className="rounded p-1 text-slate-700 hover:bg-white disabled:opacity-40"
                          >
                            <ChevronRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}

          {totalPages > 1 && (
            <div className="flex items-center justify-between pt-2 text-xs text-slate-600">
              <button
                type="button"
                disabled={response.page <= 1}
                onClick={() => void executeSearch(query, mode, response.page - 1)}
                className="rounded-md border border-slate-200 bg-white px-3 py-1.5 font-medium whitespace-nowrap hover:bg-slate-50 disabled:opacity-40"
              >
                Page précédente
              </button>
              <span className="tabular-nums">
                Page {response.page} / {totalPages}
              </span>
              <button
                type="button"
                disabled={response.page >= totalPages}
                onClick={() => void executeSearch(query, mode, response.page + 1)}
                className="rounded-md border border-slate-200 bg-white px-3 py-1.5 font-medium whitespace-nowrap hover:bg-slate-50 disabled:opacity-40"
              >
                Page suivante
              </button>
            </div>
          )}
        </div>
      )}

      {!response && !error && (
        <div className="rounded-xl border border-slate-200 bg-white p-6">
          <h2 className="text-sm font-semibold text-slate-900">Syntaxe prise en charge</h2>
          <dl className="mt-3 grid grid-cols-1 gap-x-8 gap-y-3 text-sm @xl:grid-cols-2">
            <div>
              <dt className="font-mono text-xs text-[#1F4E5F]">pierre sèche</dt>
              <dd className="text-xs text-slate-600">Mode « Expression exacte » pour une suite de mots précise.</dd>
            </div>
            <div>
              <dt className="font-mono text-xs text-[#1F4E5F]">bibliotheque</dt>
              <dd className="text-xs text-slate-600">Retrouve aussi « bibliothèque », « Bibliothèque » et « BIBLIOTHÈQUE ».</dd>
            </div>
            <div>
              <dt className="font-mono text-xs text-[#1F4E5F]">courants AND salinite</dt>
              <dd className="text-xs text-slate-600">Opérateurs booléens AND, OR et exclusion NOT.</dd>
            </div>
            <div>
              <dt className="font-mono text-xs text-[#1F4E5F]">memoire -ocean</dt>
              <dd className="text-xs text-slate-600">Exclusion directe d&apos;un terme avec le préfixe tiret.</dd>
            </div>
          </dl>
        </div>
      )}
    </div>
  );
}
