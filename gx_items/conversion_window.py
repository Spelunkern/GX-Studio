"""Independent model conversion window."""

from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget)

from .asset_view import AssetPreview
from .smod_converter import (BLENDER_SCRIPT, SOURCE_FILTER, SUFFIXES, bounds, convert,
                             load_import, preview)
from .studio_settings import remember_path, workspace_path


def size_text(size):
    return f"{size:,} B" if size < 1024 else f"{size:,} B ({size / 1024:.1f} KiB)"


def geometry_text(parts):
    lo, hi = bounds([part.vertices["position"][0] for part in parts])
    width, height, depth = hi - lo
    return (f"{sum(len(part.faces) for part in parts):,} triangles · "
            f"{sum(part.vertices.shape[1] for part in parts):,} vertices · {len(parts):,} meshes\n"
            f"{width:.3g} × {height:.3g} × {depth:.3g} GX units (X × Y × Z)")


class ConversionWindow(QWidget):
    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("GX Studio — Model Converter")
        self.resize(1100, 660)
        self.settings = parent.settings
        self.directory = parent.studio_dir
        self.workspace = workspace_path(self.settings, "converter/workspace", self.directory) or self.directory / "conversions"
        self.blender = workspace_path(self.settings, "converter/blender", self.directory)
        self.source = self.model = self.output = self.temporary = None
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.stateChanged.connect(self.update_controls)
        self.process.readyReadStandardOutput.connect(self.read_import_log)
        self.process.finished.connect(self.import_finished)
        self.process.errorOccurred.connect(self.import_error)
        self.import_log = b""
        outer = QVBoxLayout(self)
        controls = QHBoxLayout()
        outer.addLayout(controls)
        self.pick = QPushButton("Open model…", clicked=self.choose_source)
        self.set_blender = QPushButton("Blender…", clicked=self.choose_blender)
        self.folder = QPushButton("Work folder…", clicked=self.choose_workspace)
        self.reveal = QPushButton("Open output", clicked=self.show_output)
        for button in (self.pick, self.set_blender, self.folder, self.reveal):
            controls.addWidget(button)
        controls.addStretch()
        controls.addWidget(QLabel("Scale"))
        self.scale = QDoubleSpinBox()
        self.scale.setDecimals(4)
        self.scale.setRange(.0001, 10000)
        self.scale.setValue(1)
        controls.addWidget(self.scale)
        self.collision = QComboBox()
        self.collision.addItem("No collision", "none")
        self.collision.addItem("Use visible geometry", "visual")
        self.collision.addItem("Use COLLISION_ meshes", "authored")
        controls.addWidget(self.collision)
        self.export = QPushButton("Convert to SMOD", clicked=self.convert)
        controls.addWidget(self.export)
        self.workspace_label = QLabel()
        self.workspace_label.setTextFormat(Qt.TextFormat.PlainText)
        self.workspace_label.setWordWrap(True)
        outer.addWidget(self.workspace_label)
        views = QHBoxLayout()
        outer.addLayout(views, 1)
        self.before, self.source_stats = self.panel("Source", views)
        self.after, self.output_stats = self.panel("Converted SMOD", views)
        self.status = QLabel("Open a GLB, glTF, OBJ or FBX file.")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        outer.addWidget(self.status)
        self.update_controls()

    def panel(self, title, views):
        group = QGroupBox(title)
        layout = QVBoxLayout(group)
        view = AssetPreview(group)
        view.pane.setToolTip("Drag to rotate.")
        layout.addWidget(view, 1)
        stats = QLabel()
        stats.setTextFormat(Qt.TextFormat.PlainText)
        stats.setWordWrap(True)
        stats.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(stats)
        views.addWidget(group, 1)
        return view, stats

    def update_controls(self):
        busy = self.process.state() != QProcess.ProcessState.NotRunning
        self.pick.setEnabled(not busy)
        self.set_blender.setEnabled(not busy)
        self.export.setEnabled(not busy and self.model is not None)
        self.reveal.setEnabled(self.output is not None)
        self.workspace_label.setText(str(self.workspace))

    def choose_workspace(self):
        picked = QFileDialog.getExistingDirectory(self, "Conversion work folder", str(self.workspace.parent))
        if picked:
            self.workspace = Path(picked)
            remember_path(self.settings, "converter/workspace", self.workspace, self.directory)
            self.update_controls()

    def choose_blender(self):
        selected, _ = QFileDialog.getOpenFileName(self, "Select Blender executable", str(self.blender or ""))
        if selected:
            self.blender = Path(selected)
            remember_path(self.settings, "converter/blender", self.blender, self.directory)

    def choose_source(self):
        file, _ = QFileDialog.getOpenFileName(self, "Open source model", str(self.source.parent if self.source else ""), SOURCE_FILTER)
        if file:
            self.open_source(Path(file))

    def open_source(self, source):
        if source.suffix.casefold() not in SUFFIXES:
            self.status.setText("Choose a GLB, glTF, OBJ or FBX file.")
            return
        blender = self.blender or shutil.which("blender")
        if not blender:
            self.status.setText("Blender 4.1 or newer is required. Select its executable using Blender…")
            return
        self.clear_import()
        self.source = source.resolve()
        try:
            self.temporary = TemporaryDirectory(prefix="gx-studio-model-")
        except OSError as error:
            self.status.setText(str(error))
            self.update_controls()
            return
        self.import_log = b""
        self.status.setText(f"Importing {source.name}…")
        environment = QProcessEnvironment.systemEnvironment()
        if environment.contains("LD_LIBRARY_PATH_ORIG"):
            environment.insert("LD_LIBRARY_PATH", environment.value("LD_LIBRARY_PATH_ORIG"))
        elif getattr(sys, "frozen", False):
            environment.remove("LD_LIBRARY_PATH")
        self.process.setProcessEnvironment(environment)
        self.process.start(str(blender), [
            "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
            "--python", str(BLENDER_SCRIPT), "--", str(self.source), self.temporary.name,
        ])
        self.update_controls()

    def read_import_log(self):
        self.import_log = (self.import_log + bytes(self.process.readAllStandardOutput()))[-16384:]

    def import_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.status.setText(f"Could not start Blender. {self.process.errorString()}")
            self.update_controls()

    def import_finished(self, code, status):
        self.read_import_log()
        try:
            if code or status != QProcess.ExitStatus.NormalExit:
                lines = self.import_log.decode(errors="replace").splitlines()
                raise ValueError("Blender could not import the model.\n" + "\n".join(lines[-6:]))
            self.model = load_import(self.source, Path(self.temporary.name))
            self.show_document(self.before, self.model.document())
            self.source_stats.setText(
                f"{self.source.name} · {size_text(self.source.stat().st_size)} source file\n"
                f"{geometry_text(self.model.parts)}\n"
                f"{len(self.model.textures)} materials · "
                f"{sum(len(faces) for _, faces in self.model.colliders):,} authored collision triangles"
            )
            self.status.setText("\n".join(self.model.issues))
        except (OSError, ValueError) as error:
            self.model = None
            self.status.setText(str(error))
        self.update_controls()

    @staticmethod
    def show_document(view, document):
        view.renderer = document.renderer
        view.show_scene(document.variants[0][1], "building")

    def convert(self):
        if self.model is None:
            return
        collision = self.collision.currentData()
        if collision == "authored" and not self.model.colliders:
            self.status.setText("No meshes named COLLISION_… were found.")
            return
        try:
            path, parts, textures, report = convert(self.model, self.workspace, self.scale.value(), collision)
            self.show_document(self.after, preview(path, parts, textures))
            self.output = path
            self.output_stats.setText(
                f"{path.name} · {size_text(report['smod_bytes'])} SMOD\n"
                f"{geometry_text(parts)}\n"
                f"{report['collision_triangles']:,} collision triangles · "
                f"{len(textures)} textures · {size_text(report['total_bytes'])} total"
            )
            self.status.setText("\n".join((str(path.parent), *self.model.issues)))
        except (OSError, ValueError, ArithmeticError) as error:
            self.status.setText(str(error))
        self.update_controls()

    def show_output(self):
        if self.output is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.output.parent)))

    def clear_import(self):
        self.source = self.model = self.output = None
        for view in (self.before, self.after):
            view.stop()
            view.choice = None
            view.renderer = None
            view.queue()
        self.source_stats.clear()
        self.output_stats.clear()
        if self.temporary is not None:
            self.temporary.cleanup()
            self.temporary = None

    def closeEvent(self, event):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.blockSignals(True)
            self.process.kill()
            self.process.waitForFinished(1500)
            self.process.blockSignals(False)
        self.clear_import()
        self.update_controls()
        super().closeEvent(event)
