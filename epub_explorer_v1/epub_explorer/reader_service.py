"""Service indépendant de lecture EPUB fidèle et sécurisée.

Supporte :
- Les feuilles CSS externes (<link> quel que soit l'ordre des attributs), @import locaux,
  <style> inline et ressources CSS url(...) (images de fond, polices @font-face).
- Les images HTML (src, srcset), SVG inline (<image href / xlink:href>) et attributs <html>/<body>.
- La détection automatique des pages à mise en page fixe (atlas, schémas, InDesign, PDF-to-EPUB)
  avec mise à l'échelle sans JavaScript.
- Le flux de ressources direct `epub://` pour Qt WebEngine (aucune limite de 2 Mo de setHtml).
"""

from __future__ import annotations

import base64
import html as html_lib
import mimetypes
import posixpath
import re
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .epub_detector import is_safe_zip_member_path
from .font_obfuscation import read_member as read_deobfuscated_member
from .pdf_layout import is_pdf2htmlex_page, parse_layout_css, reading_order_text
from .text_processor import extract_text_from_html, sanitize_css_for_reader, sanitize_epub_html_for_reader

# S'assurer que les types MIME courants dans les EPUB 2/3 sont toujours connus sur Debian
mimetypes.add_type("application/font-woff", ".woff")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/otf", ".otf")
mimetypes.add_type("font/ttf", ".ttf")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("application/xhtml+xml", ".xhtml")
mimetypes.add_type("text/css", ".css")

MAX_INLINE_RESOURCE_BYTES = 12 * 1024 * 1024
MAX_CSS_IMPORT_DEPTH = 5

