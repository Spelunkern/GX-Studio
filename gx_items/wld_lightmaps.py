"""Edit the native per-sector field lightmap without touching the installed map."""

from io import BytesIO
from math import ceil, floor, hypot
from struct import unpack_from

import numpy as np
from PIL import Image, ImageEnhance
from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QColorDialog, QComboBox, QFileDialog, QFormLayout, QLabel, QPushButton, QWidget

from .appmessage import appmessage
from .wld import WorldLayout
from .wld_terrain import MaskSource, encode_mask, falloff
from .wld_terrain_view import TerrainTools


class LightmapStroke:
    def __init__(self, source, data, color, radius, opacity):
        self.source, self.data = source, data
        self.color = np.asarray(color, dtype=np.float32)
        self.radius, self.opacity = radius, opacity
        self.previous = None
        self.tiles = {}

    def paint(self, x, z, elapsed):
        radius = self.radius
        start_x, start_z = self.previous or (x, z)
        distance = hypot(x-start_x, z-start_z)
        if distance > radius*8:
            start_x, start_z, distance = x, z, 0
        steps = max(1, ceil(distance/max(.5, radius*.25)))
        points = [(start_x+(x-start_x)*n/steps, start_z+(z-start_z)*n/steps)
                  for n in range(1, steps+1)]
        self.previous = x, z
        count = 2 if self.data.size >= 1536 else 1
        extent = self.data.size/count
        updated = {}
        for sz in range(count):
            for sx in range(count):
                ox, oz = sx*extent, sz*extent
                dabs = [(px, pz) for px, pz in points if ox-radius < px < ox+extent+radius
                        and oz-radius < pz < oz+extent+radius]
                if not dabs:
                    continue
                name, digest, pixels, mips, values = self.tile(sx, sz)
                height, width = pixels.shape[:2]
                changed = False
                for px, pz in dabs:
                    x0 = max(0, floor((px-radius-ox)*width/extent))
                    x1 = min(width, ceil((px+radius-ox)*width/extent))
                    z0 = max(0, floor((pz-radius-oz)*height/extent))
                    z1 = min(height, ceil((pz+radius-oz)*height/extent))
                    xx = ox+(np.arange(x0, x1)+.5)*extent/width
                    zz = oz+(np.arange(z0, z1)+.5)*extent/height
                    weights = falloff(np.hypot(zz[:, None]-pz, xx[None, :]-px), radius, .25)
                    wet = 1 - (1 - self.opacity*weights)**(elapsed/(.1*steps))
                    patch = values[z0:z1, x0:x1]
                    patch += (self.color-patch)*wet[:, :, None]
                    rounded = np.rint(patch).astype(np.uint8)
                    rgb = pixels[z0:z1, x0:x1, :3]
                    if not np.array_equal(rounded, rgb):
                        rgb[:] = rounded
                        changed = True
                if changed:
                    updated[name] = (digest, encode_mask(pixels, mips))
        return updated

    def tile(self, sx, sz):
        if (sx, sz) not in self.tiles:
            name = f"{self.source.source.stem}_{sz}{sx}_L.dds"
            name, digest, raw = self.source.read_field_file(self.data, name)
            pixels, mips = self.source.decode(raw, 256, base=True)
            self.tiles[sx, sz] = (name, digest, pixels, mips, pixels[:, :, :3].astype(np.float32))
        return self.tiles[sx, sz]


