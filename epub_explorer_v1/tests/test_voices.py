"""Voix Piper : multi-locuteurs, catalogue, téléchargement sûr, mémorisation par langue."""

import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from epub_explorer import tts_engine, voice_catalog  # noqa: E402
from epub_explorer.config import AppConfig, ConfigManager  # noqa: E402
from epub_explorer.tts_engine import (  # noqa: E402
    build_piper_command,
    discover_local_voices,
    piper_model_info,
)


def _write_voice(folder: Path, name: str, config: dict | None, size: int = 2_000_000) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    model = folder / f"{name}.onnx"
    model.write_bytes(b"\0" * size)
    if config is not None:
        Path(str(model) + ".json").write_text(json.dumps(config), encoding="utf-8")
    return model


class VoiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="epub_voices_"))
        self.user_dir = self.tmp / "epub-explorer" / "voices"
        self.shared_dir = self.tmp / "LibreLector" / "voices"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


class MultiSpeakerTests(VoiceTestCase):
    def test_model_info_and_one_voice_per_speaker(self) -> None:
        model = _write_voice(
            self.user_dir,
            "fr_FR-upmc-medium",
            {"audio": {"sample_rate": 22050}, "num_speakers": 2,
             "speaker_id_map": {"pierre": 1, "jessica": 0}, "language": {"code": "fr_FR"}},
        )
        info = piper_model_info(model)
        self.assertEqual(info.num_speakers, 2)
        self.assertEqual(info.speakers, (("jessica", 0), ("pierre", 1)))
        self.assertEqual(info.language, "fr_FR")

        with patch.object(tts_engine, "VOICE_DIRS", ()), \
                patch.object(tts_engine, "find_piper_binary", return_value="/usr/bin/piper"), \
                patch.object(tts_engine, "find_audio_player", return_value=["aplay"]), \
                patch.object(tts_engine.shutil, "which", return_value=None):
            voices = discover_local_voices(extra_dirs=[self.user_dir])
        self.assertEqual([v.speaker_id for v in voices], [0, 1])
        self.assertIn("Jessica", voices[0].label)
        self.assertIn("Pierre", voices[1].label)
        self.assertNotEqual(voices[0].id, voices[1].id)

        cmd = build_piper_command("piper", str(model), 1.0, voices[1].speaker_id)
        self.assertEqual(cmd[-2:], ["--speaker", "1"])
        self.assertNotIn("--speaker", build_piper_command("piper", str(model), 1.0))

    def test_huge_speaker_sets_are_capped(self) -> None:
        _write_voice(
            self.user_dir,
            "en_US-libritts_r-medium",
            {"audio": {"sample_rate": 22050}, "num_speakers": 904,
             "speaker_id_map": {str(1000 + i): i for i in range(904)}},
        )
        with patch.object(tts_engine, "VOICE_DIRS", ()), \
                patch.object(tts_engine, "find_piper_binary", return_value="/usr/bin/piper"), \
                patch.object(tts_engine, "find_audio_player", return_value=["aplay"]), \
                patch.object(tts_engine.shutil, "which", return_value=None):
            voices = discover_local_voices(extra_dirs=[self.user_dir])
        self.assertEqual(len(voices), tts_engine.MAX_LISTED_SPEAKERS)

    def test_missing_or_broken_config_falls_back(self) -> None:
        model = _write_voice(self.user_dir, "de_DE-x-low", None)
        self.assertEqual(piper_model_info(model).sample_rate, 22050)
        Path(str(model) + ".json").write_text("{pas du json", encoding="utf-8")
        self.assertEqual(piper_model_info(model).num_speakers, 1)


