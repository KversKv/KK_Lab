from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen


def draw_rounded_frame(
    painter: QPainter,
    rect: QRectF,
    background_color,
    border_color=None,
    radius: float = 8.0,
    border_width: float = 1.5,
):
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    inset = border_width / 2.0
    frame_rect = QRectF(rect).adjusted(inset, inset, -inset, -inset)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(background_color))
    painter.drawRoundedRect(frame_rect, radius, radius)
    if border_color is None:
        return
    color = QColor(border_color)
    color.setAlpha(255)
    pen = QPen(color, border_width)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(frame_rect, radius, radius)


class ConnectionButtonPaintFilter(QObject):
    _PALETTES = {
        "connect": {
            "background": "#053b38",
            "border": "#08c9a5",
            "text": "#10e7bc",
            "hover_background": "#064744",
            "hover_border": "#19f0c5",
            "hover_text": "#43f3d0",
            "pressed_background": "#042f2d",
        },
        "disconnect": {
            "background": "#3a0828",
            "border": "#d61b67",
            "text": "#ffb7d3",
            "hover_background": "#4a0b31",
            "hover_border": "#f0287b",
            "hover_text": "#ffd0e2",
            "pressed_background": "#330722",
        },
    }

    @classmethod
    def _resolve_visual_state(cls, button) -> str:
        text = (button.text() or "").strip().lower()
        if text.startswith("disconnect"):
            return "disconnect"
        if text.startswith("connect"):
            return "connect"
        state = button.property("connectionVisualState")
        if state in cls._PALETTES:
            return state
        return "connect"

    def eventFilter(self, button, event):
        if event.type() != QEvent.Paint:
            return False

        palette = self._PALETTES[self._resolve_visual_state(button)]
        enabled = button.isEnabled()
        hovered = enabled and button.underMouse()
        pressed = enabled and button.isDown()
        background = palette["background"]
        border = palette["border"]
        text = palette["text"]
        if hovered:
            background = palette["hover_background"]
            border = palette["hover_border"]
            text = palette["hover_text"]
        if pressed:
            background = palette["pressed_background"]
        if not enabled:
            background = "#12151c"
            border = "#262c38"
            text = "#4b5565"

        painter = QPainter(button)
        draw_rounded_frame(painter, QRectF(button.rect()), background, border)

        icon = button.icon()
        icon_size = button.iconSize()
        has_icon = not icon.isNull() and icon_size.isValid()
        font_metrics = button.fontMetrics()
        text_width = font_metrics.horizontalAdvance(button.text())
        spacing = 6 if has_icon and button.text() else 0
        icon_width = icon_size.width() if has_icon else 0
        content_width = icon_width + spacing + text_width
        x = max(8.0, (button.width() - content_width) / 2.0)
        if has_icon:
            mode = QIcon.Normal if enabled else QIcon.Disabled
            pixmap = icon.pixmap(icon_size, mode)
            icon_y = (button.height() - pixmap.height() / pixmap.devicePixelRatio()) / 2.0
            painter.drawPixmap(round(x), round(icon_y), pixmap)
            x += icon_width + spacing
        painter.setFont(button.font())
        painter.setPen(QColor(text))
        text_rect = QRectF(x, 0, max(0.0, button.width() - x - 8.0), button.height())
        alignment = Qt.AlignVCenter | (Qt.AlignLeft if has_icon else Qt.AlignHCenter)
        painter.drawText(text_rect, alignment, button.text())
        painter.end()
        return True


def install_connection_button_painting(button):
    if button.property("roundedConnectionPaintInstalled"):
        return
    button.setProperty("roundedConnectionPaintInstalled", True)
    button.installEventFilter(ConnectionButtonPaintFilter(button))
