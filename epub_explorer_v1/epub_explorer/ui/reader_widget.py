"""Lecteur EPUB intégré sécurisé (Qt WebEngine avec schéma local `epub://`, repli QTextBrowser).

JavaScript reste désactivé, les requêtes réseau distantes sont bloquées et aucun
accès arbitraire aux fichiers locaux n'est autorisé. Le schéma `epub://` diffuse
directement les chapitres, CSS, polices, SVG et images depuis l'archive ZIP sans
la limite de 2 Mo de QWebEngineView.setHtml().
"""

from __future__ import annotations

import html
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QResizeEvent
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
    QVBoxLayout,
    QWidget,
)

from ..database import DatabaseManager
from ..reader_service import EpubReaderService

EPUB_SCHEME = b"epub"
EPUB_SCHEME_STR = "epub"

try:
    from PySide6.QtWebEngineCore import (  # type: ignore
        QWebEnginePage,
        QWebEngineProfile,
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
            # Retirer le charset éventuel pour contentType car Qt attend le MIME brut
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
    """Lecteur EPUB indépendant du moteur de recherche avec mode Original (atlas/schémas) et Adapté."""

    favorite_requested = Signal(int, int, str)
    fullscreen_toggled = Signal(bool)

    def __init__(self, db: DatabaseManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.db = db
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

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        # Ligne 1 : Titre tronqué proprement + recherche + favori + plein écran
        header_row = QHBoxLayout()
        header_row.setSpacing(8)

        self.title_label = _ElidedLabel("Aucun livre ouvert")
        self.title_label.setStyleSheet("font-size: 15px; font-weight: 600; color: #181C22;")
        header_row.addWidget(self.title_label, 1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Rechercher dans ce livre…")
        self.search_input.setMinimumWidth(180)
        self.search_input.setMaximumWidth(250)
        self.search_input.returnPressed.connect(self._on_in_book_search)
        header_row.addWidget(self.search_input)

        self.fav_btn = QPushButton("Ajouter aux favoris")
        self.fav_btn.clicked.connect(self._add_current_passage_favorite)
        header_row.addWidget(self.fav_btn)

        self.fs_btn = QPushButton("Plein écran")
        self.fs_btn.clicked.connect(self._toggle_fullscreen)
        header_row.addWidget(self.fs_btn)
        root.addLayout(header_row)

        # Ligne 2 : Navigation + Mode de mise en page + Taille / Zoom + Thème
        controls_row = QHBoxLayout()
        controls_row.setSpacing(6)

        self.prev_btn = QPushButton("Précédent")
        self.prev_btn.clicked.connect(self._prev_chapter)
        controls_row.addWidget(self.prev_btn)

        self.next_btn = QPushButton("Suivant")
        self.next_btn.clicked.connect(self._next_chapter)
        controls_row.addWidget(self.next_btn)

        controls_row.addSpacing(8)

        self.layout_combo = QComboBox()
        self.layout_combo.addItem("Mise en page : Auto", "auto")
        self.layout_combo.addItem("Mise en page : Original", "original")
        self.layout_combo.addItem("Mise en page : Texte adapté", "reflowable")
        self.layout_combo.setToolTip(
            "Auto détecte les atlas et pages fixes ; Original préserve strictement les schémas et le CSS de l'éditeur."
        )
        self.layout_combo.currentIndexChanged.connect(self._on_layout_mode_changed)
        controls_row.addWidget(self.layout_combo)

        self.font_spin = QSpinBox()
        self.font_spin.setRange(12, 32)
        self.font_spin.setValue(self._font_size)
        self.font_spin.setSuffix(" px")
        self.font_spin.setToolTip("Taille du texte en mode Adapté")
        self.font_spin.valueChanged.connect(self._on_font_changed)
        controls_row.addWidget(self.font_spin)

        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setFixedWidth(30)
        self.zoom_out_btn.setToolTip("Réduire le zoom")
        self.zoom_out_btn.clicked.connect(lambda: self._adjust_zoom(-10))
        controls_row.addWidget(self.zoom_out_btn)

        self.zoom_fit_btn = QPushButton("Ajuster")
        self.zoom_fit_btn.setToolTip("Ajuster la page à la largeur de la fenêtre")
        self.zoom_fit_btn.clicked.connect(self._fit_zoom_to_view)
        controls_row.addWidget(self.zoom_fit_btn)

        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setFixedWidth(30)
        self.zoom_in_btn.setToolTip("Agrandir le zoom")
        self.zoom_in_btn.clicked.connect(lambda: self._adjust_zoom(10))
        controls_row.addWidget(self.zoom_in_btn)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Papier", "paper")
        self.theme_combo.addItem("Sépia", "sepia")
        self.theme_combo.addItem("Sombre", "dark")
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        controls_row.addWidget(self.theme_combo)

        controls_row.addStretch(1)
        root.addLayout(controls_row)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.toc_list = QListWidget()
        self.toc_list.setMinimumWidth(200)
        self.toc_list.setMaximumWidth(320)
        self.toc_list.setWordWrap(True)
        self.toc_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.toc_list.currentRowChanged.connect(self._on_toc_selected)
        self.splitter.addWidget(self.toc_list)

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
            page.chapter_link_clicked.connect(self._sync_toc_from_href)
            settings = page.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
            self.web_view.setPage(page)
            self.web_view.loadFinished.connect(self._on_load_finished)
            self.text_browser = None
            self.splitter.addWidget(self.web_view)
        else:
            self.web_view = None
            self.text_browser = QTextBrowser()
            self.text_browser.setOpenExternalLinks(False)
            self.splitter.addWidget(self.text_browser)

        self.splitter.setSizes([255, 920])
        root.addWidget(self.splitter, 1)

        self.status_label = QLabel(
            "Moteur : Qt WebEngine · flux local epub:// sécurisé (JavaScript désactivé)"
            if HAS_WEBENGINE
            else "Moteur : QTextBrowser (mode de repli sécurisé sans Qt WebEngine)"
        )
        self.status_label.setStyleSheet("color: #5E6570; font-size: 12px;")
        root.addWidget(self.status_label)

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
        book = self.db.get_book_by_id(book_id)
        if not book:
            QMessageBox.warning(self, "Livre introuvable", "Ce livre n'existe plus dans la base.")
            return

        self._book_id = book_id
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

        target_index = 0
        if chapter_id is not None:
            for idx, ch in enumerate(self._chapters):
                if int(ch["id"]) == int(chapter_id):
                    target_index = idx
                    break
        else:
            saved = self.db.get_reading_position(book_id)
            if saved and saved.get("chapter_id"):
                for idx, ch in enumerate(self._chapters):
                    if int(ch["id"]) == int(saved["chapter_id"]):
                        target_index = idx
                        break

        self._active_chapter_index = target_index
        if self._chapters:
            self.toc_list.setCurrentRow(target_index)
        self.toc_list.blockSignals(False)
        self._render_active_chapter()

    def _render_active_chapter(self) -> None:
        if not self._chapters or self._book_id is None:
            return
        ch = self._chapters[self._active_chapter_index]
        chapter_id = int(ch["id"])
        source_href = str(ch["source_href"])
        self.db.record_reading_position(self._book_id, chapter_id, 0.0)

        # Chemin principal Qt WebEngine : flux direct `epub://` (aucune limite de taille base64)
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
                self.web_view.load(target_url)
                self.prev_btn.setEnabled(self._active_chapter_index > 0)
                self.next_btn.setEnabled(self._active_chapter_index < len(self._chapters) - 1)
                return
            except Exception as exc:
                self.status_label.setText(f"Repli sur le rendu intégré ({exc})")

        # Repli autonome (QTextBrowser ou archive EPUB absente / erreur)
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
            self.web_view.setHtml(document_html, QUrl("about:blank"))
        elif self.text_browser is not None:
            self.text_browser.setHtml(document_html)

        self.prev_btn.setEnabled(self._active_chapter_index > 0)
        self.next_btn.setEnabled(self._active_chapter_index < len(self._chapters) - 1)

    def _on_load_finished(self, ok: bool) -> None:
        if not ok or self._scheme_handler is None:
            return
        meta = self._scheme_handler.last_chapter_meta or {}
        self._last_effective_layout = str(meta.get("effective_layout") or "reflowable")
        pw = meta.get("page_width")
        ph = meta.get("page_height")
        self._last_page_dims = (int(pw) if pw else None, int(ph) if ph else None)
        self._apply_zoom_factor()
        self._update_status_text()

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
        self.status_label.setText(f"Moteur : {engine} · {mode} · Zoom {self._zoom_percent}%")

    def _sync_toc_from_href(self, raw_href: str) -> None:
        clean = urllib.parse.unquote(raw_href.split("#", 1)[0]).strip().lstrip("/").lower()
        for idx, ch in enumerate(self._chapters):
            if str(ch["source_href"]).lstrip("/").lower() == clean:
                self._active_chapter_index = idx
                self.toc_list.blockSignals(True)
                self.toc_list.setCurrentRow(idx)
                self.toc_list.blockSignals(False)
                self.db.record_reading_position(self._book_id, int(ch["id"]), 0.0)  # type: ignore[arg-type]
                self.prev_btn.setEnabled(idx > 0)
                self.next_btn.setEnabled(idx < len(self._chapters) - 1)
                break

    def _on_toc_selected(self, row: int) -> None:
        if 0 <= row < len(self._chapters):
            self._active_chapter_index = row
            self._highlight_query = self.search_input.text().strip()
            self._render_active_chapter()

    def _prev_chapter(self) -> None:
        if self._active_chapter_index > 0:
            self.toc_list.setCurrentRow(self._active_chapter_index - 1)

    def _next_chapter(self) -> None:
        if self._active_chapter_index < len(self._chapters) - 1:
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
        full = self.db.get_chapter(int(ch["id"]))
        excerpt = str((full or {}).get("extracted_text") or "")[:240]
        self.favorite_requested.emit(self._book_id, int(ch["id"]), excerpt)

    def _toggle_fullscreen(self) -> None:
        self._is_fullscreen = not self._is_fullscreen
        self.fs_btn.setText("Quitter plein écran" if self._is_fullscreen else "Plein écran")
        self.fullscreen_toggled.emit(self._is_fullscreen)
