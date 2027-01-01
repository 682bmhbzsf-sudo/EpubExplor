"""Moteur de synthèse vocale locale (TTS) et découpage en phrases pour la lecture synchronisée.

Adapté des briques Python et Web de LibreLector :
- Piper TTS (voix neuronales locales `.onnx` dans ~/.local/share/epub-explorer/voices
  ou ~/.local/share/LibreLector/voices).
- Speech Dispatcher (`spd-say`, standard sur Debian 13).
- eSpeak NG (`espeak-ng`, repli léger hors ligne).

Toutes les commandes externes sont exécutées sans shell (shell=False), avec des listes
d'arguments strictes et séparateur `--` avant tout texte utilisateur.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Abréviations françaises et usuelles pour éviter les coupures de phrases prématurées
_FR_ABBREVIATIONS = {
    "m", "mme", "mlle", "mm", "mmes", "dr", "pr", "st", "ste", "sr", "mgr",
    "cf", "p", "pp", "vol", "ch", "chap", "fig", "ex", "etc", "al", "av", "ap",
    "env", "éd", "ed", "n", "no", "art", "coll", "dir", "trad", "op", "cit",
    "ibid", "vs", "mr", "mrs", "ms", "jr", "sr", "j.-c",
}

_SENTENCE_BREAK_RE = re.compile(r'([.!?…]+(?:\s*["\'»”)\]])*)(\s+)')
_PIPER_NAME_RE = re.compile(
    r"^([a-z]{2,3})[_-]([A-Z]{2})[_-](.+?)[_-](x_low|low|medium|high)$",
    re.IGNORECASE,
)

VOICE_DIRS = (
    Path.home() / ".local" / "share" / "epub-explorer" / "voices",
    Path.home() / ".local" / "share" / "LibreLector" / "voices",
)


@dataclass(frozen=True)
class Sentence:
    """Phrase extraite avec ses offsets de caractères dans le texte normalisé."""

    index: int
    text: str
    char_start: int
    char_end: int
    # Début de la phrase tel qu'il apparaît d'un seul tenant dans le rendu : pour les EPUB
    # convertis depuis un PDF (une ligne visuelle par bloc), une phrase recollée s'étend sur
    # plusieurs blocs et la recherche dans la page ne trouve que son premier morceau.
    anchor: str = ""

    @property
    def highlight_text(self) -> str:
        return self.anchor or self.text


@dataclass(frozen=True)
class TTSVoice:
    """Voix locale disponible pour la synthèse vocale hors ligne."""

    id: str
    label: str
    engine: str  # "piper" | "speech_dispatcher" | "espeak"
    lang: str  # Code BCP-47 normalisé (ex: "fr-FR", "fr", "en-US")
    quality: str  # "enhanced" | "standard"
    voice_arg: str = ""
    model_path: str = ""
    # Locuteur d'un modèle Piper multi-locuteurs (`--speaker`) ; -1 pour un modèle à voix unique
    speaker_id: int = -1


def _quality_rank(voice: TTSVoice) -> int:
    """Priorité inspirée de LibreLector : neuronale locale > Speech Dispatcher > eSpeak."""
    if voice.engine == "piper" and voice.quality == "enhanced":
        return 4
    if voice.engine == "piper":
        return 3
    if voice.engine == "speech_dispatcher":
        return 2
    return 1


_PIPER_TIER_RANK = {"high": 3, "medium": 2, "low": 1, "x_low": 0}


def _piper_tier_rank(voice: TTSVoice) -> int:
    """Niveau du modèle Piper d'après son nom (…-high.onnx > …-medium > …-low > …-x_low)."""
    if voice.engine != "piper" or not voice.model_path:
        return -1
    m = _PIPER_NAME_RE.match(Path(voice.model_path).stem)
    return _PIPER_TIER_RANK.get(m.group(4).lower(), -1) if m else -1


