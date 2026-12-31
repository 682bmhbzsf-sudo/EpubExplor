"""Tests de l'anomalie P2 n°1 : surlignage du lecteur insensible aux accents (cohérent avec FTS5).

Tous les tests utilisent des chaînes HTML en mémoire ou des EPUB fictifs générés dans un dossier
temporaire, et une base SQLite temporaire : aucune donnée personnelle n'est lue ni modifiée.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
import tempfile
import time
import unittest
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

from epub_explorer.database import DatabaseManager
from epub_explorer.indexer import LibraryIndexer
from epub_explorer.models import SearchQuery
from epub_explorer.reader_service import EpubReaderService, extract_highlight_phrases, highlight_query_in_html
from epub_explorer.search_engine import SearchEngine
from sample_epubs_generator import build_epub_file

_MARK_RE = re.compile(r"<mark>(.*?)</mark>", re.DOTALL)


def _marked(html: str) -> list[str]:
    return _MARK_RE.findall(html)


def _unmark(html: str) -> str:
    return html.replace("<mark>", "").replace("</mark>", "")


class _TagCollector(HTMLParser):
    """Collecte (balise, attributs) pour vérifier que la structure source est intacte."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.tags: list[tuple[str, tuple]] = []

    def handle_starttag(self, tag, attrs):
        if tag != "mark":
            self.tags.append(("start", tag, tuple(attrs)))

    def handle_startendtag(self, tag, attrs):
        self.tags.append(("startend", tag, tuple(attrs)))

    def handle_endtag(self, tag):
        if tag != "mark":
            self.tags.append(("end", tag, ()))


def _structure(html: str) -> list:
    collector = _TagCollector()
    collector.feed(html)
    collector.close()
    return collector.tags