class LightmapTools(QWidget):
    preview_changed = Signal()
    brush_changed = Signal()

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.source = None
        self.data = self.image = self.stroke = None
        self.color = QColor(96, 96, 96)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.color_button = QPushButton(clicked=self.choose_color)
        form.addRow(appmessage("brush_rgb"), self.color_button)
        self.update_swatch()
        self.radius = TerrainTools.number(2, 256, 32, 0)
        self.opacity = TerrainTools.number(.01, 1, .65, 2)
        self.radius.valueChanged.connect(lambda _: self.brush_changed.emit())
        form.addRow(appmessage("radius"), self.radius)
        form.addRow(appmessage("opacity"), self.opacity)
        self.sector = QComboBox()
        self.sector.currentIndexChanged.connect(self.show_sector)
        form.addRow(appmessage("sector"), self.sector)
        self.preview = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedHeight(108)
        form.addRow(self.preview)
        self.brightness = TerrainTools.number(0, 3, 1, 2)
        self.contrast = TerrainTools.number(0, 3, 1, 2)
        for label, control in (("Brightness", self.brightness), ("Contrast", self.contrast)):
            control.setSingleStep(.05)
            control.setKeyboardTracking(False)
            control.valueChanged.connect(self.draw_preview)
            form.addRow(label, control)
        self.apply = QPushButton(appmessage("apply_adjustment"), clicked=self.apply_adjustment)
        self.import_image = QPushButton(appmessage("import_lightmap"), clicked=self.import_lightmap)
        form.addRow(self.apply)
        form.addRow(self.import_image)
        self.status = QLabel(wordWrap=True)
        self.status.setMaximumWidth(215)
        form.addRow(self.status)

    def update_swatch(self):
        text = f"{self.color.red()}, {self.color.green()}, {self.color.blue()}"
        self.color_button.setText(text)
        ink = "black" if self.color.lightness() > 142 else "white"
        self.color_button.setStyleSheet(f"background-color: {self.color.name()}; color: {ink};")

    def choose_color(self):
        dialog = QColorDialog(self.color, self)
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
        dialog.colorSelected.connect(self.set_color)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.show()

    def set_color(self, color):
        self.color = color
        self.update_swatch()

    def start(self):
        data = self.document.data
        if data is not None and data.kind == b"FLD" and self.stroke is None:
            self.stroke = LightmapStroke(self.source, data, self.color.getRgb()[:3],
                                         self.radius.value(), self.opacity.value())

    def dab(self, x, z, elapsed=.1):
        if self.stroke is None:
            return
        try:
            updates = self.stroke.paint(x, z, elapsed)
        except (OSError, ValueError) as error:
            self.cancel()
            self.document.error(error)
            return
        if updates:
            data = self.document.data
            self.document.data = WorldLayout(data.raw, data.terrain_masks | updates, data.server_edit)
            self.preview_changed.emit()

    def end(self):
        if self.stroke is not None:
            data = self.document.data
            self.document.data, self.stroke = self.stroke.data, None
            if not self.document.modify(data):
                self.preview_changed.emit()

    def cancel(self):
        if self.stroke is not None:
            self.document.data, self.stroke = self.stroke.data, None
            self.preview_changed.emit()

    def load(self, workspace, source):
        self.stroke = None
        self.source = MaskSource(source, workspace)
        self.data = self.image = None

    def refresh(self):
        data = self.document.data
        if self.stroke is not None or data is self.data or data is None or data.kind != b"FLD":
            return
        previous = self.sector.currentIndex()
        self.data = data
        side = 2 if data.size >= 1536 else 1
        with QSignalBlocker(self.sector):
            self.sector.clear()
            for z in range(side):
                for x in range(side):
                    self.sector.addItem(f"{z}{x}", f"{self.source.source.stem}_{z}{x}_L.dds")
            self.sector.setCurrentIndex(max(0, min(previous, self.sector.count()-1)))
        self.show_sector()

    def show_sector(self):
        self.image, self.thumb, self.mips = None, None, 1
        self.name, self.digest = self.sector.currentData(), None
        self.status.clear()
        for control in (self.brightness, self.contrast):
            with QSignalBlocker(control):
                control.setValue(1)
        try:
            self.name, self.digest, raw = self.source.read_field_file(self.data, self.name)
            if raw:
                with Image.open(BytesIO(raw)) as image:
                    self.image = image.convert("RGB")
                self.thumb = self.image.copy()
                self.thumb.thumbnail((194, 104), Image.Resampling.BILINEAR)
                if raw.startswith(b"DDS ") and len(raw) >= 32:
                    self.mips = max(1, unpack_from("<I", raw, 28)[0])
        except (OSError, ValueError) as error:
            self.status.setText(str(error))
        self.draw_preview()

    def adjusted(self):
        bright = ImageEnhance.Brightness(self.image).enhance(self.brightness.value())
        return ImageEnhance.Contrast(bright).enhance(self.contrast.value())

    def draw_preview(self):
        if self.image is None:
            self.preview.setText(appmessage("no_lightmap"))
        else:
            thumb = ImageEnhance.Brightness(self.thumb).enhance(self.brightness.value())
            thumb = ImageEnhance.Contrast(thumb).enhance(self.contrast.value())
            pixels = thumb.tobytes()
            image = QImage(pixels, thumb.width, thumb.height, thumb.width*3, QImage.Format.Format_RGB888)
            self.preview.setPixmap(QPixmap.fromImage(image))
        for control in (self.brightness, self.contrast):
            control.setEnabled(self.image is not None)
        self.apply.setEnabled(self.image is not None and (self.brightness.value(), self.contrast.value()) != (1, 1))

    def import_lightmap(self):
        name, _ = QFileDialog.getOpenFileName(self, appmessage("import_field_lightmap"), "", "Images (*.dds *.png *.tga *.bmp *.jpg *.jpeg)")
        if not name:
            return
        try:
            with Image.open(name) as image:
                self.write(image)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            self.document.error(error)

    def apply_adjustment(self):
        try:
            self.write(self.adjusted())
        except (OSError, ValueError) as error:
            self.document.error(error)

    def write(self, image):
        if image.width*image.height > 3_000_000:
            raise ValueError(appmessage("lightmaps_are_limited_to_three_million_pixels"))
        mips = self.mips if self.image is not None else max(image.size).bit_length()
        raw = encode_mask(np.asarray(image.convert("RGBA")), mips)
        if len(raw) > 16 << 20:
            raise ValueError(appmessage("the_lightmap_exceeds_the_16_mib_draft_limit"))
        data = self.document.data
        files = data.terrain_masks | {self.name: (self.digest, raw)}
        self.document.modify(WorldLayout(data.raw, files, data.server_edit))
