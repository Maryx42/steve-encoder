from pathlib import Path
from fractions import Fraction
from array import array
import sys

from PySide6.QtCore import Qt, QUrl, Signal, QRectF, QPointF, QSize, QProcess, QTimer, QSizeF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QIcon, QPixmap, QShortcut, QKeySequence
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import (
    QGraphicsView,
    QGraphicsScene,
    QFrame,
    QScrollArea,
    QDialog,
    QDialogButtonBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
    QApplication,
    QMenu,
)
from still_image_preview import StillImagePlayer


class TerminalTitleBar(QWidget):
    """Theme-only window chrome; native system dragging handles screen scaling."""
    def __init__(self, window):
        super().__init__(window)
        self.host = window
        self.drag_offset = None
        self.setObjectName("terminalTitleBar")
        row = QHBoxLayout(self)
        self.setFixedHeight(40)
        row.setContentsMargins(0, 0, 2, 0)

        title = QLabel(window.windowTitle())
        window.windowTitleChanged.connect(title.setText)
        title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        title.setFixedHeight(40)
        title.setAttribute(Qt.WA_TransparentForMouseEvents)
        row.addWidget(title)
        row.addStretch()
        minimize = QPushButton()
        minimize.setAccessibleName("Minimize")
        minimize.setToolTip("Minimize")
        minimize.clicked.connect(window.showMinimized)
        close = QPushButton()
        close.setObjectName("titleClose")
        close.setAccessibleName("Close")
        close.setToolTip("Close")
        close.clicked.connect(window.close)
        for button in (minimize, close):
            pixmap = QPixmap(16, 16)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setPen(QPen(QColor("#eeeeda"), 1.5))
            if button is minimize:
                painter.drawLine(3, 8, 13, 8)
            else:
                painter.drawLine(4, 4, 12, 12)
                painter.drawLine(12, 4, 4, 12)
            painter.end()
            button.setIcon(QIcon(pixmap))
            button.setIconSize(QSize(16, 16))
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.NoFocus)
            button.setFixedSize(38, 30)
            row.addWidget(button, 0, Qt.AlignVCenter)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            handle = self.host.windowHandle()
            if handle is None or not handle.startSystemMove():
                self.drag_offset = event.globalPosition().toPoint() - self.host.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.host.move(event.globalPosition().toPoint() - self.drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event):
        self.drag_offset = None
        event.accept()


def add_terminal_title_bar(window, layout):
    if QApplication.instance().property("terminalTheme"):
        window.setWindowFlag(Qt.FramelessWindowHint, True)
        # Explicit padding: an unattached layout reports zero default margins.
        layout.setContentsMargins(11, 0, 11, 11)
        layout.addWidget(TerminalTitleBar(window))


class TrackFades:
    def __init__(self):
        self.in_ms = 0
        self.out_ms = 0

    def clamp(self, start, end):
        length = max(0, end - start)
        self.in_ms = min(self.in_ms, length)
        self.out_ms = min(self.out_ms, length - self.in_ms)

    def gain(self, position, start, end):
        if position < start or position >= end:
            return 0.0
        fade_in = min(1.0, (position - start) / self.in_ms) if self.in_ms else 1.0
        fade_out = min(1.0, (end - position) / self.out_ms) if self.out_ms else 1.0
        return max(0.0, min(fade_in, fade_out))

    def hit(self, x, y, start, end, to_x, top):
        if not top - 7 <= y <= top + 7:
            return None
        first, last = to_x(start + self.in_ms), to_x(end - self.out_ms)
        if min(abs(x - first), abs(x - last)) > 9:
            return None
        return "fade_in" if x <= (first + last) / 2 else "fade_out"

    def drag(self, target, position, start, end):
        if target == "fade_in":
            self.in_ms = max(0, min(position - start, end - start - self.out_ms))
        else:
            self.out_ms = max(0, min(end - position, end - start - self.in_ms))

    def paint(self, painter, start, end, to_x, top, bottom):
        if end <= start:
            return
        left, right = to_x(start), to_x(end)
        first, last = to_x(start + self.in_ms), to_x(end - self.out_ms)
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 95))
        for points in (
            (QPointF(left, top), QPointF(first, top), QPointF(left, bottom)),
            (QPointF(last, top), QPointF(right, top), QPointF(right, bottom))
        ):
            painter.drawPolygon(QPolygonF(points))
        painter.setPen(QPen(QColor("#d6ffe9"), 1.5))
        painter.drawLine(QPointF(left, bottom), QPointF(first, top))
        painter.drawLine(QPointF(last, top), QPointF(right, bottom))
        painter.setBrush(QColor("#d6ffe9"))
        painter.setPen(QPen(QColor("#143113"), 1))
        for x in (first, last):
            painter.drawRect(QRectF(x - 4, top - 4, 8, 8))
        painter.restore()


class VideoPreview(QGraphicsView):
    """Composite the video itself against black so fades share its renderer."""
    def __init__(self):
        super().__init__()
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self.setBackgroundBrush(QColor("#102719" if QApplication.instance().property("terminalTheme") else "black"))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.video_item = QGraphicsVideoItem()
        self.video_item.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.black_backing = scene.addRect(QRectF(), QPen(Qt.NoPen), QColor("black"))
        self.black_backing.setZValue(-1)
        scene.addItem(self.video_item)
        self.video_item.nativeSizeChanged.connect(self.fit_video)

    def videoSink(self):
        return self.video_item.videoSink()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        size = QSizeF(self.viewport().size())
        self.setSceneRect(QRectF(QPointF(0, 0), size))
        self.fit_video()

    def fit_video(self, *args):
        size = QSizeF(self.viewport().size())
        native = self.video_item.nativeSize()
        if native.isEmpty():
            return
        fitted = native.scaled(size, Qt.AspectRatioMode.KeepAspectRatio)
        position = QPointF((size.width() - fitted.width()) / 2, (size.height() - fitted.height()) / 2)
        self.video_item.setSize(fitted)
        self.video_item.setPos(position)
        self.black_backing.setRect(QRectF(position, fitted))

    def set_gain(self, gain):
        self.video_item.setOpacity(min(1.0, max(0.0, gain)))