_FR_LINKING_WORDS = {
    "à", "au", "aux", "de", "des", "du", "d’", "le", "la", "les", "l’", "un", "une",
    "et", "ou", "ni", "mais", "en", "dans", "sur", "sous", "par", "pour", "avec", "sans",
    "vers", "chez", "entre", "que", "qui", "dont", "où", "son", "sa", "ses", "leur",
    "leurs", "ce", "cet", "cette", "ces", "notre", "votre", "est", "sont", "a", "ont",
    "the", "of", "and", "to", "in", "on", "for", "with", "by", "an",
}
# Glyphes de la zone d'usage privé (polices embarquées des conversions PDF) et espaces fines
_ODD_SPACES_RE = re.compile(r"[\ue000-\uf8ff\u202f\u2009\u2007]")
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_NUMBER_THEN_WORD_RE = re.compile(r"^\d[\d  ]*\s+[a-zà-öø-ÿ’']")
_TERMINAL_END_RE = re.compile(r"[.!?…:][\"'»”)\]*\s]*$")
_ORDINAL_SUFFIX_RE = re.compile(r"^(?:e|er|re|ère|es|ers|res|ème|èmes|eme|emes)$")
_ORDINAL_BASE_RE = re.compile(r"(?:\d|\b[IVXLCDM]{2,})$")


def _join_fragment(prev: str, nxt: str) -> Optional[str]:
    """
    Séparateur à insérer pour recoller `nxt` à `prev` s'ils forment une même phrase,
    ou None s'ils doivent rester des paragraphes distincts.

    Les EPUB issus d'une conversion PDF (pdf2htmlEX, etc.) placent chaque ligne visuelle
    dans son propre bloc : sans ce recollage, chaque ligne serait lue comme une phrase.
    """
    if _ORDINAL_SUFFIX_RE.match(nxt) and _ORDINAL_BASE_RE.search(prev):
        return ""  # XIV + e → XIVe ; 40 + es → 40es (exposants détachés)
    if _TERMINAL_END_RE.search(prev):
        return None
    # Libellés de carte écrits lettre par lettre : ne pas les assembler en charabia
    if len(prev) == 1 or len(nxt) == 1:
        return None
    last_token = prev.rsplit(" ", 1)[-1]
    if prev.endswith(("’", "'")):
        return ""
    if prev.endswith("-") and len(last_token) > 1:
        return ""
    first = nxt[0]
    if first.islower() or first in ":;,.!?…)»”":
        return " "
    # « Vers » / « 34 millions d’années » ; mais pas « … plasmatique » / « 2.2.3 »
    if (
        _NUMBER_THEN_WORD_RE.match(nxt)
        and (last_token[:1].islower() or last_token.lower() in _FR_LINKING_WORDS)
    ):
        return " "
    if prev.endswith((",", ";", "(", "—", "–")):
        return " "
    # Ligne coupée après un mot-outil : « … reçue sur » / « Terre. »
    if last_token.lower() in _FR_LINKING_WORDS:
        return " "
    return None


def _merge_line_fragments(fragments: List[str]) -> List[Tuple[str, int, List[int]]]:
    """
    Regroupe les fragments consécutifs d'une même phrase.

    Renvoie, pour chaque paragraphe obtenu : (texte, indice du premier fragment,
    positions dans le texte où commence chaque fragment recollé).
    """
    merged: List[Tuple[str, int, List[int]]] = []
    for i, frag in enumerate(fragments):
        if merged:
            text, first, starts = merged[-1]
            sep = _join_fragment(text, frag)
            if sep is not None:
                starts.append(len(text) + len(sep))
                merged[-1] = (text + sep + frag, first, starts)
                continue
        merged.append((frag, i, [0]))
    return merged


