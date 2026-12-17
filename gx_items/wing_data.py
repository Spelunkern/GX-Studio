"""Wing placement, kept in code like the GX client does.

The original data/ExcelXml/WingPosition.xml never changes, so GX embeds it:
(family, job, sex) -> (bone, rotX, rotY, rotZ in degrees, up/down, front/back,
left/right). Family is 0 Human, 1 Elf, 2 Vile, 3 DeathEater.
"""
import math

import numpy as np

PLACEMENTS = {
    (0, 0, 0): (4, 170, 0, 90, 0.05, -0.18, 0),
    (0, 0, 1): (4, 170, 0, 90, 0.05, -0.11, 0),
    (0, 1, 0): (4, 170, 0, 90, 0.05, -0.18, 0),
    (0, 1, 1): (4, 170, 0, 90, 0.05, -0.11, 0),
    (0, 2, 0): (4, 0, 0, 90, 0, 0, 0),
    (0, 2, 1): (4, 0, 0, 90, 0, 0, 0),
    (0, 3, 0): (4, 0, 0, 90, 0, 0, 0),
    (0, 3, 1): (4, 0, 0, 90, 0, 0, 0),
    (0, 4, 0): (4, 0, 0, 90, 0, 0, 0),
    (0, 4, 1): (4, 0, 0, 90, 0, 0, 0),
    (0, 5, 0): (4, 168, 0, 90, 0.05, -0.14, 0),
    (0, 5, 1): (4, 168, 0, 90, 0.04, -0.11, 0),
    (1, 0, 0): (4, 0, 0, 90, 0, 0, 0),
    (1, 0, 1): (4, 0, 0, 90, 0, 0, 0),
    (1, 1, 0): (4, 0, 0, 90, 0, 0, 0),
    (1, 1, 1): (4, 0, 0, 90, 0, 0, 0),
    (1, 2, 0): (4, 180, 0, 90, -0.04, -0.12, 0),
    (1, 2, 1): (4, 175, 0, 90, 0.03, -0.12, 0),
    (1, 3, 0): (4, 180, 0, 90, -0.04, -0.12, 0),
    (1, 3, 1): (4, 175, 0, 90, 0.03, -0.12, 0),
    (1, 4, 0): (4, 183, 0, 90, 0.01, -0.13, 0),
    (1, 4, 1): (4, 175, 0, 90, 0.02, -0.1, 0),
    (1, 5, 0): (4, 0, 0, 90, 0, 0, 0),
    (1, 5, 1): (4, 0, 0, 90, 0, 0, 0),
    (2, 0, 0): (4, 0, 0, 90, 0, 0, 0),
    (2, 0, 1): (4, 0, 0, 90, 0, 0, 0),
    (2, 1, 0): (4, 0, 0, 90, 0, 0, 0),
    (2, 1, 1): (4, 0, 0, 90, 0, 0, 0),
    (2, 2, 0): (4, 180, 0, 90, 0.04, -0.12, 0),
    (2, 2, 1): (4, 173, 0, 90, 0.05, -0.11, 0),
    (2, 3, 0): (4, 0, 0, 90, 0, 0, 0),
    (2, 3, 1): (4, 0, 0, 90, 0, 0, 0),
    (2, 4, 0): (4, 178, 0, 90, 0.06, -0.11, 0),
    (2, 4, 1): (4, 175, 0, 90, 0.04, -0.11, 0),
    (2, 5, 0): (4, 178, 0, 90, 0.06, -0.11, 0),
    (2, 5, 1): (4, 175, 0, 90, 0.04, -0.11, 0),
    (3, 0, 0): (4, 192, 0, 90, 0.1, -0.19, 0),
    (3, 0, 1): (4, 165, 0, 90, 0.04, -0.17, 0),
    (3, 1, 0): (4, 192, 0, 90, 0.1, -0.19, 0),
    (3, 1, 1): (4, 165, 0, 90, 0.04, -0.17, 0),
    (3, 2, 0): (4, 0, 0, 90, 0, 0, 0),
    (3, 2, 1): (4, 0, 0, 90, 0, 0, 0),
    (3, 3, 0): (4, 185, 0, 90, 0.15, -0.14, 0),
    (3, 3, 1): (4, 170, 0, 90, 0, -0.19, 0),
    (3, 4, 0): (4, 0, 0, 90, 0, 0, 0),
    (3, 4, 1): (4, 0, 0, 90, 0, 0, 0),
    (3, 5, 0): (4, 0, 0, 90, 0, 0, 0),
    (3, 5, 1): (4, 0, 0, 90, 0, 0, 0),
}
FAMILIES = {"Human": 0, "Elf": 1, "Vile": 2, "DeathEater": 3}


def wing_matrix(bone_pose: np.ndarray, family: int, job: int, sex: int, pivot=(0.0, 0.0, 0.0)):
    """Wing matrix in the client's row-vector order: offsets, RotX, RotY, RotZ, bone pose."""
    row = PLACEMENTS.get((family, job, sex))
    if row is None or row[0] >= len(bone_pose):
        return None
    bone, rx, ry, rz, up, back, side = row

    def rotation(axis, degrees):
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        m = np.eye(4, dtype=np.float32)
        a, b = {0: (1, 2), 1: (2, 0), 2: (0, 1)}[axis]
        m[a, a] = m[b, b] = c
        m[a, b], m[b, a] = s, -s
        return m

    offset = np.eye(4, dtype=np.float32)
    offset[3, :3] = (side, up, back)
    full = offset @ rotation(0, rx) @ rotation(1, ry) @ rotation(2, rz) @ bone_pose[bone]
    # The wing's frontal face must look back: turn it half a turn in place around
    # the character's vertical axis through the centre of its mesh.
    centre = np.array((*pivot, 1), dtype=np.float32) @ full
    px, pz = centre[0], centre[2]
    around = np.eye(4, dtype=np.float32)
    around[3, 0], around[3, 2] = -px, -pz
    around = around @ rotation(1, 180)
    around[3, 0] += px
    around[3, 2] += pz
    return full @ around
