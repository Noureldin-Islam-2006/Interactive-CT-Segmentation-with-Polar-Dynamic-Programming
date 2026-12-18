import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

CYAN = "#42f4ea"


def display_image(array, heat=False, brightness=0):
    if heat:
        pixels = cv2.applyColorMap((np.minimum(array, 1) * 255).astype(np.uint8),
                                   cv2.COLORMAP_INFERNO)
        pixels[~np.isfinite(array)] = 0
        fmt = QImage.Format_BGR888
    else:
        pixels = cv2.normalize(array, None, 0, 255, cv2.NORM_MINMAX, dtype=cv2.CV_8U)
        if brightness:
            pixels = cv2.add(pixels, brightness)
        fmt = QImage.Format_Grayscale8
    h, w = pixels.shape[:2]
    return QImage(pixels.data, w, h, pixels.strides[0], fmt).copy()


class Scan(QWidget):
    clicked = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(340, 200)
        self.setCursor(Qt.CrossCursor)
        self.image = QImage()
        self.seed = self.result = None
        self.step = 359
        self.fit()

    def fit(self):
        self.zoom = 1
        self.pan = QPointF()
        self.update()

    def geometry_on_screen(self):
        scale = self.zoom * min(self.width() / self.image.width(),
                                self.height() / self.image.height())
        size = self.image.size().toSizeF() * scale
        origin = QRectF(self.rect()).center() - QPointF(size.width()/2, size.height()/2)
        return QRectF(origin + self.pan, size), scale

    def wheelEvent(self, event):
        if self.image.isNull():
            return
        old = self.zoom
        self.zoom = min(15, max(1, old * 1.2 ** (event.angleDelta().y() / 120)))
        offset = event.position() - QRectF(self.rect()).center()
        self.pan = offset + (self.pan - offset) * (self.zoom / old)
        if self.zoom == 1:
            self.fit()
        self.update()

    def mousePressEvent(self, event):
        self.last = event.position()
        if event.button() == Qt.LeftButton and not self.image.isNull():
            rect, scale = self.geometry_on_screen()
            point = (event.position() - rect.topLeft()) / scale
            if 0 <= point.x() < self.image.width() and 0 <= point.y() < self.image.height():
                self.clicked.emit(int(point.x()), int(point.y()))

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.RightButton:
            self.pan += event.position() - self.last
            self.last = event.position()
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#040709"))
        if self.image.isNull():
            return
        rect, scale = self.geometry_on_screen()
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        painter.drawImage(rect, self.image)
        painter.translate(rect.topLeft() + QPointF(.5, .5) * scale)

        def point(xy):
            return QPointF(float(xy[0]), float(xy[1])) * scale

        def dot(xy, color):
            painter.setPen(QPen(QColor("#071319"), 1.5))
            painter.setBrush(QColor(color))
            painter.drawEllipse(point(xy), 4.5, 4.5)

        if self.result:
            for key, color in [("wall", "#ffd773"), ("contour", CYAN)]:
                points = self.result[key]
                if points is None or (key == "wall" and self.step < 359):
                    continue
                line = QPolygonF([point(xy) for xy in points[359-self.step:]])
                if self.step == 359:
                    line.append(line.first())
                for ink, width in [("#052029", 3.5), (color, 2)]:
                    painter.setPen(QPen(QColor(ink), width))
                    painter.drawPolyline(line)
            if self.step < 359:
                dot(self.result["contour"][359-self.step], "#ffffff")
        if self.seed:
            dot(self.seed, "#ff527d")


class PolarView(QWidget):
    raySelected = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(130)
        self.setCursor(Qt.PointingHandCursor)
        self.step = 359
        self.result = None
        self.mode = 0
        self.columns = []

    def set_result(self, result):
        self.result = result
        if result:
            self.strip = display_image(result["strip"])
            self.cost = display_image(result["cost"], heat=True)
        self.update()

    def plot_rect(self):
        return QRectF(self.rect()).adjusted(53, 10, -22, -27)

    def mousePressEvent(self, event):
        if self.mode == 2 and self.result:
            for box, angle in self.columns:
                if box.contains(event.position()):
                    self.raySelected.emit(angle)
                    return
            return
        rect = self.plot_rect()
        if rect.contains(event.position()):
            self.raySelected.emit(min(359, int(360 * (event.position().x()-rect.left()) / rect.width())))

    def paintEvent(self, event):
        if not self.result:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = self.result["path"]
        if self.mode == 2:
            self.draw_table(painter)
            return
        image = self.cost if self.mode == 0 else self.strip
        low = max(0, int(path.min()) - 14)
        high = min(image.height(), int(path.max()) + 15)
        rect = self.plot_rect()
        painter.drawImage(rect, image, QRectF(0, low, 360, high-low))

        def x(j):
            return rect.left() + (j + .5) * rect.width() / 360

        def y(r):
            return rect.top() + (r + .5 - low) * rect.height() / (high-low)

        painter.setPen(QColor("#bccad0"))
        for j in (0, 90, 180, 270, 359):
            painter.drawText(QRectF(x(j)-20, rect.bottom()+2, 40, 22), Qt.AlignCenter, f"{j}°")
        for r in (low, (low+high)//2, high-1):
            painter.drawText(QRectF(0, y(r)-10, 47, 20), Qt.AlignCenter, f"{r} px")
        j = 359-self.step
        painter.setPen(QPen(QColor("#ffffff"), 1, Qt.DashLine))
        painter.drawLine(QPointF(x(j), rect.top()), QPointF(x(j), rect.bottom()))
        line = QPolygonF([QPointF(x(i), y(path[i])) for i in range(j, 360)])
        painter.setPen(QPen(QColor(CYAN), 2.5))
        painter.drawPolyline(line)
        painter.setBrush(Qt.white)
        painter.drawEllipse(line.first(), 4, 4)


    def draw_table(self, painter):
        # Keep the active cell in view as we walk toward ray zero.
        path = self.result["path"]
        table = self.result["table"]
        ray = 359 - self.step
        n = min(11, max(3, (self.width()-60)//80))
        first = min(360-n, max(0, ray-n//2))
        top = min(len(table)-5, max(0, int(path[ray])-2))
        width = (self.width()-60)/n
        height = self.height()/6
        self.columns = []
        painter.setPen(QColor("#b8c6cf"))
        for row in range(5):
            label = QRectF(0, (row+1)*height, 58, height)
            painter.drawText(label, Qt.AlignCenter, f"{top+row} px")
        for col in range(n):
            angle = first+col
            x = 60+col*width
            self.columns.append((QRectF(x, 0, width, self.height()), angle))
            painter.setPen(QColor(CYAN if angle == ray else "#b8c6cf"))
            painter.drawText(QRectF(x, 0, width, height), Qt.AlignCenter, f"{angle}°")
            for row in range(5):
                r = top+row
                value = table[r, angle]
                box = QRectF(x, (row+1)*height, width-2, height-2)
                color = "#202c35"
                if path[angle] == r and angle >= ray:
                    color = "#16746f"
                if path[angle] == r and angle == ray-1:
                    color = "#805522"
                painter.fillRect(box, QColor(color))
                painter.setPen(QColor("#ffffff"))
                painter.drawText(box, Qt.AlignCenter, f"{value:.3f}" if np.isfinite(value) else "∞")
                if angle == ray and r == path[ray]:
                    painter.drawRect(box.adjusted(1, 1, -1, -1))
