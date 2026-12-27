"""Générateur d'EPUB 2 et EPUB 3 de démonstration et de test (contenus originaux libres de droits)."""

from __future__ import annotations

import base64
import html
import zipfile
from pathlib import Path
from typing import List, Tuple

# Petite illustration SVG originale (boussole éditoriale / montagne minimaliste)
def _make_svg_illustration(label: str, accent: str) -> bytes:
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 240">
  <rect width="640" height="240" fill="#F3F5F7"/>
  <rect x="24" y="24" width="592" height="192" fill="none" stroke="{accent}" stroke-width="2"/>
  <circle cx="120" cy="120" r="46" fill="none" stroke="{accent}" stroke-width="2.5"/>
  <line x1="120" y1="62" x2="120" y2="178" stroke="{accent}" stroke-width="1.5"/>
  <line x1="62" y1="120" x2="178" y2="120" stroke="{accent}" stroke-width="1.5"/>
  <polygon points="120,76 132,120 120,164 108,120" fill="{accent}" opacity="0.25"/>
  <text x="200" y="114" font-family="Georgia, serif" font-size="22" fill="#1E242B">{html.escape(label)}</text>
  <text x="200" y="144" font-family="sans-serif" font-size="13" fill="#5A6472">Illustration vectorielle locale — domaine public / générée pour test</text>
