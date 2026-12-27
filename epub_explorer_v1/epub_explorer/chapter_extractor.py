"""Extraction ordonnée des chapitres EPUB selon le spine avec protections sécurité."""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Dict, List

from .config import MAX_EPUB_FILE_SIZE_BYTES
from .epub_detector import is_safe_zip_member_path, validate_epub_archive
from .metadata_extractor import extract_metadata_from_opf
from .models import ChapterData, ExtractedBook
from .text_processor import count_words, extract_text_from_html


def _resolve_member_name(zf_names: Dict[str, str], target_href: str) -> str:
    """Trouve le nom exact d'un membre ZIP (tolérant aux différences mineures de casse/slash)."""
    clean = target_href.lstrip("./").replace("\\", "/")
    if clean in zf_names:
        return zf_names[clean]
    low = clean.lower()
    if low in zf_names:
        return zf_names[low]
    # Recherche suffixe exacte si chemin OPF omis par une TOC imparfaite
    for key, real_name in zf_names.items():
        if key.lower().endswith("/" + low):
            return real_name
    return ""


def extract_epub_book(
    file_path: str | Path,
    max_file_bytes: int = MAX_EPUB_FILE_SIZE_BYTES,
) -> ExtractedBook:
    """
    Valide et extrait intégralement les métadonnées et chapitres d'un EPUB 2 ou 3.
    Lève ValueError si l'archive est invalide, protégée par DRM ou dangereuse.
    """
    path = Path(file_path)
    ok, reason = validate_epub_archive(path, max_file_bytes=max_file_bytes)
    if not ok:
        raise ValueError(reason)

    warnings: List[str] = []
    chapters: List[ChapterData] = []

    with zipfile.ZipFile(path, "r") as zf:
        metadata, _manifest, _opf_dir = extract_metadata_from_opf(zf, path.stem)
        zf_lookup: Dict[str, str] = {}
        for name in zf.namelist():
            zf_lookup[name] = name
            zf_lookup[name.lower()] = name

        # Associer chaque fichier spine au premier titre TOC correspondant
        toc_titles: Dict[str, str] = {}
        for entry in metadata.toc:
            if not entry.href:
                continue
            resolved = _resolve_member_name(zf_lookup, entry.href)
            key = resolved or entry.href
            if key not in toc_titles and entry.title.strip():
                toc_titles[key] = entry.title.strip()

        if not metadata.spine_hrefs:
            raise ValueError("Aucun chapitre lisible trouvé dans le spine de l'EPUB.")

        seen_hrefs = set()
        order = 0
        for href in metadata.spine_hrefs:
            if not is_safe_zip_member_path(href):
                warnings.append(f"Chemin de chapitre ignoré (non sûr) : {href}")
                continue
            member_name = _resolve_member_name(zf_lookup, href)
            if not member_name:
                warnings.append(f"Chapitre référencé introuvable dans l'archive : {href}")
                continue
            if member_name in seen_hrefs:
                continue
            seen_hrefs.add(member_name)

            try:
                raw_bytes = zf.read(member_name)
                text, heading = extract_text_from_html(raw_bytes)
            except Exception as exc:
                warnings.append(f"Erreur d'extraction du chapitre {member_name} : {exc}")
                continue

            if not text.strip():
                # Pages purement décoratives ou vides
                continue

            order += 1
            chapter_title = (
                toc_titles.get(member_name)
                or toc_titles.get(href)
                or heading
                or f"Chapitre {order}"
            )
            wc = count_words(text)
            chapters.append(
                ChapterData(
                    chapter_order=order,
                    chapter_title=chapter_title,
                    source_href=member_name,
                    extracted_text=text,
                    word_count=wc,
                )
            )

    if not chapters:
        raise ValueError("L'EPUB ne contient aucun texte exploitable.")

    total_words = sum(c.word_count for c in chapters)
    return ExtractedBook(
        metadata=metadata,
        chapters=chapters,
        word_count=total_words,
        chapter_count=len(chapters),
        warnings=warnings,
    )
