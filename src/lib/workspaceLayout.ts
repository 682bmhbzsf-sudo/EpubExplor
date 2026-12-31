/**
 * Logique pure de l'espace de travail à trois zones (Bibliothèque | Résultats | Lecteur).
 * Sans dépendance au DOM : testée par `npm run test:ui-logic` (node --test via tsx).
 */

export type PaneId = 'library' | 'results' | 'reader';

export const PANE_ORDER: PaneId[] = ['library', 'results', 'reader'];
export const PANE_LABELS: Record<PaneId, string> = {
  library: 'Bibliothèque',
  results: 'Résultats',
  reader: 'Lecteur',
};

/** Largeur minimale d'une zone (px) et seuil sous lequel une seule zone est affichée à la fois. */
export const MIN_PANE_PX = 260;
export const MULTI_PANE_MIN_CONTAINER_PX = 960;

export interface WorkspaceState {
  /** Fractions de largeur de chaque zone (normalisées sur les zones visibles). */
  fractions: Record<PaneId, number>;
  visible: Record<PaneId, boolean>;
  maximized: boolean;
  /** Visibilité mémorisée avant maximisation, restaurée à l'identique. */
  visibleBeforeMax: Record<PaneId, boolean> | null;
}

export const DEFAULT_FRACTIONS: Record<PaneId, number> = {library: 0.24, results: 0.32, reader: 0.44};

export function initialWorkspaceState(): WorkspaceState {
  return {
    fractions: {...DEFAULT_FRACTIONS},
    visible: {library: true, results: true, reader: true},
    maximized: false,
    visibleBeforeMax: null,
  };
}

export function visiblePanes(state: WorkspaceState): PaneId[] {
  return PANE_ORDER.filter((p) => state.visible[p]);
}

/** Largeurs en pixels des zones visibles, respectant la largeur minimale quand c'est possible. */
export function computePaneWidths(state: WorkspaceState, containerPx: number, handlePx = 6): Record<PaneId, number> {
  const panes = visiblePanes(state);
  const widths: Record<PaneId, number> = {library: 0, results: 0, reader: 0};
  if (panes.length === 0 || containerPx <= 0) return widths;
  const available = Math.max(0, containerPx - handlePx * (panes.length - 1));
  const total = panes.reduce((acc, p) => acc + Math.max(0.0001, state.fractions[p]), 0);
  let used = 0;
  panes.forEach((p, idx) => {
    if (idx === panes.length - 1) {
      widths[p] = Math.max(0, available - used);
    } else {
      widths[p] = Math.round((available * Math.max(0.0001, state.fractions[p])) / total);
      used += widths[p];
    }
  });
  // Garantir le minimum en le prenant sur les voisines plus larges (sans dépasser l'espace disponible)
  if (available >= MIN_PANE_PX * panes.length) {
    for (const p of panes) {
      let deficit = MIN_PANE_PX - widths[p];
      if (deficit <= 0) continue;
      for (const q of [...panes].sort((a, b) => widths[b] - widths[a])) {
        if (q === p || deficit <= 0) continue;
        const spare = widths[q] - MIN_PANE_PX;
        if (spare <= 0) continue;
        const take = Math.min(spare, deficit);
        widths[q] -= take;
        widths[p] += take;
        deficit -= take;
      }
    }
  }
  return widths;
}

/**
 * Déplace le séparateur situé à droite de `leftPane` de `deltaPx` (positif = vers la droite).
 * Seules les deux zones adjacentes visibles changent ; chacune garde au moins MIN_PANE_PX.
 */
export function dragSeparator(
  state: WorkspaceState,
  leftPane: PaneId,
  deltaPx: number,
  containerPx: number,
): WorkspaceState {
  const panes = visiblePanes(state);
  const i = panes.indexOf(leftPane);
  if (i < 0 || i >= panes.length - 1) return state;
  const rightPane = panes[i + 1];
  const widths = computePaneWidths(state, containerPx);
  const pairTotal = widths[leftPane] + widths[rightPane];
  const minLeft = Math.min(MIN_PANE_PX, pairTotal / 2);
  const newLeft = Math.max(minLeft, Math.min(pairTotal - minLeft, widths[leftPane] + deltaPx));
  const newRight = pairTotal - newLeft;
  const sumAll = panes.reduce((acc, p) => acc + widths[p], 0) || 1;
  const fractions = {...state.fractions};
  for (const p of panes) {
    const w = p === leftPane ? newLeft : p === rightPane ? newRight : widths[p];
    fractions[p] = w / sumAll;
  }
  return {...state, fractions};
}

/** Replie ou rouvre une zone. Le lecteur ne se replie jamais (il peut être maximisé). */
export function setPaneVisible(state: WorkspaceState, pane: PaneId, visible: boolean): WorkspaceState {
  if (pane === 'reader' && !visible) return state;
  if (state.visible[pane] === visible) return state;
  const next: WorkspaceState = {...state, visible: {...state.visible, [pane]: visible}};
  if (visible && state.maximized) {
    next.maximized = false;
    next.visibleBeforeMax = null;
  }
  return next;
}

export function setReaderMaximized(state: WorkspaceState, maximized: boolean): WorkspaceState {
  if (maximized === state.maximized) return state;
  if (maximized) {
    return {
      ...state,
      maximized: true,
      visibleBeforeMax: {...state.visible},
      visible: {library: false, results: false, reader: true},
    };
  }
  return {
    ...state,
    maximized: false,
    visible: state.visibleBeforeMax ? {...state.visibleBeforeMax, reader: true} : {library: true, results: true, reader: true},
    visibleBeforeMax: null,
  };
}

/** Rend une zone visible (navigation latérale) sans replier les autres. */
export function focusPane(state: WorkspaceState, pane: PaneId): WorkspaceState {
  let next = state;
  if (next.maximized && pane !== 'reader') next = setReaderMaximized(next, false);
  return setPaneVisible(next, pane, true);
}

/**
 * Marque la N-ième balise <mark> (0-based) d'un HTML déjà surligné par le serveur avec un id cible,
 * pour que le lecteur s'y positionne par simple fragment d'URL (#ee-occ), sans JavaScript dans l'iframe.
 * Si l'index dépasse le nombre de marques, la dernière est retenue. Retourne le HTML inchangé sans marque.
 */
export const OCCURRENCE_ANCHOR_ID = 'ee-occ';

export function tagOccurrenceMark(bodyHtml: string, occurrenceIndex: number): string {
  const total = (bodyHtml.match(/<mark>/g) || []).length;
  if (total === 0) return bodyHtml;
  const target = Math.max(0, Math.min(total - 1, Math.floor(occurrenceIndex)));
  let seen = -1;
  return bodyHtml.replace(/<mark>/g, (m) => {
    seen += 1;
    return seen === target
      ? `<mark id="${OCCURRENCE_ANCHOR_ID}" style="outline: 2px solid #EA580C; outline-offset: 1px; scroll-margin-top: 30vh;">`
      : m;
  });
}
