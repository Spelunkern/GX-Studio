"""Read-only windows for GX meshes, textures, animations and media."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from os import environ
from json import dumps
from pathlib import Path
from sqlite3 import Error as SQLiteError
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from PIL.Image import DecompressionBombError

from PySide6.QtCore import QProcess, QSignalBlocker, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QPushButton, QScrollArea, QSizePolicy,
    QMessageBox, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from .asset_models import (
    ASSET_EXTENSIONS, AUDIO_EXTENSIONS, FONT_EXTENSIONS, IMAGE_EXTENSIONS, MODEL_EXTENSIONS, cloth_texture_paths,
    effect_components, open_model,
)
from .catalog import decode_text
from .client_model_data import EMBLEM_FILTER, EmblemCatalog, emblem_texture_directory
from .equipment_models import ModelAssets, basename, dds_name
from .equipment_preview import AnimatedPreview
from .image_assets import read_image
from .mon_catalog import MonCatalog
from .monster_data import MonsterCatalog
from .npcquest_data import NPCQuestCatalog
from .install import save_model_table
from .safe_zones import SafeZones, check_map_config
from .svmap import ServerMap, read_area_text, read_world_area_names
from .svmap_view import ServerMapView
from .wld import WorldLayout
from .wld_draft import WorldDraft, install_world_draft
from .wld_live import LiveWorldView
from .wld_terrain import local_mask_overrides
from .wld_geometry import export_geometry, geometry_builder, geometry_inputs, geometry_map_id
from .wld_info import dungeon_bounds, dungeon_summary, field_summary, world_minimap
from .wld_view import WorldLayoutView

ASSET_FILTER = ("Client assets (" + " ".join(f"*{ext} *{ext.upper()}" for ext in sorted(ASSET_EXTENSIONS))
                + f" {EMBLEM_FILTER})")


def publish_preview_control(path, raw):
    staged = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".control-", delete=False) as stream:
            staged = Path(stream.name)
            stream.write(raw)
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def publish_preview_draft(path, data, inherited_masks):
    with NamedTemporaryFile(dir=path.parent, prefix=".draft-", delete=False) as stream:
        staged = Path(stream.name)
    try:
        with ZipFile(staged, "w") as archive:
            archive.writestr("map.wld", data.raw)
            masks = inherited_masks | {name.casefold(): value for name, value in data.terrain_masks.items()}
            for name, (_, raw) in masks.items():
                archive.writestr(name, raw)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def load_mob_context(assets):
    monsters = {}
    try:
        if (path := assets.resolve("monster/Monster.SData")) is not None:
            catalog = MonsterCatalog.open(path)
            monsters = {number: catalog.row(number) for number in range(len(catalog.records))}
    except (OSError, ValueError):
        pass
    models = ()
    model_assets = None
    try:
        if (path := assets.resolve("monster/Monster.MON")) is not None:
            models = MonCatalog.open(path).records
            model_assets = ModelAssets(path.parent)
    except (OSError, ValueError):
        pass
    return monsters, (model_assets, models)


def server_map_assets(source, workspace):
    if workspace is None or not (source.stem.isascii() and source.stem.isdecimal()):
        return None, {}, {}, (), (None, ())
    map_id = int(source.stem)
    assets = ModelAssets(workspace)
    minimap = None
    for filename in (f"minimap_{map_id}.png", f"minimap_{map_id}.tga", f"{map_id}.png", f"{map_id}.tga"):
        if (path := assets.resolve(f"interface/minimap/{filename}")) is not None:
            try:
                minimap = read_image(path)
            except (OSError, ValueError, DecompressionBombError):
                continue
            break
    monsters, mob_assets = load_mob_context(assets)
    npcs = {}
    try:
        if (path := assets.resolve("npc/NpcQuest.SData")) is not None:
            npcs = NPCQuestCatalog.open(path).data.npcs
    except (OSError, ValueError):
        pass
    areas = ()
    try:
        if assets.resolve(f"world/{map_id}.wld") is not None:
            localized = read_area_text(assets.read(f"world/{map_id}.txt")) if assets.resolve(f"world/{map_id}.txt") else {}

            def banner_file(stem):
                return next((path for extension in ("png", "tga", "dds")
                             if assets.resolve(path := f"interface/worldname/{stem}.{extension}") is not None),
                            f"interface/worldname/{stem}.png")

            areas = read_world_area_names(assets.read(f"world/{map_id}.wld"), localized, map_id, banner_file)
    except (OSError, ValueError):
        pass
    return minimap, monsters, npcs, areas, mob_assets


def server_safe_zones(source, server_data):
    if not (source.stem.isascii() and source.stem.isdecimal() and int(source.stem) <= 65535):
        return None, None, "A numeric server map ID is required."
    roots = (source.parent.parent, server_data)
    for root in roots:
        if root is not None and (path := ModelAssets(root).resolve("game/SafeZones.INI")) is not None:
            try:
                check_map_config(path, int(source.stem))
                return path, SafeZones.open(path), ""
            except (OSError, ValueError) as error:
                return path, None, str(error)
    return None, None, "Server game/SafeZones.INI is unavailable."


def read_document(source, workspace, server_data=None):
    ext = source.suffix.casefold()
    if ext == ".wld":
        return "world_layout", (WorldLayout.open(source), False)
    if ext == ".svmap":
        data = ServerMap.open(source)
        return "server_map", (data, *server_map_assets(source, workspace), server_safe_zones(source, server_data),
                              int(source.stem) if source.stem.isascii() and source.stem.isdecimal() else None)
    if folder := emblem_texture_directory(source):
        assets = ModelAssets(source.parent)
        return "textures", tuple(
            (f"{index} · {name}", assets.resolve(f"{folder}/{dds_name(name)}"))
            for index, row in enumerate(EmblemCatalog.open(source).records, 1)
            if (name := decode_text(row))
        )
    if ext in MODEL_EXTENSIONS:
        return "model", open_model(source, workspace)
    if ext in IMAGE_EXTENSIONS:
        return "image", read_image(source)
    if ext == ".ctl":
        return "textures", cloth_texture_paths(source, workspace)
    if ext in FONT_EXTENSIONS:
        return "font", source
    if ext in AUDIO_EXTENSIONS:
        if not source.is_file():
            raise FileNotFoundError(source.name)
        return "audio", source
    raise ValueError("This asset format has no viewer.")


class AssetPreview(AnimatedPreview):
    def __init__(self, parent):
        super().__init__(580, 440, parent)
        self.kind = "armor"
        self.playing = True
        self.paused_at = 0
        self.zoom = 1
        self.pane.enable_resizing()
        self.pane.viewport_changed.connect(self.queue)
        layout = self.layout()
        layout.setAlignment(self.pane, Qt.AlignmentFlag(0))
        layout.setStretchFactor(self.pane, 1)
        layout.takeAt(layout.count() - 1)

    def show_scene(self, scene, kind):
        self.stop()
        self.choice = scene
        self.kind = kind
        self.model_revision += 1
        self.turn = 0
        self.playing = True
        self.paused_at = 0
        self.restart_effects()

    def set_playing(self, playing):
        now = monotonic()
        if playing:
            self.started = now - self.paused_at
        else:
            self.paused_at = now - self.started
        self.playing = playing
        self.queue()

    def effect_options(self):
        return self.playing, self.paused_at, self.zoom

    def render_size(self):
        size = self.pane.dimensions
        maximum = 560 if self.kind == "dungeon" else 680 if self.kind == "world" else 860
        if self.choice.eft and len(self.choice.eft[1]) > 32:
            maximum = min(maximum, 460)
        if max(size.width(), size.height()) > maximum:
            size = size.scaled(maximum, maximum, Qt.AspectRatioMode.KeepAspectRatio)
        return size.width(), size.height()


class ImageCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.pixmap = QPixmap()
        self.size_to_draw = QSize()

    def paintEvent(self, event):
        if self.pixmap.isNull():
            return
        painter = QPainter(self)
        width, height = self.size_to_draw.width(), self.size_to_draw.height()
        exposed = event.rect()
        step = 12
        first_x, first_y = exposed.left() // step, exposed.top() // step
        end_x = min(exposed.right(), width - 1) // step
        end_y = min(exposed.bottom(), height - 1) // step
        colors = (QColor("#dedede"), QColor("#fafafa"))
        for y in range(first_y, end_y + 1):
            for x in range(first_x, end_x + 1):
                painter.fillRect(x * step, y * step, min(step, width - x * step),
                                 min(step, height - y * step), colors[(x + y) % 2])
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(0, 0, width, height, self.pixmap)


class ImageView(QScrollArea):
    def __init__(self):
        super().__init__()
        self.canvas = ImageCanvas()
        self.setWidget(self.canvas)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom = None

    def set_image(self, data):
        self.canvas.pixmap = QPixmap()
        if data is not None:
            self.canvas.pixmap = data.pixmap()
        self.fit_image()

    def set_zoom(self, zoom):
        self.zoom = zoom
        self.fit_image()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_image()

    def fit_image(self):
        size = self.canvas.pixmap.size()
        if not size.isEmpty():
            if self.zoom is None:
                room = self.viewport().size() - QSize(16, 16)
                if room.isValid() and (size.width() > room.width() or size.height() > room.height()):
                    size = size.scaled(room, Qt.AspectRatioMode.KeepAspectRatio)
            else:
                size = size * self.zoom
        self.canvas.size_to_draw = size
        self.canvas.resize(size)
        self.canvas.update()


def duration_label(milliseconds):
    seconds = max(0, milliseconds) // 1000
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}:{seconds:02d}"


class AudioView(QWidget):
    def __init__(self, settings):
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

        super().__init__()
        self.settings = settings
        self.output = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.output)
        self.play_button = QPushButton("Play")
        self.stop_button = QPushButton("Stop")
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setEnabled(False)
        self.clock = QLabel("0:00 / 0:00")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(settings.value("asset/volume", 70, type=int))
        self.output.setVolume(self.volume.value() / 100)
        self.volume.setAccessibleName("Volume")
        self.seek.setAccessibleName("Playback Position")
        self.issue = QLabel()
        self.issue.setWordWrap(True)
        self.issue.setTextFormat(Qt.TextFormat.PlainText)

        layout = QVBoxLayout(self)
        layout.addStretch()
        layout.addWidget(self.seek)
        transport = QHBoxLayout()
        for child in (self.play_button, self.stop_button, self.clock):
            transport.addWidget(child)
        transport.addStretch(1)
        transport.addWidget(QLabel("Volume"))
        transport.addWidget(self.volume, 1)
        layout.addLayout(transport)
        layout.addWidget(self.issue)
        layout.addStretch()

        self.play_button.clicked.connect(self.toggle)
        self.stop_button.clicked.connect(self.player.stop)
        self.seek.sliderReleased.connect(lambda: self.player.setPosition(self.seek.value()))
        self.seek.actionTriggered.connect(self.seek_action)
        self.volume.valueChanged.connect(self.set_volume)
        self.player.playbackStateChanged.connect(self.state)
        self.player.positionChanged.connect(self.update_clock)
        self.player.durationChanged.connect(self.set_duration)
        self.player.seekableChanged.connect(self.seek.setEnabled)
        self.player.errorOccurred.connect(lambda _, message: self.issue.setText(message))

    def load(self, source):
        self.issue.clear()
        self.player.setSource(QUrl.fromLocalFile(str(source)))

    def clear(self):
        self.player.stop()
        self.player.setSource(QUrl())
        self.issue.clear()

    def toggle(self):
        if self.player.isPlaying():
            self.player.pause()
        else:
            self.player.play()

    def state(self, *_):
        self.play_button.setText("Pause" if self.player.isPlaying() else "Play")

    def seek_action(self, _):
        if not self.seek.isSliderDown():
            self.player.setPosition(self.seek.sliderPosition())

    def set_duration(self, duration):
        self.seek.setRange(0, duration)
        self.update_clock(self.player.position())

    def update_clock(self, position):
        if not self.seek.isSliderDown():
            self.seek.setValue(position)
        self.clock.setText(f"{duration_label(position)} / {duration_label(self.player.duration())}")

    def set_volume(self, value):
        self.output.setVolume(value / 100)
        self.settings.setValue("asset/volume", value)


class AssetWindow(QMainWindow):
    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.setWindowTitle("Asset Viewer")
        self.resize(740, 545)
        self.studio = studio
        self.settings = studio.settings
        self.source = None
        self.variants = ()
        self.component_choices = ()
        self.mode = ""
        self.font_id = -1
        self.audio = None
        menu = self.menuBar().addMenu("&File")
        self.save_layout = menu.addAction("&Install World Layout", "Ctrl+S", self.save_world_layout)
        self.save_layout.setVisible(False)
        self.export_geometry = menu.addAction("Export Server Geometry…", self.export_world_geometry)
        self.export_geometry.setVisible(False)
        self.save_map = menu.addAction("&Save Server Map", "Ctrl+S", self.save_server_map)
        self.save_map.setVisible(False)
        self.save_zones = menu.addAction("Save SafeZones.INI", "Ctrl+Shift+S", self.save_safe_zones)
        self.save_zones.setVisible(False)
        menu.addAction("&Close", "Ctrl+W", self.close)
        body = QWidget()
        layout = QVBoxLayout(body)
        controls = QHBoxLayout()
        self.selector = QComboBox()
        self.selector.setAccessibleName("Preview Selection")
        self.selector.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.selector.currentIndexChanged.connect(self.select_variant)
        controls.addWidget(self.selector, 1)
        self.components = QComboBox()
        self.components.setAccessibleName("Effect Component")
        self.components.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.components.currentIndexChanged.connect(self.select_component)
        controls.addWidget(self.components, 1)
        self.animation = QPushButton("Pause", checkable=True, checked=True)
        self.animation.toggled.connect(self.toggle_animation)
        controls.addWidget(self.animation)
        self.zoom = QComboBox()
        self.zoom.setAccessibleName("Zoom")
        self.zoom.addItem("Fit", None)
        for scale in (.25, .5, 1, 2, 4):
            self.zoom.addItem(f"{scale * 100:.0f}%", scale)
        self.zoom.currentIndexChanged.connect(self.set_zoom)
        controls.addWidget(self.zoom)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.model = AssetPreview(self)
        self.images = ImageView()
        self.preview_process = QProcess(self)
        self.preview_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.preview_process.readyReadStandardOutput.connect(self.read_world_preview)
        self.preview_process.finished.connect(self.world_preview_finished)
        self.preview_process.errorOccurred.connect(self.world_preview_error)
        self.preview_timer = QTimer(self, singleShot=True, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.preview_timer.timeout.connect(self.write_world_preview)
        self.preview_temp = None
        self.preview_base_masks = {}
        self.preview_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gx-preview")
        self.preview_write = None
        self.preview_write_pending = False
        self.preview_write_timer = QTimer(self, interval=8, timerType=Qt.TimerType.PreciseTimer)
        self.preview_write_timer.timeout.connect(self.finish_preview_write)
        self.preview_jump = 0
        self.preview_output = b""
        self.preview_partial = b""
        self.preview_button = QPushButton("Open Live 3D View", clicked=self.open_world_preview)
        self.preview_button.hide()
        controls.insertWidget(0, self.preview_button)
        self.world_layout = WorldLayoutView(self)
        self.world_layout.edited.connect(self.queue_world_preview)
        self.world_layout.edited.connect(self.update_map_status)
        self.live_world = LiveWorldView(self.world_layout)
        self.live_world.edited.connect(self.queue_world_preview)
        self.live_world.view_changed.connect(self.write_preview_view)
        self.live_world.tools_changed.connect(self.write_preview_tools)
        self.live_world.navigate.connect(self.jump_to_region)
        self.live_world.finish.connect(self.finish_world_preview)
        self.live_world.export_geometry.connect(self.export_world_geometry)
        self.live_world.undo.connect(lambda: self.world_history(-1))
        self.live_world.redo.connect(lambda: self.world_history(1))
        self.world_layout.edited.connect(self.live_world.refresh)
        self.world_undo = QShortcut(QKeySequence.StandardKey.Undo, self, activated=lambda: self.world_history(-1))
        self.world_redo = QShortcut(QKeySequence.StandardKey.Redo, self, activated=lambda: self.world_history(1))
        self.world_undo.setEnabled(False)
        self.world_redo.setEnabled(False)
        self.server_map = ServerMapView(self)
        self.server_map.edited.connect(self.update_map_status)
        self.server_map.save_zones_requested.connect(self.save_safe_zones)
        self.font_sample = QLabel(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ\nabcdefghijklmnopqrstuvwxyz\n0123456789  ÁÉÍÓÚ  Ññ  ¿¡  €\n"
            "The quick brown fox jumps over the lazy dog."
        )
        self.font_sample.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.font_sample.setWordWrap(True)
        for widget in (self.model, self.images, self.font_sample, self.server_map, self.world_layout, self.live_world):
            self.pages.addWidget(widget)
        self.setCentralWidget(body)

    def load(self, source, document):
        self.clear()
        self.source = source
        self.mode, data = document
        if self.mode in ("server_map", "world_layout") and not self.isMaximized():
            self.resize(max(self.width(), 995), max(self.height(), 565))
        self.setWindowTitle(source.name + " · Asset Viewer")
        self.zoom.setVisible(self.mode in ("image", "textures", "model"))
        with QSignalBlocker(self.zoom):
            self.zoom.setCurrentIndex(0)
        self.set_zoom()
        if self.mode == "model":
            self.pages.setCurrentWidget(self.model)
            self.model.renderer, self.variants = data.renderer, data.variants
        elif self.mode == "world_layout":
            self.pages.setCurrentWidget(self.world_layout)
            self.wld_bounds_key = None
            self.wld_bounds = None
            try:
                self.world_layout.load(*data, minimap=world_minimap(source, self.studio.client_data),
                                       drafts=self.studio.studio_dir / "world-drafts", source=source)
            except (OSError, ValueError, SQLiteError) as error:
                QMessageBox.warning(self, "World Draft", str(error))
                self.clear()
                return
            self.update_map_status()
        elif self.mode == "server_map":
            self.pages.setCurrentWidget(self.server_map)
            self.server_map.load(*data)
            self.update_map_status()
        elif self.mode == "textures":
            self.pages.setCurrentWidget(self.images)
            self.variants = data
        elif self.mode == "image":
            self.pages.setCurrentWidget(self.images)
            self.images.set_image(data)
            self.statusBar().showMessage(data.description)
        elif self.mode == "font":
            self.pages.setCurrentWidget(self.font_sample)
            self.font_id = QFontDatabase.addApplicationFont(str(source))
            families = QFontDatabase.applicationFontFamilies(self.font_id)
            if families:
                self.font_sample.setFont(QFont(families[0], 21))
                self.statusBar().showMessage(" · ".join(families))
            else:
                self.statusBar().showMessage("The font could not be opened.")
        elif self.mode == "audio":
            if self.audio is None:
                try:
                    self.audio = AudioView(self.settings)
                except ImportError:
                    self.statusBar().showMessage("The Qt multimedia module is unavailable.")
                else:
                    self.pages.addWidget(self.audio)
            if self.audio is not None:
                self.pages.setCurrentWidget(self.audio)
                self.audio.load(source)
                self.statusBar().showMessage("WAV audio" if source.suffix.casefold() == ".wav" else "Ogg audio")
        with QSignalBlocker(self.selector):
            self.selector.clear()
            self.selector.addItems([name for name, _ in self.variants])
            index = 0
            if self.mode == "model" and source.suffix.casefold() == ".seff":
                index = next((i for i, (_, scene) in enumerate(self.variants)
                              if any(layer.supported() and data.renderer.assets.resolve(f"Effect/DDS/{basename(layer.texture)}")
                                     for _, layer in scene.seff)), 0)
                self.selector.setCurrentIndex(index)
        self.selector.setVisible(len(self.variants) > 1)
        if self.variants:
            self.select_variant(index)

    def changed(self):
        if self.mode == "world_layout":
            return self.world_layout.changed()
        return self.mode == "server_map" and self.server_map.changed()

    def world_has_draft(self):
        draft = self.world_layout.draft
        return self.changed() or (draft is not None and draft.has_edits())

    def discard_world_draft(self):
        draft = self.world_layout.draft
        try:
            if draft is not None:
                draft.discard()
        except SQLiteError as error:
            self.world_layout.error(error)
            return False
        self.clear()
        return True

    def confirm_discard(self):
        if self.mode == "world_layout":
            if not self.world_has_draft():
                return True
            box = QMessageBox(QMessageBox.Icon.Question, "Close World Layout",
                              "Keep the draft for next time or discard all its edits?", parent=self)
            keep = box.addButton("Keep Draft", QMessageBox.ButtonRole.AcceptRole)
            discard = box.addButton("Discard Draft", QMessageBox.ButtonRole.DestructiveRole)
            cancel = box.addButton(QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(cancel)
            box.exec()
            choice = box.clickedButton()
            return choice == keep or (choice == discard and self.discard_world_draft())
        return not self.changed() or QMessageBox.question(
            self, "Unsaved Map", "Discard unsaved map edits?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Discard

    def update_map_status(self):
        layout = self.mode == "world_layout"
        self.preview_button.setVisible(layout)
        self.world_undo.setEnabled(layout)
        self.world_redo.setEnabled(layout)
        self.save_layout.setVisible(layout)
        self.export_geometry.setVisible(layout)
        can_export = layout and self.studio.task is None and self.world_layout.data is not None
        self.export_geometry.setEnabled(can_export)
        self.live_world.geometry_button.setEnabled(can_export)
        self.save_layout.setEnabled(layout and self.world_layout.changed() and self.studio.task is None)
        if layout and self.world_layout.data is not None:
            data = self.world_layout.data
            if data.kind == b"FLD":
                summary = field_summary(data.size, data.side)
            else:
                layout_name = data.record(data.sections["Layout"], 0)[0]
                if layout_name != self.wld_bounds_key:
                    self.wld_bounds_key = layout_name
                    self.wld_bounds = dungeon_bounds(self.studio.client_data, layout_name)
                summary = dungeon_summary(self.wld_bounds)
            pending = " · Unsaved changes" if self.changed() else ""
            self.setWindowTitle(self.source.name + (" *" if self.changed() else "") + " · World Layout")
            self.statusBar().showMessage(summary + pending)
        visible = self.mode == "server_map"
        self.save_map.setVisible(visible)
        self.save_map.setEnabled(visible and self.server_map.map_changed() and self.studio.task is None)
        self.save_zones.setVisible(visible and self.server_map.safe_config is not None)
        self.save_zones.setEnabled(visible and self.server_map.safe_changed() and self.studio.task is None)
        self.server_map.update_safe_save(self.save_zones.isEnabled())
        if visible:
            data = self.server_map.data
            pending = " · Unsaved changes" if self.changed() else ""
            self.setWindowTitle(self.source.name + (" *" if self.changed() else "") + " · Server Map")
            self.statusBar().showMessage(f"{data.size:,} × {data.size:,} · Cell size {data.cell_size}{pending}")

    def open_world_preview(self):
        if self.preview_process.state() != QProcess.ProcessState.NotRunning:
            self.finish_world_preview()
            return
        data = self.studio.client_data
        if data is None:
            QMessageBox.warning(self, "Live 3D View", "Open a GX workspace with loose client data first.")
            return
        executable = environ.get("GX_STUDIO_WORLD_PREVIEW", "")
        if not executable or not Path(executable).is_file():
            executable = self.settings.value("asset/worldPreviewExecutable", "", type=str)
        if not executable or not Path(executable).is_file():
            directory = str(data.parent)
            executable, _ = QFileDialog.getOpenFileName(
                self, "Select Shaiya GX with World Preview Support", directory,
            )
            if not executable:
                return
            self.settings.setValue("asset/worldPreviewExecutable", executable)
        try:
            self.preview_base_masks = local_mask_overrides(self.source, data)
        except OSError as error:
            self.world_layout.error(error)
            return
        self.preview_temp = TemporaryDirectory(prefix="gx-studio-wld-")
        self.preview_output = b""
        self.preview_partial = b""
        draft_path = Path(self.preview_temp.name) / "draft.zip"
        try:
            publish_preview_draft(draft_path, self.world_layout.data, self.preview_base_masks)
        except OSError as error:
            self.statusBar().showMessage(f"Could not open live draft: {error}")
            self.stop_world_preview()
            return
        self.preview_actor_source = None
        self.live_world.load(data, self.source, self.studio.server_data, lambda: load_mob_context(ModelAssets(data)))
        self.pages.setCurrentWidget(self.live_world)
        self.preview_button.setText("Finish Live Editing…")
        self.showMaximized()
        self.write_preview_view()
        self.write_preview_tools()
        args = ["-data", str(data), "-map-stem", self.source.stem,
                "-map-preview", str(draft_path)]
        platform_name = QGuiApplication.platformName()
        if platform_name == "xcb":
            args += ["-map-embed", "-map-parent", str(self.live_world.native_parent())]
        elif platform_name == "windows":
            args.append("-map-embed")
        else:
            self.live_world.message.setText("GX is rendering in its own window.")
        self.preview_process.start(executable, args)

    def write_preview_view(self):
        if self.preview_temp is not None:
            try:
                profile = " ".join(map(str, self.live_world.view_settings())).encode()
                publish_preview_control(Path(self.preview_temp.name) / "view", profile)
            except OSError as error:
                self.statusBar().showMessage(str(error))

    def write_preview_tools(self):
        if self.preview_temp is not None:
            try:
                tools = self.live_world.active_regions()
                if tools in self.live_world.actor_tools:
                    selection = tools.area.currentIndex() if tools is self.live_world.npcs else -1
                    source = (tools.server, tools.kind, selection, tools.preview_revision)
                    cached = self.preview_actor_source
                    if cached is None or cached[0] is not source[0] or cached[1:] != source[1:]:
                        actors = {"kind": tools.kind, **tools.preview_data()}
                        publish_preview_control(Path(self.preview_temp.name) / "actors", dumps(actors).encode())
                        self.preview_actor_source = source
                profile = " ".join(map(str, self.live_world.tools_settings())).encode()
                path = Path(self.preview_temp.name) / "tools"
                if not path.exists() or path.read_bytes() != profile:
                    publish_preview_control(path, profile)
            except OSError as error:
                self.statusBar().showMessage(str(error))

    def jump_to_region(self, x, y, z):
        if self.preview_temp is not None:
            self.preview_jump += 1
            try:
                profile = f"{self.preview_jump} {x} {y} {z}".encode()
                publish_preview_control(Path(self.preview_temp.name) / "jump", profile)
            except OSError as error:
                self.statusBar().showMessage(str(error))

    def world_history(self, direction):
        if self.mode == "world_layout" and self.studio.task is None:
            self.live_world.cancel_edit()
            self.world_layout.history(direction)

    def finish_world_preview(self):
        if self.studio.task is not None:
            return
        self.live_world.commit_edit()
        if not self.world_has_draft():
            self.stop_world_preview()
            return
        self.save_world_layout(finish=True)

    def queue_world_preview(self):
        if self.preview_temp is not None and not self.preview_timer.isActive():
            self.preview_timer.start()

    def write_world_preview(self):
        if self.preview_temp is None or self.world_layout.data is None:
            return
        if self.preview_write is not None:
            self.preview_write_pending = True
            return
        path = Path(self.preview_temp.name) / "draft.zip"
        self.preview_write = self.preview_worker.submit(
            publish_preview_draft, path, self.world_layout.data, self.preview_base_masks,
        )
        self.preview_write_timer.start()

    def finish_preview_write(self):
        if self.preview_write is None or not self.preview_write.done():
            return
        finished, self.preview_write = self.preview_write, None
        self.preview_write_timer.stop()
        try:
            finished.result()
        except OSError as error:
            self.statusBar().showMessage(f"Could not update live draft: {error}")
        if self.preview_write_pending:
            self.preview_write_pending = False
            self.write_world_preview()

    def read_world_preview(self):
        chunk = bytes(self.preview_process.readAllStandardOutput())
        self.preview_output = (self.preview_output + chunk)[-8192:]
        *lines, tail = (self.preview_partial + chunk).split(b"\n")
        self.preview_partial = tail[-8192:]
        for line in lines:
            if line.startswith(b"GX_STUDIO_WINDOW ") and self.preview_temp is not None:
                self.live_world.embed(int(line.split()[1]))
            elif line.startswith(b"GX_STUDIO_LISTENER "):
                self.live_world.set_listener(*map(float, line.split()[1:]))
            elif line == b"GX_STUDIO_BRUSH_START":
                if brush := self.live_world.active_brush():
                    brush.start()
            elif line == b"GX_STUDIO_BRUSH_END":
                self.live_world.terrain.end()
                self.live_world.lightmaps.end()
            elif line.startswith(b"GX_STUDIO_BRUSH "):
                if brush := self.live_world.active_brush():
                    brush.dab(*map(float, line.split()[1:]))
            elif line.startswith(b"GX_STUDIO_PORTAL_POINT "):
                _, token, *point = line.split()
                if self.live_world.active_regions() is self.live_world.portals:
                    self.live_world.portals.place_point(int(token), *map(float, point))
            elif line.startswith(b"GX_STUDIO_SURFACE_POINT "):
                _, kind, token, *point = line.split()
                tools = self.live_world.active_regions()
                if tools in self.live_world.placement_tools and tools.kind == int(kind):
                    tools.place_point(int(token), *map(float, point))
            elif line.startswith(b"GX_STUDIO_OBJECT_POINTS "):
                _, kind, token, *coords = line.split()
                tools = self.live_world.active_regions()
                if tools in self.live_world.object_tools and tools.kind == int(kind):
                    values = iter(map(float, coords))
                    points = tuple(zip(values, values, values, values, strict=True))
                    tools.place_group(int(token), points)
            elif line.startswith(b"GX_STUDIO_EFFECT_POINT "):
                _, token, *placement = line.split()
                if self.live_world.active_regions() is self.live_world.effects:
                    self.live_world.effects.place_point(int(token), *map(float, placement))
            elif line.startswith(b"GX_STUDIO_ASSET_CANCEL "):
                _, kind, token = line.split()
                tools = self.live_world.active_regions()
                if tools in (self.live_world.effects, *self.live_world.object_tools) and (
                        tools.kind, tools.token) == (int(kind), int(token)):
                    tools.cancel_placement()
            elif line.startswith(b"GX_STUDIO_OBJECT_EDGE "):
                _, kind, token = line.split()
                tools = self.live_world.active_regions()
                if tools in self.live_world.object_tools and tools.kind == int(kind):
                    tools.placement_edge(int(token))
            elif line.startswith(b"GX_STUDIO_EFFECT_ERROR "):
                _, token, error = line.split(maxsplit=2)
                self.live_world.effects.preview_error(int(token), error.decode("utf-8", errors="replace"))
            elif line.startswith(b"GX_STUDIO_REGION "):
                self.live_world.select_region(int(line.split()[1]))
            elif line == b"GX_STUDIO_UNDO":
                self.world_history(-1)
            elif line == b"GX_STUDIO_REDO":
                self.world_history(1)
            elif line == b"GX_STUDIO_FINISH":
                QTimer.singleShot(0, self.finish_world_preview)
            elif line.startswith(b"GX_STUDIO_TERRAIN ") and self.mode == "world_layout":
                _, x, z = line.split()
                self.world_layout.pick(int(x), int(z))
            elif b"reload WLD: " in line:
                self.statusBar().showMessage(line.decode("utf-8", errors="replace"))

    def world_preview_finished(self, code, _status):
        self.read_world_preview()
        report = self.preview_output.decode("utf-8", errors="replace").strip()
        active = self.preview_temp is not None
        self.stop_world_preview()
        if active and code != 0:
            self.statusBar().showMessage(report.splitlines()[-1] if report else f"Live 3D View exited with code {code}.")
            self.settings.remove("asset/worldPreviewExecutable")

    def world_preview_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.stop_world_preview()
            self.statusBar().showMessage(self.preview_process.errorString())
            self.settings.remove("asset/worldPreviewExecutable")

    def stop_world_preview(self):
        self.live_world.terrain.end()
        self.live_world.lightmaps.end()
        self.preview_timer.stop()
        self.preview_write_timer.stop()
        self.preview_write_pending = False
        if self.preview_write is not None:
            try:
                self.preview_write.result()
            except OSError:
                pass
            self.preview_write = None
        draft, self.preview_temp = self.preview_temp, None
        if self.preview_process.state() != QProcess.ProcessState.NotRunning:
            self.preview_process.terminate()
            if not self.preview_process.waitForFinished(500):
                self.preview_process.kill()
                self.preview_process.waitForFinished(500)
        self.live_world.detach()
        if self.pages.currentWidget() is self.live_world:
            self.pages.setCurrentWidget(self.world_layout)
        if draft is not None:
            draft.cleanup()
        self.preview_button.setText("Open Live 3D View")

    def export_world_geometry(self):
        if self.mode != "world_layout" or self.studio.task is not None:
            return
        data, server_data = self.studio.client_data, self.studio.server_data
        if data is None:
            QMessageBox.warning(self, "Server Geometry", "Select a workspace with loose GX client data.")
            return
        key = "asset/mapBuildExecutable"
        builder = geometry_builder(self.studio.server_folder, self.settings.value(key, "", type=str))
        if builder is None:
            filename, _ = QFileDialog.getOpenFileName(self, "Select gx_mapbuild or server/tools/mapbuild/generate.py")
            if not filename:
                return
            builder = Path(filename).resolve()
            self.settings.setValue(key, str(builder))
        directory = QFileDialog.getExistingDirectory(self, "Select a destination for the server geometry export")
        if not directory:
            return
        self.live_world.commit_edit()
        layout = self.world_layout.data
        source = self.source
        try:
            map_id = geometry_map_id(source)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            destination = (Path(directory) / f"GX-geometry-{map_id}-{stamp}").resolve()
            if destination.exists():
                raise ValueError(f"The export destination already exists: {destination}")
        except ValueError as error:
            QMessageBox.warning(self, "Server Geometry", str(error))
            return

        def write():
            inputs = geometry_inputs(source, layout, server_data)
            return export_geometry(builder, data, destination, inputs, layout.kind == b"DUN", server_data)

        def exported(path):
            self.statusBar().showMessage(f"Server geometry exported · {path}")
            QMessageBox.information(self, "Server Geometry",
                                    f"Exported map {map_id} to:\n{path}\n\n"
                                    "Install the matching WLD and SVMAP draft first. "
                                    "With GX Server stopped, merge the exported files into data/geometry. "
                                    "Preserve the other maps and catalog entries.")

        message = f"Building server geometry for map {map_id}…"
        self.studio.run_task(message, write, exported)
        self.statusBar().showMessage(message)

    def save_world_layout(self, *, finish=False, close_after=False):
        if not self.save_layout.isEnabled() and not (finish and self.world_has_draft()):
            return
        source, view = self.source, self.world_layout
        data, original, new_file, draft = view.data, view.original, view.new_file, view.draft
        backups = self.studio.backup_folder()
        destination = f"Client .wld · {source}"
        if data.server_edit is not None:
            destination += f"\nServer .svmap · {data.server_edit[0]}"
        box = QMessageBox(QMessageBox.Icon.Question, "Finish World Layout" if finish else "Install World Layout",
                          f"Install the draft?\n\n{destination}", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setInformativeText(f"Verified backups and the draft history will be saved under:\n{backups}")
        if data.server_edit is not None:
            box.setInformativeText(box.informativeText() + "\nRestart GX Server to load the updated SVMAP.")
        install = box.addButton("Install", QMessageBox.ButtonRole.AcceptRole)
        install.setEnabled(view.changed())
        keep = discard = None
        if finish:
            keep = box.addButton("Keep Draft", QMessageBox.ButtonRole.ActionRole)
            discard = box.addButton("Discard Draft", QMessageBox.ButtonRole.DestructiveRole)
            box.setInformativeText(box.informativeText() + "\nDiscard Draft removes the draft and its undo history.")
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        choice = box.clickedButton()
        if keep is not None and choice == keep:
            self.stop_world_preview()
            if close_after:
                self.clear()
                self.close()
            return
        if discard is not None and choice == discard:
            if self.discard_world_draft():
                self.close()
            return
        if choice != install:
            return

        def write():
            return install_world_draft(source, original, data, new_file, backups, draft)

        def saved(result):
            catalog, backup = result
            view.mark_saved(catalog)
            try:
                view.draft = WorldDraft(self.studio.studio_dir / "world-drafts", source, catalog, False)
            except (OSError, SQLiteError) as error:
                view.error(error)
                self.clear()
                return
            if finish or data.terrain_masks or data.server_edit is not None:
                self.stop_world_preview()
            if close_after:
                self.close()
            else:
                self.statusBar().showMessage(f"Installed · Backup {backup}")

        self.studio.run_task("Installing world layout…", write, saved)

    def save_server_map(self):
        if not self.save_map.isEnabled():
            return
        source, data, original = self.source, self.server_map.data, self.server_map.original
        backups = self.studio.backup_folder()
        if QMessageBox.question(
            self, "Save Server Map", f"Save edits to {source}?\n\nBackup folder\n{backups}",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Save:
            return

        def write():
            raw = data.encode()
            ServerMap.read(raw, source.name)
            return save_model_table(source, original, raw, backups, format_name="SVMap", read=Path.read_bytes)

        def saved(result):
            catalog, backup = result
            self.server_map.mark_saved(catalog)
            self.update_map_status()
            self.statusBar().showMessage(f"Saved · Backup {backup}")

        self.studio.run_task("Saving server map…", write, saved)

    def save_safe_zones(self):
        if not self.save_zones.isEnabled():
            return
        view = self.server_map
        path, original, zones, map_id = view.safe_path, view.safe_config, view.zones, view.map_id
        if QMessageBox.question(
            self, "Save Safe Zones", f"Save zones for map {map_id} to {path}?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Save:
            return
        backups = self.studio.backup_folder()

        def saved(result):
            config, backup = result
            view.safe_config = config
            view.zones = config.for_map(map_id)
            self.update_map_status()
            self.statusBar().showMessage(f"Saved SafeZones.INI · Backup {backup}")

        self.studio.run_task("Saving safe zones…", lambda: original.save(path, map_id, zones, backups), saved)

    def select_variant(self, index):
        if not 0 <= index < len(self.variants):
            return
        _, selected = self.variants[index]
        if self.mode == "model":
            self.component_choices = effect_components(selected)
            with QSignalBlocker(self.components):
                self.components.clear()
                self.components.addItems([label for label, _ in self.component_choices])
            self.components.setVisible(bool(self.component_choices))
            self.show_model_scene(selected)
        elif self.mode == "textures":
            try:
                image = read_image(Path(selected)) if selected else None
                self.statusBar().showMessage(image.description if image else "Referenced texture is unavailable.")
            except (OSError, ValueError, DecompressionBombError) as error:
                image = None
                self.statusBar().showMessage(str(error))
            self.images.set_image(image)

    def select_component(self, index):
        if 0 <= index < len(self.component_choices):
            self.show_model_scene(self.component_choices[index][1])

    def show_model_scene(self, scene):
        ext = self.source.suffix.casefold()
        kind = {".3do": "weapon", ".pc": "cape", ".dg": "dungeon", ".wtr": "water",
                ".smod": "world", ".vani": "world", ".mani": "world"}.get(ext, "armor")
        parents = {part.casefold() for part in self.source.parts}
        if ext == ".3dc" and parents & {"monster", "npc", "vehicle"}:
            kind = "mount" if "vehicle" in parents else "npc"
        self.model.show_scene(scene, kind)
        with QSignalBlocker(self.animation):
            self.animation.setChecked(True)
            self.animation.setText("Pause")
        self.animation.setVisible(scene.animated)
        self.statusBar().showMessage(scene.information)

    def toggle_animation(self, playing):
        self.animation.setText("Pause" if playing else "Play")
        self.model.set_playing(playing)

    def set_zoom(self, *_):
        zoom = self.zoom.currentData()
        if self.mode == "model":
            self.model.zoom = zoom or 1
            self.model.queue()
        else:
            self.images.set_zoom(zoom)

    def clear(self):
        self.stop_world_preview()
        self.preview_button.hide()
        self.save_layout.setVisible(False)
        self.export_geometry.setVisible(False)
        self.world_undo.setEnabled(False)
        self.world_redo.setEnabled(False)
        self.source, self.mode, self.variants = None, "", ()
        self.component_choices = ()
        self.components.hide()
        self.animation.hide()
        self.model.stop()
        self.model.choice = self.model.renderer = None
        self.model.pane.clear()
        self.images.set_image(None)
        self.server_map.clear()
        self.world_layout.clear()
        self.save_map.setVisible(False)
        self.save_zones.setVisible(False)
        if self.audio is not None:
            self.audio.clear()
        if self.font_id >= 0:
            QFontDatabase.removeApplicationFont(self.font_id)
            self.font_sample.setFont(QFont())
            self.font_id = -1
        self.statusBar().clearMessage()

    def closeEvent(self, event):
        if self.mode == "world_layout" and self.preview_temp is not None and self.studio.task is None:
            self.live_world.commit_edit()
            if self.world_has_draft():
                event.ignore()
                self.save_world_layout(finish=True, close_after=True)
                return
        if self.mode in ("server_map", "world_layout") and (self.studio.task is not None or not self.confirm_discard()):
            event.ignore()
            return
        if not self.isMaximized():
            self.settings.setValue("windows/assetSize", self.size())
        self.clear()
        super().closeEvent(event)
