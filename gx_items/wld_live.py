"""Environment controls and the native GX live viewport."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QSignalBlocker, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap, QWindow
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from .appmessage import appmessage
from .equipment_models import ModelAssets, basename, dds_name
from .image_assets import read_image
from .world_assets import read_wtr
from .wld_effects import EffectTools
from .wld_lightmaps import LightmapTools
from .wld_objects import GROUPS, ObjectTools
from .wld_actors import ActorTools
from .wld_respawns import RespawnTools
from .wld_portal_view import PortalTools
from .wld_regions import RegionTools
from .wld_terrain_view import TerrainTools

IMAGE_TYPES = {".png", ".dds", ".tga", ".bmp"}


class ModuleSelector(QComboBox):
    """Keep movement keys and the mouse wheel from switching modules."""

    def wheelEvent(self, event):
        event.ignore()

    def keyPressEvent(self, event):
        if self.view().isVisible():
            super().keyPressEvent(event)
        else:
            event.ignore()


class ModuleStack(QStackedWidget):
    def fit_current_page(self, index):
        for i in range(self.count()):
            policy = QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored
            self.widget(i).setSizePolicy(policy, policy)
        self.updateGeometry()

    def sizeHint(self):
        widget = self.currentWidget()
        return widget.sizeHint() if widget is not None else QSize()

    def minimumSizeHint(self):
        widget = self.currentWidget()
        return widget.minimumSizeHint() if widget is not None else QSize()


class FogDistance(QWidget):
    preview = Signal()
    commit = Signal()

    def __init__(self, *, rgb=False):
        super().__init__()
        self.value = QDoubleSpinBox()
        self.value.setDecimals(0 if rgb else 2)
        self.value.setRange(0, 255 if rgb else 100000)
        self.value.setKeyboardTracking(False)
        self.value.setFixedWidth(55 if rgb else 76)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 255 if rgb else 2000)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.slider)
        row.addWidget(self.value)
        self.slider.valueChanged.connect(self.dragged)
        self.slider.sliderReleased.connect(self.commit)
        self.value.valueChanged.connect(self.typed)

    def set_value(self, value):
        with QSignalBlocker(self.value), QSignalBlocker(self.slider):
            self.value.setValue(value)
            if value > self.slider.maximum():
                self.slider.setMaximum(int(value) + 500)
            self.slider.setValue(round(value))

    def dragged(self, value):
        with QSignalBlocker(self.value):
            self.value.setValue(value)
        self.preview.emit()
        if not self.slider.isSliderDown():
            self.commit.emit()

    def typed(self, value):
        self.set_value(value)
        self.preview.emit()
        self.commit.emit()


class LiveWorldView(QWidget):
    edited = Signal()
    view_changed = Signal()
    tools_changed = Signal()
    navigate = Signal(float, float, float)
    finish = Signal()
    undo = Signal()
    redo = Signal()

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.foreign = self.container = None
        self.edit_base = None
        self.assets = {}
        self.selected = QColor()
        panel = QWidget()
        panel.setFixedWidth(252)
        sidebar = QVBoxLayout(panel)
        self.module = ModuleSelector()
        self.module.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        modules_by_id = (
            "sky_clouds_fog", "water", "sounds_music", "labels", "terrain", "portals", "monsters", "npc",
            "respawns", "effects", "shape", "building", "tree", "grass", "vani_1", "vani_2", "mani",
            "dungeons", "object_ladders", "lightmaps",
        )
        for module_id in modules_by_id:
            self.module.addItem(appmessage(module_id), module_id)
        self.module.setAccessibleName(appmessage("editing_module"))
        sidebar.addWidget(self.module)
        modules = ModuleStack()
        modules.currentChanged.connect(modules.fit_current_page)
        sky = QWidget()
        form = QFormLayout(sky)
        form.setContentsMargins(0, 0, 0, 0)
        self.choices = [QComboBox() for _ in range(3)]
        for column, (label, combo) in enumerate(zip(("Sky", "Cloud A", "Cloud B"), self.choices)):
            combo.setIconSize(QSize(60, 32))
            combo.setMaximumWidth(162)
            combo.activated.connect(lambda _, index=column: self.choose_sky(index))
            form.addRow(label, combo)
        self.color = QPushButton(checkable=True)
        self.rgb_panel = QWidget()
        rgb = QFormLayout(self.rgb_panel)
        rgb.setContentsMargins(0, 0, 0, 0)
        self.rgb = [FogDistance(rgb=True) for _ in range(3)]
        for channel, control in zip("RGB", self.rgb):
            rgb.addRow(channel, control)
            control.preview.connect(self.preview_rgb)
            control.commit.connect(self.commit_edit)
        self.rgb_panel.hide()
        self.color.toggled.connect(self.rgb_panel.setVisible)
        self.near, self.far = FogDistance(), FogDistance()
        for control in (self.near, self.far):
            control.preview.connect(self.preview_fog)
            control.commit.connect(self.commit_edit)
        form.addRow(appmessage("fog_rgb"), self.color)
        form.addRow(self.rgb_panel)
        form.addRow(appmessage("fog_min"), self.near)
        form.addRow(appmessage("fog_max"), self.far)
        modules.addWidget(sky)
        water = QWidget()
        water_form = QFormLayout(water)
        water_form.setContentsMargins(0, 0, 0, 0)
        self.water = QComboBox()
        self.water.setIconSize(QSize(60, 32))
        self.water.activated.connect(self.choose_water)
        water_form.addRow(appmessage("water"), self.water)
        modules.addWidget(water)
        self.sound_regions = RegionTools(document)
        self.label_regions = RegionTools(document, labels=True)
        for tools in (self.sound_regions, self.label_regions):
            modules.addWidget(tools)
            tools.selection_changed.connect(self.tools_changed)
            tools.navigate.connect(self.navigate)
        self.terrain = TerrainTools(document)
        modules.addWidget(self.terrain)
        self.portals = PortalTools(document)
        self.monsters, self.npcs = ActorTools(document), ActorTools(document, npc=True)
        self.respawns = RespawnTools(document)
        self.actor_tools = (self.monsters, self.npcs, self.respawns)
        self.effects = EffectTools(document)
        self.object_tools = tuple(ObjectTools(document, specification) for specification in GROUPS)
        self.placement_tools = (self.portals, *self.actor_tools, self.effects, *self.object_tools)
        for tools in self.placement_tools:
            modules.addWidget(tools)
            tools.selection_changed.connect(self.tools_changed)
            tools.navigate.connect(self.navigate)
        self.lightmaps = LightmapTools(document)
        modules.addWidget(self.lightmaps)
        self.lightmaps.preview_changed.connect(self.edited)
        self.lightmaps.brush_changed.connect(self.tools_changed)
        modules.fit_current_page(0)
        self.terrain.preview.connect(self.edited)
        self.terrain.brush_changed.connect(self.tools_changed)
        self.module.currentIndexChanged.connect(lambda _: self.terrain.end())
        self.module.currentIndexChanged.connect(self.lightmaps.end)
        self.module.currentIndexChanged.connect(self.terrain.stop_footstep)
        self.module.currentIndexChanged.connect(modules.setCurrentIndex)
        self.module.currentIndexChanged.connect(self.cancel_inactive_placement)
        self.module.currentIndexChanged.connect(self.update_water_reflections)
        self.module.currentIndexChanged.connect(lambda _: self.refresh())
        self.module.currentIndexChanged.connect(lambda _: self.tools_changed.emit())
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(modules)
        sidebar.addWidget(scroll, 1)
        general = QFormLayout()
        self.distance, self.glow, self.brightness, self.reflections = (QComboBox() for _ in range(4))
        self.water_reflections = 1
        self.reflections.addItems((appmessage("off"), appmessage("on")))
        self.reflections.setCurrentIndex(self.water_reflections)
        self.reflections.currentIndexChanged.connect(self.remember_water_reflections)
        self.distance.addItems((appmessage("low"), appmessage("medium"), appmessage("high")))
        self.glow.addItems(("0", "1", "2"))
        self.brightness.addItems(("0", "1", "2", "3", "4"))
        for label, combo in zip(("View range", "Glow", "Brightness"), (self.distance, self.glow, self.brightness)):
            combo.setCurrentIndex(2)
            combo.currentIndexChanged.connect(lambda _: self.view_changed.emit())
            general.addRow(label, combo)
        general.addRow(appmessage("water_reflections"), self.reflections)
        self.reflections_label = general.labelForField(self.reflections)
        self.sound_on = QCheckBox(checked=True)
        self.music_on = QCheckBox(checked=True)
        for title, check in (("Map sounds", self.sound_on), ("Map music", self.music_on)):
            check.toggled.connect(lambda _: self.tools_changed.emit())
            general.addRow(title, check)
        sidebar.addLayout(general)
        actions = QHBoxLayout()
        actions.addWidget(QPushButton(appmessage("undo"), clicked=self.undo))
        actions.addWidget(QPushButton(appmessage("redo"), clicked=self.redo))
        sidebar.addLayout(actions)
        sidebar.addWidget(QPushButton(appmessage("finish_editing"), clicked=self.finish))
        self.message = QLabel(appmessage("opening_gx_viewport"))
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        viewport_host = QWidget()
        viewport_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.viewport = QVBoxLayout(viewport_host)
        self.viewport.setContentsMargins(0, 0, 0, 0)
        self.viewport.addWidget(self.message, 1)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(panel)
        row.addWidget(viewport_host, 1)

    def load(self, workspace, source, server_data=None, mob_context=None):
        self.assets = {}
        field = self.document.data is not None and self.document.data.kind == b"FLD"
        for index in (1, 4, self.module.findData("dungeons"), self.module.findData("lightmaps")):
            self.module.view().setRowHidden(index, not field)
            self.module.model().item(index).setEnabled(field)
            if not field and self.module.currentIndex() == index:
                self.module.setCurrentIndex(0)
        self.reflections.setVisible(field)
        self.reflections_label.setVisible(field)
        if workspace is not None:
            directory = ModelAssets(workspace).directory_names(workspace).get("sky")
            if directory is not None and directory.is_dir():
                for file in sorted(directory.iterdir(), key=lambda path: (path.suffix.casefold() != ".png", path.name.casefold())):
                    if file.is_file() and file.suffix.casefold() in IMAGE_TYPES:
                        self.assets.setdefault(file.stem.casefold(), file)
        icons = {}
        for key, file in self.assets.items():
            try:
                icon = read_image(file).pixmap().scaled(
                    60, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
                )
                icons[key] = QIcon(icon)
            except (OSError, ValueError):
                continue
        for combo in self.choices:
            combo.clear()
            combo.addItem(appmessage("none"), "")
            for key, file in sorted(self.assets.items()):
                combo.addItem(icons.get(key, QIcon()), file.name, file.name)
        self.load_water(workspace)
        self.terrain.load(workspace, source)
        self.lightmaps.load(workspace, source)
        self.portals.load(source, server_data)
        self.effects.load(workspace)
        for tools in self.object_tools:
            tools.load(workspace, source, server_data)
        for tools in self.actor_tools:
            tools.load(source, server_data, mob_context)
        for tools in (self.sound_regions, self.label_regions):
            tools.load(workspace, source)
        self.refresh()

    def load_water(self, workspace):
        self.water.clear()
        self.water.addItem(appmessage("none"), "")
        if workspace is None:
            return
        assets = ModelAssets(workspace)
        entity = assets.directory_names(workspace).get("entity")
        if entity is None:
            return
        directory = assets.directory_names(entity).get("water")
        if directory is None:
            return
        for file in sorted(assets.directory_names(directory).values()):
            if not file.is_file() or file.suffix.casefold() != ".wtr":
                continue
            try:
                _, tint, _, frames = read_wtr(file.read_bytes())
            except (OSError, ValueError):
                continue
            thumbnail = QPixmap(60, 32)
            thumbnail.fill(QColor.fromRgb(tint & 0xffffff))
            if frames and (frame := assets.resolve(f"Entity/Water/{dds_name(frames[0])}")) is not None:
                try:
                    thumbnail = read_image(frame).pixmap().scaled(
                        thumbnail.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
                    )
                except (OSError, ValueError):
                    pass
            self.water.addItem(QIcon(thumbnail), file.name, file.name)

    def remember_water_reflections(self, index):
        self.water_reflections = index
        self.view_changed.emit()

    def update_water_reflections(self, module):
        with QSignalBlocker(self.reflections):
            self.reflections.setCurrentIndex(0 if module == 1 else self.water_reflections)
            self.reflections.setEnabled(module != 1)
        self.view_changed.emit()

    def view_settings(self):
        return tuple(item.currentIndex() for item in (self.distance, self.glow, self.brightness, self.reflections))

    def cancel_inactive_placement(self):
        active = self.active_regions()
        for tools in self.placement_tools:
            if tools is not active:
                tools.cancel_placement()

    def active_regions(self):
        module = self.module.currentIndex()
        if 10 <= module < 10 + len(self.object_tools):
            return self.object_tools[module-10]
        return {2: self.sound_regions, 3: self.label_regions, 5: self.portals, 6: self.monsters, 7: self.npcs, 8: self.respawns, 9: self.effects}.get(module)

    def active_brush(self):
        module = self.module.currentData()
        return self.lightmaps if module == "lightmaps" else self.terrain if module == "terrain" else None

    def tools_settings(self):
        tools = self.active_regions()
        brush = self.active_brush() if self.document.data is not None and self.document.data.kind == b"FLD" else None
        placement = tools.preview_settings() if tools in self.placement_tools else ()
        index = tools.area.currentIndex() if tools else -1
        if tools is self.portals and self.portals.adding:
            index = -1
        return (int(self.sound_on.isChecked()), int(self.music_on.isChecked()),
                19 if brush is self.lightmaps else 5 if brush else tools.kind if tools else 0,
                index, brush.radius.value() if brush else self.terrain.radius.value(), *placement)

    def set_listener(self, x, y, z):
        self.sound_regions.set_listener(x, y, z)

    def select_region(self, index):
        tools = self.active_regions()
        if tools in (self.effects, *self.object_tools):
            tools.pick(index)
        elif tools is not None:
            tools.select(index)

    def refresh(self):
        data = self.document.data
        if data is None or self.edit_base is not None:
            return
        regions = self.active_regions()
        if regions is not None:
            regions.refresh()
        if self.module.currentIndex() == 4:
            self.terrain.refresh()
        if self.module.currentData() == "lightmaps":
            self.lightmaps.refresh()
        section = data.sections.get("Sky")
        names = data.record(section, 0) if section else ("", "", "")
        sky_editable = section is not None or data.kind == b"DUN" and data.footer == len(data.raw)
        for combo, name in zip(self.choices, names):
            combo.setEnabled(sky_editable)
            match = combo.findData(name)
            if match < 0:
                file = self.assets.get(Path(name).stem.casefold())
                if file is not None:
                    match = combo.findData(file.name)
                else:
                    combo.addItem(name, name)
                    match = combo.count() - 1
            combo.setCurrentIndex(match)
        red, green, blue, near, far = data.record(data.sections["Fog"], 0)
        self.selected = QColor(*(round(min(255, max(0, channel))) for channel in (red, green, blue)))
        self.swatch()
        for control, value in zip(self.rgb, (self.selected.red(), self.selected.green(), self.selected.blue())):
            control.set_value(value)
        self.water.setEnabled(data.kind == b"FLD")
        layout = data.record(data.sections["Layout"], 0)[0] if data.kind == b"FLD" else ""
        name = basename(layout)
        match = next((index for index in range(self.water.count())
                      if self.water.itemData(index).casefold() == name.casefold()), -1)
        if match < 0 and name.casefold().endswith(".wtr"):
            self.water.addItem(name, name)
            match = self.water.count() - 1
        self.water.setCurrentIndex(max(0, match))
        self.near.set_value(near)
        self.far.set_value(far)

    def swatch(self):
        self.color.setText(f"{self.selected.red()}, {self.selected.green()}, {self.selected.blue()}")
        self.color.setStyleSheet(f"background-color: {self.selected.name()}; color: "
                                 f"{'black' if self.selected.lightness() > 142 else 'white'}")

    def choose_sky(self, column):
        current = self.document.data
        value = self.choices[column].currentData()
        try:
            if "Sky" not in current.sections:
                if not value:
                    return
                data = current.add_sky()
            else:
                data = current
            self.document.modify(data.change(data.sections["Sky"], 0, column, value))
        except ValueError as error:
            self.document.error(error)
            self.refresh()

    def choose_water(self, _):
        selection = self.water.currentData()
        self.commit_edit()
        data = self.document.data
        if data.kind == b"FLD":
            section = data.sections["Layout"]
            old = data.record(section, 0)[0]
            if selection or old.casefold().endswith(".wtr"):
                self.document.modify(data.change(section, 0, 0, selection))

    def preview_rgb(self):
        self.selected = QColor(*(int(control.value.value()) for control in self.rgb))
        self.swatch()
        self.preview_fog(color_only=True)

    def preview_fog(self, *, color_only=False):
        data = self.document.data
        start, end = self.near.value.value(), self.far.value.value()
        if not color_only and end <= start:
            return
        if self.edit_base is None:
            self.edit_base = data
        edits = enumerate((self.selected.red(), self.selected.green(), self.selected.blue())) if color_only else ((3, start), (4, end))
        for column, value in edits:
            data = data.change(data.sections["Fog"], 0, column, value)
        self.document.data = data
        self.edited.emit()

    def commit_edit(self):
        self.terrain.end()
        self.lightmaps.end()
        if self.edit_base is not None:
            changed = self.document.data
            self.document.data, self.edit_base = self.edit_base, None
            self.document.modify(changed)
        self.refresh()

    def cancel_edit(self):
        self.terrain.cancel()
        self.lightmaps.cancel()
        if self.edit_base is not None:
            self.document.data, self.edit_base = self.edit_base, None
            self.edited.emit()
        self.refresh()

    def native_parent(self):
        self.container = QWidget()
        self.container.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.message.hide()
        self.viewport.addWidget(self.container, 1)
        self.container.show()
        return int(self.container.winId())

    def embed(self, window_id):
        if self.container is not None:
            return
        self.foreign = QWindow.fromWinId(window_id)
        if self.foreign is None:
            return
        self.container = QWidget.createWindowContainer(self.foreign)
        self.container.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.container.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.container.setToolTip(appmessage("wasd_to_fly_q_e_to_move_vertically_home"))
        self.message.hide()
        self.viewport.addWidget(self.container, 1)
        self.container.setFocus(Qt.FocusReason.OtherFocusReason)

    def detach(self):
        self.terrain.stop_footstep()
        if self.container is not None:
            self.container.hide()
            self.container.deleteLater()
            self.container = self.foreign = None
        self.message.show()
