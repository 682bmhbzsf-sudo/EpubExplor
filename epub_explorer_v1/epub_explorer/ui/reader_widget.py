"""Lecteur EPUB intégré sécurisé (Qt WebEngine `epub://`, repli QTextBrowser) + Lecture audio TTS locale.

- JavaScript reste désactivé, les requêtes réseau distantes sont bloquées et aucun
  accès arbitraire aux fichiers locaux n'est autorisé.
- Le schéma `epub://` diffuse directement chapitres, CSS, polices, SVG et images
  depuis l'archive ZIP sans la limite de 2 Mo de QWebEngineView.setHtml().
- La lecture audio hors ligne réutilise l'approche LibreLector : Piper TTS (voix neuronales
  `.onnx`), Speech Dispatcher (`spd-say`) et eSpeak NG, avec sélection automatique de la
  meilleure voix française et surlignage synchronisé phrase par phrase en temps réel.
"""

from __future__ import annotations

import html
import json
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QBuffer, QIODevice, QSize, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QResizeEvent, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig, ConfigManager
from ..database import DatabaseManager
from ..reader_service import EpubReaderService
from ..search_engine import compile_fts_query
from ..text_processor import find_chapter_occurrences
from .flow_layout import FlowLayout, flow_widget
from .theme import token
from .widgets import set_button_icon, tool_button, tool_group
from ..tts_engine import (
    LocalTTSPlayer,
    Sentence,
    TTSVoice,
    discover_local_voices,
    locate_sentence,
    pick_best_voice,
    split_sentences,
)
from ..voice_catalog import LANGUAGE_NAMES

EPUB_SCHEME = b"epub"
EPUB_SCHEME_STR = "epub"

# Surlignage de la phrase lue, exécuté dans le monde isolé ApplicationWorld de Qt WebEngine :
# le JavaScript du livre reste désactivé (JavascriptEnabled ne concerne que le MainWorld), seul ce
# script de l'application lit le DOM. La phrase est retrouvée par son « squelette » (lettres et
# chiffres en minuscules) pour traverser les blocs d'une page issue d'un PDF, puis surlignée en
# entier avec l'API CSS Custom Highlight, sans modifier le document.
TTS_HIGHLIGHT_JS = r"""
(function (sentence, ratio, clear) {
  try {
    if (!window.CSS || !CSS.highlights || typeof Highlight === 'undefined') return false;
    if (clear) { CSS.highlights.delete('ee-tts'); window.__eeLast = -1; return true; }
    const isWord = (ch) => /[\p{L}\p{N}]/u.test(ch);
    const body = document.body;
    if (!body) return false;
    let idx = window.__eeIndex;
    if (!idx || idx.doc !== document || idx.len !== body.textContent.length) {
      const nodes = [], skel = [], map = [];
      const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT, {
        acceptNode(n) {
          const el = n.parentElement;
          if (!el || el.closest('script,style,title,noscript')) return NodeFilter.FILTER_REJECT;
          return NodeFilter.FILTER_ACCEPT;
        }
      });
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const data = n.data, ni = nodes.length;
        nodes.push(n);
        for (let i = 0; i < data.length; i++) {
          const ch = data[i];
          if (isWord(ch)) { skel.push(ch.toLowerCase()[0]); map.push(ni, i); }
        }
      }
      idx = window.__eeIndex = { doc: document, len: body.textContent.length, nodes, skel: skel.join(''), map };
      window.__eeLast = -1;
      if (!window.__eeSheet || window.__eeSheet.doc !== document) {
        const sheet = new CSSStyleSheet();
        sheet.replaceSync('::highlight(ee-tts){background-color:#FDE68A;color:#111827;}');
        document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
        window.__eeSheet = { doc: document };
      }
    }
    let needle = '';
    for (const ch of sentence) if (isWord(ch)) needle += ch.toLowerCase()[0];
    if (needle.length < 2) return false;
    const hay = idx.skel;
    for (const probe of [needle, needle.slice(0, 40)]) {
      const starts = [];
      for (let p = hay.indexOf(probe); p !== -1; p = hay.indexOf(probe, p + 1)) starts.push(p);
      if (!starts.length) continue;
      const last = window.__eeLast ?? -1;
      const target = ratio * hay.length;
      const next = starts.find((st) => st >= last);
      const start = (last >= 0 && next !== undefined) ? next
        : starts.reduce((a, b) => Math.abs(b - target) < Math.abs(a - target) ? b : a);
      const end = Math.min(start + needle.length, hay.length) - 1;
      const range = document.createRange();
      range.setStart(idx.nodes[idx.map[2 * start]], idx.map[2 * start + 1]);
      range.setEnd(idx.nodes[idx.map[2 * end]], idx.map[2 * end + 1] + 1);
      CSS.highlights.set('ee-tts', new Highlight(range));
      window.__eeLast = end + 1;
      const rect = range.getBoundingClientRect();
      const h = window.innerHeight || document.documentElement.clientHeight;
      if (rect.top < 48 || rect.bottom > h - 48) window.scrollBy(0, rect.top - h / 3);
      return true;
    }
    return false;
  } catch (e) { return false; }
})(%s, %s, %s)
"""

try:
    from PySide6.QtWebEngineCore import (  # type: ignore
        QWebEnginePage,
        QWebEngineProfile,
        QWebEngineScript,
        QWebEngineSettings,
        QWebEngineUrlRequestInfo,
        QWebEngineUrlRequestInterceptor,
        QWebEngineUrlRequestJob,
        QWebEngineUrlScheme,
        QWebEngineUrlSchemeHandler,
    )
    from PySide6.QtWebEngineWidgets import QWebEngineView  # type: ignore

    HAS_WEBENGINE = True
except ImportError:
    HAS_WEBENGINE = False


_SCHEME_REGISTERED = False


def register_epub_url_scheme() -> None:
    """Enregistre le schéma sécurisé `epub://` avant l'instanciation de QApplication."""
    global _SCHEME_REGISTERED
    if _SCHEME_REGISTERED or not HAS_WEBENGINE:
        return
    try:
        scheme = QWebEngineUrlScheme(EPUB_SCHEME)
        scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
        scheme.setFlags(
            QWebEngineUrlScheme.Flag.SecureScheme
            | QWebEngineUrlScheme.Flag.LocalScheme
            | QWebEngineUrlScheme.Flag.LocalAccessAllowed
        )
        QWebEngineUrlScheme.registerScheme(scheme)
        _SCHEME_REGISTERED = True
    except Exception:
        pass


