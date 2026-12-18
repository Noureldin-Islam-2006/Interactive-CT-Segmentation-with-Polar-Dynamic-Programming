import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QSlider, QSpinBox,
    QVBoxLayout, QWidget,
)

from segmentation import R_MIN, segment
from viewer import Scan, PolarView, display_image

SAMPLES = Path(__file__).parent / "samples"
DEMOS = [("Right kidney   /   145", "145", (146, 149)),
         ("Aorta   /   040", "040", (248, 165)),
         ("Aorta   /   101", "101", (256, 137)),
         ("Small target   /   101", "101", (413, 204))]


def button(text, action):
    control = QPushButton(text)
    control.clicked.connect(action)
    return control


def heading(text):
    label = QLabel(text)
    label.setObjectName("heading")
    return label


def slider(low, high, value):
    control = QSlider(Qt.Horizontal)
    control.setRange(low, high)
    control.setValue(value)
    return control


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Polar CT   /   Interactive segmentation")
        self.resize(1240, 870)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.job = None
        self.version = 0
        self.seed = None
        self.result = None
        self.playback = QTimer(self)
        self.playback.timeout.connect(self.advance)
        self.delay = QTimer(self, singleShot=True, interval=150)
        self.delay.timeout.connect(self.compute)
        self.poll = QTimer(self, interval=25)
        self.poll.timeout.connect(self.receive)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        bar.addWidget(heading("POLAR CT"))
        bar.addSpacing(18)
        bar.addWidget(button("Open image…", self.open_file))
        self.samples = QComboBox()
        self.samples.addItems([demo[0] for demo in DEMOS])
        self.samples.activated.connect(self.demo)
        bar.addWidget(self.samples)
        bar.addWidget(button("Load sample", self.demo))
        bar.addStretch()
        self.filename = QLabel()
        bar.addWidget(self.filename)
        bar.addWidget(button("Fit image", self.fit))
        self.export = button("Export mask…", self.save_mask)
        bar.addWidget(self.export)

        body = QHBoxLayout()
        layout.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left, 1)
        self.scan = Scan()
        self.scan.clicked.connect(self.pick)
        left.addWidget(self.scan, 5)
        self.views = QComboBox()
        self.views.addItems(["Edge cost", "Polar intensity", "DP table"])
        self.views.currentIndexChanged.connect(self.change_view)
        strip_bar = QHBoxLayout()
        strip_bar.addWidget(heading("BACKTRACKING"))
        strip_bar.addWidget(self.views)
        strip_bar.addStretch()
        self.ray_label = QLabel()
        strip_bar.addWidget(self.ray_label)
        left.addLayout(strip_bar)
        self.polar = PolarView()
        self.polar.raySelected.connect(lambda ray: self.seek(359-ray))
        left.addWidget(self.polar, 2)

        controls = QHBoxLayout()
        left.addLayout(controls)
        self.play = button("Replay", self.toggle)
        self.play.setObjectName("play")
        self.play.setMinimumWidth(82)
        self.position = slider(0, 359, 359)
        self.position.valueChanged.connect(self.render_step)
        self.position.sliderPressed.connect(self.pause)
        self.position.sliderReleased.connect(self.pause)
        self.speed = QComboBox()
        self.speed.addItems(["5 rays/s", "15 rays/s", "30 rays/s", "60 rays/s"])
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(self.set_speed)
        self.set_speed()
        self.counter = QLabel()
        self.counter.setMinimumWidth(81)
        self.transport = [button("↺", lambda: self.seek(0)),
                          button("−1", lambda: self.move_step(-1)), self.play,
                          button("+1", lambda: self.move_step(1)),
                          self.position, self.counter, self.speed]
        for widget in self.transport:
            controls.addWidget(widget)

        side = QWidget()
        side.setFixedWidth(277)
        panel = QVBoxLayout(side)
        body.addWidget(side)
        panel.addWidget(heading("SEGMENTATION"))
        form = QFormLayout()
        panel.addLayout(form)
        self.polarity = QComboBox()
        self.polarity.addItems(["Bright to dark", "Dark to bright", "Either direction"])
        self.weight = QDoubleSpinBox()
        self.weight.setRange(0, 20)
        self.weight.setSingleStep(.05)
        self.weight.setValue(.15)
        self.jump = QSpinBox()
        self.jump.setRange(0, 10)
        self.jump.setValue(2)
        self.min_radius = QSpinBox()
        self.min_radius.setMinimum(1)
        self.min_radius.setSuffix(" px")
        self.radius = QSpinBox()
        # The edge calculation needs the next sample beyond the boundary.
        self.radius.valueChanged.connect(lambda size: self.min_radius.setMaximum(size - 2))
        self.radius.setSuffix(" px")
        form.addRow("Edge", self.polarity)
        form.addRow("Smoothness λ", self.weight)
        form.addRow("Max jump K", self.jump)
        form.addRow("Min radius", self.min_radius)
        form.addRow("Search radius", self.radius)
        self.outer = QCheckBox("Outer wall   ·   8–35 px")
        panel.addWidget(self.outer)
        self.outer.toggled.connect(self.schedule)
        self.polarity.currentIndexChanged.connect(self.schedule)
        for spin in (self.weight, self.jump, self.radius, self.min_radius):
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self.schedule)
        panel.addSpacing(10)
        panel.addWidget(heading("DISPLAY"))
        self.brightness = slider(-100, 100, 0)
        self.brightness.valueChanged.connect(self.refresh_scan)
        panel.addWidget(QLabel("Brightness"))
        panel.addWidget(self.brightness)
        panel.addWidget(button("Reset settings", self.reset))
        panel.addSpacing(10)
        panel.addWidget(heading("FINAL MASK"))
        self.area = QLabel()
        self.area.setObjectName("area")
        panel.addWidget(self.area)
        self.seed_label = QLabel()
        panel.addWidget(self.seed_label)
        panel.addSpacing(12)
        panel.addWidget(heading("DP STEP"))
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(115)
        panel.addWidget(self.detail)
        panel.addStretch()
        hint = QLabel("Click inside the target to segment.\nWheel to zoom · Right-drag to pan\nClick the strip to inspect a ray.")
        hint.setObjectName("hint")
        panel.addWidget(hint)
        for key, action in [("Ctrl+O", self.open_file), ("Space", self.toggle),
                            ("Ctrl+Left", lambda: self.move_step(-1)),
                            ("Ctrl+Right", lambda: self.move_step(1))]:
            QShortcut(QKeySequence(key), self, activated=action)
        self.demo()

    def demo(self):
        _, number, seed = DEMOS[self.samples.currentIndex()]
        self.load(SAMPLES / f"abdomen_axial_{number}.png", seed)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open grayscale image", "",
                                              "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if path:
            self.load(Path(path), None)

    def load(self, path, seed):
        try:
            data = np.fromfile(path, np.uint8)
            image = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE | cv2.IMREAD_ANYDEPTH)
            if image is None or min(image.shape) < 23:
                raise ValueError("Choose a readable image at least 23 pixels wide and high.")
        except (OSError, ValueError, cv2.error) as error:
            QMessageBox.warning(self, "Cannot open image", str(error))
            return
        self.image = image
        self.seed = seed
        self.filename.setMaximumWidth(300)
        self.filename.setText(f"{path.name}    {image.shape[1]} × {image.shape[0]}")
        self.radius.setRange(5, min(512, max(image.shape)))
        self.reset()
        self.refresh_scan()
        self.fit()

    def reset(self):
        self.weight.setValue(.15)
        self.jump.setValue(2)
        self.radius.setValue(int(min(self.image.shape)*.45))
        self.min_radius.setValue(R_MIN)
        self.polarity.setCurrentIndex(0)
        self.outer.setChecked(False)
        self.brightness.setValue(0)
        self.schedule()

    def refresh_scan(self):
        self.scan.image = display_image(self.image, brightness=self.brightness.value())
        self.scan.update()

    def fit(self):
        self.scan.fit()

    def pick(self, x, y):
        self.seed = (x, y)
        self.schedule()

    def schedule(self):
        self.pause()
        self.version += 1
        self.delay.stop()
        if self.job:
            self.job.cancel()
        self.result = self.scan.result = None
        self.scan.seed = self.seed
        self.scan.update()
        self.polar.set_result(None)
        self.export.setEnabled(False)
        for widget in self.transport:
            widget.setEnabled(False)
        self.area.setText("—")
        self.seed_label.setText(f"Seed   {self.seed}" if self.seed else "No seed selected")
        self.detail.clear()
        self.ray_label.clear()
        self.counter.clear()
        if self.seed:
            self.statusBar().showMessage("Computing closed path…")
            self.delay.start()
        else:
            self.statusBar().showMessage("Click near the center of the target.")

    def compute(self):
        polarity = ["bright_to_dark", "dark_to_bright", "unsigned"][self.polarity.currentIndex()]
        self.job_version = self.version
        self.job = self.pool.submit(segment, self.image, self.seed, self.radius.value(),
                                    polarity, self.jump.value(), self.weight.value(),
                                    self.outer.isChecked(), self.min_radius.value())
        self.poll.start()

    def receive(self):
        if not self.job.done():
            return
        self.poll.stop()
        job, self.job = self.job, None
        if self.job_version != self.version:
            return
        try:
            self.result = job.result()
        except (ValueError, cv2.error, MemoryError) as error:
            self.statusBar().showMessage(str(error))
            return
        self.scan.result = self.result
        self.polar.set_result(self.result)
        self.area.setText(f'{int(self.result["mask"].sum()):,} px²')
        self.export.setEnabled(True)
        for widget in self.transport:
            widget.setEnabled(True)
        self.position.setValue(359)
        self.render_step()
        message = "Space to replay or pause   ·   Ctrl + ← / → to step through predecessors"
        if self.outer.isChecked() and self.result["wall"] is None:
            message = "No outer wall found in the search band."
        self.statusBar().showMessage(message)
        if self.polar.mode == 2 and self.result['wall'] is None and not self.outer.isChecked():
            self.change_view()

    def change_view(self):
        self.polar.mode = self.views.currentIndex()
        self.polar.update()
        if self.polar.mode == 2:
            self.statusBar().showMessage("DP table   ·   White frame: current cell    Amber: predecessor    Teal: recovered path")
        else:
            self.statusBar().showMessage("Space to replay or pause   ·   Ctrl + ← / → to step through predecessors")

    def set_speed(self):
        self.playback.setInterval(round(1000 / [5, 15, 30, 60][self.speed.currentIndex()]))

    def pause(self):
        self.playback.stop()
        self.play.setText("Replay" if self.position.value() == 359 else "Play")

    def toggle(self):
        if not self.result:
            return
        if self.playback.isActive():
            self.pause()
            return
        if self.position.value() == 359:
            self.position.setValue(0)
        self.play.setText("Pause")
        self.playback.start()

    def advance(self):
        self.position.setValue(self.position.value()+1)

    def seek(self, step):
        self.position.setValue(step)
        self.pause()

    def move_step(self, delta):
        self.seek(self.position.value()+delta)

    def render_step(self):
        if not self.result:
            return
        step = self.position.value()
        j = 359-step
        r = self.result["path"][j]
        table = self.result["table"]
        self.scan.step = self.polar.step = step
        self.scan.update()
        self.polar.update()
        self.counter.setText(f"{step} / 359")
        self.ray_label.setText(f"Ray {j}°     Radius {r} px")
        if not self.playback.isActive():
            self.pause()
        if j == 0:
            self.pause()
            end = self.result["path"][-1]
            jump = abs(end-r)
            total = table[end, -1] + self.result["lam"]*jump
            self.detail.setText(f"Contour closed\n\n359° → 0°    ·    {end} → {r} px\nClosing jump   {jump} px\nTotal cost   {total:.4f}")
            return
        q = self.result["parents"][r, j]
        penalty = self.result["lam"]*abs(r-q)
        edge = self.result["cost"][r,j]
        self.detail.setText(f"Ray {j}° → {j-1}°    ·    {r} → {q} px\n\n"
                            f"Predecessor cost    {table[q,j-1]:.4f}\n"
                            f"Jump penalty          {penalty:.4f}\n"
                            f"Edge cost                 {edge:.4f}\n"
                            f"Accumulated cost   {table[r,j]:.4f}")

    def save_mask(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export main mask", "mask.png", "PNG (*.png)")
        if path:
            try:
                cv2.imencode(".png", self.result["mask"] * 255)[1].tofile(path)
            except (OSError, cv2.error) as error:
                QMessageBox.warning(self, "Export failed", str(error))

    def closeEvent(self, event):
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(Path(__file__).with_name("style.qss").read_text())
    window = Window()
    window.show()
    sys.exit(app.exec())