_LINK_TAG_RE = re.compile(r"<link\b([^>]*)/?>", re.IGNORECASE | re.DOTALL)
_ATTR_RE = re.compile(
    r"""([a-zA-Z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""",
    re.DOTALL,
)
_STYLE_TAG_RE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.IGNORECASE | re.DOTALL)
_CSS_IMPORT_RE = re.compile(
    r"""@import\s+(?:url\(\s*(?:"([^"]+)"|'([^']+)'|([^)\s]+))\s*\)|"([^"]+)"|'([^']+)')\s*([^;]*);""",
    re.IGNORECASE,
)
_CSS_URL_RE = re.compile(
    r"""url\(\s*(?:"([^"]+)"|'([^']+)'|([^)\s]+))\s*\)""",
    re.IGNORECASE,
)
_TAG_URL_ATTR_RE = re.compile(
    r"""(\b(?:src|href|xlink:href|poster)\s*=\s*)(["'])([^"']+)\2""",
    re.IGNORECASE,
)
_SRCSET_ATTR_RE = re.compile(r"""(\bsrcset\s*=\s*)(["'])([^"']+)\2""", re.IGNORECASE)
_INLINE_STYLE_ATTR_RE = re.compile(r"""(\bstyle\s*=\s*)(["'])([^"']+)\2""", re.IGNORECASE)
_VIEWPORT_RE = re.compile(
    r"""<meta\b[^>]*name\s*=\s*["']viewport["'][^>]*content\s*=\s*["']([^"']+)["'][^>]*/?>""",
    re.IGNORECASE,
)
_VIEWPORT_ALT_RE = re.compile(
    r"""<meta\b[^>]*content\s*=\s*["']([^"']+)["'][^>]*name\s*=\s*["']viewport["'][^>]*/?>""",
    re.IGNORECASE,
)
_HTML_TAG_ATTRS_RE = re.compile(r"<html\b([^>]*)>", re.IGNORECASE | re.DOTALL)
_BODY_TAG_RE = re.compile(r"<body\b([^>]*)>(.*)</body\s*>", re.IGNORECASE | re.DOTALL)
_HEAD_TAG_RE = re.compile(r"<head\b[^>]*>(.*?)</head\s*>", re.IGNORECASE | re.DOTALL)
_ABS_POS_RE = re.compile(r"position\s*:\s*absolute\b", re.IGNORECASE)
_DIM_WIDTH_RE = re.compile(r"\bwidth\s*=\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_DIM_HEIGHT_RE = re.compile(r"\bheight\s*=\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_CSS_BODY_DIM_RE = re.compile(
    r"""(?:html\s*,\s*)?body[^{]*\{[^}]*\bwidth\s*:\s*(\d+(?:\.\d+)?)px[^}]*\bheight\s*:\s*(\d+(?:\.\d+)?)px""",
    re.IGNORECASE | re.DOTALL,
)
_CSS_ROOT_SIZE_RE = re.compile(
    r"""\b(?:width\s*:\s*(\d+(?:\.\d+)?)px)""",
    re.IGNORECASE,
)
_CSS_ROOT_HEIGHT_RE = re.compile(
    r"""\b(?:height\s*:\s*(\d+(?:\.\d+)?)px)""",
    re.IGNORECASE,
)
_HIGHLIGHT_TOKEN_RE = re.compile(
    r"(<style\b[^>]*>.*?</style\s*>|<script\b[^>]*>.*?</script\s*>|<title\b[^>]*>.*?</title\s*>|<!--.*?-->|<[^>]+>)",
    re.IGNORECASE | re.DOTALL,
)

# ── Surlignage insensible aux accents (aligné sur FTS5 unicode61 remove_diacritics 2) ──────────
#
# Principe : le HTML est découpé en balises (jamais modifiées) et en nœuds texte. Chaque caractère
# visible est décodé (entités `&eacute;`, `&#233;`…), replié (NFD sans diacritiques + minuscules)
# et conserve l'intervalle exact qu'il occupe dans le HTML source. La recherche se fait sur des
# jetons alphanumériques comme FTS5 ; les correspondances sont ensuite reprojetées sur le texte
# d'origine, et seuls des `<mark>` sont insérés autour de fragments du document source.

_HL_ENTITY_RE = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_HL_TAG_NAME_RE = re.compile(r"<\s*(/?)\s*([A-Za-z][A-Za-z0-9:_-]*)")
_HL_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_HL_BOOLEAN_OP_RE = re.compile(r"(?:^|\s)(?:AND|OR|NOT)(?:\s|$)")
# Balises « en ligne » : elles ne coupent pas un mot (`lib<em>er</em>té`).
_HL_INLINE_TAGS = {
    "a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "del", "dfn", "em", "font", "i", "ins",
    "kbd", "mark", "q", "s", "samp", "small", "span", "strong", "sub", "sup", "time", "u", "var", "wbr",
}
# Sous-arbres dont le texte n'est jamais surligné (balisage non HTML).
_HL_SKIP_SUBTREE_TAGS = {"svg", "math"}
_HL_FOLD_CACHE: Dict[str, str] = {}


def _hl_fold_char(ch: str) -> str:
    """Replie un caractère comme FTS5 remove_diacritics 2 : NFD, retrait des diacritiques, minuscule.

    Les ligatures (œ, æ, ﬁ) et ß ne sont volontairement PAS dépliées : FTS5 unicode61 ne les
    rapproche pas non plus, et surligner ce que la recherche ne trouve pas serait incohérent.
    """
    folded = _HL_FOLD_CACHE.get(ch)
    if folded is None:
        decomposed = unicodedata.normalize("NFD", ch)
        folded = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
        _HL_FOLD_CACHE[ch] = folded
    return folded


def extract_highlight_phrases(query: str) -> List[List[str]]:
    """Transforme la requête en phrases à surligner (listes de jetons repliés), comme FTS5.

    Réutilise `compile_fts_query` : mots isolés, expressions entre guillemets, exclusions `-mot`
    et opérandes de `NOT` ignorés (mode booléen détecté si AND/OR/NOT apparaissent en majuscules).
    """
    from .search_engine import compile_fts_query  # import local : évite tout cycle à l'import

    # NFC : une requête saisie en forme décomposée (e + U+0301) ne doit pas être coupée en morceaux
    cleaned = unicodedata.normalize("NFC", query or "").strip()
    if not cleaned:
        return []
    mode = "boolean" if _HL_BOOLEAN_OP_RE.search(cleaned) else "all"
    _expr, terms = compile_fts_query(cleaned, mode)
    if not terms and cleaned.count('"') % 2 == 1:
        # Guillemet non fermé : se rabattre sur la requête sans guillemets
        _expr, terms = compile_fts_query(cleaned.replace('"', " "), "all")

    phrases: List[List[str]] = []
    seen: Set[Tuple[str, ...]] = set()
    for term in terms:
        folded = "".join(_hl_fold_char(c) for c in term)
        tokens = _HL_WORD_RE.findall(folded)
        key = tuple(tokens)
        if not tokens or key in seen or len("".join(tokens)) < 2:
            continue
        seen.add(key)
        phrases.append(tokens)
    return phrases


def highlight_query_in_html(body_html: str, query: str, mark_open: str = "<mark>", mark_close: str = "</mark>") -> str:
    """Surligne les occurrences de `query` dans les nœuds texte de `body_html` sans altérer le balisage.

    - insensible aux accents et à la casse (`liberte` ↔ `liberté`, `ete` ↔ `été`, `garcon` ↔ `garçon`) ;
    - caractères combinés (`e` + U+0301) et entités HTML pris en compte, positions exactes conservées ;
    - limites de mots respectées (`ete` ne surligne pas `completement`) ;
    - jamais dans les balises, attributs, <style>, <script>, <title>, commentaires, SVG ou MathML ;
    - le terme recherché n'est jamais injecté : seules les balises `mark_open`/`mark_close` sont ajoutées.
    """
    if not body_html or not query or not query.strip():
        return body_html
    phrases = extract_highlight_phrases(query)
    if not phrases:
        return body_html

    parts = _HIGHLIGHT_TOKEN_RE.split(body_html)

    # 1. Flux normalisé : chaque caractère replié pointe vers l'unité source (début, fin) dans body_html.
    unit_start: List[int] = []
    unit_end: List[int] = []
    unit_combining: List[bool] = []
    norm_chars: List[str] = []
    norm_unit: List[int] = []  # -1 = séparateur virtuel (balise bloc, contenu ignoré)
    segments: List[Tuple[int, int]] = []  # nœuds texte surlignables (début, fin) dans body_html

    def _add_separator() -> None:
        if norm_chars and norm_chars[-1] != " ":
            norm_chars.append(" ")
            norm_unit.append(-1)

    offset = 0
    skip_depth = 0
    for idx, part in enumerate(parts):
        part_start = offset
        offset += len(part)
        if not part:
            continue
        if idx % 2 == 1:  # balise ou bloc protégé
            m = _HL_TAG_NAME_RE.match(part)
            name = m.group(2).lower() if m else ""
            if name in _HL_SKIP_SUBTREE_TAGS and not part.rstrip().endswith("/>"):
                skip_depth += -1 if m and m.group(1) else 1
                skip_depth = max(0, skip_depth)
            if name not in _HL_INLINE_TAGS:
                _add_separator()
            continue
        if skip_depth > 0:
            _add_separator()
            continue
        segments.append((part_start, offset))
        pos = 0
        length = len(part)
        while pos < length:
            ch = part[pos]
            raw_len = 1
            decoded = ch
            if ch == "&":
                em = _HL_ENTITY_RE.match(part, pos)
                if em:
                    candidate = html_lib.unescape(em.group(0))
                    if candidate != em.group(0):
                        decoded = candidate
                        raw_len = len(em.group(0))
            unit = len(unit_start)
            unit_start.append(part_start + pos)
            unit_end.append(part_start + pos + raw_len)
            unit_combining.append(len(decoded) == 1 and unicodedata.combining(decoded) != 0)
            for dch in decoded:
                for fch in _hl_fold_char(dch):
                    norm_chars.append(fch)
                    norm_unit.append(unit)
            pos += raw_len

    if not segments:
        return body_html
    norm_text = "".join(norm_chars)

    # 2. Jetons alphanumériques (équivalent tokenizer unicode61) avec leurs bornes dans le flux.
    tokens = [(m.group(0), m.start(), m.end()) for m in _HL_WORD_RE.finditer(norm_text)]
    by_first: Dict[str, List[List[str]]] = {}
    for phrase in phrases:
        by_first.setdefault(phrase[0], []).append(phrase)

    raw_spans: List[Tuple[int, int]] = []
    n_units = len(unit_start)
    for i, (tok, t_start, _t_end) in enumerate(tokens):
        candidates = by_first.get(tok)
        if not candidates:
            continue
        for phrase in candidates:
            k = len(phrase)
            if i + k > len(tokens) or any(tokens[i + j][0] != phrase[j] for j in range(1, k)):
                continue
            first_unit = norm_unit[t_start]
            last_unit = norm_unit[tokens[i + k - 1][2] - 1]
            if first_unit < 0 or last_unit < 0:
                continue
            # Inclure les diacritiques combinants qui suivent (e + U+0301) pour ne pas les isoler.
            while last_unit + 1 < n_units and unit_combining[last_unit + 1] and unit_end[last_unit] == unit_start[last_unit + 1]:
                last_unit += 1
            raw_spans.append((unit_start[first_unit], unit_end[last_unit]))

    if not raw_spans:
        return body_html

    raw_spans.sort()
    merged: List[Tuple[int, int]] = []
    for s, e in raw_spans:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    # 3. Reconstruction : on n'insère des <mark> qu'à l'intérieur des nœuds texte (jamais à cheval sur une balise).
    out: List[str] = []
    cursor = 0
    span_idx = 0
    for seg_start, seg_end in segments:
        while span_idx < len(merged) and merged[span_idx][1] <= seg_start:
            span_idx += 1
        j = span_idx
        while j < len(merged) and merged[j][0] < seg_end:
            s = max(merged[j][0], seg_start)
            e = min(merged[j][1], seg_end)
            piece = body_html[s:e]
            if piece.strip():
                out.append(body_html[cursor:s])
                out.append(mark_open + piece + mark_close)
                cursor = e
            j += 1
    out.append(body_html[cursor:])
    return "".join(out)

_SAFE_FONT_MIMES = {
    "font/woff2",
    "font/woff",
    "application/font-woff",
    "application/font-woff2",
    "font/otf",
    "application/vnd.ms-opentype",
    "application/font-sfnt",
    "font/ttf",
    "application/x-font-ttf",
    "application/x-font-truetype",
    "application/x-font-opentype",
}

_FONT_EXT_MIME = {
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".otf": "font/otf",
    ".ttf": "font/ttf",
}

_IMAGE_EXT_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".bmp": "image/bmp",
    ".avif": "image/avif",
}


