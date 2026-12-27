"""Suite de tests automatisés unittest pour EPUB Explorer V1."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from epub_explorer.chapter_extractor import extract_epub_book
from epub_explorer.database import DatabaseManager
from epub_explorer.epub_detector import is_epub_extension, validate_epub_archive
from epub_explorer.folder_crawler import FolderCrawler
from epub_explorer.indexer import LibraryIndexer
from epub_explorer.metadata_extractor import extract_metadata
from epub_explorer.models import SearchQuery
from epub_explorer.reader_service import EpubReaderService
from epub_explorer.search_engine import SearchEngine, compile_fts_query
from epub_explorer.semantic_search import DisabledSemanticSearchBackend, SemanticSearchUnavailableError
from epub_explorer.volume_scanner import VolumeScanner
from sample_epubs_generator import build_epub_file, generate_sample_library


class TestEpubExplorer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="epub_explorer_test_"))
        self.lib_dir = self.tmp_dir / "Bibliothèque été"
        self.db_path = self.tmp_dir / "test_library.db"
        self.db = DatabaseManager(self.db_path)
        self.samples = generate_sample_library(self.lib_dir)

    def tearDown(self) -> None:
        self.db.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # 1 & 2. Détection EPUB et chemins avec espaces et accents
    def test_detection_and_accented_paths(self) -> None:
        self.assertTrue(is_epub_extension("livre.epub"))
        self.assertTrue(is_epub_extension("LIVRE.EPUB"))
        self.assertFalse(is_epub_extension("notes.pdf"))

        crawler = FolderCrawler()
        discovered = crawler.crawl(self.lib_dir, volume_id="vol-test")
        self.assertEqual(len(discovered), 4)
        paths = [d.path for d in discovered]
        self.assertTrue(any("Carnets d'architecture méridionale.epub" in p for p in paths))
        self.assertTrue(any("Mémoire des océans et courants.EPUB" in p for p in paths))

    # 3, 4 & 5. Métadonnées, chapitres et ordre de lecture du spine
    def test_metadata_chapters_and_spine_order(self) -> None:
        target = self.lib_dir / "Histoire" / "Carnets d'architecture méridionale.epub"
        meta = extract_metadata(target)
        self.assertEqual(meta.title, "Carnets d'architecture méridionale")
        self.assertEqual(meta.authors, "Claire Delacroix")
        self.assertEqual(meta.publisher, "Éditions du Calcaire")
        self.assertEqual(meta.language, "fr")
        self.assertEqual(meta.publication_date, "2023-05-14")
        self.assertEqual(meta.isbn, "9782000000018")
        self.assertEqual(len(meta.toc), 3)

        extracted = extract_epub_book(target)
        self.assertEqual(extracted.chapter_count, 3)
        self.assertEqual(
            [c.chapter_title for c in extracted.chapters],
            [
                "La pierre sèche et la lumière",
                "Cours intérieures et acoustique",
                "Conservation des matériaux anciens",
            ],
        )
        self.assertGreater(extracted.word_count, 80)

    # 6. EPUB endommagés, path traversal et DRM
    def test_corrupted_traversal_and_drm_epubs(self) -> None:
        corrupted = self.lib_dir / "corrompu.epub"
        corrupted.write_bytes(b"not a valid zip file")
        ok, _ = validate_epub_archive(corrupted)
        self.assertFalse(ok)

        traversal = self.tmp_dir / "evil.epub"
        with zipfile.ZipFile(traversal, "w") as zf:
            zf.writestr("META-INF/container.xml", "<container/>")
            zf.writestr("../../etc/passwd", "x")
        ok, reason = validate_epub_archive(traversal)
        self.assertFalse(ok)
        self.assertIn("dangereux", reason.lower())

        drm_file = self.tmp_dir / "drm.epub"
        with zipfile.ZipFile(drm_file, "w") as zf:
            zf.writestr("META-INF/container.xml", "<container/>")
            zf.writestr("META-INF/encryption.xml", "<encryption><EncryptedData><xhtml/></EncryptedData></encryption>")
        ok, reason = validate_epub_archive(drm_file)
        self.assertFalse(ok)
        self.assertIn("drm", reason.lower())

        # L'indexation continue malgré le fichier corrompu
        indexer = LibraryIndexer(self.db)
        summary = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(summary.discovered_count, 5)
        self.assertEqual(summary.indexed_count, 4)
        self.assertEqual(summary.error_count, 1)

    # 7. Gestion des doublons
    def test_duplicate_detection_without_reindexing(self) -> None:
        dup_path = self.lib_dir / "Copies" / "copie_architecture.epub"
        dup_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.lib_dir / "Histoire" / "Carnets d'architecture méridionale.epub", dup_path)

        indexer = LibraryIndexer(self.db)
        summary = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(summary.discovered_count, 5)
        self.assertEqual(summary.indexed_count, 4)
        self.assertEqual(summary.duplicate_count, 1)
        stats = self.db.get_stats()
        self.assertEqual(stats["books_count"], 4)
        self.assertEqual(stats["duplicates_count"], 1)

    # 8. Indexation incrémentale (inchangé, modifié, déplacé, absent)
    def test_incremental_indexing_lifecycle(self) -> None:
        indexer = LibraryIndexer(self.db)
        s1 = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(s1.indexed_count, 4)

        # Deuxième passe sans modification
        s2 = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(s2.indexed_count, 0)
        self.assertEqual(s2.unchanged_count, 4)

        # Déplacement d'un fichier
        old_path = self.lib_dir / "Essays" / "Notes on Alpine Typography.epub"
        new_path = self.lib_dir / "Typographie" / "Notes on Alpine Typography.epub"
        new_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old_path), str(new_path))
        s3 = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(s3.moved_count, 1)

        # Modification du contenu (même chemin)
        build_epub_file(
            new_path,
            title="Notes on Alpine Typography",
            authors=["Thomas Weber"],
            language="en",
            publisher="North Ridge Press",
            publication_date="2026-01-01",
            isbn="9782000000049",
            chapters=[("Updated Edition", "<p>Fresh revision mentioning obsidian ink.</p>")],
        )
        os.utime(new_path, (os.path.getatime(new_path) + 5, os.path.getmtime(new_path) + 5))
        s4 = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(s4.indexed_count, 1)

        # Suppression signalée sans effacer le livre de la base
        new_path.unlink()
        s5 = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertGreaterEqual(s5.missing_count, 1)
        self.assertGreaterEqual(self.db.get_stats()["books_count"], 4)

    # 9, 10, 11 & 12. Recherche exacte, sans accents, booléenne et extraits surlignés
    def test_search_exact_accent_insensitive_boolean_and_snippets(self) -> None:
        LibraryIndexer(self.db).scan_and_index(self.lib_dir, volume_id="vol-1")
        engine = SearchEngine(self.db)

        # Expression exacte
        r_exact = engine.search(SearchQuery(raw_query="pierre sèche", mode="exact"))
        self.assertEqual(r_exact.total_results, 1)
        self.assertEqual(r_exact.total_books, 1)
        self.assertIn("<mark>", r_exact.hits[0].snippet_html)
        self.assertGreaterEqual(r_exact.hits[0].occurrence_count, 1)

        # Sans distinction d'accents ni de casse
        r_accent = engine.search(SearchQuery(raw_query="bibliotheque", mode="all"))
        self.assertGreaterEqual(r_accent.total_results, 2)
        self.assertTrue(any("<mark>bibliothèque</mark>" in h.snippet_html.lower() for h in r_accent.hits))

        # Opérateurs booléens AND / OR / NOT
        r_and = engine.search(SearchQuery(raw_query="courants AND salinite", mode="boolean"))
        self.assertEqual(r_and.total_results, 1)
        r_or = engine.search(SearchQuery(raw_query="platane OR dorsales", mode="boolean"))
        self.assertEqual(r_or.total_results, 2)
        r_not = engine.search(SearchQuery(raw_query="bibliotheque NOT provence", mode="boolean"))
        self.assertGreaterEqual(r_not.total_results, 1)
        for hit in r_not.hits:
            self.assertNotIn("provence", hit.plain_excerpt.lower())

        # Assainissement d'une requête malformée
        expr, _ = compile_fts_query('NOT "hello" ***', mode="boolean")
        self.assertNotEqual(expr.upper().startswith("NOT"), True)

    # 13. Conservation de la position de lecture et favoris
    def test_reading_position_and_favorites_persistence(self) -> None:
        LibraryIndexer(self.db).scan_and_index(self.lib_dir, volume_id="vol-1")
        books = self.db.list_books()
        book_id = books[0]["id"]
        chapters = self.db.get_book_chapters(book_id)
        ch_id = chapters[-1]["id"]

        self.db.record_reading_position(book_id, ch_id, 0.42)
        saved = self.db.get_reading_position(book_id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved["chapter_id"], ch_id)
        self.assertAlmostEqual(float(saved["reading_position"]), 0.42, places=2)

        fav_id = self.db.add_favorite(book_id, ch_id, "Extrait sauvegardé pour relecture.")
        favs = self.db.list_favorites()
        self.assertEqual(len(favs), 1)
        self.assertEqual(favs[0]["id"], fav_id)

    # 14. Volumes déconnectés et préservation des données
    def test_disconnected_volume_preserves_library(self) -> None:
        LibraryIndexer(self.db).scan_and_index(self.lib_dir, volume_id="usb-disk-01")
        scanner = VolumeScanner()
        self.assertFalse(scanner.is_volume_available("/media/disque-inexistant-epub-test"))
        updated = self.db.mark_volume_disconnected("usb-disk-01")
        self.assertEqual(updated, 4)
        self.assertEqual(self.db.get_stats()["books_count"], 4)

    # Bonus : sécurité du lecteur + intégrité SQLite + module sémantique honnête
    def test_reader_sanitization_integrity_and_semantic_stub(self) -> None:
        LibraryIndexer(self.db).scan_and_index(self.lib_dir, volume_id="vol-1")
        target = self.lib_dir / "Histoire" / "Carnets d'architecture méridionale.epub"
        book = self.db.get_book_by_id(self.db.list_books()[0]["id"])
        ch = book["chapters"][0]
        rendered = EpubReaderService().load_chapter_html(
            target, ch["source_href"], highlight_query="lumière"
        )
        self.assertNotIn("<script", str(rendered["html"]).lower())
        self.assertIn("data:image/svg+xml;base64,", str(rendered["body_html"]))
        self.assertIn("<mark>", str(rendered["body_html"]))

        ok, msg = self.db.check_integrity()
        self.assertTrue(ok, msg)

        backup = self.db.backup_to(self.tmp_dir / "backup.db")
        self.assertTrue(backup.exists())

        sem = DisabledSemanticSearchBackend()
        self.assertFalse(sem.is_available())
        with self.assertRaises(SemanticSearchUnavailableError):
            sem.search("lumière")


if __name__ == "__main__":
    unittest.main()
