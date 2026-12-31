/**
 * Tests de la logique pure de l'espace de travail à trois zones (exécution : `npm run test:ui-logic`).
 */
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {
  MIN_PANE_PX,
  OCCURRENCE_ANCHOR_ID,
  computePaneWidths,
  dragSeparator,
  focusPane,
  initialWorkspaceState,
  setPaneVisible,
  setReaderMaximized,
  tagOccurrenceMark,
  visiblePanes,
} from './workspaceLayout';

const W = 1200;

function sum(widths: Record<string, number>): number {
  return Object.values(widths).reduce((a, b) => a + b, 0);
}

test('trois zones visibles simultanément par défaut, ordre Bibliothèque | Résultats | Lecteur', () => {
  const s = initialWorkspaceState();
  assert.deepEqual(visiblePanes(s), ['library', 'results', 'reader']);
  const w = computePaneWidths(s, W, 6);
  assert.equal(sum(w), W - 12);
  for (const pane of ['library', 'results', 'reader'] as const) assert.ok(w[pane] >= MIN_PANE_PX, pane);
  assert.ok(w.reader > w.results && w.results > w.library);
});

test('repli et réouverture de chaque zone : espace redistribué, largeurs restaurées', () => {
  const s0 = initialWorkspaceState();
  const w0 = computePaneWidths(s0, W);
  for (const pane of ['library', 'results'] as const) {
    const folded = setPaneVisible(s0, pane, false);
    const wf = computePaneWidths(folded, W);
    assert.equal(wf[pane], 0);
    assert.equal(sum(wf), W - 6, 'deux zones et un séparateur');
    assert.ok(wf.reader > w0.reader);
    const reopened = setPaneVisible(folded, pane, true);
    assert.deepEqual(computePaneWidths(reopened, W), w0, 'largeurs identiques après réouverture');
  }
  // Le lecteur ne se replie pas
  assert.equal(setPaneVisible(s0, 'reader', false), s0);
});

test('maximisation temporaire du lecteur et restauration à l’identique', () => {
  const folded = setPaneVisible(initialWorkspaceState(), 'library', false);
  const max = setReaderMaximized(folded, true);
  assert.deepEqual(visiblePanes(max), ['reader']);
  assert.equal(computePaneWidths(max, W).reader, W);
  const restored = setReaderMaximized(max, false);
  assert.deepEqual(visiblePanes(restored), ['results', 'reader'], 'la zone repliée avant reste repliée');
  // Rouvrir une zone pendant la maximisation sort du mode maximisé
  const reopened = setPaneVisible(max, 'results', true);
  assert.equal(reopened.maximized, false);
  // Navigation vers la Bibliothèque pendant la maximisation : disposition d'avant restaurée + zone demandée
  assert.deepEqual(visiblePanes(focusPane(max, 'library')), ['library', 'results', 'reader']);
});

test('redimensionnement par séparateur : seules les zones adjacentes changent, minimum respecté', () => {
  const s0 = initialWorkspaceState();
  const w0 = computePaneWidths(s0, W);
  const s1 = dragSeparator(s0, 'library', 80, W);
  const w1 = computePaneWidths(s1, W);
  assert.equal(w1.library, w0.library + 80);
  assert.equal(w1.results, w0.results - 80);
  assert.equal(w1.reader, w0.reader);
  // Tirer très loin : bornage au minimum
  const s2 = dragSeparator(s0, 'results', 5000, W);
  const w2 = computePaneWidths(s2, W);
  assert.equal(w2.reader, MIN_PANE_PX);
  const s3 = dragSeparator(s0, 'library', -5000, W);
  assert.equal(computePaneWidths(s3, W).library, MIN_PANE_PX);
  // Séparateur inexistant (dernière zone) : sans effet
  assert.equal(dragSeparator(s0, 'reader', 50, W), s0);
});

test('fenêtre redimensionnée : proportions conservées, jamais de débordement', () => {
  const s = dragSeparator(initialWorkspaceState(), 'library', 60, W);
  for (const width of [960, 1024, 1366, 1920, 2560]) {
    const w = computePaneWidths(s, width);
    assert.equal(sum(w), width - 12, `largeur ${width}`);
    for (const pane of ['library', 'results', 'reader'] as const) assert.ok(w[pane] >= MIN_PANE_PX, `${pane}@${width}`);
  }
  const tiny = computePaneWidths(s, 500);
  assert.ok(sum(tiny) <= 500);
});

test('marquage de l’occurrence ciblée pour le positionnement du lecteur', () => {
  const html = '<h1>La <mark>lumière</mark></h1><p class="a">Une <mark>lumière</mark> et une <mark>Lumière</mark>.</p>';
  const tagged = tagOccurrenceMark(html, 1);
  assert.equal((tagged.match(new RegExp(`id="${OCCURRENCE_ANCHOR_ID}"`, 'g')) || []).length, 1);
  assert.ok(tagged.indexOf(`id="${OCCURRENCE_ANCHOR_ID}"`) > tagged.indexOf('<p class="a">'));
  assert.equal(tagged.replace(/<mark id="ee-occ"[^>]*>/, '<mark>'), html, 'HTML inchangé hormis la marque ciblée');
  const last = tagOccurrenceMark(html, 99);
  assert.ok(last.indexOf(`id="${OCCURRENCE_ANCHOR_ID}"`) > last.indexOf('et une'), 'index trop grand : dernière marque');
  assert.equal(tagOccurrenceMark('<p>sans marque</p>', 0), '<p>sans marque</p>');
});