class _ElidedLabel(QLabel):
    """QLabel qui tronque proprement le texte avec points de suspension sans écraser la barre d'outils."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(120)

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = text
        self.setToolTip(text)
        self._update_elided()

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        hint = super().minimumSizeHint()
        return QSize(120, hint.height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._update_elided()

    def _update_elided(self) -> None:
        metrics = self.fontMetrics()
        elided = metrics.elidedText(
            self._full_text,
            Qt.TextElideMode.ElideRight,
            max(80, self.width() - 4),
        )
        super().setText(elided)


if HAS_WEBENGINE:
    class _OfflineRequestInterceptor(QWebEngineUrlRequestInterceptor):
        """Bloque toute requête réseau externe et tout schéma autre que epub/data/about."""

        def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
            scheme = info.requestUrl().scheme().lower()
            if scheme not in {EPUB_SCHEME_STR, "data", "about", "blob"}:
                info.block(True)


    class _EpubSchemeHandler(QWebEngineUrlSchemeHandler):
        """Sert les ressources (XHTML, CSS, images, SVG, polices) directement depuis l'archive EPUB."""

        def __init__(self, service: EpubReaderService, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.service = service
            self._active_epub_path: Optional[str] = None
            self._active_book_id: Optional[int] = None
            self._font_size: int = 17
            self._theme: str = "paper"
            self._highlight_query: str = ""
            self._layout_mode: str = "auto"
            self.last_chapter_meta: Dict[str, object] = {}

        def configure(
            self,
            epub_path: Optional[str],
            book_id: Optional[int],
            font_size: int,
            theme: str,
            highlight_query: str,
            layout_mode: str,
        ) -> None:
            self._active_epub_path = epub_path
            self._active_book_id = book_id
            self._font_size = font_size
            self._theme = theme
            self._highlight_query = highlight_query
            self._layout_mode = layout_mode

        def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:
            url = job.requestUrl()
            host = url.host().lower()
            raw_path = url.path().lstrip("/")
            if not self._active_epub_path or host != f"book-{self._active_book_id}":
                job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
                return

            try:
                data, mime, meta = self.service.read_archive_resource(
                    self._active_epub_path,
                    raw_path,
                    font_size=self._font_size,
                    theme=self._theme,
                    highlight_query=self._highlight_query,
                    layout_mode=self._layout_mode,
                )
                if meta:
                    self.last_chapter_meta = meta
            except ValueError:
                job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
                return
            except FileNotFoundError:
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
                return
            except Exception:
                job.fail(QWebEngineUrlRequestJob.Error.RequestFailed)
                return

            buf = QBuffer(job)
            buf.setData(data)
            buf.open(QIODevice.OpenModeFlag.ReadOnly)
            clean_mime = mime.split(";", 1)[0].strip().encode("ascii")
            job.reply(clean_mime, buf)


    class _SandboxedEpubPage(QWebEnginePage):
        """Autorise la navigation interne `epub://` / `data:` / `about:` et signale les liens inter-chapitres."""

        chapter_link_clicked = Signal(str)

        def acceptNavigationRequest(self, url: QUrl, nav_type: object, is_main_frame: bool) -> bool:
            scheme = url.scheme().lower()
            if scheme == EPUB_SCHEME_STR:
                if is_main_frame and nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                    self.chapter_link_clicked.emit(url.path().lstrip("/"))
                return True
            if scheme in {"data", "about", ""}:
                return True
            return False


class ReaderWidget(QWidget):
    """Lecteur EPUB indépendant du moteur de recherche avec mode Original/Adapté et lecture audio TTS."""

    favorite_requested = Signal(int, int, str)
    fullscreen_toggled = Signal(bool)

    # Signaux internes thread-safe pour les callbacks TTS hors thread GUI
    _tts_sentence_sig = Signal(int)
    _tts_state_sig = Signal(str)
    _tts_finished_sig = Signal()
    _tts_error_sig = Signal(str)

    def __init__(
        self,
        db: DatabaseManager,
        parent: Optional[QWidget] = None,
        config: Optional[AppConfig] = None,
        config_manager: Optional[ConfigManager] = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self._config = config
        self._config_manager = config_manager
        self.service = EpubReaderService()
        self._book_id: Optional[int] = None
        self._chapters: List[Dict[str, object]] = []
        self._active_chapter_index: int = 0
        self._epub_path: Optional[str] = None
        self._font_size: int = 17
        self._theme: str = "paper"
        self._layout_mode: str = "auto"
        self._zoom_percent: int = 100
        self._auto_fit_zoom: bool = True
        self._last_page_dims: Tuple[Optional[int], Optional[int]] = (None, None)
        self._last_effective_layout: str = "reflowable"
        self._is_fullscreen: bool = False
        self._highlight_query: str = ""
        self._profile = None
        self._scheme_handler = None
        self._interceptor = None

        # État TTS & suivi synchronisé phrase par phrase
        self._tts_player = LocalTTSPlayer()
        self._tts_player.on_sentence = self._tts_sentence_sig.emit
        self._tts_player.on_state = self._tts_state_sig.emit
        self._tts_player.on_finished = self._tts_finished_sig.emit
        self._tts_player.on_error = self._tts_error_sig.emit

        self._all_voices: List[TTSVoice] = []
        self._sentences: List[Sentence] = []
        self._active_sentence_index: int = 0
        self._auto_advance_tts: bool = False

        # Persistance de la position de lecture réelle (scroll / phrase TTS)
        self._current_chapter_id: Optional[int] = None
        self._current_position: float = 0.0
        self._pending_restore_position: Optional[float] = None
        self._suppress_position_save: bool = False
        # Occurrence à afficher après chargement (ouverture depuis un résultat) : (chapter_id, index 0-based)
        self._pending_reveal: Optional[Tuple[int, int]] = None
        self._page_loading: bool = False
        self._last_saved_position_key: Optional[Tuple[int, int, int]] = None
        self._position_save_timer = QTimer(self)
        self._position_save_timer.setSingleShot(True)
        self._position_save_timer.setInterval(600)
        self._position_save_timer.timeout.connect(self._flush_reading_position)

        self._tts_sentence_sig.connect(self._on_tts_sentence)
        self._tts_state_sig.connect(self._on_tts_state)
        self._tts_finished_sig.connect(self._on_tts_finished)
        self._tts_error_sig.connect(self._on_tts_error)

        self._build_ui()
        self._refresh_voices()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(10)

        # Ligne 1 : titre tronqué proprement, recherche dans le livre, favori, plein écran
        header_row = QHBoxLayout()
        header_row.setSpacing(8)

        self.title_label = _ElidedLabel("Aucun livre ouvert")
        self.title_label.setObjectName("ReaderTitle")
        header_row.addWidget(self.title_label, 1)

        self.fav_btn = tool_button("bookmark-plus", "Ajouter le passage aux favoris")
        self.fav_btn.clicked.connect(self._add_current_passage_favorite)
        header_row.addWidget(self.fav_btn)

        self.fs_btn = tool_button("maximize", "Plein écran")
        self.fs_btn.clicked.connect(self._toggle_fullscreen)
        header_row.addWidget(self.fs_btn)
        root.addLayout(header_row)

        # Ligne 2 : groupes de contrôles (navigation · affichage · lecture audio · voix),
        # chaque groupe passe à la ligne d'un bloc quand la zone se rétrécit
        controls_row = FlowLayout(spacing=8)

        self.prev_btn = tool_button("chevron-left", "Chapitre précédent")
        self.prev_btn.clicked.connect(self._prev_chapter)
        self.next_btn = tool_button("chevron-right", "Chapitre suivant")
        self.next_btn.clicked.connect(self._next_chapter)
        controls_row.addWidget(tool_group(self.prev_btn, self.next_btn))

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Rechercher dans le livre…")
        self.search_input.setMinimumWidth(200)
        self.search_input.setMaximumWidth(280)
        self.search_input.returnPressed.connect(self._on_in_book_search)
        controls_row.addWidget(self.search_input)

        self.layout_combo = QComboBox()
        self.layout_combo.addItem("Auto", "auto")
        self.layout_combo.addItem("Original", "original")
        self.layout_combo.addItem("Texte adapté", "reflowable")
        self.layout_combo.setToolTip(
            "Mise en page — Auto détecte les atlas et pages fixes ; Original préserve strictement "
            "les schémas et le CSS de l'éditeur ; Texte adapté recompose le texte."
        )
        self.layout_combo.currentIndexChanged.connect(self._on_layout_mode_changed)

        self.font_spin = QSpinBox()
        self.font_spin.setRange(12, 32)
        self.font_spin.setValue(self._font_size)
        self.font_spin.setSuffix(" px")
        self.font_spin.setToolTip("Taille du texte en mode Texte adapté")
        self.font_spin.valueChanged.connect(self._on_font_changed)

        self.zoom_out_btn = tool_button("minus", "Réduire le zoom")
        self.zoom_out_btn.clicked.connect(lambda: self._adjust_zoom(-10))
        self.zoom_fit_btn = QPushButton("Ajuster")
        self.zoom_fit_btn.setToolTip("Ajuster la page à la largeur de la fenêtre")
        self.zoom_fit_btn.setMinimumWidth(56)
        self.zoom_fit_btn.clicked.connect(self._fit_zoom_to_view)
        self.zoom_in_btn = tool_button("plus", "Agrandir le zoom")
        self.zoom_in_btn.clicked.connect(lambda: self._adjust_zoom(10))

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Papier", "paper")
        self.theme_combo.addItem("Sépia", "sepia")
        self.theme_combo.addItem("Sombre", "dark")
        self.theme_combo.setToolTip("Thème de lecture")
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)

        controls_row.addWidget(tool_group(self.layout_combo, None, self.theme_combo))
        controls_row.addWidget(
            tool_group(self.font_spin, None, self.zoom_out_btn, self.zoom_fit_btn, self.zoom_in_btn)
        )

        # Lecture audio hors ligne (inspirée de LibreLector)
        self.tts_prev_btn = tool_button("skip-back", "Phrase précédente")
        self.tts_prev_btn.clicked.connect(self._tts_prev_sentence)
        self.tts_play_btn = tool_button("play", "Lire à voix haute", text="Lire", primary=True)
        self.tts_play_btn.clicked.connect(self._tts_toggle_play_pause)
        self.tts_stop_btn = tool_button("stop", "Arrêter la lecture audio")
        self.tts_stop_btn.setEnabled(False)
        self.tts_stop_btn.clicked.connect(self._tts_stop)
        self.tts_next_btn = tool_button("skip-forward", "Phrase suivante")
        self.tts_next_btn.clicked.connect(self._tts_next_sentence)
        self.tts_panel_btn = tool_button(
            "list-text", "Afficher / masquer le panneau de surlignage phrase par phrase",
            text="Suivi", checkable=True,
        )
        self.tts_panel_btn.toggled.connect(self._toggle_sentence_panel)
        controls_row.addWidget(
            tool_group(
                self.tts_prev_btn, self.tts_play_btn, self.tts_stop_btn, self.tts_next_btn,
                None, self.tts_panel_btn,
            )
        )

        self.tts_lang_combo = QComboBox()
        self._fill_language_combo([])
        self.tts_lang_combo.setToolTip(
            "Langue de lecture (choisie automatiquement d'après la langue du livre)"
        )
        self.tts_lang_combo.currentIndexChanged.connect(self._populate_voices_for_lang)

        self.tts_voice_combo = QComboBox()
        self.tts_voice_combo.setMaximumWidth(320)
        self.tts_voice_combo.setToolTip(
            "Voix hors ligne : la meilleure est choisie automatiquement (Piper > Speech Dispatcher > eSpeak) ; "
            "un autre choix est mémorisé pour cette langue"
        )
        self.tts_voice_combo.currentIndexChanged.connect(self._remember_voice_choice)

        self.tts_refresh_btn = tool_button("refresh", "Actualiser la liste des voix locales")
        self.tts_refresh_btn.clicked.connect(self._refresh_voices)

        self.tts_speed_combo = QComboBox()
        for val in (0.75, 0.9, 1.0, 1.15, 1.25, 1.5, 1.75, 2.0):
            self.tts_speed_combo.addItem(f"{val:g}×", val)
        self.tts_speed_combo.setCurrentIndex(2)
        self.tts_speed_combo.setToolTip("Vitesse de lecture audio (mémorisée pour chaque langue)")
        self.tts_speed_combo.currentIndexChanged.connect(self._remember_speed_choice)
        # Listes déroulantes rétrécissables : en zone étroite le texte est tronqué plutôt que
        # d'imposer sa largeur au lecteur (et donc à la fenêtre) ; largeur naturelle sinon
        for combo, min_width in (
            (self.layout_combo, 84), (self.theme_combo, 80),
            (self.tts_voice_combo, 104), (self.tts_speed_combo, 60),
        ):
            combo.setMinimumWidth(min_width)
        # La langue garde une largeur lisible ; c'est la liste des voix qui cède la place
        self.tts_lang_combo.setFixedWidth(108)
        self.tts_lang_combo.view().setMinimumWidth(150)
        controls_row.addWidget(
            tool_group(self.tts_lang_combo, self.tts_voice_combo, self.tts_refresh_btn, None, self.tts_speed_combo)
        )
        root.addWidget(flow_widget(controls_row))

        # Zone principale : TOC | (Lecteur EPUB / Panneau de suivi phrase par phrase)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.toc_list = QListWidget()
        self.toc_list.setObjectName("TocList")
        self.toc_list.setMinimumWidth(150)
        self.toc_list.setMaximumWidth(320)
        # Titres longs affichés en entier : retour à la ligne, jamais d'élision, hauteur par élément
        self.toc_list.setWordWrap(True)
        self.toc_list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.toc_list.setUniformItemSizes(False)
        self.toc_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.toc_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.toc_list.currentRowChanged.connect(self._on_toc_selected)
        self.splitter.addWidget(self.toc_list)

        self.reader_splitter = QSplitter(Qt.Orientation.Vertical)

        if HAS_WEBENGINE:
            self.web_view = QWebEngineView()
            self._profile = QWebEngineProfile(self)
            self._profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
            self._profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
            self._interceptor = _OfflineRequestInterceptor(self._profile)
            self._profile.setUrlRequestInterceptor(self._interceptor)
            self._scheme_handler = _EpubSchemeHandler(self.service, self._profile)
            self._profile.installUrlSchemeHandler(EPUB_SCHEME, self._scheme_handler)

            page = _SandboxedEpubPage(self._profile, self.web_view)
            # Fond de la page vide (avant le premier chapitre) aux couleurs de l'interface
            page.setBackgroundColor(QColor(token("SURFACE")))
            page.chapter_link_clicked.connect(self._sync_toc_from_href)
            if hasattr(page, "scrollPositionChanged"):
                page.scrollPositionChanged.connect(self._on_web_scroll_changed)
            settings = page.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
            self.web_view.setPage(page)
            self.web_view.loadFinished.connect(self._on_load_finished)
            self.text_browser = None
            self.reader_splitter.addWidget(self.web_view)
        else:
            self.web_view = None
            self.text_browser = QTextBrowser()
            self.text_browser.setOpenExternalLinks(False)
            self.text_browser.verticalScrollBar().valueChanged.connect(self._on_text_scroll_changed)
            self.reader_splitter.addWidget(self.text_browser)

        # Panneau interactif de suivi phrase par phrase (clic sur une phrase = reprise exacte)
        self.sentence_list = QListWidget()
        self.sentence_list.setWordWrap(True)
        self.sentence_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sentence_list.setMinimumHeight(130)
        self.sentence_list.setObjectName("SentenceList")
        self.sentence_list.itemClicked.connect(self._on_sentence_item_clicked)
        self.sentence_list.setVisible(False)
        self.reader_splitter.addWidget(self.sentence_list)
        self.reader_splitter.setSizes([640, 200])

        self.splitter.addWidget(self.reader_splitter)
        self.splitter.setSizes([255, 920])
        root.addWidget(self.splitter, 1)

        self.status_label = QLabel(
            "Moteur : Qt WebEngine · flux local epub:// sécurisé (JavaScript désactivé)"
            if HAS_WEBENGINE
            else "Moteur : QTextBrowser (mode de repli sécurisé sans Qt WebEngine)"
        )
        self.status_label.setObjectName("StatusLine")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

    # ── Voix TTS locales ──────────────────────────────────────────────────────

    _BASE_LANGUAGES = ("fr", "en", "es", "de", "it")
    # Codes ISO 639-2 fréquents dans dc:language
    _ISO3_TO_ISO1 = {
        "fra": "fr", "fre": "fr", "eng": "en", "spa": "es", "deu": "de", "ger": "de",
        "ita": "it", "por": "pt", "nld": "nl", "dut": "nl", "pol": "pl", "rus": "ru",
    }

    def _fill_language_combo(self, voices: List[TTSVoice]) -> None:
        """Langues usuelles + toute langue d'une voix installée (ex. portugais), puis « Toutes »."""
        current = str(self.tts_lang_combo.currentData() or "fr")
        codes = list(self._BASE_LANGUAGES)
        for v in voices:
            code = v.lang.split("-")[0].lower()
            if code and code not in codes:
                codes.append(code)
        self.tts_lang_combo.blockSignals(True)
        self.tts_lang_combo.clear()
        for code in codes:
            self.tts_lang_combo.addItem(LANGUAGE_NAMES.get(code, code), code)
        self.tts_lang_combo.addItem("Toutes langues", "all")
        idx = self.tts_lang_combo.findData(current)
        self.tts_lang_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.tts_lang_combo.blockSignals(False)

    def _save_config(self) -> None:
        if self._config is not None and self._config_manager is not None:
            try:
                self._config_manager.save(self._config)
            except OSError:
                pass

    def _remember_voice_choice(self) -> None:
        voice = self._current_voice()
        lang = str(self.tts_lang_combo.currentData() or "")
        if self._config is None or voice is None or not lang:
            return
        if self._config.tts_voice_by_lang.get(lang) != voice.id:
            self._config.tts_voice_by_lang[lang] = voice.id
            self._save_config()

    def _remember_speed_choice(self) -> None:
        lang = str(self.tts_lang_combo.currentData() or "")
        if self._config is None or not lang:
            return
        speed = self._current_speed()
        if self._config.tts_speed_by_lang.get(lang) != speed:
            self._config.tts_speed_by_lang[lang] = speed
            self._save_config()

    def book_language_code(self, raw: str) -> str:
        """Code de langue court (« fr ») à partir de dc:language (« fr-FR », « fre », « French »)."""
        value = (raw or "").strip().lower().replace("_", "-")
        if not value:
            return ""
        head = value.split("-")[0]
        if head in self._ISO3_TO_ISO1:
            return self._ISO3_TO_ISO1[head]
        if len(head) == 2 and head.isalpha():
            return head
        names = {name.lower(): code for code, name in LANGUAGE_NAMES.items()}
        names.update({"french": "fr", "english": "en", "spanish": "es", "german": "de", "italian": "it"})
        return names.get(head, "")

    def _apply_book_language(self, raw_language: str) -> None:
        if self._config is not None and not self._config.tts_auto_language:
            return
        code = self.book_language_code(raw_language)
        idx = self.tts_lang_combo.findData(code) if code else -1
        if idx >= 0 and idx != self.tts_lang_combo.currentIndex():
            self.tts_lang_combo.setCurrentIndex(idx)

    def refresh_voices(self) -> None:
        """Relit les voix installées (appelé aussi après un ajout / une suppression dans les Paramètres)."""
        self._refresh_voices()

    def _refresh_voices(self) -> None:
        self._all_voices = discover_local_voices()
        self._fill_language_combo(self._all_voices)
        self._populate_voices_for_lang()

    def _populate_voices_for_lang(self) -> None:
        lang_code = str(self.tts_lang_combo.currentData() or "fr")
        self.tts_voice_combo.blockSignals(True)
        self.tts_voice_combo.clear()

        if lang_code == "all":
            filtered = list(self._all_voices)
        else:
            filtered = [v for v in self._all_voices if v.lang.lower().startswith(lang_code)]
            if not filtered:
                filtered = list(self._all_voices)

        for v in filtered:
            self.tts_voice_combo.addItem(v.label, v)

        best = pick_best_voice(filtered, preferred_lang=lang_code)
        remembered = (self._config.tts_voice_by_lang.get(lang_code) if self._config else None) or ""
        chosen = next((v for v in filtered if v.id == remembered), None) or best
        if chosen is not None:
            for idx in range(self.tts_voice_combo.count()):
                item_voice = self.tts_voice_combo.itemData(idx)
                if item_voice == chosen:
                    self.tts_voice_combo.setCurrentIndex(idx)
                    break
        else:
            self.tts_voice_combo.addItem("Aucune voix locale (installer speech-dispatcher ou Piper)", None)

        has_voice = best is not None
        self.tts_play_btn.setEnabled(has_voice)
        self.tts_prev_btn.setEnabled(has_voice)
        self.tts_next_btn.setEnabled(has_voice)
        self.tts_voice_combo.blockSignals(False)

        saved_speed = self._config.tts_speed_by_lang.get(lang_code) if self._config else None
        if saved_speed is not None:
            idx = self.tts_speed_combo.findData(float(saved_speed))
            if idx >= 0:
                self.tts_speed_combo.blockSignals(True)
                self.tts_speed_combo.setCurrentIndex(idx)
                self.tts_speed_combo.blockSignals(False)

    def _current_voice(self) -> Optional[TTSVoice]:
        data = self.tts_voice_combo.currentData()
        return data if isinstance(data, TTSVoice) else None

    def _current_speed(self) -> float:
        return float(self.tts_speed_combo.currentData() or 1.0)

    def _load_chapter_sentences(self, chapter_id: int, source_href: str = "") -> None:
        # Lire en priorité le XHTML source réel pour éviter les mots coupés présents
        # dans des bases indexées avant la correction de l'extraction inline (<span>/<sup>/<sub>).
        raw_text = ""
        if self._epub_path and source_href:
            try:
                raw_text = self.service.extract_chapter_plain_text(self._epub_path, source_href)
            except Exception:
                raw_text = ""
        if not raw_text:
            full_ch = self.db.get_chapter(chapter_id)
            raw_text = str((full_ch or {}).get("extracted_text") or "")
        self._sentences = split_sentences(raw_text)
        self._active_sentence_index = 0

        self.sentence_list.blockSignals(True)
        self.sentence_list.clear()
        for sent in self._sentences:
            item = QListWidgetItem(f"{sent.index + 1}. {sent.text}")
            item.setData(Qt.ItemDataRole.UserRole, sent.index)
            self.sentence_list.addItem(item)
        if self._sentences:
            self.sentence_list.setCurrentRow(0)
        self.sentence_list.blockSignals(False)

    def _tts_toggle_play_pause(self) -> None:
        state = self._tts_player.state
        if state == "playing":
            self._tts_player.pause()
            return
        if state == "paused":
            self._tts_player.resume()
            return
        self._tts_start_at(self._active_sentence_index)

    def _tts_start_at(self, sentence_index: int) -> None:
        voice = self._current_voice()
        if voice is None:
            self.status_label.setText(
                "Aucune voix locale détectée : installez `speech-dispatcher` / `espeak-ng` ou un modèle Piper `.onnx`."
            )
            return
        if not self._sentences:
            self.status_label.setText("Aucune phrase exploitable dans ce chapitre.")
            return
        if not self.tts_panel_btn.isChecked():
            self.tts_panel_btn.setChecked(True)
        self._active_sentence_index = max(0, min(sentence_index, len(self._sentences) - 1))
        self._tts_player.start(
            self._sentences,
            voice=voice,
            start_index=self._active_sentence_index,
            speed=self._current_speed(),
        )

    def _tts_stop(self) -> None:
        self._auto_advance_tts = False
        self._tts_player.stop()
        self._clear_reader_sentence_highlight()

    def _tts_prev_sentence(self) -> None:
        if not self._sentences:
            return
        target = max(0, self._active_sentence_index - 1)
        if self._tts_player.state in {"playing", "paused"}:
            self._tts_start_at(target)
        else:
            self._on_tts_sentence(target)

    def _tts_next_sentence(self) -> None:
        if not self._sentences:
            return
        target = min(len(self._sentences) - 1, self._active_sentence_index + 1)
        if self._tts_player.state in {"playing", "paused"}:
            self._tts_start_at(target)
        else:
            self._on_tts_sentence(target)

    def _on_sentence_item_clicked(self, item: QListWidgetItem) -> None:
        idx = int(item.data(Qt.ItemDataRole.UserRole) or 0)
        self._tts_start_at(idx)

    def _toggle_sentence_panel(self, visible: bool) -> None:
        self.sentence_list.setVisible(visible)
        if visible:
            self.reader_splitter.setSizes([580, 220])
            if 0 <= self._active_sentence_index < self.sentence_list.count():
                item = self.sentence_list.item(self._active_sentence_index)
                if item:
                    self.sentence_list.scrollToItem(item, QListWidget.ScrollHint.PositionAtCenter)

    def _on_tts_sentence(self, idx: int) -> None:
        if not (0 <= idx < len(self._sentences)):
            return
        self._active_sentence_index = idx
        sentence = self._sentences[idx]

        # 1) Mettre en évidence & défiler dans le panneau de suivi phrase par phrase
        self.sentence_list.blockSignals(True)
        self.sentence_list.setCurrentRow(idx)
        item = self.sentence_list.item(idx)
        if item is not None:
            self.sentence_list.scrollToItem(item, QListWidget.ScrollHint.PositionAtCenter)
        self.sentence_list.blockSignals(False)

        # 2) Surligner et défiler automatiquement DANS le vrai rendu EPUB (sans JavaScript !)
        self._highlight_sentence_in_view(sentence)

        # 3) Mettre à jour la progression réelle depuis l'index de phrase lu
        if len(self._sentences) > 1:
            self._current_position = max(0.0, min(1.0, idx / float(len(self._sentences) - 1)))
        else:
            self._current_position = 0.0
        self._schedule_position_save()

        self.status_label.setText(
            f"Lecture audio locale (hors ligne) · Phrase {idx + 1} / {len(self._sentences)} — {sentence.text[:90]}"
        )

    def _sentence_ratio(self, sentence: Sentence) -> float:
        total = self._sentences[-1].char_end if self._sentences else 0
        return max(0.0, min(1.0, sentence.char_start / float(total))) if total else 0.0

    def _highlight_sentence_in_view(self, sentence: Sentence) -> None:
        if self.web_view is not None:
            # Phrase entière, même répartie sur plusieurs blocs (monde isolé, JS du livre désactivé)
            script = TTS_HIGHLIGHT_JS % (json.dumps(sentence.text), f"{self._sentence_ratio(sentence):.4f}", "false")
            self.web_view.page().runJavaScript(
                script,
                QWebEngineScript.ScriptWorldId.ApplicationWorld,
                lambda ok, s=sentence: self._on_sentence_highlighted(bool(ok), s),
            )
            return
        if self.text_browser is not None:
            doc = self.text_browser.document()
            found = locate_sentence(doc.toPlainText(), sentence.text, self._sentence_ratio(sentence))
            if found is None:
                return
            cursor = QTextCursor(doc)
            cursor.setPosition(found[0])
            cursor.setPosition(found[1], QTextCursor.MoveMode.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setBackground(QColor("#FDE68A"))
            fmt.setForeground(QColor("#111827"))
            sel = QTextEdit.ExtraSelection()
            sel.cursor = cursor
            sel.format = fmt
            self.text_browser.setExtraSelections([sel])
            visible = QTextCursor(doc)
            visible.setPosition(found[0])
            self.text_browser.setTextCursor(visible)
            self.text_browser.ensureCursorVisible()

    def _on_sentence_highlighted(self, ok: bool, sentence: Sentence) -> None:
        if ok or self.web_view is None:
            if ok and self.web_view is not None:
                self.web_view.findText("")
            return
        # Repli : recherche native de Chromium sur le premier morceau visible de la phrase
        snippet = " ".join(sentence.highlight_text.split()).strip()
        if len(snippet) > 90:
            snippet = " ".join(snippet.split(" ")[:12])
        if snippet:
            self.web_view.findText(snippet)

    def _clear_reader_sentence_highlight(self) -> None:
        if self.web_view is not None:
            self.web_view.findText("")
            self.web_view.page().runJavaScript(
                TTS_HIGHLIGHT_JS % ('""', "0", "true"), QWebEngineScript.ScriptWorldId.ApplicationWorld
            )
        elif self.text_browser is not None:
            self.text_browser.setExtraSelections([])

    def _on_tts_state(self, state: str) -> None:
        if state == "playing":
            self.tts_play_btn.setText("Pause")
            set_button_icon(self.tts_play_btn, "pause", primary=True)
            self.tts_stop_btn.setEnabled(True)
        elif state == "paused":
            self.tts_play_btn.setText("Reprendre")
            set_button_icon(self.tts_play_btn, "play", primary=True)
            self.tts_stop_btn.setEnabled(True)
        else:
            self.tts_play_btn.setText("Lire")
            set_button_icon(self.tts_play_btn, "play", primary=True)
            self.tts_stop_btn.setEnabled(False)

    def _on_tts_finished(self) -> None:
        # Passer automatiquement au chapitre suivant en fin de lecture
        if self._active_chapter_index < len(self._chapters) - 1:
            self._auto_advance_tts = True
            self.toc_list.setCurrentRow(self._active_chapter_index + 1)
        else:
            self._update_status_text()

    def _on_tts_error(self, message: str) -> None:
        self.status_label.setText(f"Lecture audio indisponible : {message}")

    # ── Persistance réelle de la position de lecture ──────────────────────────

    def _schedule_position_save(self) -> None:
        if self._suppress_position_save or self._book_id is None or self._current_chapter_id is None:
            return
        self._position_save_timer.start()

    def _flush_reading_position(self, force: bool = False) -> None:
        if self._book_id is None or self._current_chapter_id is None:
            return
        pos = max(0.0, min(1.0, float(self._current_position)))
        key = (int(self._book_id), int(self._current_chapter_id), int(round(pos * 1000)))
        if not force and key == self._last_saved_position_key:
            return
        try:
            self.db.record_reading_position(self._book_id, self._current_chapter_id, pos)
            self._last_saved_position_key = key
        except Exception:
            pass

    def _on_web_scroll_changed(self, position: object) -> None:
        if self._suppress_position_save or self.web_view is None:
            return
        page = self.web_view.page()
        if page is None or not hasattr(page, "contentsSize"):
            return
        try:
            y = float(position.y())  # type: ignore[attr-defined]
            contents_h = float(page.contentsSize().height())
            view_h = float(max(1, self.web_view.height()))
            max_scroll = max(0.0, contents_h - view_h)
            if max_scroll > 1.0:
                self._current_position = max(0.0, min(1.0, y / max_scroll))
                self._schedule_position_save()
        except Exception:
            pass

    def _on_text_scroll_changed(self, value: int) -> None:
        if self._suppress_position_save or self.text_browser is None:
            return
        bar = self.text_browser.verticalScrollBar()
        if bar is None:
            return
        max_val = int(bar.maximum())
        if max_val > 0:
            self._current_position = max(0.0, min(1.0, float(value) / float(max_val)))
            self._schedule_position_save()

    def reveal_occurrence(self, book_id: int, chapter_id: int, occurrence_index: int = 0) -> None:
        """Positionne le lecteur sur la N-ième occurrence de la recherche courante dans le chapitre.

        Appelé depuis la zone Résultats : si le chapitre est en cours de chargement, l'affichage
        est différé à la fin du chargement (et prend alors le pas sur la restauration de position).
        """
        if self._book_id is None or int(book_id) != int(self._book_id):
            return
        if self._current_chapter_id != int(chapter_id):
            return  # le lecteur affiche un autre chapitre : ne pas le déplacer
        self._pending_reveal = (int(chapter_id), max(0, int(occurrence_index)))
        if not self._page_loading:
            self._apply_pending_reveal()

    def _apply_pending_reveal(self) -> bool:
        pending = self._pending_reveal
        if pending is None or pending[0] != self._current_chapter_id:
            return False
        self._pending_reveal = None
        chapter_id, occ_idx = pending
        if not self._highlight_query:
            return False
        full = self.db.get_chapter(chapter_id)
        text = str((full or {}).get("extracted_text") or "")
        _expr, terms = compile_fts_query(self._highlight_query, "all")
        occurrences = find_chapter_occurrences(text, terms)
        if not occurrences:
            return False
        occ_idx = min(occ_idx, len(occurrences) - 1)
        target = " ".join(str(occurrences[occ_idx]["matched_text"]).split())
        if not target:
            return False
        # Rang de cette forme exacte parmi les occurrences précédentes (findText avance d'un résultat par appel)
        rank = sum(
            1
            for occ in occurrences[:occ_idx]
            if " ".join(str(occ["matched_text"]).split()).casefold() == target.casefold()
        )
        if self.web_view is not None:
            self.web_view.findText("")
            for _ in range(rank + 1):
                self.web_view.findText(target)
        elif self.text_browser is not None:
            doc = self.text_browser.document()
            cursor = QTextCursor(doc)
            for _ in range(rank + 1):
                found = doc.find(target, cursor)
                if found.isNull():
                    break
                cursor = found
            if not cursor.isNull() and cursor.hasSelection():
                self.text_browser.setTextCursor(cursor)
                self.text_browser.ensureCursorVisible()
        return True

    def _apply_pending_restore_position(self) -> None:
        if self._pending_reveal is not None and self._pending_reveal[0] == self._current_chapter_id:
            # Ouverture depuis un résultat : le passage recherché prime sur la position sauvegardée
            self._pending_restore_position = None
            try:
                self._apply_pending_reveal()
            finally:
                self._suppress_position_save = False
            return
        pos = self._pending_restore_position
        self._pending_restore_position = None
        if pos is None or pos <= 0.0:
            self._suppress_position_save = False
            return
        ratio = max(0.0, min(1.0, float(pos)))
        self._current_position = ratio
        try:
            if self._sentences:
                target_idx = int(round(ratio * max(0, len(self._sentences) - 1)))
                target_idx = max(0, min(len(self._sentences) - 1, target_idx))
                self._active_sentence_index = target_idx
                self.sentence_list.blockSignals(True)
                self.sentence_list.setCurrentRow(target_idx)
                item = self.sentence_list.item(target_idx)
                if item is not None:
                    self.sentence_list.scrollToItem(item, QListWidget.ScrollHint.PositionAtCenter)
                self.sentence_list.blockSignals(False)

            if self.text_browser is not None:
                bar = self.text_browser.verticalScrollBar()
                if bar is not None and bar.maximum() > 0:
                    bar.setValue(int(round(ratio * bar.maximum())))
            elif self.web_view is not None and self._sentences:
                # Se repositionner sur la phrase sauvegardée (surlignage isolé, repli findText)
                self._highlight_sentence_in_view(self._sentences[self._active_sentence_index])
        finally:
            self._suppress_position_save = False

    # ── Cycle de vie & rendu EPUB ─────────────────────────────────────────────

    def closeEvent(self, event: object) -> None:
        self._flush_reading_position(force=True)
        self._tts_stop()
        super().closeEvent(event)  # type: ignore[arg-type]

    def hideEvent(self, event: object) -> None:
        self._flush_reading_position(force=True)
        super().hideEvent(event)  # type: ignore[arg-type]

    def resizeEvent(self, event: QResizeEvent) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._auto_fit_zoom and self._last_effective_layout == "fixed":
            self._apply_zoom_factor()

    def open_book(
        self,
        book_id: int,
        chapter_id: Optional[int] = None,
        highlight_query: str = "",
    ) -> None:
        self._flush_reading_position(force=True)
        self._tts_stop()
        self._pending_reveal = None
        book = self.db.get_book_by_id(book_id)
        if not book:
            QMessageBox.warning(self, "Livre introuvable", "Ce livre n'existe plus dans la base.")
            return

        self._book_id = book_id
        self._apply_book_language(str(book.get("language") or ""))
        self._chapters = list(book.get("chapters") or [])
        self._highlight_query = highlight_query
        self.search_input.setText(highlight_query)
        self.title_label.setText(f"{book['title']} — {book['authors'] or 'Auteur inconnu'}")

        locations = book.get("locations") or []
        available = next((l["file_path"] for l in locations if Path(l["file_path"]).exists()), None)
        self._epub_path = available

        self.toc_list.blockSignals(True)
        self.toc_list.clear()
        for ch in self._chapters:
            label = f"{ch['chapter_order']}. {ch['chapter_title']}"
            item = QListWidgetItem(label)
            item.setToolTip(label)
            item.setData(Qt.ItemDataRole.UserRole, ch["id"])
            self.toc_list.addItem(item)

        saved = self.db.get_reading_position(book_id)
        target_index = 0
        if chapter_id is not None:
            for idx, ch in enumerate(self._chapters):
                if int(ch["id"]) == int(chapter_id):
                    target_index = idx
                    break
        elif saved and saved.get("chapter_id"):
            for idx, ch in enumerate(self._chapters):
                if int(ch["id"]) == int(saved["chapter_id"]):
                    target_index = idx
                    break

        self._active_chapter_index = target_index
        if self._chapters:
            target_ch_id = int(self._chapters[target_index]["id"])
            self.toc_list.setCurrentRow(target_index)
            if saved and saved.get("chapter_id") and int(saved["chapter_id"]) == target_ch_id:
                saved_ratio = max(0.0, min(1.0, float(saved.get("reading_position") or 0.0)))
                self._current_position = saved_ratio
                self._pending_restore_position = saved_ratio if saved_ratio > 0.0 else None
            else:
                self._current_position = 0.0
                self._pending_restore_position = None
        else:
            self._current_position = 0.0
            self._pending_restore_position = None
        self.toc_list.blockSignals(False)
        self._render_active_chapter()

    def _render_active_chapter(self) -> None:
        if not self._chapters or self._book_id is None:
            return
        ch = self._chapters[self._active_chapter_index]
        chapter_id = int(ch["id"])
        source_href = str(ch["source_href"])
        self._current_chapter_id = chapter_id
        self._suppress_position_save = self._pending_restore_position is not None
        if self._pending_restore_position is None:
            # Ne jamais écraser une position non nulle déjà enregistrée pour ce chapitre
            saved = self.db.get_reading_position(self._book_id)
            if saved and saved.get("chapter_id") and int(saved["chapter_id"]) == chapter_id:
                self._current_position = max(0.0, min(1.0, float(saved.get("reading_position") or 0.0)))
            else:
                self._current_position = 0.0
                self._flush_reading_position(force=True)
        self._load_chapter_sentences(chapter_id, source_href)

        if self.web_view is not None and self._scheme_handler is not None and self._epub_path:
            try:
                self._scheme_handler.configure(
                    epub_path=self._epub_path,
                    book_id=self._book_id,
                    font_size=self._font_size,
                    theme=self._theme,
                    highlight_query=self._highlight_query,
                    layout_mode=self._layout_mode,
                )
                encoded_href = urllib.parse.quote(source_href.lstrip("/"), safe="/")
                target_url = QUrl(f"{EPUB_SCHEME_STR}://book-{self._book_id}/{encoded_href}")
                self._page_loading = True
                self.web_view.load(target_url)
                self.prev_btn.setEnabled(self._active_chapter_index > 0)
                self.next_btn.setEnabled(self._active_chapter_index < len(self._chapters) - 1)
                return
            except Exception as exc:
                self.status_label.setText(f"Repli sur le rendu intégré ({exc})")

        document_html = ""
        if self._epub_path:
            try:
                loaded = self.service.load_chapter_html(
                    self._epub_path,
                    source_href,
                    font_size=self._font_size,
                    theme=self._theme,
                    highlight_query=self._highlight_query,
                    layout_mode=self._layout_mode,
                )
                document_html = str(loaded["html"])
                self._last_effective_layout = str(loaded.get("effective_layout") or "reflowable")
                self._last_page_dims = (loaded.get("page_width"), loaded.get("page_height"))  # type: ignore[assignment]
                self._update_status_text()
            except Exception as exc:
                self.status_label.setText(f"Lecture depuis le texte indexé (source indisponible : {exc})")

        if not document_html:
            full_ch = self.db.get_chapter(chapter_id)
            text = str((full_ch or {}).get("extracted_text") or "")
            paragraphs = "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip())
            document_html = (
                f"<html><body style='font-size:{self._font_size}px; line-height:1.6; padding:24px;'>"
                f"<h2>{html.escape(str(ch['chapter_title']))}</h2>{paragraphs}</body></html>"
            )

        if self.web_view is not None:
            self._page_loading = True
            self.web_view.setHtml(document_html, QUrl("about:blank"))
        elif self.text_browser is not None:
            self.text_browser.setHtml(document_html)
            QTimer.singleShot(0, self._apply_pending_restore_position)

        self.prev_btn.setEnabled(self._active_chapter_index > 0)
        self.next_btn.setEnabled(self._active_chapter_index < len(self._chapters) - 1)

        if self._auto_advance_tts:
            self._auto_advance_tts = False
            self._tts_start_at(0)

    def _on_load_finished(self, ok: bool) -> None:
        self._page_loading = False
        if not ok:
            self._suppress_position_save = False
            return
        if self._scheme_handler is not None:
            meta = self._scheme_handler.last_chapter_meta or {}
            self._last_effective_layout = str(meta.get("effective_layout") or "reflowable")
            pw = meta.get("page_width")
            ph = meta.get("page_height")
            self._last_page_dims = (int(pw) if pw else None, int(ph) if ph else None)
            self._apply_zoom_factor()
            self._update_status_text()
        if self._auto_advance_tts:
            self._pending_restore_position = None
            self._suppress_position_save = False
            self._auto_advance_tts = False
            self._tts_start_at(0)
        else:
            self._apply_pending_restore_position()

    def _apply_zoom_factor(self) -> None:
        if self.web_view is None:
            return
        if self._auto_fit_zoom and self._last_effective_layout == "fixed":
            pw, _ph = self._last_page_dims
            if pw and pw > 0:
                available_w = max(240, self.web_view.width() - 48)
                ratio = available_w / float(pw)
                factor = max(0.35, min(2.0, ratio))
                self._zoom_percent = int(round(factor * 100))
                self.web_view.setZoomFactor(factor)
                self.zoom_fit_btn.setText(f"{self._zoom_percent}%")
                return
        factor = max(0.5, min(2.5, self._zoom_percent / 100.0))
        self.web_view.setZoomFactor(factor)
        self.zoom_fit_btn.setText(f"{self._zoom_percent}%")

    def _adjust_zoom(self, delta: int) -> None:
        self._auto_fit_zoom = False
        self._zoom_percent = max(40, min(250, self._zoom_percent + delta))
        self._apply_zoom_factor()
        self._update_status_text()

    def _fit_zoom_to_view(self) -> None:
        if self._last_effective_layout == "fixed" and self._last_page_dims[0]:
            self._auto_fit_zoom = True
        else:
            self._auto_fit_zoom = False
            self._zoom_percent = 100
        self._apply_zoom_factor()
        self._update_status_text()

    def _update_status_text(self) -> None:
        engine = "Qt WebEngine (epub://, JS désactivé)" if HAS_WEBENGINE else "QTextBrowser (repli sécurisé)"
        if self._last_effective_layout == "fixed":
            pw, ph = self._last_page_dims
            dims = f" · {pw}×{ph}px" if (pw and ph) else ""
            mode = f"Original / page fixe{dims}"
        else:
            mode = "Texte adapté"
        voice_count = len(self._all_voices)
        tts_info = f" · {voice_count} voix TTS locale(s)" if voice_count else " · aucune voix TTS locale"
        pct = int(round(self._current_position * 100))
        self.status_label.setText(
            f"Moteur : {engine} · {mode} · Zoom {self._zoom_percent}% · Position {pct}%{tts_info}"
        )

    def _sync_toc_from_href(self, raw_href: str) -> None:
        clean = urllib.parse.unquote(raw_href.split("#", 1)[0]).strip().lstrip("/").lower()
        for idx, ch in enumerate(self._chapters):
            if str(ch["source_href"]).lstrip("/").lower() == clean:
                if int(ch["id"]) == self._current_chapter_id:
                    break
                self._flush_reading_position(force=True)
                self._active_chapter_index = idx
                self._current_chapter_id = int(ch["id"])
                self._current_position = 0.0
                self._pending_restore_position = None
                self.toc_list.blockSignals(True)
                self.toc_list.setCurrentRow(idx)
                self.toc_list.blockSignals(False)
                self._load_chapter_sentences(int(ch["id"]), str(ch["source_href"]))
                self._flush_reading_position(force=True)
                self.prev_btn.setEnabled(idx > 0)
                self.next_btn.setEnabled(idx < len(self._chapters) - 1)
                break

    def _on_toc_selected(self, row: int) -> None:
        if 0 <= row < len(self._chapters):
            self._flush_reading_position(force=True)
            if not self._auto_advance_tts:
                self._tts_player.stop()
            self._active_chapter_index = row
            self._current_position = 0.0
            self._pending_restore_position = None
            self._highlight_query = self.search_input.text().strip()
            self._render_active_chapter()

    def apply_ui_theme(self) -> None:
        """Après un changement de thème : fond de la vue web vide, icônes déjà recolorées."""
        if self.web_view is not None:
            self.web_view.page().setBackgroundColor(QColor(token("SURFACE")))

    # ── API des raccourcis clavier ────────────────────────────────────────────

    def has_book(self) -> bool:
        return self._book_id is not None and bool(self._chapters)

    def prev_chapter(self) -> None:
        self._prev_chapter()

    def next_chapter(self) -> None:
        self._next_chapter()

    def toggle_play_pause(self) -> None:
        if self.has_book() and self.tts_play_btn.isEnabled():
            self._tts_toggle_play_pause()

    def stop_reading(self) -> None:
        self._tts_stop()

    def change_font_size(self, delta: int) -> None:
        self.font_spin.setValue(self.font_spin.value() + delta)

    def focus_book_search(self) -> None:
        self.search_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search_input.selectAll()

    def toggle_fullscreen(self) -> None:
        self._toggle_fullscreen()

    def is_fullscreen(self) -> bool:
        return self._is_fullscreen

    def _prev_chapter(self) -> None:
        if self._active_chapter_index > 0:
            self._tts_stop()
            self.toc_list.setCurrentRow(self._active_chapter_index - 1)

    def _next_chapter(self) -> None:
        if self._active_chapter_index < len(self._chapters) - 1:
            self._tts_stop()
            self.toc_list.setCurrentRow(self._active_chapter_index + 1)

    def _on_font_changed(self, value: int) -> None:
        self._font_size = value
        self._render_active_chapter()

    def _on_theme_changed(self) -> None:
        self._theme = str(self.theme_combo.currentData())
        self._render_active_chapter()

    def _on_layout_mode_changed(self) -> None:
        self._layout_mode = str(self.layout_combo.currentData())
        self._auto_fit_zoom = self._layout_mode != "reflowable"
        if self._layout_mode == "reflowable":
            self._zoom_percent = 100
        self._render_active_chapter()

    def _on_in_book_search(self) -> None:
        self._highlight_query = self.search_input.text().strip()
        self._render_active_chapter()

    def _add_current_passage_favorite(self) -> None:
        if self._book_id is None or not self._chapters:
            return
        ch = self._chapters[self._active_chapter_index]
        if self._sentences and 0 <= self._active_sentence_index < len(self._sentences):
            excerpt = self._sentences[self._active_sentence_index].text[:240]
        else:
            full = self.db.get_chapter(int(ch["id"]))
            excerpt = str((full or {}).get("extracted_text") or "")[:240]
        self.favorite_requested.emit(self._book_id, int(ch["id"]), excerpt)

    def _toggle_fullscreen(self) -> None:
        self._is_fullscreen = not self._is_fullscreen
        self.fs_btn.setToolTip("Quitter le plein écran" if self._is_fullscreen else "Plein écran")
        set_button_icon(self.fs_btn, "minimize" if self._is_fullscreen else "maximize")
        self.fullscreen_toggled.emit(self._is_fullscreen)
