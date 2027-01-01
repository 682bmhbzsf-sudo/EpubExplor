import {useEffect, useMemo, useRef, useState, type FormEvent} from 'react';
import {
  Bookmark,
  Check,
  ChevronLeft,
  ChevronRight,
  Headphones,
  Maximize2,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Play,
  RefreshCw,
  Search,
  SkipBack,
  SkipForward,
  Square,
  Volume2,
} from 'lucide-react';
import {api} from '../api';
import {splitSentences} from '../lib/sentences';
import {OCCURRENCE_ANCHOR_ID, tagOccurrenceMark} from '../lib/workspaceLayout';
import {
  WebSpeechEngine,
  cleanVoiceName,
  pickBestVoiceForLang,
  qualityLabel,
  qualityRank,
  voiceQuality,
  type TTSState,
} from '../tts/WebSpeechEngine';
import type {BookRecord, ReaderPayload} from '../types';

interface ReaderViewProps {
  books: BookRecord[];
  initialBookId: number | null;
  initialChapterId: number | null;
  initialHighlight: string;
  /** Index (0-based) de l'occurrence à afficher à l'ouverture depuis un résultat de recherche. */
  initialOccurrence?: number | null;
  /** Change à chaque demande d'ouverture, même pour un chapitre identique. */
  openRequestId?: number;
  /** Intégré à l'espace de travail à trois zones : occupe toute la hauteur de sa zone. */
  embedded?: boolean;
  onFavoriteAdded: () => void;
  onHistoryUpdated: () => void;
}

