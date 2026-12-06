"""Small colored glyphs for the workspace tree."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF


def workspace_icon(kind: str) -> QIcon:
    icon = QIcon()
    for scale in (1, 2):
        pixmap = QPixmap(16 * scale, 16 * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        with QPainter(pixmap) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(pixmap.width() / 24, pixmap.height() / 24)
            draw_icon(painter, kind)
        pixmap.setDevicePixelRatio(scale)
        icon.addPixmap(pixmap)
        icon.addPixmap(pixmap, QIcon.Mode.Selected)
    return icon


def draw_icon(painter: QPainter, kind: str):
    ink = "#303d4d"

    def paint(fill, stroke=ink):
        painter.setPen(QPen(QColor(stroke), 1.6, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(QColor(fill))

    def box(x, y, width, height, fill, stroke=ink):
        paint(fill, stroke)
        painter.drawRoundedRect(QRectF(x, y, width, height), 1.5, 1.5)

    def oval(x, y, width, height, fill, stroke=ink):
        paint(fill, stroke)
        painter.drawEllipse(QRectF(x, y, width, height))

    def polygon(points, fill, stroke=ink):
        paint(fill, stroke)
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))

    def line(x1, y1, x2, y2, color=ink):
        paint(color, color)
        painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    if kind == "monitor":
        box(2, 3, 20, 14, "#7dc7ed")
        line(5, 6, 18, 6, "#def5ff")
        line(12, 17, 12, 21)
        line(7, 21, 17, 21)
    elif kind in ("folder", "shortcut"):
        polygon(((2, 20), (2, 5), (9, 5), (12, 8), (22, 8), (22, 20)), "#f3bf62", "#745122")
        line(4, 10, 20, 10, "#fff0b6")
        if kind == "shortcut":
            polygon(((5, 20), (5, 16), (11, 16), (11, 13), (16, 17), (11, 21), (11, 19), (8, 19)),
                    "#76bbf2", "#214a77")
    elif kind == "database":
        box(4, 5, 16, 14, "#78bcf1", "#234d75")
        oval(4, 15, 16, 6, "#78bcf1", "#234d75")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.fillRect(QRectF(4.9, 13, 14.2, 5), QColor("#78bcf1"))
        paint("#78bcf1", "#234d75")
        painter.drawArc(QRectF(4, 9, 16, 6), 180 * 16, 180 * 16)
        oval(4, 3, 16, 6, "#b9e3ff", "#234d75")
    elif kind == "table":
        box(3, 3, 18, 18, "#a8d8ae", "#305d43")
        box(3, 3, 18, 5, "#4e9666", "#305d43")
        for y in (12, 16):
            line(5, y, 19, y, "#487b58")
        line(10, 9, 10, 19, "#487b58")
    elif kind == "image":
        box(2, 4, 20, 16, "#b7dcf6")
        oval(15, 7, 3, 3, "#ffd165", "#856021")
        polygon(((3, 19), (8, 10), (13, 16), (16, 13), (21, 19)), "#78b379", "#365d49")
    elif kind == "audio":
        line(10, 6, 10, 17, "#603778")
        line(20, 4, 20, 14, "#603778")
        polygon(((10, 5), (20, 2), (20, 6), (10, 9)), "#c996e5", "#603778")
        oval(4, 15, 6, 5, "#c996e5", "#603778")
        oval(14, 12, 6, 5, "#c996e5", "#603778")
    elif kind == "map":
        polygon(((3, 6), (9, 3), (15, 6), (21, 3), (21, 18), (15, 21), (9, 18), (3, 21)),
                "#acd896", "#3b6445")
        line(9, 4, 9, 17, "#547753")
        line(15, 7, 15, 20, "#547753")
        line(5, 13, 11, 10, "#367ca7")
        line(11, 10, 18, 14, "#367ca7")
    elif kind == "model":
        polygon(((3, 7), (12, 2), (21, 7), (12, 12)), "#ddc7f1", "#594275")
        polygon(((3, 7), (12, 12), (12, 22), (3, 17)), "#ab83d2", "#594275")
        polygon(((12, 12), (21, 7), (21, 17), (12, 22)), "#c4a3e5", "#594275")
    elif kind == "archive":
        box(3, 5, 18, 15, "#eab485", "#794e38")
        box(2, 4, 20, 5, "#f4cea5", "#794e38")
        line(9, 13, 15, 13, "#794e38")
    else:
        polygon(((5, 2), (14, 2), (19, 7), (19, 22), (5, 22)), "#e5eff9", "#436485")
        polygon(((14, 2), (14, 7), (19, 7)), "#a5c7e8", "#436485")
        if kind == "font":
            line(8, 18, 12, 10, "#693b94")
            line(12, 10, 16, 18, "#693b94")
            line(9, 15, 15, 15, "#693b94")
        elif kind == "text":
            for y in (10, 14, 18):
                line(8, y, 16, y, "#436485")
