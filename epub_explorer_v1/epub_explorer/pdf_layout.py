"""Ordre de lecture des pages EPUB converties depuis un PDF (pdf2htmlEX).

Ces pages placent chaque ligne visuelle dans un `<div class="t …">` positionné en absolu :
les classes `x…` / `y…` renvoient à `left` / `bottom` dans la feuille de style, `fs…` à la
taille de police et `m…` à une matrice de transformation (échelle, rotation). L'ordre du
document suit le flux interne du PDF : étiquettes de carte, lettres isolées et titres s'y
mêlent au texte courant, et les colonnes ne sont pas toujours dans l'ordre.

`reading_order_text` reconstruit un texte lisible à voix haute :
1. le texte courant et les titres, colonne par colonne, de haut en bas, les lignes qui
   traversent les colonnes (titres, légendes de figure) servant de séparateurs ;
2. puis les blocs en petits caractères rédigés (notes, légendes longues) ;
les lignes tournées, les lettres isolées et les courtes étiquettes de carte sont ignorées.
Le texte obtenu ne sert qu'à la lecture audio : l'affichage du livre n'est pas modifié.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Dict, Iterable, List, Optional, Tuple

_RULE_RE = re.compile(r"\.([a-z]{1,2}[0-9a-f]+)\{([^}]*)\}")
_PX_RE = {
    "left": re.compile(r"(?:^|;)\s*left:\s*(-?[\d.]+)px"),
    "bottom": re.compile(r"(?:^|;)\s*bottom:\s*(-?[\d.]+)px"),
    "font-size": re.compile(r"(?:^|;)\s*font-size:\s*([\d.]+)px"),
}
_MATRIX_RE = re.compile(r"(?:^|;)\s*transform:\s*matrix\(([^)]*)\)")
_CLASS_PREFIX_RE = {
    "x": re.compile(r"^x[0-9a-f]+$"),
    "y": re.compile(r"^y[0-9a-f]+$"),
    "fs": re.compile(r"^fs[0-9a-f]+$"),
    "m": re.compile(r"^m[0-9a-f]+$"),
}
_TERMINAL_RE = re.compile(r"[.!?…:][\s\"'»”)\]]*$")


def is_pdf2htmlex_page(raw: bytes) -> bool:
    return b'id="page-container"' in raw and b'class="t ' in raw


def parse_layout_css(css_texts: Iterable[str]) -> Dict[str, str]:
    """Règles `.classe{…}` des feuilles pdf2htmlEX (première définition retenue : écran avant impression)."""
    rules: Dict[str, str] = {}
    for css in css_texts:
        for name, body in _RULE_RE.findall(css):
            rules.setdefault(name, body)
    return rules


@dataclass
class _Line:
    order: int
    text: str
    x: float
    y: float  # distance au bas de la page : plus grand = plus haut
    size: float  # taille de police effective (échelle de la matrice incluse)
    rotated: bool

    @property
    def est_right(self) -> float:
        # Largeur estimée (aucune largeur n'est fournie par pdf2htmlEX pour les lignes)
        return self.x + len(self.text) * self.size * 0.42


class _LineParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._depth = 0  # profondeur dans la ligne en cours (0 : hors ligne)
        self._classes: List[str] = []
        self._text: List[str] = []
        self.raw_lines: List[Tuple[List[str], str]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if self._depth:
            self._depth += 1
            return
        classes = (dict(attrs).get("class") or "").split()
        if tag == "div" and "t" in classes:
            self._depth = 1
            self._classes = classes
            self._text = []

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        pass  # <span class="_ _0"/> : espacement typographique, sans texte

    def handle_endtag(self, tag: str) -> None:
        if not self._depth:
            return
        self._depth -= 1
        if self._depth == 0:
            self.raw_lines.append((self._classes, "".join(self._text)))

    def handle_data(self, data: str) -> None:
        if self._depth:
            self._text.append(data)


def _extract_lines(raw: bytes, rules: Dict[str, str]) -> List[_Line]:
    parser = _LineParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    parser.close()

    def prop(classes: List[str], prefix: str, name: str) -> Optional[float]:
        for cls in classes:
            if _CLASS_PREFIX_RE[prefix].match(cls):
                m = _PX_RE[name].search(rules.get(cls, ""))
                if m:
                    return float(m.group(1))
        return None

    lines: List[_Line] = []
    for order, (classes, text) in enumerate(parser.raw_lines):
        x = prop(classes, "x", "left")
        y = prop(classes, "y", "bottom")
        size = prop(classes, "fs", "font-size")
        if x is None or y is None or size is None:
            continue
        a, b = 1.0, 0.0
        for cls in classes:
            if _CLASS_PREFIX_RE["m"].match(cls):
                m = _MATRIX_RE.search(rules.get(cls, ""))
                if m:
                    try:
                        values = [float(v) for v in m.group(1).split(",")]
                        a, b = values[0], values[1]
                    except (ValueError, IndexError):
                        pass
                break
        scale = math.hypot(a, b) or 1.0
        rotated = abs(b) > 1e-3 or a < 0
        lines.append(_Line(order, " ".join(text.split()), x, y, size * scale, rotated))
    return lines


def _body_size(lines: List[_Line]) -> Optional[float]:
    weights: Dict[float, int] = {}
    for line in lines:
        if len(line.text) >= 25 and not line.rotated:
            key = round(line.size, 1)
            weights[key] = weights.get(key, 0) + len(line.text)
    return max(weights, key=weights.get) if weights else None


def _cluster_columns(lefts: List[float], tolerance: float = 24.0) -> List[float]:
    """Bords gauches des colonnes : regroupement 1D des positions des lignes de texte courant."""
    groups: List[List[float]] = []
    for x in sorted(lefts):
        if groups and x - groups[-1][-1] <= tolerance:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [min(g) for g in groups if len(g) >= 3]


def _build_rows(main: List[_Line], small: List[_Line], columns: Optional[List[float]] = None) -> List[_Line]:
    """
    Recolle les morceaux d'une même ligne visuelle, de gauche à droite : morceaux voisins de même
    hauteur, et exposants en petits caractères (« 40 » + « es » + « rugissants »).
    Deux lignes de colonnes différentes, à la même hauteur, restent séparées.
    """
    rows: List[List[_Line]] = []
    for line in sorted(main, key=lambda l: (-round(l.y), l.x)):
        row = rows[-1] if rows else None
        if row is not None:
            last = row[-1]
            starts_column = any(abs(line.x - left) < 6 and left > last.x + 6 for left in columns or [])
            if (
                not starts_column
                and abs(last.y - line.y) < 2.0
                and 0 <= line.x - last.x
                and line.x - last.est_right < 2 * line.size
            ):
                row.append(line)
                continue
        rows.append([line])
    for piece in small:
        for row in rows:
            head, tail = row[0], row[-1]
            if abs(piece.y - head.y) < head.size * 0.6 and head.x <= piece.x <= tail.est_right + head.size:
                row.append(piece)
                break
    merged: List[_Line] = []
    for row in rows:
        row.sort(key=lambda l: l.x)
        text = row[0].text
        for prev, piece in zip(row, row[1:]):
            superscript = piece.size < row[0].size * 0.95 and len(piece.text) <= 3
            glue = (
                superscript
                or piece.text[:1] in ",.;:)"
                or prev.text.endswith(("’", "'", "("))
            )
            text = (text + ("" if glue else " ") + piece.text).strip()
        head = row[0]
        merged.append(_Line(head.order, " ".join(text.split()), head.x, head.y, head.size, False))
    return merged


def _blocks(lines: List[_Line]) -> List[List[_Line]]:
    """Paragraphes visuels : lignes successives (déjà triées de haut en bas) à interligne régulier."""
    blocks: List[List[_Line]] = []
    for line in lines:
        prev = blocks[-1][-1] if blocks else None
        if (
            prev is not None
            and 0 < prev.y - line.y <= max(prev.size, line.size) * 1.9
            and abs(prev.size - line.size) <= prev.size * 0.1
        ):
            blocks[-1].append(line)
        else:
            blocks.append([line])
    return blocks


def reading_order_text(raw: bytes, rules: Dict[str, str]) -> Optional[str]:
    """
    Texte de la page dans l'ordre de lecture (paragraphes séparés par une ligne vide),
    ou None si la page n'a pas la structure pdf2htmlEX attendue.
    """
    lines = [l for l in _extract_lines(raw, rules) if l.text]
    if not lines:
        return None
    body = _body_size(lines)
    if body is None:
        return None

    upright = [l for l in lines if not l.rotated]
    main = [l for l in upright if l.size >= body * 0.95]
    small = [l for l in upright if l.size < body * 0.95]
    small_used = {id(l) for l in small if len(l.text) <= 3}  # exposants candidats

    # Lettres isolées (cartes écrites lettre par lettre) : jamais lues
    main = [l for l in main if len(l.text.replace(" ", "")) > 2 or l.text[:1].isdigit()]
    columns = _cluster_columns([l.x for l in main if len(l.text) >= 20 and abs(l.size - body) < 0.6])
    rows = _build_rows(main, [l for l in small if id(l) in small_used], columns)
    if not columns:
        columns = [min(l.x for l in rows)] if rows else []

    def column_of(line: _Line) -> int:
        idx = 0
        for i, left in enumerate(columns):
            if line.x >= left - 12:
                idx = i
        return idx

    def keep(block: List[_Line]) -> bool:
        text = " ".join(l.text for l in block)
        if len(text) >= 60:
            return True  # paragraphe rédigé
        # Titre : plus grand que le texte courant et assez long pour ne pas être une étiquette
        return block[0].size >= body * 1.08 and len(text) >= 12

    # Découpage en bandes horizontales (XY-cut) : une bande s'arrête là où aucune ligne, dans
    # aucune colonne, n'occupe un espace vertical de plus de deux interlignes. Dans une bande,
    # on lit colonne par colonne ; les titres et légendes pleine largeur forment leur propre bande.
    bands: List[List[_Line]] = []
    for line in sorted(rows, key=lambda l: -l.y):
        if bands and bands[-1][-1].y - line.y <= body * 2.6:
            bands[-1].append(line)
        else:
            bands.append([line])

    paragraphs: List[str] = []
    for band in bands:
        for col in range(len(columns) or 1):
            col_lines = sorted((l for l in band if column_of(l) == col), key=lambda l: -l.y)
            for block in _blocks(col_lines):
                if keep(block):
                    paragraphs.extend(l.text for l in block)

    # Petits caractères : ne garder que les blocs rédigés (notes, légendes longues), en fin de page
    rest = [l for l in _build_rows([l for l in small if id(l) not in small_used], []) if len(l.text) > 2]
    rest.sort(key=lambda l: (round(l.x / 8), -l.y))
    small_blocks: List[List[_Line]] = []
    for line in rest:
        prev = small_blocks[-1][-1] if small_blocks else None
        if prev is not None and abs(prev.x - line.x) < 8 and 0 < prev.y - line.y <= prev.size * 1.9:
            small_blocks[-1].append(line)
        else:
            small_blocks.append([line])
    for block in sorted(small_blocks, key=lambda b: (-b[0].y, b[0].x)):
        text = " ".join(l.text for l in block)
        longest = max(len(l.text) for l in block)
        # Phrase rédigée (ponctuation finale) ou note à lignes longues ; les légendes de carte
        # (« Banquise permanente », « Calotte glaciaire et glacier ») sont ignorées
        if (len(text) >= 40 and _TERMINAL_RE.search(text)) or (len(text) >= 60 and longest >= 30):
            paragraphs.extend(l.text for l in block)

    return "\n\n".join(p for p in paragraphs if p) or None
