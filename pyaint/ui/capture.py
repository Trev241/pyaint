"""Full-screen capture overlay used to teach screen coordinates.

The overlay shows the screenshot taken just before it appears and lets the user
drag a box around the region to teach; the box is lighter than the veil around
it and is confirmed with Enter. A one-point pick keeps the older click
behaviour, used for a single anchor such as the canvas centre.

Before the overlay appears, pyaint is minimized and a clean full-screen
screenshot is taken, so callers can sample colours from the target app rather
than from pyaint's own window -- or from the darkened veil.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

import pyautogui
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox

from pyaint.i18n import tr

INSTRUCTION = (
    "Drag to select the region.\n"
    "Enter confirms · Esc cancels · drag again to redo."
)
OUTSIDE_CAPTURE = "That box is outside the captured screen. Select the region again."


def _to_qimage(image) -> QImage:
    """Convert a Pillow screenshot into a QImage the painter can draw."""
    if image.mode != "RGB":
        image = image.convert("RGB")
    return QImage(
        image.tobytes("raw", "RGB"),
        image.width,
        image.height,
        image.width * 3,
        QImage.Format_RGB888,
    ).copy()


@dataclass
class PickResult:
    points: List[Tuple[int, int]]
    image: object = None  # full-screen PIL image, or None if the grab failed


class _PickOverlay(QDialog):
    def __init__(self, count: int, prompt: str, image=None):
        super().__init__(None)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setCursor(Qt.CrossCursor)
        self.setModal(True)
        self.setMouseTracking(True)
        self._count = count
        self._prompt = prompt
        self._image = image
        self._qimage = None
        self.points: List[Tuple[int, int]] = []
        self._box_physical: Optional[List[Tuple[int, int]]] = None
        self._box_local: Optional[QRect] = None
        self._start_local: Optional[QPoint] = None
        self._start_physical: Optional[Tuple[int, int]] = None
        self._cursor = QPoint()

        if image is None:
            # No screenshot to show: keep the plain translucent veil.
            self.setWindowOpacity(0.4)
            self.setStyleSheet("background: #000000;")
        else:
            self.setWindowOpacity(1.0)

        geometry = QRect()
        for screen in QApplication.screens():
            geometry = geometry.united(screen.geometry())
        self.setGeometry(geometry)
        self._shot_rect = self._shot_geometry()

        self._hint = QLabel(self)
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setWordWrap(True)
        self._hint.setMaximumWidth(min(760, max(240, self.width() - 48)))
        self._hint.setStyleSheet(
            "color: #ffffff; font-size: 16px; font-weight: 600;"
            " background: rgba(0, 0, 0, 175); border-radius: 8px;"
            " padding: 14px 20px;"
        )
        self._update()
        # Single-point prompts sit at the top, away from the click.
        self._place_hint(QPoint(0, self.height()))

    def _shot_geometry(self) -> QRect:
        """The primary screen's rectangle, in this widget's coordinates."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QRect(self.rect())
        geometry = screen.geometry()
        return QRect(geometry.topLeft() - self.geometry().topLeft(), geometry.size())

    def _update(self) -> None:
        if self._count == 1:
            self._hint.setText(
                tr(
                    "{prompt}\n\nClicked {count}/{total} — press Esc to cancel.",
                    prompt=self._prompt,
                    count=len(self.points),
                    total=self._count,
                )
            )
        else:
            self._hint.setText(
                tr(
                    "{prompt}\n\nDrag to select the region.\n"
                    "Enter confirms · Esc cancels · drag again to redo.",
                    prompt=self._prompt,
                )
            )

    def _place_hint(self, cursor: QPoint) -> None:
        """Put the hint on the opposite half from the cursor."""
        self._hint.adjustSize()
        x = max(0, (self.width() - self._hint.width()) // 2)
        if cursor.y() > self.height() // 2:
            y = 24
        else:
            y = max(0, self.height() - self._hint.height() - 24)
        self._hint.move(x, y)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        if self._image is None:
            painter.fillRect(self.rect(), QColor(0, 0, 0))
            return
        if self._qimage is None:
            self._qimage = _to_qimage(self._image)
        painter.drawImage(self._shot_rect, self._qimage)
        veil = QPainterPath()
        veil.addRect(QRectF(self.rect()))
        if self._box_local is not None:
            veil.addRect(QRectF(self._box_local))
        painter.fillPath(veil, QColor(0, 0, 0, 130))
        if self._box_local is not None:
            painter.setPen(QPen(QColor(255, 255, 255), 1))
            painter.drawRect(self._box_local)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        local = event.position().toPoint()
        if self._count == 1:
            qt_point = event.globalPosition().toPoint()
            point = _physical_cursor_pos((qt_point.x(), qt_point.y()))
            self.points.append(point)
            if len(self.points) >= self._count:
                # Accept straight away. The clean screenshot is taken before
                # the overlay appears, so there is nothing left to do here.
                # Hiding a modal QDialog exits its exec() loop immediately with
                # ``Rejected``, so the old ``hide()`` + deferred ``accept()``
                # made ``pick_points`` return ``None`` and silently discarded
                # every taught point.
                self.accept()
            else:
                self._update()
            return
        self._start_local = local
        self._start_physical = _physical_cursor_pos() or (local.x(), local.y())

    def mouseMoveEvent(self, event):  # noqa: N802
        local = event.position().toPoint()
        self._cursor = local
        if self._count != 2 or self._start_local is None:
            return
        self._box_local = QRect(self._start_local, local).normalized()
        self._place_hint(local)
        self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._count != 2 or self._start_local is None:
            return
        start_local = self._start_local
        end_local = event.position().toPoint()
        self._start_local = None
        self._cursor = end_local
        box = QRect(start_local, end_local).normalized()
        if box.width() < 2 or box.height() < 2:
            # A click without a drag is not a region.
            self._box_local = None
            self._box_physical = None
            self.update()
            return
        self._box_local = box
        release = _physical_cursor_pos() or (end_local.x(), end_local.y())
        self._box_physical = [self._start_physical, release]
        self.update()

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self._confirm()
        elif key == Qt.Key_Escape:
            self.reject()

    def _confirm(self) -> None:
        if self._count != 2 or self._box_physical is None:
            return
        if self._image is not None:
            width, height = self._image.size
            outside = any(
                not (0 <= x < width and 0 <= y < height)
                for x, y in self._box_physical
            )
            if outside:
                self._hint.setText(tr(OUTSIDE_CAPTURE))
                self._place_hint(self._cursor)
                return
        self.points = self._box_physical
        self.accept()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.raise_()
        self.activateWindow()
        self.setFocus()


def _window_chain(widget) -> List[object]:
    """Return ``widget`` plus its top-level owner, if it is a separate window."""
    chain = []
    if widget is None or not widget.isVisible():
        return chain
    chain.append(widget)
    owner = widget.parentWidget()
    if owner is not None and owner.isWindow() and owner.isVisible():
        chain.append(owner)
    return chain


def pick_points(
    parent=None, count: int = 2, prompt: str = "Click a point"
) -> Optional[PickResult]:
    """Show the overlay and return the picked points (and a screenshot), or None.

    The window chain is *minimized*, never hidden: hiding a dialog ends its
    ``exec()`` loop, which drops Setup out of its modal loop mid-teach and
    leaves the app looking hung. Minimized windows also stay out of the
    screenshot taken for palette sampling.
    """
    minimized = _window_chain(parent)
    # Make pyaint fully transparent as well as minimized. Windows animates the
    # minimize by default, so a fixed sleep can still catch a half-faded
    # window in the grab; zero opacity removes it from the shot immediately.
    for widget in minimized:
        try:
            widget.setWindowOpacity(0.0)
        except Exception:
            pass
        widget.showMinimized()

    # Grab the target screen *before* the overlay is shown: it is translucent,
    # so grabbing after hiding it can capture the veil (giving darkened, wrong
    # palette colours). Wait briefly for the minimize to finish first so pyaint
    # itself is not in the shot.
    image = None
    try:
        QApplication.processEvents()
        time.sleep(0.15)
        QApplication.processEvents()
        image = pyautogui.screenshot()
    except Exception:
        image = None

    # Built after the grab so the overlay can paint the captured image.
    overlay = _PickOverlay(count, prompt, image)
    try:
        accepted = overlay.exec() == QDialog.Accepted
    finally:
        # Restore owners first so the modal dialog is shown and activated last.
        for widget in reversed(minimized):
            widget.setWindowState(
                (widget.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive
            )
            widget.showNormal()
            try:
                widget.setWindowOpacity(1.0)
            except Exception:
                pass
            widget.raise_()
            widget.activateWindow()
    if not accepted:
        return None
    points = overlay.points
    if image is not None and points:
        width, height = image.size
        if any(not (0 <= x < width and 0 <= y < height) for x, y in points):
            QMessageBox.warning(
                parent,
                "Pyaint",
                tr(
                    "That point is outside the captured screen. Pyaint captures the "
                    "primary monitor; move the target app there and try again."
                ),
            )
            return None
    return PickResult(points, image)


def _physical_cursor_pos(fallback=None):
    """Return the cursor position in physical screen pixels.

    Qt reports global positions in logical (device-independent) pixels, and
    its screen geometry can lag behind a primary-display change. Teaching a
    box from those coordinates then silently carries the old display's scale
    into every later mouse move. ``pyautogui.position()`` asks Windows for the
    physical cursor position, which is the same space as a screenshot and the
    synthetic input calls.
    """
    try:
        point = pyautogui.position()
        return (int(point.x), int(point.y))
    except Exception:
        return fallback
