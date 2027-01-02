"""Main window: navigation bar plus one page per feature."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QMainWindow, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import VERSION_LABEL
from .about_dialog import AboutDialog
from .convert_tab import ConvertTab
from .deck import NavBar
from .geotag_tab import GeotagTab
from .import_tab import ImportTab
from .panorama_tab import PanoramaTab
from .settings_tab import SettingsTab


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # Version always visible so it's clear which build is running.
        self.setWindowTitle(f"KumoCam  v{VERSION_LABEL}")
        self.resize(1280, 860)
        # Allow shrinking well below the layout hints on any axis.
        self.setMinimumSize(1020, 620)

        # Set by the controller while the tray icon is active.
        self.hide_on_close = False

        self.import_tab = ImportTab()
        self.convert_tab = ConvertTab()
        self.settings_tab = SettingsTab()
        scroll = QScrollArea()   # Settings can be taller than the window
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.settings_tab)

        self.nav = NavBar([("Import", "import"), ("Convert", "convert"),
                           ("Panorama", "panorama"), ("Geotag", "geotag"),
                           ("Settings", "settings")], VERSION_LABEL)
        self.nav.about.connect(self._show_about)
        self.pages = QStackedWidget()
        for page in (self.import_tab, self.convert_tab, PanoramaTab(), GeotagTab(), scroll):
            self.pages.addWidget(page)
        self.nav.selected.connect(self._page_selected)

        root = QWidget()
        box = QVBoxLayout(root)
        box.setContentsMargins(14, 14, 14, 10)
        box.setSpacing(12)
        box.addWidget(self.nav)
        box.addWidget(self.pages, stretch=1)
        self.setCentralWidget(root)
        self.nav.select(0)

    def _page_selected(self, index: int):
        self.pages.setCurrentIndex(index)
        if index == 0:
            # The user may have changed columns or the theme in Settings.
            self.import_tab.settings_changed()

    def show_import(self):
        self.nav.select(0)

    def is_busy(self) -> bool:
        worker = self.convert_tab.worker
        return self.import_tab.is_busy() or bool(worker and worker.isRunning())

    def closeEvent(self, event):  # noqa: N802 (Qt API)
        if self.hide_on_close:
            event.ignore()
            self.hide()
        else:
            self.import_tab.shutdown()
            super().closeEvent(event)

    def _show_about(self):
        AboutDialog(self).exec()