def _parse_attrs(attr_text: str) -> Dict[str, str]:
    attrs: Dict[str, str] = {}
    for m in _ATTR_RE.finditer(attr_text):
        key = m.group(1).lower()
        val = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
        attrs[key] = html_lib.unescape(val or "")
    return attrs


def _guess_resource_mime(path: str) -> str:
    ext = posixpath.splitext(path.lower())[1]
    if ext in _IMAGE_EXT_MIME:
        return _IMAGE_EXT_MIME[ext]
    if ext in _FONT_EXT_MIME:
        return _FONT_EXT_MIME[ext]
    if ext in {".xhtml", ".xht"}:
        return "application/xhtml+xml"
    if ext in {".html", ".htm"}:
        return "text/html"
    if ext == ".css":
        return "text/css"
    if ext == ".xml":
        return "application/xml"
    mime, _ = mimetypes.guess_type(path)
    return mime or "application/octet-stream"


def _is_external_url(url: str) -> bool:
    low = url.strip().lower()
    return low.startswith(("http://", "https://", "//", "file://", "ftp://", "mailto:", "javascript:", "vbscript:"))


def _safe_body_attrs(raw_attrs: str) -> str:
    """Conserve les attributs de mise en page sûrs de <body> ou <html> (id, class, style, dir, lang)."""
    if not raw_attrs:
        return ""
    parsed = _parse_attrs(raw_attrs)
    allowed = ("id", "class", "style", "dir", "lang", "xml:lang")
    kept: List[str] = []
    for key, val in parsed.items():
        if key in allowed or key.startswith("data-"):
            if key == "style":
                val = sanitize_css_for_reader(val)
            kept.append(f'{key}="{html_lib.escape(val, quote=True)}"')
    return (" " + " ".join(kept)) if kept else ""


def _parse_viewport_dimensions(html_text: str) -> Tuple[Optional[int], Optional[int]]:
    m = _VIEWPORT_RE.search(html_text) or _VIEWPORT_ALT_RE.search(html_text)
    if not m:
        return None, None
    content = m.group(1)
    mw = _DIM_WIDTH_RE.search(content)
    mh = _DIM_HEIGHT_RE.search(content)
    w = int(round(float(mw.group(1)))) if mw else None
    h = int(round(float(mh.group(1)))) if mh else None
    if w and (w < 100 or w > 6000):
        w = None
    if h and (h < 100 or h > 10000):
        h = None
    return w, h


def _theme_palette(theme: str) -> Dict[str, str]:
    if theme == "sepia":
        return {
            "bg": "#F5EFE4",
            "desk": "#E3D9C7",
            "fg": "#2F261D",
            "muted": "#6F6252",
            "mark_bg": "#F1D48A",
            "border": "#D4C6B0",
        }
    if theme == "dark":
        return {
            "bg": "#15181C",
            "desk": "#0D1014",
            "fg": "#E6E4DF",
            "muted": "#9CA3AF",
            "mark_bg": "#6B5416",
            "border": "#2C333C",
        }
    return {
        "bg": "#FCFBFA",
        "desk": "#E8ECEF",
        "fg": "#1F2328",
        "muted": "#5E6570",
        "mark_bg": "#FDE68A",
        "border": "#D0D7DE",
    }


