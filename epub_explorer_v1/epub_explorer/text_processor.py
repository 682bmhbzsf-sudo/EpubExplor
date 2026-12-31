"""Traitement du texte HTML/XHTML, normalisation d'accents, assainissement et extraits."""

from __future__ import annotations

import html
import re
import unicodedata
from html.parser import HTMLParser
from typing import List, Tuple

try:
    from bs4 import BeautifulSoup, NavigableString, Tag  # type: ignore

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
    "ul",
    "ol",
    "tr",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "br",
    "hr",
    "blockquote",
    "pre",
    "dt",
    "dd",
    "figure",
    "figcaption",
}

_TABLE_CELL_TAGS = {"td", "th"}
_SKIP_TAGS = {"script", "style", "noscript", "head", "svg", "iframe", "object", "embed", "title"}

# Balises HTML non vides qui peuvent apparaître auto-fermées (<a id="x"/>) en XHTML
# et qui casseraient l'arbre DOM en HTML5 si elles n'étaient pas développées.
_NON_VOID_HTML_TAGS = (
    "a|abbr|address|article|aside|b|bdi|bdo|blockquote|button|caption|cite|code|"
    "colgroup|dd|del|details|dfn|div|dl|dt|em|fieldset|figcaption|figure|footer|"
    "h1|h2|h3|h4|h5|h6|header|hgroup|i|ins|kbd|label|legend|li|main|mark|nav|"
    "ol|p|pre|q|rp|rt|ruby|s|samp|section|small|span|strong|sub|summary|sup|"
    "table|tbody|td|tfoot|th|thead|time|tr|u|ul|var|video|audio"
)

_SELF_CLOSING_NON_VOID_RE = re.compile(
    rf"<({_NON_VOID_HTML_TAGS})(\s+(?:\"[^\"]*\"|'[^']*'|[^'\"/>])*)?\s*/>",
    re.IGNORECASE,
)

# Découpe un document en segments (<svg>...</svg>, <style>...</style>, reste)
_PROTECTED_BLOCK_RE = re.compile(
    r"(<svg\b[^>]*>.*?</svg\s*>|<style\b[^>]*>.*?</style\s*>|<!--.*?-->)",
    re.IGNORECASE | re.DOTALL,
)

# Cible les balises ouvrantes HTML pour supprimer uniquement les vrais attributs on*
_OPEN_TAG_RE = re.compile(r"<([a-zA-Z][\w:-]*)(\s+(?:\"[^\"]*\"|'[^']*'|[^>])*)?>", re.DOTALL)
_ON_EVENT_ATTR_RE = re.compile(
    r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
    re.IGNORECASE,
)

