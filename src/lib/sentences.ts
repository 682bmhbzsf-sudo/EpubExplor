export interface SentenceItem {
  index: number;
  text: string;
  charStart: number;
  charEnd: number;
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
    .replace(/\n{2,}/g, '\n\n')
    .replace(/[ \t]+/g, ' ')
    .trim();

  if (!normalized) return [];

  const paragraphs = normalized.split(/\n\n+/);
  const sentences: SentenceItem[] = [];
  let cursor = 0;

  for (const para of paragraphs) {
    const cleanPara = para.replace(/\s+/g, ' ').trim();
    if (!cleanPara) continue;

    const paraStart = Math.max(0, normalized.indexOf(cleanPara.slice(0, 20), cursor));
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
        if (nextChar && nextChar === nextChar.toLowerCase() && nextChar !== nextChar.toUpperCase()) {
          continue;
        }
      }

      if (candidate.length >= 2) {
        sentences.push({
          index: sentences.length,
          text: candidate,
          charStart: paraStart + segStart,
          charEnd: paraStart + punctEnd,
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
      });
    }
    cursor = paraStart + para.length;
  }

  return sentences;
}
