"""Live placement tools for native WLD object groups."""

from functools import lru_cache
from math import isfinite
from struct import Struct

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QSpinBox, QTabWidget, QWidget

from .appmessage import appmessage
from .asset_models import open_model
from .equipment_models import ModelAssets
from .equipment_preview import AnimatedPreview
from .wld import I32
from .wld_ladders import NOTE as LADDER_NOTE, with_ladders
from .wld_portals import ServerLayoutPair, matching_svmap
from .world_assets import read_mani
from .wld_effects import EffectTools, PLACEMENT_SHORTCUTS, UPRIGHT, rotate_effect_basis
from .wld_regions import RegionTools, file_choices

PLACEMENT = Struct("<i9f")
MANI_PLACEMENT = Struct("<ii9f")
GROUPS = ((11, "Shape", "Shapes", 3), (12, "Building", "Buildings", 10),
          (13, "Tree", "Trees", 4), (14, "Grass", "Grass", 2),
          (15, "VANI 1", "VANI A", 3), (16, "VANI 2", "VANI B", 3), (17, "MANI", "MANI", 8),
          (18, "Dungeons", "Dungeons", 8), (20, "Object (ladders)", "Objects", 3))
MAX_GROUP = 128


def ensure_asset(layout, group, name):
    assets = layout.sections[f"{group} assets"]
    index = next((i for i in range(assets.count)
                  if layout.record(assets, i)[0].casefold() == name.casefold()), assets.count)
    if index == assets.count:
        layout = layout.add_record(assets)
        layout = layout.change(layout.sections[assets.name], index, 0, name)
    return layout, index


def add_objects(layout, group, name, points, yaws=None, animation=None):
    if group == "MANI":
        layout, model = ensure_asset(layout, "Buildings", name)
        layout, clip = ensure_asset(layout, group, animation)
        codec, refs = MANI_PLACEMENT, (model, clip)
    else:
        layout, model = ensure_asset(layout, group, name)
        codec, refs = PLACEMENT, (model,)
    instances = layout.sections[f"{group} instances"]
    if yaws is None:
        yaws = (0,)*len(points)
    payload = b"".join(codec.pack(*refs, *point, *rotate_effect_basis(UPRIGHT, 0, yaw))
                       for point, yaw in zip(points, yaws, strict=True))
    return layout.patch(instances.start, instances.end,
                        I32.pack(instances.count+len(points)) + layout.raw[instances.offset:instances.end] + payload)


class ObjectRenderer:
    def __init__(self, workspace):
        self.workspace = workspace
        self.model = lru_cache(maxsize=4)(self.model)

    def model(self, path):
        if isinstance(path, tuple):
            path, clip = path
            read_mani(clip.read_bytes())
        doc = open_model(path, self.workspace)
        return doc.renderer, doc.variants[0][1]

    def render_effects(self, path, kind, width, height, turn, elapsed):
        renderer, scene = self.model(path)
        return renderer.render_effects(scene, kind, width, height, turn, scene.animated, 0, 1, elapsed)


class ObjectPreview(AnimatedPreview):
    kind = "building"
    ready = Signal(bool)

    def __init__(self, parent):
        super().__init__(204, 106, parent)
        self.effect_status.setMaximumWidth(204)
        self.valid = False
        self.pane.setToolTip(appmessage("drag_to_rotate_the_model_preview"))

    def select(self, path):
        if self.choice == path:
            return
        self.choice = path
        self.model_revision += 1
        self.valid = False
        self.turn = 0
        self.queue()
        self.pane.display(appmessage("wld_objects_loading_model") if path else appmessage("wld_objects_no_matching_model"))

    def render_size(self):
        return 176, 92

    def effect_options(self):
        return ()

    def rendered(self, generation, results):
        current = (self.job is not None and self.job.generation == generation
                   and self.job_revision == self.model_revision and generation == self.generation)
        super().rendered(generation, results)
        if current:
            result = results[0][0] if isinstance(results[0], tuple) else results[0]
            valid = isinstance(result, bytes)
            if valid != self.valid:
                self.valid = valid
                self.ready.emit(valid)


