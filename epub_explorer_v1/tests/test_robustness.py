"""Tests 1.0.5 : polices obscurcies, export des favoris, requêtes NFD, filtres éditeur / année,
relocalisation d'un fichier déplacé. Données fictives dans un dossier temporaire uniquement."""

from __future__ import annotations

import csv
import io
import json
import shutil
import tempfile
import unicodedata
import unittest
import zipfile
from pathlib import Path

from epub_explorer.database import DatabaseManager
from epub_explorer.export import export_favorites
from epub_explorer.font_obfuscation import (
    IDPF_ALGORITHM,
    adobe_key,
    idpf_key,
    obfuscated_resources,
    read_member,
    xor_prefix,
)
from epub_explorer.indexer import LibraryIndexer
from epub_explorer.search_engine import compile_fts_query
from sample_epubs_generator import build_epub_file

FONT = bytes(range(256)) * 8  # 2048 octets « de police »


def _epub(dest: Path, **over) -> Path:
    args = dict(
        title="Livre témoin", authors=["Anne Test"], language="fr", publisher="Éditions Alpha",
        publication_date="2019-05-02", isbn="9780000000001",
        chapters=[("Premier", "<p>Un café au bord du lac, un été paisible.</p>")],
    )
    args.update(over)
    return build_epub_file(dest, **args)


def _add_obfuscated_font(epub: Path, identifier: str) -> None:
    obf = xor_prefix(FONT, idpf_key(identifier), 1040)
    enc = f"""<?xml version="1.0"?>
<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc="http://www.w3.org/2001/04/xmlenc#">
  <enc:EncryptedData><enc:EncryptionMethod Algorithm="{IDPF_ALGORITHM}"/>
    <enc:CipherData><enc:CipherReference URI="OEBPS/fonts/f.otf"/></enc:CipherData></enc:EncryptedData>
</encryption>"""
    with zipfile.ZipFile(epub, "a") as zf:
        zf.writestr("OEBPS/fonts/f.otf", obf)
        zf.writestr("META-INF/encryption.xml", enc)


class TestFontObfuscation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ee_font_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_idpf_font_is_restored(self) -> None:
        epub = _epub(self.tmp / "a.epub")
        _add_obfuscated_font(epub, "urn:isbn:9780000000001")
        with zipfile.ZipFile(epub) as zf:
            table = obfuscated_resources(zf)
            self.assertIn("OEBPS/fonts/f.otf", table)
            self.assertNotEqual(zf.read("OEBPS/fonts/f.otf"), FONT)
            self.assertEqual(read_member(zf, "OEBPS/fonts/f.otf"), FONT)
            # Les autres membres ne sont pas modifiés
            self.assertEqual(read_member(zf, "mimetype"), zf.read("mimetype"))

    def test_xor_is_symmetric_and_keys(self) -> None:
        key = idpf_key(" urn:uuid:1234 \n")
        self.assertEqual(key, idpf_key("urn:uuid:1234"))
        self.assertEqual(xor_prefix(xor_prefix(FONT, key, 1040), key, 1040), FONT)
        self.assertEqual(len(adobe_key("urn:uuid:12345678-1234-5678-1234-567812345678")), 16)
        self.assertIsNone(adobe_key("pas-un-uuid"))

    def test_no_encryption_xml(self) -> None:
        epub = _epub(self.tmp / "b.epub")
        with zipfile.ZipFile(epub) as zf:
            self.assertEqual(obfuscated_resources(zf), {})


class TestExportAndQuery(unittest.TestCase):
    ROWS = [
        {"book_title": "=SOMME(A1)", "book_authors": "A", "chapter_order": 2, "chapter_title": "Deux",
         "passage": "Ligne 1\nLigne 2", "created_at": "2027-01-01T10:00:00"},
        {"book_title": "Autre", "book_authors": "", "chapter_order": None, "chapter_title": "",
         "passage": "Seul", "created_at": ""},
    ]

    def test_markdown(self) -> None:
        md = export_favorites(self.ROWS, "md")
        self.assertIn("## =SOMME(A1) — A", md)
        self.assertIn("> Ligne 1\n> Ligne 2", md)
        self.assertIn("ajouté le 2027-01-01", md)

    def test_csv_neutralises_formulas(self) -> None:
        rows = list(csv.DictReader(io.StringIO(export_favorites(self.ROWS, "csv"))))
        self.assertEqual(rows[0]["book_title"], "'=SOMME(A1)")
        self.assertEqual(rows[0]["passage"], "Ligne 1\nLigne 2")

    def test_json(self) -> None:
        data = json.loads(export_favorites(self.ROWS, "json"))
        self.assertEqual(data["format"], "epub-explorer-favorites")
        self.assertEqual(len(data["favorites"]), 2)
        with self.assertRaises(ValueError):
            export_favorites(self.ROWS, "pdf")

    def test_nfd_query_not_fragmented(self) -> None:
        expr, terms = compile_fts_query(unicodedata.normalize("NFD", "café été"))
        self.assertEqual(expr, '"café" AND "été"')
        self.assertEqual(terms, ["café", "été"])


class TestLibraryFiltersAndRelink(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ee_lib_"))
        self.lib = self.tmp / "lib"
        self.lib.mkdir()
        _epub(self.lib / "a.epub")
        _epub(self.lib / "b.epub", title="Second", isbn="9780000000002", publisher="Beta",
              publication_date="2003")
        _epub(self.lib / "c.epub", title="Sans date", isbn="9780000000003", publisher="",
              publication_date="")
        self.db = DatabaseManager(self.tmp / "l.db")
        LibraryIndexer(self.db).scan_and_index(self.lib, volume_id="vol")

    def tearDown(self) -> None:
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _titles(self, **kw) -> set:
        return {b["title"] for b in self.db.list_books_paginated(page=1, page_size=50, **kw)["books"]}

    def test_publisher_and_year_filters(self) -> None:
        self.assertEqual(self.db.list_publishers(), ["Beta", "Éditions Alpha"])
        self.assertEqual(self.db.list_publication_years(), [2019, 2003])
        self.assertEqual(self._titles(publisher_filter="Beta"), {"Second"})
        self.assertEqual(self._titles(year_from=2010, year_to=2019), {"Livre témoin"})
        self.assertEqual(self._titles(year_from=2000, year_to=2009), {"Second"})
        self.assertEqual(len(self._titles()), 3)

    def test_missing_file_relinked_by_hash(self) -> None:
        from epub_explorer.ui.missing_files_dialog import relink_book_file

        moved_dir = self.tmp / "ailleurs"
        moved_dir.mkdir()
        moved = moved_dir / "a-renomme.epub"
        shutil.move(self.lib / "a.epub", moved)
        LibraryIndexer(self.db).scan_and_index(self.lib, volume_id="vol")
        missing = self.db.list_missing_books()
        self.assertEqual([m["title"] for m in missing], ["Livre témoin"])
        # Un autre livre est refusé (empreinte différente)
        self.assertIsNotNone(relink_book_file(self.db, missing[0], str(self.lib / "b.epub")))
        self.assertIsNone(relink_book_file(self.db, missing[0], str(moved)))
        self.assertEqual(self.db.list_missing_books(), [])
        book = self.db.get_book_by_id(int(missing[0]["id"]))
        self.assertEqual([l["file_path"] for l in book["locations"]], [str(moved)])


if __name__ == "__main__":
    unittest.main()
