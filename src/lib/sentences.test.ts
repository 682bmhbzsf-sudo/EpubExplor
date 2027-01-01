import assert from 'node:assert/strict';
import {test} from 'node:test';

import {joinFragment, splitSentences} from './sentences.ts';

// Texte tel qu'extrait d'une page pdf2htmlEX : une ligne visuelle par paragraphe.
const PDF_LINES = [
  'V', 'e', 'n', 't',
  'La longue histoire des climats', '—',
  'Jusqu’au XIV', 'e', 'siècle',
  'Un continent montagneux au pôle Sud',
  'Il y a 50 millions d’années, il fait chaud. Ensuite,',
  'l’existence de vastes calottes glaciaires résulte de',
  'conditions géographiques réunies au Quaternaire. Vers',
  '34 millions d’années, le froid arrive. Des vents violents d’ouest (40',
  'es', 'rugissants) isolent le continent. La chaleur reçue sur',
  'Terre. Milanković a calculé trois cycles',
  '\ue0ac: l’excentricité, l’inclinaison et la précession.',
  'Banquise permanente',
].join('\n\n');

const texts = () => splitSentences(PDF_LINES).map((s) => s.text);

test('les lignes coupées par la mise en page forment des phrases entières', () => {
  const all = texts();
  assert.ok(all.includes('Il y a 50 millions d’années, il fait chaud.'));
  assert.ok(all.includes(
    'Ensuite, l’existence de vastes calottes glaciaires résulte de conditions géographiques réunies au Quaternaire.',
  ));
  assert.ok(all.includes('Vers 34 millions d’années, le froid arrive.'));
  assert.ok(all.includes('La chaleur reçue sur Terre.'));
  assert.ok(all.includes('Milanković a calculé trois cycles : l’excentricité, l’inclinaison et la précession.'));
});

test('les exposants détachés sont recollés', () => {
  const all = texts();
  assert.ok(all.includes('Jusqu’au XIVe siècle'));
  assert.ok(all.includes('Des vents violents d’ouest (40es rugissants) isolent le continent.'));
});

test('titres et lettres isolées restent séparés', () => {
  const all = texts();
  assert.ok(all.includes('La longue histoire des climats'));
  assert.ok(all.includes('Un continent montagneux au pôle Sud'));
  assert.ok(all.includes('Banquise permanente'));
  assert.ok(!all.some((t) => t.includes('V e n')));
});

test('le repère de surlignage est le premier morceau visible', () => {
  const sentences = splitSentences(PDF_LINES);
  const merged = sentences.find((s) => s.text.startsWith('Ensuite,'));
  assert.equal(merged?.anchor, 'Ensuite,');
  const whole = sentences.find((s) => s.text.startsWith('Il y a 50'));
  assert.equal(whole?.anchor, whole?.text);
  assert.equal(splitSentences('Une seule phrase.')[0].anchor, '');
});

test('les paragraphes ordinaires ne sont pas recollés', () => {
  const text = [
    'Chapitre premier', 'Le matin se leva sur la vallée.', '« Partons », dit-elle.',
    '2.2.3', 'Le compartiment plasmatique', 'Abréviations', '12 juin',
  ].join('\n\n');
  assert.deepEqual(splitSentences(text).map((s) => s.text), [
    'Chapitre premier', 'Le matin se leva sur la vallée.', '« Partons », dit-elle.',
    '2.2.3', 'Le compartiment plasmatique', 'Abréviations', '12 juin',
  ]);
});

test('abréviations françaises et règles de recollage', () => {
  assert.deepEqual(splitSentences('M. Dupont arrive. Il salue Mme. Durand.').map((s) => s.text), [
    'M. Dupont arrive.', 'Il salue Mme. Durand.',
  ]);
  assert.equal(joinFragment('Il fait chaud.', 'Ensuite'), null);
  assert.equal(joinFragment('reçue sur', 'Terre.'), ' ');
  assert.equal(joinFragment('climato-', 'logique'), '');
});
