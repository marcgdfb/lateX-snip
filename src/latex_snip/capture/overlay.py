"""Multi-monitor, DPI-aware frozen-screen region selector for snipping equations."""

from __future__ import annotations

from PIL import Image
from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QScreen,
)
from PySide6.QtWidgets import QWidget

MIN_SNIP_LOGICAL_PX = 8


def qpixmap_to_pil(pixmap: QPixmap) -> Image.Image:
    """Convert a QPixmap into an RGB PIL Image safely (independent of Qt memory)."""
    qimg = pixmap.toImage().convertToFormat(QImage.Format.Format_RGB888)
    width = qimg.width()
    height = qimg.height()
    bytes_per_line = qimg.bytesPerLine()
    raw = bytes(qimg.constBits())
    return Image.frombytes("RGB", (width, height), raw, "raw", "RGB", bytes_per_line, 1).copy()


def crop_high_dpi_pixmap(pixmap: QPixmap, logical_rect: QRect) -> QPixmap:
    """Crop a logical-coordinate selection rectangle from a DPR-scaled QPixmap."""
    dpr = pixmap.devicePixelRatio() or 1.0
    phys_x = max(0, int(round(logical_rect.x() * dpr)))
    phys_y = max(0, int(round(logical_rect.y() * dpr)))
    phys_w = max(1, int(round(logical_rect.width() * dpr)))
    phys_h = max(1, int(round(logical_rect.height() * dpr)))

    phys_w = min(phys_w, max(1, pixmap.width() - phys_x))
    phys_h = min(phys_h, max(1, pixmap.height() - phys_y))
    return pixmap.copy(QRect(phys_x, phys_y, phys_w, phys_h))