class TrimTimeline(QSlider):
    trimChanged = Signal(int, int)
    trimReleased = Signal(int)
    fadesChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.trim_start = 0
        self.trim_end = 0
        self.drag_target = None
        self.preview_position = 0
        self.fades = TrackFades()
        self.setMouseTracking(True)
        self.setFixedHeight(76)
        self.setSingleStep(1000)
        self.setPageStep(5000)
        self.setAccessibleName("Video timeline")
        self.setToolTip(
            "Drag Start and End to trim. Gray regions are excluded.\n"
            "Click or drag above the track to seek; release to preview.\n"
            "Drag the light squares at the top of the clip to fade in/out."
        )

    def time_to_x(self, value):
        span = max(1, self.maximum() - self.minimum())
        return 16 + (value - self.minimum()) / span * max(1, self.width() - 32)

    def x_to_time(self, x):
        fraction = min(1.0, max(0.0, (x - 16) / max(1, self.width() - 32)))
        return self.minimum() + round(fraction * (self.maximum() - self.minimum()))

    def set_trim(self, start, end):
        self.trim_start = max(self.minimum(), min(start, self.maximum()))
        self.trim_end = max(self.minimum(), min(end, self.maximum()))
        self.fades.clamp(self.trim_start, self.trim_end)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left = self.time_to_x(self.minimum())
        right = self.time_to_x(self.maximum())
        start = self.time_to_x(self.trim_start)
        end = self.time_to_x(self.trim_end)
        selection_color = QColor("#13bb6c" if self.isEnabled() else "#b8bcc1")
        handle_color = QColor("#143113" if self.isEnabled() else "#888888")

        # The full source stays visible; only the retained region is colored.
        painter.fillRect(QRectF(left, 28, right - left, 22), QColor("#b8bcc1"))
        if end > start:
            painter.fillRect(QRectF(start, 28, end - start, 22), selection_color)

        painter.setPen(QPen(self.palette().text().color(), 1))
        for index in range(11):
            x = left + (right - left) * index / 10
            painter.drawLine(QPointF(x, 51), QPointF(x, 55))

        for x, label in ((start, "Start"), (end, "End")):
            painter.fillRect(QRectF(x - 5, 23, 10, 32), handle_color)
            painter.setPen(QPen(QColor("white"), 1))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(QRectF(x - 5, 23, 10, 32))
            painter.drawLine(QPointF(x, 32), QPointF(x, 46))
            painter.setPen(self.palette().text().color())
            label_x = max(0, min(x - 23, self.width() - 46))
            painter.drawText(QRectF(label_x, 57, 46, 18), Qt.AlignCenter, label)

        painter.setPen(QPen(QColor("white"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(left, 28, right - left, 22))
        self.fades.paint(painter, self.trim_start, self.trim_end, self.time_to_x, 26, 50)

        position = self.preview_position if self.drag_target == "seek" else self.value()
        x = self.time_to_x(position)
        painter.setPen(QPen(QColor("#d24a36"), 2))
        painter.drawLine(QPointF(x, 16), QPointF(x, 52))
        painter.setBrush(QColor("#d24a36"))
        painter.drawPolygon(QPolygonF([
            QPointF(x - 5, 7), QPointF(x + 5, 7), QPointF(x, 15)
        ]))

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or self.maximum() <= self.minimum():
            event.ignore()
            return
        self.setFocus()
        x = event.position().x()
        fade = self.fades.hit(x, event.position().y(), self.trim_start, self.trim_end, self.time_to_x, 26)
        if fade:
            self.drag_target = fade
            self.setCursor(Qt.SizeHorCursor)
            self.move_drag(x)
            event.accept()
            return
        start_x = self.time_to_x(self.trim_start)
        end_x = self.time_to_x(self.trim_end)
        self.drag_target = "seek"
        if event.position().y() >= 22:
            if min(abs(x - start_x), abs(x - end_x)) <= 12:
                # When handles touch, each outer half still selects its handle.
                self.drag_target = "start" if x <= (start_x + end_x) / 2 else "end"
        if self.drag_target == "seek":
            self.setSliderDown(True)
        self.move_drag(x)
        event.accept()

    def move_drag(self, x):
        value = self.x_to_time(x)
        if self.drag_target in ("fade_in", "fade_out"):
            self.fades.drag(self.drag_target, value, self.trim_start, self.trim_end)
            self.fadesChanged.emit()
        elif self.drag_target == "start":
            self.trim_start = max(self.minimum(), min(value, self.trim_end - 1))
            self.trimChanged.emit(self.trim_start, self.trim_end)
        elif self.drag_target == "end":
            self.trim_end = min(self.maximum(), max(value, self.trim_start + 1))
            self.trimChanged.emit(self.trim_start, self.trim_end)
        elif self.drag_target == "seek":
            self.preview_position = value
            self.sliderMoved.emit(value)
        self.update()

    def update_hover_cursor(self, position):
        fade = self.fades.hit(position.x(), position.y(), self.trim_start,
                              self.trim_end, self.time_to_x, 26)
        active = self.drag_target in ("fade_in", "fade_out")
        self.setCursor(Qt.SizeHorCursor if active or (
            self.maximum() > self.minimum() and fade
        ) else Qt.ArrowCursor)

    def mouseMoveEvent(self, event):
        self.update_hover_cursor(event.position())
        if self.drag_target is not None:
            self.move_drag(event.position().x())
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self.drag_target is None:
            event.ignore()
            return
        self.move_drag(event.position().x())
        target = self.drag_target
        self.drag_target = None
        self.update_hover_cursor(event.position())
        if target == "seek":
            self.setSliderDown(False)
            self.setValue(self.preview_position)
        elif target in ("start", "end"):
            self.trimReleased.emit(self.trim_start if target == "start" else self.trim_end)
        self.update()
        event.accept()


class AudioWaveform(QWidget):
    """An audio peak envelope using the video timeline's time scale."""
    chooseRequested = Signal()
    fileDropped = Signal(str)
    slipStarted = Signal()
    slipChanged = Signal(int)
    slipFinished = Signal()
    fadesChanged = Signal()
    volumeChanged = Signal()
    AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg",
                        ".opus", ".wma", ".aif", ".aiff"}

    def __init__(self, timeline, parent=None):
        super().__init__(parent)
        self.timeline = timeline
        self.peaks = []
        self.custom = False
        self.empty_custom = False
        self.drag_hover = False
        # Source time = video time + slip offset; positive offsets reveal later audio.
        self.slip_offset_ms = 0
        self.source_duration_ms = 0
        self.slip_press_x = None
        self.slip_press_offset = 0
        self.slipping = False
        self.fades = TrackFades()
        self.fade_target = None
        self.volume = 1.0
        self.volume_dragging = False
        self.filename = ""
        self.has_audio_source = True
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.message = "Loading audio waveform…"
        self.setFixedHeight(100)
        self.setAccessibleName("Audio waveform")

    def volume_y(self):
        return 68 - self.volume * 40

    def volume_at(self, position):
        return (self.has_audio_source and self.timeline.maximum() > 0
                and self.timeline.time_to_x(self.timeline.trim_start) <= position.x()
                <= self.timeline.time_to_x(self.timeline.trim_end)
                and abs(position.y() - self.volume_y()) <= 5)

    def fade_at(self, position):
        if not self.has_audio_source or self.timeline.maximum() <= 0:
            return None
        if abs(position.y() - 10) > 12:
            return None
        handles = (
            ("fade_in", self.timeline.trim_start + self.fades.in_ms),
            ("fade_out", self.timeline.trim_end - self.fades.out_ms),
        )
        target, time = min(handles, key=lambda item: abs(position.x() - self.timeline.time_to_x(item[1])))
        return target if abs(position.x() - self.timeline.time_to_x(time)) <= 12 else None

    def update_hover_cursor(self, position):
        if self.fade_target or self.fade_at(position):
            self.setCursor(Qt.SizeHorCursor)
        elif self.volume_dragging or self.volume_at(position):
            self.setCursor(Qt.SizeVerCursor)
        elif self.custom and not self.empty_custom:
            self.setCursor(Qt.OpenHandCursor)
        elif self.empty_custom:
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def dropped_path(self, mime):
        if not mime.hasUrls() or len(mime.urls()) != 1:
            return None
        url = mime.urls()[0]
        if not url.isLocalFile():
            return None
        path = Path(url.toLocalFile())
        return str(path) if path.is_file() and path.suffix.lower() in self.AUDIO_EXTENSIONS else None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.has_audio_source and self.timeline.maximum() > 0:
            fade = self.fade_at(event.position())
            if fade:
                self.fade_target = fade
                self.setCursor(Qt.SizeHorCursor)
                event.accept()
                return
        if event.button() == Qt.LeftButton and self.volume_at(event.position()):
            self.volume_dragging = True
            self.setCursor(Qt.SizeVerCursor)
            event.accept()
            return
        if (event.button() == Qt.LeftButton and self.custom and not self.empty_custom
                and self.timeline.maximum() > 0):
            self.slip_press_x = event.position().x()
            self.slip_press_offset = self.slip_offset_ms
            self.slipping = False
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.volume_dragging:
            self.volume = max(0.0, min(1.0, (68 - event.position().y()) / 40))
            self.volumeChanged.emit()
            self.update()
            event.accept()
            return
        if self.fade_target:
            self.fades.drag(self.fade_target, self.timeline.x_to_time(event.position().x()),
                            self.timeline.trim_start, self.timeline.trim_end)
            self.fadesChanged.emit()
            self.update()
            event.accept()
            return
        if self.slip_press_x is None:
            self.update_hover_cursor(event.position())
            super().mouseMoveEvent(event)
            return
        delta = event.position().x() - self.slip_press_x
        if not self.slipping and abs(delta) < QApplication.startDragDistance():
            return
        if not self.slipping:
            self.slipping = True
            self.slipStarted.emit()
        self.setCursor(Qt.ClosedHandCursor)
        offset = self.slip_press_offset - round(delta * self.timeline.maximum() / max(1, self.width() - 32))
        self.slip_offset_ms = max(-self.timeline.maximum(), min(offset, max(self.source_duration_ms, len(self.peaks) * 10)))
        self.slipChanged.emit(self.slip_offset_ms)
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.volume_dragging:
            self.mouseMoveEvent(event)
            self.volume_dragging = False
            self.update_hover_cursor(event.position())
            event.accept()
            return
        if event.button() == Qt.LeftButton and self.fade_target:
            self.mouseMoveEvent(event)
            self.fade_target = None
            self.update_hover_cursor(event.position())
            event.accept()
            return
        if event.button() == Qt.LeftButton and self.slip_press_x is not None:
            if self.slipping:
                self.mouseMoveEvent(event)
                self.slipFinished.emit()
            self.slip_press_x = None
            self.slipping = False
            self.update_hover_cursor(event.position())
            event.accept()
            return
        if event.button() == Qt.LeftButton and self.empty_custom:
            self.chooseRequested.emit()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.volume_at(event.position()):
            self.volume_dragging = False
            self.volume = 1.0
            self.volumeChanged.emit()
            self.update()
            event.accept()
            return
        if event.button() == Qt.LeftButton and self.custom and not self.empty_custom:
            self.slip_press_x = None
            self.slipping = False
            self.chooseRequested.emit()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        if not self.custom or self.empty_custom:
            return
        menu = QMenu(self)
        reset = menu.addAction("Reset audio slip")
        reset.setEnabled(self.slip_offset_ms != 0)
        if menu.exec(event.globalPos()) == reset:
            self.slipStarted.emit()
            self.slip_offset_ms = 0
            self.slipChanged.emit(0)
            self.slipFinished.emit()
            self.update()

    def dragEnterEvent(self, event):
        if self.dropped_path(event.mimeData()):
            self.drag_hover = True
            event.acceptProposedAction()
            self.update()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self.dropped_path(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.drag_hover = False
        self.update()
        event.accept()

    def dropEvent(self, event):
        self.drag_hover = False
        path = self.dropped_path(event.mimeData())
        if path:
            self.fileDropped.emit(path)
            event.acceptProposedAction()
        else:
            event.ignore()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        width = max(1, self.width() - 32)
        painter.fillRect(QRectF(16, 4, width, 88), QColor("#143113"))
        duration = self.timeline.maximum()
        if duration > 0:
            offset = -self.slip_offset_ms if self.custom else 0
            painter.setPen(QColor("#13bb6c"))
            for pixel in range(width):
                time = pixel * duration / width - offset
                if time < 0:
                    continue
                first = int(time / 10)
                last = min(len(self.peaks), max(first + 1, int(((pixel + 1) * duration / width - offset) / 10)))
                peak = max(self.peaks[first:last], default=0)
                painter.drawLine(QPointF(16 + pixel, 48 - peak * 36), QPointF(16 + pixel, 48 + peak * 36))
            painter.setPen(QColor("#38704b"))
            painter.drawLine(QPointF(16, 48), QPointF(16 + width, 48))
            start = 16 + width * self.timeline.trim_start / duration
            end = 16 + width * self.timeline.trim_end / duration
            shade = QColor(155, 155, 155, 155)
            painter.fillRect(QRectF(16, 4, max(0, start - 16), 88), shade)
            painter.fillRect(QRectF(end, 4, max(0, 16 + width - end), 88), shade)
            position = self.timeline.preview_position if self.timeline.isSliderDown() else self.timeline.value()
            x = 16 + width * position / duration
            painter.setPen(QPen(QColor("#d24a36"), 2))
            painter.drawLine(QPointF(x, 4), QPointF(x, 92))
        if self.has_audio_source and duration > 0:
            left = self.timeline.time_to_x(self.timeline.trim_start)
            right = self.timeline.time_to_x(self.timeline.trim_end)
            painter.setPen(QPen(QColor("#eeeeda"), 2))
            painter.drawLine(QPointF(left, self.volume_y()), QPointF(right, self.volume_y()))
            painter.drawText(QRectF(left + 6, 48, max(0, right - left - 12), 22),
                             Qt.AlignLeft | Qt.AlignVCenter, f"Volume {round(self.volume * 100)}%")
            self.fades.paint(painter, self.timeline.trim_start, self.timeline.trim_end,
                             self.timeline.time_to_x, 10, 72)
        if self.filename:
            painter.fillRect(QRectF(20, 73, width - 8, 18), QColor(0, 0, 0, 130))
            painter.setPen(QColor("white"))
            text = painter.fontMetrics().elidedText(self.filename, Qt.ElideRight, max(0, width - 16))
            painter.drawText(QRectF(24, 73, width - 16, 18), Qt.AlignLeft | Qt.AlignVCenter, text)
        if self.message:
            painter.setPen(QColor("white"))
            painter.drawText(QRectF(20, 8, width - 8, 80), Qt.AlignCenter, self.message)
        if self.drag_hover:
            painter.fillRect(QRectF(16, 4, width, 88), QColor(19, 187, 108, 75))
            painter.setPen(QPen(QColor("#13bb6c"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(QRectF(16, 4, width, 88))
        painter.setPen(QPen(QColor("white"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(16, 4, max(1, self.width() - 32), 88))


class VideoEditor(QDialog):
    def __init__(self, video_path, parent, settings=None):
        super().__init__(parent)

        self.video_path = Path(video_path)
        try:
            self.frame_rate = Fraction(str(parent.source_framerate))
            if self.frame_rate <= 0:
                self.frame_rate = None
        except (AttributeError, ValueError, ZeroDivisionError):
            self.frame_rate = None
        self.step_position = None
        self.closing = False
        self.wave_process = None
        self.wave_bytes = bytearray()
        self.wave_error = ""
        self.wave_key = None
        self.enforcing_trim = False

        self.initial_settings = dict(settings or {})
        self.applied_settings = None

        self.setWindowTitle("Video Editor")
        self.setWindowIcon(parent.windowIcon())

        layout = QVBoxLayout(self)
        add_terminal_title_bar(self, layout)
        if QApplication.instance().property("terminalTheme"):
            self.setSizeGripEnabled(True)

        self.video_widget = VideoPreview()
        self.video_widget.setMinimumSize(1, 1)
        layout.addWidget(self.video_widget, 1)

        if self.video_path.suffix.lower() in parent.allowed_image_extensions:
            self.player = StillImagePlayer(
                self,
                round(parent.video_duration * 1000)
            )
        else:
            self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.5)

        self.player.setAudioOutput(self.audio_output)
        self.player.setVideoSink(self.video_widget.videoSink())

        self.time_label = QLabel("00:00.000 / 00:00.000")
        self.time_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        timer_font = self.time_label.font()
        timer_font.setPointSizeF(max(9, timer_font.pointSizeF()) + 2)
        timer_font.setBold(True)
        self.time_label.setFont(timer_font)

        self.seek_slider = TrimTimeline(self)
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setTracking(False)
        self.seek_slider.setEnabled(False)

        controls = QHBoxLayout()
        controls.setSpacing(4)
        self.step_buttons = []
        for amount, icon, description in (
            (-10, "back10", "Back 10 frames"),
            (-1, "back", "Back one frame"),
            (0, "play", "Play (Space)"),
            (1, "forward", "Forward one frame"),
            (10, "forward10", "Forward 10 frames")
        ):
            button = QPushButton()
            button.setAutoDefault(False)
            button.setProperty("transport", True)
            button.setFixedSize(44, 36)
            button.setIconSize(QSize(24, 24))
            button.setIcon(self.transport_icon(icon))
            button.setToolTip(description)
            button.setAccessibleName(description)
            button.setEnabled(False)
            controls.addWidget(button)
            if amount == 0:
                self.play_button = button
            else:
                button.clicked.connect(lambda checked=False, step=amount: self.step_frames(step))
                self.step_buttons.append(button)
        transport_row = QGridLayout()
        transport_row.setColumnStretch(0, 1)
        transport_row.setColumnStretch(2, 1)
        timer_width = self.time_label.sizeHint().width()
        transport_row.setColumnMinimumWidth(0, timer_width)
        transport_row.setColumnMinimumWidth(2, timer_width)
        transport_row.addWidget(self.time_label, 0, 0, Qt.AlignLeft)
        transport_row.addLayout(controls, 0, 1)
        transport_row.addWidget(QWidget(self), 0, 2)
        layout.addLayout(transport_row)
        layout.addWidget(self.seek_slider)
        self.waveform = AudioWaveform(self.seek_slider, self)
        self.waveform.filename = self.video_path.name
        layout.addWidget(self.waveform)
        self.seek_slider.fadesChanged.connect(self.update_fade_preview)
        self.waveform.fadesChanged.connect(self.update_fade_preview)
        self.waveform.volumeChanged.connect(self.update_fade_preview)
        self.seek_slider.trimChanged.connect(self.audio_trim_changed)
        self.seek_slider.sliderMoved.connect(lambda position: self.waveform.update())

        self.audio_mode = "original"
        self.custom_audio_path = None
        self.syncing_custom_audio = False
        self.custom_player = QMediaPlayer(self)
        self.custom_output = QAudioOutput(self)
        self.custom_output.setVolume(0.5)
        self.custom_player.setAudioOutput(self.custom_output)
        self.custom_player.errorOccurred.connect(self.custom_audio_error)
        self.custom_player.mediaStatusChanged.connect(lambda status: self.sync_custom_audio())
        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(100)
        self.sync_timer.timeout.connect(self.sync_custom_audio)
        self.trim_timer = QTimer(self)
        self.trim_timer.setInterval(15)
        self.trim_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.trim_timer.timeout.connect(self.enforce_trim_end)
        self.trim_timer.timeout.connect(self.update_fade_preview)

        audio_controls = QHBoxLayout()
        audio_controls.addWidget(QLabel("Audio source:"))
        self.audio_source_combo = QComboBox()
        self.audio_source_combo.addItem("Original audio", "original")
        self.audio_source_combo.addItem("Silence", "silence")
        self.audio_source_combo.addItem("Custom audio", "custom")
        audio_controls.addWidget(self.audio_source_combo)

        audio_controls.addStretch()
        layout.addLayout(audio_controls)

        self.audio_source_label = QLabel("Using the video's original audio.")
        self.audio_source_label.setTextFormat(Qt.TextFormat.PlainText)
        self.audio_source_label.setWordWrap(True)
        layout.addWidget(self.audio_source_label)

        self.audio_source_combo.currentIndexChanged.connect(self.audio_source_changed)
        self.waveform.chooseRequested.connect(self.choose_audio_file)
        self.waveform.fileDropped.connect(self.load_custom_audio)
        self.waveform.slipStarted.connect(self.pause_for_audio_slip)
        self.waveform.slipChanged.connect(self.audio_slip_changed)
        self.waveform.slipFinished.connect(lambda: self.sync_custom_audio(True))
        self.custom_player.durationChanged.connect(self.custom_duration_changed)

        self.trim_initialized = False
        self.seek_slider.trimReleased.connect(self.seek_to)

        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        self.play_button.clicked.connect(self.toggle_playback)
        self.play_shortcut = QShortcut(QKeySequence("Space"), self)
        self.play_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.play_shortcut.setAutoRepeat(False)
        self.play_shortcut.activated.connect(self.toggle_playback)
        self.seek_slider.valueChanged.connect(self.seek_to)
        self.seek_slider.sliderMoved.connect(
            self.update_time_label
        )

        self.player.durationChanged.connect(self.duration_changed)
        self.player.positionChanged.connect(self.position_changed)
        self.player.playbackStateChanged.connect(
            self.playback_state_changed
        )
        self.player.seekableChanged.connect(
            self.seek_slider.setEnabled
        )
        self.player.seekableChanged.connect(self.update_step_buttons)
        self.player.errorOccurred.connect(self.playback_error)

        self.initial_preview_pending = True
        self.audio_output.setMuted(True)

        self.video_widget.videoSink().videoFrameChanged.connect(
            self.initialize_preview
        )        

        self.player.setSource(
            QUrl.fromLocalFile(str(self.video_path.resolve()))
        )
        self.player.play()

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply
            | QDialogButtonBox.StandardButton.Cancel
        )

        # Apply publishes a snapshot; Cancel never modifies the caller's settings.
        self.buttons.button(
            QDialogButtonBox.StandardButton.Apply
        ).setEnabled(self.player.duration() > 0)
        self.buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply_settings)

        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        first = 1 if QApplication.instance().property("terminalTheme") else 0
        while layout.count() > first:
            item = layout.takeAt(first)
            if item.widget() is not None:
                content_layout.addWidget(item.widget(), item.stretch() if hasattr(item, "stretch") else 0)
            elif item.layout() is not None:
                content_layout.addLayout(item.layout())
            else:
                content_layout.addItem(item)
        content_layout.setStretchFactor(self.video_widget, 1)
        self.video_widget.setMinimumHeight(100)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        layout.addWidget(scroll)

        available = parent.screen().availableGeometry()

        self.resize(
            min(parent.width() * 2, int(available.width() * 0.9)),
            min(parent.height() + 200, int(available.height() * 0.95))
        )
        self.sync_timer.start()
        QTimer.singleShot(0, self.refresh_waveform)

    def apply_settings(self):
        start, end = self.seek_slider.trim_start, self.seek_slider.trim_end
        if end <= start or self.player.error() != QMediaPlayer.Error.NoError:
            self.error_label.setText("Choose a valid video range before applying.")
            self.error_label.show()
            return
        if self.audio_mode == "custom" and (
            self.custom_audio_path is None or not self.custom_audio_path.is_file()
            or self.custom_player.error() != QMediaPlayer.Error.NoError
        ):
            self.audio_source_label.setText("Choose a valid custom audio file before applying.")
            return
        self.applied_settings = {
            "trim_start_ms": start,
            "trim_end_ms": end,
            "audio_mode": self.audio_mode,
            "custom_audio_path": str(self.custom_audio_path) if self.custom_audio_path else None,
            "audio_volume": self.waveform.volume,
            "audio_slip_ms": self.waveform.slip_offset_ms,
            "video_fade_in_ms": self.seek_slider.fades.in_ms,
            "video_fade_out_ms": self.seek_slider.fades.out_ms,
            "audio_fade_in_ms": self.waveform.fades.in_ms,
            "audio_fade_out_ms": self.waveform.fades.out_ms,
        }
        self.accept()

    def restore_settings(self, duration):
        settings = self.initial_settings
        start = max(0, min(settings.get("trim_start_ms", 0), duration - 1))
        end = max(start + 1, min(settings.get("trim_end_ms", duration), duration))
        self.seek_slider.set_trim(start, end)
        for prefix, fades in (("video", self.seek_slider.fades), ("audio", self.waveform.fades)):
            fades.in_ms = max(0, settings.get(prefix + "_fade_in_ms", 0))
            fades.out_ms = max(0, settings.get(prefix + "_fade_out_ms", 0))
            fades.clamp(start, end)
        audio_path = settings.get("custom_audio_path")
        if audio_path:
            self.custom_audio_path = Path(audio_path)
            self.custom_player.setSource(QUrl.fromLocalFile(str(self.custom_audio_path.resolve())))
        self.waveform.volume = max(0.0, min(1.0, settings.get("audio_volume", 1.0)))
        self.waveform.slip_offset_ms = settings.get("audio_slip_ms", 0)
        mode = settings.get("audio_mode", "original")
        index = self.audio_source_combo.findData(mode)
        self.audio_source_combo.setCurrentIndex(max(0, index))
        self.audio_source_changed()
        self.seek_slider.update()

    def transport_icon(self, kind):
        icon = QIcon()
        # Multiple resolutions keep the small geometric icons sharp under DPI scaling.
        for size in (24, 48, 72):
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(size / 24, size / 24)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("white") if QApplication.instance().property("terminalTheme") else self.palette().buttonText().color())
            if kind == "pause":
                painter.drawRect(QRectF(6, 5, 4, 14))
                painter.drawRect(QRectF(14, 5, 4, 14))
            else:
                if kind.startswith("back"):
                    painter.translate(24, 0)
                    painter.scale(-1, 1)
                if kind.endswith("10"):
                    triangles = ((3, 10), (11, 18))
                    painter.drawRect(QRectF(20, 5, 2, 14))
                elif kind == "play":
                    triangles = ((7, 19),)
                else:
                    triangles = ((5, 16),)
                    painter.drawRect(QRectF(18, 5, 2, 14))
                for left, right in triangles:
                    painter.drawPolygon(QPolygonF([
                        QPointF(left, 5), QPointF(right, 12), QPointF(left, 19)
                    ]))
            painter.end()
            icon.addPixmap(pixmap)
        return icon

    def audio_trim_changed(self, start, end):
        self.seek_slider.fades.clamp(start, end)
        self.waveform.fades.clamp(start, end)
        if (not self.initial_preview_pending
                and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and not start <= self.player.position() < end):
            self.player.pause()
            self.custom_player.pause()
        self.waveform.update()
        self.sync_custom_audio(True)
        self.update_fade_preview()

    def update_fade_preview(self):
        if self.closing:
            return
        start, end = self.seek_slider.trim_start, self.seek_slider.trim_end
        position = self.player.position()
        video_fades = self.seek_slider.fades
        # Outside the selection, paused scrubbing still shows the original source.
        video_gain = video_fades.gain(position, start, end) if start <= position <= end else 1.0
        if video_fades.in_ms == 0 and video_fades.out_ms == 0:
            video_gain = 1.0
        elif position == end and video_fades.out_ms == 0:
            video_gain = 1.0
        self.video_widget.set_gain(video_gain)
        audio_gain = self.waveform.fades.gain(position, start, end) * self.waveform.volume
        self.audio_output.setVolume(0.5 * audio_gain)
        self.custom_output.setVolume(0.5 * audio_gain)

    def custom_duration_changed(self, duration):
        self.waveform.source_duration_ms = duration

    def pause_for_audio_slip(self):
        self.player.pause()
        self.custom_player.pause()

    def audio_slip_changed(self, offset):
        self.update_custom_audio_label()

    def update_custom_audio_label(self):
        if self.audio_mode != "custom" or self.custom_audio_path is None:
            return
        self.waveform.filename = self.custom_audio_path.name
        self.audio_source_label.setText(
            "Drag audio to slip; double-click to replace; right-click to reset."
        )
        self.audio_source_label.setToolTip(str(self.custom_audio_path))
        self.waveform.setToolTip(str(self.custom_audio_path))
        self.waveform.update()

    def enforce_trim_end(self, position=None):
        if (self.closing or self.initial_preview_pending or self.enforcing_trim
                or self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState):
            return False
        position = self.player.position() if position is None else position
        end = self.seek_slider.trim_end
        if position < end:
            return False
        self.enforcing_trim = True
        try:
            self.player.pause()
            self.custom_player.pause()
            self.player.setPosition(end)
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(end)
            self.seek_slider.blockSignals(False)
            self.update_time_label(end)
            self.waveform.update()
            self.update_fade_preview()
        finally:
            self.enforcing_trim = False
        return True

    def sync_custom_audio(self, force=False, position=None):
        # Seeking/playing can synchronously emit mediaStatusChanged again.
        if self.closing or self.syncing_custom_audio:
            return
        self.syncing_custom_audio = True
        try:
            if self.closing:
                return
            if self.audio_mode != "custom" or self.custom_audio_path is None or self.initial_preview_pending:
                self.custom_player.pause()
                return
            if self.custom_player.error() != QMediaPlayer.Error.NoError:
                self.custom_player.pause()
                return
            if self.custom_player.mediaStatus() in (
                QMediaPlayer.MediaStatus.NoMedia, QMediaPlayer.MediaStatus.LoadingMedia,
                QMediaPlayer.MediaStatus.InvalidMedia
            ):
                return
            position = self.player.position() if position is None else position
            # Trimming crops a fixed audio source; it does not slide its contents.
            target = position + self.waveform.slip_offset_ms
            inside = (self.seek_slider.trim_start <= position < self.seek_slider.trim_end
                      and 0 <= target < self.custom_player.duration())
            if not inside:
                self.custom_player.pause()
                return
            if force or abs(self.custom_player.position() - target) > 150:
                self.custom_player.setPosition(target)
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                if self.custom_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                    self.custom_player.play()
            else:
                self.custom_player.pause()
        finally:
            self.syncing_custom_audio = False

    def custom_audio_error(self, error, message):
        if self.closing:
            return
        self.custom_player.stop()
        if self.audio_mode == "custom":
            self.audio_source_label.setText(f"Cannot preview custom audio: {message}")

    def stop_waveform(self):
        process = self.wave_process
        self.wave_process = None
        if process is not None:
            process.blockSignals(True)
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(1000)
            process.deleteLater()

    def refresh_waveform(self):
        if self.closing:
            return
        source = self.video_path if self.audio_mode == "original" else self.custom_audio_path
        duration = self.player.duration()
        key = (self.audio_mode, source, duration)
        if key == self.wave_key:
            return
        self.wave_key = key
        self.stop_waveform()
        self.waveform.peaks = []
        self.waveform.custom = self.audio_mode == "custom"
        self.wave_bytes = bytearray()
        self.wave_error = ""
        if self.audio_mode == "silence":
            self.waveform.message = ""
        elif source is None:
            self.waveform.message = "Click to choose an audio file\nor drop an audio file here"
        elif duration <= 0:
            self.waveform.message = "Loading audio waveform…"
        else:
            self.waveform.message = "Building audio waveform…"
            process = QProcess(self)
            self.wave_process = process
            process.readyReadStandardOutput.connect(lambda: self.read_waveform(process))
            process.readyReadStandardError.connect(lambda: self.read_waveform_error(process))
            process.finished.connect(lambda code, status: self.finish_waveform(process, code))
            process.errorOccurred.connect(lambda error: self.waveform_process_error(process, error))
            ffmpeg = getattr(self.parentWidget(), "ffmpeg_path", Path(__file__).parent / "tools" / "ffmpeg.exe")
            command = [
                "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(source),
            ]
            if self.audio_mode == "original":
                command += ["-t", str(duration / 1000)]
            # Custom audio is decoded fully so slipping can reveal later contents.
            command += ["-map", "0:a:0", "-vn", "-ac", "1",
                "-ar", "8000", "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"
            ]
            process.start(str(ffmpeg), command)
        self.waveform.update()

    def read_waveform(self, process):
        if process is not self.wave_process:
            return
        self.wave_bytes.extend(bytes(process.readAllStandardOutput()))
        # Store one peak per 80 samples (10 ms), not the full decoded audio.
        length = len(self.wave_bytes) // 160 * 160
        samples = array("h")
        samples.frombytes(bytes(self.wave_bytes[:length]))
        if sys.byteorder != "little":
            samples.byteswap()
        del self.wave_bytes[:length]
        for index in range(0, len(samples), 80):
            self.waveform.peaks.append(max(abs(value) for value in samples[index:index + 80]) / 32768)

    def read_waveform_error(self, process):
        if process is self.wave_process:
            self.wave_error = (self.wave_error + bytes(process.readAllStandardError()).decode("utf-8", "replace"))[-2000:]

    def finish_waveform(self, process, code):
        if process is not self.wave_process:
            return
        self.read_waveform(process)
        self.read_waveform_error(process)
        if self.wave_bytes:
            samples = array("h")
            samples.frombytes(bytes(self.wave_bytes[:len(self.wave_bytes) // 2 * 2]))
            if sys.byteorder != "little":
                samples.byteswap()
            if samples:
                self.waveform.peaks.append(max(abs(value) for value in samples) / 32768)
            self.wave_bytes.clear()
        if code == 0:
            self.waveform.message = "" if self.waveform.peaks else "No audio samples"
        elif "matches no streams" in self.wave_error:
            self.waveform.message = "No audio track"
        else:
            self.waveform.message = "Audio waveform unavailable"
        self.waveform.setToolTip(self.wave_error if code else "Audio waveform — follows the video trim selection")
        self.waveform.update()
        self.wave_process = None
        process.deleteLater()

    def waveform_process_error(self, process, error):
        if process is self.wave_process and error == QProcess.ProcessError.FailedToStart:
            self.waveform.message = "Could not start FFmpeg for the waveform"
            self.waveform.setToolTip(process.errorString())
            self.waveform.update()
            self.wave_process = None
            process.deleteLater()

    def update_step_buttons(self):
        enabled = (
            self.frame_rate is not None
            and self.player.isSeekable()
            and self.player.duration() > 0
            and not self.initial_preview_pending
            and self.player.error() == QMediaPlayer.Error.NoError
        )
        for button in self.step_buttons:
            button.setEnabled(enabled)

    def step_frames(self, count):
        if not self.step_buttons[0].isEnabled():
            return
        self.player.pause()
        # Retain the requested frame index so rapid clicks don't depend on seek latency.
        frame = self.step_position
        if frame is None:
            frame = round(Fraction(self.player.position(), 1000) * self.frame_rate)
        last_frame = max(0, int(Fraction(max(0, self.player.duration() - 1), 1000) * self.frame_rate))
        frame = min(last_frame, max(0, frame + count))
        self.step_position = frame
        position = round(Fraction(frame * 1000, 1) / self.frame_rate)
        self.player.setPosition(position)
        self.position_changed(position)
        self.sync_custom_audio(True, position)

    @staticmethod
    def format_time(milliseconds):
        total_seconds, milliseconds = divmod(
            max(0, int(milliseconds)), 1000
        )
        minutes, seconds = divmod(total_seconds, 60)

        return f"{minutes:02d}:{seconds:02d}.{milliseconds:03d}"

    def update_time_label(self, position):
        self.time_label.setText(
            f"{self.format_time(position)} / "
            f"{self.format_time(self.player.duration())}"
        )

    def duration_changed(self, duration):
        if hasattr(self, "buttons"):
            self.buttons.button(QDialogButtonBox.StandardButton.Apply).setEnabled(duration > 0)
        self.seek_slider.setRange(0, duration)
        self.play_button.setEnabled(duration > 0)
        self.update_time_label(self.player.position())
        self.update_step_buttons()

        if duration > 0 and not self.trim_initialized:
            self.seek_slider.set_trim(0, duration)
            self.trim_initialized = True
            self.restore_settings(duration)
        else:
            self.seek_slider.set_trim(
                self.seek_slider.trim_start,
                self.seek_slider.trim_end
            )
        self.waveform.update()
        self.refresh_waveform()

    def position_changed(self, position):
        if self.enforce_trim_end(position):
            return
        self.waveform.update()
        self.update_fade_preview()
        if self.seek_slider.isSliderDown():
            return

        # Updating the display must not trigger another seek.
        self.seek_slider.blockSignals(True)
        self.seek_slider.setValue(position)
        self.seek_slider.blockSignals(False)

        self.update_time_label(position)

    def seek_to(self, position):
        self.step_position = None
        if self.player.isSeekable():
            if not self.seek_slider.trim_start <= position < self.seek_slider.trim_end:
                self.player.pause()
                self.custom_player.pause()
            self.player.setPosition(position)
            self.update_time_label(position)
            self.sync_custom_audio(True, position)

    def initialize_preview(self, frame):
        if not self.initial_preview_pending or not frame.isValid():
            return

        self.initial_preview_pending = False
        self.player.pause()
        self.update_audio_preview()
        self.update_step_buttons()
        self.update_fade_preview()

    def update_audio_preview(self):
        self.audio_output.setMuted(
            self.initial_preview_pending or self.audio_mode != "original"
        )
        self.sync_custom_audio(True)
        self.update_fade_preview()

    def audio_source_changed(self):
        self.audio_mode = self.audio_source_combo.currentData()
        self.waveform.custom = self.audio_mode == "custom"
        self.waveform.empty_custom = self.audio_mode == "custom" and self.custom_audio_path is None
        self.waveform.has_audio_source = self.audio_mode != "silence" and not self.waveform.empty_custom
        self.waveform.filename = self.video_path.name if self.audio_mode == "original" else ""
        self.waveform.setCursor(
            Qt.PointingHandCursor if self.waveform.empty_custom
            else Qt.OpenHandCursor if self.waveform.custom else Qt.ArrowCursor
        )
        self.audio_source_label.setToolTip("")
        if self.audio_mode == "original":
            self.audio_source_label.setText("Using the video's original audio.")
        elif self.audio_mode == "silence":
            self.audio_source_label.setText("Audio muted.")
        elif self.custom_audio_path is None:
            self.audio_source_label.setText("Click the empty audio track or drop an audio file onto it.")
        else:
            self.update_custom_audio_label()
        self.update_audio_preview()
        self.refresh_waveform()

    def choose_audio_file(self):
        initial_path = str(self.custom_audio_path or self.video_path.parent)
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Custom Audio",
            initial_path,
            "Audio Files (*.wav *.mp3 *.flac *.m4a *.aac *.ogg *.opus *.wma *.aif *.aiff);;All Files (*)"
        )
        if not file_path:
            return
        self.load_custom_audio(file_path)

    def load_custom_audio(self, file_path):
        candidate = Path(file_path)
        if not candidate.is_file():
            self.audio_source_label.setText("Audio file not found. Choose another file.")
            return
        if candidate.suffix.lower() not in AudioWaveform.AUDIO_EXTENSIONS:
            self.audio_source_label.setText("Unsupported audio file type. Choose an audio file such as WAV, MP3 or FLAC.")
            return
        self.custom_audio_path = candidate
        self.waveform.slip_offset_ms = 0
        self.waveform.source_duration_ms = 0
        self.audio_source_combo.blockSignals(True)
        self.audio_source_combo.setCurrentIndex(self.audio_source_combo.findData("custom"))
        self.audio_source_combo.blockSignals(False)
        self.audio_mode = "custom"
        self.custom_player.setSource(QUrl.fromLocalFile(str(candidate.resolve())))
        self.audio_source_changed()

    def toggle_playback(self):
        if not self.play_button.isEnabled() or self.initial_preview_pending:
            return
        self.step_position = None
        if (
            self.player.playbackState()
            == QMediaPlayer.PlaybackState.PlayingState
        ):
            self.player.pause()
        else:
            start, end = self.seek_slider.trim_start, self.seek_slider.trim_end
            if end <= start:
                return
            if not start <= self.player.position() < end:
                self.player.setPosition(start)
                self.position_changed(start)
                self.sync_custom_audio(True, start)
            self.player.play()

    def playback_state_changed(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        if playing:
            self.step_position = None
            self.trim_timer.start()
        else:
            self.trim_timer.stop()
        self.play_button.setIcon(self.transport_icon("pause" if playing else "play"))
        description = "Pause (Space)" if playing else "Play (Space)"
        self.play_button.setToolTip(description)
        self.play_button.setAccessibleName(description)
        self.sync_custom_audio(True)

    def playback_error(self, error, message):
        self.initial_preview_pending = False
        self.update_audio_preview()
        self.player.stop()        
        self.play_button.setEnabled(False)
        for button in self.step_buttons:
            button.setEnabled(False)
        self.seek_slider.setEnabled(False)
        self.error_label.setText(
            f"Cannot preview this video: {message}"
        )
        self.error_label.show()

    def done(self, result):
        self.closing = True
        self.sync_timer.stop()
        self.trim_timer.stop()
        self.stop_waveform()
        self.custom_player.stop()
        self.custom_player.setSource(QUrl())
        self.initial_preview_pending = False
        self.player.stop()
        self.player.setSource(QUrl())
        super().done(result)

    def showEvent(self, event):
        super().showEvent(event)

        available = self.parentWidget().screen().availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(
            self.parentWidget().frameGeometry().center()
        )

        # Keep the window within the available screen area.
        frame.moveLeft(max(
            available.left(),
            min(frame.left(), available.right() - frame.width() + 1)
        ))
        frame.moveTop(max(
            available.top(),
            min(frame.top(), available.bottom() - frame.height() + 1)
        ))

        self.move(frame.topLeft())
