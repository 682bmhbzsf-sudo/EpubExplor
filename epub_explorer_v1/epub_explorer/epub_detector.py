"""Détection des fichiers EPUB, empreinte SHA-256 et vérification de sécurité ZIP."""

from __future__ import annotations

import hashlib
import os
import posixpath
import zipfile
from pathlib import Path
from typing import Tuple

from .config import (
    MAX_COMPRESSION_RATIO,
    MAX_EPUB_FILE_SIZE_BYTES,
    MAX_SINGLE_ENTRY_UNCOMPRESSED,
    MAX_TOTAL_UNCOMPRESSED_BYTES,
    MAX_ZIP_ENTRIES,
)


def is_epub_extension(filename: str | Path) -> bool:
    """Détecte les extensions .epub et .EPUB (insensible à la casse)."""
    name = str(filename)
    return name.lower().endswith(".epub")


def compute_sha256(file_path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    """Calcule l'empreinte SHA-256 d'un fichier par blocs sans saturer la mémoire."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def is_safe_zip_member_path(member_name: str) -> bool:
    """Refuse tout chemin d'archive absolu ou contenant une remontée '..'."""
    if not member_name or "\x00" in member_name:
        return False
    normalized_sep = member_name.replace("\\", "/")
    if normalized_sep.startswith("/") or normalized_sep.startswith("~"):
        return False
    if len(normalized_sep) >= 2 and normalized_sep[1] == ":" and normalized_sep[0].isalpha():
        return False
    parts = [p for p in normalized_sep.split("/") if p]
    if any(p == ".." for p in parts):
        return False
    cleaned = posixpath.normpath(normalized_sep)
    return not cleaned.startswith("..") and not cleaned.startswith("/")


def validate_epub_archive(
    file_path: str | Path,
    max_file_bytes: int = MAX_EPUB_FILE_SIZE_BYTES,
) -> Tuple[bool, str]:
    """Vérifie qu'un fichier est un ZIP/EPUB sain, sans DRM bloquant ni zip-bomb."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return False, "Fichier introuvable."
    try:
        size = path.stat().st_size
    except OSError as exc:
        return False, f"Impossible de lire la taille du fichier : {exc}"

    if size == 0:
        return False, "Fichier vide (0 octet)."
    if size > max_file_bytes:
        return False, f"Fichier trop volumineux ({size} octets > limite {max_file_bytes})."

    try:
        with zipfile.ZipFile(path, "r") as zf:
            infos = zf.infolist()
            if not infos:
                return False, "Archive ZIP vide."
            if len(infos) > MAX_ZIP_ENTRIES:
                return False, f"Trop d'entrées dans l'archive ({len(infos)} > {MAX_ZIP_ENTRIES})."

            total_uncompressed = 0
            has_container = False
            has_encryption = False
            names = set()

            for info in infos:
                if not is_safe_zip_member_path(info.filename):
                    return False, f"Chemin d'archive dangereux détecté : {info.filename!r}"
                names.add(info.filename)
                if info.filename == "META-INF/container.xml":
                    has_container = True
                if info.filename == "META-INF/encryption.xml":
                    has_encryption = True
                if info.file_size > MAX_SINGLE_ENTRY_UNCOMPRESSED:
                    return (
                        False,
                        f"Entrée trop volumineuse après décompression : {info.filename}",
                    )
                total_uncompressed += max(0, info.file_size)
                if total_uncompressed > MAX_TOTAL_UNCOMPRESSED_BYTES:
                    return False, "Archive dépassant la limite totale de décompression."
                if info.compress_size > 0 and info.file_size > 1024 * 1024:
                    ratio = info.file_size / float(info.compress_size)
                    if ratio > MAX_COMPRESSION_RATIO:
                        return False, f"Ratio de compression suspect ({ratio:.1f}x) sur {info.filename}."

            if not has_container:
                return False, "META-INF/container.xml absent : fichier EPUB invalide ou incomplet."

            if has_encryption:
                # Ne jamais tenter de contourner une protection DRM
                try:
                    enc_xml = zf.read("META-INF/encryption.xml").decode("utf-8", errors="replace")
                    if "rights" in enc_xml.lower() or "encrypteddata" in enc_xml.lower():
                        # Autoriser uniquement l'obfuscation de polices CSS (idpf/adobe font mangling)
                        if "idpf.org/2008/embedding" not in enc_xml and "ns.adobe.com/pdf/enc#RC" not in enc_xml:
                            return False, "Fichier protégé par DRM ou chiffré (non pris en charge)."
                        if "xhtml" in enc_xml.lower() or ".html" in enc_xml.lower():
                            return False, "Contenu textuel chiffré par DRM (non pris en charge)."
                except Exception:
                    return False, "Impossible de vérifier META-INF/encryption.xml."

    except zipfile.BadZipFile:
        return False, "Archive ZIP corrompue ou format non EPUB."
    except Exception as exc:
        return False, f"Erreur lors de la validation de l'archive : {exc}"

    return True, "ok"


def safe_stat(file_path: str | Path) -> Tuple[int, float]:
    """Retourne (taille, mtime) normalisés."""
    st = os.stat(file_path)
    return int(st.st_size), float(st.st_mtime)