type ReaderTheme = 'paper' | 'sepia' | 'dark';
type LayoutMode = 'auto' | 'original' | 'reflowable';
type ViewMode = 'epub' | 'audio';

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
  initialOccurrence = null,
  openRequestId = 0,
  embedded = false,
  onFavoriteAdded,
  onHistoryUpdated,
}: ReaderViewProps) {
  const [activeBookId, setActiveBookId] = useState<number | null>(initialBookId ?? books[0]?.id ?? null);
  const [payload, setPayload] = useState<ReaderPayload | null>(null);
  const [fontSize, setFontSize] = useState(17);
  const [theme, setTheme] = useState<ReaderTheme>('paper');
  const [layoutMode, setLayoutMode] = useState<LayoutMode>('auto');
  const [viewMode, setViewMode] = useState<ViewMode>('epub');
  const [highlight, setHighlight] = useState(initialHighlight);
  const [searchInput, setSearchInput] = useState(initialHighlight);
  const [fullscreen, setFullscreen] = useState(false);
  const [tocVisible, setTocVisible] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [favSaved, setFavSaved] = useState(false);
  const [isFinished, setIsFinished] = useState(false);
  // Occurrence ciblée à l'ouverture depuis un résultat (positionnement par fragment #ee-occ)
  const [targetOccurrence, setTargetOccurrence] = useState<{chapterId: number; index: number} | null>(null);
  const [frameUrl, setFrameUrl] = useState<string | null>(null);

  // État TTS Web Speech API (repris de LibreLector)
  const ttsEngineRef = useRef<WebSpeechEngine | null>(null);
  const sentenceRefs = useRef<Map<number, HTMLButtonElement>>(new Map());
  const audioScrollRef = useRef<HTMLDivElement | null>(null);
  const autoAdvanceRef = useRef(false);
  const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastSavedKeyRef = useRef<string>('');
  const [chapterProgress, setChapterProgress] = useState<number>(0);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [ttsLang, setTtsLang] = useState<string>('fr');
  const [selectedVoiceURI, setSelectedVoiceURI] = useState<string>('');
  const [ttsSpeed, setTtsSpeed] = useState<number>(1.0);
  const [ttsState, setTtsState] = useState<TTSState>('idle');
  const [activeSentenceIndex, setActiveSentenceIndex] = useState<number>(0);
  const [ttsError, setTtsError] = useState<string | null>(null);

  const speechAvailable = WebSpeechEngine.isAvailable();

  const sentences = useMemo(() => {
    const text = payload?.speech_text || payload?.active_chapter?.extracted_text || '';
    return splitSentences(text);
  }, [payload?.speech_text, payload?.active_chapter?.extracted_text]);

  const filteredVoices = useMemo(() => {
    const list =
      ttsLang === 'all'
        ? [...voices]
        : voices.filter((v) => v.lang.toLowerCase().startsWith(ttsLang.toLowerCase()));
    const source = list.length > 0 ? list : [...voices];
    return source.sort((a, b) => {
      const diff = qualityRank(b) - qualityRank(a);
      if (diff !== 0) return diff;
      const aFr = a.lang.toLowerCase() === 'fr-fr' ? 0 : 1;
      const bFr = b.lang.toLowerCase() === 'fr-fr' ? 0 : 1;
      if (aFr !== bFr) return aFr - bFr;
      return a.name.localeCompare(b.name, 'fr');
    });
  }, [voices, ttsLang]);

  function refreshVoices() {
    if (!WebSpeechEngine.isAvailable()) return;
    const loaded = WebSpeechEngine.getVoices();
    setVoices(loaded);
    if (loaded.length > 0) {
      setSelectedVoiceURI((prev) => {
        if (prev && loaded.some((v) => v.voiceURI === prev)) return prev;
        return pickBestVoiceForLang(loaded, ttsLang)?.voiceURI ?? loaded[0].voiceURI;
      });
    }
  }

  useEffect(() => {
    if (!ttsEngineRef.current) {
      ttsEngineRef.current = new WebSpeechEngine();
    }
    refreshVoices();
    if (WebSpeechEngine.isAvailable()) {
      window.speechSynthesis.addEventListener('voiceschanged', refreshVoices);
    }
    return () => {
      if (saveTimerRef.current) {
        clearTimeout(saveTimerRef.current);
      }
      if (WebSpeechEngine.isAvailable()) {
        window.speechSynthesis.removeEventListener('voiceschanged', refreshVoices);
      }
      ttsEngineRef.current?.stop();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectedVoice = useMemo(
    () => filteredVoices.find((v) => v.voiceURI === selectedVoiceURI) ?? null,
    [filteredVoices, selectedVoiceURI],
  );

  function scheduleSavePosition(bookId: number, chapterId: number, ratio: number, immediate = false) {
    const clamped = Math.max(0, Math.min(1, Number.isFinite(ratio) ? ratio : 0));
    setChapterProgress(clamped);
    const key = `${bookId}:${chapterId}:${Math.round(clamped * 1000)}`;
    if (key === lastSavedKeyRef.current) return;

    const persist = () => {
      if (key === lastSavedKeyRef.current) return;
      lastSavedKeyRef.current = key;
      void api
        .saveReadingPosition(bookId, chapterId, clamped)
        .then(() => onHistoryUpdated())
        .catch(() => {
          // Ne pas bloquer la lecture si la sauvegarde échoue ponctuellement
        });
    };

    if (saveTimerRef.current) {
      clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }
    if (immediate) {
      persist();
    } else {
      saveTimerRef.current = setTimeout(persist, 650);
    }
  }

  // Recalculer automatiquement la meilleure voix lorsqu'on change la langue
  useEffect(() => {
    if (voices.length === 0) return;
    const best = pickBestVoiceForLang(voices, ttsLang);
    if (best) setSelectedVoiceURI(best.voiceURI);
  }, [ttsLang, voices]);

  // Défilement doux automatique vers la phrase active en temps réel
  useEffect(() => {
    if (viewMode !== 'audio') return;
    const el = sentenceRefs.current.get(activeSentenceIndex);
    if (el) {
      el.scrollIntoView({behavior: 'smooth', block: 'center'});
    }
  }, [activeSentenceIndex, viewMode]);


  const currentIdx = useMemo(() => {
    if (!payload) return -1;
    return payload.chapters.findIndex((c) => c.id === payload.active_chapter.id);
  }, [payload]);

  function stopTts() {
    autoAdvanceRef.current = false;
    ttsEngineRef.current?.stop();
    setTtsState('stopped');
  }

  function startReadingAt(startIdx: number, customSentences = sentences) {
    if (!speechAvailable) {
      setTtsError('La synthèse vocale Web Speech API n’est pas disponible dans ce navigateur.');
      return;
    }
    if (customSentences.length === 0) return;
    setTtsError(null);
    setViewMode('audio');
    const safeIdx = Math.max(0, Math.min(startIdx, customSentences.length - 1));
    setActiveSentenceIndex(safeIdx);

    const engine = ttsEngineRef.current ?? new WebSpeechEngine();
    ttsEngineRef.current = engine;
    engine.onSentence = (idx) => {
      setActiveSentenceIndex(idx);
      if (activeBookId !== null && payload) {
        const ratio = customSentences.length > 1 ? idx / (customSentences.length - 1) : 0;
        scheduleSavePosition(activeBookId, payload.active_chapter.id, ratio);
      }
    };
    engine.onStateChange = (s) => setTtsState(s);
    engine.onFinished = () => {
      if (payload && currentIdx >= 0 && currentIdx < payload.chapters.length - 1 && activeBookId !== null) {
        autoAdvanceRef.current = true;
        void loadChapter(activeBookId, payload.chapters[currentIdx + 1].id, searchInput);
      }
    };

    void engine
      .speak(
        customSentences.map((s) => s.text),
        safeIdx,
        ttsSpeed,
        selectedVoiceURI,
        1,
      )
      .catch((err) => {
        setTtsError(err instanceof Error ? err.message : 'Erreur de lecture vocale.');
      });
  }

  function togglePlayPause() {
    if (ttsState === 'playing') {
      ttsEngineRef.current?.pause();
      return;
    }
    if (ttsState === 'paused') {
      ttsEngineRef.current?.resume();
      return;
    }
    startReadingAt(activeSentenceIndex);
  }

  async function loadChapter(
    bookId: number,
    chapterId?: number,
    nextHighlight = highlight,
    nextLayoutMode: LayoutMode = layoutMode,
    nextTheme: ReaderTheme = theme,
    nextFontSize: number = fontSize,
  ) {
    if (!autoAdvanceRef.current) {
      ttsEngineRef.current?.stop();
    }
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
      const nextSentences = splitSentences(data.speech_text || data.active_chapter.extracted_text);
      const saved = data.reading_position;
      setIsFinished(Boolean(saved?.is_finished));
      const isSameSavedChapter = saved && saved.chapter_id === cid;
      const restoredRatio = isSameSavedChapter
        ? Math.max(0, Math.min(1, Number(saved.reading_position ?? 0)))
        : 0;
      const restoredSentenceIdx =
        nextSentences.length > 1 ? Math.round(restoredRatio * (nextSentences.length - 1)) : 0;

      setChapterProgress(restoredRatio);
      setActiveSentenceIndex(Math.max(0, Math.min(restoredSentenceIdx, Math.max(0, nextSentences.length - 1))));
      if (isSameSavedChapter) {
        lastSavedKeyRef.current = `${bookId}:${cid}:${Math.round(restoredRatio * 1000)}`;
      } else {
        // Nouveau chapitre choisi : enregistrer la reprise réelle à 0 % (sans constante arbitraire 0.1)
        scheduleSavePosition(bookId, cid, 0, true);
      }

      if (autoAdvanceRef.current) {
        autoAdvanceRef.current = false;
        if (nextSentences.length > 0) {
          startReadingAt(0, nextSentences);
        }
      }
    } catch (err) {
      autoAdvanceRef.current = false;
      setError(err instanceof Error ? err.message : 'Erreur d’ouverture du chapitre.');
    } finally {
      setLoading(false);
    }
  }

  // Ouverture demandée par le parent (bibliothèque, résultat, favori, historique).
  // Un seul chargement par demande, y compris pour un chapitre déjà affiché (openRequestId change),
  // ce qui permet au lecteur de rester monté en permanence dans l'espace de travail à trois zones.
  useEffect(() => {
    const bookId = initialBookId ?? activeBookId;
    if (bookId === null) return;
    setActiveBookId(bookId);
    setHighlight(initialHighlight);
    setSearchInput(initialHighlight);
    setTargetOccurrence(
      initialBookId !== null && initialChapterId !== null && initialHighlight
        ? {chapterId: initialChapterId, index: initialOccurrence ?? 0}
        : null,
    );
    void loadChapter(bookId, initialChapterId ?? undefined, initialHighlight);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialBookId, initialChapterId, initialHighlight, openRequestId]);

  const effectiveLayout: 'fixed' | 'reflowable' =
    layoutMode === 'original'
      ? 'fixed'
      : layoutMode === 'reflowable'
        ? 'reflowable'
        : payload?.effective_layout === 'fixed'
          ? 'fixed'
          : 'reflowable';

  // L'occurrence ciblée ne s'applique qu'au chapitre demandé (pas aux chapitres consultés ensuite)
  const occurrenceIndex =
    payload && targetOccurrence && targetOccurrence.chapterId === payload.active_chapter.id
      ? targetOccurrence.index
      : null;

  const srcDoc = useMemo(() => {
    if (!payload) return '';
    if (payload.rendered_body_html) {
      return buildSandboxedSrcDoc(
        occurrenceIndex !== null
          ? tagOccurrenceMark(payload.rendered_body_html, occurrenceIndex)
          : payload.rendered_body_html,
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
  }, [payload, fontSize, theme, effectiveLayout, occurrenceIndex]);

  // Positionnement sur le passage : document servi par URL blob: + fragment #ee-occ (aucun script
  // dans l'iframe, sandbox et CSP inchangés). Sans occurrence ciblée, rendu srcDoc d'origine.
  useEffect(() => {
    if (occurrenceIndex === null || !srcDoc.includes(`id="${OCCURRENCE_ANCHOR_ID}"`)) {
      setFrameUrl(null);
      return;
    }
    const url = URL.createObjectURL(new Blob([srcDoc], {type: 'text/html'}));
    setFrameUrl(`${url}#${OCCURRENCE_ANCHOR_ID}`);
    return () => URL.revokeObjectURL(url);
    // payload : chaque nouvelle ouverture (même chapitre) recrée l'URL et repositionne sur le passage
  }, [srcDoc, occurrenceIndex, payload]);

  function handleSearchInChapter(e: FormEvent) {
    e.preventDefault();
    setHighlight(searchInput);
    if (activeBookId !== null && payload) {
      void loadChapter(activeBookId, payload.active_chapter.id, searchInput);
    }
  }

  async function handleSaveFavorite() {
    if (!payload) return;
    const excerpt =
      sentences[activeSentenceIndex]?.text.slice(0, 240) ||
      payload.active_chapter.extracted_text.slice(0, 240);
    await api.addFavorite(payload.book.id, payload.active_chapter.id, excerpt);
    setFavSaved(true);
    onFavoriteAdded();
    window.setTimeout(() => setFavSaved(false), 1800);
  }

  async function handleToggleFinished() {
    if (!payload) return;
    const next = !isFinished;
    try {
      await api.setBookFinished(payload.book.id, next);
      setIsFinished(next);
      onHistoryUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Impossible de mettre à jour le statut.');
    }
  }

  if (books.length === 0) {
    return (
      <div className="mx-auto max-w-4xl rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-600">
        Aucun livre indexé. Importez un EPUB ou lancez un scan depuis l&apos;onglet « Disques et indexation ».
      </div>
    );
  }

  const audioSurfaceClass =
    theme === 'dark'
      ? 'bg-[#161A20] text-[#E6E4DF]'
      : theme === 'sepia'
        ? 'bg-[#F4EDE1] text-[#2F261D]'
        : 'bg-[#FCFBFA] text-[#1F2328]';

  return (
    <div
      className={
        fullscreen
          ? 'fixed inset-0 z-50 flex flex-col bg-[#F3F4F6] p-4'
          : embedded
            ? '@container flex h-full min-h-0 flex-col gap-2.5'
            : 'mx-auto flex h-[calc(100vh-5.5rem)] max-w-7xl flex-col gap-2.5'
      }
    >
      {/* Barre principale de lecture */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-slate-200 bg-white px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <button
            type="button"
            title={tocVisible ? 'Masquer la table des matières' : 'Afficher la table des matières'}
            onClick={() => setTocVisible((v) => !v)}
            className="inline-flex shrink-0 items-center gap-1 rounded-md border border-slate-200 px-2 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            {tocVisible ? <PanelLeftClose className="h-3.5 w-3.5" /> : <PanelLeftOpen className="h-3.5 w-3.5" />}
            <span className="hidden @3xl:inline">Sommaire</span>
          </button>

          <select
            value={activeBookId ?? ''}
            onChange={(e) => {
              stopTts();
              const id = Number(e.target.value);
              setActiveBookId(id);
              setTargetOccurrence(null);
              void loadChapter(id, undefined, '');
            }}
            className="max-w-[260px] truncate rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-sm font-medium text-slate-900 focus:border-[#1F5C70] focus:outline-none"
          >
            {activeBookId === null && (
              <option value="" disabled>
                Choisir un livre…
              </option>
            )}
            {books.map((b) => (
              <option key={b.id} value={b.id}>
                {b.title}
              </option>
            ))}
          </select>

          <form onSubmit={handleSearchInChapter} className="relative hidden @sm:block">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Surligner dans le chapitre…"
              className="w-48 rounded-md border border-slate-200 py-1.5 pr-2.5 pl-8 text-xs focus:border-[#1F5C70] focus:outline-none"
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
            className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-700 focus:border-[#1F5C70] focus:outline-none"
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

          {payload?.page_list && payload.page_list.length > 0 && (
            <select
              aria-label="Aller à la page EPUB"
              defaultValue=""
              onChange={(e) => {
                const chapterId = Number(e.target.value);
                if (chapterId > 0 && activeBookId !== null) {
                  stopTts();
                  void loadChapter(activeBookId, chapterId, searchInput);
                }
                e.target.value = '';
              }}
              className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 focus:border-[#1F5C70] focus:outline-none"
            >
              <option value="">Aller à la page…</option>
              {payload.page_list
                .filter((p) => p.chapter_id !== null)
                .map((p, idx) => (
                  <option key={`${p.href}-${idx}`} value={p.chapter_id ?? ''}>
                    Page {p.label}
                  </option>
                ))}
            </select>
          )}

          <button
            type="button"
            onClick={() => void handleToggleFinished()}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium whitespace-nowrap ${
              isFinished
                ? 'border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                : 'border-slate-200 text-slate-700 hover:bg-slate-50'
            }`}
          >
            <Check className="h-3.5 w-3.5" />
            {isFinished ? 'Terminé' : 'Marquer terminé'}
          </button>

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

      {/* Barre de lecture audio française (Web Speech API, inspirée de LibreLector) */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Volume2 className="mr-1 h-4 w-4 text-[#1F5C70]" />
          <button
            type="button"
            title="Phrase précédente"
            disabled={sentences.length === 0}
            onClick={() => {
              const target = Math.max(0, activeSentenceIndex - 1);
              if (ttsState === 'playing' || ttsState === 'paused') startReadingAt(target);
              else setActiveSentenceIndex(target);
            }}
            className="rounded border border-slate-200 p-1.5 text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            <SkipBack className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            disabled={!speechAvailable || sentences.length === 0}
            onClick={togglePlayPause}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#1F5C70] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#184A5B] disabled:opacity-45"
          >
            {ttsState === 'playing' ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            {ttsState === 'playing' ? 'Pause' : ttsState === 'paused' ? 'Reprendre' : 'Lire'}
          </button>

          <button
            type="button"
            title="Arrêter"
            disabled={ttsState !== 'playing' && ttsState !== 'paused'}
            onClick={stopTts}
            className="rounded border border-slate-200 p-1.5 text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            <Square className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            title="Phrase suivante"
            disabled={sentences.length === 0}
            onClick={() => {
              const target = Math.min(sentences.length - 1, activeSentenceIndex + 1);
              if (ttsState === 'playing' || ttsState === 'paused') startReadingAt(target);
              else setActiveSentenceIndex(target);
            }}
            className="rounded border border-slate-200 p-1.5 text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            <SkipForward className="h-3.5 w-3.5" />
          </button>

          <select
            aria-label="Langue des voix"
            value={ttsLang}
            onChange={(e) => setTtsLang(e.target.value)}
            className="ml-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 focus:border-[#1F5C70] focus:outline-none"
          >
            <option value="fr">Français</option>
            <option value="en">Anglais</option>
            <option value="es">Espagnol</option>
            <option value="de">Allemand</option>
            <option value="it">Italien</option>
            <option value="all">Toutes langues</option>
          </select>

          <select
            aria-label="Voix système"
            value={selectedVoiceURI}
            onChange={(e) => setSelectedVoiceURI(e.target.value)}
            className="max-w-[260px] truncate rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 focus:border-[#1F5C70] focus:outline-none"
          >
            {filteredVoices.length === 0 ? (
              <option value="">Aucune voix navigateur détectée</option>
            ) : (
              filteredVoices.map((v) => (
                <option key={v.voiceURI} value={v.voiceURI}>
                  {cleanVoiceName(v.name)} · {v.lang} ({qualityLabel(voiceQuality(v))})
                </option>
              ))
            )}
          </select>

          <button
            type="button"
            title="Actualiser les voix"
            onClick={refreshVoices}
            className="rounded border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>

          <select
            aria-label="Vitesse de lecture"
            value={ttsSpeed}
            onChange={(e) => setTtsSpeed(Number(e.target.value))}
            className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs tabular-nums text-slate-700 focus:border-[#1F5C70] focus:outline-none"
          >
            {[0.75, 0.9, 1.0, 1.15, 1.25, 1.5, 1.75, 2.0].map((val) => (
              <option key={val} value={val}>
                {val}×
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-1 rounded-md bg-slate-100 p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setViewMode('epub')}
            className={`rounded px-2.5 py-1 font-medium whitespace-nowrap ${
              viewMode === 'epub' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            Vue EPUB
          </button>
          <button
            type="button"
            onClick={() => setViewMode('audio')}
            className={`inline-flex items-center gap-1 rounded px-2.5 py-1 font-medium whitespace-nowrap ${
              viewMode === 'audio' ? 'bg-white text-[#1F5C70] shadow-xs' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Headphones className="h-3.5 w-3.5" />
            Suivi phrase ({sentences.length})
          </button>
        </div>
      </div>

      {(error || ttsError) && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2 text-xs text-red-800">
          {error || ttsError}
        </div>
      )}

      <div
        className={`grid min-h-0 flex-1 grid-cols-1 gap-3 ${
          tocVisible ? 'grid-rows-[auto_minmax(0,1fr)] @3xl:grid-cols-[240px_1fr] @3xl:grid-rows-1' : '@3xl:grid-cols-1'
        }`}
      >
        {tocVisible && (
        <aside className="flex max-h-44 min-h-0 flex-col rounded-xl border border-slate-200 bg-white @3xl:max-h-none">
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
                    stopTts();
                    if (activeBookId !== null) void loadChapter(activeBookId, ch.id, searchInput);
                  }}
                  className={`block w-full rounded-md px-3 py-2 text-left text-xs transition-colors ${
                    active
                      ? 'bg-[#1F5C70]/10 font-semibold text-[#1F5C70]'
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
                stopTts();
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
                stopTts();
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
        )}

        <div className="relative min-h-[460px] overflow-hidden rounded-xl border border-slate-200 bg-white">
          {loading && (
            <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/80 text-sm text-slate-500">
              Chargement du chapitre…
            </div>
          )}

          {viewMode === 'audio' ? (
            <div
              ref={audioScrollRef}
              onScroll={(e) => {
                if (ttsState === 'playing' || !payload || activeBookId === null) return;
                const el = e.currentTarget;
                const maxScroll = el.scrollHeight - el.clientHeight;
                if (maxScroll > 20) {
                  scheduleSavePosition(activeBookId, payload.active_chapter.id, el.scrollTop / maxScroll);
                }
              }}
              className={`h-full overflow-y-auto px-6 py-8 @xl:px-10 ${audioSurfaceClass}`}
            >
              <div className="mx-auto max-w-3xl space-y-2">
                <h2 className="mb-4 text-lg font-semibold">
                  {payload?.active_chapter.chapter_title}
                </h2>
                <p className="mb-5 text-xs opacity-65">
                  Cliquez sur n&apos;importe quelle phrase pour démarrer ou reprendre la lecture à cet endroit exact.
                </p>
                {sentences.map((sent) => {
                  const isActive = sent.index === activeSentenceIndex;
                  return (
                    <button
                      key={sent.index}
                      ref={(el) => {
                        if (el) sentenceRefs.current.set(sent.index, el);
                        else sentenceRefs.current.delete(sent.index);
                      }}
                      type="button"
                      onClick={() => startReadingAt(sent.index)}
                      style={{fontSize: `${fontSize}px`, lineHeight: 1.68}}
                      className={`block w-full rounded-lg px-3.5 py-2 text-left font-serif transition-colors ${
                        isActive
                          ? 'bg-amber-200/90 text-slate-950 shadow-xs ring-1 ring-amber-400/70'
                          : theme === 'dark'
                            ? 'hover:bg-white/5'
                            : 'hover:bg-slate-900/5'
                      }`}
                    >
                      <span className="mr-2 font-mono text-[11px] opacity-45 tabular-nums">
                        {sent.index + 1}
                      </span>
                      {sent.text}
                    </button>
                  );
                })}
                {sentences.length === 0 && (
                  <div className="py-10 text-center text-sm opacity-60">
                    Aucune phrase exploitable dans ce chapitre.
                  </div>
                )}
              </div>
            </div>
          ) : (
            <iframe
              key={frameUrl ?? 'srcdoc'}
              title={payload?.active_chapter.chapter_title ?? 'Lecteur EPUB sécurisé'}
              sandbox=""
              data-testid="reader-frame"
              {...(frameUrl ? {src: frameUrl} : {srcDoc})}
              className="h-full w-full border-0"
            />
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
        <span>
          {viewMode === 'audio'
            ? `Lecture synchronisée · Phrase ${sentences.length > 0 ? activeSentenceIndex + 1 : 0} / ${sentences.length} (${
                selectedVoice
                  ? selectedVoice.localService
                    ? 'voix navigateur locale — hors ligne'
                    : 'voix navigateur réseau — peut nécessiter Internet'
                  : 'Web Speech API du navigateur ; hors ligne complet via Piper/eSpeak sur Debian 13'
              })`
            : 'Contenu EPUB affiché dans un bac à sable strict (JavaScript désactivé, requêtes réseau externes bloquées).'}
        </span>
        {payload && (
          <span className="tabular-nums">
            {effectiveLayout === 'fixed'
              ? `Original / page fixe${payload.page_width && payload.page_height ? ` (${payload.page_width}×${payload.page_height}px)` : ''}`
              : 'Texte adapté'}{' '}
            · Chapitre {payload.active_chapter.chapter_order} / {payload.chapters.length} ·{' '}
            Progression {Math.round(chapterProgress * 100)} % ·{' '}
            {payload.active_chapter.word_count.toLocaleString('fr-FR')} mots
          </span>
        )}
      </div>
    </div>
  );
}
