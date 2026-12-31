import {useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode} from 'react';
import {Maximize2, Minimize2, PanelsTopLeft, RotateCcw} from 'lucide-react';
import {
  MULTI_PANE_MIN_CONTAINER_PX,
  PANE_LABELS,
  PANE_ORDER,
  computePaneWidths,
  dragSeparator,
  focusPane,
  initialWorkspaceState,
  setPaneVisible,
  setReaderMaximized,
  visiblePanes,
  type PaneId,
  type WorkspaceState,
} from '../lib/workspaceLayout';

interface WorkspaceLayoutProps {
  library: ReactNode;
  results: ReactNode;
  reader: ReactNode;
  /** Zone mise en avant par la navigation latérale ; `focusNonce` change à chaque demande. */
  focus: PaneId;
  focusNonce: number;
}

const HANDLE_PX = 6;
const KEYBOARD_STEP_PX = 32;

/**
 * Espace de travail à trois zones simultanées. Les trois vues restent montées en permanence :
 * replier une zone la masque (display: none) sans perdre ses filtres, résultats ou sa position.
 */
export function WorkspaceLayout({library, results, reader, focus, focusNonce}: WorkspaceLayoutProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [containerPx, setContainerPx] = useState(0);
  const [state, setState] = useState<WorkspaceState>(initialWorkspaceState);
  // Écran étroit : une seule zone à la fois (onglets), contenu des autres conservé
  const [singlePane, setSinglePane] = useState<PaneId>('results');
  const dragRef = useRef<{pane: PaneId; startX: number; startState: WorkspaceState} | null>(null);

  useLayoutEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const update = () => setContainerPx(el.clientWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    setState((s) => focusPane(s, focus));
    setSinglePane(focus);
  }, [focus, focusNonce]);

  const multi = containerPx === 0 || containerPx >= MULTI_PANE_MIN_CONTAINER_PX;
  const widths = computePaneWidths(state, containerPx, HANDLE_PX);
  const shown = visiblePanes(state);

  const onHandlePointerDown = useCallback(
    (pane: PaneId) => (e: PointerEvent<HTMLDivElement>) => {
      e.preventDefault();
      (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
      dragRef.current = {pane, startX: e.clientX, startState: state};
    },
    [state],
  );

  const onHandlePointerMove = useCallback(
    (e: PointerEvent<HTMLDivElement>) => {
      const drag = dragRef.current;
      if (!drag) return;
      setState(dragSeparator(drag.startState, drag.pane, e.clientX - drag.startX, containerPx));
    },
    [containerPx],
  );

  const onHandlePointerUp = useCallback((e: PointerEvent<HTMLDivElement>) => {
    dragRef.current = null;
    try {
      (e.currentTarget as HTMLDivElement).releasePointerCapture(e.pointerId);
    } catch {
      // capture déjà relâchée
    }
  }, []);

  const onHandleKeyDown = useCallback(
    (pane: PaneId) => (e: KeyboardEvent<HTMLDivElement>) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault();
      const delta = e.key === 'ArrowLeft' ? -KEYBOARD_STEP_PX : KEYBOARD_STEP_PX;
      setState((s) => dragSeparator(s, pane, delta, containerPx));
    },
    [containerPx],
  );

  const content: Record<PaneId, ReactNode> = {library, results, reader};

  const toggleBtn = (pane: PaneId) => {
    const active = multi ? state.visible[pane] : singlePane === pane;
    return (
      <button
        key={pane}
        type="button"
        aria-pressed={active}
        data-testid={`toggle-${pane}`}
        onClick={() => {
          if (!multi) {
            setSinglePane(pane);
            return;
          }
          setState((s) => setPaneVisible(s, pane, !s.visible[pane]));
        }}
        disabled={multi && pane === 'reader'}
        title={
          multi
            ? pane === 'reader'
              ? 'Le lecteur reste toujours affiché'
              : `${state.visible[pane] ? 'Replier' : 'Déplier'} la zone ${PANE_LABELS[pane]}`
            : `Afficher la zone ${PANE_LABELS[pane]}`
        }
        className={`rounded-md border px-2.5 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
          active
            ? 'border-[#1F4E5F]/30 bg-[#E6EEF1] text-[#1F4E5F]'
            : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
        } disabled:cursor-default`}
      >
        {PANE_LABELS[pane]}
      </button>
    );
  };

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="workspace">
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-200 bg-white px-3 py-1.5">
        <PanelsTopLeft className="h-4 w-4 text-[#1F4E5F]" aria-hidden="true" />
        <span className="mr-2 text-xs font-semibold text-slate-800">Espace de travail</span>
        {PANE_ORDER.map(toggleBtn)}
        {multi && (
          <>
            <button
              type="button"
              data-testid="maximize-reader"
              aria-pressed={state.maximized}
              onClick={() => setState((s) => setReaderMaximized(s, !s.maximized))}
              className="ml-1 inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
            >
              {state.maximized ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
              {state.maximized ? 'Restaurer les zones' : 'Maximiser le lecteur'}
            </button>
            <button
              type="button"
              data-testid="reset-layout"
              onClick={() => setState(initialWorkspaceState())}
              className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium whitespace-nowrap text-slate-700 hover:bg-slate-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Réinitialiser
            </button>
          </>
        )}
      </div>

      <div ref={containerRef} className="flex min-h-0 flex-1" data-testid="workspace-panes">
        {PANE_ORDER.map((pane) => {
          const isVisible = multi ? state.visible[pane] : singlePane === pane;
          const idx = shown.indexOf(pane);
          const hasHandle = multi && isVisible && idx >= 0 && idx < shown.length - 1;
          return (
            <div key={pane} className={isVisible ? 'contents' : 'hidden'}>
              <section
                data-pane={pane}
                data-visible={isVisible ? 'true' : 'false'}
                aria-label={PANE_LABELS[pane]}
                style={multi ? {width: widths[pane], flex: '0 0 auto'} : {flex: '1 1 auto'}}
                className={`@container min-h-0 min-w-0 ${
                  pane === 'reader' ? 'flex flex-col overflow-hidden p-3' : 'overflow-y-auto px-4 py-5'
                } ${pane === 'reader' ? 'bg-[#F5F6F8]' : 'bg-[#F5F6F8]'}`}
              >
                {content[pane]}
              </section>
              {hasHandle && (
                <div
                  role="separator"
                  aria-orientation="vertical"
                  aria-label={`Redimensionner ${PANE_LABELS[pane]} / ${PANE_LABELS[shown[idx + 1]]}`}
                  aria-valuenow={Math.round(widths[pane])}
                  tabIndex={0}
                  data-testid={`handle-${pane}`}
                  onPointerDown={onHandlePointerDown(pane)}
                  onPointerMove={onHandlePointerMove}
                  onPointerUp={onHandlePointerUp}
                  onPointerCancel={onHandlePointerUp}
                  onKeyDown={onHandleKeyDown(pane)}
                  style={{width: HANDLE_PX}}
                  className="shrink-0 cursor-col-resize bg-slate-200 transition-colors hover:bg-[#1F4E5F] focus:bg-[#1F4E5F] focus:outline-none"
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