def split_sentences(text: str) -> List[Sentence]:
    """
    Découpe un texte en phrases propres en préservant les abréviations françaises
    courantes (M., Mme., Dr., cf., p., etc., J.-C.) et les guillemets fermants.
    """
    if not text:
        return []
    normalized = (
        text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\u00a0", " ")
    )
    normalized = _ODD_SPACES_RE.sub(" ", _ZERO_WIDTH_RE.sub("", normalized))
    # Préserver les retours de paragraphe comme limites de phrase naturelles
    normalized = re.sub(r"\n{2,}", "\n\n", normalized)
    normalized = re.sub(r"[ \t]+", " ", normalized).strip()
    if not normalized:
        return []

    sentences: List[Sentence] = []
    fragments: List[str] = []
    fragment_offsets: List[int] = []
    cursor = 0
    for para in re.split(r"\n\n+", normalized):
        para_clean = re.sub(r"\s+", " ", para).strip()
        if not para_clean:
            continue
        para_start = normalized.find(para[:20].strip(), cursor)
        if para_start == -1:
            para_start = cursor
        fragments.append(para_clean)
        fragment_offsets.append(para_start)
        cursor = para_start + len(para)

    for para_clean, first_fragment, frag_starts in _merge_line_fragments(fragments):
        # Offsets approximatifs pour un paragraphe recollé : repérés sur son premier fragment
        para_start = fragment_offsets[first_fragment]

        def anchor_for(start: int, end: int) -> str:
            if len(frag_starts) == 1:
                return ""
            cut = next((s for s in frag_starts if s > start), end)
            return para_clean[start:min(cut, end)].strip()

        seg_start = 0
        for match in _SENTENCE_BREAK_RE.finditer(para_clean):
            punct = match.group(1)
            punct_end = match.end(1)
            candidate = para_clean[seg_start:punct_end].strip()
            # Vérifier si le dernier jeton avant '.' est une abréviation française
            if punct.startswith(".") and len(punct.rstrip("\"'»”)]")) == 1:
                word_before_dot = re.search(r"([A-Za-zÀ-ÖØ-öø-ÿ.-]+)\.$", para_clean[seg_start:match.start(1) + 1])
                if word_before_dot:
                    token = word_before_dot.group(1).strip(".").lower()
                    if token in _FR_ABBREVIATIONS or (len(token) == 1 and token.isupper()):
                        continue
                    if token == "c" and candidate.lower().endswith("j.-c."):
                        continue
            # Incise de dialogue française : « Bonjour ! » dit-il.
            if any(q in punct for q in ("»", "”", '"')):
                next_pos = match.end(2)
                if next_pos < len(para_clean) and para_clean[next_pos].islower():
                    continue

            if len(candidate) >= 2:
                abs_start = para_start + seg_start
                abs_end = para_start + punct_end
                sentences.append(
                    Sentence(
                        index=len(sentences),
                        text=candidate,
                        char_start=abs_start,
                        char_end=abs_end,
                        anchor=anchor_for(seg_start, punct_end),
                    )
                )
            seg_start = match.end(2)

        tail = para_clean[seg_start:].strip()
        if len(tail) >= 2:
            abs_start = para_start + seg_start
            sentences.append(
                Sentence(
                    index=len(sentences),
                    text=tail,
                    char_start=abs_start,
                    char_end=abs_start + len(tail),
                    anchor=anchor_for(seg_start, len(para_clean)),
                )
            )

    return sentences


def text_skeleton(text: str) -> Tuple[str, List[int]]:
    """
    Squelette de comparaison : lettres et chiffres en minuscules, avec la position de chacun
    dans le texte d'origine. Espaces, coupures de ligne et ponctuation n'y comptent pas, ce qui
    permet de retrouver une phrase recollée dans un rendu découpé en blocs.
    (Même règle que le script de surlignage injecté dans Qt WebEngine.)
    """
    chars: List[str] = []
    positions: List[int] = []
    for i, ch in enumerate(text):
        if ch.isalnum():
            chars.append(ch.lower()[:1])
            positions.append(i)
    return "".join(chars), positions


def locate_sentence(haystack: str, sentence: str, hint_ratio: float = 0.0, after: int = -1) -> Optional[Tuple[int, int]]:
    """
    Position (début, fin exclue) de `sentence` dans `haystack`, en comparant leurs squelettes.
    Si la phrase apparaît plusieurs fois : première occurrence après `after`, sinon la plus proche
    de `hint_ratio` (position relative attendue). Si la phrase entière est introuvable, repli sur
    son début (40 premiers caractères de squelette).
    """
    hay, positions = text_skeleton(haystack)
    needle, _ = text_skeleton(sentence)
    if not hay or len(needle) < 2:
        return None
    for probe in (needle, needle[:40]):
        if len(probe) < 2:
            continue
        starts: List[int] = []
        idx = hay.find(probe)
        while idx != -1:
            starts.append(idx)
            idx = hay.find(probe, idx + 1)
        if not starts:
            continue
        span = min(len(needle), len(hay))
        after_skel = next((k for k, pos in enumerate(positions) if pos > after), len(positions)) if after >= 0 else -1
        following = [st for st in starts if st >= after_skel] if after_skel >= 0 else []
        target = hint_ratio * len(hay)
        start = following[0] if following else min(starts, key=lambda st: abs(st - target))
        end = min(start + span, len(positions)) - 1
        return positions[start], positions[end] + 1
    return None


