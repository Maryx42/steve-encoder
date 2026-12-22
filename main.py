import sys
import subprocess
import tempfile
import shutil
import json
import os

from pathlib import Path
from mux_usm import mux_usm
from video_editor import VideoEditor, add_terminal_title_bar
from PySide6.QtCore import QThread, Signal, Qt, QRectF
from PySide6.QtGui import QPixmap, QPainter, QFontDatabase, QImageReader, QIcon

from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QFrame,
    QVBoxLayout,
    QPushButton,
    QLabel,
    QFileDialog,
    QComboBox,
    QSpinBox,
    QProgressBar,
    QMessageBox,
    QScrollArea,
    QSizePolicy
)

class FFmpegWorker(QThread):
    progress_changed = Signal(int)
    conversion_done = Signal(bool, str)

    def __init__(self, command, duration=0):
        super().__init__()

        self.command = command
        self.duration = duration
        self.process = None
        self.cancelled = False

    def run(self):
        output_lines = []

        self.process = subprocess.Popen(
            self.command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW
        )

        for line in self.process.stdout:
            line = line.strip()
            output_lines.append(line)

            if line.startswith("out_time_us="):
                value = line.split("=", 1)[1]

                try:
                    current_time = int(value) / 1_000_000
                except ValueError:
                    continue

                if self.duration > 0:
                    percentage = int(
                        (current_time / self.duration) * 100
                    )

                    self.progress_changed.emit(
                        min(percentage, 100)
                    )

        self.process.wait()

        if self.cancelled:
            self.conversion_done.emit(
                False,
                "cancelled"
            )

        elif self.process.returncode == 0:
            self.progress_changed.emit(100)

            self.conversion_done.emit(
                True,
                "Video conversion completed"
            )

        else:
            error_message = "\n".join(output_lines)

            self.conversion_done.emit(
                False,
                error_message
            )

    def cancel(self):
        self.cancelled = True

        if self.process and self.process.poll() is None:
            self.process.terminate()

class USMWorker(QThread):
    encoding_done = Signal(bool, str)

    def __init__(
        self,
        video_path,
        audio_path,
        output_path,
        ffprobe_path
    ):
        super().__init__()

        self.video_path = video_path
        self.audio_path = audio_path
        self.output_path = output_path
        self.ffprobe_path = ffprobe_path
        self.cancelled = False

    def run(self):
        try:
            if not self.cancelled:
                mux_usm(
                    self.video_path,
                    self.audio_path,
                    self.output_path,
                    self.ffprobe_path
                )

        except Exception as exc:
            self.encoding_done.emit(
                False,
                "cancelled" if self.cancelled else str(exc)
            )
            return

        self.encoding_done.emit(
            not self.cancelled,
            "cancelled"
            if self.cancelled
            else "USM encoding completed"
        )

    def cancel(self):
        # Let an active mux finish, then discard its result.
        self.cancelled = True

