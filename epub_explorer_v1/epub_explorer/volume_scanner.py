"""Détection des disques et volumes montés sous Linux (Debian 13)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Set

from .config import VIRTUAL_FS_TYPES, VIRTUAL_MOUNT_PREFIXES
from .models import VolumeInfo


def _unescape_mount_path(value: str) -> str:
    """Décode les séquences octales utilisées dans /proc/mounts (ex: \\040 pour espace)."""
    return (
        value.replace("\\040", " ")
        .replace("\\011", "\t")
        .replace("\\012", "\n")
        .replace("\\134", "\\")
    )


def _compute_volume_id(device: str, mount_point: str, uuid: str = "") -> str:
    """Génère un identifiant stable pour un volume monté."""
    basis = uuid.strip() or f"{device}|{mount_point}"
    return hashlib.sha1(basis.encode("utf-8", errors="replace")).hexdigest()[:16]


def _load_lsblk_metadata() -> Dict[str, Dict[str, object]]:
    """Lit les métadonnées disques (LABEL, UUID, RM/HOTPLUG) via lsblk si disponible."""
    result: Dict[str, Dict[str, object]] = {}
    if not shutil.which("lsblk"):
        return result
    try:
        proc = subprocess.run(
            ["lsblk", "-J", "-o", "NAME,PATH,LABEL,UUID,MOUNTPOINT,RM,HOTPLUG,TRAN,FSTYPE"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return result
        payload = json.loads(proc.stdout)
    except Exception:
        return result

    def walk(nodes: List[Dict[str, object]]) -> None:
        for node in nodes:
            mp = node.get("mountpoint")
            dev_path = node.get("path")
            if isinstance(mp, str) and mp:
                result[mp] = node
            if isinstance(dev_path, str) and dev_path:
                result[dev_path] = node
            children = node.get("children")
            if isinstance(children, list):
                walk(children)

    devices = payload.get("blockdevices")
    if isinstance(devices, list):
        walk(devices)
    return result


def _is_external_mount(mount_point: str, device: str, meta: Dict[str, object]) -> bool:
    if mount_point.startswith(("/media/", "/run/media/", "/mnt/")):
        return True
    if bool(meta.get("rm")) or bool(meta.get("hotplug")):
        return True
    tran = str(meta.get("tran") or "").lower()
    if tran in {"usb", "mmc", "firewire", "thunderbolt"}:
        return True
    if device.startswith("/dev/sd") and mount_point != "/" and not mount_point.startswith("/home"):
        return bool(meta.get("rm"))
    return False


def _disk_usage(mount_point: str) -> tuple[Optional[int], Optional[int]]:
    try:
        usage = shutil.disk_usage(mount_point)
        return int(usage.total), int(usage.free)
    except OSError:
        return None, None


class VolumeScanner:
    """Détecte les volumes internes et externes montés et accessibles."""

    def __init__(self, mounts_file: str = "/proc/mounts") -> None:
        self.mounts_file = Path(mounts_file)

    def detect_volumes(self, include_root: bool = True) -> List[VolumeInfo]:
        volumes: List[VolumeInfo] = []
        seen_mounts: Set[str] = set()
        lsblk_meta = _load_lsblk_metadata()

        if not self.mounts_file.exists():
            return self._fallback_home_volume()

        try:
            lines = self.mounts_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return self._fallback_home_volume()

        for line in lines:
            parts = line.split()
            if len(parts) < 3:
                continue
            device = _unescape_mount_path(parts[0])
            mount_point = _unescape_mount_path(parts[1])
            fs_type = parts[2]

            if fs_type in VIRTUAL_FS_TYPES:
                continue
            if any(mount_point == p or mount_point.startswith(p + "/") for p in VIRTUAL_MOUNT_PREFIXES):
                continue
            if mount_point == "/" and not include_root:
                continue
            if mount_point in seen_mounts:
                continue

            # Ignorer les pseudo-périphériques non pertinents sauf overlay racine
            if device in {"none", "systemd-1", "portal"} and mount_point != "/":
                continue

            accessible = os.path.isdir(mount_point) and os.access(mount_point, os.R_OK | os.X_OK)
            meta = lsblk_meta.get(mount_point) or lsblk_meta.get(device) or {}
            label_raw = str(meta.get("label") or "").strip()
            if not label_raw:
                if mount_point == "/":
                    label_raw = "Système (Racine)"
                elif mount_point == "/home":
                    label_raw = "Dossiers personnels (/home)"
                else:
                    label_raw = Path(mount_point).name or mount_point

            uuid = str(meta.get("uuid") or "")
            vol_id = _compute_volume_id(device, mount_point, uuid)
            is_ext = _is_external_mount(mount_point, device, meta)
            total, free = _disk_usage(mount_point) if accessible else (None, None)

            seen_mounts.add(mount_point)
            volumes.append(
                VolumeInfo(
                    volume_id=vol_id,
                    mount_point=mount_point,
                    device=device,
                    fs_type=fs_type,
                    label=label_raw,
                    is_external=is_ext,
                    accessible=accessible,
                    total_bytes=total,
                    free_bytes=free,
                )
            )

        if not volumes:
            return self._fallback_home_volume()

        volumes.sort(key=lambda v: (not v.is_external, v.mount_point))
        return volumes

    def is_volume_available(self, mount_point: str) -> bool:
        """Vérifie si un volume précédemment indexé est toujours accessible."""
        if not mount_point:
            return False
        path = Path(mount_point)
        try:
            return path.exists() and path.is_dir() and os.access(path, os.R_OK | os.X_OK)
        except OSError:
            return False

    def _fallback_home_volume(self) -> List[VolumeInfo]:
        home = str(Path.home())
        total, free = _disk_usage(home)
        return [
            VolumeInfo(
                volume_id=_compute_volume_id("local", home),
                mount_point=home,
                device="local",
                fs_type="local",
                label="Dossier personnel",
                is_external=False,
                accessible=os.access(home, os.R_OK | os.X_OK),
                total_bytes=total,
                free_bytes=free,
            )
        ]
