"""Share the server map record editor with the live actor modules."""

from dataclasses import replace
from math import atan2, dist, floor, isfinite
from struct import pack

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QWidget

from .appmessage import appmessage
from .svmap_edit import edit_map_record
from .wld import I32, WorldLayout
from .wld_portals import ServerLayoutPair, matching_svmap
from .wld_regions import RegionTools


def sync_npc(layout, old, new):
    section = layout.sections["NPC placements"]
    count = I32.unpack_from(layout.raw, layout.npc_start)[0]
    matches = []
    if old is not None and old.patrol:
        for index in range(section.count):
            kind, identifier, x, y, z, _ = layout.record(section, index)
            if (kind, identifier) == (old.kind, old.identifier) and dist((x, y, z), old.patrol[0][:3]) < 2:
                matches.append(index)
    if len(matches) > 1:
        raise ValueError(appmessage("several_wld_npc_placements_match_this_svmap_entry_resolve"))
    start = end = layout.npc_end
    if matches:
        index = matches[0]
        start = section.offsets[index]
        end = section.offsets[index+1] if index+1 < section.count else layout.npc_end
        count -= 1 + I32.unpack_from(layout.raw, start+24)[0]
    entry = b""
    if new is not None:
        entry = pack("<ii4fi", new.kind, new.identifier, *new.patrol[0], len(new.patrol)-1)
        entry += b"".join(pack("<3f", *point[:3]) for point in new.patrol[1:])
        count += len(new.patrol)
    return layout.patch(layout.npc_start, end, I32.pack(count)
                        + layout.raw[layout.npc_start+4:start] + entry)


def patrol_from_points(points, initial_orientation):
    headings = [atan2(end[0]-start[0], end[2]-start[2]) for start, end in zip(points, points[1:])]
    headings.append(headings[-1] if headings else initial_orientation)
    return tuple((*point, heading) for point, heading in zip(points, headings))


