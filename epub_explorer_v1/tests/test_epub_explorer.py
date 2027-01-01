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

        # À qualité égale, un modèle Piper « high » passe devant « medium », quel que soit l'ordre alphabétique
        tiers = voices + [
            TTSVoice(id="piper:lessac", label="Lessac (high)", engine="piper", lang="en-US", quality="enhanced", model_path="/tmp/en_US-lessac-high.onnx"),
            TTSVoice(id="piper:alba", label="Alba (medium)", engine="piper", lang="en-GB", quality="enhanced", model_path="/tmp/en_GB-alba-medium.onnx"),
        ]
        self.assertEqual(pick_best_voice(tiers, preferred_lang="en").id, "piper:lessac")
        self.assertEqual(pick_best_voice(tiers, preferred_lang="fr").id, "piper:fr")

        # Vérifier séparateur '--' et bornage de la vitesse
        spd_cmd = build_spd_command("-flag-text", language="fr", speed=9.0)
        self.assertIn("--", spd_cmd)
        self.assertEqual(spd_cmd[-1], "-flag-text")
        self.assertIn("100", spd_cmd)

        esp_cmd = build_espeak_command("espeak-ng", "-oops", voice_arg="fr", speed=0.1)
        self.assertIn("--", esp_cmd)
        self.assertEqual(esp_cmd[-1], "-oops")

        # Fréquence lue dans le .onnx.json du modèle (16 kHz pour les voix low), 22 050 Hz sinon
        from epub_explorer.tts_engine import find_audio_player, piper_sample_rate

        low_model = self.tmp_dir / "de_DE-kerstin-low.onnx"
        Path(str(low_model) + ".json").write_text('{"audio": {"sample_rate": 16000}}', encoding="utf-8")
        self.assertEqual(piper_sample_rate(low_model), 16000)
        self.assertEqual(piper_sample_rate(self.tmp_dir / "absent.onnx"), 22050)
        player = find_audio_player(16000)
        if player is not None:
            self.assertTrue(any("16000" in arg for arg in player))

        # Piper installé par pipx dans ~/.local/bin est trouvé même hors du PATH (lancement depuis le menu)
        from unittest.mock import patch

        from epub_explorer import tts_engine

        fake_home = self.tmp_dir / "home"
        (fake_home / ".local" / "bin").mkdir(parents=True)
        fake_piper = fake_home / ".local" / "bin" / "piper"
        fake_piper.write_text("#!/bin/sh\n", encoding="utf-8")
        fake_piper.chmod(0o755)
        with patch.dict(os.environ, {"PATH": "/nonexistent"}), patch.object(tts_engine.Path, "home", return_value=fake_home):
            self.assertEqual(tts_engine.find_piper_binary(), str(fake_piper))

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

    # 15. Concurrence d'initialisation v3 et sérialisation JSON CLI
    def test_concurrent_schema_init_and_cli_jsonable(self) -> None:
        import json
        import sqlite3
        from concurrent.futures import ThreadPoolExecutor

        from epub_explorer.cli import _to_jsonable
        from epub_explorer.models import VolumeInfo

        fresh_db = self.tmp_dir / "concurrent_v3.db"

        def _open_and_query(_: int) -> int:
            mgr = DatabaseManager(fresh_db)
            try:
                return mgr.get_stats()["books_count"]
            finally:
                mgr.close()

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_open_and_query, range(12)))
        self.assertEqual(results, [0] * 12)

        conn = sqlite3.connect(str(fresh_db))
        try:
            ver = conn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()[0]
            self.assertEqual(ver, 3)
        finally:
            conn.close()

        vol = VolumeInfo(
            volume_id="vol-ext4",
            mount_point="/media/livres",
            device="/dev/sdb1",
            fs_type="ext4",
            label="Livres",
            is_external=True,
            accessible=True,
            total_bytes=1000,
            free_bytes=500,
        )
        encoded = json.dumps(_to_jsonable({"volumes": [vol], "nested": {"path": Path("/tmp/a.epub")}}))
        decoded = json.loads(encoded)
        self.assertEqual(decoded["volumes"][0]["fs_type"], "ext4")
        self.assertEqual(decoded["nested"]["path"], "/tmp/a.epub")

    # 16. File d'attente persistante par lots et reprise après interruption
    def test_batch_queue_and_resume_after_interruption(self) -> None:
        indexer = LibraryIndexer(self.db, batch_size=2)
        partial = indexer.scan_and_index(self.lib_dir, volume_id="vol-q", max_items=2)
        self.assertEqual(partial.status, "partial")
        self.assertEqual(partial.indexed_count, 2)
        self.assertEqual(partial.pending_queue_count, 2)
        self.assertEqual(self.db.get_stats()["books_count"], 2)

        resumable = self.db.list_resumable_scans()
        self.assertEqual(len(resumable), 1)
        scan_id = int(resumable[0]["id"])
        self.assertEqual(resumable[0]["pending_count"], 2)

        resumed = indexer.resume_scan(scan_id, batch_size=2)
        self.assertEqual(resumed.status, "completed")
        self.assertEqual(resumed.indexed_count, 2)
        self.assertEqual(resumed.pending_queue_count, 0)
        self.assertEqual(self.db.get_stats()["books_count"], 4)
        self.assertEqual(len(self.db.list_resumable_scans()), 0)

    # 17. Migration v2 -> v3 non destructive avec sauvegarde et description FTS5
    def test_v2_to_v3_migration_description_and_fts(self) -> None:
        import sqlite3

        v2_path = self.tmp_dir / "legacy_v2.db"
        conn = sqlite3.connect(str(v2_path))
        conn.executescript(
            """
            CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            INSERT INTO schema_migrations VALUES (1, '2026-01-01T00:00:00+00:00');
            INSERT INTO schema_migrations VALUES (2, '2026-01-02T00:00:00+00:00');
            CREATE TABLE books (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '',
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
            CREATE TABLE scan_errors (
                id INTEGER PRIMARY KEY AUTOINCREMENT, scan_history_id INTEGER NOT NULL,
                file_path TEXT NOT NULL, message TEXT NOT NULL,
                stage TEXT NOT NULL DEFAULT 'indexing', created_at TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE chapters_fts USING fts5(
                book_id UNINDEXED, chapter_id UNINDEXED,
                book_title, book_authors, chapter_title, extracted_text,
                tokenize = 'unicode61 remove_diacritics 2'
            );
            INSERT INTO books (title, authors, language, sha256, word_count, chapter_count, last_indexed)
            VALUES ('Roman V2', 'Auteur V2', 'fr', 'sha_v2_001', 5, 1, '2026-01-02T00:00:00+00:00');
            INSERT INTO locations (book_id, file_path, volume_id, last_seen, file_size, file_mtime, status)
            VALUES (1, '/tmp/roman_v2.epub', 'vol-v2', '2026-01-02T00:00:00+00:00', 100, 1.0, 'available');
            INSERT INTO chapters (book_id, chapter_order, chapter_title, source_href, extracted_text, word_count)
            VALUES (1, 1, 'Prologue', 'p1.xhtml', 'Un voyage sur la mer caline.', 5);
            INSERT INTO chapters_fts (book_id, chapter_id, book_title, book_authors, chapter_title, extracted_text)
            VALUES (1, 1, 'Roman V2', 'Auteur V2', 'Prologue', 'Un voyage sur la mer caline.');
            INSERT INTO reading_history (book_id, chapter_id, reading_position, last_opened)
            VALUES (1, 1, 0.42, '2026-01-02T01:00:00+00:00');
            """
        )
        conn.commit()
        conn.close()

        mgr = DatabaseManager(v2_path)
        try:
            self.assertIsNotNone(mgr.last_migration_backup)
            self.assertTrue(mgr.last_migration_backup.exists())
            ok, _ = mgr.check_integrity()
            self.assertTrue(ok)
            book = mgr.get_book_by_id(1)
            self.assertIsNotNone(book)
            self.assertEqual(book["description"], "")
            pos = mgr.get_reading_position(1)
            self.assertEqual(pos["is_finished"], 0)
            self.assertAlmostEqual(pos["reading_position"], 0.42, places=2)
            # Vérifie que les tables v3 existent et que FTS5 conserve l'ancien contenu
            hits = SearchEngine(mgr).search(SearchQuery(raw_query="voyage"))
            self.assertEqual(hits.total_results, 1)
            self.assertEqual(mgr.get_scan_queue_summary()["total"], 0)
            self.assertEqual(mgr.get_semantic_index_stats()["total_chapters"], 1)
        finally:
            mgr.close()

    # 18. Recherche avancée : description, volume, statut, tri, groupement, pagination et échappement LIKE
    def test_search_filters_sorting_group_by_book_and_pagination(self) -> None:
        from epub_explorer.models import BookMetadata, ChapterData, ExtractedBook

        meta = BookMetadata(
            title="Traité du Désert",
            authors="Inès%Test_Auteur",
            publisher="Atelier",
            language="fr",
            description="Une fresque méditative sur la solitude et la mémoire oubliée.",
        )
        chapters = [
            ChapterData(1, "Chapitre Un", "c1.xhtml", "Sable doré et vent silencieux.", 5),
            ChapterData(2, "Chapitre Deux", "c2.xhtml", "Le vent silencieux traverse les dunes.", 6),
        ]
        extracted = ExtractedBook(metadata=meta, chapters=chapters, word_count=11, chapter_count=2)
        book_id, _ = self.db.upsert_book_with_chapters(
            extracted,
            sha256="sha_desert_001",
            file_size=1234,
            file_path="/media/ext/desert.epub",
            volume_id="vol-ext",
            file_mtime=10.0,
        )
        self.db.record_reading_position(book_id, None, 0.5, is_finished=True)

        engine = SearchEngine(self.db)
        # Recherche dans dc:description
        desc_res = engine.search(SearchQuery(raw_query="fresque meditative"))
        self.assertEqual(desc_res.total_books, 1)
        self.assertEqual(desc_res.hits[0].title, "Traité du Désert")

        # Filtres combinés volume + statut + échappement LIKE (% et _)
        filt_res = engine.search(
            SearchQuery(
                raw_query="silencieux",
                volume_filter="vol-ext",
                status_filter="finished",
                author_filter="Inès%Test_Auteur",
            )
        )
        self.assertEqual(filt_res.total_results, 2)
        self.assertEqual(filt_res.hits[0].origin, "fts5")
        self.assertIsNotNone(filt_res.hits[0].fts_score)

        # Un motif LIKE non présent littéralement ne doit pas matcher tout
        no_like = engine.search(SearchQuery(raw_query="silencieux", author_filter="InèsXTestYAuteur"))
        self.assertEqual(no_like.total_results, 0)

        # Regroupement par livre
        grouped = engine.search(SearchQuery(raw_query="silencieux", group_by_book=True))
        self.assertEqual(grouped.total_results, 1)
        self.assertEqual(grouped.hits[0].chapters_matched_in_book, 2)

        # Pagination + tri titre
        p1 = engine.search(SearchQuery(raw_query="silencieux", sort_by="title", page=1, page_size=1))
        p2 = engine.search(SearchQuery(raw_query="silencieux", sort_by="title", page=2, page_size=1))
        self.assertEqual(len(p1.hits), 1)
        self.assertEqual(len(p2.hits), 1)
        self.assertNotEqual(p1.hits[0].chapter_id, p2.hits[0].chapter_id)

    # 19. Indexation vectorielle locale, recherche hybride RRF, reconstruction et repli honnête
    def test_semantic_vector_store_hybrid_rrf_and_fallback(self) -> None:
        from epub_explorer.semantic_search import (
            EmbeddingProvider,
            HybridSearchEngine,
            LocalSemanticSearchBackend,
            SemanticSearchUnavailableError,
        )

        class DeterministicTestEmbedder(EmbeddingProvider):
            model_name = "test-deterministic-3d"

            def encode(self, texts):
                vectors = []
                for txt in texts:
                    low = txt.lower()
                    v_ocean = 1.0 if any(w in low for w in ("océan", "ocean", "mer", "courant", "solitude")) else 0.05
                    v_arch = 1.0 if any(w in low for w in ("pierre", "architecture", "façade", "voûte")) else 0.05
                    v_sys = 1.0 if any(w in low for w in ("sqlite", "index", "disque", "mémoire")) else 0.05
                    vectors.append([v_ocean, v_arch, v_sys])
                return vectors

        LibraryIndexer(self.db).scan_and_index(self.lib_dir, volume_id="vol-sem")
        provider = DeterministicTestEmbedder()
        backend = LocalSemanticSearchBackend(self.db, provider)

        first = backend.index_pending_batch(batch_size=3)
        self.assertGreater(first["indexed_now"], 0)
        self.assertEqual(first["pending_chapters"], 0)
        # Re-lancer doit ignorer les chapitres déjà vectorisés
        second = backend.index_pending_batch(batch_size=3)
        self.assertEqual(second["indexed_now"], 0)

        # Recherche sémantique pure sur un concept absent littéralement ("solitude")
        hybrid = HybridSearchEngine(self.db, fts_engine=SearchEngine(self.db), semantic_backend=backend)
        sem_res = hybrid.search_semantic_only(SearchQuery(raw_query="une histoire de solitude"))
        self.assertGreater(sem_res.total_results, 0)
        self.assertEqual(sem_res.search_engine, "semantic")
        self.assertEqual(sem_res.hits[0].origin, "semantic")
        self.assertIsNotNone(sem_res.hits[0].semantic_score)

        # Recherche hybride RRF
        hyb_res = hybrid.search_hybrid(SearchQuery(raw_query="courants ocean solitude"))
        self.assertGreater(hyb_res.total_results, 0)
        self.assertEqual(hyb_res.search_engine, "hybrid")
        self.assertIn(hyb_res.hits[0].origin, {"hybrid", "semantic", "fts5"})
        self.assertIsNotNone(hyb_res.hits[0].hybrid_score)

        # Reconstruction complète de l'index vectoriel
        rebuilt = backend.rebuild_index(batch_size=4)
        self.assertEqual(rebuilt["cleared_previous"], first["total_chapters"])
        self.assertEqual(rebuilt["indexed_now"], first["total_chapters"])

        # Repli honnête sans modèle / dépendance
        disabled = DisabledSemanticSearchBackend()
        with self.assertRaises(SemanticSearchUnavailableError):
            disabled.search("solitude")
        fallback_engine = HybridSearchEngine(self.db, fts_engine=SearchEngine(self.db), semantic_backend=disabled)
        fb = fallback_engine.search_hybrid(SearchQuery(raw_query="courants"))
        self.assertEqual(fb.search_engine, "fts5")
        self.assertFalse(fb.semantic_available)
        self.assertGreater(fb.total_results, 0)
        self.assertTrue(len(fb.warnings) > 0)

    # 20. Extraction EPUB 3 page-list et EPUB 2 NCX pageList
    def test_epub3_page_list_extraction(self) -> None:
        epub3_path = self.tmp_dir / "with_pagelist.epub"
        with zipfile.ZipFile(epub3_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr(
                "META-INF/container.xml",
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
            )
            zf.writestr(
                "OEBPS/content.opf",
                '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
                '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                '<dc:identifier id="uid">urn:uuid:pl-1</dc:identifier>'
                '<dc:title>Livre Paginé</dc:title><dc:language>fr</dc:language>'
                '<dc:description>Description complète du livre paginé.</dc:description></metadata>'
                '<manifest>'
                '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
                '<item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/>'
                '</manifest><spine><itemref idref="c1"/></spine></package>',
            )
            zf.writestr(
                "OEBPS/nav.xhtml",
                '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
                '<body><nav epub:type="toc"><ol><li><a href="c1.xhtml">Chapitre 1</a></li></ol></nav>'
                '<nav epub:type="page-list"><ol>'
                '<li><a href="c1.xhtml#p1">1</a></li><li><a href="c1.xhtml#p2">2</a></li>'
                '</ol></nav></body></html>',
            )
            zf.writestr(
                "OEBPS/c1.xhtml",
                '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body><p id="p1">Texte</p></body></html>',
            )

        meta = extract_metadata(epub3_path)
        self.assertEqual(meta.description, "Description complète du livre paginé.")
        self.assertEqual(len(meta.page_list), 2)
        self.assertEqual(meta.page_list[0].label, "1")
        self.assertEqual(meta.page_list[1].href, "OEBPS/c1.xhtml#p2")
        pl = EpubReaderService().extract_page_list(epub3_path)
        self.assertEqual([p["label"] for p in pl], ["1", "2"])

        # EPUB 2 NCX pageList
        epub2_path = self.tmp_dir / "with_ncx_pagelist.epub"
        with zipfile.ZipFile(epub2_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr(
                "META-INF/container.xml",
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                '<rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
            )
            zf.writestr(
                "content.opf",
                '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="uid">'
                '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                '<dc:identifier id="uid">urn:uuid:pl-2</dc:identifier>'
                '<dc:title>Livre NCX</dc:title><dc:language>fr</dc:language></metadata>'
                '<manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
                '<item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                '<spine toc="ncx"><itemref idref="c1"/></spine></package>',
            )
            zf.writestr(
                "toc.ncx",
                '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
                '<navMap><navPoint id="n1" playOrder="1"><navLabel><text>Ch 1</text></navLabel>'
                '<content src="ch1.xhtml"/></navPoint></navMap>'
                '<pageList><pageTarget id="pt1" type="normal" value="12"><navLabel><text>12</text></navLabel>'
                '<content src="ch1.xhtml#pg12"/></pageTarget></pageList></ncx>',
            )
            zf.writestr("ch1.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Page 12</p></body></html>')

        pl2 = EpubReaderService().extract_page_list(epub2_path)
        self.assertEqual(len(pl2), 1)
        self.assertEqual(pl2[0]["label"], "12")

    # 21. Étagères de bibliothèque, statuts terminé/en cours et pagination SQL
    def test_library_shelves_and_pagination(self) -> None:
        LibraryIndexer(self.db).scan_and_index(self.lib_dir, volume_id="vol-sh")
        books = self.db.list_books()
        self.assertEqual(len(books), 4)
        b0, b1, b2 = int(books[0]["id"]), int(books[1]["id"]), int(books[2]["id"])

        self.db.record_reading_position(b0, None, 0.35, is_finished=False)
        self.db.record_reading_position(b1, None, 1.0, is_finished=True)
        self.db.add_favorite(b2, None, "Passage marquant")
        self.db.set_book_finished(b2, True)

        counts = self.db.get_library_shelf_counts()
        self.assertEqual(counts["all"], 4)
        self.assertEqual(counts["in_progress"], 1)
        self.assertEqual(counts["finished"], 2)
        self.assertEqual(counts["favorites"], 1)
        self.assertEqual(counts["unread"], 1)
        self.assertEqual(counts["recent_opened"], 3)

        paged = self.db.list_books_paginated(shelf="finished", page=1, page_size=1)
        self.assertEqual(paged["total"], 2)
        self.assertEqual(len(paged["books"]), 1)

        self.db.set_book_finished(b1, False)
        self.assertEqual(self.db.get_library_shelf_counts()["finished"], 1)

    # 22. Test de charge : 200 puis 1 000 livres synthétiques dans SQLite + FTS5
    def test_scale_load_fts5_and_pagination(self) -> None:
        import time

        from epub_explorer.models import BookMetadata, ChapterData, ExtractedBook

        for target_total in (200, 1000):
            current = self.db.get_stats()["books_count"]
            t0 = time.perf_counter()
            for i in range(current, target_total):
                meta = BookMetadata(
                    title=f"Ouvrage Synthétique {i:04d}",
                    authors=f"Auteur {i % 50:02d}",
                    language="fr" if i % 4 else "en",
                    description=f"Étude thématique numéro {i} sur la mémoire des paysages et les archives locales.",
                )
                chapters = [
                    ChapterData(
                        1,
                        "Chapitre Principal",
                        "c1.xhtml",
                        f"Ce chapitre examine la résilience documentaire et la recherche plein texte #{i}. "
                        + ("horizon marin solitude mémoire " if i % 7 == 0 else "archive catalogue classement "),
                        16,
                    )
                ]
                extracted = ExtractedBook(metadata=meta, chapters=chapters, word_count=16, chapter_count=1)
                self.db.upsert_book_with_chapters(
                    extracted,
                    sha256=f"load_sha_{i:06d}",
                    file_size=4096,
                    file_path=f"/mnt/load/book_{i:04d}.epub",
                    volume_id=f"vol-{i % 3}",
                    file_mtime=float(i),
                )
            insert_ms = (time.perf_counter() - t0) * 1000.0

            engine = SearchEngine(self.db)
            t_search = time.perf_counter()
            res = engine.search(SearchQuery(raw_query="solitude memoire", page=1, page_size=20))
            search_ms = (time.perf_counter() - t_search) * 1000.0

            t_page = time.perf_counter()
            paged = self.db.list_books_paginated(page=5, page_size=25)
            page_rows, total = paged["books"], paged["total"]
            page_ms = (time.perf_counter() - t_page) * 1000.0

            self.assertEqual(total, target_total)
            self.assertEqual(len(page_rows), 25)
            self.assertGreater(res.total_results, 0)
            self.assertLess(search_ms, 500.0)
            self.assertLess(page_ms, 250.0)
            print(
                f"[BENCHMARK {target_total} livres] insert_delta={insert_ms:.1f}ms "
                f"fts5_search={search_ms:.2f}ms ({res.total_results} hits) "
                f"paginate_p5={page_ms:.2f}ms"
            )

    # 23. Module 1 (P0) : refus strict des scans directs sur /proc, /sys, /dev et exclusions
    def test_virtual_filesystem_direct_scan_blocked(self) -> None:
        indexer = LibraryIndexer(self.db)
        for virt in ("/proc", "/sys", "/dev"):
            if not Path(virt).exists():
                continue
            crawler = FolderCrawler()
            discovered = crawler.crawl(virt, volume_id="virt-test")
            self.assertEqual(discovered, [])
            self.assertFalse(crawler.root_accessible)
            self.assertTrue(crawler.had_errors)

            summary = indexer.scan_and_index(virt, volume_id="virt-test")
            self.assertEqual(summary.status, "failed")
            self.assertEqual(summary.discovered_count, 0)
            self.assertEqual(summary.missing_count, 0)
            self.assertGreaterEqual(summary.error_count, 1)

        # Sous-chemin virtuel également refusé
        if Path("/proc/self").exists():
            c2 = FolderCrawler()
            self.assertEqual(c2.crawl("/proc/self", volume_id="virt-sub"), [])
            self.assertFalse(c2.root_accessible)

        # Exclusion explicite d'un dossier utilisateur et non-suivi des liens symboliques
        secret_dir = self.lib_dir / "Exclu"
        secret_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            self.lib_dir / "Histoire" / "Carnets d'architecture méridionale.epub",
            secret_dir / "cache.epub",
        )
        link_path = self.lib_dir / "lien_boucle"
        try:
            link_path.symlink_to(self.lib_dir)
        except OSError:
            pass
        crawler_excl = FolderCrawler(excluded_paths=[str(secret_dir)], follow_symlinks=False)
        found = crawler_excl.crawl(self.lib_dir, volume_id="vol-excl")
        self.assertEqual(len(found), 4)
        self.assertFalse(any("cache.epub" in d.path for d in found))

    # 24. Module 3 : validation des 8 requêtes d'acceptation exactes et requêtes invalides
    def test_module3_all_eight_acceptance_queries(self) -> None:
        corpus_dir = self.tmp_dir / "CorpusM3"
        build_epub_file(
            corpus_dir / "roman_a.epub",
            title="Souvenirs de Paris",
            authors=["Anne Lefèvre"],
            language="fr",
            publisher="Éditions Nord",
            publication_date="2024-02-10",
            isbn="9782000001015",
            chapters=[
                (
                    "Chapitre 1",
                    "<p>La nostalgie revient avec le temps qui passe. "
                    "Amour, solitude et enfance se mêlent sous le ciel de Paris.</p>",
                ),
                (
                    "Chapitre 2",
                    "<p>La liberté demeure précieuse. Un second passage parle encore de nostalgie et d'amour sans haine.</p>",
                ),
            ],
        )
        build_epub_file(
            corpus_dir / "roman_b.epub",
            title="Carnets de Passion",
            authors=["Marc Durand"],
            language="fr",
            publisher="Éditions Sud",
            publication_date="2024-06-20",
            isbn="9782000001022",
            chapters=[
                (
                    "Chapitre 1",
                    "<p>La passion et l'amour cohabitent parfois avec la haine dans un vieux théâtre.</p>",
                ),
            ],
        )
        LibraryIndexer(self.db).scan_and_index(corpus_dir, volume_id="vol-m3")
        engine = SearchEngine(self.db)

        q1 = engine.search(SearchQuery(raw_query="nostalgie", mode="all"))
        self.assertEqual(q1.total_results, 2)

        q2 = engine.search(SearchQuery(raw_query="le temps qui passe", mode="exact"))
        self.assertEqual(q2.total_results, 1)
        self.assertIn("Souvenirs de Paris", q2.hits[0].title)

        q3 = engine.search(SearchQuery(raw_query="amour solitude enfance", mode="all"))
        self.assertEqual(q3.total_results, 1)

        q4 = engine.search(SearchQuery(raw_query="amour AND solitude", mode="boolean"))
        self.assertEqual(q4.total_results, 1)

        q5 = engine.search(SearchQuery(raw_query="amour OR passion", mode="boolean"))
        self.assertEqual(q5.total_results, 3)

        # Seul le chapitre 1 de roman_a ne contient pas le mot « haine » (ch. 2 dit « sans haine » et roman_b contient « haine »)
        q6 = engine.search(SearchQuery(raw_query="amour NOT haine", mode="boolean"))
        self.assertEqual(q6.total_results, 1)
        self.assertEqual(q6.hits[0].chapter_order, 1)
        self.assertNotIn("haine", q6.hits[0].plain_excerpt.lower())

        q7 = engine.search(SearchQuery(raw_query="liberte", mode="all"))
        self.assertEqual(q7.total_results, 1)
        self.assertIn("<mark>liberté</mark>", q7.hits[0].snippet_html.lower())

        # "Paris" figure dans le titre du livre (les 2 chapitres de roman_a) et dans le texte du chapitre 1
        q8 = engine.search(SearchQuery(raw_query="Paris", mode="all"))
        self.assertEqual(q8.total_results, 2)
        self.assertTrue(all("Souvenirs de Paris" in h.title for h in q8.hits))
        self.assertIn("<mark>paris</mark>", q8.hits[0].snippet_html.lower())

        # Requêtes invalides / vides : aucun crash SQLite
        for bad in ("", "   ", "AND OR NOT", '"""', "***"):
            res = engine.search(SearchQuery(raw_query=bad, mode="boolean"))
            self.assertEqual(res.total_results, 0)

    # 25. Module 5 : navigation sur toutes les occurrences dans un chapitre sans re-recherche FTS5
    def test_module5_chapter_occurrences_navigation(self) -> None:
        from epub_explorer.text_processor import find_chapter_occurrences

        text = (
            "Première mention de la liberté ici. "
            + ("Phrase intermédiaire très neutre. " * 12)
            + "Deuxième apparition de liberte au milieu du chapitre. "
            + ("Autre segment neutre sans mot clé. " * 12)
            + "Troisième évocation finale de LIBERTÉ."
        )
        items = find_chapter_occurrences(text, ["liberte"], max_length=120)
        self.assertEqual(len(items), 3)
        self.assertEqual([i["index"] for i in items], [1, 2, 3])
        self.assertTrue(all(i["total"] == 3 for i in items))
        self.assertIn('<mark class="occ-active">liberté</mark>', str(items[0]["snippet_html"]))
        self.assertIn('<mark class="occ-active">liberte</mark>', str(items[1]["snippet_html"]))
        self.assertIn('<mark class="occ-active">LIBERTÉ</mark>', str(items[2]["snippet_html"]))

    # 26. Module 7 : filtres dossier, volume/disque, tri et doublons exposés
    def test_module7_folder_volume_sort_and_duplicates_filters(self) -> None:
        dup_dir = self.lib_dir / "Doublons"
        dup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            self.lib_dir / "Histoire" / "Carnets d'architecture méridionale.epub",
            dup_dir / "copie.epub",
        )
        LibraryIndexer(self.db).scan_and_index(self.lib_dir / "Histoire", volume_id="vol-hist")
        LibraryIndexer(self.db).scan_and_index(self.lib_dir / "Essays", volume_id="vol-ess")
        LibraryIndexer(self.db).scan_and_index(dup_dir, volume_id="vol-dup")

        self.assertIn("vol-hist", self.db.list_indexed_volumes())
        self.assertIn("vol-dup", self.db.list_indexed_volumes())
        folders = self.db.list_indexed_folders()
        self.assertTrue(any(f.endswith("Histoire") for f in folders))
        self.assertTrue(any(f.endswith("Doublons") for f in folders))

        by_vol = self.db.list_books_paginated(volume_filter="vol-ess", page=1, page_size=20)
        self.assertEqual(by_vol["total"], 1)

        by_folder = self.db.list_books_paginated(folder_filter="Doublons", page=1, page_size=20)
        self.assertEqual(by_folder["total"], 1)

        dups = self.db.list_books_paginated(duplicates_only=True, page=1, page_size=20)
        self.assertEqual(dups["total"], 1)
        self.assertEqual(dups["books"][0]["location_count"], 2)

        by_author = self.db.list_books_paginated(sort_by="authors", sort_dir="asc", page=1, page_size=20)
        authors_list = [b["authors"] for b in by_author["books"]]
        self.assertEqual(authors_list, sorted(authors_list, key=str.lower))

    # 27. Module 8 : reprise après plantage avec ligne bloquée en 'processing'
    def test_module8_scan_queue_stale_processing_recovery(self) -> None:
        indexer = LibraryIndexer(self.db, batch_size=2)
        partial = indexer.scan_and_index(self.lib_dir, volume_id="vol-crash", max_items=1)
        self.assertEqual(partial.pending_queue_count, 3)
        scan_id = int(partial.scan_history_id)

        # Simuler un crash en laissant une ligne bloquée à 'processing'
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE scan_queue
                SET status = 'processing'
                WHERE id = (SELECT id FROM scan_queue WHERE scan_history_id = ? AND status = 'pending' LIMIT 1);
                """,
                (scan_id,),
            )

        q_mid = self.db.get_scan_queue_summary(scan_id)
        self.assertEqual(q_mid["processing"], 1)
        self.assertEqual(q_mid["pending"], 2)

        resumed = indexer.resume_scan(scan_id, batch_size=2)
        self.assertEqual(resumed.status, "completed")
        self.assertEqual(resumed.pending_queue_count, 0)
        self.assertEqual(self.db.get_stats()["books_count"], 4)

    # 28. Module 9 : sauvegarde/restauration sur copie préserve favoris, historique, emplacements et erreurs
    def test_module9_backup_restore_preserves_all_user_data(self) -> None:
        from epub_explorer.models import ScanError

        indexer = LibraryIndexer(self.db)
        s = indexer.scan_and_index(self.lib_dir, volume_id="vol-m9")
        book_id = int(self.db.list_books()[0]["id"])
        ch_id = int(self.db.get_book_chapters(book_id)[0]["id"])
        self.db.record_reading_position(book_id, ch_id, 0.73, is_finished=True)
        self.db.add_favorite(book_id, ch_id, "Citation importante à conserver.")
        self.db.record_scan_errors(s.scan_history_id, [ScanError("/tmp/bad.epub", "ZIP invalide", "indexing")])

        backup_file = self.tmp_dir / "full_backup.db"
        self.db.backup_to(backup_file)

        # Restaurer sur une nouvelle base copie sans toucher la base courante
        restored_path = self.tmp_dir / "restored_copy.db"
        restored_db = DatabaseManager(restored_path)
        try:
            safety = restored_db.restore_from(backup_file)
            self.assertTrue(safety.exists())
            ok, msg = restored_db.check_integrity()
            self.assertTrue(ok, msg)
            self.assertEqual(restored_db.get_stats()["books_count"], 4)
            self.assertEqual(len(restored_db.list_favorites()), 1)
            self.assertEqual(restored_db.list_favorites()[0]["passage"], "Citation importante à conserver.")
            hist = restored_db.list_reading_history()
            self.assertEqual(len(hist), 1)
            self.assertAlmostEqual(float(hist[0]["reading_position"]), 0.73, places=2)
            self.assertEqual(hist[0]["is_finished"], 1)
            self.assertEqual(len(restored_db.list_scan_errors()), 1)
        finally:
            restored_db.close()


if __name__ == "__main__":
    unittest.main()
