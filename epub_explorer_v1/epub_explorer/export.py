"""Export des passages favoris (Markdown, CSV, JSON) — hors ligne, vers un fichier choisi."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict, Iterable, List

from . import __version__

EXPORT_FORMATS = {
    "md": "Markdown (*.md)",
    "csv": "CSV (*.csv)",
    "json": "JSON (*.json)",
}

_FIELDS = ["book_title", "book_authors", "chapter_order", "chapter_title", "passage", "created_at"]


def _clean(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "book_title": str(row.get("book_title") or ""),
        "book_authors": str(row.get("book_authors") or ""),
        "chapter_order": row.get("chapter_order"),
        "chapter_title": str(row.get("chapter_title") or ""),
        "passage": str(row.get("passage") or "").strip(),
        "created_at": str(row.get("created_at") or ""),
    }


def favorites_to_markdown(rows: Iterable[Dict[str, Any]]) -> str:
    """Un titre par livre, puis chaque passage en citation avec son chapitre et sa date."""
    items = [_clean(r) for r in rows]
    lines: List[str] = ["# Passages favoris — EPUB Explorer", ""]
    if not items:
        lines.append("_Aucun passage favori._")
        return "\n".join(lines) + "\n"
    by_book: Dict[tuple, List[Dict[str, Any]]] = {}
    for item in items:
        by_book.setdefault((item["book_title"], item["book_authors"]), []).append(item)
    for (title, authors), passages in sorted(by_book.items(), key=lambda kv: kv[0][0].casefold()):
        heading = f"## {title}" + (f" — {authors}" if authors else "")
        lines += [heading, ""]
        for p in sorted(passages, key=lambda x: (x["chapter_order"] is None, x["chapter_order"] or 0, x["created_at"])):
            quote = "\n".join(f"> {line}" if line else ">" for line in p["passage"].splitlines()) or ">"
            lines.append(quote)
            meta = []
            if p["chapter_title"]:
                meta.append(f"Chapitre : {p['chapter_title']}")
            if p["created_at"]:
                meta.append(f"ajouté le {p['created_at'][:10]}")
            if meta:
                lines += ["", f"*{' · '.join(meta)}*"]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def favorites_to_csv(rows: Iterable[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_FIELDS, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        item = _clean(row)
        # Neutralise les formules des tableurs (injection CSV)
        for key in ("book_title", "book_authors", "chapter_title", "passage"):
            if item[key][:1] in ("=", "+", "-", "@", "\t", "\r"):
                item[key] = "'" + item[key]
        writer.writerow(item)
    return buf.getvalue()


def favorites_to_json(rows: Iterable[Dict[str, Any]]) -> str:
    payload = {
        "format": "epub-explorer-favorites",
        "version": 1,
        "app_version": __version__,
        "favorites": [_clean(r) for r in rows],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def export_favorites(rows: List[Dict[str, Any]], fmt: str) -> str:
    fmt = fmt.lower().lstrip(".")
    if fmt == "md":
        return favorites_to_markdown(rows)
    if fmt == "csv":
        return favorites_to_csv(rows)
    if fmt == "json":
        return favorites_to_json(rows)
    raise ValueError(f"Format d'export inconnu : {fmt}")