def find_piper_binary() -> Optional[str]:
    """
    Cherche Piper dans le PATH, puis dans ~/.local/bin (installation `pipx` ou `pip --user`) :
    lancée depuis le menu du bureau, l'application n'hérite pas toujours de ce dossier dans son PATH.
    """
    search_path = os.pathsep.join(
        p for p in (os.environ.get("PATH", ""), str(Path.home() / ".local" / "bin")) if p
    )
    for name in ("piper", "piper-tts"):
        found = shutil.which(name, path=search_path)
        if found:
            return found
    return None


DEFAULT_PIPER_SAMPLE_RATE = 22050


# Au-delà, un modèle multi-locuteurs (ex. LibriTTS : 904 locuteurs) n'expose que ses premiers
# locuteurs dans la liste des voix, pour rester utilisable.
MAX_LISTED_SPEAKERS = 12


@dataclass(frozen=True)
class PiperModelInfo:
    sample_rate: int = DEFAULT_PIPER_SAMPLE_RATE
    num_speakers: int = 1
    # (nom, identifiant) triés par identifiant
    speakers: Tuple[Tuple[str, int], ...] = ()
    language: str = ""  # ex. "fr_FR" (champ language.code du .onnx.json)


def piper_model_info(model_path: str | Path) -> PiperModelInfo:
    """Lit la configuration `<modèle>.onnx.json` d'une voix Piper (valeurs par défaut si absente)."""
    config = Path(str(model_path) + ".json")
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return PiperModelInfo()
    if not isinstance(data, dict):
        return PiperModelInfo()
    try:
        rate = int((data.get("audio") or {}).get("sample_rate") or DEFAULT_PIPER_SAMPLE_RATE)
    except (TypeError, ValueError, AttributeError):
        rate = DEFAULT_PIPER_SAMPLE_RATE
    if not 8000 <= rate <= 96000:
        rate = DEFAULT_PIPER_SAMPLE_RATE
    try:
        num = max(1, int(data.get("num_speakers") or 1))
    except (TypeError, ValueError):
        num = 1
    raw_map = data.get("speaker_id_map") or {}
    speakers: List[Tuple[str, int]] = []
    if isinstance(raw_map, dict):
        for name, sid in raw_map.items():
            try:
                speakers.append((str(name), int(sid)))
            except (TypeError, ValueError):
                continue
    if num > 1 and not speakers:
        speakers = [(str(i), i) for i in range(num)]
    speakers.sort(key=lambda item: item[1])
    lang = data.get("language") or {}
    code = str(lang.get("code") or "") if isinstance(lang, dict) else ""
    return PiperModelInfo(sample_rate=rate, num_speakers=num, speakers=tuple(speakers), language=code)


def piper_sample_rate(model_path: str | Path) -> int:
    """
    Fréquence d'échantillonnage d'un modèle Piper, lue dans son `.onnx.json`
    (16 000 Hz pour la plupart des modèles low / x_low, 22 050 Hz en général, parfois 44 100 Hz).
    Lire le flux brut à une autre fréquence accélère ou ralentit la voix.
    """
    return piper_model_info(model_path).sample_rate


def find_audio_player(sample_rate: int = DEFAULT_PIPER_SAMPLE_RATE) -> Optional[List[str]]:
    """Détecte le lecteur PCM brut disponible sur Debian 13 (PipeWire / PulseAudio / ALSA)."""
    rate = str(int(sample_rate))
    if shutil.which("aplay"):
        return ["aplay", "-q", "-r", rate, "-f", "S16_LE", "-t", "raw", "-"]
    if shutil.which("pw-cat"):
        return ["pw-cat", "--playback", "--format", "s16", "--rate", rate, "--channels", "1", "-"]
    if shutil.which("pacat"):
        return ["pacat", "--playback", "--format=s16le", f"--rate={rate}", "--channels=1"]
    return None


def _parse_piper_model_meta(model_path: Path) -> Tuple[str, str, str]:
    """Déduit (lang, label, quality) à partir du nom de fichier Piper `.onnx`."""
    stem = model_path.stem
    m = _PIPER_NAME_RE.match(stem)
    if m:
        lang = f"{m.group(1).lower()}-{m.group(2).upper()}"
        speaker = m.group(3).replace("_", " ").replace("-", " ").title()
        tier = m.group(4).lower().replace("_", " ")
        quality = "enhanced" if tier in {"medium", "high"} else "standard"
        label = f"{speaker} ({tier}) — Piper neuronal [{lang}]"
        return lang, label, quality
    return "fr-FR", f"{stem} — Piper neuronal", "enhanced"