class TestAccentInsensitiveHighlight(unittest.TestCase):
    svc = EpubReaderService()

    def hl(self, html: str, query: str) -> str:
        # Passe par la méthode historique du service pour couvrir le point d'entrée réellement utilisé.
        return self.svc._highlight_term_in_html(html, query)

    # 1. Recherche accentuée dans un texte accentué
    def test_accented_query_in_accented_text(self) -> None:
        out = self.hl("<p>La liberté guidant le peuple.</p>", "liberté")
        self.assertEqual(out, "<p>La <mark>liberté</mark> guidant le peuple.</p>")

    # 2. Recherche non accentuée dans un texte accentué
    def test_unaccented_query_in_accented_text(self) -> None:
        cases = [
            ("liberte", "<p>La liberté.</p>", "liberté"),
            ("ete", "<p>Un été chaud.</p>", "été"),
            ("deja", "<p>Il est déjà là.</p>", "déjà"),
            ("garcon", "<p>Le garçon court.</p>", "garçon"),
            ("LIBERTE", "<p>Liberté !</p>", "Liberté"),
        ]
        for query, html, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(_marked(self.hl(html, query)), [expected])

    # 3. Recherche accentuée dans un texte non accentué
    def test_accented_query_in_unaccented_text(self) -> None:
        cases = [
            ("été", "<p>Un ete chaud.</p>", "ete"),
            ("déjà", "<p>Deja vu.</p>", "Deja"),
            ("liberté", "<p>liberte</p>", "liberte"),
            ("garçon", "<p>un garcon</p>", "garcon"),
        ]
        for query, html, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(_marked(self.hl(html, query)), [expected])

    # 4. Plusieurs occurrences, variantes accentuées mélangées, entités HTML
    def test_multiple_occurrences_and_entities(self) -> None:
        html = "<p>Liberté, liberte, LIBERTÉ et libert&eacute; ou libert&#233; ou libert&#xE9;.</p>"
        out = self.hl(html, "liberte")
        self.assertEqual(
            _marked(out),
            ["Liberté", "liberte", "LIBERTÉ", "libert&eacute;", "libert&#233;", "libert&#xE9;"],
        )
        self.assertEqual(_unmark(out), html)

    # 5. Caractères Unicode combinés (NFD) dans le texte et dans la requête
    def test_combining_characters(self) -> None:
        nfd_text = unicodedata.normalize("NFD", "<p>Un été, déjà.</p>")
        self.assertNotEqual(nfd_text, unicodedata.normalize("NFC", nfd_text))
        out = self.hl(nfd_text, "ete")
        marked = _marked(out)
        self.assertEqual(len(marked), 1)
        # Le diacritique combinant final (U+0301) reste dans la marque, jamais isolé après </mark>
        self.assertEqual(marked[0], unicodedata.normalize("NFD", "été"))
        self.assertNotIn("</mark>\u0301", out)
        self.assertEqual(_unmark(out), nfd_text)
        # Requête NFD dans un texte NFC
        out2 = self.hl("<p>déjà</p>", unicodedata.normalize("NFD", "déjà"))
        self.assertEqual(_marked(out2), ["déjà"])

    # Ligatures : comportement documenté, aligné sur FTS5 unicode61 (œ n'est pas dépliée en « oe »)
    def test_ligature_behaviour_matches_fts5(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize = 'unicode61 remove_diacritics 2')")
        conn.executemany("INSERT INTO t VALUES (?)", [("cœur",), ("coeur",)])
        fts_hits = {
            q: sorted(r[0] for r in conn.execute("SELECT x FROM t WHERE t MATCH ?", (f'"{q}"',)))
            for q in ("coeur", "cœur")
        }
        conn.close()
        html = "<p>cœur et coeur</p>"
        for query in ("coeur", "cœur"):
            with self.subTest(query=query):
                self.assertEqual(_marked(self.hl(html, query)), fts_hits[query])
        self.assertEqual(_marked(self.hl(html, "Cœur")), ["cœur"])

    # 6. Recherche de plusieurs mots, expression exacte, booléens et exclusions
    def test_multiple_words_phrase_and_operators(self) -> None:
        html = "<p>Liberté, égalité, fraternité. La liberte de la presse.</p>"
        self.assertEqual(
            _marked(self.hl(html, "liberte egalite")),
            ["Liberté", "égalité", "liberte"],
        )
        # Expression exacte : seulement les jetons consécutifs
        self.assertEqual(_marked(self.hl(html, '"liberte de la presse"')), ["liberte de la presse"])
        # Booléen : opérateurs non surlignés, opérande de NOT ignorée
        self.assertEqual(_marked(self.hl("<p>Paris or Lyon et Nice</p>", "Paris OR Nice")), ["Paris", "Nice"])
        self.assertEqual(_marked(self.hl("<p>chat et chien</p>", "chat NOT chien")), ["chat"])
        # Exclusion -mot en mode par défaut
        self.assertEqual(_marked(self.hl("<p>chat et chien</p>", "chat -chien")), ["chat"])
        # Expression traversant une balise inline : chaque fragment est marqué sans casser <em>
        out = self.hl("<p>la liberté <em>de</em> la presse</p>", '"liberte de la presse"')
        self.assertEqual(out, "<p>la <mark>liberté </mark><em><mark>de</mark></em><mark> la presse</mark></p>")

    # 7. Limites de mots
    def test_word_boundaries(self) -> None:
        html = "<p>été, complètement, étés, préété, l’été, l'ete, Été-Hiver, ete2</p>"
        self.assertEqual(_marked(self.hl(html, "ete")), ["été", "été", "ete", "Été"])
        self.assertEqual(_marked(self.hl("<p>libertés et liberté</p>", "liberte")), ["liberté"])
        # Un mot coupé par une balise inline reste un seul mot
        out = self.hl("<p>lib<em>er</em>té et lib</p>", "liberte")
        self.assertEqual(out, "<p><mark>lib</mark><em><mark>er</mark></em><mark>té</mark> et lib</p>")
        # Une balise bloc sépare les mots
        self.assertEqual(_marked(self.hl("<p>lib</p><p>erte</p>", "liberte")), [])

    # 8. Conservation du HTML original
    def test_original_html_preserved(self) -> None:
        html = (
            '<h1 id="t">L’été</h1>\n<p class="intro">Un <strong>été</strong> &amp; '
            '<a href="chap_02.xhtml#ete">voir l’été</a>.<br/>Fin&nbsp;d&apos;été.</p>'
            "<!-- été caché --><style>.ete { color: red } /* été */</style>"
            "<svg><text>été</text></svg><table><tr><td>été</td></tr></table>"
        )
        out = self.hl(html, "ete")
        self.assertEqual(_unmark(out), html)
        self.assertEqual(_structure(_unmark(out)), _structure(html))
        # h1, strong, lien, « d'été » et cellule de tableau ; jamais commentaire, style ni SVG
        self.assertEqual(_marked(out), ["été", "été", "été", "été", "été"])
        self.assertIn("<!-- été caché -->", out)
        self.assertIn("<style>.ete { color: red } /* été */</style>", out)
        self.assertIn("<svg><text>été</text></svg>", out)
        # Chaque <mark> est correctement fermé et imbriqué
        self.assertEqual(out.count("<mark>"), out.count("</mark>"))
        HTMLParser().feed(out)

    # 9. Aucun attribut HTML modifié
    def test_attributes_untouched(self) -> None:
        html = (
            '<p title="liberté" data-x="liberte" class="liberte">'
            '<img alt="liberté" src="data:image/png;base64,bGliZXJ0ZQ=="/>'
            '<a href="liberte.xhtml" title="Liberté">Liberté</a></p>'
        )
        out = self.hl(html, "liberte")
        self.assertEqual(_marked(out), ["Liberté"])
        self.assertEqual(_structure(out), _structure(html))
        self.assertIn('title="liberté" data-x="liberte" class="liberte"', out)
        self.assertIn('alt="liberté"', out)
        self.assertIn('href="liberte.xhtml" title="Liberté"', out)

    # 10. Aucune injection HTML depuis le terme recherché
    def test_no_html_injection_from_query(self) -> None:
        html = "<p>La liberté &lt;b&gt;gras&lt;/b&gt; script alert</p>"
        hostile_queries = [
            "<script>alert(1)</script>",
            '"><img src=x onerror=alert(1)>',
            "liberte <img src=x onerror=alert(1)>",
            "</mark><script>alert(1)</script>",
            "&lt;b&gt;",
            '"',
            "",
            "   ",
        ]
        for query in hostile_queries:
            with self.subTest(query=query):
                out = self.hl(html, query)
                self.assertEqual(_unmark(out), html)
                self.assertNotIn("<script", out)
                self.assertNotIn("<img", out)
                self.assertNotIn("onerror", out)
        self.assertEqual(_marked(self.hl(html, "liberte <img src=x>")), ["liberté"])

    def test_extract_phrases_matches_fts_terms(self) -> None:
        self.assertEqual(extract_highlight_phrases("Liberté égalité"), [["liberte"], ["egalite"]])
        self.assertEqual(extract_highlight_phrases('"l’été dernier"'), [["l", "ete", "dernier"]])
        self.assertEqual(extract_highlight_phrases("a"), [])
        self.assertEqual(extract_highlight_phrases('"non fermé'), [["non"], ["ferme"]])

    def test_large_chapter_performance(self) -> None:
        body = '<p class="x">La <em>liberté</em> d&eacute;j&agrave; vue, l’été dernier ; garçon.</p>\n' * 4000
        start = time.perf_counter()
        out = self.hl(body, "liberte ete")
        elapsed = time.perf_counter() - start
        self.assertEqual(out.count("<mark>"), 8000)
        self.assertEqual(_unmark(out), body)
        self.assertLess(elapsed, 5.0)


