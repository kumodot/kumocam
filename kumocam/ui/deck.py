"""Painted controls of the "tape deck" look: icons, buttons, switches,
storage cells and the files-per-day chart. Every color comes from theme.py."""

from __future__ import annotations

from datetime import date
from typing import List, Optional, Tuple

from PySide6.QtCore import QByteArray, QEvent, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QStyle,
    QStyledItemDelegate, QToolTip, QVBoxLayout, QWidget,
)

from .sound import play
from .theme import color

# 24x24 line icons. '{c}' = current color.
ICONS = {
    "import": '<path d="M12 3v10M7.5 9 12 13.5 16.5 9M4 15v5h16v-5"/>',
    "convert": '<path d="M4 9a8 8 0 0 1 14-3l2 2M20 3v5h-5M20 15a8 8 0 0 1-14 3l-2-2M4 21v-5h5"/>',
    "panorama": '<path d="M3 6c6 2.4 12 2.4 18 0v12c-6-2.4-12-2.4-18 0zM9 7.4v9.2M15 7.4v9.2"/>',
    "geotag": '<path fill="{c}" stroke="none" fill-rule="evenodd" d="M12 2a7 7 0 0 0-7 7c0 5 7 13 7 13s7-8 7-13a7 7 0 0 0-7-7zm0 4.4a2.6 2.6 0 1 1 0 5.2 2.6 2.6 0 0 1 0-5.2z"/>',
    "settings": '<path d="M12 2.5 20.3 7.2v9.6L12 21.5 3.7 16.8V7.2z"/><circle cx="12" cy="12" r="3"/>',
    "scan": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "stop": '<path fill="{c}" stroke="none" d="M6 6h12v12H6z"/>',
    "eject": '<path fill="{c}" stroke="none" d="M12 5l8 9H4zM4 16.5h16V19H4z"/>',
    "folder": '<path d="M3 6h6l2 2h10v11H3z"/>',
    "folder_add": '<path d="M3 6h6l2 2h10v11H3zM12 10.5v6M9 13.5h6"/>',
    "refresh": '<path d="M19 8a8 8 0 1 0 1 6M20 3v5.500h-5.500"/>',
    "trash": '<path d="M4 6.500h16M9 6.500V4h6v2.500M6 6.500 7 20h10l1-13.500M10 10v6.500M14 10v6.500"/>',
    "close": '<path d="M5.500 5.500l13 13M18.500 5.500l-13 13"/>',
}


def pixmap(name: str, tint: QColor, size: int, ratio: float = 2.0) -> QPixmap:
    c = tint.name()
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{c}" stroke-width="1.8">{ICONS[name].replace("{c}", c)}</svg>')
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pm.setDevicePixelRatio(ratio)
    return pm


class DeckButton(QPushButton):
    """Push button with a tinted icon.
    role: '' | 'new' | 'new_line' | 'hot' | 'tool' | 'nav' (see theme.py)."""

    # role -> (normal, hover/checked) palette names
    _TINTS = {"": ("text", "accent"), "new": ("on_new", "on_new"),
              "new_line": ("new_text", "on_new"), "hot": ("hot", "bg"),
              "tool": ("text_dim", "text"), "nav": ("accent", "accent_text")}

    def __init__(self, text: str = "", icon: str = "", role: str = "",
                 size: int = 18, parent=None):
        super().__init__(text, parent)
        self._icon, self._role, self._size = icon, role, size
        if role:
            self.setProperty("role", role)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: play("click"))
        self._tint()

    def set_icon_name(self, icon: str):
        self._icon = icon
        self._tint()

    def set_role(self, role: str):
        if role != self._role:
            self._role = role
            self.setProperty("role", role)
            self.style().unpolish(self)
            self.style().polish(self)
            self._tint()

    def _tint(self):
        if not self._icon:
            return
        normal, active = self._TINTS[self._role]
        if self.property("accent"):
            normal = active = "accent_text"
        # Qt has no hover icon state for push buttons: swap it by hand.
        if self._role == "nav":
            active = active if self.isChecked() else normal
        elif not self.underMouse():
            active = normal
        icon = QIcon(pixmap(self._icon, color(active), self._size))
        icon.addPixmap(pixmap(self._icon, color("text_dim"), self._size), QIcon.Disabled)
        self.setIcon(icon)
        self.setIconSize(QSize(self._size, self._size))

    def event(self, e):
        if e.type() in (QEvent.Enter, QEvent.Leave, QEvent.StyleChange):
            result = super().event(e)
            self._tint()
            return result
        return super().event(e)