def build_reader_css(
    theme: str = "paper",
    font_size: int = 17,
    line_height: float = 1.65,
    effective_layout: str = "reflowable",
    page_width: Optional[int] = None,
    page_height: Optional[int] = None,
) -> str:
    """Construit la feuille de style du lecteur selon le mode (original/fixe ou texte adapté)."""
    pal = _theme_palette(theme)

    if effective_layout == "fixed":
        w_rule = f"width: {int(page_width)}px;" if page_width else ""
        h_rule = f"min-height: {int(page_height)}px;" if page_height else ""
        return f"""
        :where(html) {{
            background-color: {pal['desk']};
            margin: 0;
            padding: 16px 0;
        }}
        :where(body) {{
            background-color: #FFFFFF;
            margin: 0 auto;
            position: relative;
            box-shadow: 0 2px 18px rgba(15, 23, 42, 0.14);
            {w_rule}
            {h_rule}
        }}
        mark {{
            background: {pal['mark_bg']};
            color: inherit;
            border-radius: 2px;
        }}
        """

    # Mode texte adapté : sélecteurs :where(...) à spécificité nulle pour NE PAS écraser
    # les schémas positionnés, tableaux, exposants/indices ou classes d'éditeur.
    return f"""
    :where(html) {{
        background-color: {pal['bg']};
        color: {pal['fg']};
    }}
    :where(body) {{
        background-color: {pal['bg']};
        color: {pal['fg']};
        font-family: "Source Serif 4", Georgia, "Liberation Serif", serif;
        font-size: {int(font_size)}px;
        line-height: {float(line_height):.2f};
        margin: 0 auto;
        padding: 2rem 2.25rem 3.5rem;
        max-width: 72ch;
        overflow-wrap: break-word;
    }}
    :where(h1, h2, h3, h4) {{
        line-height: 1.25;
        margin-top: 1.35em;
        margin-bottom: 0.55em;
        break-after: avoid;
    }}
    :where(p) {{
        margin: 0 0 0.85em 0;
    }}
    :where(blockquote) {{
        color: {pal['muted']};
        margin: 1.15em 1.5em;
        font-style: italic;
    }}
    :where(img, svg) {{
        max-width: 100%;
        height: auto;
    }}
    :where(figure) {{
        margin: 1.2em auto;
        text-align: center;
        break-inside: avoid;
    }}
    :where(figcaption) {{
        color: {pal['muted']};
        font-size: 0.88em;
        margin-top: 0.4em;
    }}
    :where(sup, sub) {{
        font-size: 0.74em;
        line-height: 0;
        position: relative;
        vertical-align: baseline;
    }}
    :where(sup) {{ top: -0.45em; }}
    :where(sub) {{ bottom: -0.22em; }}
    :where(table) {{
        border-collapse: collapse;
        max-width: 100%;
        margin: 1em 0;
    }}
    :where(th, td) {{
        border: 1px solid {pal['border']};
        padding: 0.35em 0.55em;
    }}
    mark {{
        background: {pal['mark_bg']};
        color: inherit;
        padding: 0 2px;
        border-radius: 2px;
    }}
    :where(a) {{
        color: inherit;
        text-decoration: underline;
    }}
    """