class ActorTools(QWidget):
    selection_changed = Signal()
    navigate = Signal(float, float, float)

    def __init__(self, document, *, npc=False):
        super().__init__()
        self.document = document
        self.kind = 8 if npc else 7
        self.title = "NPC" if npc else "Monster Areas"
        self.attribute = "npcs" if npc else "monsters"
        self.pair = self.server = self.displayed = None
        self.mob_context = None
        self.token = 0
        self.placing = False
        self.corner = None
        self.route = None
        self.preview_revision = 0
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.help = QLabel(wordWrap=True)
        self.help.setMaximumWidth(216)
        form.addRow(self.help)
        self.area = QComboBox()
        RegionTools.limit_combo(self.area)
        self.area.currentIndexChanged.connect(self.selection)
        form.addRow(self.area)
        row = QHBoxLayout()
        self.add = QPushButton(appmessage("place"), clicked=lambda: self.place())
        self.edit = QPushButton(appmessage("edit_3"), clicked=lambda: self.update("edit"))
        self.delete = QPushButton(appmessage("delete"), clicked=self.remove)
        for button in (self.add, self.edit, self.delete):
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            row.addWidget(button, 1)
        form.addRow(row)
        self.goto = QPushButton(appmessage("go_to"), clicked=self.go_to)
        self.reposition = QPushButton(appmessage("reposition"), clicked=lambda: self.place("edit"))
        actions = QHBoxLayout()
        actions.addWidget(self.reposition)
        actions.addWidget(self.goto)
        form.addRow(actions)
        if npc:
            self.patrol = QPushButton(appmessage("draw_patrol"), clicked=self.start_patrol)
            form.addRow(self.patrol)
            self.route_actions = QWidget()
            route = QHBoxLayout(self.route_actions)
            route.setContentsMargins(0, 0, 0, 0)
            self.remove_point = QPushButton(appmessage("undo_point"), clicked=self.undo_patrol_point)
            self.apply_route = QPushButton(appmessage("apply_patrol"), clicked=self.save_patrol)
            route.addWidget(self.remove_point)
            route.addWidget(self.apply_route)
            form.addRow(self.route_actions)
            self.route_actions.hide()

    def load(self, source, server_data, mob_context):
        self.pair = self.displayed = None
        self.placing = False
        self.route = None
        self.mob_context = mob_context
        self.problem = "Matching server .svmap missing."
        try:
            edit = self.document.data.server_edit
            path = edit[0] if edit is not None else matching_svmap(source, server_data)
            if path is not None:
                self.pair = ServerLayoutPair(path)
        except (OSError, ValueError) as error:
            self.problem = str(error)

    def refresh(self):
        data = self.document.data
        if data is None or data is self.displayed:
            return
        self.displayed = data
        self.placing = False
        if self.route is not None:
            self.preview_revision += 1
            self.route = None
        self.server = None
        message = self.problem
        if self.pair is not None:
            try:
                self.server = self.pair.server(data)
                message = {7: "WLD terrain · SVMAP spawn areas", 8: "NPC placements · WLD + SVMAP",
                           9: "Server respawns · SVMAP"}[self.kind]
            except ValueError as error:
                message = str(error)
        self.help.setText(message)
        self.help.setToolTip(str(self.pair.path) if self.server is not None else message)
        previous = self.area.currentIndex()
        with QSignalBlocker(self.area):
            self.area.clear()
            for index, entry in enumerate(self.entries()):
                self.area.addItem(self.entry_label(index, entry))
            if self.area.count():
                self.area.setCurrentIndex(max(0, min(previous, self.area.count()-1)))
        self.selection()

    def entry_label(self, index, entry):
        return f"NPC {entry.kind}/{entry.identifier} · #{index}" if self.kind == 8 else f"Area {index}"

    def entries(self):
        return getattr(self.server, self.attribute) if self.server is not None else ()

    def selection(self):
        selected = self.area.currentIndex() >= 0
        self.area.setEnabled(not self.placing)
        for button in (self.edit, self.delete, self.goto, self.reposition):
            button.setEnabled(selected and not self.placing)
        self.add.setEnabled(self.server is not None)
        self.add.setText(appmessage("cancel") if self.placing else appmessage("pick_spawn") if self.kind == 9 else appmessage("place"))
        if self.kind == 8:
            self.patrol.setEnabled(selected and not self.placing and bool(self.entries()[self.area.currentIndex()].patrol))
            self.route_actions.setVisible(self.route is not None)
            self.remove_point.setEnabled(self.route is not None and len(self.route) > 1)
        self.selection_changed.emit()

    def select(self, index):
        if not self.placing and 0 <= index < self.area.count():
            self.area.setCurrentIndex(index)

    def place(self, operation="add"):
        if self.placing:
            self.cancel_placement()
            return
        self.token += 1
        self.placement_operation = operation
        self.placing = True
        self.corner = None
        self.idle_message = self.help.text()
        self.help.setText(appmessage("click_the_first_corner") if self.kind == 7 else appmessage("click_the_spawn_point"))
        self.selection()

    def cancel_placement(self):
        if self.placing:
            self.placing = False
            if self.route is not None:
                self.route = None
                self.preview_revision += 1
            self.help.setText(self.idle_message)
            self.selection()

    def preview_settings(self):
        if not self.placing:
            return ()
        if self.route is not None:
            return (4, self.token, -1, 0, -1, 1, 2, 1)
        if self.corner is not None:
            return (3, self.token, *self.corner, *(axis+2 for axis in self.corner))
        return (2, self.token, -1, 0, -1, 1, 2, 1)

    def place_point(self, token, x, y, z):
        if not self.placing or token != self.token:
            return
        point = (x, y, z)
        if self.route is not None:
            if dist(point, self.route[-1]) >= .01:
                self.route.append(point)
                self.route_changed()
            return
        if self.kind == 7 and self.corner is None:
            self.corner = point
            self.help.setText(appmessage("click_the_opposite_corner"))
            self.selection_changed.emit()
            return
        self.cancel_placement()
        if self.kind == 7:
            low = tuple(min(a, b) for a, b in zip(point, self.corner))
            high = tuple(max(a, b) for a, b in zip(point, self.corner))
            point = (*low, high[0], max(low[1]+2, high[1]), high[2])
        self.update(self.placement_operation, point)

    def start_patrol(self):
        entry = self.entries()[self.area.currentIndex()]
        self.place("edit")
        self.route = [entry.patrol[0][:3]]
        self.route_changed()

    def route_changed(self):
        self.preview_revision += 1
        self.help.setText(appmessage("0_points_click_to_extend", f'{len(self.route)}'))
        self.selection()

    def undo_patrol_point(self):
        if self.route is not None and len(self.route) > 1:
            self.route.pop()
            self.route_changed()

    def save_patrol(self):
        index = self.area.currentIndex()
        entries = list(self.server.npcs)
        original = entries[index]
        entries[index] = replace(original, patrol=patrol_from_points(self.route, original.patrol[0][3]))
        self.cancel_placement()
        self.commit_server(replace(self.server, npcs=tuple(entries)), "edit", index)

    def go_to(self):
        entry = self.entries()[self.area.currentIndex()]
        if self.kind == 8:
            if entry.patrol:
                self.navigate.emit(*entry.patrol[0][:3])
        else:
            self.navigate.emit(*((a+b)/2 for a, b in zip(entry.bounds[:3], entry.bounds[3:])))

    def remove(self):
        if QMessageBox.question(self, appmessage("delete_placement"), appmessage("delete_the_selected_placement")) == QMessageBox.StandardButton.Yes:
            self.update("remove")

    def update(self, operation, drawn=None):
        index = self.area.currentIndex()
        if self.kind == 7 and operation != "remove" and callable(self.mob_context):
            self.mob_context = self.mob_context()
        edited = edit_map_record(self.server, self.title, index, operation, self, drawn=drawn,
                                 mob_context=self.mob_context if self.kind == 7 else None)
        self.commit_server(edited, operation, index)

    def commit_server(self, edited, operation, index):
        if edited == self.server:
            return
        layout = self.document.data
        try:
            if self.kind == 8:
                old = self.server.npcs[index] if operation != "add" else None
                new = edited.npcs[-1 if operation == "add" else index] if operation != "remove" else None
                layout = sync_npc(layout, old, new)
            raw = edited.encode()
            data = WorldLayout(layout.raw, layout.terrain_masks, (self.pair.path, self.pair.digest, raw))
        except (OSError, ValueError, OverflowError) as error:
            self.document.error(error)
            return
        if self.document.modify(data) and operation == "add":
            self.select(self.area.count()-1)

    def preview_data(self):
        if self.kind == 8:
            index = self.area.currentIndex()
            route = self.route if self.route is not None else (
                [point[:3] for point in self.entries()[index].patrol] if index >= 0 else [])
            return {"actors": [{"index": i, "type": e.kind, "id": e.identifier, "pos": e.patrol[0]}
                               for i, e in enumerate(self.entries()) if e.patrol and 0 <= e.kind <= 255
                               and 0 <= e.identifier <= 65535 and all(isfinite(v) for v in e.patrol[0])],
                    "drawing": self.route is not None,
                    "route": route if all(isfinite(v) for point in route for v in point) else []}
        areas, actors = [], []
        for index, area in enumerate(self.entries()):
            if not all(isfinite(v) for v in area.bounds):
                continue
            areas.append({"index": index, "box": area.bounds})
            x0, y0, z0, x1, y1, z1 = area.bounds
            # The server cycles through 64 spawn slots and searches forward
            # for a walkable one. Identical overlapping previews need one model.
            points = [(x0+(x1-x0)*(x+.5)/8, (y0+y1)*.5, z0+(z1-z0)*(z+.5)/8)
                      for z in range(8) for x in range(8)]
            walkable = [i for i, (x, _, z) in enumerate(points)
                        if not self.server.mask or not self.server.blocked(floor(x), floor(z))]
            positions = [points[next((slot for slot in walkable if slot >= i), walkable[0])]
                         for i in range(64)] if walkable else points
            cursor = 0
            seen = set()
            for identifier, count in area.spawns:
                if identifier > 65535:
                    continue
                for offset in range(min(count, 64)):
                    position = positions[(cursor+offset) % 64]
                    if (identifier, position) not in seen:
                        seen.add((identifier, position))
                        actors.append({"index": index, "id": identifier, "pos": (*position, 0)})
                cursor += count
        return {"areas": areas, "actors": actors}
