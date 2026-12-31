"""Extraction des métadonnées bibliographiques EPUB 2 et EPUB 3 et table des matières."""

from __future__ import annotations

import html as html_lib
import posixpath
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .epub_detector import is_safe_zip_member_path
from .models import BookMetadata, PageListEntry, TocEntry

try:
    from ebooklib import epub  # type: ignore

    HAS_EBOOKLIB = True
except ImportError:
    HAS_EBOOKLIB = False

_NS = {
    "container": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
    "ncx": "http://www.daisy.org/z3986/2005/ncx/",
    "xhtml": "http://www.w3.org/1999/xhtml",
    "epub": "http://www.idpf.org/2007/ops",
}

_ISBN_CLEAN_RE = re.compile(r"[^0-9Xx]")


def _normalize_href(base_dir: str, href: str) -> str:
    unquoted = urllib.parse.unquote(href.split("#", 1)[0]).strip()
    if not unquoted:
        return ""
    if base_dir:
        joined = posixpath.join(base_dir, unquoted)
    else:
        joined = unquoted
    return posixpath.normpath(joined).lstrip("./")


def _clean_description(raw: str, max_len: int = 2000) -> str:
    if not raw:
        return ""
    unescaped = html_lib.unescape(raw)
    no_tags = re.sub(r"<[^>]+>", " ", unescaped)
    normalized = re.sub(r"\s+", " ", no_tags).strip()
    return normalized[:max_len]


def _normalize_href_with_fragment(base_dir: str, href: str) -> str:
    base_part, sep, frag = href.partition("#")
    norm_base = _normalize_href(base_dir, base_part)
    if not norm_base:
        return ""
    frag_clean = urllib.parse.unquote(frag).strip() if sep else ""
    return f"{norm_base}#{frag_clean}" if frag_clean else norm_base


def _extract_isbn(identifiers: List[str]) -> str:
    for raw in identifiers:
        if not raw:
            continue
        low = raw.lower()
        if "isbn" in low:
            candidate = _ISBN_CLEAN_RE.sub("", raw.split(":")[-1])
            if len(candidate) in (10, 13):
                return candidate.upper()
    for raw in identifiers:
        candidate = _ISBN_CLEAN_RE.sub("", raw)
        if len(candidate) == 13 and candidate.startswith(("978", "979")):
            return candidate
        if len(candidate) == 10:
            return candidate.upper()
    return ""


def _read_opf_info(zf: zipfile.ZipFile) -> Tuple[str, str, ET.Element]:
    """Localise et parse le fichier OPF référencé par META-INF/container.xml."""
    container_bytes = zf.read("META-INF/container.xml")
    container_root = ET.fromstring(container_bytes)
    rootfile = container_root.find(".//container:rootfile", _NS)
    if rootfile is None:
        # Fallback sans namespace
        for elem in container_root.iter():
            if elem.tag.endswith("rootfile"):
                rootfile = elem
                break
    if rootfile is None:
        raise ValueError("Élément rootfile absent de META-INF/container.xml")

    opf_path = rootfile.attrib.get("full-path", "").strip()
    if not opf_path or not is_safe_zip_member_path(opf_path):
        raise ValueError(f"Chemin OPF invalide : {opf_path!r}")
    if opf_path not in zf.namelist():
        raise ValueError(f"Fichier OPF introuvable dans l'archive : {opf_path}")

    opf_bytes = zf.read(opf_path)
    opf_root = ET.fromstring(opf_bytes)
    opf_dir = posixpath.dirname(opf_path)
    return opf_path, opf_dir, opf_root


