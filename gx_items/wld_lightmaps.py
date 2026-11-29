"""Edit the native per-sector field lightmap without touching the installed map."""

from io import BytesIO
from struct import unpack_from

import numpy as np
from PIL import Image, ImageEnhance
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QComboBox, QFileDialog, QFormLayout, QLabel, QPushButton, QWidget

from .wld import WorldLayout
from .wld_terrain import MaskSource, encode_mask
from .wld_terrain_view import TerrainTools


class LightmapTools(QWidget):
    def __init__(self, document):
        super().__init__()
        self.document = document
        self.source = None
        self.data = self.image = None
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.sector = QComboBox()
        self.sector.currentIndexChanged.connect(self.show_sector)
        form.addRow("Sector", self.sector)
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
        self.apply = QPushButton("Apply adjustment", clicked=self.apply_adjustment)
        self.import_image = QPushButton("Import lightmap…", clicked=self.import_lightmap)
        form.addRow(self.apply)
        form.addRow(self.import_image)
        self.status = QLabel(wordWrap=True)
        self.status.setMaximumWidth(215)
        form.addRow(self.status)

    def load(self, workspace, source):
        self.source = MaskSource(source, workspace)
        self.data = self.image = None

    def refresh(self):
        data = self.document.data
        if data is self.data or data is None or data.kind != b"FLD":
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
            self.preview.setText("No lightmap")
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
        name, _ = QFileDialog.getOpenFileName(self, "Import field lightmap", "", "Images (*.dds *.png *.tga *.bmp *.jpg *.jpeg)")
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
            raise ValueError("Lightmaps are limited to three million pixels.")
        mips = self.mips if self.image is not None else max(image.size).bit_length()
        raw = encode_mask(np.asarray(image.convert("RGBA")), mips)
        if len(raw) > 16 << 20:
            raise ValueError("The lightmap exceeds the 16 MiB draft limit.")
        data = self.document.data
        files = data.terrain_masks | {self.name: (self.digest, raw)}
        self.document.modify(WorldLayout(data.raw, files, data.server_edit))
