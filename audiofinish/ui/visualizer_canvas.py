"""Interactive visualizer placement canvas."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QWidget

from audiofinish.core.visualizer_engine import VisualizerConfig, VisualizerEngine


class VisualizerCanvas(QWidget):
    configChanged = pyqtSignal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(640, 360)
        self.setMouseTracking(True)
        self._engine = VisualizerEngine()
        self._config = VisualizerConfig()
        self._background: QPixmap | None = None
        self._dragging = False
        self._resizing = False
        self._last_pos = QPoint()

    @property
    def config(self) -> VisualizerConfig:
        return self._config

    def set_config(self, config: VisualizerConfig) -> None:
        self._config = config.normalized()
        self.configChanged.emit(self._config)
        self.update()

    def set_background(self, path: str | Path | None) -> None:
        self._background = QPixmap(str(path)) if path else None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#F5F5F7"))
        content = self._content_rect()
        painter.fillRect(content, QColor("#FFFFFF"))

        if self._background and not self._background.isNull():
            scaled = self._background.scaled(
                content.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = content.x() + (content.width() - scaled.width()) // 2
            y = content.y() + (content.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)

        rect = self._visualizer_rect()
        frame = self._engine.render_preview_frame(self._config)
        image = QImage(frame.tobytes("raw", "RGBA"), frame.width, frame.height, QImage.Format.Format_RGBA8888)
        painter.drawImage(rect, image)
        painter.setPen(QPen(QColor("#0A84FF"), 2))
        painter.drawRoundedRect(rect, 8, 8)
        painter.fillRect(QRect(rect.right() - 11, rect.bottom() - 11, 10, 10), QColor("#0A84FF"))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        rect = self._visualizer_rect()
        self._last_pos = event.pos()
        self._resizing = QRect(rect.right() - 18, rect.bottom() - 18, 24, 24).contains(event.pos())
        self._dragging = rect.contains(event.pos()) and not self._resizing

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        rect = self._visualizer_rect()
        if not (self._dragging or self._resizing):
            cursor = Qt.CursorShape.SizeFDiagCursor if QRect(rect.right() - 18, rect.bottom() - 18, 24, 24).contains(event.pos()) else Qt.CursorShape.ArrowCursor
            self.setCursor(cursor)
            return
        delta = event.pos() - self._last_pos
        self._last_pos = event.pos()
        cfg = self._config
        scale_x, scale_y = self._canvas_to_video_scale()
        if self._dragging:
            cfg = VisualizerConfig(
                cfg.visualizer_type,
                cfg.x + int(delta.x() * scale_x),
                cfg.y + int(delta.y() * scale_y),
                cfg.width,
                cfg.height,
                cfg.color_hex,
                cfg.opacity,
            )
        else:
            cfg = VisualizerConfig(
                cfg.visualizer_type,
                cfg.x,
                cfg.y,
                cfg.width + int(delta.x() * scale_x),
                cfg.height + int(delta.y() * scale_y),
                cfg.color_hex,
                cfg.opacity,
            )
        self.set_config(cfg)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._dragging = False
        self._resizing = False

    def _content_rect(self) -> QRect:
        margin = 12
        target_ratio = 16 / 9
        available = self.rect().adjusted(margin, margin, -margin, -margin)
        width = available.width()
        height = int(width / target_ratio)
        if height > available.height():
            height = available.height()
            width = int(height * target_ratio)
        x = available.x() + (available.width() - width) // 2
        y = available.y() + (available.height() - height) // 2
        return QRect(x, y, width, height)

    def _canvas_to_video_scale(self) -> tuple[float, float]:
        content = self._content_rect()
        return 1920 / content.width(), 1080 / content.height()

    def _visualizer_rect(self) -> QRect:
        content = self._content_rect()
        sx = content.width() / 1920
        sy = content.height() / 1080
        cfg = self._config.normalized()
        return QRect(
            content.x() + int(cfg.x * sx),
            content.y() + int(cfg.y * sy),
            max(10, int(cfg.width * sx)),
            max(10, int(cfg.height * sy)),
        )
