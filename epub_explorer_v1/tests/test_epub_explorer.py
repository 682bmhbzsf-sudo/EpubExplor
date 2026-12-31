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
        self.assertEqual(len(summary.error_details), 1)
        self.assertTrue(summary.error_details[0].file_path.endswith("corrompu.epub"))
        persisted_errors = self.db.list_scan_errors(summary.scan_history_id)
        self.assertEqual(len(persisted_errors), 1)
        self.assertEqual(persisted_errors[0]["file_path"], str(corrupted))
        self.assertEqual(persisted_errors[0]["stage"], "indexing")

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

    # Test de fidélité lecteur : CSS inversé, @import, url(), SVG <image>, fixed-layout, balises inline
    def test_reader_atlas_css_svg_fixed_layout_and_inline_text(self) -> None:
        from epub_explorer.text_processor import extract_text_from_html, sanitize_css_for_reader

        atlas_path = self.tmp_dir / "atlas_test.epub"
        png_1x1 = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
            b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        xhtml = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:xlink="http://www.w3.org/1999/xlink" lang="fr">
<head>
  <meta name="viewport" content="width=600, height=800" />
  <link href="../Styles/atlas.css" rel="stylesheet" type="text/css" />
  <style>.inline-note { color: #333; }</style>
</head>
<body id="page-10" class="fixed-atlas">
  <a id="anchor-10"/>
  <div class="canvas">
    <svg viewBox="0 0 600 800">
      <image xlink:href="../Images/diagram.png" width="600" height="800"/>
    </svg>
    <p class="label">La molécule H<sub>2</sub>O au XIV<sup>e</sup> siècle.</p>
    <div class="bg-box"/>
  </div>
  <script>alert('xss')</script>
</body>
</html>"""
        base_css = """
.label { position: absolute; left: 40px; top: 120px; }
.blocked { background: url("https://example.com/tracker.png"); width: expression(alert(1)); }
"""
        atlas_css = """
@import url("base.css");
@import url("https://evil.example/remote.css");
.bg-box { background-image: url("../Images/diagram.png"); position: absolute; top: 0; left: 0; }
"""
        opf = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Atlas Test</dc:title>
    <dc:creator>Tester</dc:creator>
    <dc:language>fr</dc:language>
    <meta property="rendition:layout">pre-paginated</meta>
  </metadata>
  <manifest>
    <item id="p10" href="Text/page10.xhtml" media-type="application/xhtml+xml"/>
    <item id="css1" href="Styles/atlas.css" media-type="text/css"/>
    <item id="css2" href="Styles/base.css" media-type="text/css"/>
    <item id="img1" href="Images/diagram.png" media-type="image/png"/>
  </manifest>
  <spine><itemref idref="p10"/></spine>
</package>"""
        with zipfile.ZipFile(atlas_path, "w") as zf:
            zf.writestr("META-INF/container.xml",
                        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>'
                        '</container>')
            zf.writestr("OEBPS/content.opf", opf)
            zf.writestr("OEBPS/Text/page10.xhtml", xhtml)
            zf.writestr("OEBPS/Styles/atlas.css", atlas_css)
            zf.writestr("OEBPS/Styles/base.css", base_css)
            zf.writestr("OEBPS/Images/diagram.png", png_1x1)

        # 1) Extraction texte inline : H2O et XIVe ne doivent pas être coupés sur plusieurs lignes
        plain_text, _ = extract_text_from_html(xhtml)
        self.assertIn("H2O", plain_text)
        self.assertIn("XIVe siècle", plain_text)

        # 2) Assainissement CSS : conserve position:absolute, retire expression() et URL réseau
        safe_css = sanitize_css_for_reader(base_css + atlas_css)
        self.assertIn("position: absolute", safe_css)
        self.assertNotIn("expression(", safe_css)
        self.assertNotIn("example.com", safe_css)
        self.assertNotIn("evil.example", safe_css)

        # 3) Rendu complet : <link href=... rel=stylesheet>, @import local, CSS url(), SVG <image>,
        #    attributs <body>, développement de <a/> et <div/>, détection fixed-layout 600x800
        svc = EpubReaderService()
        rendered = svc.load_chapter_html(atlas_path, "OEBPS/Text/page10.xhtml", highlight_query="absolute")
        html_out = str(rendered["html"])
        self.assertTrue(rendered["is_fixed_layout"])
        self.assertEqual(rendered["effective_layout"], "fixed")
        self.assertEqual(rendered["page_width"], 600)
        self.assertEqual(rendered["page_height"], 800)
        self.assertIn('id="page-10"', html_out)
        self.assertIn('class="fixed-atlas"', html_out)
        self.assertIn("position: absolute; left: 40px; top: 120px;", str(rendered["css"]))
        self.assertIn("data:image/png;base64,", str(rendered["css"]))
        self.assertIn("data:image/png;base64,", str(rendered["body_html"]))
        self.assertIn('<a id="anchor-10"></a>', str(rendered["body_html"]))
        self.assertIn('<div class="bg-box"></div>', str(rendered["body_html"]))
        self.assertNotIn("<script", html_out.lower())
        # La surbrillance ne doit pas corrompre le mot "absolute" dans <style>
        self.assertNotIn("position: <mark>absolute</mark>", html_out)

        # 4) Mode reflowable explicite
        reflow = svc.load_chapter_html(atlas_path, "OEBPS/Text/page10.xhtml", layout_mode="reflowable")
        self.assertEqual(reflow["effective_layout"], "reflowable")

        # 5) Flux direct epub:// + blocage de path traversal
        data, mime, meta = svc.read_archive_resource(atlas_path, "OEBPS/Text/page10.xhtml")
        self.assertIn("text/html", mime)
        self.assertTrue(meta["is_fixed_layout"])
        self.assertIn(b"Content-Security-Policy", data)
        self.assertIn(b"../Styles/atlas.css", data)
        with self.assertRaises(ValueError):
            svc.read_archive_resource(atlas_path, "../../etc/passwd")

    # Test TTS hors ligne (repris de LibreLector) : phrases françaises, tri qualité voix, commandes sûres
    def test_tts_sentence_splitter_voice_ranking_and_safe_commands(self) -> None:
        from epub_explorer.tts_engine import (
            TTSVoice,
            build_espeak_command,
            build_piper_command,
            build_spd_command,
            estimate_sentence_duration_s,
            pick_best_voice,
            split_sentences,
        )

        text = (
            "M. Dupont observe la molécule H2O au XIVe siècle ! "
            "Selon le Dr. Martin, cf. p. 12, l'air change lentement.\n\n"
            "« Quel spectacle remarquable ! » dit Mme. Leroy."
        )
        sents = split_sentences(text)
        self.assertEqual(len(sents), 3)
        self.assertIn("M. Dupont", sents[0].text)
        self.assertIn("Dr. Martin, cf. p. 12", sents[1].text)
        self.assertIn("Mme. Leroy.", sents[2].text)
        self.assertEqual([s.index for s in sents], [0, 1, 2])

        voices = [
            TTSVoice(id="espeak:fr", label="fr eSpeak", engine="espeak", lang="fr", quality="standard"),
            TTSVoice(id="spd:fr", label="fr spd", engine="speech_dispatcher", lang="fr", quality="standard"),
            TTSVoice(id="piper:fr", label="Siwis (medium)", engine="piper", lang="fr-FR", quality="enhanced", model_path="/tmp/fr_FR-siwis-medium.onnx"),
            TTSVoice(id="piper:en", label="Amy (medium)", engine="piper", lang="en-US", quality="enhanced", model_path="/tmp/en_US-amy-medium.onnx"),
        ]
        best_fr = pick_best_voice(voices, preferred_lang="fr")
        self.assertIsNotNone(best_fr)
        self.assertEqual(best_fr.id, "piper:fr")
        best_en = pick_best_voice(voices, preferred_lang="en")
        self.assertIsNotNone(best_en)
        self.assertEqual(best_en.id, "piper:en")

        # Vérifier séparateur '--' et bornage de la vitesse
        spd_cmd = build_spd_command("-flag-text", language="fr", speed=9.0)
        self.assertIn("--", spd_cmd)
        self.assertEqual(spd_cmd[-1], "-flag-text")
        self.assertIn("100", spd_cmd)

        esp_cmd = build_espeak_command("espeak-ng", "-oops", voice_arg="fr", speed=0.1)
        self.assertIn("--", esp_cmd)
        self.assertEqual(esp_cmd[-1], "-oops")

        pip_cmd = build_piper_command("piper", "/tmp/fr_FR-siwis-medium.onnx", speed=2.0)
        self.assertIn("--length_scale", pip_cmd)
        self.assertGreater(estimate_sentence_duration_s(sents[0].text, speed=1.0), 0.5)

        # Régression crénage InDesign (<span>gl</span><span>aciai</span><span>re</span>) :
        # les mots doivent rester entiers et non découpés en syllabes.
        kerning_epub = self.tmp_dir / "kerning.epub"
        kerning_xhtml = (
            "<html><body>"
            "<p>Le Quaternaire : une alternance de "
            "<span>gl</span><span>aciai</span><span>res</span> et "
            "<span>d’inter</span><span>gl</span><span>aciai</span><span>res</span>.</p>"
            "</body></html>"
        )
        with zipfile.ZipFile(kerning_epub, "w") as zf:
            zf.writestr("OEBPS/ch1.xhtml", kerning_xhtml)
        clean_speech = EpubReaderService().extract_chapter_plain_text(kerning_epub, "OEBPS/ch1.xhtml")
        self.assertIn("glaciaires", clean_speech)
        self.assertIn("d’interglaciaires", clean_speech)
        kerning_sents = split_sentences(clean_speech)
        self.assertEqual(len(kerning_sents), 1)
        self.assertIn("glaciaires", kerning_sents[0].text)

    # Scan partiel, dossier inaccessible, racine inaccessible, reprise, troncature et wildcards LIKE
    def test_partial_and_failed_scans_preserve_inaccessible_books(self) -> None:
        from unittest.mock import patch

        indexer = LibraryIndexer(self.db)
        s_init = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(s_init.status, "completed")
        self.assertEqual(s_init.indexed_count, 4)

        histoire_dir = os.path.normpath(os.path.abspath(str(self.lib_dir / "Histoire")))
        essays_dir = self.lib_dir / "Essays"
        deleted_epub = essays_dir / "Notes on Alpine Typography.epub"
        deleted_epub.unlink()

        real_scandir = os.scandir

        def fake_scandir(path):
            if os.path.normpath(os.path.abspath(str(path))) == histoire_dir:
                raise PermissionError(13, "Permission denied", str(path))
            return real_scandir(path)

        # 1) Scan partiel : Histoire inaccessible + Essays avec livre réellement supprimé
        with patch("epub_explorer.folder_crawler.os.scandir", side_effect=fake_scandir):
            s_partial = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")

        self.assertEqual(s_partial.status, "partial")
        self.assertEqual(s_partial.error_count, 1)
        self.assertEqual(s_partial.failed_dirs_count, 1)
        self.assertEqual(s_partial.preserved_count, 1)
        self.assertEqual(s_partial.missing_count, 1)

        hist_loc = self.db.get_location_by_path(
            str(self.lib_dir / "Histoire" / "Carnets d'architecture méridionale.epub")
        )
        self.assertIsNotNone(hist_loc)
        self.assertEqual(hist_loc["status"], "available")
        self.assertEqual(hist_loc["book_status"], "indexed")

        deleted_loc = self.db.get_location_by_path(str(deleted_epub))
        self.assertIsNotNone(deleted_loc)
        self.assertEqual(deleted_loc["status"], "missing")

        errs = self.db.list_scan_errors(s_partial.scan_history_id)
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["stage"], "crawling")

        # 2) Racine inaccessible : scan 'failed', aucun nouveau livre marqué absent
        missing_root = self.tmp_dir / "disque-demonte"
        s_failed = indexer.scan_and_index(missing_root, volume_id="vol-1")
        self.assertEqual(s_failed.status, "failed")
        self.assertEqual(s_failed.missing_count, 0)
        hist_loc_after = self.db.get_location_by_path(
            str(self.lib_dir / "Histoire" / "Carnets d'architecture méridionale.epub")
        )
        self.assertEqual(hist_loc_after["status"], "available")

        # 3) Reprise après rétablissement des droits : scan complet sans erreur
        s_resume = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(s_resume.status, "completed")
        self.assertEqual(s_resume.error_count, 0)
        self.assertEqual(s_resume.discovered_count, 3)

        # 4) Liste d'erreurs tronquée (> 500) : ne jamais marquer absent
        def fake_errors_crawler(self_crawler, root_dir, volume_id, controller=None, on_discovered=None):
            self_crawler.root_accessible = True
            self_crawler.had_errors = True
            self_crawler.error_total = 520
            self_crawler.errors_truncated = True
            self_crawler.errors = ["err"] * 500
            self_crawler.failed_dirs = set()
            return iter([])

        with patch("epub_explorer.folder_crawler.FolderCrawler.iter_epub_files", new=fake_errors_crawler):
            s_trunc = indexer.scan_and_index(self.lib_dir, volume_id="vol-1")
        self.assertEqual(s_trunc.status, "partial")
        self.assertEqual(s_trunc.missing_count, 0)
        self.assertGreaterEqual(s_trunc.error_count, 520)

    # Échappement des caractères spéciaux SQLite LIKE (% et _) dans mark_missing_locations_in_root
    def test_like_wildcard_escape_in_missing_reconciliation(self) -> None:
        wild_dir = self.tmp_dir / "livres_100%"
        sibling_dir = self.tmp_dir / "livresX100abc"
        wild_dir.mkdir(parents=True, exist_ok=True)
        sibling_dir.mkdir(parents=True, exist_ok=True)
        wild_epub = wild_dir / "a.epub"
        sibling_epub = sibling_dir / "b.epub"
        shutil.copy2(self.lib_dir / "Histoire" / "Carnets d'architecture méridionale.epub", wild_epub)
        shutil.copy2(self.lib_dir / "Essays" / "Notes on Alpine Typography.epub", sibling_epub)

        indexer = LibraryIndexer(self.db)
        indexer.scan_and_index(wild_dir, volume_id="vol-w")
        indexer.scan_and_index(sibling_dir, volume_id="vol-s")

        # Un scan vide de livres_100% ne doit JAMAIS affecter livresX100abc
        self.db.mark_missing_locations_in_root(str(wild_dir), set())
        self.assertEqual(self.db.get_location_by_path(str(wild_epub))["status"], "missing")
        self.assertEqual(self.db.get_location_by_path(str(sibling_epub))["status"], "available")

    # Sauvegarde vérifiée avant migration v1 -> v2 et restauration sûre
    def test_pre_migration_backup_and_verified_restore(self) -> None:
        import sqlite3

        legacy_path = self.tmp_dir / "legacy_v1.db"
        conn = sqlite3.connect(str(legacy_path))
        conn.executescript(
            """
            CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            INSERT INTO schema_migrations(version, applied_at) VALUES (1, '2026-01-01T00:00:00+00:00');
            CREATE TABLE books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '',
                publisher TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT '',
                publication_date TEXT NOT NULL DEFAULT '', isbn TEXT NOT NULL DEFAULT '',
                file_size INTEGER NOT NULL DEFAULT 0, sha256 TEXT NOT NULL UNIQUE,
                word_count INTEGER NOT NULL DEFAULT 0, chapter_count INTEGER NOT NULL DEFAULT 0,
                last_indexed TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'indexed'
            );
            CREATE TABLE locations (
                id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL,
                file_path TEXT NOT NULL UNIQUE, volume_id TEXT NOT NULL,
                last_seen TEXT NOT NULL, file_size INTEGER NOT NULL DEFAULT 0,
                file_mtime REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'available'
            );
            CREATE TABLE chapters (
                id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL,
                chapter_order INTEGER NOT NULL, chapter_title TEXT NOT NULL,
                source_href TEXT NOT NULL, extracted_text TEXT NOT NULL,
                word_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL,
                chapter_id INTEGER, passage TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE reading_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER NOT NULL UNIQUE,
                chapter_id INTEGER, reading_position REAL NOT NULL DEFAULT 0.0,
                last_opened TEXT NOT NULL
            );
            CREATE TABLE scan_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT, volume_path TEXT NOT NULL,
                started_at TEXT NOT NULL, finished_at TEXT,
                discovered_count INTEGER NOT NULL DEFAULT 0, indexed_count INTEGER NOT NULL DEFAULT 0,
                error_count INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'running'
            );
            INSERT INTO books (title, sha256, last_indexed) VALUES ('Livre Legacy', 'abc123', '2026-01-01T00:00:00+00:00');
            """
        )
        conn.commit()
        conn.close()

        migrated = DatabaseManager(legacy_path)
        try:
            self.assertIsNotNone(migrated.last_migration_backup)
            self.assertTrue(migrated.last_migration_backup.exists())
            ok, _ = migrated.check_integrity()
            self.assertTrue(ok)
            self.assertEqual(migrated.get_stats()["books_count"], 1)
            # La sauvegarde pré-migration doit encore être en version 1 et intègre
            bconn = sqlite3.connect(str(migrated.last_migration_backup))
            try:
                ver = bconn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()[0]
                self.assertEqual(ver, 1)
                self.assertEqual(bconn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
            finally:
                bconn.close()
        finally:
            migrated.close()

        # Cycle sauvegarde / modification / restauration / rejet sauvegarde corrompue
        LibraryIndexer(self.db).scan_and_index(self.lib_dir, volume_id="vol-1")
        good_backup = self.db.backup_to(self.tmp_dir / "good.db")
        self.db.remove_book(self.db.list_books()[0]["id"])
        self.assertEqual(self.db.get_stats()["books_count"], 3)

        bad_backup = self.tmp_dir / "corrupt.db"
        bad_backup.write_bytes(b"corrupted sqlite content")
        with self.assertRaises(Exception):
            self.db.restore_from(bad_backup)
        self.assertEqual(self.db.get_stats()["books_count"], 3)

        safety = self.db.restore_from(good_backup)
        self.assertTrue(safety.exists())
        self.assertEqual(self.db.get_stats()["books_count"], 4)
        ok, _ = self.db.check_integrity()
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