def discover_local_voices(extra_dirs: Optional[List[Path]] = None) -> List[TTSVoice]:
    """Découvre automatiquement les voix hors ligne installées (Piper, Speech Dispatcher, eSpeak NG)."""
    voices: List[TTSVoice] = []
    seen_models: set[str] = set()

    # 1) Voix neuronales Piper (.onnx) dans ~/.local/share/epub-explorer/voices et LibreLector/voices
    piper_bin = find_piper_binary()
    audio_cmd = find_audio_player()
    if piper_bin and audio_cmd:
        dirs = list(VOICE_DIRS) + list(extra_dirs or [])
        for folder in dirs:
            if not folder.is_dir():
                continue
            try:
                for onnx in sorted(folder.glob("*.onnx")):
                    real = str(onnx.resolve())
                    if real in seen_models:
                        continue
                    seen_models.add(real)
                    lang, label, quality = _parse_piper_model_meta(onnx)
                    info = piper_model_info(onnx)
                    if not _PIPER_NAME_RE.match(onnx.stem) and info.language:
                        lang = info.language.replace("_", "-")
                    if info.num_speakers <= 1:
                        voices.append(
                            TTSVoice(
                                id=f"piper:{real}",
                                label=label,
                                engine="piper",
                                lang=lang,
                                quality=quality,
                                model_path=real,
                            )
                        )
                        continue
                    # Modèle multi-locuteurs : une entrée par locuteur (`--speaker <id>`)
                    base, _, suffix = label.partition(" — ")
                    for speaker_name, speaker_id in info.speakers[:MAX_LISTED_SPEAKERS]:
                        voices.append(
                            TTSVoice(
                                id=f"piper:{real}#{speaker_id}",
                                label=f"{base} · {speaker_name.replace('_', ' ').title()} — {suffix}",
                                engine="piper",
                                lang=lang,
                                quality=quality,
                                model_path=real,
                                speaker_id=speaker_id,
                            )
                        )
            except OSError:
                continue

    # 2) Speech Dispatcher (spd-say)
    if shutil.which("spd-say"):
        voices.append(
            TTSVoice(
                id="spd:fr",
                label="Français — Speech Dispatcher (système)",
                engine="speech_dispatcher",
                lang="fr",
                quality="standard",
                voice_arg="fr",
            )
        )
        for code, name in (("en", "Anglais"), ("es", "Espagnol"), ("de", "Allemand"), ("it", "Italien")):
            voices.append(
                TTSVoice(
                    id=f"spd:{code}",
                    label=f"{name} — Speech Dispatcher (système)",
                    engine="speech_dispatcher",
                    lang=code,
                    quality="standard",
                    voice_arg=code,
                )
            )

    # 3) eSpeak NG (repli léger sans démon)
    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak_bin:
        found_espeak = False
        try:
            proc = subprocess.run(
                [espeak_bin, "--voices"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0:
                lines = proc.stdout.splitlines()[1:]
                for line in lines:
                    parts = line.split()
                    if len(parts) < 4:
                        continue
                    lang = parts[1].strip()
                    voice_name = parts[3].strip()
                    if not lang.lower().startswith(("fr", "en", "es", "de", "it")):
                        continue
                    voices.append(
                        TTSVoice(
                            id=f"espeak:{lang}",
                            label=f"{voice_name} — eSpeak NG [{lang}]",
                            engine="espeak",
                            lang=lang,
                            quality="standard",
                            voice_arg=lang,
                        )
                    )
                    found_espeak = True
        except Exception:
            pass
        if not found_espeak:
            voices.append(
                TTSVoice(
                    id="espeak:fr",
                    label="Français — eSpeak NG [fr]",
                    engine="espeak",
                    lang="fr",
                    quality="standard",
                    voice_arg="fr",
                )
            )

    # Trier par qualité décroissante puis par langue française prioritaire
    voices.sort(
        key=lambda v: (
            -_quality_rank(v),
            0 if v.lang.lower().startswith("fr") else 1,
            v.label.lower(),
        )
    )
    return voices


def pick_best_voice(voices: List[TTSVoice], preferred_lang: str = "fr") -> Optional[TTSVoice]:
    """Sélectionne automatiquement la meilleure voix disponible pour une langue donnée."""
    if not voices:
        return None
    pref = preferred_lang.strip().lower()
    if pref and pref != "all":
        matching = [v for v in voices if v.lang.lower().startswith(pref)]
        if matching:
            matching.sort(
                key=lambda v: (
                    -_quality_rank(v),
                    -_piper_tier_rank(v),
                    0 if v.lang.lower() in {f"{pref}-{pref}", "fr-fr"} else 1,
                    v.label.lower(),
                )
            )
            return matching[0]
    return sorted(voices, key=lambda v: (-_quality_rank(v), -_piper_tier_rank(v), v.label.lower()))[0]


def clamp_speed(speed: float) -> float:
    return max(0.5, min(2.5, float(speed)))


def build_piper_command(piper_bin: str, model_path: str, speed: float = 1.0, speaker_id: int = -1) -> List[str]:
    spd = clamp_speed(speed)
    cmd = [
        piper_bin,
        "--model",
        str(model_path),
        "--output_raw",
        "--length_scale",
        f"{1.0 / spd:.2f}",
    ]
    cfg = Path(model_path).with_suffix(".onnx.json")
    if cfg.exists():
        cmd.extend(["--config", str(cfg)])
    if speaker_id >= 0:
        cmd.extend(["--speaker", str(int(speaker_id))])
    return cmd


def build_spd_command(text: str, language: str = "fr", speed: float = 1.0) -> List[str]:
    spd = clamp_speed(speed)
    rate = max(-100, min(100, int(round((spd - 1.0) * 100))))
    lang = re.sub(r"[^a-zA-Z-]", "", language or "fr")[:10] or "fr"
    # `--` protège contre tout texte commençant par `-`
    return ["spd-say", "-w", "-l", lang, "-r", str(rate), "--", text]


def build_espeak_command(espeak_bin: str, text: str, voice_arg: str = "fr", speed: float = 1.0) -> List[str]:
    spd = clamp_speed(speed)
    wpm = max(80, min(420, int(round(165 * spd))))
    voice = re.sub(r"[^a-zA-Z0-9_+-]", "", voice_arg or "fr")[:24] or "fr"
    return [espeak_bin, "-v", voice, "-s", str(wpm), "--", text]


def estimate_sentence_duration_s(sentence_text: str, speed: float = 1.0) -> float:
    """Estime la durée de prononciation d'une phrase française pour synchroniser le surlignage Piper."""
    spd = clamp_speed(speed)
    # Débit moyen français naturel : ~14.5 caractères/s hors pauses de ponctuation
    chars = max(1, len(sentence_text.strip()))
    pauses = (
        sentence_text.count(",") * 0.16
        + sentence_text.count(";") * 0.25
        + sentence_text.count(":") * 0.25
        + 0.32
    )
    return max(0.45, ((chars / 14.5) + pauses) / spd)


class LocalTTSPlayer:
    """Lecteur audio asynchrone phrase par phrase (Piper, Speech Dispatcher ou eSpeak NG)."""

    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._play_proc: Optional[subprocess.Popen[bytes]] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._lock = threading.Lock()
        self._state = "idle"  # "idle" | "playing" | "paused" | "stopped"
        self._current_index = 0
        self._sentences: List[Sentence] = []
        self._voice: Optional[TTSVoice] = None
        self._speed = 1.0

        self.on_sentence: Optional[Callable[[int], None]] = None
        self.on_state: Optional[Callable[[str], None]] = None
        self.on_finished: Optional[Callable[[], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def current_index(self) -> int:
        with self._lock:
            return self._current_index

    def _set_state(self, new_state: str) -> None:
        with self._lock:
            self._state = new_state
        if self.on_state:
            self.on_state(new_state)

    def _kill_procs(self) -> None:
        for proc in (self._play_proc, self._proc):
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=0.8)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._proc = None
        self._play_proc = None

    def start(
        self,
        sentences: List[Sentence],
        voice: TTSVoice,
        start_index: int = 0,
        speed: float = 1.0,
    ) -> None:
        self.stop()
        if not sentences:
            return
        self._sentences = list(sentences)
        self._voice = voice
        self._speed = clamp_speed(speed)
        self._current_index = max(0, min(start_index, len(sentences) - 1))
        self._stop_event.clear()
        self._pause_event.set()
        self._set_state("playing")

        self._thread = threading.Thread(
            target=self._run_loop,
            args=(self._current_index,),
            daemon=True,
            name="EpubExplorer-TTS",
        )
        self._thread.start()

    def pause(self) -> None:
        if self.state != "playing":
            return
        self._pause_event.clear()
        self._kill_procs()
        if self._voice and self._voice.engine == "speech_dispatcher" and shutil.which("spd-say"):
            try:
                subprocess.run(["spd-say", "--cancel"], timeout=1, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        self._set_state("paused")

    def resume(self) -> None:
        if self.state != "paused" or not self._voice or not self._sentences:
            return
        # Relancer proprement depuis la phrase exacte mise en pause
        self.start(self._sentences, self._voice, start_index=self._current_index, speed=self._speed)

    def stop(self) -> None:
        self._stop_event.set()
        self._pause_event.set()
        self._kill_procs()
        if self._voice and self._voice.engine == "speech_dispatcher" and shutil.which("spd-say"):
            try:
                subprocess.run(["spd-say", "--cancel"], timeout=1, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.5)
        self._thread = None
        if self.state != "idle":
            self._set_state("stopped")

    def _run_loop(self, start_index: int) -> None:
        voice = self._voice
        if voice is None:
            return
        try:
            if voice.engine == "piper":
                self._run_piper(voice, start_index)
            else:
                self._run_per_sentence(voice, start_index)
        except Exception as exc:
            logger.error("Erreur moteur TTS %s : %s", voice.engine, exc)
            if self.on_error:
                self.on_error(str(exc))
            self._set_state("stopped")
            return

        if not self._stop_event.is_set() and self._pause_event.is_set():
            self._set_state("idle")
            if self.on_finished:
                self.on_finished()

    def _run_piper(self, voice: TTSVoice, start_index: int) -> None:
        piper_bin = find_piper_binary()
        audio_cmd = find_audio_player(piper_sample_rate(voice.model_path))
        if not piper_bin or not audio_cmd:
            raise RuntimeError("Piper ou lecteur audio ALSA/PipeWire introuvable.")
        if not Path(voice.model_path).exists():
            raise RuntimeError(f"Modèle vocal Piper introuvable : {voice.model_path}")

        subset = self._sentences[start_index:]
        cmd_piper = build_piper_command(piper_bin, voice.model_path, self._speed, voice.speaker_id)

        self._proc = subprocess.Popen(
            cmd_piper,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self._play_proc = subprocess.Popen(
            audio_cmd,
            stdin=self._proc.stdout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if self._proc.stdout:
            self._proc.stdout.close()

        if self._proc.stdin:
            for sent in subset:
                clean_line = sent.text.replace("\n", " ").replace("\r", " ").strip()
                self._proc.stdin.write((clean_line + "\n").encode("utf-8"))
            self._proc.stdin.close()

        for offset, sent in enumerate(subset):
            if self._stop_event.is_set() or not self._pause_event.is_set():
                break
            idx = start_index + offset
            with self._lock:
                self._current_index = idx
            if self.on_sentence:
                self.on_sentence(idx)

            duration = estimate_sentence_duration_s(sent.text, self._speed)
            deadline = time.monotonic() + duration
            while time.monotonic() < deadline:
                if self._stop_event.is_set() or not self._pause_event.is_set():
                    self._kill_procs()
                    return
                if self._play_proc and self._play_proc.poll() is not None:
                    break
                time.sleep(0.03)

        if self._play_proc:
            self._play_proc.wait()
        if self._proc:
            self._proc.wait()

    def _run_per_sentence(self, voice: TTSVoice, start_index: int) -> None:
        espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
        for idx in range(start_index, len(self._sentences)):
            if self._stop_event.is_set() or not self._pause_event.is_set():
                break
            sent = self._sentences[idx]
            with self._lock:
                self._current_index = idx
            if self.on_sentence:
                self.on_sentence(idx)

            clean_text = sent.text.replace("\n", " ").strip()
            if not clean_text:
                continue

            if voice.engine == "speech_dispatcher":
                cmd = build_spd_command(clean_text, language=voice.voice_arg or voice.lang, speed=self._speed)
            else:
                if not espeak_bin:
                    raise RuntimeError("eSpeak NG introuvable.")
                cmd = build_espeak_command(espeak_bin, clean_text, voice_arg=voice.voice_arg or voice.lang, speed=self._speed)

            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            while self._proc.poll() is None:
                if self._stop_event.is_set() or not self._pause_event.is_set():
                    self._kill_procs()
                    return
                time.sleep(0.03)
            self._proc = None