class DeckSwitch(QCheckBox):
    """A QCheckBox drawn as a label with a switch on the right."""

    W, H = 42, 18

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.clicked.connect(lambda: play("click"))   # user clicks only

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        fm = QFontMetrics(self.font())
        return QSize(fm.horizontalAdvance(self.text()) + self.W + 14,
                     max(26, fm.height() + 6))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return self.sizeHint()

    def hitButton(self, pos) -> bool:  # noqa: N802 (Qt API)
        return self.rect().contains(pos)

    def paintEvent(self, _event):  # noqa: N802 (Qt API)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        enabled, on = self.isEnabled(), self.isChecked()
        font = self.font()
        font.setBold(False)
        p.setFont(font)
        p.setPen(color("text" if enabled else "text_dim"))
        p.drawText(self.rect().adjusted(0, 0, -self.W - 8, 0),
                   Qt.AlignLeft | Qt.AlignVCenter, self.text())
        track = QRectF(self.width() - self.W - 0.5, (self.height() - self.H) / 2,
                       self.W, self.H)
        lit = on and enabled
        edge = color("text") if self.hasFocus() else color("accent" if lit else "border")
        p.setPen(QPen(edge, 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(track, self.H / 2, self.H / 2)
        knob_w = 19
        x = track.right() - knob_w - 3 if on else track.left() + 3
        p.setPen(Qt.NoPen)
        p.setBrush(color("accent" if lit else "off"))
        p.drawRoundedRect(QRectF(x, track.top() + 3, knob_w, self.H - 6), 6, 6)
        p.end()


def draw_cells(p: QPainter, rect: QRect, used: float, new: float, dim: bool = False):
    """Storage bar made of cells. `new` = the part of `used` (0..1) taken by
    files that were not imported yet."""
    count = max(8, rect.width() // 9)
    step = rect.width() / count
    lit = round(used * count)
    fresh = min(lit, max(1, round(new * count))) if new > 0 else 0
    for i in range(count):
        name = "off" if i >= lit else ("new" if i >= lit - fresh else "accent")
        c = color(name)
        if dim and i < lit:
            c.setAlpha(110)
        p.fillRect(QRectF(rect.left() + i * step, rect.top(), step - 3, rect.height()), c)


class SourceDelegate(QStyledItemDelegate):
    """Source row: check box, drive name, usage and storage cells.
    INFO role holds {'name', 'used', 'total', 'new'} (bytes)."""

    INFO = Qt.UserRole + 1
    ROW = 44

    def sizeHint(self, _option, _index) -> QSize:  # noqa: N802 (Qt API)
        return QSize(180, self.ROW)

    def paint(self, p: QPainter, option, index):
        info = index.data(self.INFO) or {}
        checked = Qt.CheckState(index.data(Qt.CheckStateRole)) == Qt.Checked
        r = option.rect.adjusted(1, 2, -4, -4)
        p.save()
        box = QRect(r.left(), r.top() + 2, 13, 13)
        focused = bool(option.state & (QStyle.State_HasFocus | QStyle.State_MouseOver))
        p.setPen(color("text" if focused else "accent"))
        p.drawRect(box)
        if checked:
            p.fillRect(box.adjusted(3, 3, -2, -2), color("accent"))
        used, total = info.get("used", 0), info.get("total", 0)
        usage = f"{used / 1e9:.0f} of {total / 1e9:.0f} GB" if total else ""
        text = QRect(r.left() + 23, r.top(), r.width() - 23, 18)
        fm = QFontMetrics(option.font)
        p.setFont(option.font)
        p.setPen(color("text" if checked else "text_dim"))
        p.drawText(text, Qt.AlignRight | Qt.AlignVCenter, usage)
        name = fm.elidedText(info.get("name", index.data()), Qt.ElideMiddle,
                             text.width() - fm.horizontalAdvance(usage) - 12)
        p.drawText(text, Qt.AlignLeft | Qt.AlignVCenter, name)
        if total:
            draw_cells(p, QRect(text.left(), text.bottom() + 5, text.width() + 3, 13),
                       used / total, info.get("new", 0) / total, dim=not checked)
        p.restore()

    def editorEvent(self, event, model, option, index):  # noqa: N802 (Qt API)
        if event.type() in (QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
            if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                on = Qt.CheckState(index.data(Qt.CheckStateRole)) == Qt.Checked
                model.setData(index, Qt.Unchecked if on else Qt.Checked, Qt.CheckStateRole)
            return True   # the whole row is the target
        return super().editorEvent(event, model, option, index)


class DayChart(QWidget):
    """Files on the camera per shooting day; the new ones in yellow."""

    MAX_DAYS = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self._days: List[Tuple[date, int, int]] = []   # day, total, new
        self.setMinimumSize(120, 70)
        self.setMouseTracking(True)

    def set_days(self, days: List[Tuple[date, int, int]]):
        self._days = sorted(days)[-self.MAX_DAYS:]
        self.update()

    def _step(self) -> float:
        return min(26.0, self.width() / max(1, len(self._days)))

    def paintEvent(self, _event):  # noqa: N802 (Qt API)
        if not self._days:
            return
        p = QPainter(self)
        base = self.height() - 19
        top = max(total for _, total, _ in self._days)
        step = self._step()
        for i, (_, total, new) in enumerate(self._days):
            h = max(3, round((base - 4) * total / top))
            h_new = max(3, round(h * new / total)) if new else 0
            x, w = i * step, max(3.0, step - 4)
            p.fillRect(QRectF(x, base - h, w, h - h_new), color("accent"))
            if h_new:
                p.fillRect(QRectF(x, base - h_new, w, h_new), color("new"))
        p.setPen(color("border"))
        end = int(len(self._days) * step)
        p.drawLine(0, base + 2, end, base + 2)
        p.setPen(color("text_dim"))
        labels = QRect(0, base + 4, max(end - 4, 100), 15)
        p.drawText(labels, Qt.AlignLeft | Qt.AlignVCenter, _day(self._days[0][0]))
        if len(self._days) > 1 and end > 110:
            p.drawText(labels, Qt.AlignRight | Qt.AlignVCenter, _day(self._days[-1][0]))
        p.end()

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt API)
        i = int(event.position().x() / self._step()) if self._days else -1
        if 0 <= i < len(self._days):
            day, total, new = self._days[i]
            QToolTip.showText(event.globalPosition().toPoint(),
                              f"{_day(day)}: {total} files, {new} new", self)
        else:
            QToolTip.hideText()


def _day(d: date) -> str:
    return f"{d.day} {d.strftime('%b')}"


class FitLabel(QLabel):
    """One-line title that shrinks to fit instead of being cut off."""

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, _event):  # noqa: N802 (Qt API)
        p = QPainter(self)
        font = self.font()
        need = QFontMetrics(font).horizontalAdvance(self.text())
        if need > self.width():
            font.setPixelSize(max(12, int(font.pixelSize() * self.width() / need)))
        p.setFont(font)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, self.text())
        p.end()


def label(text: str = "", kind: str = "") -> QLabel:
    lbl = QLabel(text)
    if kind:
        lbl.setProperty("kind", kind)
    return lbl


def line(direction: str) -> QFrame:
    f = QFrame()
    f.setProperty("line", direction)
    if direction == "h":
        f.setFixedHeight(1)
    else:
        f.setFixedWidth(1)
    return f


class DeckDialog(QDialog):
    """Themed message box. Unlike QMessageBox it does not trigger the
    Windows alert sound, which would play over ours."""

    EXTRA = 2   # exec() result of the third button

    def __init__(self, parent, title: str, text: str, primary: str = "OK",
                 secondary: str = "", extra: str = ""):
        super().__init__(parent)
        self.setObjectName("deckDialog")
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 18)
        box.setSpacing(14)
        head = FitLabel(title)
        head.setProperty("kind", "title")
        box.addWidget(head)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(body)
        row = QHBoxLayout()
        row.addStretch(1)
        if extra:
            btn = DeckButton(extra, "trash", "hot", 16)
            btn.setFixedHeight(40)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda: self.done(self.EXTRA))
            row.addWidget(btn)
        if secondary:
            btn = QPushButton(secondary)
            btn.setFixedHeight(40)
            btn.clicked.connect(self.reject)
            row.addWidget(btn)
        self.primary = DeckButton(primary, role="new" if secondary else "")
        self.primary.setFixedHeight(40)
        self.primary.setMinimumWidth(180 if secondary else 100)
        self.primary.setDefault(True)
        self.primary.clicked.connect(self.accept)
        row.addWidget(self.primary)
        box.addLayout(row)


