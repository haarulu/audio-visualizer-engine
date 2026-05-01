"""Main PyQt6 window."""

from __future__ import annotations

from pathlib import Path
import traceback

from PyQt6.QtCore import QObject, QThread, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
    QDoubleSpinBox,
    QVBoxLayout,
    QWidget,
)

from audiofinish.core.audio_engine import AudioEngine, FadeSettings
from audiofinish.core.pipeline import AudioFinishPipeline, PipelineSettings
from audiofinish.core.runtime import RuntimeStatus, check_runtime
from audiofinish.core.visualizer_engine import VisualizerConfig, VisualizerType
from audiofinish.ui.preview_player import PreviewPlayer
from audiofinish.ui.visualizer_canvas import VisualizerCanvas


class PipelineWorker(QObject):
    progress = pyqtSignal(str, float, str)
    finished = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, paths: list[Path], settings: PipelineSettings, preview_only: bool = False) -> None:
        super().__init__()
        self.paths = paths
        self.settings = settings
        self.preview_only = preview_only

    def run(self) -> None:
        try:
            pipeline = AudioFinishPipeline()
            if self.preview_only:
                result = pipeline.render_preview_audio(self.paths[0], self.settings)
                self.finished.emit(result)
            else:
                result = pipeline.run(self.paths, self.settings, self.progress.emit)
                self.finished.emit(result)
        except Exception:
            self.failed.emit(traceback.format_exc())