def _parse_ncx_toc(zf: zipfile.ZipFile, ncx_path: str) -> List[TocEntry]:
    entries: List[TocEntry] = []
    if not ncx_path or ncx_path not in zf.namelist():
        return entries
    ncx_dir = posixpath.dirname(ncx_path)
    try:
        root = ET.fromstring(zf.read(ncx_path))
    except Exception:
        return entries

    def walk(parent: ET.Element, level: int) -> None:
        for child in parent:
            if not child.tag.endswith("navPoint"):
                continue
            label_text = ""
            content_src = ""
            for sub in child:
                if sub.tag.endswith("navLabel"):
                    for t in sub.iter():
                        if t.tag.endswith("text") and t.text:
                            label_text = t.text.strip()
                            break
                elif sub.tag.endswith("content"):
                    content_src = sub.attrib.get("src", "").strip()
            if label_text and content_src:
                entries.append(
                    TocEntry(
                        title=label_text,
                        href=_normalize_href(ncx_dir, content_src),
                        level=level,
                    )
                )
            walk(child, level + 1)

    nav_map = None
    for elem in root.iter():
        if elem.tag.endswith("navMap"):
            nav_map = elem
            break
    if nav_map is not None:
        walk(nav_map, 0)
    return entries


def _parse_nav_xhtml_toc(zf: zipfile.ZipFile, nav_path: str) -> List[TocEntry]:
    entries: List[TocEntry] = []
    if not nav_path or nav_path not in zf.namelist():
        return entries
    nav_dir = posixpath.dirname(nav_path)
    try:
        raw = zf.read(nav_path).decode("utf-8", errors="replace")
    except Exception:
        return entries

    # Essayer XML strict puis regex légère si XHTML imparfait
    try:
        root = ET.fromstring(raw)
        nav_node = None
        for elem in root.iter():
            if elem.tag.endswith("nav"):
                epub_type = (
                    elem.attrib.get("{http://www.idpf.org/2007/ops}type")
                    or elem.attrib.get("epub:type")
                    or ""
                )
                if "toc" in epub_type.split() or nav_node is None:
                    nav_node = elem
                    if "toc" in epub_type.split():
                        break
        if nav_node is not None:
            def walk_list(node: ET.Element, level: int) -> None:
                for child in node:
                    if child.tag.endswith("li"):
                        link = None
                        nested_ol = None
                        for sub in child:
                            if sub.tag.endswith("a") and link is None:
                                link = sub
                            elif sub.tag.endswith(("ol", "ul")):
                                nested_ol = sub
                        if link is not None:
                            href = link.attrib.get("href", "").strip()
                            title = "".join(link.itertext()).strip()
                            if title and href:
                                entries.append(
                                    TocEntry(
                                        title=title,
                                        href=_normalize_href(nav_dir, href),
                                        level=level,
                                    )
                                )
                        if nested_ol is not None:
                            walk_list(nested_ol, level + 1)

            for ol in nav_node:
                if ol.tag.endswith(("ol", "ul")):
                    walk_list(ol, 0)
        return entries
    except ET.ParseError:
        for match in re.finditer(
            r'<a[^>]+href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            raw,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            href = match.group(1).strip()
            title = re.sub(r"<[^>]+>", "", match.group(2)).strip()
            if title and href:
                entries.append(TocEntry(title=title, href=_normalize_href(nav_dir, href), level=0))
        return entries


def _parse_ncx_page_list(zf: zipfile.ZipFile, ncx_path: str) -> List[PageListEntry]:
    pages: List[PageListEntry] = []
    if not ncx_path or ncx_path not in zf.namelist():
        return pages
    ncx_dir = posixpath.dirname(ncx_path)
    try:
        root = ET.fromstring(zf.read(ncx_path))
    except Exception:
        return pages
    page_list_node = None
    for elem in root.iter():
        if elem.tag.endswith("pageList"):
            page_list_node = elem
            break
    if page_list_node is None:
        return pages
    for target in page_list_node:
        if not target.tag.endswith("pageTarget"):
            continue
        label_text = ""
        src = ""
        for sub in target:
            if sub.tag.endswith("navLabel"):
                for t in sub.iter():
                    if t.tag.endswith("text") and t.text:
                        label_text = t.text.strip()
                        break
            elif sub.tag.endswith("content"):
                src = sub.attrib.get("src", "").strip()
        if not label_text:
            label_text = target.attrib.get("value", "").strip()
        if label_text and src:
            norm = _normalize_href_with_fragment(ncx_dir, src)
            if norm:
                pages.append(PageListEntry(label=label_text, href=norm))
    return pages


def _parse_nav_xhtml_page_list(zf: zipfile.ZipFile, nav_path: str) -> List[PageListEntry]:
    pages: List[PageListEntry] = []
    if not nav_path or nav_path not in zf.namelist():
        return pages
    nav_dir = posixpath.dirname(nav_path)
    try:
        raw = zf.read(nav_path).decode("utf-8", errors="replace")
        root = ET.fromstring(raw)
    except Exception:
        return pages
    page_nav = None
    for elem in root.iter():
        if elem.tag.endswith("nav"):
            epub_type = (
                elem.attrib.get("{http://www.idpf.org/2007/ops}type")
                or elem.attrib.get("epub:type")
                or ""
            )
            if "page-list" in epub_type.split():
                page_nav = elem
                break
    if page_nav is None:
        return pages
    for elem in page_nav.iter():
        if not elem.tag.endswith("a"):
            continue
        href = elem.attrib.get("href", "").strip()
        label = "".join(elem.itertext()).strip()
        if label and href:
            norm = _normalize_href_with_fragment(nav_dir, href)
            if norm:
                pages.append(PageListEntry(label=label, href=norm))
    return pages


def extract_metadata_from_opf(zf: zipfile.ZipFile, fallback_title: str) -> Tuple[BookMetadata, Dict[str, str], str]:
    """
    Extrait les métadonnées complètes, le manifest {id: href} et le dossier OPF.
    Fonctionne en EPUB 2 et EPUB 3 sans dépendance externe.
    """
    _, opf_dir, opf_root = _read_opf_info(zf)
    epub_version = opf_root.attrib.get("version", "").strip()

    titles: List[str] = []
    authors: List[str] = []
    publishers: List[str] = []
    languages: List[str] = []
    dates: List[str] = []
    identifiers: List[str] = []
    descriptions: List[str] = []

    metadata_el = None
    manifest_el = None
    spine_el = None
    for child in opf_root:
        tag = child.tag.split("}")[-1].lower()
        if tag == "metadata":
            metadata_el = child
        elif tag == "manifest":
            manifest_el = child
        elif tag == "spine":
            spine_el = child

    if metadata_el is not None:
        for el in metadata_el:
            tag = el.tag.split("}")[-1].lower()
            text = (el.text or "").strip()
            if not text:
                continue
            if tag == "title":
                titles.append(text)
            elif tag == "creator":
                authors.append(text)
            elif tag == "publisher":
                publishers.append(text)
            elif tag == "language":
                languages.append(text.lower())
            elif tag == "date":
                dates.append(text)
            elif tag == "identifier":
                identifiers.append(text)
            elif tag == "description":
                descriptions.append(text)

    manifest_map: Dict[str, str] = {}
    manifest_media: Dict[str, str] = {}
    nav_href = ""
    ncx_href = ""

    if manifest_el is not None:
        for item in manifest_el:
            if not item.tag.endswith("item"):
                continue
            item_id = item.attrib.get("id", "").strip()
            href = item.attrib.get("href", "").strip()
            media_type = item.attrib.get("media-type", "").strip().lower()
            props = item.attrib.get("properties", "").split()
            norm_href = _normalize_href(opf_dir, href)
            if item_id and norm_href:
                manifest_map[item_id] = norm_href
                manifest_media[item_id] = media_type
            if "nav" in props and norm_href:
                nav_href = norm_href
            if media_type == "application/x-dtbncx+xml" and norm_href:
                ncx_href = norm_href

    spine_hrefs: List[str] = []
    if spine_el is not None:
        toc_id = spine_el.attrib.get("toc", "").strip()
        if not ncx_href and toc_id and toc_id in manifest_map:
            ncx_href = manifest_map[toc_id]
        for itemref in spine_el:
            if not itemref.tag.endswith("itemref"):
                continue
            idref = itemref.attrib.get("idref", "").strip()
            if idref in manifest_map:
                mt = manifest_media.get(idref, "")
                if not mt or "html" in mt or "xml" in mt:
                    spine_hrefs.append(manifest_map[idref])

    # Fallback si spine vide : utiliser les documents HTML du manifest
    if not spine_hrefs:
        for item_id, href in manifest_map.items():
            mt = manifest_media.get(item_id, "")
            if mt in {"application/xhtml+xml", "text/html"} or href.lower().endswith((".xhtml", ".html", ".htm")):
                if href != nav_href:
                    spine_hrefs.append(href)

    toc: List[TocEntry] = []
    page_list: List[PageListEntry] = []
    if nav_href:
        toc = _parse_nav_xhtml_toc(zf, nav_href)
        page_list = _parse_nav_xhtml_page_list(zf, nav_href)
    if not toc and ncx_href:
        toc = _parse_ncx_toc(zf, ncx_href)
    if not page_list and ncx_href:
        page_list = _parse_ncx_page_list(zf, ncx_href)

    title = titles[0] if titles else fallback_title
    meta = BookMetadata(
        title=title.strip() or fallback_title,
        authors=", ".join(dict.fromkeys(authors)),
        publisher=", ".join(dict.fromkeys(publishers)),
        language=languages[0] if languages else "",
        publication_date=dates[0] if dates else "",
        isbn=_extract_isbn(identifiers),
        description=_clean_description(" ".join(descriptions)),
        toc=toc,
        page_list=page_list,
        spine_hrefs=spine_hrefs,
        epub_version=epub_version,
    )
    return meta, manifest_map, opf_dir


def _extract_with_ebooklib(file_path: Path) -> Optional[BookMetadata]:
    """Utilise EbookLib si installé sur Debian 13."""
    if not HAS_EBOOKLIB:
        return None
    try:
        book = epub.read_epub(str(file_path), options={"ignore_ncx": False})
    except Exception:
        return None

    def first_dc(name: str) -> List[str]:
        vals = book.get_metadata("DC", name) or []
        return [str(v[0]).strip() for v in vals if v and str(v[0]).strip()]

    titles = first_dc("title")
    authors = first_dc("creator")
    publishers = first_dc("publisher")
    languages = [v.lower() for v in first_dc("language")]
    dates = first_dc("date")
    identifiers = first_dc("identifier")

    toc_entries: List[TocEntry] = []

    def walk_toc(items: object, level: int = 0) -> None:
        if not isinstance(items, (list, tuple)):
            return
        for item in items:
            if isinstance(item, tuple) and len(item) == 2:
                section, children = item
                sec_title = getattr(section, "title", "") or ""
                sec_href = getattr(section, "href", "") or ""
                if sec_title:
                    toc_entries.append(TocEntry(title=sec_title, href=sec_href.split("#", 1)[0], level=level))
                walk_toc(children, level + 1)
            else:
                title = getattr(item, "title", "") or ""
                href = getattr(item, "href", "") or ""
                if title and href:
                    toc_entries.append(TocEntry(title=title, href=href.split("#", 1)[0], level=level))

    walk_toc(book.toc)

    spine_hrefs: List[str] = []
    for idref, _linear in book.spine:
        item = book.get_item_with_id(idref)
        if item is not None and item.get_name():
            spine_hrefs.append(item.get_name())

    descriptions = first_dc("description")
    return BookMetadata(
        title=titles[0] if titles else file_path.stem,
        authors=", ".join(dict.fromkeys(authors)),
        publisher=", ".join(dict.fromkeys(publishers)),
        language=languages[0] if languages else "",
        publication_date=dates[0] if dates else "",
        isbn=_extract_isbn(identifiers),
        description=_clean_description(" ".join(descriptions)),
        toc=toc_entries,
        spine_hrefs=spine_hrefs,
    )


def extract_metadata(file_path: str | Path) -> BookMetadata:
    """Point d'entrée unique : utilise OPF sécurisé complété par EbookLib si disponible."""
    path = Path(file_path)
    with zipfile.ZipFile(path, "r") as zf:
        meta, _, _ = extract_metadata_from_opf(zf, path.stem)
        if meta.title and meta.spine_hrefs:
            return meta
    eb_meta = _extract_with_ebooklib(path)
    if eb_meta is not None:
        return eb_meta
    return meta