class _ScreenSnipOverlay(QWidget):
    """Frameless frozen-screen overlay covering a single monitor at its native DPI."""

    region_selected = Signal(object)  # PIL.Image.Image
    cancelled = Signal()

    def __init__(self, screen: QScreen, screenshot: QPixmap, show_hint: bool = True) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self._screen = screen
        self._screenshot = screenshot
        self._show_hint = show_hint
        self._dragging = False
        self._completed = False
        self._origin = QPoint()
        self._current = QPoint()
        self._cursor_pos = QPoint(-1, -1)

        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(screen.geometry())

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 1. Draw the frozen screenshot at 1:1 logical rect (Qt maps DPR automatically).
        painter.drawPixmap(self.rect(), self._screenshot)

        # 2. Dim the entire screen, leaving the active selection crystal clear.
        scrim_color = QColor(10, 14, 22, 120)
        sel_rect = self._selection_rect()

        if self._dragging and sel_rect.width() > 1 and sel_rect.height() > 1:
            outer = QPainterPath()
            outer.addRect(QRectF(self.rect()))
            inner = QPainterPath()
            inner.addRect(QRectF(sel_rect))
            painter.fillPath(outer.subtracted(inner), scrim_color)

            # Crisp accent border around selected equation
            border_pen = QPen(QColor("#4F8CFF"), 2)
            painter.setPen(border_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(sel_rect)

            # Dimension pill near selection corner
            dpr = self._screenshot.devicePixelRatio() or 1.0
            phys_w = int(round(sel_rect.width() * dpr))
            phys_h = int(round(sel_rect.height() * dpr))
            self._draw_badge(
                painter,
                f"{phys_w} × {phys_h}",
                sel_rect.left(),
                sel_rect.top() - 28 if sel_rect.top() > 34 else sel_rect.bottom() + 8,
            )
        else:
            painter.fillRect(self.rect(), scrim_color)

            # Subtle crosshair guides before dragging
            if self._cursor_pos.x() >= 0 and self.rect().contains(self._cursor_pos):
                guide_pen = QPen(QColor(255, 255, 255, 70), 1, Qt.PenStyle.DashLine)
                painter.setPen(guide_pen)
                painter.drawLine(self._cursor_pos.x(), 0, self._cursor_pos.x(), self.height())
                painter.drawLine(0, self._cursor_pos.y(), self.width(), self._cursor_pos.y())

            if self._show_hint:
                self._draw_top_hint(painter)

        painter.end()

    def _draw_top_hint(self, painter: QPainter) -> None:
        text = "Drag to snip an equation   •   Esc or Right-click to cancel"
        font = QFont("Segoe UI", 10)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        pad_x, pad_y = 16, 8
        w = metrics.horizontalAdvance(text) + pad_x * 2
        h = metrics.height() + pad_y * 2
        x = (self.width() - w) // 2
        y = 22
        pill = QRect(x, y, w, h)
        painter.setPen(QPen(QColor(255, 255, 255, 45), 1))
        painter.setBrush(QColor(17, 24, 39, 215))
        painter.drawRoundedRect(pill, 10, 10)
        painter.setPen(QColor("#F3F4F6"))
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_badge(self, painter: QPainter, text: str, x: int, y: int) -> None:
        font = QFont("Segoe UI", 9)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        w = metrics.horizontalAdvance(text) + 14
        h = metrics.height() + 6
        x = max(6, min(x, self.width() - w - 6))
        y = max(6, min(y, self.height() - h - 6))
        rect = QRect(x, y, w, h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(17, 24, 39, 220))
        painter.drawRoundedRect(rect, 5, 5)
        painter.setPen(QColor("#E5E7EB"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _selection_rect(self) -> QRect:
        return QRect(self._origin, self._current).normalized()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.RightButton:
            self.cancelled.emit()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            pos = event.position().toPoint()
            self._origin = pos
            self._current = pos
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position().toPoint()
        self._cursor_pos = pos
        if self._dragging:
            self._current = pos
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() != Qt.MouseButton.LeftButton or not self._dragging or self._completed:
            return
        self._dragging = False
        self._current = event.position().toPoint()
        sel = self._selection_rect()
        if sel.width() < MIN_SNIP_LOGICAL_PX or sel.height() < MIN_SNIP_LOGICAL_PX:
            self.update()
            return

        self._completed = True
        cropped = crop_high_dpi_pixmap(self._screenshot, sel)
        pil_img = qpixmap_to_pil(cropped)
        # Defer emission until after mouseReleaseEvent unwinds so tearing down overlays
        # never happens synchronously inside this widget's own mouse handler.
        QTimer.singleShot(0, lambda img=pil_img: self.region_selected.emit(img))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()


class SnipController(QObject):
    """Coordinates frozen-screen capture across every connected monitor."""

    snipped = Signal(object)  # PIL.Image.Image
    cancelled = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._overlays: list[_ScreenSnipOverlay] = []

    @property
    def is_active(self) -> bool:
        return bool(self._overlays)

    def start_snip(self) -> None:
        """Freeze all screens immediately and open snipping overlays."""
        if self._overlays:
            self.cancel()
            return

        screens = QGuiApplication.screens()
        if not screens:
            self.cancelled.emit()
            return

        # Grab every screen BEFORE showing any overlay window so the display freezes cleanly.
        captures: list[tuple[QScreen, QPixmap]] = []
        for screen in screens:
            pixmap = screen.grabWindow(0)
            if not pixmap.isNull():
                captures.append((screen, pixmap))

        if not captures:
            self.cancelled.emit()
            return

        cursor_pos = QCursor.pos()
        active_overlay: _ScreenSnipOverlay | None = None

        for screen, pixmap in captures:
            is_cursor_screen = screen.geometry().contains(cursor_pos)
            overlay = _ScreenSnipOverlay(screen, pixmap, show_hint=is_cursor_screen)
            overlay.region_selected.connect(self._on_region_selected)
            overlay.cancelled.connect(self._on_cancelled)
            self._overlays.append(overlay)
            if is_cursor_screen:
                active_overlay = overlay

        for overlay in self._overlays:
            overlay.show()
            overlay.raise_()

        target = active_overlay or self._overlays[0]
        target.activateWindow()
        target.setFocus()

    def cancel(self) -> None:
        if not self._overlays:
            return
        self._close_all()
        self.cancelled.emit()

    def _on_region_selected(self, image: Image.Image) -> None:
        # Emit first while this process still holds foreground focus from the overlay click,
        # so the preview popup can activate cleanly before the overlays disappear.
        self.snipped.emit(image)
        self._close_all()

    def _on_cancelled(self) -> None:
        self._close_all()
        self.cancelled.emit()

    def _close_all(self) -> None:
        overlays = self._overlays
        self._overlays = []
        for overlay in overlays:
            overlay.hide()
            overlay.deleteLater()
