"""Traitement du texte HTML/XHTML, normalisation d'accents et génération d'extraits."""

from __future__ import annotations

import html
import re
import unicodedata
from html.parser import HTMLParser
from typing import List, Tuple

try:
    from bs4 import BeautifulSoup  # type: ignore

    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False

_BLOCK_TAGS = {
    "p",
    "div",
    "section",
    "article",
    "header",
    "footer",
    "main",
    "aside",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "tr",
    "br",
    "hr",
    "blockquote",
    "pre",
    "dt",
    "dd",
    "figcaption",
}

_SKIP_TAGS = {"script", "style", "noscript", "head", "svg", "iframe", "object", "embed"}

_WORD_RE = re.compile(r"\b[\wÀ-ÖØ-öø-ÿ'-]+\b", re.UNICODE)
_MULTI_SPACE_RE = re.compile(r"[ \t\f\v\r\u00a0]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


class _FallbackTextExtractor(HTMLParser):
    """Extracteur HTML de secours basé sur la bibliothèque standard Python."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: List[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth == 0 and t in _BLOCK_TAGS:
            self._parts.append("\n\n" if t != "br" else "\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth == 0 and t in _BLOCK_TAGS:
            self._parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        return "".join(self._parts)


def strip_accents(text: str) -> str:
    """Supprime les diacritiques pour les comparaisons et surbrillances insensibles aux accents."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize_for_match(text: str) -> str:
    return strip_accents(text).casefold()


def clean_extracted_text(raw_text: str) -> str:
    """Normalise les espaces tout en préservant les paragraphes."""
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in raw_text.splitlines()]
    joined = "\n".join(lines)
    joined = _MULTI_NEWLINE_RE.sub("\n\n", joined)
    return joined.strip()


def extract_text_from_html(html_bytes: bytes | str) -> Tuple[str, str]:
    """Extrait (texte_nettoye, titre_detecte) d'un chapitre XHTML/HTML."""
    if isinstance(html_bytes, bytes):
        content = _decode_html_bytes(html_bytes)
    else:
        content = html_bytes

    detected_title = ""

    if HAS_BS4:
        soup = BeautifulSoup(content, "lxml" if _has_lxml() else "html.parser")
        for tag in soup.find_all(list(_SKIP_TAGS)):
            tag.decompose()
        heading = soup.find(["h1", "h2", "h3", "title"])
        if heading:
            detected_title = clean_extracted_text(heading.get_text(" ", strip=True))[:180]
        raw_text = soup.get_text(separator="\n\n")
        return clean_extracted_text(raw_text), detected_title

    # Fallback stdlib
    parser = _FallbackTextExtractor()
    parser.feed(content)
    parser.close()
    text = clean_extracted_text(parser.get_text())
    title_match = re.search(r"<h[1-3][^>]*>(.*?)</h[1-3]>", content, re.IGNORECASE | re.DOTALL)
    if title_match:
        sub = _FallbackTextExtractor()
        sub.feed(title_match.group(1))
        sub.close()
        detected_title = clean_extracted_text(sub.get_text())[:180]
    return text, detected_title


def _has_lxml() -> bool:
    try:
        import lxml  # noqa: F401

        return True
    except ImportError:
        return False


