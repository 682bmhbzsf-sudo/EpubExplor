export type TTSState = 'idle' | 'playing' | 'paused' | 'stopped';
export type VoiceQuality = 'enhanced' | 'network' | 'standard';

function isIOS(): boolean {
  return typeof navigator !== 'undefined' && /iPhone|iPad|iPod/.test(navigator.userAgent);
}

/**
 * Classement qualité adapté de LibreLector :
 * enhanced (voix locale téléchargée / neurale) > network (streaming navigateur) > standard (compacte).
 */
export function voiceQuality(v: SpeechSynthesisVoice): VoiceQuality {
  if (!v.localService) return 'network';
  if (/compact/i.test(v.voiceURI)) return 'standard';
  if (/espeak|mbrola/i.test(v.name) && !/enhanced|premium|natural|neural/i.test(v.name)) return 'standard';
  return 'enhanced';
}

export function qualityRank(v: SpeechSynthesisVoice): number {
  const q = voiceQuality(v);
  return q === 'enhanced' ? 3 : q === 'network' ? 2 : 1;
}

export function qualityLabel(q: VoiceQuality): string {
  if (q === 'enhanced') return 'Locale · hors ligne';
  if (q === 'network') return 'Réseau · peut nécessiter Internet';
  return 'Locale standard · hors ligne';
}

export function cleanVoiceName(name: string): string {
  return name.replace(/\s*\((enhanced|premium)\)/i, '').trim();
}

export function pickBestVoiceForLang(
  voices: SpeechSynthesisVoice[],
  langPrefix: string,
): SpeechSynthesisVoice | undefined {
  const pref = langPrefix.toLowerCase();
  const matching =
    pref === 'all' || !pref
      ? voices
      : voices.filter((v) => v.lang.toLowerCase().startsWith(pref));
  if (matching.length === 0) return voices[0];
  return [...matching].sort((a, b) => {
    const rankDiff = qualityRank(b) - qualityRank(a);
    if (rankDiff !== 0) return rankDiff;
    const aExact = a.lang.toLowerCase() === 'fr-fr' ? 0 : 1;
    const bExact = b.lang.toLowerCase() === 'fr-fr' ? 0 : 1;
    if (aExact !== bExact) return aExact - bExact;
    return a.name.localeCompare(b.name, 'fr');
  })[0];
}

/**
 * Moteur Web Speech API adapté de LibreLector (WebSpeechEngine.ts) avec lecture
 * phrase par phrase, gestion du keep-alive iOS et arrêt propre par génération.
 */
export class WebSpeechEngine {
  private _state: TTSState = 'idle';
  private _aborted = false;
  private _gen = 0;
  private _keepAlive: ReturnType<typeof setInterval> | null = null;

  onSentence?: (index: number) => void;
  onFinished?: () => void;
  onStateChange?: (state: TTSState) => void;

  static isAvailable(): boolean {
    return typeof window !== 'undefined' && 'speechSynthesis' in window;
  }

  static getVoices(): SpeechSynthesisVoice[] {
    if (!WebSpeechEngine.isAvailable()) return [];
    return window.speechSynthesis.getVoices() ?? [];
  }

  private _setState(s: TTSState): void {
    this._state = s;
    this.onStateChange?.(s);
  }

  private _clearKeepAlive(): void {
    if (this._keepAlive !== null) {
      clearInterval(this._keepAlive);
      this._keepAlive = null;
    }
  }

  async speak(
    sentences: string[],
    startIndex: number,
    speed: number,
    voiceURI: string,
    volume = 1,
  ): Promise<void> {
    if (!WebSpeechEngine.isAvailable()) return;
    const gen = ++this._gen;
    window.speechSynthesis.cancel();
    this._aborted = false;
    this._setState('playing');

    this._clearKeepAlive();
    if (isIOS()) {
      this._keepAlive = setInterval(() => {
        if (window.speechSynthesis.speaking) {
          window.speechSynthesis.pause();
          window.speechSynthesis.resume();
        }
      }, 10000);
    }

    const voices = WebSpeechEngine.getVoices();
    const voice =
      voices.find((v) => v.voiceURI === voiceURI) ??
      pickBestVoiceForLang(voices, 'fr') ??
      null;

    try {
      for (let i = Math.max(0, startIndex); i < sentences.length; i++) {
        if (this._aborted || this._gen !== gen) break;
        const text = sentences[i]?.trim();
        if (!text) {
          this.onSentence?.(i);
          continue;
        }
        this.onSentence?.(i);
        await new Promise<void>((resolve, reject) => {
          if (this._aborted || this._gen !== gen) {
            resolve();
            return;
          }
          const utt = new SpeechSynthesisUtterance(text);
          if (voice) utt.voice = voice;
          utt.lang = voice?.lang ?? 'fr-FR';
          utt.rate = Math.max(0.5, Math.min(2.5, speed));
          utt.volume = Math.max(0, Math.min(1, volume));
          utt.onend = () => resolve();
          utt.onerror = (e) => {
            if (e.error === 'interrupted' || e.error === 'canceled') resolve();
            else reject(new Error(`Web Speech API : ${e.error}`));
          };
          window.speechSynthesis.speak(utt);
        });
      }
    } catch (err) {
      this._clearKeepAlive();
      if (!this._aborted && this._gen === gen) {
        this._setState('stopped');
        throw err;
      }
      return;
    }

    this._clearKeepAlive();
    if (!this._aborted && this._gen === gen) {
      this._setState('stopped');
      this.onFinished?.();
    }
  }

  pause(): void {
    if (!WebSpeechEngine.isAvailable() || this._state !== 'playing') return;
    this._clearKeepAlive();
    if (isIOS()) {
      this._gen++;
      window.speechSynthesis.cancel();
    } else {
      window.speechSynthesis.pause();
    }
    this._setState('paused');
  }

  resume(): void {
    if (!WebSpeechEngine.isAvailable() || this._state !== 'paused') return;
    if (!isIOS()) {
      window.speechSynthesis.resume();
    }
    this._setState('playing');
  }

  stop(): void {
    this._gen++;
    this._aborted = true;
    this._clearKeepAlive();
    if (WebSpeechEngine.isAvailable()) {
      window.speechSynthesis.cancel();
    }
    if (this._state !== 'idle') {
      this._setState('stopped');
    }
  }
}
