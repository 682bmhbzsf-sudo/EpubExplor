"""Lecture fluide des EPUB convertis depuis un PDF : une ligne visuelle par bloc."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from epub_explorer.text_processor import extract_text_from_html  # noqa: E402
from epub_explorer.tts_engine import split_sentences  # noqa: E402

# Structure produite par pdf2htmlEX : chaque ligne (voire chaque exposant) est un <div> positionné.
PDF_LAYOUT_XHTML = (
    '<html xmlns="http://www.w3.org/1999/xhtml"><body><div id="page-container">'
    '<div class="t">V</div><div class="t">e</div><div class="t">n</div><div class="t">t</div>'
    '<div class="t">La longue histoire des climats</div><div class="t">—</div>'
    '<div class="t">Jusqu’au XIV</div><div class="t">e</div><div class="t">siècle</div>'
    '<div class="t">Un continent montagneux au pôle Sud</div>'
    '<div class="t">Il y a 50 millions d’années, il fait chaud. Ensuite,</div>'
    '<div class="t">l’existence de vastes calottes glaciaires résulte de</div>'
    '<div class="t">conditions géographiques réunies au Quaternaire. Vers</div>'
    '<div class="t">34 millions d’années, le froid arrive. Des vents violents d’ouest (40</div>'
    '<div class="t">es</div><div class="t">rugissants) isolent le continent. La chaleur reçue sur</div>'
    '<div class="t">Terre. Milanković a calculé trois cycles</div>'
    '<div class="t">\ue0ac: l’excentricité, l’inclinaison et la précession.</div>'
    '<div class="t">Banquise permanente</div>'
    "</div></body></html>"
).encode("utf-8")


class PdfLayoutSentenceTests(unittest.TestCase):
    def setUp(self) -> None:
        text, _ = extract_text_from_html(PDF_LAYOUT_XHTML)
        self.sentences = split_sentences(text)
        self.texts = [s.text for s in self.sentences]

    def test_lines_are_merged_into_whole_sentences(self) -> None:
        self.assertIn("Il y a 50 millions d’années, il fait chaud.", self.texts)
        self.assertIn(
            "Ensuite, l’existence de vastes calottes glaciaires résulte de "
            "conditions géographiques réunies au Quaternaire.",
            self.texts,
        )
        self.assertIn("Vers 34 millions d’années, le froid arrive.", self.texts)
        self.assertIn("La chaleur reçue sur Terre.", self.texts)
        self.assertIn(
            "Milanković a calculé trois cycles : l’excentricité, l’inclinaison et la précession.",
            self.texts,
        )

    def test_detached_superscripts_are_glued(self) -> None:
        self.assertIn("Jusqu’au XIVe siècle", self.texts)
        self.assertIn("Des vents violents d’ouest (40es rugissants) isolent le continent.", self.texts)

    def test_headings_and_letter_labels_stay_apart(self) -> None:
        self.assertIn("La longue histoire des climats", self.texts)
        self.assertIn("Un continent montagneux au pôle Sud", self.texts)
        self.assertIn("Banquise permanente", self.texts)
        self.assertFalse(any("V e n" in t for t in self.texts))

    def test_highlight_uses_first_visible_fragment(self) -> None:
        sent = next(s for s in self.sentences if s.text.startswith("Ensuite,"))
        self.assertEqual(sent.highlight_text, "Ensuite,")
        whole = next(s for s in self.sentences if s.text.startswith("Il y a 50"))
        self.assertEqual(whole.highlight_text, whole.text)

    def test_regular_paragraphs_are_not_merged(self) -> None:
        text = (
            "Chapitre premier\n\nLe matin se leva sur la vallée.\n\n"
            "« Partons », dit-elle.\n\n2.2.3\n\nLe compartiment plasmatique\n\n"
            "Abréviations\n\n12 juin"
        )
        self.assertEqual(
            [s.text for s in split_sentences(text)],
            [
                "Chapitre premier",
                "Le matin se leva sur la vallée.",
                "« Partons », dit-elle.",
                "2.2.3",
                "Le compartiment plasmatique",
                "Abréviations",
                "12 juin",
            ],
        )


if __name__ == "__main__":
    unittest.main()