class CatalogTests(VoiceTestCase):
    def test_catalog_entries_are_well_formed(self) -> None:
        names = [c.name for c in voice_catalog.CATALOG]
        self.assertEqual(len(names), len(set(names)))
        for c in voice_catalog.CATALOG:
            model_url, config_url = c.urls()
            self.assertTrue(model_url.startswith(voice_catalog.VOICES_BASE_URL))
            self.assertTrue(config_url.endswith(".onnx.json"))
            self.assertIn(c.tier, {"x_low", "low", "medium", "high"})
            self.assertIn(c.lang, voice_catalog.LANGUAGE_NAMES)
        self.assertTrue({"fr", "en", "de", "es", "it"} <= {c.lang for c in voice_catalog.CATALOG})

    def test_installed_inventory_and_shared_voices(self) -> None:
        _write_voice(self.user_dir, "en_US-lessac-high", {"audio": {"sample_rate": 22050}})
        _write_voice(self.shared_dir, "fr_FR-siwis-medium", {"audio": {"sample_rate": 22050}})
        _write_voice(self.user_dir, "de_DE-kerstin-low", {"audio": {"sample_rate": 16000}})
        with patch.object(voice_catalog, "USER_VOICE_DIR", self.user_dir):
            inventory = voice_catalog.installed_voices([self.user_dir, self.shared_dir])
            by_name = {v.name: v for v in inventory}
            self.assertEqual(inventory[0].name, "fr_FR-siwis-medium")  # français en tête
            self.assertFalse(by_name["fr_FR-siwis-medium"].deletable)  # partagée avec LibreLector
            self.assertTrue(by_name["en_US-lessac-high"].deletable)
            self.assertEqual(by_name["de_DE-kerstin-low"].sample_rate, 16000)
        siwis = next(c for c in voice_catalog.CATALOG if c.name == "fr_FR-siwis-medium")
        self.assertTrue(voice_catalog.is_installed(siwis, [self.user_dir, self.shared_dir]))

    def test_only_hugging_face_https_is_allowed(self) -> None:
        for bad in ("http://huggingface.co/x", "https://evil.example/x", "https://huggingface.co.evil.example/x", "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                voice_catalog._check_url(bad)
        voice_catalog._check_url("https://huggingface.co/rhasspy/piper-voices/resolve/main/x.onnx")
        voice_catalog._check_url("https://us.aws.cdn.hf.co/xet-bridge-us/abc")


class DownloadTests(VoiceTestCase):
    voice = voice_catalog.CatalogVoice("it/it_IT/paola/medium/it_IT-paola-medium", "Italie", 1, 22050)

    def _fake_fetch(self, payloads: dict, cancel_after_config: bool = False):
        def fetch(url, dest, max_bytes, on_bytes, cancel, timeout):
            voice_catalog._check_url(url)
            data = payloads[url.rsplit(".", 1)[-1]]
            Path(dest).write_bytes(data)
            on_bytes(len(data))
            if cancel_after_config and url.endswith(".json"):
                cancel.set()
            if cancel.is_set():
                raise voice_catalog.DownloadCancelled()
        return fetch

    def test_download_writes_both_files_atomically(self) -> None:
        payloads = {"json": json.dumps({"audio": {"sample_rate": 22050}}).encode(), "onnx": b"\1" * 1_500_000}
        seen = []
        with patch.object(voice_catalog, "_fetch", self._fake_fetch(payloads)):
            path = voice_catalog.download_voice(self.voice, self.user_dir, progress=lambda d, t: seen.append(d))
        self.assertEqual(path, self.user_dir / "it_IT-paola-medium.onnx")
        self.assertTrue(Path(str(path) + ".json").is_file())
        self.assertEqual(sorted(p.name for p in self.user_dir.iterdir()), ["it_IT-paola-medium.onnx", "it_IT-paola-medium.onnx.json"])
        self.assertTrue(seen and seen[-1] > 1_500_000)

    def test_cancel_or_invalid_data_leaves_nothing_behind(self) -> None:
        payloads = {"json": json.dumps({"audio": {}}).encode(), "onnx": b"\1" * 1_500_000}
        with patch.object(voice_catalog, "_fetch", self._fake_fetch(payloads, cancel_after_config=True)):
            with self.assertRaises(voice_catalog.DownloadCancelled):
                voice_catalog.download_voice(self.voice, self.user_dir, cancel=threading.Event())
        self.assertEqual(list(self.user_dir.iterdir()), [])

        bad = {"json": b"[]", "onnx": b"\1" * 1_500_000}
        with patch.object(voice_catalog, "_fetch", self._fake_fetch(bad)):
            with self.assertRaises(ValueError):
                voice_catalog.download_voice(self.voice, self.user_dir)
        self.assertEqual(list(self.user_dir.iterdir()), [])

        truncated = {"json": json.dumps({"audio": {}}).encode(), "onnx": b"\1" * 10}
        with patch.object(voice_catalog, "_fetch", self._fake_fetch(truncated)):
            with self.assertRaises(ValueError):
                voice_catalog.download_voice(self.voice, self.user_dir)
        self.assertEqual(list(self.user_dir.iterdir()), [])


class ConfigTests(VoiceTestCase):
    def test_voice_preferences_round_trip_and_corruption(self) -> None:
        manager = ConfigManager(self.tmp / "settings.json")
        cfg = AppConfig()
        cfg.tts_voice_by_lang["en"] = "piper:/x/en_US-ryan-high.onnx"
        cfg.tts_speed_by_lang["en"] = 1.25
        cfg.ui_theme = "dark"
        manager.save(cfg)
        loaded = manager.load()
        self.assertEqual(loaded.tts_voice_by_lang, {"en": "piper:/x/en_US-ryan-high.onnx"})
        self.assertEqual(loaded.tts_speed_by_lang, {"en": 1.25})
        self.assertEqual(loaded.ui_theme, "dark")

        raw = json.loads((self.tmp / "settings.json").read_text(encoding="utf-8"))
        raw.update({"tts_voice_by_lang": ["cassé"], "ui_theme": "fluo", "workspace_state": 3})
        (self.tmp / "settings.json").write_text(json.dumps(raw), encoding="utf-8")
        broken = manager.load()
        self.assertEqual(broken.tts_voice_by_lang, {})
        self.assertEqual(broken.ui_theme, "system")
        self.assertEqual(broken.workspace_state, {})


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    HAS_QT = True
except Exception:  # pragma: no cover - PySide6 absent
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "PySide6 requis")
class ReaderVoicePreferenceTests(VoiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        from epub_explorer.ui.reader_widget import register_epub_url_scheme

        register_epub_url_scheme()  # avant toute QApplication, comme au démarrage de l'application
        self.app = QApplication.instance() or QApplication([])
        from epub_explorer.database import DatabaseManager

        self.db = DatabaseManager(str(self.tmp / "lib.db"))

    def _voices(self):
        mk = lambda name, lang, tier: tts_engine.TTSVoice(  # noqa: E731
            id=f"piper:/v/{name}", label=name, engine="piper", lang=lang, quality="enhanced",
            model_path=f"/v/{lang.replace('-', '_')}-{name}-{tier}.onnx",
        )
        return [mk("lessac", "en-US", "high"), mk("ryan", "en-US", "high"), mk("alba", "en-GB", "medium"),
                mk("siwis", "fr-FR", "medium"), mk("faber", "pt-BR", "medium")]

    def test_language_from_book_and_remembered_voice_and_speed(self) -> None:
        from epub_explorer.ui.reader_widget import ReaderWidget

        manager = ConfigManager(self.tmp / "settings.json")
        cfg = AppConfig()
        with patch("epub_explorer.ui.reader_widget.discover_local_voices", return_value=self._voices()):
            reader = ReaderWidget(self.db, config=cfg, config_manager=manager)
        try:
            # Langues : usuelles + portugais (voix installée), puis « Toutes »
            codes = [reader.tts_lang_combo.itemData(i) for i in range(reader.tts_lang_combo.count())]
            self.assertEqual(codes, ["fr", "en", "es", "de", "it", "pt", "all"])

            for raw, expected in (("en-US", "en"), ("fre", "fr"), ("ger", "de"), ("English", "en"), ("", ""), ("x", "")):
                self.assertEqual(reader.book_language_code(raw), expected)

            reader._apply_book_language("en-GB")
            self.assertEqual(reader.tts_lang_combo.currentData(), "en")
            self.assertEqual(reader._current_voice().label, "lessac")  # high préférée

            ryan = reader.tts_voice_combo.findText("ryan")
            reader.tts_voice_combo.setCurrentIndex(ryan)
            reader.tts_speed_combo.setCurrentIndex(reader.tts_speed_combo.findData(1.25))
            self.assertEqual(manager.load().tts_voice_by_lang["en"], "piper:/v/ryan")
            self.assertEqual(manager.load().tts_speed_by_lang["en"], 1.25)

            reader._apply_book_language("fr")
            self.assertEqual(reader._current_voice().label, "siwis")
            reader._apply_book_language("en")
            self.assertEqual(reader._current_voice().label, "ryan")
            self.assertEqual(reader._current_speed(), 1.25)

            cfg.tts_auto_language = False
            reader._apply_book_language("fr")
            self.assertEqual(reader.tts_lang_combo.currentData(), "en")
        finally:
            reader.close()
            reader.deleteLater()


if __name__ == "__main__":
    unittest.main()