class ObjectTools(QWidget):
    selection_changed = Signal()
    navigate = Signal(float, float, float)

    def __init__(self, document, spec):
        super().__init__()
        self.document = document
        self.kind, self.module_name, self.group, radius = spec
        self.is_mani = self.kind == 17
        self.is_dungeon = self.kind == 18
        self.folder = {15: "VAni", 16: "VAni", 17: "Mani", 20: "Object"}.get(self.kind, self.module_name)
        self.catalog_folder = "world/dungeon" if self.is_dungeon else f"Entity/{self.folder}"
        self.suffix = {15: ".vani", 16: ".vani", 17: ".mani", 18: ".dg"}.get(self.kind, ".smod")
        self.codec = MANI_PLACEMENT if self.is_mani else PLACEMENT
        self.assets = self.displayed = self.list_key = None
        self.names = None
        self.action = None
        self.token = 0
        self.is_ladders = self.kind == 20
        self.pair, self.problem = None, ""
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(False)
        outer = QFormLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addRow(self.tabs)
        catalog = self.page("Catalog")
        placed = self.page(appmessage("on_map"))
        self.area = QComboBox()
        RegionTools.limit_combo(self.area)
        self.area.currentIndexChanged.connect(self.selection)
        placed.addRow(self.area)
        self.move = QPushButton(appmessage("move"), clicked=lambda: self.start("move"))
        self.go = QPushButton(appmessage("go_to"), clicked=self.go_to)
        self.remove = QPushButton(appmessage("delete"), clicked=self.delete)
        placed.addRow(EffectTools.row(self.move, self.go, self.remove))
        self.height = RegionTools.number()
        self.height.editingFinished.connect(self.apply_height)
        placed.addRow(appmessage("position_y"), self.height)
        self.axis = QComboBox()
        self.axis.addItems((appmessage("yaw"), appmessage("pitch"), appmessage("roll")))
        self.angle = RegionTools.number()
        self.angle.setRange(1, 180)
        self.angle.setDecimals(1)
        self.angle.setValue(15)
        placed.addRow(appmessage("rotate"), EffectTools.row(self.axis, self.angle))
        self.left = QPushButton(appmessage("rotate_2"), clicked=lambda: self.rotate(-1))
        self.right = QPushButton(appmessage("rotate_3"), clicked=lambda: self.rotate(1))
        placed.addRow(EffectTools.row(self.left, self.right))
        self.search = QLineEdit(placeholderText=appmessage("search_0_models", f'{self.folder.lower()}'))
        self.search.textChanged.connect(self.filter_catalog)
        catalog.addRow(self.search)
        self.catalog = QComboBox()
        RegionTools.limit_combo(self.catalog)
        self.catalog.currentIndexChanged.connect(self.selection)
        catalog.addRow(self.catalog)
        self.building = QComboBox()
        RegionTools.limit_combo(self.building)
        self.building.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.building.currentIndexChanged.connect(self.selection)
        if self.is_mani:
            catalog.addRow(appmessage("building"), self.building)
        self.preview = ObjectPreview(self)
        self.preview.ready.connect(self.selection)
        catalog.addRow(self.preview)
        self.quantity = QSpinBox()
        self.quantity.setRange(1, MAX_GROUP)
        self.quantity.setValue(3)
        self.radius = RegionTools.number()
        self.radius.setDecimals(1)
        self.radius.setRange(.5, 100)
        self.radius.setValue(radius)
        if not self.is_dungeon:
            catalog.addRow(appmessage("count_radius"), EffectTools.row(self.quantity, self.radius))
        self.stagger = QCheckBox(appmessage("vary_group_yaw"))
        if not self.is_dungeon:
            catalog.addRow(self.stagger)
        self.add = QPushButton(appmessage("place_one"), clicked=lambda: self.start("add"))
        self.many = QPushButton(appmessage("place_group"), clicked=lambda: self.start("group"))
        if self.is_dungeon:
            catalog.addRow(self.add)
        else:
            catalog.addRow(EffectTools.row(self.add, self.many))
        self.cancel = QPushButton(appmessage("cancel"), clicked=self.cancel_placement)
        outer.addRow(self.cancel)
        self.cancel.hide()
        self.hint = QLabel(wordWrap=True)
        self.hint.setMaximumWidth(216)
        outer.addRow(self.hint)
        keys = QLabel(PLACEMENT_SHORTCUTS, wordWrap=True)
        keys.setMaximumWidth(216)
        outer.insertRow(0, keys)
        if self.is_ladders:
            # Ladders live in two files; say so where they are edited.
            self.linked_note = QLabel(LADDER_NOTE, wordWrap=True)
            self.linked_note.setMaximumWidth(216)
            outer.insertRow(0, self.linked_note)

    def page(self, title):
        widget = QWidget()
        self.tabs.addTab(widget, title)
        form = QFormLayout(widget)
        form.setContentsMargins(3, 4, 3, 4)
        return form

    def load(self, workspace, source=None, server_data=None):
        self.pair, self.problem = None, ""
        if self.is_ladders:
            self.problem = appmessage("wld_portal_view_matching_server_svmap_missing")
            try:
                edit = self.document.data.server_edit if self.document.data is not None else None
                path = edit[0] if edit is not None else (matching_svmap(source, server_data) if source else None)
                if path is not None:
                    self.pair, self.problem = ServerLayoutPair(path), ""
            except (OSError, ValueError) as error:
                self.problem = str(error)
            if self.problem:
                self.hint.setText(appmessage("0_ladders_cannot_be_edited_without_it", f'{self.problem}'))
        self.assets = ModelAssets(workspace) if workspace is not None else None
        self.names = self.displayed = self.list_key = None
        self.action = None
        self.preview.select(None)
        self.preview.renderer = ObjectRenderer(workspace) if workspace is not None else None
        self.preview.set_paused(False)
        with QSignalBlocker(self.search), QSignalBlocker(self.area), QSignalBlocker(self.catalog):
            self.search.clear()
            self.area.clear()
            self.catalog.clear()
        if self.is_mani:
            with QSignalBlocker(self.building):
                self.building.clear()
                if self.assets is not None:
                    self.building.addItems(sorted(file_choices(self.assets, "Entity/Building", {".smod"}), key=str.casefold))

    def refresh(self):
        data = self.document.data
        if data is None or data is self.displayed:
            return
        self.cancel_placement()
        self.displayed = data
        assets, instances = data.sections[f"{self.group} assets"], data.sections[f"{self.group} instances"]
        labels = tuple(data.record(assets, i)[0] for i in range(assets.count))
        buildings = data.sections["Buildings assets"]
        building_names = tuple(data.record(buildings, i)[0] for i in range(buildings.count)) if self.is_mani else ()
        rows = tuple(values[:2] if self.is_mani else values[:1]
                     for values in self.codec.iter_unpack(memoryview(data.raw)[instances.offset:instances.end]))
        key = (labels, rows, building_names)
        if key != self.list_key:
            self.list_key = key
            index = self.area.currentIndex()
            with QSignalBlocker(self.area):
                self.area.clear()
                self.area.addItems([f"{i} · {self.entry_name(refs)}" for i, refs in enumerate(rows)])
                if rows:
                    self.area.setCurrentIndex(max(0, min(index, len(rows)-1)))
        if self.names is None:
            self.names = (sorted(file_choices(self.assets, self.catalog_folder, {self.suffix}), key=str.casefold)
                          if self.assets is not None else [])
            self.filter_catalog()
        else:
            self.selection()

    def entry_name(self, refs):
        catalog, _, buildings = self.list_key
        if self.is_mani:
            return f"{self.asset_name(buildings, refs[0])} · {self.asset_name(catalog, refs[1])}"
        return self.asset_name(catalog, refs[0])

    @staticmethod
    def asset_name(names, index):
        return names[index] if 0 <= index < len(names) else f"#{index}"

    def filter_catalog(self):
        previous = self.catalog.currentData()
        query = self.search.text().strip().casefold()
        with QSignalBlocker(self.catalog):
            self.catalog.clear()
            for name in self.names or ():
                if query in name.casefold():
                    self.catalog.addItem(name, name)
            if (match := self.catalog.findData(previous)) >= 0:
                self.catalog.setCurrentIndex(match)
        self.selection()

    def selection(self):
        name = self.catalog.currentData()
        path = self.assets.resolve(f"{self.catalog_folder}/{name}") if name else None
        if self.is_mani and path is not None:
            model = self.assets.resolve(f"Entity/Building/{self.building.currentText()}")
            path = (model, path) if model is not None else None
        self.preview.select(path)
        active = self.action is not None
        selected = self.area.currentIndex() >= 0 and not active
        for widget in (self.move, self.go, self.remove, self.left, self.right, self.height, self.axis, self.angle):
            widget.setEnabled(selected)
        for widget in (self.area, self.search, self.catalog, self.quantity, self.radius, self.stagger, self.building):
            widget.setEnabled(not active)
        self.height.setValue(self.record()[2] if self.area.currentIndex() >= 0 else 0)
        self.shown_height = self.height.value()
        self.cancel.setVisible(active)
        self.add.setEnabled(self.preview.valid and not active)
        self.many.setEnabled(self.preview.valid and not active)
        self.selection_changed.emit()

    def select(self, index):
        if self.action is None and 0 <= index < self.area.count():
            self.area.setCurrentIndex(index)
            self.tabs.setCurrentIndex(1)

    def pick(self, index):
        self.select(index)
        if self.action is None and 0 <= index < self.area.count():
            self.start("move")

    def record(self):
        data = self.document.data
        record = data.record(data.sections[f"{self.group} instances"], self.area.currentIndex())
        return (record[0], *record[2:]) if self.is_mani else record

    def start(self, action):
        if self.is_ladders and self.pair is None:
            self.document.error(ValueError(appmessage("0_ladders_cannot_be_edited_without_it", f"{self.problem or 'No server .svmap.'}")))
            return
        self.token += 1
        self.action = action
        self.preview.set_paused(True)
        self.hint.setText(appmessage("click_a_surface_to_move") if action == "move" else appmessage("click_to_place_the_previewed_positions"))
        self.selection()

    def cancel_placement(self):
        if self.action is not None:
            self.action = None
            self.preview.set_paused(False)
            self.hint.clear()
            self.selection()

    def preview_settings(self):
        if self.action is None:
            return ()
        animation = ""
        if self.action == "move":
            values = self.record()
            names, rows, buildings = self.list_key
            refs = rows[self.area.currentIndex()]
            if self.is_mani:
                animation = self.asset_name(names, refs[1])
                names = buildings
            name = self.asset_name(names, refs[0])
            basis = values[4:]
        elif self.is_mani:
            name, animation, basis = self.building.currentText(), self.catalog.currentData(), UPRIGHT
        else:
            name, basis = self.catalog.currentData(), UPRIGHT
        count = self.quantity.value() if self.action == "group" else 1
        token = name.encode("utf-8").hex() if name else "-"
        settings = (5, self.token, 0, 0, 0, 1, 1, 1, self.radius.value(), count, *basis, token,
                    int(self.stagger.isChecked()))
        return (*settings, animation.encode("utf-8").hex() if animation else "-") if self.is_mani else settings

    def placement_edge(self, token):
        if self.action == "group" and token == self.token:
            self.hint.setText(appmessage("aim_where_the_whole_group_fits_on_the_surface"))

    def place_group(self, token, placements):
        if self.action is None or token != self.token:
            return
        count = self.quantity.value() if self.action == "group" else 1
        if len(placements) != count or not all(isfinite(v) for position in placements for v in position):
            return
        moving = self.action == "move"
        name = self.catalog.currentData()
        self.cancel_placement()
        try:
            if moving:
                values = self.record()
                x, y, z, yaw = placements[0]
                basis = rotate_effect_basis(values[4:], 0, yaw) if yaw else values[4:]
                self.write((values[0], x, y, z, *basis))
            else:
                animation = name if self.is_mani else None
                model = self.building.currentText() if self.is_mani else name
                self.document.modify(self.with_server(
                    add_objects(self.document.data, self.group, model, tuple(row[:3] for row in placements),
                                tuple(row[3] for row in placements), animation)))
        except (ValueError, OverflowError) as error:
            self.document.error(error)

    def with_server(self, layout):
        """Ladder edits also rewrite the server .svmap ladder list."""
        if not self.is_ladders:
            return layout
        if self.pair is None or self.assets is None:
            raise ValueError(appmessage("0_ladders_cannot_be_edited_without_it", f"{self.problem or 'Open the client data first.'}"))
        return with_ladders(layout, self.pair, self.assets.read)

    def write(self, values):
        data = self.document.data
        offset = data.record_offset(data.sections[f"{self.group} instances"], self.area.currentIndex())
        try:
            if self.is_mani:
                clip = self.list_key[1][self.area.currentIndex()][1]
                values = (values[0], clip, *values[1:])
            self.document.modify(self.with_server(data.patch(offset, offset+self.codec.size, self.codec.pack(*values))))
        except (ValueError, OverflowError) as error:
            self.document.error(error)

    def apply_height(self):
        if self.height.isEnabled() and self.height.value() != self.shown_height:
            values = self.record()
            self.write((values[0], values[1], self.height.value(), *values[3:]))

    def rotate(self, direction):
        values = self.record()
        try:
            basis = rotate_effect_basis(values[4:], self.axis.currentIndex(), self.angle.value()*direction)
            self.write((*values[:4], *basis))
        except ValueError as error:
            self.document.error(error)

    def go_to(self):
        self.navigate.emit(*self.record()[1:4])

    def delete(self):
        if QMessageBox.question(self, appmessage("delete_object"), appmessage("delete_the_selected_object_from_this_map")) == QMessageBox.StandardButton.Yes:
            data = self.document.data
            try:
                self.document.modify(self.with_server(
                    data.remove_record(data.sections[f"{self.group} instances"], self.area.currentIndex())))
            except (ValueError, OSError) as error:
                self.document.error(error)