class RuntimeProbeWorker(QObject):
    finished = pyqtSignal(object)

    def run(self) -> None:
        self.finished.emit(check_runtime())


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("AudioFinish")
        self.resize(1180, 760)
        self.audio_engine = AudioEngine()
        self.files: list[Path] = []
        self.background_image: Path | None = None
        self.preview_player = PreviewPlayer()
        self.worker_thread: QThread | None = None
        self.worker: PipelineWorker | None = None
        self.runtime_thread: QThread | None = None
        self.runtime_worker: RuntimeProbeWorker | None = None
        self.runtime_status: RuntimeStatus | None = None
        self._build_ui()
        self._apply_style()
        self.check_runtime_async()

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(16)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(360)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setSpacing(12)

        title = QLabel("AudioFinish")
        title.setObjectName("title")
        side_layout.addWidget(title)
        subtitle = QLabel("Local mastering and visualizer rendering")
        subtitle.setObjectName("subtitle")
        side_layout.addWidget(subtitle)

        self.file_list = QListWidget()
        self.file_list.setMinimumHeight(150)
        add_files = QPushButton("Select Songs")
        add_files.clicked.connect(self.select_files)
        side_layout.addWidget(add_files)
        side_layout.addWidget(self.file_list)

        self.genre = QComboBox()
        self.genre.addItems(self.audio_engine.genres())
        self.fade_in = QDoubleSpinBox()
        self.fade_in.setRange(0, 30)
        self.fade_in.setValue(2)
        self.fade_in.setSuffix(" s")
        self.fade_out = QDoubleSpinBox()
        self.fade_out.setRange(0, 60)
        self.fade_out.setValue(5)
        self.fade_out.setSuffix(" s")
        self.fade_curve = QComboBox()
        self.fade_curve.addItems(["logarithmic", "linear", "exponential"])
        self.artifacts = QCheckBox("Artifact reduction EQ")
        self.artifacts.setChecked(True)
        self.pitch = QCheckBox("Pitch modulation")
        self.pitch.setToolTip("Default off. Use only when you explicitly want subtle pitch movement.")

        form = QFormLayout()
        form.addRow("Batch genre", self.genre)
        form.addRow("Fade in", self.fade_in)
        form.addRow("Fade out", self.fade_out)
        form.addRow("Curve", self.fade_curve)
        form.addRow("", self.artifacts)
        form.addRow("", self.pitch)
        side_layout.addLayout(form)

        self.loop_hour = QCheckBox("1-hour loop video")
        self.render_video = QCheckBox("Render MP4 when background exists")
        self.render_video.setChecked(True)
        side_layout.addWidget(self.render_video)
        side_layout.addWidget(self.loop_hour)

        self.preview_button = QPushButton("Mastering Preview")
        self.preview_button.clicked.connect(self.render_preview)
        self.render_button = QPushButton("Final Render")
        self.render_button.setObjectName("primary")
        self.render_button.clicked.connect(self.render_final)
        side_layout.addWidget(self.preview_button)
        side_layout.addWidget(self.render_button)

        self.progress_bar = QProgressBar()
        self.status = QLabel("Ready")
        self.runtime_label = QLabel("Checking ffmpeg...")
        self.runtime_label.setObjectName("subtitle")
        runtime_button = QPushButton("Check Runtime")
        runtime_button.clicked.connect(self.check_runtime_async)
        side_layout.addWidget(self.progress_bar)
        side_layout.addWidget(self.status)
        side_layout.addWidget(self.runtime_label)
        side_layout.addWidget(runtime_button)
        side_layout.addStretch(1)

        workspace = QFrame()
        workspace.setObjectName("workspace")
        work_layout = QVBoxLayout(workspace)
        work_layout.setSpacing(12)

        top_controls = QHBoxLayout()
        background_button = QPushButton("Background Image")
        background_button.clicked.connect(self.select_background)
        color_button = QPushButton("Color")
        color_button.clicked.connect(self.pick_color)
        self.visualizer_type = QComboBox()
        self.visualizer_type.addItems([item.value for item in VisualizerType])
        self.visualizer_type.currentTextChanged.connect(self.sync_canvas_config)
        self.opacity = QSlider()
        self.opacity.setOrientation(Qt.Orientation.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setValue(86)
        self.opacity.valueChanged.connect(self.sync_canvas_config)
        self.x_spin = QSpinBox()
        self.x_spin.setRange(0, 1920)
        self.y_spin = QSpinBox()
        self.y_spin.setRange(0, 1080)
        self.w_spin = QSpinBox()
        self.w_spin.setRange(32, 1920)
        self.w_spin.setValue(1200)
        self.h_spin = QSpinBox()
        self.h_spin.setRange(32, 1080)
        self.h_spin.setValue(220)
        for spin in (self.x_spin, self.y_spin, self.w_spin, self.h_spin):
            spin.valueChanged.connect(self.sync_canvas_config)
        top_controls.addWidget(background_button)
        top_controls.addWidget(self.visualizer_type)
        top_controls.addWidget(QLabel("Opacity"))
        top_controls.addWidget(self.opacity)
        top_controls.addWidget(color_button)
        work_layout.addLayout(top_controls)

        size_controls = QHBoxLayout()
        for label, widget in (("X", self.x_spin), ("Y", self.y_spin), ("W", self.w_spin), ("H", self.h_spin)):
            size_controls.addWidget(QLabel(label))
            size_controls.addWidget(widget)
        work_layout.addLayout(size_controls)

        self.canvas = VisualizerCanvas()
        self.canvas.configChanged.connect(self.canvas_changed)
        work_layout.addWidget(self.canvas, 1)

        layout.addWidget(sidebar)
        layout.addWidget(workspace, 1)
        self.setCentralWidget(root)

    def select_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select up to 10 songs",
            "",
            "Audio Files (*.wav *.mp3 *.flac);;All Files (*.*)",
        )
        selected = [Path(path) for path in paths[: AudioEngine.MAX_BATCH_TRACKS]]
        if len(paths) > AudioEngine.MAX_BATCH_TRACKS:
            QMessageBox.information(self, "AudioFinish", "Only the first 10 songs were added.")
        self.files = selected
        self.file_list.clear()
        for path in self.files:
            self.file_list.addItem(path.name)
        self.status.setText(f"{len(self.files)} song(s) selected. One genre applies to the batch.")

    def select_background(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select background image", "", "Images (*.png *.jpg *.jpeg)")
        if path:
            self.background_image = Path(path)
            self.canvas.set_background(self.background_image)
            self.status.setText(self.background_image.name)

    def pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(self.canvas.config.color_hex), self, "Visualizer color")
        if color.isValid():
            cfg = self.canvas.config
            self.canvas.set_config(VisualizerConfig(cfg.visualizer_type, cfg.x, cfg.y, cfg.width, cfg.height, color.name().upper(), cfg.opacity))

    def canvas_changed(self, config: VisualizerConfig) -> None:
        for spin, value in ((self.x_spin, config.x), (self.y_spin, config.y), (self.w_spin, config.width), (self.h_spin, config.height)):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)

    def sync_canvas_config(self) -> None:
        cfg = self.canvas.config
        self.canvas.set_config(
            VisualizerConfig(
                VisualizerType(self.visualizer_type.currentText()),
                self.x_spin.value(),
                self.y_spin.value(),
                self.w_spin.value(),
                self.h_spin.value(),
                cfg.color_hex,
                self.opacity.value() / 100,
            )
        )

    def settings(self) -> PipelineSettings:
        return PipelineSettings(
            genre=self.genre.currentText(),
            fade=FadeSettings(self.fade_in.value(), self.fade_out.value(), self.fade_curve.currentText()),
            artifact_reduction=self.artifacts.isChecked(),
            pitch_modulation=self.pitch.isChecked(),
            output_dir=Path.cwd() / "outputs",
            background_image=self.background_image,
            visualizer=self.canvas.config,
            render_video=self.render_video.isChecked(),
            one_hour_loop=self.loop_hour.isChecked(),
        )

    def render_preview(self) -> None:
        if not self.files:
            QMessageBox.warning(self, "AudioFinish", "Select at least one song first.")
            return
        self._start_worker([self.files[0]], self.settings(), preview_only=True)

    def render_final(self) -> None:
        if not self.files:
            QMessageBox.warning(self, "AudioFinish", "Select at least one song first.")
            return
        if self.runtime_status and not self.runtime_status.ffmpeg_available and self.render_video.isChecked():
            QMessageBox.warning(self, "AudioFinish", self.runtime_status.message)
            return
        if self.render_video.isChecked() and not self.background_image:
            self.status.setText("No background selected. WAV files only.")
        self._start_worker(self.files, self.settings(), preview_only=False)

    def _start_worker(self, paths: list[Path], settings: PipelineSettings, preview_only: bool) -> None:
        self.progress_bar.setValue(0)
        self.status.setText("Working...")
        self._set_busy(True)
        self.worker_thread = QThread()
        self.worker = PipelineWorker(paths, settings, preview_only=preview_only)
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.on_finished)
        self.worker.failed.connect(self.on_failed)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.failed.connect(self.worker_thread.quit)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker_thread.start()

    def on_progress(self, stage: str, value: float, detail: str) -> None:
        self.progress_bar.setValue(int(value * 100))
        self.status.setText(f"{stage}: {detail}")

    def on_finished(self, result) -> None:
        self.progress_bar.setValue(100)
        self._set_busy(False)
        if hasattr(result, "output_path"):
            self.preview_player.play(result.output_path)
            self.status.setText(f"Preview ready: {result.output_path.name}")
        else:
            self.status.setText("Render complete. Files are in outputs/.")

    def on_failed(self, trace: str) -> None:
        self._set_busy(False)
        self.status.setText("Failed")
        QMessageBox.critical(self, "AudioFinish error", trace[-4000:])

    def check_runtime_async(self) -> None:
        self.runtime_label.setText("Checking ffmpeg...")
        self.runtime_thread = QThread()
        self.runtime_worker = RuntimeProbeWorker()
        self.runtime_worker.moveToThread(self.runtime_thread)
        self.runtime_thread.started.connect(self.runtime_worker.run)
        self.runtime_worker.finished.connect(self.on_runtime_checked)
        self.runtime_worker.finished.connect(self.runtime_thread.quit)
        self.runtime_thread.finished.connect(self.runtime_thread.deleteLater)
        self.runtime_thread.start()

    def on_runtime_checked(self, status: RuntimeStatus) -> None:
        self.runtime_status = status
        self.runtime_label.setText(status.message)

    def _set_busy(self, busy: bool) -> None:
        self.preview_button.setEnabled(not busy)
        self.render_button.setEnabled(not busy)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.preview_player.stop()
        if self.worker_thread and self.worker_thread.isRunning():
            QMessageBox.warning(self, "AudioFinish", "A render is still running. Wait for it to finish before closing.")
            event.ignore()
            return
        if self.runtime_thread and self.runtime_thread.isRunning():
            self.runtime_thread.quit()
            self.runtime_thread.wait(3000)
        event.accept()

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QWidget {
                background: #F5F5F7;
                color: #1D1D1F;
                font-family: "Segoe UI", "SF Pro Display", Arial;
                font-size: 13px;
            }
            QFrame#sidebar, QFrame#workspace {
                background: #FFFFFF;
                border: 1px solid #E5E5EA;
                border-radius: 14px;
            }
            QLabel#title {
                font-size: 28px;
                font-weight: 700;
                background: transparent;
            }
            QLabel#subtitle {
                color: #6E6E73;
                background: transparent;
            }
            QPushButton {
                background: #F2F2F7;
                border: 1px solid #D1D1D6;
                border-radius: 8px;
                padding: 9px 12px;
            }
            QPushButton:hover { background: #E9E9EE; }
            QPushButton#primary {
                background: #0A84FF;
                color: white;
                border: 1px solid #0A84FF;
                font-weight: 600;
            }
            QListWidget, QComboBox, QSpinBox, QDoubleSpinBox {
                background: #FFFFFF;
                border: 1px solid #D1D1D6;
                border-radius: 8px;
                padding: 6px;
            }
            QProgressBar {
                background: #EFEFF4;
                border: none;
                border-radius: 5px;
                height: 10px;
                text-align: center;
            }
            QProgressBar::chunk {
                background: #0A84FF;
                border-radius: 5px;
            }
            """
        )


def run_app() -> int:
    app = QApplication([])
    window = MainWindow()
    window.show()
    return app.exec()