_WORD_RE = re.compile(r"\b[\wÀ-ÖØ-öø-ÿ'-]+\b", re.UNICODE)
_MULTI_SPACE_RE = re.compile(r"[ \t\f\v\r\u00a0]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


class _FallbackTextExtractor(HTMLParser):
    """Extracteur HTML respectueux des balises inline (sup, sub, span, em, strong...)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: List[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth != 0:
            return
        if t == "br":
            self._parts.append("\n")
        elif t in _BLOCK_TAGS:
            self._parts.append("\n\n")
        elif t in _TABLE_CELL_TAGS:
            self._parts.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if self._skip_depth != 0:
            return
        if t == "br":
            self._parts.append("\n")
        elif t == "hr":
            self._parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth != 0:
            return
        if t in _BLOCK_TAGS and t != "br":
            self._parts.append("\n\n")
        elif t in _TABLE_CELL_TAGS:
            self._parts.append(" ")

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
    """Normalise les espaces tout en préservant les paragraphes et les mots en ligne."""
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in raw_text.splitlines()]
    joined = "\n".join(lines)
    joined = _MULTI_NEWLINE_RE.sub("\n\n", joined)
    return joined.strip()


def _bs4_walk_text(node: object, parts: List[str]) -> None:
    """Parcourt l'arbre BeautifulSoup en préservant les balises inline (H2O, XIVe, em, a...)."""
    if isinstance(node, NavigableString):
        text = str(node)
        if text:
            # Dans le HTML, les retours à la ligne simples au milieu d'un paragraphe sont des espaces.
            parts.append(text.replace("\r\n", " ").replace("\n", " "))
        return
    if not isinstance(node, Tag):
        return
    tag_name = (node.name or "").lower()
    if tag_name in _SKIP_TAGS:
        return
    if tag_name == "br":
        parts.append("\n")
        return
    if tag_name == "hr":
        parts.append("\n\n")
        return
    if tag_name in _BLOCK_TAGS:
        parts.append("\n\n")
        for child in node.children:
            _bs4_walk_text(child, parts)
        parts.append("\n\n")
        return
    if tag_name in _TABLE_CELL_TAGS:
        parts.append(" ")
        for child in node.children:
            _bs4_walk_text(child, parts)
        parts.append(" ")
        return
    for child in node.children:
        _bs4_walk_text(child, parts)


def extract_text_from_html(html_bytes: bytes | str) -> Tuple[str, str]:
    """Extrait (texte_nettoye, titre_detecte) d'un chapitre XHTML/HTML sans casser les balises inline."""
    if isinstance(html_bytes, bytes):
        content = _decode_html_bytes(html_bytes)
    else:
        content = html_bytes

    detected_title = ""

    if HAS_BS4:
        soup = BeautifulSoup(content, "lxml" if _has_lxml() else "html.parser")
        # Titre depuis h1/h2/h3 ou <title> avant suppression de <head>/<title>
        heading = soup.find(["h1", "h2", "h3", "title"])
        if heading:
            heading_parts: List[str] = []
            for child in heading.children:
                _bs4_walk_text(child, heading_parts)
            detected_title = clean_extracted_text("".join(heading_parts))[:180].replace("\n", " ")

        for tag in soup.find_all(list(_SKIP_TAGS)):
            tag.decompose()

        root = soup.body if soup.body is not None else soup
        parts: List[str] = []
        _bs4_walk_text(root, parts)
        return clean_extracted_text("".join(parts)), detected_title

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
        detected_title = clean_extracted_text(sub.get_text())[:180].replace("\n", " ")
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


def _compute_match_spans(text: str, terms: List[str]) -> List[Tuple[int, int]]:
    clean_terms = [t.strip() for t in terms if t and t.strip()]
    if not text or not clean_terms:
        return []

    norm_chars: List[str] = []
    orig_indices: List[int] = []
    for idx, ch in enumerate(text):
        folded = strip_accents(ch).casefold()
        for fch in folded:
            norm_chars.append(fch)
            orig_indices.append(idx)
    norm_text = "".join(norm_chars)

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
        return []

    spans.sort()
    merged: List[Tuple[int, int]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def _render_snippet_window(
    text: str,
    merged: List[Tuple[int, int]],
    target_idx: int,
    max_length: int = 260,
) -> Tuple[str, str]:
    target_s, target_e = merged[target_idx]
    pad = max(40, (max_length - (target_e - target_s)) // 2)
    win_start = max(0, target_s - pad)
    win_end = min(len(text), target_e + pad)

    if win_start > 0:
        space = text.find(" ", win_start)
        if 0 < space < target_s:
            win_start = space + 1
    if win_end < len(text):
        space = text.rfind(" ", target_e, win_end)
        if space > target_e:
            win_end = space

    prefix = "…" if win_start > 0 else ""
    suffix = "…" if win_end < len(text) else ""
    plain_excerpt = (prefix + text[win_start:win_end].strip() + suffix).replace("\n", " ")

    pieces: List[str] = [prefix]
    cursor = win_start
    for i, (s, e) in enumerate(merged):
        if e <= win_start:
            continue
        if s >= win_end:
            break
        cs = max(s, win_start)
        ce = min(e, win_end)
        if cs > cursor:
            pieces.append(html.escape(text[cursor:cs].replace("\n", " ")))
        if i == target_idx:
            pieces.append(f'<mark class="occ-active">{html.escape(text[cs:ce].replace(chr(10), " "))}</mark>')
        else:
            pieces.append(f"<mark>{html.escape(text[cs:ce].replace(chr(10), ' '))}</mark>")
        cursor = ce
    if cursor < win_end:
        pieces.append(html.escape(text[cursor:win_end].replace("\n", " ")))
    pieces.append(suffix)
    return "".join(pieces), plain_excerpt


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

    merged = _compute_match_spans(text, clean_terms)
    if not merged:
        excerpt = text[:max_length].strip()
        if len(text) > max_length:
            excerpt += "…"
        return html.escape(excerpt), excerpt, 0

    snippet_html, plain_excerpt = _render_snippet_window(text, merged, 0, max_length=max_length)
    # Conserver <mark> simple dans build_highlighted_snippet pour compatibilité avec les appelants existants
    snippet_html = snippet_html.replace('<mark class="occ-active">', "<mark>")
    return snippet_html, plain_excerpt, len(merged)


def find_chapter_occurrences(
    text: str,
    terms: List[str],
    max_length: int = 260,
    max_occurrences: int = 200,
) -> List[dict[str, object]]:
    """
    Retourne toutes les occurrences (jusqu'à max_occurrences) d'un ou plusieurs termes
    dans un chapitre avec leur fenêtre de contexte surlignée et la position (i / N).
    """
    if not text:
        return []
    merged = _compute_match_spans(text, terms)
    if not merged:
        return []
    total = len(merged)
    capped = min(total, max(1, int(max_occurrences)))
    items: List[dict[str, object]] = []
    for idx in range(capped):
        snippet_html, plain_excerpt = _render_snippet_window(text, merged, idx, max_length=max_length)
        s, e = merged[idx]
        items.append(
            {
                "index": idx + 1,
                "total": total,
                "start": s,
                "end": e,
                "matched_text": text[s:e],
                "snippet_html": snippet_html,
                "plain_excerpt": plain_excerpt,
            }
        )
    return items


def expand_self_closing_html_tags(html_content: str) -> str:
    """
    Développe les balises XHTML auto-fermées non vides (<div/>, <a id="x"/>, <span/>)
    en dehors de <svg>, <style> et des commentaires HTML pour préserver la mise en page HTML5.
    """
    chunks = _PROTECTED_BLOCK_RE.split(html_content)
    for i in range(0, len(chunks), 2):
        if chunks[i]:
            chunks[i] = _SELF_CLOSING_NON_VOID_RE.sub(
                lambda m: f"<{m.group(1)}{m.group(2) or ''}></{m.group(1)}>",
                chunks[i],
            )
    return "".join(chunks)


def sanitize_css_for_reader(css_text: str) -> str:
    """
    Assainit le CSS embarqué dans un EPUB tout en conservant intégralement
    les règles de mise en page (position, transform, flex, grid, @font-face, @media).
    """
    if not css_text:
        return ""
    cleaned = css_text
    # Supprimer les anciennes extensions exécutables IE / XBL
    cleaned = re.sub(r"expression\s*\([^)]*\)", "none", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"-moz-binding\s*:[^;}\n]+;?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"behavior\s*:[^;}\n]+;?", "", cleaned, flags=re.IGNORECASE)
    # Neutraliser les URLs réseau / javascript dans @import et url(...)
    cleaned = re.sub(
        r"@import\s+(?:url\(\s*)?['\"]?(?:https?:|//|file:|ftp:|javascript:)[^;}\n]+;?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"url\(\s*['\"]?\s*(?:https?:|//|file:|ftp:|javascript:|vbscript:)[^)]*\)",
        "none",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned


def sanitize_epub_html_for_reader(html_content: str) -> str:
    """
    Nettoie le contenu actif d'un XHTML EPUB (scripts, handlers inline, frames,
    liens javascript:, URLs réseau) sans altérer les schémas SVG, styles ni la mise en page.
    """
    # Supprimer balises actives avec contenu
    cleaned = re.sub(
        r"<\s*(script|iframe|frame|frameset|object|embed|applet)\b[^>]*>.*?</\s*\1\s*>",
        "",
        html_content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    # Supprimer balises actives auto-fermées et <base> / <meta http-equiv="refresh">
    cleaned = re.sub(
        r"<\s*(script|iframe|frame|object|embed|applet|base)\b[^>]*/?>",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"<\s*meta\b[^>]*http-equiv\s*=\s*['\"]?\s*refresh\b[^>]*/?>",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Supprimer déclaration XML (gênante lorsqu'injectée en HTML5)
    cleaned = re.sub(r"^\s*<\?xml[^>]*\?>", "", cleaned, flags=re.IGNORECASE)

    # Supprimer attributs d'événements on* uniquement dans les balises ouvrantes
    cleaned = _OPEN_TAG_RE.sub(
        lambda m: f"<{m.group(1)}{_ON_EVENT_ATTR_RE.sub('', m.group(2))}>" if m.group(2) else m.group(0),
        cleaned,
    )

    # Neutraliser les URLs javascript:, vbscript:, data:text/html
    cleaned = re.sub(
        r"\b(href|src|action|xlink:href|formaction|poster)\s*=\s*([\"'])\s*(?:javascript|vbscript|data\s*:\s*text/html)[^\"']*\2",
        r"\1=\2#\2",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Bloquer les URLs distantes externes dans les balises <link>
    cleaned = re.sub(
        r"(<link\b[^>]*\bhref\s*=\s*[\"'])(?:https?:|//|file:|ftp:)[^\"']*([\"'])",
        r"\1#\2",
        cleaned,
        flags=re.IGNORECASE,
    )

    # Développer les balises XHTML auto-fermées non vides hors <svg>/<style>
    cleaned = expand_self_closing_html_tags(cleaned)
    return cleaned
