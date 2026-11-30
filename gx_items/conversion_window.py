"""Independent model conversion window."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QObject, QRunnable, Qt, QSignalBlocker, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget)

from .asset_view import AssetPreview
from .smod_converter import (SOURCE_FILTER, SUFFIXES, bounds, collision_meshes, convert,
                             default_collision_box, load_import, preview, reopen_smod)
from .studio_settings import remember_path, workspace_path


def size_text(size):
    return f"{size:,} B" if size < 1024 else f"{size:,} B ({size / 1024:.1f} KiB)"


def geometry_text(parts):
    lo, hi = bounds([part.vertices["position"][0] for part in parts])
    width, height, depth = hi - lo
    return (f"{sum(len(part.faces) for part in parts):,} triangles · "
            f"{sum(part.vertices.shape[1] for part in parts):,} vertices · {len(parts):,} meshes\n"
            f"{width:.3g} × {height:.3g} × {depth:.3g} GX units (X × Y × Z)")


class ImportSignals(QObject):
    finished = Signal(object, object, object)


class ImportJob(QRunnable):
    def __init__(self, source):
        super().__init__()
        self.source = source
        self.token = object()
        self.signals = ImportSignals()

    def run(self):
        temporary = None
        try:
            temporary = TemporaryDirectory(prefix="gx-studio-model-")
            model = load_import(self.source, Path(temporary.name))
        except Exception as error:
            if temporary is not None:
                temporary.cleanup()
            self.signals.finished.emit(self.token, str(error) or "Could not read the model.", None)
        else:
            self.signals.finished.emit(self.token, model, temporary)


class ConversionWindow(QWidget):
    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("GX Studio — Model Converter")
        self.resize(1100, 660)
        self.settings = parent.settings
        self.directory = parent.studio_dir
        self.workspace = workspace_path(self.settings, "converter/workspace", self.directory) or self.directory / "conversions"
        self.source = self.model = self.output = self.temporary = self.job = None
        self.planned_collision = ()
        outer = QVBoxLayout(self)
        controls = QHBoxLayout()
        outer.addLayout(controls)
        self.pick = QPushButton("Open model…", clicked=self.choose_source)
        self.open_smod = QPushButton("Open SMOD…", clicked=self.choose_smod)
        self.folder = QPushButton("Work folder…", clicked=self.choose_workspace)
        self.reveal = QPushButton("Open output", clicked=self.show_output)
        for button in (self.pick, self.open_smod, self.folder, self.reveal):
            controls.addWidget(button)
        controls.addStretch()
        controls.addWidget(QLabel("Scale"))
        self.scale = QDoubleSpinBox()
        self.scale.setDecimals(4)
        self.scale.setRange(.0001, 10000)
        self.scale.setValue(1)
        controls.addWidget(self.scale)
        self.reference = QCheckBox("GX character")
        self.reference.setToolTip("Show a Human Fighter at the default GX height beside the model.")
        controls.addWidget(self.reference)
        self.export = QPushButton("Convert to SMOD", clicked=self.convert)
        controls.addWidget(self.export)
        collision_controls = QHBoxLayout()
        outer.addLayout(collision_controls)
        collision_controls.addWidget(QLabel("Export collision"))
        self.collision = QComboBox()
        self.collision.addItem("No collision", "none")
        self.collision.addItem("Use visible geometry", "visual")
        self.collision.addItem("Use COLLISION_ meshes", "authored")
        self.collision.addItem("Generate box", "box")
        collision_controls.addWidget(self.collision)
        collision_controls.addWidget(QLabel("Preview"))
        self.collision_view = QComboBox()
        self.collision_view.addItem("Model", "model")
        self.collision_view.addItem("Model + collision", "overlay")
        self.collision_view.addItem("Collision only", "only")
        self.collision_view.setCurrentIndex(1)
        collision_controls.addWidget(self.collision_view)
        self.collision_stats = QLabel()
        collision_controls.addWidget(self.collision_stats)
        collision_controls.addStretch()
        self.box_panel = QWidget()
        box_layout = QHBoxLayout(self.box_panel)
        box_layout.setContentsMargins(0, 0, 0, 0)
        self.center = self.box_controls(box_layout, "Center XYZ", -1000000)
        self.dimensions = self.box_controls(box_layout, "Size XYZ", .001)
        box_layout.addWidget(QPushButton("Fit to model", clicked=self.fit_box))
        box_layout.addStretch()
        self.box_panel.setToolTip("Box coordinates are in model units before Scale is applied.")
        outer.addWidget(self.box_panel)
        self.workspace_label = QLabel()
        self.workspace_label.setTextFormat(Qt.TextFormat.PlainText)
        self.workspace_label.setWordWrap(True)
        outer.addWidget(self.workspace_label)
        views = QHBoxLayout()
        outer.addLayout(views, 1)
        self.before, self.source_stats = self.panel("Source", views)
        self.after, self.output_stats = self.panel("Converted SMOD", views)
        self.status = QLabel("Open a GLB, glTF or OBJ file.")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        outer.addWidget(self.status)
        self.scale.valueChanged.connect(self.refresh_preview)
        self.reference.toggled.connect(self.refresh_preview)
        self.collision.currentIndexChanged.connect(self.update_collision)
        self.collision_view.currentIndexChanged.connect(self.refresh_preview)
        for field in (*self.center, *self.dimensions):
            field.valueChanged.connect(self.update_collision)
        self.update_controls()
        self.update_collision()

    @staticmethod
    def box_controls(layout, label, minimum):
        layout.addWidget(QLabel(label))
        fields = []
        for axis in "XYZ":
            field = QDoubleSpinBox()
            field.setAccessibleName(f"{label} {axis}")
            field.setDecimals(3)
            field.setRange(minimum, 1000000)
            field.setSingleStep(.05)
            field.setKeyboardTracking(False)
            layout.addWidget(field)
            fields.append(field)
        return tuple(fields)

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
        busy = self.job is not None
        self.pick.setEnabled(not busy)
        self.open_smod.setEnabled(not busy)
        self.collision.setEnabled(self.model is not None)
        authored = self.collision.model().item(self.collision.findData("authored"))
        authored.setEnabled(self.model is not None and bool(self.model.colliders))
        self.export.setEnabled(not busy and self.model is not None)
        self.reveal.setEnabled(self.output is not None)
        self.workspace_label.setText(str(self.workspace))
        available = self.parentWidget().client_data is not None
        self.reference.setEnabled(available)
        self.reference.setToolTip("Show a Human Fighter at the default GX height beside the model."
                                  if available else "Select a GX client workspace to show a reference character.")

    def choose_workspace(self):
        picked = QFileDialog.getExistingDirectory(self, "Conversion work folder", str(self.workspace.parent))
        if picked:
            self.workspace = Path(picked)
            remember_path(self.settings, "converter/workspace", self.workspace, self.directory)
            self.update_controls()

    def choose_source(self):
        file, _ = QFileDialog.getOpenFileName(self, "Open source model", str(self.source.parent if self.source else ""), SOURCE_FILTER)
        if file:
            self.open_source(Path(file))

    def choose_smod(self):
        start = self.output.parent if self.output else self.workspace
        file, _ = QFileDialog.getOpenFileName(self, "Open converted SMOD", str(start), "GX static models (*.smod)")
        if file:
            self.open_converted(Path(file))

    def open_converted(self, path):
        try:
            path = path.resolve()
            parts, textures, colliders = reopen_smod(path, self.parentWidget().client_data)
            smod_bytes = path.stat().st_size
            files = {Path(texture) for texture in textures.values() if texture}
            total = smod_bytes + sum(texture.stat().st_size for texture in files)
            self.show_result(path, parts, textures, colliders, smod_bytes, total)
            self.status.setText(str(path))
        except (OSError, ValueError) as error:
            self.status.setText(str(error))
        self.update_controls()

    def open_source(self, source):
        if source.suffix.casefold() not in SUFFIXES:
            self.status.setText("Choose a GLB, glTF or OBJ file.")
            return
        if self.job is not None:
            return
        self.clear_import()
        self.source = source.resolve()
        self.status.setText(f"Importing {source.name}…")
        self.job = ImportJob(self.source)
        self.job.signals.finished.connect(self.import_finished)
        QThreadPool.globalInstance().start(self.job)
        self.update_controls()

    def import_finished(self, token, result, temporary):
        if self.job is None or self.job.token is not token:
            if temporary is not None:
                temporary.cleanup()
            return
        self.job = None
        if temporary is None:
            self.status.setText(result)
            self.update_controls()
            return
        self.model, self.temporary = result, temporary
        try:
            self.fit_box()
            self.collision.setCurrentIndex(self.collision.findData("authored" if self.model.colliders else "none"))
            self.update_collision()
            self.show_document(self.before, self.model.document(), self.scale.value(), self.planned_collision)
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

    def show_document(self, view, document, scale=1, colliders=()):
        view.renderer = document.renderer
        scene = replace(document.variants[0][1], scale=scale, client_data=self.reference_data(),
                        colliders=colliders, collision_view=self.collision_view.currentData())
        view.show_scene(scene, "building")

    def reference_data(self):
        return self.parentWidget().client_data if self.reference.isChecked() else None

    def box_values(self):
        return tuple(field.value() for field in self.center), tuple(field.value() for field in self.dimensions)

    def fit_box(self):
        if self.model is None:
            return
        center, size = default_collision_box(self.model.parts)
        for field, value in zip((*self.center, *self.dimensions), (*center, *size), strict=True):
            with QSignalBlocker(field):
                field.setValue(float(value))
        self.update_collision()

    def update_collision(self, *_):
        mode = self.collision.currentData()
        self.box_panel.setVisible(self.model is not None and mode == "box")
        self.planned_collision = collision_meshes(self.model, mode, self.box_values()) if self.model is not None else ()
        count = sum(len(faces) for _, faces in self.planned_collision)
        self.collision_stats.setText(f"Source export: {count:,} collision triangles" if self.model is not None else "")
        self.refresh_preview()

    def refresh_preview(self, *_):
        for view, scale in ((self.before, self.scale.value()), (self.after, 1)):
            scene = view.choice
            if scene is None:
                continue
            client_data = self.reference_data()
            colliders = self.planned_collision if view is self.before else scene.colliders
            mode = self.collision_view.currentData()
            if (scene.scale == scale and scene.client_data == client_data and scene.colliders is colliders
                    and scene.collision_view == mode):
                continue
            view.choice = replace(scene, scale=scale, client_data=client_data, colliders=colliders, collision_view=mode)
            view.model_revision += 1
            view.queue()

    def convert(self):
        if self.model is None:
            return
        collision = self.collision.currentData()
        if collision == "authored" and not self.model.colliders:
            self.status.setText("No meshes named COLLISION_… were found.")
            return
        try:
            path, parts, textures, report, colliders = convert(
                self.model, self.workspace, self.scale.value(), collision, self.box_values(),
            )
            self.show_result(path, parts, textures, colliders, report["smod_bytes"], report["total_bytes"])
            self.status.setText("\n".join((str(path.parent), *self.model.issues)))
        except (OSError, ValueError, ArithmeticError) as error:
            self.status.setText(str(error))
        self.update_controls()

    def show_result(self, path, parts, textures, colliders, smod_bytes, total):
        self.show_document(self.after, preview(path, parts, textures), colliders=colliders)
        self.output = path
        count = sum(len(faces) for _, faces in colliders)
        self.output_stats.setText(
            f"{path.name} · {size_text(smod_bytes)} SMOD\n"
            f"{geometry_text(parts)}\n"
            f"{count:,} collision triangles · {sum(bool(texture) for texture in textures.values())} textures · "
            f"{size_text(total)} total"
        )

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
        self.update_collision()
        if self.temporary is not None:
            self.temporary.cleanup()
            self.temporary = None

    def closeEvent(self, event):
        # The import worker owns its temporary directory until it reports back.
        self.job = None
        self.clear_import()
        self.update_controls()
        super().closeEvent(event)
