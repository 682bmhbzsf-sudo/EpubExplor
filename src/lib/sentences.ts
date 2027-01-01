export interface SentenceItem {
  index: number;
  text: string;
  charStart: number;
  charEnd: number;
  /**
   * Début de la phrase tel qu'il apparaît d'un seul tenant dans le rendu : pour les EPUB
   * convertis depuis un PDF (une ligne visuelle par bloc), une phrase recollée s'étend sur
   * plusieurs blocs. Vide quand la phrase tient dans un seul bloc.
   */
  anchor: string;
}

/** Mots-outils après lesquels une ligne coupée continue la même phrase (portage de tts_engine.py). */
const LINKING_WORDS = new Set([
  'à', 'au', 'aux', 'de', 'des', 'du', 'd’', 'le', 'la', 'les', 'l’', 'un', 'une',
  'et', 'ou', 'ni', 'mais', 'en', 'dans', 'sur', 'sous', 'par', 'pour', 'avec', 'sans',
  'vers', 'chez', 'entre', 'que', 'qui', 'dont', 'où', 'son', 'sa', 'ses', 'leur',
  'leurs', 'ce', 'cet', 'cette', 'ces', 'notre', 'votre', 'est', 'sont', 'a', 'ont',
  'the', 'of', 'and', 'to', 'in', 'on', 'for', 'with', 'by', 'an',
]);
// Glyphes de la zone d'usage privé (polices embarquées des conversions PDF) et espaces fines
const ODD_SPACES_RE = /[\ue000-\uf8ff\u202f\u2009\u2007]/g;
const ZERO_WIDTH_RE = /[\u200b\u200c\u200d\u2060\ufeff\u00ad]/g;
const NUMBER_THEN_WORD_RE = /^\d[\d  ]*\s+[a-zà-öø-ÿ’']/;
const TERMINAL_END_RE = /[.!?…:]["'»”)\]*\s]*$/;
const ORDINAL_SUFFIX_RE = /^(?:e|er|re|ère|es|ers|res|ème|èmes|eme|emes)$/;
const ORDINAL_BASE_RE = /(?:\d|\b[IVXLCDM]{2,})$/;
const isLower = (ch: string) => ch !== ch.toUpperCase() && ch === ch.toLowerCase();

/**
 * Séparateur à insérer pour recoller `next` à `prev` s'ils forment une même phrase,
 * ou null s'ils doivent rester des paragraphes distincts.
 */
export function joinFragment(prev: string, next: string): string | null {
  if (ORDINAL_SUFFIX_RE.test(next) && ORDINAL_BASE_RE.test(prev)) return ''; // XIV + e → XIVe
  if (TERMINAL_END_RE.test(prev)) return null;
  // Libellés de carte écrits lettre par lettre : ne pas les assembler
  if ([...prev].length === 1 || [...next].length === 1) return null;
  const lastToken = prev.slice(prev.lastIndexOf(' ') + 1);
  if (prev.endsWith('’') || prev.endsWith("'")) return '';
  if (prev.endsWith('-') && lastToken.length > 1) return '';
  const first = next[0];
  if (isLower(first) || ':;,.!?…)»”'.includes(first)) return ' ';
  if (NUMBER_THEN_WORD_RE.test(next) && (isLower(lastToken[0] ?? '') || LINKING_WORDS.has(lastToken.toLowerCase()))) {
    return ' ';
  }
  if (/[,;(—–]$/.test(prev)) return ' ';
  if (LINKING_WORDS.has(lastToken.toLowerCase())) return ' ';
  return null;
}

interface MergedParagraph {
  text: string;
  first: number;
  starts: number[];
}

function mergeLineFragments(fragments: string[]): MergedParagraph[] {
  const merged: MergedParagraph[] = [];
  fragments.forEach((frag, i) => {
    const last = merged[merged.length - 1];
    if (last) {
      const sep = joinFragment(last.text, frag);
      if (sep !== null) {
        last.starts.push(last.text.length + sep.length);
        last.text = last.text + sep + frag;
        return;
      }
    }
    merged.push({text: frag, first: i, starts: [0]});
  });
  return merged;
}

const FR_ABBREVIATIONS = new Set([
  'm', 'mme', 'mlle', 'mm', 'mmes', 'dr', 'pr', 'st', 'ste', 'sr', 'mgr',
  'cf', 'p', 'pp', 'vol', 'ch', 'chap', 'fig', 'ex', 'etc', 'al', 'av', 'ap',
  'env', 'éd', 'ed', 'n', 'no', 'art', 'coll', 'dir', 'trad', 'op', 'cit',
  'ibid', 'vs', 'mr', 'mrs', 'ms', 'jr',
]);

/**
 * Tokeniseur de phrases adapté de LibreLector (sentences.ts) avec gestion
 * des abréviations françaises et des retours de paragraphe.
 */
export function splitSentences(text: string): SentenceItem[] {
  const normalized = text
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .replace(/\u00a0/g, ' ')
    .replace(ZERO_WIDTH_RE, '')
    .replace(ODD_SPACES_RE, ' ')
    .replace(/\n{2,}/g, '\n\n')
    .replace(/[ \t]+/g, ' ')
    .trim();

  if (!normalized) return [];

  const fragments: string[] = [];
  const fragmentOffsets: number[] = [];
  let cursor = 0;
  for (const para of normalized.split(/\n\n+/)) {
    const cleanPara = para.replace(/\s+/g, ' ').trim();
    if (!cleanPara) continue;
    let paraStart = normalized.indexOf(para.slice(0, 20).trim(), cursor);
    if (paraStart === -1) paraStart = cursor;
    fragments.push(cleanPara);
    fragmentOffsets.push(paraStart);
    cursor = paraStart + para.length;
  }

  const sentences: SentenceItem[] = [];
  for (const {text: cleanPara, first, starts} of mergeLineFragments(fragments)) {
    const paraStart = fragmentOffsets[first];
    const anchorFor = (start: number, end: number): string => {
      if (starts.length === 1) return '';
      const cut = starts.find((st) => st > start) ?? end;
      return cleanPara.slice(start, Math.min(cut, end)).trim();
    };

    const re = /([.!?…]+(?:\s*["'»”)\]])*)(\s+)/g;
    let segStart = 0;
    let match: RegExpExecArray | null;

    while ((match = re.exec(cleanPara)) !== null) {
      const punct = match[1];
      const punctEnd = match.index + punct.length;
      const candidate = cleanPara.slice(segStart, punctEnd).trim();

      if (punct.startsWith('.') && punct.replace(/["'»”)\]]/g, '').length === 1) {
        const beforeDot = cleanPara.slice(segStart, match.index + 1).match(/([A-Za-zÀ-ÖØ-öø-ÿ.-]+)\.$/);
        if (beforeDot) {
          const tok = beforeDot[1].replace(/^\.+|\.+$/g, '').toLowerCase();
          if (FR_ABBREVIATIONS.has(tok) || (tok.length === 1 && /[A-Z]/.test(beforeDot[1]))) {
            continue;
          }
          if (candidate.toLowerCase().endsWith('j.-c.')) {
            continue;
          }
        }
      }
      if (/[»”"]/.test(punct)) {
        const nextChar = cleanPara[match.index + match[0].length];
        if (nextChar && isLower(nextChar)) {
          continue;
        }
      }

      if (candidate.length >= 2) {
        sentences.push({
          index: sentences.length,
          text: candidate,
          charStart: paraStart + segStart,
          charEnd: paraStart + punctEnd,
          anchor: anchorFor(segStart, punctEnd),
        });
      }
      segStart = match.index + match[0].length;
    }

    const tail = cleanPara.slice(segStart).trim();
    if (tail.length >= 2) {
      sentences.push({
        index: sentences.length,
        text: tail,
        charStart: paraStart + segStart,
        charEnd: paraStart + segStart + tail.length,
        anchor: anchorFor(segStart, cleanPara.length),
      });
    }
  }

  return sentences;
}
