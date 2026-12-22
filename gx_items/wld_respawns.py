"""Point-centered editing of native SVMAP rebirth boxes."""

from dataclasses import replace
from math import isfinite
from struct import Struct

from PySide6.QtWidgets import QDialog, QPushButton

from .appmessage import appmessage
from .svmap import SpawnArea
from .svmap_edit import MapRecordDialog
from .wld_actors import ActorTools

MARKER_HALF = 1


def center(box):
    return (box[0]+box[3])/2, box[1], (box[2]+box[5])/2


def marker(point):
    return (*(value-MARKER_HALF for value in point), *(value+MARKER_HALF for value in point))


class RespawnTools(ActorTools):
    def __init__(self, document):
        super().__init__(document)
        self.kind = 9
        self.edit.setText(appmessage("xyz"))
        self.add.setToolTip(appmessage("pick_a_new_respawn_on_the_map"))
        self.add_manual = QPushButton(appmessage("new_xyz"), clicked=lambda: self.update("add"))
        self.layout().addRow(self.add_manual)

    def selection(self):
        super().selection()
        self.add_manual.setEnabled(self.server is not None and not self.placing)

    def entries(self):
        return [(group_index, box_index, box) for group_index, group in enumerate(self.server.spawns)
                for box_index, box in enumerate(group.boxes)] if self.server is not None else ()

    def entry_label(self, index, entry):
        return f"Respawn {index} · Faction {self.server.spawns[entry[0]].faction}"

    def go_to(self):
        self.navigate.emit(*center(self.entries()[self.area.currentIndex()][2]))

    def preview_settings(self):
        return (2, self.token, -1, 0, -1, 1, 2, 1) if self.placing else ()

    def preview_data(self):
        return {"areas": [{"index": i, "box": marker(center(box))}
                          for i, (_, _, box) in enumerate(self.entries()) if all(isfinite(v) for v in box)]}

    def update(self, operation, drawn=None):
        index = self.area.currentIndex()
        groups = list(self.server.spawns)
        if operation != "add":
            gi, bi, box = self.entries()[index]
            group = groups[gi]
        if operation == "remove":
            boxes = group.boxes[:bi] + group.boxes[bi+1:]
            if boxes:
                groups[gi] = replace(group, boxes=boxes)
            else:
                groups.pop(gi)
        else:
            if operation == "add":
                point = drawn if drawn is not None else (0, 0, 0)
                dialog = MapRecordDialog(appmessage("wld_respawns_new_respawn"), ("X", "Y", "Z", "Faction"), Struct("<3fi"),
                                         (*point, 0), self)
            elif drawn is None:
                dialog = MapRecordDialog(appmessage("wld_respawns_respawn_center"), ("X", "Y", "Z"), Struct("<3f"), center(box), self)
            if operation == "add" or drawn is None:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return
                point = dialog.values[:3]
            else:
                point = drawn
            if operation == "add":
                faction = dialog.values[3]
                if faction not in (0, 1, 2, 3):
                    self.document.error(appmessage("use_0_or_3_for_both_factions_1_for"))
                    return
                groups.append(SpawnArea(faction, 0, ((*point, *point),)))
            else:
                shift = tuple(new-old for new, old in zip(point, center(box)))
                moved = tuple(value+delta for value, delta in zip(box, shift*2))
                if not all(isfinite(v) and abs(v) <= 3.402823466e38 for v in moved):
                    self.document.error(appmessage("respawn_box_exceeds_the_coordinate_range"))
                    return
                groups[gi] = replace(group, boxes=group.boxes[:bi] + (moved,) + group.boxes[bi+1:])
        self.commit_server(replace(self.server, spawns=tuple(groups)), operation, index)
