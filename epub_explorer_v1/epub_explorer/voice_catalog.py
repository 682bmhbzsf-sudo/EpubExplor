"""Gestion des voix Piper : catalogue recommandé, inventaire local, téléchargement et suppression.

Principes :
- aucun téléchargement automatique : `download_voice` n'est appelée que sur action explicite
  de l'utilisateur (bouton « Télécharger » des Paramètres) ;
- une seule source autorisée, le dépôt public `rhasspy/piper-voices` sur Hugging Face ;
- écriture dans des fichiers `.part`, validation de la configuration JSON, puis renommage
  atomique : une voix interrompue ne laisse jamais de fichier à moitié écrit sous son vrai nom.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from .tts_engine import VOICE_DIRS, piper_model_info

VOICES_BASE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
USER_VOICE_DIR = VOICE_DIRS[0]  # ~/.local/share/epub-explorer/voices
# Hugging Face et ses CDN (les fichiers .onnx sont redirigés vers *.hf.co, dont le nom varie)
_ALLOWED_DOMAINS = ("huggingface.co", "hf.co")
_MAX_MODEL_BYTES = 200 * 1024 * 1024
_MAX_CONFIG_BYTES = 2 * 1024 * 1024

LANGUAGE_NAMES = {
    "fr": "Français",
    "en": "Anglais",
    "es": "Espagnol",
    "de": "Allemand",
    "it": "Italien",
    "pt": "Portugais",
    "nl": "Néerlandais",
    "pl": "Polonais",
    "ru": "Russe",
    "uk": "Ukrainien",
    "ca": "Catalan",
    "sv": "Suédois",
    "da": "Danois",
    "no": "Norvégien",
    "fi": "Finnois",
    "cs": "Tchèque",
    "el": "Grec",
    "tr": "Turc",
    "zh": "Chinois",
}


@dataclass(frozen=True)
class CatalogVoice:
    """Voix recommandée du dépôt `rhasspy/piper-voices` (métadonnées relevées le 01/01/2027)."""

    key: str  # chemin dans le dépôt, sans extension : fr/fr_FR/siwis/medium/fr_FR-siwis-medium
    region: str  # variante affichée : « France », « États-Unis »…
    size_mb: int
    sample_rate: int
    speakers: int = 1

    @property
    def name(self) -> str:
        return self.key.rsplit("/", 1)[-1]

    @property
    def lang(self) -> str:
        return self.name.split("_", 1)[0]

    @property
    def tier(self) -> str:
        return self.name.rsplit("-", 1)[-1]

    @property
    def speaker_name(self) -> str:
        return self.name.split("-")[1].replace("_", " ").title()

    @property
    def label(self) -> str:
        extra = f" · {self.speakers} locuteurs" if self.speakers > 1 else ""
        return (
            f"{LANGUAGE_NAMES.get(self.lang, self.lang)} ({self.region}) — {self.speaker_name} "
            f"[{self.tier}]{extra} · {self.size_mb} Mo"
        )

    def urls(self) -> tuple[str, str]:
        base = VOICES_BASE_URL + self.key
        return base + ".onnx", base + ".onnx.json"


CATALOG: List[CatalogVoice] = [
    CatalogVoice("fr/fr_FR/siwis/medium/fr_FR-siwis-medium", "France", 63, 22050),
    CatalogVoice("fr/fr_FR/tom/medium/fr_FR-tom-medium", "France", 63, 44100),
    CatalogVoice("fr/fr_FR/upmc/medium/fr_FR-upmc-medium", "France", 77, 22050, speakers=2),
    CatalogVoice("en/en_US/lessac/high/en_US-lessac-high", "États-Unis", 113, 22050),
    CatalogVoice("en/en_US/ryan/high/en_US-ryan-high", "États-Unis", 120, 22050),
    CatalogVoice("en/en_GB/cori/high/en_GB-cori-high", "Royaume-Uni", 114, 22050),
    CatalogVoice("en/en_GB/alba/medium/en_GB-alba-medium", "Royaume-Uni", 63, 22050),
    CatalogVoice("de/de_DE/thorsten/high/de_DE-thorsten-high", "Allemagne", 114, 22050),
    CatalogVoice("de/de_DE/thorsten/medium/de_DE-thorsten-medium", "Allemagne", 63, 22050),
    CatalogVoice("de/de_DE/kerstin/low/de_DE-kerstin-low", "Allemagne", 63, 16000),
    CatalogVoice("de/de_DE/ramona/low/de_DE-ramona-low", "Allemagne", 63, 16000),
    CatalogVoice("es/es_ES/davefx/medium/es_ES-davefx-medium", "Espagne", 63, 22050),
    CatalogVoice("es/es_ES/sharvard/medium/es_ES-sharvard-medium", "Espagne", 77, 22050, speakers=2),
    CatalogVoice("es/es_MX/claude/high/es_MX-claude-high", "Mexique", 63, 22050),
    CatalogVoice("es/es_MX/ald/medium/es_MX-ald-medium", "Mexique", 63, 22050),
    CatalogVoice("it/it_IT/paola/medium/it_IT-paola-medium", "Italie", 63, 22050),
]


@dataclass(frozen=True)
class InstalledVoice:
    name: str  # ex. fr_FR-siwis-medium
    model_path: Path
    folder: Path
    size_bytes: int
    sample_rate: int
    speakers: int
    has_config: bool

    @property
    def lang(self) -> str:
        return self.name.split("_", 1)[0].lower()

    @property
    def tier(self) -> str:
        return self.name.rsplit("-", 1)[-1] if "-" in self.name else ""

    @property
    def deletable(self) -> bool:
        """Seules les voix du dossier d'EPUB Explorer se suppriment ici (celles de LibreLector sont partagées)."""
        try:
            return self.folder.resolve() == USER_VOICE_DIR.resolve()
        except OSError:
            return False