class DropArea(QFrame):
    file_dropped = Signal(str)
    clicked = Signal()

    def __init__(self):
        super().__init__()

        self.setAcceptDrops(True)
        self.input_enabled = True

        self.label = QLabel(
            "Click to select a video, GIF or image\nor drop one here",
            self
        )


        self.label.setAlignment(Qt.AlignCenter)
        self.label.setScaledContents(False)

        self.has_preview = False
        self.preview_pixmap = None
        self.source_preview = None

        self.artwork = QLabel(self)
        self.artwork.setStyleSheet("border: none; background: transparent;")
        self.artwork.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.artwork_pixmap = QPixmap(
            str(Path(__file__).parent / "assets" / "Steve_Artwork.png")
        )

        self.reset_style()

    def set_input_enabled(self, enabled):
        self.input_enabled = enabled
        self.setAcceptDrops(enabled)

    def mousePressEvent(self, event):
        if self.input_enabled:
            self.clicked.emit()
    
    def dragEnterEvent(self, event):
        if not self.input_enabled:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()

            if urls and urls[0].isLocalFile():
                self.setStyleSheet("""
                    border: 2px dashed #9a9a9a;
                    border-radius: 8px;
                    background-color: #e4e4e4;
                """)

                self.label.setStyleSheet("""
                    border: none;
                    background: transparent;
                """)

                if QApplication.instance().property("terminalTheme"):
                    self.setStyleSheet("")
                    self.setProperty("dragActive", True)
                    self.style().unpolish(self)
                    self.style().polish(self)
                self.label.setText("Release to load file")

                event.acceptProposedAction()

    def dropEvent(self, event):
        if not self.input_enabled:
            event.ignore()
            return
        urls = event.mimeData().urls()

        self.reset_style()

        if not urls:
            return

        file_path = urls[0].toLocalFile()

        if file_path:
            self.file_dropped.emit(file_path)

    def dragLeaveEvent(self, event):
        self.reset_style()

    def reset_style(self):
        if QApplication.instance().property("terminalTheme"):
            self.setStyleSheet("")
            self.setProperty("dragActive", False)
            self.setProperty("hasPreview", self.has_preview)
            self.style().unpolish(self)
            self.style().polish(self)
        elif self.has_preview:
            self.setStyleSheet("""
                border: none;
                background: transparent;
            """)
        else:
            self.setStyleSheet("""
                border: 2px dashed #b5b5b5;
                border-radius: 8px;
                background-color: #f2f2f2;
            """)

        self.label.setStyleSheet("""
            border: none;
            background: transparent;
        """)

        if self.has_preview and self.preview_pixmap:
            self.label.setPixmap(self.preview_pixmap)
        else:
            self.label.setText(
                "Click to select a video, GIF or image\nor drop one here"
            )
        self.update_input_layout()

    def show_preview(self, image_path):
        pixmap = QPixmap(str(image_path))

        if pixmap.isNull():
            return

        self.source_preview = pixmap
        self.has_preview = True
        self.reset_style()
        self.render_preview()

    def render_preview(self):
        if self.source_preview is None or self.label.size().isEmpty():
            return
        target = self.label.size()
        fitted = self.source_preview.size().scaled(target, Qt.KeepAspectRatio)
        # Fill tiny gaps caused by border sizes and pixel rounding.
        if (
            target.width() - fitted.width() <= 4
            and target.height() - fitted.height() <= 4
        ):
            fitted = target
        x = (target.width() - fitted.width()) / 2
        y = (target.height() - fitted.height()) / 2
        ratio = self.devicePixelRatioF()
        rounded = QPixmap(round(target.width() * ratio), round(target.height() * ratio))
        rounded.setDevicePixelRatio(ratio)
        rounded.fill(Qt.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(QRectF(x, y, fitted.width(), fitted.height()),
                           self.source_preview, QRectF(self.source_preview.rect()))
        painter.end()
        self.preview_pixmap = rounded
        self.label.setPixmap(rounded)

    def update_input_layout(self):
        area = self.contentsRect()

        if self.has_preview:
            self.artwork.hide()
            self.label.setGeometry(area)
            return

        side = min(area.width(), area.height())

        self.artwork.setGeometry(area.x(), area.y(), side, side)
        self.label.setGeometry(
            area.x() + side,
            area.y(),
            max(0, area.width() - side),
            area.height()
        )

        if not self.artwork_pixmap.isNull() and side > 0:
            ratio = self.devicePixelRatioF()
            pixels = max(1, round(side * ratio))
            pixmap = self.artwork_pixmap.scaled(
                pixels,
                pixels,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )
            pixmap.setDevicePixelRatio(ratio)
            self.artwork.setPixmap(pixmap)

        self.artwork.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_input_layout()
        self.render_preview()

class ElidedPathLabel(QLabel):
    def __init__(self, text="", parent=None):
        super().__init__(parent)

        self._full_text = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred
        )
        self.setText(text)

    def setText(self, text):
        self._full_text = text
        self.setToolTip(text)
        self.update_display_text()

    def update_display_text(self):
        available_width = max(
            0,
            self.contentsRect().width() - 2 * self.margin()
        )

        shortened_text = self.fontMetrics().elidedText(
            self._full_text,
            Qt.TextElideMode.ElideRight,
            available_width
        )

        super().setText(shortened_text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_display_text()

class MainWindow(QWidget):

    def __init__(self):
        super().__init__()

        self.ffmpeg_path = Path(__file__).parent / "tools" / "ffmpeg.exe"
        self.ffprobe_path = Path(__file__).parent / "tools" / "ffprobe.exe"

        self.setWindowTitle("Steve Encoder")     

        self.allowed_video_extensions = {
            ".mp4",
            ".mov",
            ".mkv",
            ".avi",
            ".webm",
            ".m4v",
            ".gif"
        }

        self.allowed_image_extensions = {
            ".png",
            ".jpg",
            ".jpeg",
            ".bmp",
            ".webp",
        }        

        self.layout = QVBoxLayout()
        add_terminal_title_bar(self, self.layout)
        self.status_label = QLabel("No video selected")
        self.restore_button = QPushButton("Restore Original Menu")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setEnabled(False)
        self.output_mode_label = QLabel("Output mode:")

        self.output_mode_combo = QComboBox()
        self.output_mode_combo.addItem(
            "Replace Alien: Isolation menu (Steam)", "steam"
        )
        self.output_mode_combo.addItem(
            "Replace Alien: Isolation menu (Epic Games)", "epic"
        )
        self.output_mode_combo.addItem(
            "Save custom USM", "custom"
        )

        self.setLayout(self.layout)
        self.selected_video = None
        self.video_edit_settings = None
        self.output_path = None
        self.video_duration = 0
        self.has_audio = False
        self.source_framerate = None
        self.drop_area = DropArea()

        self.game_relative_path = Path("steamapps/common/Alien Isolation/DATA/UI/MOVIES/KGCROP.usm")

        self.game_usm_paths = {
            "steam": self.detect_alien_isolation(),
            "epic": None,
        }

        self.default_game_usm_path = self.game_usm_paths["steam"]
        self.output_path = self.default_game_usm_path

        self.output_button = QPushButton("Change Output")
        
        if self.output_path:
            self.output_label = ElidedPathLabel(str(self.output_path))
        else:
            self.output_label = ElidedPathLabel("Alien: Isolation not detected")

        self.bitrate_label = QLabel("USM bitrate (Mbps):")
        self.edit_button = QPushButton("Edit Video")
        self.edit_button.setEnabled(False)
        self.encode_button = QPushButton("Encode to USM")

        self.bitrate_spinbox = QSpinBox()
        self.bitrate_spinbox.setRange(1, 100)
        self.bitrate_spinbox.setValue(30)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self.layout.addWidget(self.drop_area)
        self.layout.addWidget(self.status_label)
        self.layout.addWidget(self.edit_button)
        self.layout.addWidget(self.bitrate_label)
        self.layout.addWidget(self.bitrate_spinbox)
        self.layout.addWidget(self.encode_button)
        self.layout.addWidget(self.cancel_button)
        self.layout.addWidget(self.output_mode_label)
        self.layout.addWidget(self.output_mode_combo)
        self.layout.addWidget(self.output_button)
        self.layout.addWidget(self.output_label)
        self.layout.addWidget(self.restore_button)
        self.layout.addSpacing(15)
        self.layout.addWidget(self.progress_bar)
        self.layout.addSpacing(15)

        self.encode_button.clicked.connect(self.convert_to_mpeg)
        self.output_button.clicked.connect(self.select_output)
        self.restore_button.clicked.connect(self.restore_original_menu)
        self.cancel_button.clicked.connect(self.cancel_encoding)
        self.output_mode_combo.currentIndexChanged.connect(self.output_mode_changed)
        self.drop_area.file_dropped.connect(self.load_video)
        self.drop_area.clicked.connect(self.select_video)
        self.edit_button.clicked.connect(self.open_video_editor)

        self.output_mode_changed()

        # Keep the title bar outside scrolling; content can shrink on small screens.
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        first = 1 if QApplication.instance().property("terminalTheme") else 0
        while self.layout.count() > first:
            item = self.layout.takeAt(first)
            if item.widget() is not None:
                content_layout.addWidget(item.widget(), item.stretch() if hasattr(item, "stretch") else 0)
            elif item.layout() is not None:
                content_layout.addLayout(item.layout())
            else:
                content_layout.addItem(item)
        self.content_layout = content_layout
        self.content_scroll = QScrollArea()
        self.content_scroll.setFrameShape(QFrame.NoFrame)
        self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setWidget(content)
        self.layout.addWidget(self.content_scroll)
        self.fit_to_screen(center=True)

    def fit_to_screen(self, center=False):
        available = self.screen().availableGeometry()
        width = min(680, int(available.width() * 0.9))
        height_limit = int(available.height() * 0.95)
        self.drop_area.setFixedHeight(100)
        self.content_layout.activate()
        controls_height = self.content_layout.sizeHint().height() - 100
        chrome = 62 if QApplication.instance().property("terminalTheme") else 35
        preview_height = max(100, min(int((width - 22) * 9 / 16),
                                      height_limit - controls_height - chrome))
        self.drop_area.setFixedHeight(preview_height)
        self.setFixedSize(width, min(height_limit, controls_height + preview_height + chrome))
        if center:
            self.move(available.center() - self.rect().center())
        else:
            self.move(max(available.left(), min(self.x(), available.right() - self.width() + 1)),
                      max(available.top(), min(self.y(), available.bottom() - self.height() + 1)))

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "screen_tracking", False):
            self.screen_tracking = True
            self.windowHandle().screenChanged.connect(lambda screen: self.fit_to_screen())
            for screen in QApplication.screens():
                screen.availableGeometryChanged.connect(lambda rect: self.fit_to_screen())

    def open_video_editor(self):
        if not self.encode_button.isEnabled():
            return

        if not self.selected_video:
            self.status_label.setText("Select a video first")
            return

        editor = VideoEditor(
            self.selected_video,
            self,
            settings=self.video_edit_settings,
        )
        editor.exec()

        if editor.applied_settings is not None:
            self.video_edit_settings = editor.applied_settings

        editor.deleteLater()

    def select_video(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Video",
            "",
                        "Media Files (*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.gif *.png *.jpg *.jpeg *.bmp *.webp);;All Files (*)"
        )

        if file_path:
            self.load_video(file_path)

    def create_video_preview(self):
        preview_dir = Path(tempfile.gettempdir()) / "steve_encoder_preview"
        preview_dir.mkdir(exist_ok=True)

        preview_path = preview_dir / "preview.jpg"

        command = [
            str(self.ffmpeg_path),
            "-y",
            "-ss", "0",
            "-i", self.selected_video,
            "-frames:v", "1",
            "-q:v", "2",
            str(preview_path)
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW
        )

        if result.returncode == 0:
            self.drop_area.show_preview(preview_path)

    def detect_alien_isolation(self):
        steam_roots = []

        default_steam = Path(
            r"C:\Program Files (x86)\Steam"
        )

        if default_steam.exists():
            steam_roots.append(default_steam)

        library_file = (
            default_steam
            / "steamapps"
            / "libraryfolders.vdf"
        )

        if library_file.exists():
            try:
                text = library_file.read_text(
                    encoding="utf-8",
                    errors="ignore"
                )

                for line in text.splitlines():
                    line = line.strip()

                    if '"path"' in line:
                        parts = line.split('"')

                        if len(parts) >= 4:
                            path = parts[3].replace(
                                "\\\\",
                                "\\"
                            )

                            steam_roots.append(
                                Path(path)
                            )

            except OSError:
                pass

        for steam_root in steam_roots:
            game_usm = (
                steam_root
                / self.game_relative_path
            )

            if game_usm.exists():
                return game_usm

        return None

    def detect_epic_alien_isolation(self):
        relative_path = Path("DATA/UI/MOVIES/KGCROP.usm")
        manifest_dir = (
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
            / "Epic"
            / "EpicGamesLauncher"
            / "Data"
            / "Manifests"
        )

        for manifest_path in manifest_dir.glob("*.item"):
            try:
                manifest = json.loads(
                    manifest_path.read_text(encoding="utf-8-sig")
                )
            except (OSError, ValueError):
                continue

            if not isinstance(manifest, dict):
                continue

            install_location = manifest.get("InstallLocation")
            if not isinstance(install_location, str) or not install_location:
                continue

            candidate = Path(install_location) / relative_path
            if candidate.is_file():
                return candidate

        candidate = (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Epic Games"
            / "AlienIsolation"
            / relative_path
        )

        return candidate if candidate.is_file() else None        

    def select_game_folder(self):
        mode = self.output_mode_combo.currentData()
        if mode == "custom":
            return

        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Alien: Isolation installation folder"
        )

        if not folder:
            return

        candidate = Path(folder) / "DATA/UI/MOVIES/KGCROP.usm"

        if not candidate.is_file():
            self.status_label.setText(
                "KGCROP.usm not found in selected folder"
            )
            return

        self.game_usm_paths[mode] = candidate
        self.default_game_usm_path = candidate
        self.output_path = candidate
        self.output_label.setText(str(candidate))
        self.update_restore_button()
        self.status_label.setText(
            "Alien: Isolation location updated"
        )

    def update_restore_button(self):
        idle = self.encode_button.isEnabled()
        replace_menu = (
            self.output_mode_combo.currentData() != "custom"
        )
        # Keep all input settings locked through video, audio, and USM stages.
        self.output_mode_combo.setEnabled(idle)
        self.output_button.setEnabled(
            idle
            and (
                not replace_menu
                or self.default_game_usm_path is None
            )
        )
        self.bitrate_spinbox.setEnabled(idle)
        self.edit_button.setEnabled(
            idle and self.selected_video is not None
        )
        self.drop_area.set_input_enabled(idle)
        self.restore_button.setEnabled(
            idle
            and replace_menu
            and self.default_game_usm_path is not None
            and self.default_game_usm_path.with_name(
                "KGCROP_backup.usm"
            ).is_file()
        )

    def output_mode_changed(self):
        mode = self.output_mode_combo.currentData()

        if mode == "epic" and self.game_usm_paths["epic"] is None:
            self.game_usm_paths["epic"] = self.detect_epic_alien_isolation()

        self.default_game_usm_path = self.game_usm_paths.get(mode)

        if mode != "custom":
            self.output_path = self.default_game_usm_path
            self.output_button.setText("Locate Alien: Isolation")
            self.output_label.setText(
                str(self.output_path)
                if self.output_path is not None
                else "Alien: Isolation not detected"
            )
        else:
            self.output_path = None
            self.output_button.setText("Change Output")
            self.output_label.setText("No custom output selected")

        self.update_restore_button()

    def load_video(self, file_path):
        path = Path(file_path)

        if not path.is_file():
            self.status_label.setText("Invalid file")
            return

        if path.suffix.lower() not in (
            self.allowed_video_extensions | self.allowed_image_extensions
        ):
            self.status_label.setText("Unsupported media file")
            return

        self.selected_video = str(path)
        self.video_edit_settings = None
        self.edit_button.setEnabled(False)

        if not self.inspect_video():
            self.selected_video = None
            self.status_label.setText("Invalid or unreadable video")
            return

        if not self.test_video_decode():
            self.selected_video = None
            self.status_label.setText(
                "FFmpeg cannot decode this video"
            )
            return

        self.inspect_audio()
        self.update_max_bitrate()
        self.create_video_preview()
        is_image = path.suffix.lower() in self.allowed_image_extensions
        self.status_label.setText(
            "Image loaded" if is_image else "Video loaded"
        )
        self.edit_button.setEnabled(True)

    def select_output(self):
        if self.output_mode_combo.currentData() != "custom":
            self.select_game_folder()
            return

        default_path = ""

        if self.output_path is not None:
            default_path = str(self.output_path)

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Select USM Output",
            default_path,
            "USM Video (*.usm)"
        )

        if file_path:
            if not file_path.lower().endswith(".usm"):
                file_path += ".usm"

            self.output_path = Path(file_path)
            self.output_label.setText(str(self.output_path))

    def backup_original_usm(self):
        if self.output_mode_combo.currentData() == "custom":
            return

        backup_path = self.default_game_usm_path.with_name(
            "KGCROP_backup.usm"
        )

        if (
            self.default_game_usm_path.exists()
            and not backup_path.exists()
        ):
            shutil.copy2(
                self.default_game_usm_path,
                backup_path
            )

    def inspect_video(self):
        if Path(self.selected_video).suffix.lower() in self.allowed_image_extensions:
            reader = QImageReader(self.selected_video)
            reader.setAutoTransform(True)

            if not reader.canRead() or reader.imageCount() > 1:
                return False

            self.source_framerate = "30/1"
            self.video_duration = 60.0
            return True

        result = subprocess.run(
            [
                str(self.ffprobe_path),
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries",
                "stream=codec_name,width,height,r_frame_rate,duration:format=duration",
                "-of", "default=noprint_wrappers=1",
                self.selected_video
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW
        )

        if result.returncode != 0 or not result.stdout.strip():
            return False

        video_info = {}

        for line in result.stdout.splitlines():
            if "=" not in line:
                continue

            key, value = line.split("=", 1)
            video_info[key] = value

        framerate = video_info.get("r_frame_rate", "0/1")

        try:
            numerator, denominator = framerate.split("/")
            numerator = float(numerator)
            denominator = float(denominator)

            if denominator == 0:
                return False

        except ValueError:
            return False

        self.source_framerate = framerate

        duration_value = video_info.get("duration", "0")

        try:
            duration = float(duration_value)
        except ValueError:
            return False

        if duration <= 0:
            return False

        self.video_duration = duration

        return True

    def test_video_decode(self):
        result = subprocess.run(
            [
                str(self.ffmpeg_path),
                "-v", "error",
                "-i", self.selected_video,
                "-map", "0:v:0",
                "-frames:v", "1",
                "-f", "null",
                "-"
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW
        )

        return result.returncode == 0

    def inspect_audio(self):
        result = subprocess.run(
            [
                str(self.ffprobe_path),
                "-v", "error",
                "-select_streams", "a",
                "-show_entries", "stream=index",
                "-of", "csv=p=0",
                self.selected_video
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW
        )

        self.has_audio = bool(result.stdout.strip())

    def convert_to_mpeg(self):
        if not self.selected_video:
            self.status_label.setText(
                "No video selected"
            )
            return

        if self.output_path is None:
            if self.output_mode_combo.currentData() != "custom":
                self.status_label.setText(
                    "Alien: Isolation location not found"
                )
            else:
                self.status_label.setText(
                    "Select an output location first"
                )

            return

        if (
            self.output_mode_combo.currentData() == "custom"
            and self.output_path.exists()
        ):
            answer = QMessageBox.question(
                self,
                "Replace existing file?",
                f"The output file already exists:\n\n"
                f"{self.output_path}\n\n"
                "Do you want to replace it?",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )

            if answer != QMessageBox.StandardButton.Yes:
                return        

        # Snapshot the applied range for both stages of this encode.
        settings = dict(self.video_edit_settings or {})
        self.encode_audio_mode = settings.get("audio_mode", "original")
        self.encode_custom_audio = settings.get("custom_audio_path")
        self.encode_audio_volume = max(0.0, min(1.0, settings.get("audio_volume", 1.0)))
        self.encode_audio_slip_ms = settings.get("audio_slip_ms", 0)
        if self.encode_audio_mode == "custom" and (
            not self.encode_custom_audio or not Path(self.encode_custom_audio).is_file()
        ):
            self.status_label.setText("Custom audio file missing. Choose it again in the editor.")
            return
        self.encode_start = max(0.0, settings.get("trim_start_ms", 0) / 1000.0)
        encode_end = min(
            self.video_duration,
            settings.get("trim_end_ms", self.video_duration * 1000) / 1000.0,
        )
        self.encode_duration = encode_end - self.encode_start
        if self.encode_duration <= 0:
            self.status_label.setText("Invalid trim range. Reopen the video editor.")
            return
        self.encode_fade_filters = {}
        for track, filter_name in (("video", "fade"), ("audio", "afade")):
            fade_in = min(self.encode_duration, max(0, settings.get(track + "_fade_in_ms", 0)) / 1000.0)
            fade_out = min(self.encode_duration - fade_in, max(0, settings.get(track + "_fade_out_ms", 0)) / 1000.0)
            filters = []
            if fade_in > 0:
                filters.append(f"{filter_name}=t=in:st=0:d={fade_in}")
            if fade_out > 0:
                filters.append(f"{filter_name}=t=out:st={self.encode_duration - fade_out}:d={fade_out}")
            self.encode_fade_filters[track] = filters

        self.encode_trimmed = bool(settings) and (
            self.encode_start > 0 or encode_end < self.video_duration
        )

        width = 1920
        height = 1080
        is_image = (
            Path(self.selected_video).suffix.lower()
            in self.allowed_image_extensions
        )
        framerate = self.source_framerate
        self.temp_dir = Path(
            tempfile.mkdtemp(prefix="steve_encoder_")
        )

        self.temp_video_path = self.temp_dir / "video.m1v"

        bitrate = self.bitrate_spinbox.value() * 1_000_000

        command = [
            str(self.ffmpeg_path),
            "-y",
            *(
                [
                    "-f", "image2",
                    "-pattern_type", "none",
                    "-loop", "1",
                    "-framerate", "30",
                ]
                if is_image else []
            ),
            *(["-ss", str(self.encode_start)] if self.encode_trimmed else []),
            "-i", self.selected_video,
            *(
                ["-t", str(self.encode_duration)]
                if self.encode_trimmed or is_image else []
            ),
            "-map", "0:v:0",
            "-vf", ",".join([
                "setpts=PTS-STARTPTS",
                f"scale={width}:{height}:flags=lanczos:"
                "force_original_aspect_ratio=decrease:force_divisible_by=2:reset_sar=1",
                f"rotate=0:ow={width}:oh={height}:c=black:bilinear=0",
                *self.encode_fade_filters["video"],
            ]),
            "-r", framerate,
            "-c:v", "mpeg1video",
            "-b:v", str(bitrate),
            "-g", "15",
            "-bf", "2",
            "-flags", "+cgop",
            "-sc_threshold", "1000000000",
            "-pix_fmt", "yuv420p",
            "-an",
            "-f", "mpeg1video",
            "-progress", "pipe:1",
            "-nostats",
            str(self.temp_video_path)
        ]

        self.encoding_cancelled = False
        self.worker = FFmpegWorker(command, self.encode_duration)
        self.worker.progress_changed.connect(self.progress_bar.setValue)
        self.worker.conversion_done.connect(self.conversion_finished)

        self.encode_button.setEnabled(False)
        self.update_restore_button()        
        self.cancel_button.setEnabled(True)
        self.status_label.setText(
            "Converting image to video..."
            if is_image or Path(self.selected_video).suffix.lower() == ".gif"
            else "Converting video..."
        )

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        self.worker.start()

    def convert_audio(self):
        self.temp_audio_path = self.temp_dir / "audio.adx"

        command = [
            str(self.ffmpeg_path),
            "-y"
        ]

        audio_filters = [*self.encode_fade_filters["audio"], f"volume={self.encode_audio_volume}"]
        if self.encode_audio_mode == "custom":
            # Preview maps source audio time = video time + slip offset.
            source_start = self.encode_start + self.encode_audio_slip_ms / 1000.0
            delay_samples = max(0, round(-source_start * 48000))
            source_end = max(0.0, source_start + self.encode_duration)
            command.extend([
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-i", self.encode_custom_audio,
                "-filter_complex",
                f"[1:a:0]atrim=start={max(0.0, source_start)}:end={source_end},"
                "asetpts=PTS-STARTPTS,aresample=48000,"
                "aformat=channel_layouts=stereo,"
                f"adelay={delay_samples}S:all=1[custom];"
                "[0:a:0][custom]amix=inputs=2:duration=first:normalize=0"
                + ("," + ",".join(audio_filters) if audio_filters else "")
                + "[audio]",
                "-map", "[audio]", "-t", str(self.encode_duration),
            ])
        elif self.encode_audio_mode == "original" and self.has_audio:
            if self.encode_trimmed:
                command.extend(["-ss", str(self.encode_start)])
            command.extend([
                "-i", self.selected_video,
                "-map", "0:a:0"
            ])
            filters = ["asetpts=PTS-STARTPTS", *audio_filters]
            if self.encode_trimmed:
                filters.insert(0, "apad")
                command.extend(["-t", str(self.encode_duration)])
            command.extend(["-af", ",".join(filters)])
        else:
            # The custom muxer requires an audio stream.
            command.extend([
                "-f", "lavfi",
                "-i", "anullsrc=r=48000:cl=stereo",
                "-t", str(self.encode_duration)
            ])

        command.extend([
            "-vn",
            "-c:a", "adpcm_adx",
            "-ar", "48000",
            "-ac", "2",
            "-f", "adx",
            str(self.temp_audio_path)
        ])

        self.audio_worker = FFmpegWorker(command)

        self.audio_worker.conversion_done.connect(
            self.audio_conversion_finished
        )

        self.status_label.setText("Converting audio...")

        self.audio_worker.start()

    def audio_conversion_finished(self, success, message):

        if self.encoding_cancelled:
            success, message = False, "cancelled"
                    
        if success:
            self.encode_usm()

        else:
            if message == "cancelled":
                self.cleanup_temp_files()
                print(self.temp_dir)

                self.progress_bar.setRange(0, 100)
                self.progress_bar.setValue(0)

                self.status_label.setText(
                    "Encoding cancelled"
                )

            else:
                self.cleanup_temp_files()
                print(self.temp_dir)

                self.status_label.setText(
                    "Audio conversion failed"
                )

                print(message)

            self.encode_button.setEnabled(True)
            self.update_restore_button()
            self.cancel_button.setEnabled(False)

    def update_max_bitrate(self):
        if self.video_duration <= 0:
            return

        max_size_bytes = 1.8 * 1024 * 1024 * 1024

        max_bitrate_bps = (
            max_size_bytes * 8
        ) / self.video_duration

        max_bitrate_mbps = int(
            max_bitrate_bps / 1_000_000
        )

        max_bitrate_mbps = max(
            1,
            min(max_bitrate_mbps, 100)
        )

        self.bitrate_spinbox.setMaximum(
            max_bitrate_mbps
        )

        if self.bitrate_spinbox.value() > max_bitrate_mbps:
            self.bitrate_spinbox.setValue(
                max_bitrate_mbps
            )

        self.bitrate_label.setText(f"USM bitrate (Mbps, max {max_bitrate_mbps}):")

    def encode_usm(self):
        self.progress_bar.setRange(0, 0)

        self.temp_usm_path = self.temp_dir / "output.usm"

        self.usm_worker = USMWorker(
            self.temp_video_path,
            self.temp_audio_path,
            self.temp_usm_path,
            self.ffprobe_path
        )

        self.usm_worker.encoding_done.connect(
            self.usm_encoding_finished
        )

        self.status_label.setText("Encoding USM...")

        self.usm_worker.start()

    def conversion_finished(self, success, message):

        if self.encoding_cancelled:
            success, message = False, "cancelled"

        if success:
            self.status_label.setText(
                "Video conversion completed"
            )

            self.convert_audio()

        else:
            if message == "cancelled":
                self.cleanup_temp_files()

                self.progress_bar.setRange(0, 100)
                self.progress_bar.setValue(0)

                self.status_label.setText(
                    "Encoding cancelled"
                )

                self.encode_button.setEnabled(True)
                self.update_restore_button()
                self.cancel_button.setEnabled(False)

            else:
                self.cleanup_temp_files()

                self.status_label.setText(
                    "Video conversion failed"
                )

                self.encode_button.setEnabled(True)
                self.update_restore_button()
                self.cancel_button.setEnabled(False)

                print(message)

    def usm_encoding_finished(self, success, message):
        if self.encoding_cancelled:
            success, message = False, "cancelled"

        if success:
            self.backup_original_usm()

            shutil.copy2(
                self.temp_usm_path,
                self.output_path
            )

            self.cleanup_temp_files()

            # Reset UI after successful completion
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(100)

            self.status_label.setText(
                "USM encoding complete, menu replaced"
                if self.output_mode_combo.currentData() != "custom"
                else "USM export completed"
            )

            self.encode_button.setEnabled(True)
            self.update_restore_button()
            self.cancel_button.setEnabled(False)

        else:
            self.cleanup_temp_files()

            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)

            if message == "cancelled":
                self.status_label.setText(
                    "Encoding cancelled"
                )
            else:
                self.status_label.setText(
                    "USM encoding failed"
                )
                print(message)

            self.encode_button.setEnabled(True)
            self.update_restore_button()
            self.cancel_button.setEnabled(False)

    def restore_original_menu(self):

        if not self.encode_button.isEnabled():
            return

        if self.default_game_usm_path is None:
            self.status_label.setText(
            "Alien: Isolation location not found"
            )
            return

        backup_path = self.default_game_usm_path.with_name(
            "KGCROP_backup.usm"
        )

        if not backup_path.exists():
            self.status_label.setText(
                "No original menu backup found"
            )
            return

        shutil.copy2(
            backup_path,
            self.default_game_usm_path
        )

        self.status_label.setText(
            "Original menu restored"
        )

    def cleanup_temp_files(self):
        for name in ("worker", "audio_worker", "usm_worker"):
            worker = getattr(self, name, None)

            if worker is not None:
                worker.wait()

        if hasattr(self, "temp_dir") and self.temp_dir.exists():
            shutil.rmtree(
                self.temp_dir,
                ignore_errors=True
            )

    def cancel_encoding(self):
        self.encoding_cancelled = True

        for name in ("worker", "audio_worker", "usm_worker"):
            worker = getattr(self, name, None)

            if worker is not None:
                worker.cancel()

        self.status_label.setText("Cancelling...")
        self.cancel_button.setEnabled(False)

app = QApplication(sys.argv)

# External files can override the bundled theme; --original-theme bypasses it.
bundle_dir = Path(__file__).resolve().parent
app.setWindowIcon(
    QIcon(str(bundle_dir / "assets" / "Steve_Encoder_icon.ico"))
)
theme_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else bundle_dir
theme_path = theme_dir / "terminal.qss"
if not theme_path.is_file():
    theme_path = bundle_dir / "terminal.qss"
if theme_path.is_file() and "--original-theme" not in sys.argv:
    font_path = theme_dir / "Sevastopol-Interface.ttf"
    if not font_path.is_file():
        font_path = bundle_dir / "Sevastopol-Interface.ttf"
    if font_path.is_file():
        QFontDatabase.addApplicationFont(str(font_path))
    app.setStyleSheet(theme_path.read_text(encoding="utf-8"))
    app.setProperty("terminalTheme", True)

window = MainWindow()
window.show()

sys.exit(app.exec())