def _decode_html_bytes(data: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "cp1252", "iso-8859-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def count_words(text: str) -> int:
    """Compte les mots d'un chapitre."""
    return len(_WORD_RE.findall(text))


def build_highlighted_snippet(
    text: str,
    terms: List[str],
    max_length: int = 260,
) -> Tuple[str, str, int]:
    """
    Construit (snippet_html_echappe, extrait_texte_brut, nb_occurrences)
    avec surbrillance <mark> insensible aux accents et à la casse.
    """
    if not text:
        return "", "", 0

    clean_terms = [t.strip() for t in terms if t and t.strip()]
    if not clean_terms:
        excerpt = text[:max_length].strip()
        if len(text) > max_length:
            excerpt += "…"
        return html.escape(excerpt), excerpt, 0

    # Construire une table d'index entre texte normalisé (sans accents) et texte original
    norm_chars: List[str] = []
    orig_indices: List[int] = []
    for idx, ch in enumerate(text):
        folded = strip_accents(ch).casefold()
        for fch in folded:
            norm_chars.append(fch)
            orig_indices.append(idx)
    norm_text = "".join(norm_chars)

    # Chercher toutes les correspondances
    spans: List[Tuple[int, int]] = []
    for term in sorted(set(clean_terms), key=len, reverse=True):
        norm_term = normalize_for_match(term)
        if not norm_term:
            continue
        start = 0
        while True:
            pos = norm_text.find(norm_term, start)
            if pos == -1:
                break
            end_norm = pos + len(norm_term) - 1
            orig_start = orig_indices[pos]
            orig_end = orig_indices[end_norm] + 1
            spans.append((orig_start, orig_end))
            start = pos + len(norm_term)

    if not spans:
        excerpt = text[:max_length].strip()
        if len(text) > max_length:
            excerpt += "…"
        return html.escape(excerpt), excerpt, 0

    # Fusionner les intervalles qui se chevauchent
    spans.sort()
    merged: List[Tuple[int, int]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    occurrence_count = len(merged)

    # Fenêtre autour de la première occurrence
    first_s, first_e = merged[0]
    pad = max(40, (max_length - (first_e - first_s)) // 2)
    win_start = max(0, first_s - pad)
    win_end = min(len(text), first_e + pad)

    # Ajuster aux limites de mots
    if win_start > 0:
        space = text.find(" ", win_start)
        if 0 < space < first_s:
            win_start = space + 1
    if win_end < len(text):
        space = text.rfind(" ", first_e, win_end)
        if space > first_e:
            win_end = space

    prefix = "…" if win_start > 0 else ""
    suffix = "…" if win_end < len(text) else ""
    plain_excerpt = (prefix + text[win_start:win_end].strip() + suffix).replace("\n", " ")

    # Construire le HTML échappé avec balises <mark> sûres
    pieces: List[str] = [prefix]
    cursor = win_start
    for s, e in merged:
        if e <= win_start:
            continue
        if s >= win_end:
            break
        cs = max(s, win_start)
        ce = min(e, win_end)
        if cs > cursor:
            pieces.append(html.escape(text[cursor:cs].replace("\n", " ")))
        pieces.append(f"<mark>{html.escape(text[cs:ce].replace(chr(10), ' '))}</mark>")
        cursor = ce
    if cursor < win_end:
        pieces.append(html.escape(text[cursor:win_end].replace("\n", " ")))
    pieces.append(suffix)

    return "".join(pieces), plain_excerpt, occurrence_count


def sanitize_epub_html_for_reader(html_content: str) -> str:
    """
    Nettoie le contenu actif d'un XHTML EPUB (scripts, handlers inline, frames,
    liens javascript:, balises réseau dangereuses) avant affichage dans le lecteur.
    """
    # Supprimer balises actives
    cleaned = re.sub(
        r"<\s*(script|iframe|frame|frameset|object|embed|applet|base|meta\s+http-equiv\s*=\s*['\"]?refresh)[^>]*>.*?</\s*\1\s*>",
        "",
        html_content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    cleaned = re.sub(
        r"<\s*(script|iframe|frame|object|embed|applet|base)[^>]*/?>",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Supprimer attributs d'événements on*
    cleaned = re.sub(
        r"\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Neutraliser les URLs javascript:, vbscript:
    cleaned = re.sub(
        r"(href|src|action|xlink:href)\s*=\s*([\"'])\s*(?:javascript|vbscript|data:text/html):[^\"']*\2",
        r'\1=\2#\2',
        cleaned,
        flags=re.IGNORECASE,
    )
    # Bloquer les URLs distantes externes dans img/link/src
    cleaned = re.sub(
        r"(<link[^>]+href\s*=\s*[\"'])(?:https?:)?//[^\"']*([\"'])",
        r"\1#\2",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned
