"""App controller: owns the window, the tray icon, the camera watcher and
the single-instance channel."""

from __future__ import annotations

import getpass
import time
from typing import List, Optional

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .. import __version__
from ..core import autostart
from ..core.camera_watch import CameraWatcher
from .deck import DeckDialog
from .settings_tab import get_bool_setting
from .sound import play

SERVER_NAME = f"KumoCam-{getpass.getuser()}"


def handed_to_running_copy(background: bool) -> bool:
    """True when another KumoCam already runs and took over this launch.
    A copy of a DIFFERENT version is asked to quit instead, so launching a
    new build never brings the old one back from the tray."""
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(300):
        return False
    verb = "background" if background else "show"
    sock.write(f"{verb} {__version__}\n".encode())
    sock.waitForBytesWritten(500)
    sock.waitForReadyRead(1500)
    reply = bytes(sock.readAll()).decode(errors="replace").strip()
    sock.disconnectFromServer()
    if reply != "quitting":
        return True
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        probe = QLocalSocket()
        probe.connectToServer(SERVER_NAME)
        if not probe.waitForConnected(200):
            return False
        probe.abort()
        time.sleep(0.2)
    return True


class AppController(QObject):
    def __init__(self, app: QApplication, background: bool = False):
        super().__init__(app)
        self.app = app
        self.window = None
        self.tray: Optional[QSystemTrayIcon] = None
        self._prompt: Optional[DeckDialog] = None

        self.server = QLocalServer(self)
        QLocalServer.removeServer(SERVER_NAME)   # stale socket after a crash
        self.server.listen(SERVER_NAME)
        self.server.newConnection.connect(self._other_launch)

        self.watcher = CameraWatcher(self)
        self.watcher.connected.connect(self.camera_connected)
        self.watcher.drives_changed.connect(self._drives_changed)
        self.watcher.start()   # also keeps the drive list in the window fresh
        self.apply_settings()
        if not background:
            self.show_window()

    # ----------------------------------------------------------- settings
    def apply_settings(self):
        """Match the watcher, the tray and the login entry to Settings."""
        ask = get_bool_setting("watch_camera", True)
        resident = ask and get_bool_setting("run_in_background", False)
        if resident and self.tray is None and QSystemTrayIcon.isSystemTrayAvailable():
            self._create_tray()
        elif not resident and self.tray is not None:
            self.tray.hide()
            self.tray.deleteLater()
            self.tray = None
        # Without a tray icon, closing the window must really quit.
        self.app.setQuitOnLastWindowClosed(self.tray is None)
        if self.window is not None:
            self.window.hide_on_close = self.tray is not None
        if resident:
            try:
                autostart.set_enabled(True)   # also repairs a moved app path
            except OSError:
                pass

    def _create_tray(self):
        icon = self.app.windowIcon()
        self.tray = QSystemTrayIcon(icon if not icon.isNull() else QIcon(), self)
        self.tray.setToolTip(f"KumoCam v{__version__}, waiting for the camera")
        menu = QMenu()
        menu.addAction("Open KumoCam", self.show_window)
        menu.addSeparator()
        menu.addAction("Quit", self.quit)
        self._tray_menu = menu   # setContextMenu does not take ownership
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.show_window()
            if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick)
            else None)
        self.tray.show()

    def quit(self):
        if self._busy():
            self.show_window()
            answer = QMessageBox.question(
                self.window, "Still working",
                "KumoCam is still working on your files. Quit anyway?")
            if answer != QMessageBox.Yes:
                return
        self.app.quit()

    # ------------------------------------------------------------- window
    def show_window(self):
        if self.window is None:   # built on demand: the tray stays light
            from .main_window import MainWindow
            self.window = MainWindow()
            self.window.hide_on_close = self.tray is not None
            self.window.settings_tab.watch_changed.connect(self.apply_settings)
        if self.window.isMinimized():
            self.window.showNormal()
        else:
            self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _busy(self) -> bool:
        return self.window is not None and self.window.is_busy()

    def _other_launch(self):
        sock = self.server.nextPendingConnection()
        if sock is None:
            return
        if not sock.waitForReadyRead(500):
            sock.close()
            return
        verb, _, version = bytes(sock.readAll()).decode(errors="replace").strip().partition(" ")
        replace = version != __version__ and not self._busy()
        sock.write(b"quitting\n" if replace else b"ok\n")
        sock.waitForBytesWritten(500)
        if replace:
            self.server.close()
            self.app.quit()
        elif verb == "show":
            self.show_window()

    # ------------------------------------------------------------- camera
    def _drives_changed(self):
        if self.window is not None:
            self.window.import_tab.refresh_volumes()

    def camera_connected(self, volumes: List):
        """Open the app and ask whether to sync the new files."""
        if not get_bool_setting("watch_camera", True):
            return
        self.show_window()
        if self._busy() or self._prompt is not None:
            return
        self.window.show_import()
        import_tab = self.window.import_tab
        import_tab.refresh_volumes()

        drives = ", ".join(v.display for v in volumes)
        target = import_tab.edit_target.text().strip() or "you will choose it next"
        dialog = DeckDialog(
            self.window, "Osmo Pocket connected",
            f"Import the new files now?\n\nFrom: {drives}\nTo: {target}\n\n"
            "Files already in the target are skipped. "
            "Nothing is deleted from the camera.",
            "Import new files", "Not now")
        dialog.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        paths = [v.path for v in volumes]

        def answered(result):
            self._prompt = None
            dialog.deleteLater()
            if result == DeckDialog.Accepted:
                import_tab.sync_new_files(paths)

        dialog.finished.connect(answered)
        self._prompt = dialog
        dialog.open()
        play("connect")
