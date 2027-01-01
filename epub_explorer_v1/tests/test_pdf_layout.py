"""Ordre de lecture des pages pdf2htmlEX et surlignage de la phrase entière."""

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from epub_explorer.pdf_layout import is_pdf2htmlex_page, parse_layout_css, reading_order_text  # noqa: E402
from epub_explorer.tts_engine import locate_sentence, split_sentences, text_skeleton  # noqa: E402

CSS = """
.m0{transform:matrix(0.25,0,0,0.25,0,0);}
.m1{transform:matrix(0.2,0.15,-0.15,0.2,0,0);}
.x0{left:72px;}.x1{left:470px;}.x2{left:98px;}.x3{left:300px;}.x4{left:560px;}.x5{left:240px;}.x6{left:620px;}
.y0{bottom:1115px;}.y1{bottom:980px;}.y2{bottom:955px;}.y3{bottom:937px;}.y4{bottom:918px;}.y5{bottom:900px;}
.y6{bottom:725px;}.y7{bottom:500px;}.y8{bottom:60px;}.y9{bottom:45px;}.y10{bottom:920px;}.ya{bottom:30px;}
.fs0{font-size:68px;}.fs1{font-size:184px;}.fs2{font-size:77px;}.fs3{font-size:50px;}.fs4{font-size:40px;}
"""


def line(x: str, y: str, fs: str, text: str, m: str = "m0") -> str:
    return f'<div class="t {m} {x} h0 {y} ff1 {fs} fc0">{text}</div>'


PAGE = (
    '<html xmlns="http://www.w3.org/1999/xhtml"><head><link href="style.css" rel="stylesheet"/></head>'
    '<body><div id="page-container"><div class="pf w0 h0"><div class="pc">'
    # Étiquettes de carte, lettres isolées et texte tourné, placés AVANT le texte dans le flux
    + line("x3", "y7", "fs3", "Moscou")
    + line("x4", "y7", "fs3", "P") + line("x4", "y6", "fs3", "a")
    + line("x3", "y6", "fs2", "Texte tourné qui ne doit jamais être lu à voix haute ici", m="m1")
    # Colonne de droite d'abord dans le flux interne du PDF
    + line("x1", "y1", "fs2", "Le Quaternaire : une alternance")
    + line("x1", "y2", "fs0", "Il y a 3 millions d’années, les inlandsis naissent dans")
    + line("x1", "y3", "fs0", "l’hémisphère Nord. Ces alternances sont commandées par")
    + line("x1", "y4", "fs0", "la chaleur reçue sur Terre selon trois cycles connus.")
    # Colonne de gauche, avec un exposant sur la même ligne
    + line("x0", "y1", "fs2", "Un continent montagneux au pôle Sud")
    + line("x0", "y2", "fs0", "Il y a 50 millions d’années, il fait chaud. Ensuite,")
    + line("x0", "y3", "fs0", "l’existence de vastes calottes glaciaires résulte de")
    + line("x0", "y4", "fs0", "conditions réunies au Quaternaire. Des vents d’ouest (40")
    + line("x5", "y10", "fs4", "es")
    + line("x2", "y5", "fs0", "rugissants) isolent le continent englacé depuis longtemps.")
    # Titre pleine largeur placé APRÈS le texte dans le flux
    + line("x0", "y0", "fs1", "Le temps des glaciations")
    # Note de bas de page en petits caractères et légende de carte
    + line("x0", "y8", "fs4", "* Inlandsis : vaste glacier continental qui recouvre un territoire entier.")
    + line("x6", "y9", "fs4", "Banquise permanente")
    + line("x6", "ya", "fs4", "Terres émergées")
    + "</div></div></div></body></html>"
).encode("utf-8")


class ReadingOrderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertTrue(is_pdf2htmlex_page(PAGE))
        self.text = reading_order_text(PAGE, parse_layout_css([CSS])) or ""
        self.sentences = [s.text for s in split_sentences(self.text)]

    def test_title_then_left_column_then_right_column(self) -> None:
        order = [
            "Le temps des glaciations",
            "Un continent montagneux au pôle Sud",
            "Il y a 50 millions d’années, il fait chaud.",
            "Ensuite, l’existence de vastes calottes glaciaires résulte de conditions réunies au Quaternaire.",
            "Des vents d’ouest (40es rugissants) isolent le continent englacé depuis longtemps.",
            "Le Quaternaire : une alternance",
            "Il y a 3 millions d’années, les inlandsis naissent dans l’hémisphère Nord.",
            "Ces alternances sont commandées par la chaleur reçue sur Terre selon trois cycles connus.",
        ]
        positions = [self.sentences.index(s) for s in order]
        self.assertEqual(positions, sorted(positions), self.sentences)

    def test_labels_letters_and_rotated_text_are_skipped(self) -> None:
        for noise in ("Moscou", "Texte tourné", "Banquise permanente", "Terres émergées"):
            self.assertNotIn(noise, self.text)
        self.assertFalse(any(len(s) <= 2 for s in self.sentences))

    def test_footnote_is_read_after_the_body(self) -> None:
        self.assertEqual(
            self.sentences[-1], "* Inlandsis : vaste glacier continental qui recouvre un territoire entier."
        )

    def test_not_a_pdf_page(self) -> None:
        self.assertFalse(is_pdf2htmlex_page(b"<html><body><p>Texte</p></body></html>"))
        self.assertIsNone(reading_order_text(b"<html><body></body></html>", {}))


class LocateSentenceTests(unittest.TestCase):
    def test_skeleton_ignores_spacing_and_punctuation(self) -> None:
        self.assertEqual(text_skeleton("L’été, 40es !")[0], "lété40es")

    def test_sentence_spanning_blocks_and_duplicates(self) -> None:
        page = "Ensuite,\nl’existence de vastes\ncalottes. Fin. Ensuite, l’existence de vastes calottes."
        sentence = "Ensuite, l’existence de vastes calottes."
        first = locate_sentence(page, sentence, hint_ratio=0.0)
        self.assertEqual(page[first[0]:first[1]], "Ensuite,\nl’existence de vastes\ncalottes")
        second = locate_sentence(page, sentence, hint_ratio=0.0, after=first[1])
        self.assertGreater(second[0], first[1])
        nearest_end = locate_sentence(page, sentence, hint_ratio=1.0)
        self.assertEqual(nearest_end, second)
        self.assertIsNone(locate_sentence(page, "Phrase absente de la page."))
        # Repli sur le début de la phrase si la fin diffère
        partial = locate_sentence(page, "Ensuite, l’existence de vastes calottes. Fin. Ensuite, tout autre chose.")
        self.assertEqual(partial[0], 0)


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication

    HAS_WEBENGINE = True
except Exception:  # pragma: no cover
    HAS_WEBENGINE = False


@unittest.skipUnless(HAS_WEBENGINE, "Qt WebEngine requis")
class IsolatedWorldHighlightTests(unittest.TestCase):
    def test_whole_sentence_highlight_without_page_javascript(self) -> None:
        from epub_explorer.ui.reader_widget import TTS_HIGHLIGHT_JS, register_epub_url_scheme

        register_epub_url_scheme()  # avant toute QApplication, comme au démarrage de l'application
        app = QApplication.instance() or QApplication([])
        view = QWebEngineView()
        view.page().settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, False)
        results: dict = {}

        def run(script: str, key: str, then=None) -> None:
            def done(value):
                results[key] = value
                if then:
                    then()
            view.page().runJavaScript(script, QWebEngineScript.ScriptWorldId.ApplicationWorld, done)

        def read_back() -> None:
            run(
                "(function(){const h=CSS.highlights.get('ee-tts');let t='';"
                "if(h){for(const r of h)t+=r.toString();}return t.replace(/\\s+/g,' ')+'|'+document.title;})()",
                "text",
                app.quit,
            )

        def on_loaded(_ok: bool) -> None:
            sentence = "Ensuite, l’existence de vastes calottes glaciaires."
            run(TTS_HIGHLIGHT_JS % (repr(sentence), "0", "false"), "ok", read_back)

        view.loadFinished.connect(on_loaded)
        view.setHtml(
            "<html><head><title>T</title></head><body><div>Il fait chaud. Ensuite,</div>"
            "<div>l’existence de vastes</div><div>calottes glaciaires.</div>"
            "<script>document.title='SCRIPT DU LIVRE'</script></body></html>",
            QUrl("epub://test/page.xhtml"),
        )
        QTimer.singleShot(15000, app.quit)
        app.exec()
        view.deleteLater()

        self.assertIs(results.get("ok"), True)
        text, title = results.get("text", "|").rsplit("|", 1)
        # Range.toString() colle les blocs : la plage couvre les trois <div>, de « Ensuite » à « glaciaires »
        self.assertEqual(text, "Ensuite,l’existence de vastescalottes glaciaires")
        self.assertEqual(title, "T")  # le script du livre ne s'est pas exécuté


if __name__ == "__main__":
    unittest.main()