class TestAccentHighlightEndToEnd(unittest.TestCase):
    """Bout en bout sur EPUB fictifs et base temporaire : FTS5 trouve, le lecteur surligne."""

    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="epub_explorer_hl_test_"))
        self.lib_dir = self.tmp_dir / "Bibliothèque fictive"
        self.db = DatabaseManager(self.tmp_dir / "hl_test.db")
        self.epub = build_epub_file(
            self.lib_dir / "Essai fictif sur la liberté.epub",
            title="Essai fictif sur la liberté",
            authors=["Auteur Fictif"],
            language="fr",
            publisher="Éditions Imaginaires",
            publication_date="2024-01-01",
            isbn="9782000000995",
            chapters=[
                (
                    "Un été déjà lointain",
                    "<p>La liberté du garçon, cet été-là, était déjà complète.</p>"
                    "<p>Plus tard, la liberte revint sans accents.</p>",
                ),
                ("Second chapitre", "<p>Rien à signaler ici.</p>"),
            ],
        )
        LibraryIndexer(self.db).scan_and_index(self.lib_dir, volume_id="vol-hl")

    def tearDown(self) -> None:
        self.db.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_fts_and_reader_highlight_are_consistent(self) -> None:
        svc = EpubReaderService()
        engine = SearchEngine(self.db)
        for query, expected in [
            ("liberte", ["liberté", "liberte"]),
            ("liberté", ["liberté", "liberte"]),
            ("garcon", ["garçon"]),
            # « déjà » figure aussi dans le titre <h1> du chapitre
            ("deja", ["déjà", "déjà"]),
        ]:
            with self.subTest(query=query):
                response = engine.search(SearchQuery(raw_query=query, mode="all"))
                self.assertGreaterEqual(response.total_results, 1)
                hit = response.hits[0]
                chapter = next(
                    c for c in self.db.get_book_by_id(hit.book_id)["chapters"] if c["id"] == hit.chapter_id
                )
                rendered = svc.load_chapter_html(self.epub, chapter["source_href"], highlight_query=query)
                self.assertEqual(_marked(str(rendered["body_html"])), expected)
                plain = svc.load_chapter_html(self.epub, chapter["source_href"])
                self.assertEqual(_unmark(str(rendered["body_html"])), str(plain["body_html"]))

                raw, _mime, _meta = svc.read_archive_resource(self.epub, chapter["source_href"], highlight_query=query)
                self.assertEqual(_marked(raw.decode("utf-8")), expected)


if __name__ == "__main__":
    unittest.main()
