"""A nonactivating recording pill and a DPI-aware tray glyph."""
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget


def icon(active=False):
    result = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        canvas = QPixmap(size, size)
        canvas.fill(Qt.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 32, size / 32)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#de4145" if active else "#2359d5"))
        p.drawRoundedRect(QRectF(0, 0, 32, 32), 8, 8)
        p.setBrush(Qt.white)
        for i, h in enumerate((8, 16, 24, 14, 8)):
            p.drawRoundedRect(QRectF(4 + 5.25 * i, 16 - h / 2, 3, h), 1.5, 1.5)
        p.end()
        result.addPixmap(canvas)
    return result


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(72, 32)
        self.values = [0.] * 14

    def meter(self, value):
        self.values = self.values[1:] + [value]
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#81bbff"))
        for index, value in enumerate(self.values):
            height = 4 + 24 * value
            p.drawRoundedRect(QRectF(5 * index + 2, 16 - height / 2, 3, height), 1.5, 1.5)


class Pill(QWidget):
    stop = Signal()
    cancel = Signal()

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.hide)
        box = QHBoxLayout(self)
        box.setContentsMargins(12, 9, 12, 9)
        box.setSpacing(12)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.meter = Meter()
        self.discard = QPushButton("×")
        self.done = QPushButton("✓", objectName="done")
        self.discard.clicked.connect(self.cancel)
        self.done.clicked.connect(self.stop)
        for button in (self.discard, self.done):
            button.setFixedSize(32, 32)
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.NoFocus)
        for child in (self.discard, self.status, self.meter, self.done):
            box.addWidget(child)
        self.setStyleSheet("""
            QLabel { color: white; font: 600 14px "Segoe UI"; padding: 4px; }
            QPushButton { color: #fff; background: #394359; border-radius: 16px;
                          font: 18px "Segoe UI Symbol"; }
            QPushButton:hover { background: #ba4545; }
            #done { background: #2359d5; } #done:hover { background: #3771ee; }
        """)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(21, 29, 47, 247))
        p.setPen(QColor("#465371"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 24, 24)

    def message(self, text, *, recording=False, transient=False, zh=False):
        self.timer.stop()
        self.status.setText(text)
        self.done.setAccessibleName("完成并输入" if zh else "Finish and insert")
        self.discard.setAccessibleName("取消" if zh else "Cancel")
        self.discard.setVisible(not transient)
        self.meter.setVisible(recording)
        self.done.setVisible(recording)
        self.adjustSize()
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 52)
        self.show()
        if transient:
            self.timer.start(2500)