def installed_voices(dirs: Optional[List[Path]] = None) -> List[InstalledVoice]:
    """Inventaire des modèles Piper `.onnx` présents dans les dossiers de voix."""
    found: List[InstalledVoice] = []
    seen: set[str] = set()
    for folder in dirs or list(VOICE_DIRS):
        if not folder.is_dir():
            continue
        try:
            models = sorted(folder.glob("*.onnx"))
        except OSError:
            continue
        for model in models:
            try:
                real = str(model.resolve())
                if real in seen:
                    continue
                seen.add(real)
                size = model.stat().st_size
            except OSError:
                continue
            info = piper_model_info(model)
            found.append(
                InstalledVoice(
                    name=model.stem,
                    model_path=model,
                    folder=folder,
                    size_bytes=size,
                    sample_rate=info.sample_rate,
                    speakers=info.num_speakers,
                    has_config=Path(str(model) + ".json").is_file(),
                )
            )
    found.sort(key=lambda v: (v.lang != "fr", v.lang, v.name))
    return found


def is_installed(voice: CatalogVoice, dirs: Optional[List[Path]] = None) -> bool:
    return any((folder / f"{voice.name}.onnx").is_file() for folder in (dirs or list(VOICE_DIRS)))


class DownloadCancelled(Exception):
    pass


def _check_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    allowed = any(host == d or host.endswith("." + d) for d in _ALLOWED_DOMAINS)
    if parsed.scheme != "https" or not allowed:
        raise ValueError(f"Source de téléchargement refusée : {host or url}")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """N'accepte que des redirections HTTPS vers Hugging Face et son CDN."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(
    url: str,
    dest: Path,
    max_bytes: int,
    on_bytes: Callable[[int], None],
    cancel: threading.Event,
    timeout: float,
) -> None:
    _check_url(url)
    opener = urllib.request.build_opener(_SafeRedirect())
    request = urllib.request.Request(url, headers={"User-Agent": "epub-explorer-voice-manager"})
    written = 0
    with opener.open(request, timeout=timeout) as resp, open(dest, "wb") as out:
        while True:
            if cancel.is_set():
                raise DownloadCancelled()
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > max_bytes:
                raise ValueError("Fichier de voix anormalement volumineux : téléchargement interrompu.")
            out.write(chunk)
            on_bytes(len(chunk))


def download_voice(
    voice: CatalogVoice,
    dest_dir: Path = USER_VOICE_DIR,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel: Optional[threading.Event] = None,
    timeout: float = 30.0,
) -> Path:
    """
    Télécharge les deux fichiers d'une voix (`.onnx.json` puis `.onnx`) dans `dest_dir`.

    `progress(octets_reçus, octets_attendus_estimés)` est appelé au fil de l'eau.
    Renvoie le chemin du modèle installé. Lève `DownloadCancelled` si `cancel` est activé.
    """
    cancel = cancel or threading.Event()
    dest_dir.mkdir(parents=True, exist_ok=True)
    model_url, config_url = voice.urls()
    model_dest = dest_dir / f"{voice.name}.onnx"
    config_dest = dest_dir / f"{voice.name}.onnx.json"
    model_part = model_dest.with_name(model_dest.name + ".part")
    config_part = config_dest.with_name(config_dest.name + ".part")
    expected = voice.size_mb * 1_000_000
    received = 0

    def on_bytes(n: int) -> None:
        nonlocal received
        received += n
        if progress:
            progress(received, max(expected, received))

    try:
        _fetch(config_url, config_part, _MAX_CONFIG_BYTES, on_bytes, cancel, timeout)
        data = json.loads(config_part.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "audio" not in data:
            raise ValueError("Configuration de voix invalide.")
        _fetch(model_url, model_part, _MAX_MODEL_BYTES, on_bytes, cancel, timeout)
        if model_part.stat().st_size < 1_000_000:
            raise ValueError("Modèle de voix incomplet.")
        os.replace(config_part, config_dest)
        os.replace(model_part, model_dest)
    finally:
        for leftover in (model_part, config_part):
            try:
                leftover.unlink()
            except FileNotFoundError:
                pass
    return model_dest


def voice_files(model_path: Path) -> List[Path]:
    """Fichiers d'une voix installée : le modèle et sa configuration (s'ils existent)."""
    return [p for p in (model_path, Path(str(model_path) + ".json")) if p.exists()]