class EpubReaderService:
    """Charge des chapitres XHTML/HTML, résout CSS/polices/images/SVG et gère la mise en page fixe."""

    def _build_archive_maps(self, zf: zipfile.ZipFile) -> Tuple[Dict[str, str], Dict[str, str]]:
        names_map = {n: n for n in zf.namelist()}
        lower_map = {n.lower(): n for n in zf.namelist()}
        return names_map, lower_map

    def _read_opf_layout_info(self, zf: zipfile.ZipFile, member_path: str) -> Tuple[bool, str]:
        """Détecte si l'EPUB ou le chapitre courant est déclaré `pre-paginated` dans l'OPF."""
        try:
            container_root = ET.fromstring(zf.read("META-INF/container.xml"))
            rootfile = None
            for elem in container_root.iter():
                if elem.tag.endswith("rootfile"):
                    rootfile = elem
                    break
            if rootfile is None:
                return False, ""
            opf_path = rootfile.attrib.get("full-path", "").strip()
            if not opf_path or not is_safe_zip_member_path(opf_path):
                return False, ""
            opf_root = ET.fromstring(zf.read(opf_path))
            opf_dir = posixpath.dirname(opf_path)
            book_fixed = False
            manifest_hrefs: Dict[str, str] = {}
            spine_fixed_hrefs: Set[str] = set()

            for elem in opf_root.iter():
                tag = elem.tag.split("}")[-1].lower()
                if tag == "meta":
                    prop = elem.attrib.get("property", "").strip().lower()
                    val = (elem.text or "").strip().lower()
                    name_attr = elem.attrib.get("name", "").strip().lower()
                    content_attr = elem.attrib.get("content", "").strip().lower()
                    if prop == "rendition:layout" and val == "pre-paginated":
                        book_fixed = True
                    elif name_attr == "fixed-layout" and content_attr == "true":
                        book_fixed = True
                elif tag == "item":
                    item_id = elem.attrib.get("id", "").strip()
                    href = urllib.parse.unquote(elem.attrib.get("href", "").split("#", 1)[0]).strip()
                    if item_id and href:
                        joined = posixpath.normpath(posixpath.join(opf_dir, href)) if opf_dir else posixpath.normpath(href)
                        manifest_hrefs[item_id] = joined.lstrip("./").lower()
                elif tag == "itemref":
                    props = elem.attrib.get("properties", "").lower().split()
                    idref = elem.attrib.get("idref", "").strip()
                    if "rendition:layout-pre-paginated" in props and idref in manifest_hrefs:
                        spine_fixed_hrefs.add(manifest_hrefs[idref])
                    elif "rendition:layout-reflowable" in props and idref in manifest_hrefs:
                        if manifest_hrefs[idref] == member_path.lower():
                            return False, "reflowable"

            if member_path.lower() in spine_fixed_hrefs:
                return True, "pre-paginated"
            return (book_fixed, "pre-paginated" if book_fixed else "reflowable")
        except Exception:
            return False, ""

    def _detect_fixed_layout(
        self,
        zf: zipfile.ZipFile,
        member: str,
        raw_html: str,
        combined_css: str,
    ) -> Tuple[bool, Optional[int], Optional[int]]:
        """Combine métadonnées OPF, viewport et heuristique CSS pour repérer un livre à mise en page fixe."""
        opf_fixed, _ = self._read_opf_layout_info(zf, member)
        vp_w, vp_h = _parse_viewport_dimensions(raw_html)
        if opf_fixed:
            return True, vp_w, vp_h
        if vp_w and vp_h:
            return True, vp_w, vp_h

        # Heuristique pour les atlas / PDF-to-EPUB / exports InDesign sans balise rendition:layout
        abs_count = len(_ABS_POS_RE.findall(combined_css)) + len(_ABS_POS_RE.findall(raw_html))
        if abs_count >= 4:
            # Tenter de récupérer la largeur/hauteur déclarée sur body ou le conteneur racine
            body_dim = _CSS_BODY_DIM_RE.search(combined_css)
            if body_dim:
                return True, int(round(float(body_dim.group(1)))), int(round(float(body_dim.group(2))))
            body_open = re.search(r"<body\b([^>]*)>", raw_html, re.IGNORECASE)
            if body_open:
                attrs = _parse_attrs(body_open.group(1))
                st = attrs.get("style", "")
                mw = _CSS_ROOT_SIZE_RE.search(st)
                mh = _CSS_ROOT_HEIGHT_RE.search(st)
                if mw and mh:
                    return True, int(round(float(mw.group(1)))), int(round(float(mh.group(1))))
            return True, vp_w, vp_h
        return False, vp_w, vp_h

    def _read_css_with_imports(
        self,
        zf: zipfile.ZipFile,
        css_member: str,
        names_map: Dict[str, str],
        lower_map: Dict[str, str],
        visited: Set[str],
        inline_assets: bool,
        depth: int = 0,
    ) -> str:
        if depth > MAX_CSS_IMPORT_DEPTH or css_member in visited:
            return ""
        if not is_safe_zip_member_path(css_member):
            return ""
        visited.add(css_member)
        try:
            css_text = zf.read(css_member).decode("utf-8", errors="replace")
        except Exception:
            return ""

        css_dir = posixpath.dirname(css_member)

        # Résoudre les @import locaux avant de nettoyer le reste
        def replace_import(match: re.Match[str]) -> str:
            href = next((g for g in match.groups()[:5] if g), "").strip()
            media = (match.group(6) or "").strip()
            if not href or _is_external_url(href):
                return ""
            resolved = self._resolve_relative(css_dir, href, names_map, lower_map)
            if not resolved:
                return ""
            nested = self._read_css_with_imports(
                zf, resolved, names_map, lower_map, visited, inline_assets=inline_assets, depth=depth + 1
            )
            if not nested:
                return ""
            return f"@media {media} {{\n{nested}\n}}" if media else nested

        css_text = _CSS_IMPORT_RE.sub(replace_import, css_text)
        css_text = sanitize_css_for_reader(css_text)

        if inline_assets:
            css_text = self._rewrite_css_urls_to_data_uri(zf, css_dir, css_text, names_map, lower_map)
        return css_text

    def _rewrite_css_urls_to_data_uri(
        self,
        zf: zipfile.ZipFile,
        base_dir: str,
        css_text: str,
        names_map: Dict[str, str],
        lower_map: Dict[str, str],
    ) -> str:
        def replace_url(match: re.Match[str]) -> str:
            raw_url = next((g for g in match.groups() if g is not None), "").strip()
            if not raw_url or raw_url.startswith("#"):
                return match.group(0)
            low = raw_url.lower()
            if low.startswith("data:"):
                if low.startswith(("data:image/", "data:font/", "data:application/font", "data:application/x-font")):
                    return match.group(0)
                return "none"
            if _is_external_url(raw_url):
                return "none"
            resolved = self._resolve_relative(base_dir, raw_url, names_map, lower_map)
            if not resolved or not is_safe_zip_member_path(resolved):
                return "none"
            mime = _guess_resource_mime(resolved)
            if not (mime.startswith("image/") or mime in _SAFE_FONT_MIMES):
                return "none"
            try:
                # Polices obscurcies (IDPF / Adobe) : désobscurcies, sinon illisibles par le moteur
                data = read_deobfuscated_member(zf, resolved) if mime in _SAFE_FONT_MIMES else zf.read(resolved)
                if len(data) > MAX_INLINE_RESOURCE_BYTES:
                    return "none"
                b64 = base64.b64encode(data).decode("ascii")
                return f'url("data:{mime};base64,{b64}")'
            except Exception:
                return "none"

        return _CSS_URL_RE.sub(replace_url, css_text)

    def _embed_resource_data_uri(
        self,
        zf: zipfile.ZipFile,
        base_dir: str,
        raw_url: str,
        names_map: Dict[str, str],
        lower_map: Dict[str, str],
    ) -> Optional[str]:
        if not raw_url or raw_url.startswith("#"):
            return raw_url
        low = raw_url.strip().lower()
        if low.startswith("data:image/"):
            return raw_url
        if _is_external_url(raw_url):
            return None
        resolved = self._resolve_relative(base_dir, raw_url, names_map, lower_map)
        if not resolved or not is_safe_zip_member_path(resolved):
            return None
        mime = _guess_resource_mime(resolved)
        if not mime.startswith("image/"):
            return None
        try:
            data = zf.read(resolved)
            if len(data) > MAX_INLINE_RESOURCE_BYTES:
                return None
            b64 = base64.b64encode(data).decode("ascii")
            return f"data:{mime};base64,{b64}"
        except Exception:
            return None

    def _extract_head_and_styles(
        self,
        zf: zipfile.ZipFile,
        sanitized_html: str,
        base_dir: str,
        names_map: Dict[str, str],
        lower_map: Dict[str, str],
        inline_assets: bool,
    ) -> Tuple[List[str], str]:
        """Extrait toutes les feuilles <link rel='stylesheet'> (tout ordre d'attributs) et <style> inline."""
        collected_css: List[str] = []
        visited_css: Set[str] = set()

        for match in _LINK_TAG_RE.finditer(sanitized_html):
            attrs = _parse_attrs(match.group(1))
            rel_tokens = set(attrs.get("rel", "").lower().split())
            href = attrs.get("href", "").strip()
            if "stylesheet" in rel_tokens and "alternate" not in rel_tokens and href:
                if _is_external_url(href):
                    continue
                resolved = self._resolve_relative(base_dir, href, names_map, lower_map)
                if resolved:
                    css_chunk = self._read_css_with_imports(
                        zf, resolved, names_map, lower_map, visited_css, inline_assets=inline_assets
                    )
                    if css_chunk:
                        media = attrs.get("media", "").strip()
                        if media and media.lower() != "all":
                            collected_css.append(f"@media {media} {{\n{css_chunk}\n}}")
                        else:
                            collected_css.append(css_chunk)

        # Récupérer aussi les blocs <style> inline (dans <head> ou <body>)
        for m in _STYLE_TAG_RE.finditer(sanitized_html):
            css_text = sanitize_css_for_reader(m.group(1))
            if inline_assets:
                css_text = self._rewrite_css_urls_to_data_uri(zf, base_dir, css_text, names_map, lower_map)
            if css_text.strip():
                collected_css.append(css_text)

        # Supprimer les <link rel=stylesheet> et <style> déjà collectés pour éviter les doublons
        def _drop_stylesheet_link(match: re.Match[str]) -> str:
            attrs = _parse_attrs(match.group(1))
            rel_tokens = set(attrs.get("rel", "").lower().split())
            if "stylesheet" in rel_tokens:
                return ""
            return match.group(0)

        stripped = _LINK_TAG_RE.sub(_drop_stylesheet_link, sanitized_html)
        stripped = _STYLE_TAG_RE.sub("", stripped)
        return collected_css, stripped

    def _rewrite_html_assets(
        self,
        zf: zipfile.ZipFile,
        base_dir: str,
        body_html: str,
        names_map: Dict[str, str],
        lower_map: Dict[str, str],
    ) -> str:
        """Embarque images HTML (src/srcset), SVG (<image href/xlink:href>) et style='url(...)'."""

        def replace_inline_style(match: re.Match[str]) -> str:
            prefix, quote, css_val = match.group(1), match.group(2), match.group(3)
            safe_val = sanitize_css_for_reader(css_val)
            safe_val = self._rewrite_css_urls_to_data_uri(zf, base_dir, safe_val, names_map, lower_map)
            return f"{prefix}{quote}{safe_val}{quote}"

        def replace_srcset(match: re.Match[str]) -> str:
            prefix, quote, val = match.group(1), match.group(2), match.group(3)
            items_out: List[str] = []
            for part in val.split(","):
                tokens = part.strip().split()
                if not tokens:
                    continue
                embedded = self._embed_resource_data_uri(zf, base_dir, tokens[0], names_map, lower_map)
                if embedded:
                    descriptor = " " + " ".join(tokens[1:]) if len(tokens) > 1 else ""
                    items_out.append(embedded + descriptor)
            if not items_out:
                return ""
            return f'{prefix}{quote}{", ".join(items_out)}{quote}'

        def replace_url(match: re.Match[str]) -> str:
            prefix, quote, url = match.group(1), match.group(2), match.group(3)
            stripped = url.strip()
            if stripped.startswith("#"):
                return match.group(0)
            low_prefix = prefix.lower()
            if low_prefix.startswith("src") or low_prefix.startswith("poster"):
                embedded = self._embed_resource_data_uri(zf, base_dir, stripped, names_map, lower_map)
                return f"{prefix}{quote}{embedded or '#'}{quote}"
            if low_prefix.startswith(("xlink:href", "href")):
                # Support des <image xlink:href="..."> et <image href="..."> à l'intérieur des SVG
                clean_path = urllib.parse.unquote(stripped.split("#", 1)[0]).strip()
                ext = posixpath.splitext(clean_path.lower())[1]
                if ext in _IMAGE_EXT_MIME:
                    embedded = self._embed_resource_data_uri(zf, base_dir, stripped, names_map, lower_map)
                    return f"{prefix}{quote}{embedded or '#'}{quote}"
                # Les liens internes de chapitre (#ancre ou autre .xhtml) sont neutralisés en srcDoc
                return f"{prefix}{quote}#{quote}"
            return f"{prefix}{quote}#{quote}"

        out = _INLINE_STYLE_ATTR_RE.sub(replace_inline_style, body_html)
        out = _SRCSET_ATTR_RE.sub(replace_srcset, out)
        out = _TAG_URL_ATTR_RE.sub(replace_url, out)
        return out

    def load_chapter_html(
        self,
        epub_path: str | Path,
        source_href: str,
        font_size: int = 17,
        line_height: float = 1.65,
        theme: str = "paper",
        highlight_query: str = "",
        layout_mode: str = "auto",
    ) -> Dict[str, object]:
        """Charge et rend un chapitre EPUB autonome (data URI) pour le web, QTextBrowser ou tests."""
        path = Path(epub_path)
        if not path.exists():
            raise FileNotFoundError(f"Fichier EPUB inaccessible : {path}")
        if not is_safe_zip_member_path(source_href):
            raise ValueError("Chemin de chapitre refusé pour des raisons de sécurité.")

        with zipfile.ZipFile(path, "r") as zf:
            names_map, lower_map = self._build_archive_maps(zf)
            member = names_map.get(source_href) or lower_map.get(source_href.lower())
            if not member:
                raise FileNotFoundError(f"Chapitre introuvable dans l'archive : {source_href}")

            raw = zf.read(member).decode("utf-8", errors="replace")
            base_dir = posixpath.dirname(member)
            sanitized = sanitize_epub_html_for_reader(raw)

            inline_css, stripped = self._extract_head_and_styles(
                zf, sanitized, base_dir, names_map, lower_map, inline_assets=True
            )
            book_css = "\n".join(inline_css)

            html_attrs_match = _HTML_TAG_ATTRS_RE.search(stripped)
            html_attrs = _safe_body_attrs(html_attrs_match.group(1)) if html_attrs_match else ""

            body_match = _BODY_TAG_RE.search(stripped)
            if body_match:
                body_attrs = _safe_body_attrs(body_match.group(1))
                body_html = body_match.group(2)
            else:
                body_attrs = ""
                body_html = stripped

            body_html = self._rewrite_html_assets(zf, base_dir, body_html, names_map, lower_map)

            if highlight_query and highlight_query.strip():
                body_html = self._highlight_term_in_html(body_html, highlight_query.strip())

            is_fixed, page_w, page_h = self._detect_fixed_layout(zf, member, raw, book_css)
            if layout_mode == "original":
                effective_layout = "fixed"
            elif layout_mode == "reflowable":
                effective_layout = "reflowable"
            else:
                effective_layout = "fixed" if is_fixed else "reflowable"

            reader_css = build_reader_css(
                theme=theme,
                font_size=font_size,
                line_height=line_height,
                effective_layout=effective_layout,
                page_width=page_w,
                page_height=page_h,
            )

            combined_css = book_css + "\n" + reader_css
            document = (
                f"<!doctype html><html{html_attrs}><head><meta charset='utf-8'>"
                "<meta http-equiv='Content-Security-Policy' "
                "content=\"default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:;\">"
                f"<style>{combined_css}</style></head><body{body_attrs}>{body_html}</body></html>"
            )
            return {
                "html": document,
                "body_html": body_html,
                "body_attrs": body_attrs,
                "css": book_css,
                "reader_css": reader_css,
                "source_href": member,
                "is_fixed_layout": is_fixed,
                "effective_layout": effective_layout,
                "page_width": page_w,
                "page_height": page_h,
            }

    def read_archive_resource(
        self,
        epub_path: str | Path,
        member_href: str,
        font_size: int = 17,
        line_height: float = 1.65,
        theme: str = "paper",
        highlight_query: str = "",
        layout_mode: str = "auto",
    ) -> Tuple[bytes, str, Dict[str, object]]:
        """
        Sert directement un membre de l'archive EPUB pour le schéma personnalisé `epub://`
        de Qt WebEngine (aucune limite de taille base64, résolution native CSS/polices/SVG/images).
        """
        clean_href = urllib.parse.unquote(member_href.split("#", 1)[0]).lstrip("/")
        if not is_safe_zip_member_path(clean_href):
            raise ValueError("Chemin d'archive refusé pour des raisons de sécurité.")

        path = Path(epub_path)
        if not path.exists():
            raise FileNotFoundError(f"Fichier EPUB inaccessible : {path}")

        with zipfile.ZipFile(path, "r") as zf:
            names_map, lower_map = self._build_archive_maps(zf)
            member = names_map.get(clean_href) or lower_map.get(clean_href.lower())
            if not member:
                raise FileNotFoundError(f"Ressource introuvable dans l'archive : {clean_href}")

            mime = _guess_resource_mime(member)
            if mime in _SAFE_FONT_MIMES:
                raw_bytes = read_deobfuscated_member(zf, member)
            else:
                raw_bytes = zf.read(member)

            # CSS : assainir sans casser @import locaux ni url(...) relatifs (résolus par epub://)
            if mime == "text/css":
                css_text = sanitize_css_for_reader(raw_bytes.decode("utf-8", errors="replace"))
                return css_text.encode("utf-8"), "text/css; charset=utf-8", {}

            # Chapitres XHTML/HTML : assainir, développer balises auto-fermées, injecter CSP & reader CSS
            if mime in {"application/xhtml+xml", "text/html"}:
                raw_html = raw_bytes.decode("utf-8", errors="replace")
                sanitized = sanitize_epub_html_for_reader(raw_html)
                base_dir = posixpath.dirname(member)

                # Lire le CSS lié uniquement pour la détection fixed-layout (Chromium le chargera nativement via epub://)
                preview_css, _ = self._extract_head_and_styles(
                    zf, sanitized, base_dir, names_map, lower_map, inline_assets=False
                )
                is_fixed, page_w, page_h = self._detect_fixed_layout(zf, member, raw_html, "\n".join(preview_css))
                if layout_mode == "original":
                    effective_layout = "fixed"
                elif layout_mode == "reflowable":
                    effective_layout = "reflowable"
                else:
                    effective_layout = "fixed" if is_fixed else "reflowable"

                reader_css = build_reader_css(
                    theme=theme,
                    font_size=font_size,
                    line_height=line_height,
                    effective_layout=effective_layout,
                    page_width=page_w,
                    page_height=page_h,
                )

                # Conserver les feuilles <link> / <style> d'origine, en ajoutant la CSP + style lecteur
                csp_meta = (
                    "<meta charset='utf-8'>"
                    "<meta http-equiv='Content-Security-Policy' "
                    "content=\"default-src 'none'; img-src epub: data: blob:; "
                    "style-src 'unsafe-inline' epub:; font-src epub: data:; media-src epub: data:;\">"
                )
                reader_style = f"<style id='epub-explorer-reader-style'>{reader_css}</style>"

                head_match = _HEAD_TAG_RE.search(sanitized)
                if head_match:
                    injected_head = csp_meta + head_match.group(1) + reader_style
                    doc = sanitized[: head_match.start(1)] + injected_head + sanitized[head_match.end(1) :]
                else:
                    doc = f"<!doctype html><html><head>{csp_meta}{reader_style}</head><body>{sanitized}</body></html>"

                if not doc.lstrip().lower().startswith("<!doctype"):
                    doc = "<!doctype html>\n" + doc

                if highlight_query and highlight_query.strip():
                    body_m = _BODY_TAG_RE.search(doc)
                    if body_m:
                        highlighted = self._highlight_term_in_html(body_m.group(2), highlight_query.strip())
                        doc = doc[: body_m.start(2)] + highlighted + doc[body_m.end(2) :]

                meta = {
                    "source_href": member,
                    "is_fixed_layout": is_fixed,
                    "effective_layout": effective_layout,
                    "page_width": page_w,
                    "page_height": page_h,
                }
                return doc.encode("utf-8"), "text/html; charset=utf-8", meta

            # Ressources binaires (images, SVG, polices, etc.) servies telles quelles
            if mime == "image/svg+xml":
                svg_text = sanitize_epub_html_for_reader(raw_bytes.decode("utf-8", errors="replace"))
                return svg_text.encode("utf-8"), "image/svg+xml; charset=utf-8", {}
            return raw_bytes, mime, {}

    def extract_chapter_plain_text(
        self,
        epub_path: str | Path,
        source_href: str,
    ) -> str:
        """
        Extrait le texte propre d'un chapitre directement depuis l'archive EPUB
        en préservant les balises inline (<span> de crénage InDesign, <sup>, <sub>, <em>).
        """
        path = Path(epub_path)
        if not path.exists():
            raise FileNotFoundError(f"Fichier EPUB inaccessible : {path}")
        if not is_safe_zip_member_path(source_href):
            raise ValueError("Chemin de chapitre refusé pour des raisons de sécurité.")

        with zipfile.ZipFile(path, "r") as zf:
            names_map, lower_map = self._build_archive_maps(zf)
            member = names_map.get(source_href) or lower_map.get(source_href.lower())
            if not member:
                raise FileNotFoundError(f"Chapitre introuvable dans l'archive : {source_href}")
            raw_bytes = zf.read(member)
            if is_pdf2htmlex_page(raw_bytes):
                ordered = self._pdf_layout_reading_text(zf, names_map, lower_map, member, raw_bytes)
                if ordered:
                    return ordered
            clean_text, _title = extract_text_from_html(raw_bytes)
            return clean_text

    _LINKED_CSS_RE = re.compile(rb"<link\b[^>]*>", re.IGNORECASE)
    _HREF_RE = re.compile(rb"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)

    def _pdf_layout_reading_text(
        self,
        zf: zipfile.ZipFile,
        names_map: Dict[str, str],
        lower_map: Dict[str, str],
        member: str,
        raw_bytes: bytes,
    ) -> str:
        """Texte d'une page pdf2htmlEX dans l'ordre de lecture (colonnes, titres, notes)."""
        base_dir = posixpath.dirname(member)
        css_texts: List[str] = []
        for tag in self._LINKED_CSS_RE.findall(raw_bytes[:20000]):
            if b"stylesheet" not in tag.lower():
                continue
            href_match = self._HREF_RE.search(tag)
            if not href_match:
                continue
            href = href_match.group(1).decode("utf-8", errors="replace").split("#", 1)[0]
            target = posixpath.normpath(posixpath.join(base_dir, urllib.parse.unquote(href)))
            if not is_safe_zip_member_path(target):
                continue
            css_member = names_map.get(target) or lower_map.get(target.lower())
            if not css_member:
                continue
            info = zf.getinfo(css_member)
            if info.file_size > 8 * 1024 * 1024:
                continue
            css_texts.append(zf.read(css_member).decode("utf-8", errors="replace"))
        if not css_texts:
            return ""
        try:
            return reading_order_text(raw_bytes, parse_layout_css(css_texts)) or ""
        except Exception:  # structure inattendue : repli sur l'extraction simple
            return ""

    def extract_page_list(self, epub_path: str | Path) -> List[Dict[str, str]]:
        """Retourne la pagination imprimée (EPUB 3 page-list ou EPUB 2 NCX pageList) si présente."""
        from .metadata_extractor import extract_metadata_from_opf

        path = Path(epub_path)
        if not path.exists():
            return []
        try:
            with zipfile.ZipFile(path, "r") as zf:
                meta, _, _ = extract_metadata_from_opf(zf, path.stem)
                return [{"label": p.label, "href": p.href} for p in meta.page_list]
        except Exception:
            return []

    def _resolve_relative(
        self,
        base_dir: str,
        raw_href: str,
        names_map: Dict[str, str],
        lower_map: Dict[str, str],
    ) -> Optional[str]:
        clean = urllib.parse.unquote(raw_href.split("#", 1)[0]).strip()
        if not clean:
            return None
        joined = posixpath.normpath(posixpath.join(base_dir, clean)) if base_dir else posixpath.normpath(clean)
        joined = joined.lstrip("./")
        if joined in names_map:
            return names_map[joined]
        return lower_map.get(joined.lower())

    def _highlight_term_in_html(self, body_html: str, query: str) -> str:
        """Applique une surbrillance sur les nœuds texte visibles uniquement (ignore <style>/<script>/<title>/balises).

        Insensible aux accents et à la casse, aligné sur la tokenisation FTS5 `unicode61 remove_diacritics 2` :
        voir `highlight_query_in_html`.
        """
        return highlight_query_in_html(body_html, query)
