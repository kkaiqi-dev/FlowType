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


def _paint_background(widget, radius):
    with QPainter(widget) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(21, 29, 47, 247))
        p.setPen(QColor("#465371"))
        p.drawRoundedRect(QRectF(widget.rect()).adjusted(.5, .5, -.5, -.5), radius, radius)


class Draft(QLabel):
    """A click-through companion that never moves the recording controls."""

    def __init__(self, pill):
        super().__init__(pill, pill.windowFlags() | Qt.WindowTransparentForInput |
                         Qt.NoDropShadowWindowHint)
        self.setObjectName("draft")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self.setTextFormat(Qt.PlainText)
        self.setAlignment(Qt.AlignCenter)

    def paintEvent(self, event):
        _paint_background(self, 17)
        super().paintEvent(event)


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
        self.draft = Draft(self)
        self.setStyleSheet("""
            QLabel { color: white; font: 600 14px "Segoe UI"; padding: 4px; }
            QLabel#draft { padding: 9px 17px; font: 500 16px "Segoe UI", "Microsoft YaHei UI"; }
            QPushButton { color: #fff; background: #394359; border-radius: 16px;
                          font: 18px "Segoe UI Symbol"; }
            QPushButton:hover { background: #ba4545; }
            #done { background: #2359d5; } #done:hover { background: #3771ee; }
        """)

    def paintEvent(self, event):
        _paint_background(self, 24)

    def clear_preview(self):
        self.draft.hide()
        self.draft.clear()

    def hideEvent(self, event):
        self.clear_preview()
        super().hideEvent(event)

    def preview(self, text):
        if not self.done.isVisible():
            return
        # Only the latest few words can fit. Bound work for long recordings
        # and keep the unabridged text out of the label and its tooltip.
        line = " ".join(text[-1024:].split())
        if not line:
            self.clear_preview()
            return
        self.draft.ensurePolished()
        area = self.screen().availableGeometry()
        width = min(620, area.width() - 32)
        metrics = self.draft.fontMetrics()
        visible = metrics.elidedText(line, Qt.ElideLeft, max(0, width - 36))
        if not visible:
            self.clear_preview()
            return
        self.draft.setText(visible)
        size = self.draft.sizeHint()
        size.setWidth(min(width, max(self.width(), size.width())))
        anchor = self.geometry()
        x = anchor.center().x() - size.width() // 2
        x = max(area.left() + 16, min(x, area.right() + 1 - size.width() - 16))
        y = max(area.top(), anchor.top() - size.height() - 7)
        self.draft.setGeometry(x, y, size.width(), size.height())
        self.draft.show()

    def message(self, text, *, recording=False, transient=False, zh=False):
        self.timer.stop()
        self.clear_preview()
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
