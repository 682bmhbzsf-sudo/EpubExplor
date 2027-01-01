"""Configuration persistante locale et constantes de sécurité pour EPUB Explorer."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List

# Limites de sécurité contre les archives ZIP malveillantes ou surdimensionnées
MAX_EPUB_FILE_SIZE_BYTES = 250 * 1024 * 1024          # 250 Mio par fichier EPUB
MAX_ZIP_ENTRIES = 10_000                              # 10 000 entrées max dans l'archive
MAX_SINGLE_ENTRY_UNCOMPRESSED = 25 * 1024 * 1024      # 25 Mio par fichier interne
MAX_TOTAL_UNCOMPRESSED_BYTES = 500 * 1024 * 1024      # 500 Mio décompressés cumulés
MAX_COMPRESSION_RATIO = 120.0                         # Ratio anti zip-bomb

# Répertoires Linux système ou virtuels exclus par défaut
DEFAULT_EXCLUDED_DIR_NAMES = [
    ".git",
    ".cache",
    ".local/share/Trash",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "lost+found",
    "$RECYCLE.BIN",
    "System Volume Information",
]

VIRTUAL_FS_TYPES = {
    "proc",
    "sysfs",
    "devtmpfs",
    "devpts",
    "tmpfs",
    "cgroup",
    "cgroup2",
    "pstore",
    "bpf",
    "debugfs",
    "tracefs",
    "securityfs",
    "fusectl",
    "configfs",
    "mqueue",
    "hugetlbfs",
    "autofs",
    "ramfs",
    "rpc_pipefs",
    "squashfs",
    "nsfs",
    "efivarfs",
}

VIRTUAL_MOUNT_PREFIXES = (
    "/proc",
    "/sys",
    "/dev",
    "/run/user",
    "/run/lock",
    "/snap",
    "/boot/efi",
)


def default_data_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "epub-explorer"


def default_config_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "epub-explorer" / "settings.json"


@dataclass
class AppConfig:
    """Paramètres utilisateur sauvegardés localement en JSON."""

    db_path: str = field(default_factory=lambda: str(default_data_dir() / "library.db"))
    log_dir: str = field(default_factory=lambda: str(default_data_dir() / "logs"))
    selected_volumes: List[str] = field(default_factory=list)
    excluded_paths: List[str] = field(default_factory=list)
    excluded_dir_names: List[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDED_DIR_NAMES))
    reader_font_size: int = 17
    reader_theme: str = "paper"  # paper | sepia | dark
    reader_line_height: float = 1.65
    search_page_size: int = 20
    batch_size: int = 25
    follow_symlinks: bool = False
    max_epub_bytes: int = MAX_EPUB_FILE_SIZE_BYTES
    # Recherche sémantique locale (aucun téléchargement automatique par défaut)
    semantic_model_name: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    semantic_local_only: bool = True
    semantic_batch_size: int = 16
    semantic_max_chars: int = 2400
    # Lecture à voix haute : voix (identifiant TTSVoice.id) et vitesse retenues par langue
    tts_voice_by_lang: Dict[str, str] = field(default_factory=dict)
    tts_speed_by_lang: Dict[str, float] = field(default_factory=dict)
    # Choisir la langue de lecture d'après dc:language du livre ouvert
    tts_auto_language: bool = True
    # Apparence de l'interface : system | light | dark
    ui_theme: str = "system"
    # Disposition de l'espace de travail (largeurs et zones repliées), restaurée au démarrage
    workspace_state: Dict[str, object] = field(default_factory=dict)

    def ensure_directories(self) -> None:
        Path(self.db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        Path(self.log_dir).expanduser().mkdir(parents=True, exist_ok=True)


class ConfigManager:
    """Chargement et sauvegarde sûrs de la configuration."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path).expanduser() if path else default_config_path()

    def load(self) -> AppConfig:
        if not self.path.exists():
            cfg = AppConfig()
            return cfg
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppConfig()
            valid_fields = set(AppConfig.__dataclass_fields__.keys())
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            cfg = AppConfig(**filtered)
            # Champs dictionnaire : ignorer une valeur corrompue plutôt que de planter
            defaults = AppConfig()
            for name in ("tts_voice_by_lang", "tts_speed_by_lang", "workspace_state"):
                if not isinstance(getattr(cfg, name), dict):
                    setattr(cfg, name, getattr(defaults, name))
            if cfg.ui_theme not in {"system", "light", "dark"}:
                cfg.ui_theme = "system"
            return cfg
        except Exception:
            return AppConfig()

    def save(self, config: AppConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(asdict(config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.path)