def tell(parent, title: str, text: str, sound: str = ""):
    """Show a result, with a sound: 'fanfare', 'error' or none."""
    if sound:
        play(sound)
    DeckDialog(parent, title, text).exec()


class NavBar(QFrame):
    """Top bar: app name, one button per page, version and About."""

    selected = Signal(int)
    about = Signal()

    def __init__(self, pages: List[Tuple[str, str]], version: str, parent=None):
        super().__init__(parent)
        self.setObjectName("navBar")
        self.setFixedHeight(52)
        row = QHBoxLayout(self)
        row.setContentsMargins(1, 1, 1, 1)
        row.setSpacing(0)
        logo = QLabel("KUMOCAM")
        logo.setObjectName("navLogo")
        logo.setAlignment(Qt.AlignCenter)
        row.addWidget(logo)
        self.buttons: List[DeckButton] = []
        for i, (text, icon) in enumerate(pages):
            btn = DeckButton("  " + text, icon, "nav", 20)
            btn.setCheckable(True)
            btn.setSizePolicy(btn.sizePolicy().horizontalPolicy(),
                              logo.sizePolicy().Policy.Expanding)
            btn.clicked.connect(lambda _=False, n=i: self.select(n))
            self.buttons.append(btn)
            row.addWidget(btn)
        row.addStretch(1)
        btn_about = QPushButton("About")
        btn_about.setFlat(True)
        btn_about.setCursor(Qt.PointingHandCursor)
        btn_about.clicked.connect(self.about)
        row.addWidget(btn_about)
        ver = QLabel(f"v{version}")
        ver.setObjectName("navVersion")
        row.addWidget(ver)
        self.current: Optional[int] = None

    def select(self, index: int):
        self.current = index
        for i, btn in enumerate(self.buttons):
            btn.setChecked(i == index)
            btn._tint()
        self.selected.emit(index)
