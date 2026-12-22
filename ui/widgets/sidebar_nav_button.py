import os

from PySide6.QtWidgets import QPushButton, QLabel, QHBoxLayout, QVBoxLayout, QWidget
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QCursor, QPixmap, QPainter, QColor
from PySide6.QtSvg import QSvgRenderer

from ui.widgets.rounded_paint import draw_rounded_frame


class SidebarNavButton(QPushButton):
    _ICON_SIZE = 16
    _UNCHECKED_ICON_COLOR = "#8d96a6"
    _CHECKED_ICON_COLOR = "#2dd4bf"

    def __init__(self, title, subtitle="", icon_text="◈", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_Hover, True)
        self.setCheckable(True)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setFixedHeight(48)
        self.setToolTip(title)
        self._nav_collapsed = False
        self._arrow_visible = False
        self._visible_rail_width = 39

        self._svg_renderer = None
        if icon_text and os.path.isfile(icon_text):
            self._svg_renderer = QSvgRenderer(icon_text)

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(11, 6, 7, 6)
        main_layout.setSpacing(17)

        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignCenter)
        self.icon_label.setFixedSize(18, 18)
        if self._svg_renderer:
            self.icon_label.setPixmap(
                self._render_svg_icon(self._UNCHECKED_ICON_COLOR)
            )
        else:
            self.icon_label.setText(icon_text)
        self.icon_label.setStyleSheet("""
            QLabel {
                color: #8d96a6;
                font-size: 14px;
                background: transparent;
                border: none;
            }
        """)
        main_layout.addWidget(self.icon_label, 0, Qt.AlignLeft | Qt.AlignVCenter)

        # 中间文字区域
        self.text_widget = QWidget()
        text_layout = QVBoxLayout(self.text_widget)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)

        self.title_label = QLabel(title)
        self.title_label.setStyleSheet("""
            QLabel {
                color: #d7e3ff;
                font-size: 12px;
                font-weight: 600;
                background: transparent;
                border: none;
            }
        """)
        text_layout.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setStyleSheet("""
            QLabel {
                color: #8d96a6;
                font-size: 10px;
                background: transparent;
                border: none;
            }
        """)
        self.subtitle_label.setVisible(bool(subtitle))
        text_layout.addWidget(self.subtitle_label)

        main_layout.addWidget(self.text_widget, 1)

        # 右侧箭头
        self.arrow_label = QLabel("›")
        self.arrow_label.setAlignment(Qt.AlignCenter)
        self.arrow_label.setFixedWidth(12)
        self.arrow_label.setStyleSheet("""
            QLabel {
                color: #8d96a6;
                font-size: 14px;
                background: transparent;
                border: none;
            }
        """)
        main_layout.addWidget(self.arrow_label)

        self._update_style(False)

        self.toggled.connect(self._update_style)

    def set_nav_collapsed(self, collapsed):
        self._nav_collapsed = collapsed
        self._update_arrow_visibility()

    def set_visible_rail_width(self, width):
        visible_width = max(0, min(self.width(), int(width)))
        if visible_width == self._visible_rail_width:
            return
        self._visible_rail_width = visible_width
        self.update()

    def set_arrow_visible(self, visible):
        self._arrow_visible = visible
        self._update_arrow_visibility()

    def _update_arrow_visibility(self):
        self.arrow_label.setVisible(self._arrow_visible and not self._nav_collapsed)

    def paintEvent(self, event):
        painter = QPainter(self)
        visible_width = max(0, min(self.width(), self._visible_rail_width))
        if visible_width > 0 and (self.isChecked() or self.underMouse()):
            background = (
                QColor(20, 184, 166, 36) if self.isChecked() else QColor("#252c3a")
            )
            draw_rounded_frame(
                painter,
                QRectF(0.0, 0.0, float(visible_width), float(self.height())),
                background,
                radius=12.0,
            )
        if self.isChecked():
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#2dd4bf"))
            indicator = QRectF(0.0, 5.0, 3.0, max(0.0, self.height() - 10.0))
            painter.drawRoundedRect(indicator, 1.5, 1.5)
        painter.end()
        super().paintEvent(event)

    def _render_svg_icon(self, color):
        size = self._ICON_SIZE
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        self._svg_renderer.render(painter)
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), QColor(color))
        painter.end()
        return pixmap

    def _update_style(self, checked):
        if checked:
            self.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    border: none;
                    border-radius: 0px;
                    text-align: left;
                }
                QPushButton:hover {
                    background-color: transparent;
                }
            """)
            if self._svg_renderer:
                self.icon_label.setPixmap(
                    self._render_svg_icon(self._CHECKED_ICON_COLOR)
                )
            self.icon_label.setStyleSheet("""
                QLabel {
                    color: white;
                    font-size: 14px;
                    background: transparent;
                    border: none;
                }
            """)
            self.title_label.setStyleSheet("""
                QLabel {
                    color: white;
                    font-size: 12px;
                    font-weight: 700;
                    background: transparent;
                    border: none;
                }
            """)
            self.subtitle_label.setStyleSheet("""
                QLabel {
                    color: #a1abb9;
                    font-size: 10px;
                    background: transparent;
                    border: none;
                }
            """)
            self.arrow_label.setStyleSheet("""
                QLabel {
                    color: #2dd4bf;
                    font-size: 14px;
                    background: transparent;
                    border: none;
                }
            """)
        else:
            self.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    border: none;
                    border-radius: 0px;
                    text-align: left;
                }
                QPushButton:hover {
                    background-color: transparent;
                }
            """)
            if self._svg_renderer:
                self.icon_label.setPixmap(
                    self._render_svg_icon(self._UNCHECKED_ICON_COLOR)
                )
            self.icon_label.setStyleSheet("""
                QLabel {
                    color: #8d96a6;
                    font-size: 14px;
                    background: transparent;
                    border: none;
                }
            """)
            self.title_label.setStyleSheet("""
                QLabel {
                    color: #a1abb9;
                    font-size: 12px;
                    font-weight: 500;
                    background: transparent;
                    border: none;
                }
            """)
            self.subtitle_label.setStyleSheet("""
                QLabel {
                    color: #8d96a6;
                    font-size: 10px;
                    background: transparent;
                    border: none;
                }
            """)
            self.arrow_label.setStyleSheet("""
                QLabel {
                    color: #8d96a6;
                    font-size: 14px;
                    background: transparent;
                    border: none;
                }
            """)