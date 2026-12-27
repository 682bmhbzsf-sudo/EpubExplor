"""Service indépendant de lecture EPUB sécurisée (images, CSS, chapitres sans JS ni réseau)."""

from __future__ import annotations

import base64
import mimetypes
import posixpath
import re
import urllib.parse
import zipfile
from pathlib import Path
from typing import Dict, Optional

from .epub_detector import is_safe_zip_member_path
from .text_processor import sanitize_epub_html_for_reader

_ATTR_URL_RE = re.compile(
    r'(\b(?:src|href|xlink:href)\s*=\s*)(["\'])([^"\']+)\2',
    re.IGNORECASE,
)


class EpubReaderService:
    """Charge des chapitres XHTML/HTML et embarque les ressources locales en toute sécurité."""

    def load_chapter_html(
        self,
        epub_path: str | Path,
        source_href: str,
        font_size: int = 17,
        line_height: float = 1.65,
        theme: str = "paper",
        highlight_query: str = "",
    ) -> Dict[str, object]:
        path = Path(epub_path)
        if not path.exists():
            raise FileNotFoundError(f"Fichier EPUB inaccessible : {path}")
        if not is_safe_zip_member_path(source_href):
            raise ValueError("Chemin de chapitre refusé pour des raisons de sécurité.")

        with zipfile.ZipFile(path, "r") as zf:
            names_map = {n: n for n in zf.namelist()}
            lower_map = {n.lower(): n for n in zf.namelist()}
            member = names_map.get(source_href) or lower_map.get(source_href.lower())
            if not member:
                raise FileNotFoundError(f"Chapitre introuvable dans l'archive : {source_href}")

            raw = zf.read(member).decode("utf-8", errors="replace")
            sanitized = sanitize_epub_html_for_reader(raw)
            base_dir = posixpath.dirname(member)

            # Intégrer les feuilles CSS locales en <style> sécurisés
            inline_css: list[str] = []
            for m in re.finditer(
                r'<link[^>]+rel\s*=\s*["\']stylesheet["\'][^>]+href\s*=\s*["\']([^"\']+)["\'][^>]*/?>',
                sanitized,
                re.IGNORECASE,
            ):
                href = m.group(1)
                resolved_css = self._resolve_relative(base_dir, href, names_map, lower_map)
                if resolved_css and is_safe_zip_member_path(resolved_css):
                    try:
                        css_text = zf.read(resolved_css).decode("utf-8", errors="replace")
                        # Neutraliser les imports réseau externes dans le CSS
                        css_text = re.sub(r"@import\s+[^;]+;", "", css_text, flags=re.IGNORECASE)
                        css_text = re.sub(r"url\(\s*['\"]?https?://[^)]+\)", "none", css_text, flags=re.IGNORECASE)
                        inline_css.append(css_text)
                    except Exception:
                        pass

            # Supprimer les <link rel=stylesheet> désormais inlinés
            sanitized = re.sub(
                r'<link[^>]+rel\s*=\s*["\']stylesheet["\'][^>]*/?>',
                "",
                sanitized,
                flags=re.IGNORECASE,
            )

            # Extraire le contenu de <body> si présent
            body_match = re.search(r"<body[^>]*>(.*)</body>", sanitized, re.IGNORECASE | re.DOTALL)
            body_html = body_match.group(1) if body_match else sanitized

            # Embarquer les images locales en data URI et neutraliser toute ressource externe
            def replace_url(match: re.Match[str]) -> str:
                prefix, quote, url = match.group(1), match.group(2), match.group(3)
                stripped = url.strip()
                if stripped.startswith("#"):
                    return match.group(0)
                if stripped.lower().startswith(("http://", "https://", "//", "file://", "ftp://")):
                    # Bloquer tout accès réseau ou fichier local arbitraire
                    return f'{prefix}{quote}#{quote}'
                if stripped.lower().startswith("data:image/"):
                    return match.group(0)
                if prefix.lower().startswith("src"):
                    resolved = self._resolve_relative(base_dir, stripped, names_map, lower_map)
                    if resolved and is_safe_zip_member_path(resolved):
                        mime, _ = mimetypes.guess_type(resolved)
                        if mime and mime.startswith("image/"):
                            try:
                                img_bytes = zf.read(resolved)
                                if len(img_bytes) <= 5 * 1024 * 1024:
                                    b64 = base64.b64encode(img_bytes).decode("ascii")
                                    return f'{prefix}{quote}data:{mime};base64,{b64}{quote}'
                            except Exception:
                                pass
                return f'{prefix}{quote}#{quote}'

            body_html = _ATTR_URL_RE.sub(replace_url, body_html)

            # Surligner éventuellement le terme recherché dans le texte visible
            if highlight_query and highlight_query.strip():
                body_html = self._highlight_term_in_html(body_html, highlight_query.strip())

            bg, fg, muted, mark_bg = {
                "sepia": ("#F5EFE4", "#2F261D", "#6F6252", "#F1D48A"),
                "dark": ("#15181C", "#E6E4DF", "#9CA3AF", "#6B5416"),
            }.get(theme, ("#FCFBFA", "#1F2328", "#5E6570", "#FDE68A"))

            reader_css = f"""
            html, body {{
                background: {bg};
                color: {fg};
                font-family: "Source Serif 4", Georgia, "Liberation Serif", serif;
                font-size: {int(font_size)}px;
                line-height: {float(line_height):.2f};
                margin: 0;
                padding: 2rem 2.5rem;
                max-width: 72ch;
                margin-left: auto;
                margin-right: auto;
                overflow-wrap: break-word;
            }}
            img, svg {{ max-width: 100%; height: auto; border-radius: 4px; }}
            h1, h2, h3 {{ line-height: 1.25; margin-top: 1.5em; margin-bottom: 0.6em; }}
            p {{ margin: 0 0 1em 0; text-align: left; }}
            blockquote {{ color: {muted}; margin: 1.25em 1.5em; font-style: italic; }}
            mark {{ background: {mark_bg}; color: inherit; padding: 0 2px; border-radius: 2px; }}
            a {{ color: inherit; text-decoration: underline; }}
            """

            combined_css = "\n".join(inline_css) + "\n" + reader_css
            document = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                "<meta http-equiv='Content-Security-Policy' "
                "content=\"default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:;\">"
                f"<style>{combined_css}</style></head><body>{body_html}</body></html>"
            )
            return {
                "html": document,
                "body_html": body_html,
                "css": "\n".join(inline_css),
                "source_href": member,
            }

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
        """Applique une surbrillance simple sur les nœuds texte uniquement (sans altérer les balises)."""
        term = query.strip('"').strip()
        if len(term) < 2:
            return body_html
        escaped_re = re.compile(re.escape(term), re.IGNORECASE)
        parts = re.split(r"(<[^>]+>)", body_html)
        for i in range(0, len(parts), 2):
            if parts[i]:
                parts[i] = escaped_re.sub(lambda m: f"<mark>{m.group(0)}</mark>", parts[i])
        return "".join(parts)