</svg>"""
    return svg.encode("utf-8")


def build_epub_file(
    dest_path: str | Path,
    *,
    title: str,
    authors: List[str],
    language: str,
    publisher: str,
    publication_date: str,
    isbn: str,
    chapters: List[Tuple[str, str]],  # (titre, html_body_paragraphs)
    epub_version: str = "3.0",
    accent_color: str = "#1F4E5F",
) -> Path:
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    css = f"""
    body {{ font-family: Georgia, serif; color: #1f2328; }}
    h1 {{ color: {accent_color}; border-bottom: 1px solid #d5dae0; padding-bottom: 0.3em; }}
    .illustration {{ margin: 1.5em 0; text-align: center; }}
    """

    with zipfile.ZipFile(dest, "w") as zf:
        # mimetype doit être non compressé en première entrée
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr(
            "META-INF/container.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>""",
        )
        zf.writestr("OEBPS/styles/main.css", css)
        zf.writestr("OEBPS/images/vignette.svg", _make_svg_illustration(title[:36], accent_color))

        manifest_items = [
            '<item id="css" href="styles/main.css" media-type="text/css"/>',
            '<item id="img1" href="images/vignette.svg" media-type="image/svg+xml"/>',
        ]
        spine_items = []
        nav_li = []
        ncx_points = []

        for idx, (ch_title, ch_body) in enumerate(chapters, start=1):
            fname = f"chap_{idx:02d}.xhtml"
            item_id = f"ch{idx}"
            manifest_items.append(
                f'<item id="{item_id}" href="{fname}" media-type="application/xhtml+xml"/>'
            )
            spine_items.append(f'<itemref idref="{item_id}"/>')
            nav_li.append(f'<li><a href="{fname}">{html.escape(ch_title)}</a></li>')
            ncx_points.append(
                f"""<navPoint id="np{idx}" playOrder="{idx}">
      <navLabel><text>{html.escape(ch_title)}</text></navLabel>
      <content src="{fname}"/>
    </navPoint>"""
            )
            fig = (
                '<p class="illustration"><img src="images/vignette.svg" alt="Illustration du chapitre"/></p>'
                if idx == 1
                else ""
            )
            xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{html.escape(language)}">
<head>
  <title>{html.escape(ch_title)}</title>
  <link rel="stylesheet" type="text/css" href="styles/main.css"/>
</head>
<body>
  <h1>{html.escape(ch_title)}</h1>
  {fig}
  {ch_body}
</body>
</html>"""
            zf.writestr(f"OEBPS/{fname}", xhtml)

        manifest_items.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
        if epub_version.startswith("3"):
            manifest_items.append(
                '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            )
            zf.writestr(
                "OEBPS/nav.xhtml",
                f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>Table des matières</title></head>
<body>
  <nav epub:type="toc" id="toc">
    <h1>Table des matières</h1>
    <ol>
      {"".join(nav_li)}
    </ol>
  </nav>
</body>
</html>""",
            )

        zf.writestr(
            "OEBPS/toc.ncx",
            f"""<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head><meta name="dtb:uid" content="urn:isbn:{html.escape(isbn)}"/></head>
  <docTitle><text>{html.escape(title)}</text></docTitle>
  <navMap>
    {"".join(ncx_points)}
  </navMap>
</ncx>""",
        )

        creators_xml = "\n    ".join(f"<dc:creator>{html.escape(a)}</dc:creator>" for a in authors)
        opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="{html.escape(epub_version)}" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">urn:isbn:{html.escape(isbn)}</dc:identifier>
    <dc:title>{html.escape(title)}</dc:title>
    {creators_xml}
    <dc:publisher>{html.escape(publisher)}</dc:publisher>
    <dc:language>{html.escape(language)}</dc:language>
    <dc:date>{html.escape(publication_date)}</dc:date>
  </metadata>
  <manifest>
    {chr(10).join("    " + m for m in manifest_items)}
  </manifest>
  <spine toc="ncx">
    {chr(10).join("    " + s for s in spine_items)}
  </spine>
</package>"""
        zf.writestr("OEBPS/content.opf", opf)

    return dest


def generate_sample_library(target_dir: str | Path) -> List[Path]:
    """Crée une petite bibliothèque d'EPUB originaux en français et anglais pour tests et démo."""
    root = Path(target_dir)
    root.mkdir(parents=True, exist_ok=True)
    created: List[Path] = []

    created.append(
        build_epub_file(
            root / "Histoire" / "Carnets d'architecture méridionale.epub",
            title="Carnets d'architecture méridionale",
            authors=["Claire Delacroix"],
            language="fr",
            publisher="Éditions du Calcaire",
            publication_date="2023-05-14",
            isbn="9782000000018",
            epub_version="3.0",
            accent_color="#1F4E5F",
            chapters=[
                (
                    "La pierre sèche et la lumière",
                    """<p>Sur les plateaux calcaires de Provence, la lumière rasante révèle la patience des bâtisseurs anonymes. Chaque mur en pierre sèche épouse la pente sans mortier, filtrant le vent d'hiver et retenant la fraîcheur estivale.</p>
<p>L'architecture vernaculaire privilégie la sobriété géométrique : voûtes basses, linteaux épais et fenêtres étroites protègent la bibliothèque familiale des chaleurs de juillet.</p>
<p>Dans les archives communales, on retrouve des relevés d'une précision remarquable indiquant l'orientation solaire des cours intérieures et des citernes souterraines.</p>""",
                ),
                (
                    "Cours intérieures et acoustique",
                    """<p>Une cour ombragée par un platane fonctionne comme un régulateur thermique naturel. Le bruit feutré d'une fontaine atténue la rumeur des ruelles environnantes et invite à la lecture prolongée.</p>
<p>Les galeries à arcades créent une transition mesurée entre l'espace public et le silence intérieur des salles d'étude. Cette gradation spatiale reste une référence pour les médiathèques contemporaines.</p>""",
                ),
                (
                    "Conservation des matériaux anciens",
                    """<p>Restaurer un édifice ancien exige de comprendre la respiration des enduits à la chaux. Les peintures étanches emprisonnent l'humidité et accélèrent la dégradation des pierres tendres.</p>
<p>Les artisans privilégient désormais des relevés photogrammétriques locaux et une documentation ouverte, afin de transmettre ces savoir-faire aux générations futures.</p>""",
                ),
            ],
        )
    )

    created.append(
        build_epub_file(
            root / "Sciences" / "Mémoire des océans et courants.EPUB",
            title="Mémoire des océans et courants",
            authors=["Henri Moreau", "Nadia Benali"],
            language="fr",
            publisher="Presses Maritimes",
            publication_date="2024-02-09",
            isbn="9782000000025",
            epub_version="3.0",
            accent_color="#2B5B78",
            chapters=[
                (
                    "Circulations profondes",
                    """<p>Les grands courants thermohalins agissent comme une mémoire lente du climat terrestre. L'eau dense et froide plonge dans l'Atlantique Nord avant de parcourir les abysses pendant plusieurs siècles.</p>
<p>La salinité et la température déterminent la stabilité de ces strates océaniques. Les bouées dérivantes transmettent des séries de mesures permettant de cartographier les variations régionales.</p>""",
                ),
                (
                    "Cartographie des fonds marins",
                    """<p>Des reliefs montagneux immenses demeurent enfouis sous les plaines abyssales. Les expéditions bathymétriques dévoilent des dorsales actives, des fosses profondes et des écosystèmes indépendants de la lumière solaire.</p>
<p>Chaque campagne produit des archives numériques volumineuses qui doivent être indexées localement pour garantir leur pérennité scientifique.</p>""",
                ),
                (
                    "Littoraux et archives portuaires",
                    """<p>Les journaux de bord conservés dans les ports atlantiques complètent utilement les instruments modernes. On y lit l'évolution des tempêtes, la dérive des glaces et les habitudes de navigation côtière.</p>
<p>Croiser ces récits historiques avec la modélisation océanique offre une lecture plus fine de la vulnérabilité des estuaires.</p>""",
                ),
            ],
        )
    )

    created.append(
        build_epub_file(
            root / "Informatique" / "Systèmes locaux et bases durables.epub",
            title="Systèmes locaux et bases durables",
            authors=["Laurent Girard"],
            language="fr",
            publisher="Atelier Libre",
            publication_date="2025-01-20",
            isbn="9782000000032",
            epub_version="2.0",
            accent_color="#3A4F41",
            chapters=[
                (
                    "Souveraineté des données locales",
                    """<p>Conserver ses textes et sa bibliothèque sur un disque local garantit un accès immédiat, indépendamment des réseaux ou des abonnements distants. Le format de fichier unique facilite l'archivage et la sauvegarde chiffrée.</p>
<p>SQLite illustre cette approche : un moteur relationnel transactionnel, fiable et auto-portant, parfaitement adapté aux applications de bureau sous Debian.</p>""",
                ),
                (
                    "Recherche plein texte avec FTS5",
                    """<p>L'index inversé FTS5 découpe les textes en lexèmes et permet d'exécuter des requêtes booléennes (AND, OR, NOT) ainsi que des recherches d'expression exacte en quelques millisecondes.</p>
<p>Grâce au tokenizer unicode61 avec suppression des diacritiques, une recherche sans accent retrouve immédiatement les mots accentués comme bibliothèque, mémoire ou architecture.</p>""",
                ),
                (
                    "Sauvegardes et intégrité",
                    """<p>Une stratégie d'archivage sérieuse repose sur l'empreinte SHA-256 pour repérer les doublons et les fichiers modifiés, ainsi que sur la commande PRAGMA integrity_check pour contrôler régulièrement la base.</p>
<p>Les sauvegardes en ligne préservent la cohérence des transactions même lorsque l'application est ouverte en mode WAL.</p>""",
                ),
            ],
        )
    )

    created.append(
        build_epub_file(
            root / "Essays" / "Notes on Alpine Typography.epub",
            title="Notes on Alpine Typography",
            authors=["Thomas Weber"],
            language="en",
            publisher="North Ridge Press",
            publication_date="2022-11-03",
            isbn="9782000000049",
            epub_version="3.0",
            accent_color="#5B4636",
            chapters=[
                (
                    "Reading Distance and Proportion",
                    """<p>Good book typography disappears behind the rhythm of thought. Generous margins, balanced line lengths between sixty and seventy-two characters, and calm contrast allow long reading sessions without fatigue.</p>
<p>In mountain shelters where natural light shifts quickly from bright snow glare to dusk, serif typefaces with sturdy serifs preserve legibility remarkably well.</p>""",
                ),
                (
                    "Digital Preservation of Print Craft",
                    """<p>Electronic books inherit centuries of editorial discipline. Respecting the reading order defined by the spine, preserving semantic headings, and protecting the reader from untrusted scripts remain foundational principles of calm software design.</p>""",
                ),
            ],
        )
    )

    return created


if __name__ == "__main__":
    import sys

    out = sys.argv[1] if len(sys.argv) > 1 else "./sample_library"
    paths = generate_sample_library(out)
    print(f"Généré {len(paths)} EPUB dans {out}")
