# -*- coding: utf-8 -*-
"""_SerialSettingsDialog — 串口模块设置对话框（原 serialCom_module_frame.py 拆出）。"""

import os

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt
from core.auto_baud_detector import AUTO_BAUD_CONFIG
from ui.modules.serialCom_module.serial_style import (
    SERIAL_SCROLLBAR_STYLE,
    SerialDarkComboBox,
    _DLG_STYLE,
    dialog_line_edit_style,
    log_color_info_style,
    log_color_info_text,
    section_card_style,
    transparent_scroll_area_style,
)
from ui.modules.serialCom_module.widgets import _FramelessChromeDialog
from ui.modules.serialCom_module.controls.mini_slide_toggle import _MiniSlideToggle
from ui.modules.serialCom_module.file_dialog_memory import last_dir, remember_dir

# Update Log 数据源: (日期, 英文要点列表, 中文要点列表), 两列表一一对应, 新条目追加在最前
_UPDATE_LOG_ENTRIES = [
    ("2026-12-26", [
        "BES All: Way far, see you!",
    ], [
        "BES All: Way far, see you!",
    ]),
    ("2026-12-26", [
        "Added a Custom setting to control whether opening Filter loads the most recent keyword; the setting is saved across restarts.",
    ], [
        "设置新增 Custom 页面，可控制打开 Filter 时是否自动填入最近一次关键词；该设置会在重启后保留。",
    ]),
    ("2026-12-22", [
        "Fixed log flicker when new Filter matches arrive, including filters with Before/After context.",
    ], [
        "修复新的 Filter 匹配到达时日志区域频繁闪烁的问题，包含启用 Before/After 前后文的过滤。",
    ]),
    ("2026-12-16", [
        "Panel Settings is now capped at 500 px with scrollable content and fixed action buttons for smaller screens.",
        "Panel Settings now includes RX/TX Format, timestamp, line ending, sent-data visibility, and line-by-line controls for extra panels and independent windows.",
        "Independent window port and baud rate selectors are more compact; Always on Top now switches without flicker or disabling the window close button.",
        "Independent windows now inherit HEX, Line by Line, Line Ending, and Show Sent Data settings, and keep their own 50-command history across restarts.",
        "Log font, size, word wrap, buffer limit, and default auto-scroll now stay synchronized across all panels and windows; Ctrl zoom in any window updates all and is remembered.",
        "Manual Save now behaves consistently across the main panel, extra panels, and independent windows.",
        "Independent serial windows now provide interactive port and baud rate selectors, full serial Settings, correctly styled Connect/Disconnect buttons, and an Always on Top toggle.",
        "Changing the port or baud rate in a connected independent window now reconnects with the new settings; Always on Top is restored with the window layout.",
        "Independent windows now use the main panel's Port/RX/TX status bar and Send button styling, keep sent text, show full baud rates, and align the Connect button with the selectors.",
    ], [
        "Panel Settings 高度限制为 500px，内容支持滚动，底部操作按钮固定显示，适配小屏幕。",
        "Panel Settings 新增 RX/TX Format、时间戳、Line Ending、Show Sent Data 和 Line by Line 配置，适用于额外面板与独立浮窗。",
        "独立浮窗的端口和波特率下拉框更加紧凑；Always on Top 切换不再闪烁，窗口关闭按钮也不会被禁用。",
        "独立浮窗现在继承 HEX、Line by Line、Line Ending 和 Show Sent Data 设置，并独立保存 50 条指令历史，重开后仍可恢复。",
        "日志字体、字号、自动换行、缓冲行数和默认自动滚动在所有面板与浮窗间保持同步；任一浮窗 Ctrl 缩放会更新全部并持久保存。",
        "主面板、额外面板和独立浮窗的手动 Save 行为现已统一。",
        "独立串口浮窗新增可交互的端口和波特率下拉框、完整串口 Settings、正确样式的 Connect/Disconnect 按钮及窗口置顶开关。",
        "已连接的独立浮窗切换端口或波特率后会按新参数重连；窗口置顶状态随布局保存和恢复。",
        "独立浮窗现在使用与主面板一致的 Port/RX/TX 状态栏和 Send 按钮样式，发送后保留内容，完整显示波特率，并对齐 Connect 按钮与下拉框高度。",
    ]),
    ("2026-12-15", [
        "Filter now preserves the configured log font and size.",
        "Removing Filter now restores the previous log reading position.",
        "Filter Before/After inputs no longer truncate multi-digit values, and their values are restored after restart.",
        "Press Enter in Filter Before/After inputs to apply the filter immediately.",
        "Auto-Detect settings now scroll at smaller window sizes or higher display scaling instead of compressing Thresholds and Timing.",
        "The send box now keeps the last sent command and restores the latest command on startup for quick repeated sending.",
    ], [
        "Filter 启用后保持日志字体和字号不变。",
        "取消 Filter 后恢复之前的日志阅读位置。",
        "Filter 的 Before/After 多位数字不再被截断，数值在重启后保留。",
        "在 Filter 的 Before/After 输入框按回车可立即应用过滤。",
        "Auto-Detect 设置在窗口较小或显示缩放较高时改为滚动显示，避免 Thresholds 和 Timing 被纵向压缩。",
        "发送区发送后保留刚发送的内容，启动时默认显示最新历史指令，便于重复发送。",
    ]),
    ("2026-12-14", [
        "Fixed a Windows crash that could occur when opening Settings from a mouse input callback.",
    ], [
        "修复鼠标点击打开 Settings 时可能导致的 Windows 闪退。",
    ]),
    ("2026-12-12", [
        "Improved Filter tooltip readability in the standalone console.",
        "Added Ctrl+- / Ctrl++ log font zoom, with the main panel font size preserved across restarts.",
        "Ctrl+F now immediately filters selected log text, or toggles the Filter bar when no text is selected.",
        "Restored checked checkbox visuals in the suite and sequence editor.",
        "Reduced pauses when applying or removing a log filter.",
        "Restored the original log line spacing while retaining batched rendering.",
    ], [
        "改善独立控制台 Filter 悬浮提示的可读性。",
        "新增 Ctrl+- / Ctrl++ 日志字体缩放，主面板字号重启后保留。",
        "Ctrl+F 现在可立即按选中的日志文本过滤；未选中文本时切换 Filter 栏。",
        "恢复套件与序列编辑器中勾选框的选中视觉效果。",
        "减少应用或移除日志过滤时的卡顿。",
        "恢复原有日志行距，同时保留批量渲染优化。",
    ]),
    ("2026-12-11", [
        "Added Filter above Highlight in the log right-click menu to immediately filter by the selected text.",
    ], [
        "日志右键菜单在 Highlight 上方新增 Filter，可立即按选中文本过滤日志。",
    ]),
    ("2026-11-30", [
        "Fixed a crash that could happen when a connected serial device was unplugged: if the read thread is stuck in a driver call, the port handle is now closed by the read thread itself on exit instead of being closed from under it, and the thread objects are kept alive until they really finish.",
        "Fixed the Save toggle occasionally failing with an internal error when clicked.",
        "Filter / search box now remembers recent keywords like the send box: dropdown history, Up/Down arrow navigation, shared across main panel, extra panels and floating windows, and kept across restarts.",
    ], [
        "修复连接中的串口设备被拔出时可能导致的闪退：读线程阻塞在驱动调用时，串口句柄改由读线程退出前自行关闭，不再从运行中的线程脚下关闭句柄，线程对象保活到真正结束。",
        "修复 Save 开关点击时偶发的内部错误。",
        "过滤/搜索框新增与发送区一致的历史记忆：下拉历史、↑/↓ 方向键翻阅，主面板/额外面板/独立浮窗共享，重启后保留。",
    ]),
    ("2026-11-26", [
        "Fixed spurious long [RX(HEX)] 00 bursts: stale bytes received at wrong baudrates during Auto-Detect rescan are now purged before normal reading resumes.",
        "Added background diagnostic log for crash troubleshooting: operations, warnings and errors are saved next to the user JSON (serial_diag.log, rotating backups .1-.5, ~6MB cap; raw RX data is never saved). Unhandled exceptions and native crash stacks are also captured.",
        "New Show Raw HEX checkbox in RX Config: toggle whether binary RX segments are displayed as [RX(HEX)] lines (applies to main panel, extra panels and floating windows; saved on restart).",
        "Fixed Auto-scroll misbehaving while reading older logs: scrollbar changes caused by incoming logs no longer count as user scrolling (only wheel/keyboard/scrollbar drag toggles Auto-scroll), and the view now stays frozen on the content you are reading instead of drifting once the scrollbar reaches the top (top-line trimming is paused until you resume).",
        "File dialogs (Export Log, Save, script / Quick Commands import/export, chart export/import) now remember the last used folder across restarts; if that folder no longer exists, they fall back to the default location.",
        "Export Log now defaults to .log (with .txt also available) and remembers your last chosen format; the suggested file name follows the panel name, with spaces and other symbols replaced by '_'.",
    ], [
        "修复日志偶发大段 [RX(HEX)] 00 假数据：Auto-Detect 重扫期间以错误波特率收到的驱动积压垃圾在恢复接收前统一清空。",
        "新增后台诊断日志用于闪退排查：操作/警告/错误保存在用户 JSON 同目录（serial_diag.log，尾缀 .1-.5 循环轮转，总量约 6MB 封顶；不保存原始 RX 数据），同时捕获未处理异常与原生崩溃栈。",
        "RX Config 新增 Show Raw HEX 勾选框：控制二进制 RX 段是否以 [RX(HEX)] 行显示（主面板/额外面板/独立浮窗统一生效，重启后保留）。",
        "修复向上翻阅日志时 Auto-scroll 异常：新日志引起的滚动条变化不再被当作用户滚动（仅滚轮/按键/拖动滚动条才会切换 Auto-scroll），且翻阅期间画面冻结在正在阅读的内容，滚动条到顶后不再被迫前移（暂停顶部裁行，恢复后才继续滚动）。",
        "文件对话框（导出日志、保存、脚本/快捷指令导入导出、Chart 导出/导入）记忆上次使用的目录，重启后仍生效；目录不存在时自动回退默认位置。",
        "导出日志默认 .log（同时支持 .txt）并记忆上次选择的格式；建议文件名跟随面板名称，空格与其它符号统一替换为 '_'。",
    ]),
    ("2026-11-25", [
        "Primary Serial Log panel now has the same right-click menu as extra panels: Connect/Disconnect and Settings (rename) available on both the log area and the panel body.",
    ], [
        "主 Serial Log 面板右键菜单与额外面板对齐：日志区与面板本体均可右键 Connect/Disconnect 与 Settings（改名）。",
    ]),
    ("2026-11-18", [
        "New Update Log tab in Settings: changes grouped by date with EN/中文 toggle.",
        "Preserve firmware alignment spaces in log display (consecutive and leading spaces kept, e.g. %4u / %9u output).",
        "Clear now keeps the applied filter working on new logs instead of silently disabling it.",
        "Display settings (font family/size, word wrap, max log lines, default auto-scroll) are now saved and restored on restart; Settings OK saves immediately.",
        "Update Log now supports multi-line selection, Select All (Ctrl+A) and copy.",
    ], [
        "设置新增 Update Log 标签页：按日期分组改动要点，支持中英切换。",
        "日志显示保留固件格式化对齐空格（连续空格与行首空格不丢失，如 %4u / %9u 输出）。",
        "Clear 后保留已应用的过滤条件，新日志继续按过滤规则显示，不再静默失效。",
        "Display 设置（字体/字号、自动换行、缓冲行数、默认自动滚动）现已保存并在重启后恢复；Settings 点 OK 立即落盘。",
        "Update Log 支持跨行选中、全选（Ctrl+A）与复制。",
    ]),
    ("2026-11-17", [
        "Binary data in ASCII mode now shown as separate [RX(HEX)] lines instead of being dropped.",
        "Halved outer and center margins in full mode to enlarge the log area.",
    ], [
        "ASCII 模式下二进制数据以 [RX(HEX)] 独立行显示，不再被丢弃。",
        "完整模式外层与中央区边距减半，扩大日志区域可用空间。",
    ]),
    ("2026-10-29", [
        "Keep manual scroll position stable in large logs; auto-scroll no longer re-pins the view unexpectedly.",
    ], [
        "大日志下保持手动滚动位置稳定，自动滚动不再意外把视图钉回底部。",
    ]),
    ("2026-10-25", [
        "Serial IO moved down to core/serial_io (port enumeration, sessions); UI no longer talks to pyserial directly.",
    ], [
        "串口 IO 下沉至 core/serial_io（端口枚举、会话管理），UI 不再直接依赖 pyserial。",
    ]),
    ("2026-10-21", [
        "New Clear All toolbar button: clears main panel, extra panels and floating windows at once (visible when 2+ ports connected).",
    ], [
        "工具栏新增 Clear All 按钮：一键清空主面板、额外面板与独立浮窗日志（2 个以上串口同时连接时可见）。",
    ]),
    ("2026-10-08", [
        "Settings OK now applies immediately to live connections.",
        "Disconnect always stops running scripts and clears the RX line buffer.",
        "Send and script execution are pinned to the primary panel; extra panels use stable session IDs.",
        "Exact port-name matching on restore (COM3 no longer matches COM30); editable baudrate rebinds correctly.",
        "Persisted sidebar checkboxes and visibility are replayed on restart.",
    ], [
        "设置点击 OK 后立即应用到活动连接。",
        "断开时统一停止运行中的脚本并清空 RX 行缓冲。",
        "发送与脚本执行固定归属主面板；额外面板改用稳定会话 ID。",
        "端口恢复改精确匹配（COM3 不再误配 COM30）；波特率可编辑态正确重绑。",
        "重启时回放侧栏勾选与显隐状态。",
    ]),
    ("2026-09-30", [
        "Switch serial port directly while connected (full disconnect + reconnect).",
        "Port combo shows only the port number when collapsed; popup renders the full device description.",
        "Fixed primary panel Port being cleared after removing a log panel.",
    ], [
        "连接态支持直接切换串口（完整断开 + 重连）。",
        "串口下拉收起态仅显示端口号，弹层渲染完整设备描述。",
        "修复移除日志面板后主面板 Port 被清空的问题。",
    ]),
    ("2026-09-29", [
        "Silent hot-plug refresh of the port list; auto-disconnect with a warning when a connected port is removed.",
    ], [
        "热插拔静默刷新端口列表；已连接端口被移除时自动断开并告警。",
    ]),
    ("2026-09-19", [
        "Send history now uses MRU order: re-sending a command moves it to the front.",
    ], [
        "发送历史改为 MRU 语义：重复发送的指令移至队首。",
    ]),
    ("2026-09-15", [
        "Restart restores panel / floating-window layout and geometry only; no automatic reconnect.",
    ], [
        "重启仅恢复面板 / 浮窗布局与几何位置，不再自动回连。",
    ]),
    ("2026-09-11", [
        "Multi-port layout memory: extra embedded panels and independent windows are restored on reopen.",
        "Rename the primary panel via right-click Settings.",
        "Terminal-style Up/Down history navigation in the send box, with draft restore.",
        "Pause / Stop are mutually exclusive (last click wins) and disabled while disconnected.",
        "Sidebar configuration follows the focused panel.",
    ], [
        "多开串口记忆：重开时恢复额外内嵌面板与独立浮窗。",
        "主面板右键 Settings 支持改名。",
        "发送框支持终端式上下键历史导航，浏览前草稿可恢复。",
        "Pause / Stop 互斥（后点生效），未连接时禁用。",
        "侧栏配置跟随聚焦面板。",
    ]),
    ("2026-09-10", [
        "Unified SerialLogPanel component shared by main panel, extra panels and floating windows.",
        "Filter / highlight sync across panels; new footer toggle.",
    ], [
        "统一 SerialLogPanel 组件，主面板 / 额外面板 / 独立浮窗共用。",
        "多面板过滤 / 高亮同步；新增 Footer 开关。",
    ]),
]

class _SerialSettingsDialog(_FramelessChromeDialog):

    def __init__(self, parent=None):
        super().__init__(parent, title="SERIAL SETTINGS", icon_name="settings.svg")
        self._apply_content_style(_DLG_STYLE)
        self.setMinimumSize(720 + 108, 500 + 112)

        root = self._content
        root.setSpacing(12)

        self._tabs = QTabWidget()
        self._tabs.setUsesScrollButtons(False)
        self._tabs.tabBar().setExpanding(False)
        root.addWidget(self._tabs, 1)

        self._tabs.addTab(self._build_tab_serial(), "Serial")
        self._tabs.addTab(self._build_tab_rx(), "RX")
        self._tabs.addTab(self._build_tab_tx(), "TX")
        self._tabs.addTab(self._build_tab_log(), "Log")
        self._tabs.addTab(self._build_tab_display(), "Display")
        self._tabs.addTab(self._build_tab_auto_detect(), "Auto-Detect")
        self._tabs.addTab(self._build_tab_custom(), "Custom")
        self._tabs.addTab(self._build_tab_update_log(), "Update Log")
        self._tabs.addTab(self._build_tab_about(), "About")

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("dlgCancelBtn")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setAutoDefault(False)
        cancel_btn.setDefault(False)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)
        ok_btn = QPushButton("OK")
        ok_btn.setObjectName("dlgOkBtn")
        ok_btn.setCursor(Qt.PointingHandCursor)
        ok_btn.setAutoDefault(True)
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(ok_btn)
        root.addLayout(btn_row)

    # ---- tab: Serial ----

    def _build_tab_serial(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        layout.addWidget(self._section_title("Connection"))

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        grid.addWidget(QLabel("Port"), 0, 0)
        self.port_combo = SerialDarkComboBox()
        self.port_combo.setFixedHeight(26)
        grid.addWidget(self.port_combo, 0, 1)

        grid.addWidget(QLabel("Baudrate"), 1, 0)
        self.baud_combo = SerialDarkComboBox()
        self.baud_combo.setFixedHeight(26)
        self.baud_combo.setEditable(True)
        for br in ["921600", "1152000", "2000000", "3000000", "Custom"]:
            self.baud_combo.addItem(br)
        grid.addWidget(self.baud_combo, 1, 1)

        layout.addLayout(grid)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Advanced"))

        adv_grid = QGridLayout()
        adv_grid.setHorizontalSpacing(12)
        adv_grid.setVerticalSpacing(8)

        adv_grid.addWidget(QLabel("Data bits"), 0, 0)
        self.databit_combo = SerialDarkComboBox()
        self.databit_combo.setFixedHeight(26)
        for d in ["8", "7", "6", "5"]:
            self.databit_combo.addItem(d)
        adv_grid.addWidget(self.databit_combo, 0, 1)

        adv_grid.addWidget(QLabel("Stop bits"), 0, 2)
        self.stopbit_combo = SerialDarkComboBox()
        self.stopbit_combo.setFixedHeight(26)
        for s in ["1", "1.5", "2"]:
            self.stopbit_combo.addItem(s)
        adv_grid.addWidget(self.stopbit_combo, 0, 3)

        adv_grid.addWidget(QLabel("Parity"), 1, 0)
        self.parity_combo = SerialDarkComboBox()
        self.parity_combo.setFixedHeight(26)
        for p in ["None", "Even", "Odd", "Mark", "Space"]:
            self.parity_combo.addItem(p)
        adv_grid.addWidget(self.parity_combo, 1, 1)

        adv_grid.addWidget(QLabel("Flow Control"), 1, 2)
        self.flow_combo = SerialDarkComboBox()
        self.flow_combo.setFixedHeight(26)
        for fc in ["None", "RTS/CTS", "XON/XOFF"]:
            self.flow_combo.addItem(fc)
        adv_grid.addWidget(self.flow_combo, 1, 3)

        layout.addLayout(adv_grid)
        layout.addStretch()
        return page

    # ---- tab: RX ----

    def _build_tab_rx(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        layout.addWidget(self._section_title("Data Format"))

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("Encoding"))
        self.rx_hex_toggle = _MiniSlideToggle("ASCII", "HEX")
        row.addWidget(self.rx_hex_toggle)
        row.addStretch()
        layout.addLayout(row)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Timestamp"))

        self.show_time_cb = QCheckBox("Show timestamp (ms precision)")
        layout.addWidget(self.show_time_cb)

        self.rx_use_ntp_cb = QCheckBox("Use network time (NTP calibrated)")
        layout.addWidget(self.rx_use_ntp_cb)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Buffer"))

        buf_row = QHBoxLayout()
        buf_row.setSpacing(8)
        buf_row.addWidget(QLabel("Max lines"))
        self.rx_max_lines_spin = QSpinBox()
        self.rx_max_lines_spin.setRange(500, 500000)
        self.rx_max_lines_spin.setValue(10000)
        self.rx_max_lines_spin.setSingleStep(1000)
        self.rx_max_lines_spin.setFixedHeight(26)
        self.rx_max_lines_spin.setToolTip(
            "RX log buffer size (lines). Higher values use more memory; "
            "500000 lines is about 100-300 MB depending on line length."
        )
        buf_row.addWidget(self.rx_max_lines_spin)
        buf_row.addStretch()
        layout.addLayout(buf_row)

        layout.addStretch()
        return page

    # ---- tab: TX ----

    def _build_tab_tx(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        layout.addWidget(self._section_title("Data Format"))

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel("Encoding"))
        self.tx_hex_toggle = _MiniSlideToggle("ASCII", "HEX")
        row.addWidget(self.tx_hex_toggle)
        row.addStretch()
        layout.addLayout(row)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Line Ending"))

        ending_row = QHBoxLayout()
        ending_row.setSpacing(8)
        ending_row.addWidget(QLabel("Line ending"))
        self.ending_combo = SerialDarkComboBox()
        self.ending_combo.setFixedHeight(26)
        for label, val in [("\\r\\n", "\r\n"), ("\\n", "\n"), ("\\r", "\r"), ("\\n\\r", "\n\r"), ("None", "")]:
            self.ending_combo.addItem(label, val)
        ending_row.addWidget(self.ending_combo)
        ending_row.addStretch()
        layout.addLayout(ending_row)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Other"))

        self.show_send_cb = QCheckBox("Show sent data in log")
        layout.addWidget(self.show_send_cb)

        self.line_by_line_cb = QCheckBox("Line by Line (split by \\n for multi-line send)")
        layout.addWidget(self.line_by_line_cb)

        layout.addStretch()
        return page

    # ---- tab: Log ----

    def _build_tab_log(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        layout.addWidget(self._section_title("Log File"))

        self.log_auto_save_cb = QCheckBox("Auto save log to file")
        layout.addWidget(self.log_auto_save_cb)

        path_row = QHBoxLayout()
        path_row.setSpacing(6)
        path_row.addWidget(QLabel("Save path"))
        self.log_save_path_edit = QLineEdit()
        self.log_save_path_edit.setPlaceholderText("Select log save directory...")
        self.log_save_path_edit.setStyleSheet(
            dialog_line_edit_style(size=12, min_height=24, padding="3px 6px")
        )
        path_row.addWidget(self.log_save_path_edit, 1)
        browse_btn = QPushButton("Browse")
        browse_btn.setCursor(Qt.PointingHandCursor)
        browse_btn.setObjectName("dlgCancelBtn")
        browse_btn.setAutoDefault(False)
        browse_btn.setDefault(False)
        browse_btn.clicked.connect(self._browse_log_path)
        path_row.addWidget(browse_btn)
        layout.addLayout(path_row)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Log Level Colors"))

        color_info = QLabel(log_color_info_text())
        color_info.setStyleSheet(log_color_info_style())
        color_info.setWordWrap(True)
        layout.addWidget(color_info)

        layout.addStretch()
        return page

    # ---- tab: Display ----

    def _build_tab_display(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        layout.addWidget(self._section_title("Font"))

        font_row = QHBoxLayout()
        font_row.setSpacing(8)
        font_row.addWidget(QLabel("Font family"))
        self.display_font_combo = SerialDarkComboBox()
        self.display_font_combo.setFixedHeight(26)
        for f in ["Consolas", "Courier New", "Fira Code", "JetBrains Mono", "Cascadia Code", "Lucida Console"]:
            self.display_font_combo.addItem(f)
        font_row.addWidget(self.display_font_combo)
        font_row.addStretch()
        layout.addLayout(font_row)

        size_row = QHBoxLayout()
        size_row.setSpacing(8)
        size_row.addWidget(QLabel("Font size"))
        self.display_font_size_spin = QSpinBox()
        self.display_font_size_spin.setRange(8, 24)
        self.display_font_size_spin.setValue(11)
        self.display_font_size_spin.setFixedHeight(26)
        size_row.addWidget(self.display_font_size_spin)
        size_row.addStretch()
        layout.addLayout(size_row)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Behavior"))

        self.display_auto_scroll_cb = QCheckBox("Enable auto-scroll by default")
        self.display_auto_scroll_cb.setChecked(True)
        layout.addWidget(self.display_auto_scroll_cb)

        self.display_word_wrap_cb = QCheckBox("Word Wrap")
        self.display_word_wrap_cb.setChecked(True)
        layout.addWidget(self.display_word_wrap_cb)

        self.display_show_line_num_cb = QCheckBox("Show line numbers")
        layout.addWidget(self.display_show_line_num_cb)

        layout.addStretch()
        return page

    # ---- tab: Auto-Detect ----

    def _build_tab_auto_detect(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        layout.addWidget(self._section_title("Auto Baudrate Detection"))

        self.auto_detect_enable_cb = QCheckBox("Enable auto baudrate detection")
        layout.addWidget(self.auto_detect_enable_cb)

        self.auto_detect_runtime_cb = QCheckBox("Allow runtime auto re-detection")
        layout.addWidget(self.auto_detect_runtime_cb)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Candidate Baudrates"))

        self.auto_detect_candidates_edit = QLineEdit()
        self.auto_detect_candidates_edit.setPlaceholderText("e.g. 921600, 1152000, 2000000, 3000000")
        self.auto_detect_candidates_edit.setText(
            ", ".join(str(b) for b in AUTO_BAUD_CONFIG["candidate_baudrates"])
        )
        layout.addWidget(self.auto_detect_candidates_edit)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Thresholds"))

        thresh_grid = QGridLayout()
        thresh_grid.setHorizontalSpacing(12)
        thresh_grid.setVerticalSpacing(8)

        thresh_grid.addWidget(QLabel("Lock threshold"), 0, 0)
        self.auto_detect_lock_spin = QSpinBox()
        self.auto_detect_lock_spin.setRange(50, 100)
        self.auto_detect_lock_spin.setValue(AUTO_BAUD_CONFIG["lock_threshold"])
        self.auto_detect_lock_spin.setFixedHeight(26)
        thresh_grid.addWidget(self.auto_detect_lock_spin, 0, 1)

        thresh_grid.addWidget(QLabel("Bad threshold"), 0, 2)
        self.auto_detect_bad_spin = QSpinBox()
        self.auto_detect_bad_spin.setRange(10, 80)
        self.auto_detect_bad_spin.setValue(AUTO_BAUD_CONFIG["bad_threshold"])
        self.auto_detect_bad_spin.setFixedHeight(26)
        thresh_grid.addWidget(self.auto_detect_bad_spin, 0, 3)

        thresh_grid.addWidget(QLabel("Bad windows to suspect"), 1, 0)
        self.auto_detect_bad_windows_spin = QSpinBox()
        self.auto_detect_bad_windows_spin.setRange(1, 10)
        self.auto_detect_bad_windows_spin.setValue(AUTO_BAUD_CONFIG["bad_windows_to_suspect"])
        self.auto_detect_bad_windows_spin.setFixedHeight(26)
        thresh_grid.addWidget(self.auto_detect_bad_windows_spin, 1, 1)

        thresh_grid.addWidget(QLabel("Suspect windows to scan"), 1, 2)
        self.auto_detect_suspect_windows_spin = QSpinBox()
        self.auto_detect_suspect_windows_spin.setRange(1, 10)
        self.auto_detect_suspect_windows_spin.setValue(AUTO_BAUD_CONFIG["suspect_windows_to_scan"])
        self.auto_detect_suspect_windows_spin.setFixedHeight(26)
        thresh_grid.addWidget(self.auto_detect_suspect_windows_spin, 1, 3)

        layout.addLayout(thresh_grid)

        layout.addWidget(self._separator())
        layout.addWidget(self._section_title("Timing"))

        time_grid = QGridLayout()
        time_grid.setHorizontalSpacing(12)
        time_grid.setVerticalSpacing(8)

        time_grid.addWidget(QLabel("Monitor window (ms)"), 0, 0)
        self.auto_detect_window_ms_spin = QSpinBox()
        self.auto_detect_window_ms_spin.setRange(100, 2000)
        self.auto_detect_window_ms_spin.setValue(AUTO_BAUD_CONFIG["monitor_window_max_time_ms"])
        self.auto_detect_window_ms_spin.setFixedHeight(26)
        time_grid.addWidget(self.auto_detect_window_ms_spin, 0, 1)

        time_grid.addWidget(QLabel("Switch cooldown (ms)"), 0, 2)
        self.auto_detect_cooldown_spin = QSpinBox()
        self.auto_detect_cooldown_spin.setRange(1000, 30000)
        self.auto_detect_cooldown_spin.setSingleStep(500)
        self.auto_detect_cooldown_spin.setValue(AUTO_BAUD_CONFIG["switch_cooldown_ms"])
        self.auto_detect_cooldown_spin.setFixedHeight(26)
        time_grid.addWidget(self.auto_detect_cooldown_spin, 0, 3)

        time_grid.addWidget(QLabel("Score margin"), 1, 0)
        self.auto_detect_margin_spin = QSpinBox()
        self.auto_detect_margin_spin.setRange(5, 60)
        self.auto_detect_margin_spin.setValue(AUTO_BAUD_CONFIG["switch_score_margin"])
        self.auto_detect_margin_spin.setFixedHeight(26)
        time_grid.addWidget(self.auto_detect_margin_spin, 1, 1)

        time_grid.addWidget(QLabel("Confirm rounds"), 1, 2)
        self.auto_detect_confirm_spin = QSpinBox()
        self.auto_detect_confirm_spin.setRange(1, 5)
        self.auto_detect_confirm_spin.setValue(AUTO_BAUD_CONFIG["confirm_scan_rounds"])
        self.auto_detect_confirm_spin.setFixedHeight(26)
        time_grid.addWidget(self.auto_detect_confirm_spin, 1, 3)

        layout.addLayout(time_grid)

        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(transparent_scroll_area_style() + SERIAL_SCROLLBAR_STYLE)
        scroll.setWidget(page)
        return scroll

    # ---- tab: Custom ----

    def _build_tab_custom(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        layout.addWidget(self._section_title("Filter"))

        self.filter_auto_load_latest_cb = QCheckBox("Auto-load most recent filter")
        self.filter_auto_load_latest_cb.setChecked(True)
        self.filter_auto_load_latest_cb.setToolTip(
            "Fill the Filter input with the most recent keyword when the Filter bar opens. "
            "Press Enter to apply it."
        )
        layout.addWidget(self.filter_auto_load_latest_cb)

        layout.addStretch()
        return page

    # ---- tab: Update Log ----

    def _build_tab_update_log(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(14, 14, 14, 14)
        page_layout.setSpacing(10)

        lang_row = QHBoxLayout()
        lang_row.setSpacing(8)
        lang_row.addWidget(QLabel("Language"))
        self.update_log_lang_toggle = _MiniSlideToggle("EN", "中文")
        self.update_log_lang_toggle.toggled.connect(self._on_update_log_lang_toggled)
        lang_row.addWidget(self.update_log_lang_toggle)
        lang_row.addStretch()
        page_layout.addLayout(lang_row)

        # 单一富文本视图：支持跨行选中 / Ctrl+A 全选 / 右键复制（多 QLabel 方案只能单行选中）
        self._update_log_view = QTextEdit()
        self._update_log_view.setReadOnly(True)
        self._update_log_view.setFrameShape(QFrame.NoFrame)
        self._update_log_view.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        self._update_log_view.setStyleSheet(
            "QTextEdit { background: transparent; border: none; }" + SERIAL_SCROLLBAR_STYLE
        )
        page_layout.addWidget(self._update_log_view, 1)
        self._render_update_log("EN")
        return page

    def _render_update_log(self, lang):
        use_en = lang == "EN"
        parts = []
        for date, en_items, zh_items in _UPDATE_LOG_ENTRIES:
            rows = [
                '<tr><td><span style="font-size:13px; font-weight:800; color:#1d1d1f;">'
                f"{date}</span></td></tr>"
            ]
            for en_text, zh_text in zip(en_items, zh_items):
                text = en_text if use_en else zh_text
                rows.append(
                    '<tr><td><span style="font-size:12px; color:#4f5b6b;">'
                    f"- {text}</span></td></tr>"
                )
            parts.append(
                '<table border="0" cellpadding="6" cellspacing="0" width="100%" '
                'bgcolor="#ffffff">' + "".join(rows) + "</table>"
            )
            parts.append('<p style="font-size:5px; margin:0;">&nbsp;</p>')
        self._update_log_view.setHtml("".join(parts))

    def _on_update_log_lang_toggled(self, value):
        self._render_update_log(value)

    # ---- tab: About ----

    def _build_tab_about(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(transparent_scroll_area_style() + SERIAL_SCROLLBAR_STYLE)

        content = QWidget()
        content.setObjectName("aboutPage")
        content.setStyleSheet("""
            QWidget#aboutPage QLabel#aboutHeroTitle {
                color: #1d1d1f;
                font-size: 19px;
                font-weight: 800;
            }
            QWidget#aboutPage QLabel#aboutHeroSub {
                color: #6e6e73;
                font-size: 12px;
            }
            QWidget#aboutPage QLabel#aboutCardTitle {
                color: #4f5b6b;
                font-size: 12px;
                font-weight: 800;
            }
            QWidget#aboutPage QLabel#aboutKey {
                color: #7a8290;
                font-size: 11px;
            }
            QWidget#aboutPage QLabel#aboutValue {
                color: #263245;
                font-size: 12px;
                font-weight: 600;
            }
            QWidget#aboutPage QLabel#aboutResetHint {
                color: #5d6675;
                font-size: 12px;
                line-height: 1.35;
            }
        """)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        about_info = {}
        parent = self.parent()
        if parent is not None and hasattr(parent, "_sc_about_info"):
            about_info = parent._sc_about_info()

        hero = QFrame()
        hero.setObjectName("scSectionCard")
        hero.setStyleSheet(section_card_style())
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(16, 14, 16, 14)
        hero_layout.setSpacing(5)

        title = QLabel(about_info.get("Application", "KK Serial Console"))
        title.setObjectName("aboutHeroTitle")
        hero_layout.addWidget(title)

        subtitle = QLabel(
            f"App v{about_info.get('Version', '0.0.0')}  |  "
            f"Module v{about_info.get('Module version', '0.0.0')}  |  "
            f"Author: {about_info.get('Author', 'KK_Lab Team')}"
        )
        subtitle.setObjectName("aboutHeroSub")
        hero_layout.addWidget(subtitle)
        layout.addWidget(hero)

        info_card = QFrame()
        info_card.setObjectName("scSectionCard")
        info_card.setStyleSheet(section_card_style())
        info_layout = QVBoxLayout(info_card)
        info_layout.setContentsMargins(14, 12, 14, 12)
        info_layout.setSpacing(9)

        info_title = QLabel("Software Information")
        info_title.setObjectName("aboutCardTitle")
        info_layout.addWidget(info_title)

        info_grid = QGridLayout()
        info_grid.setHorizontalSpacing(14)
        info_grid.setVerticalSpacing(7)
        display_items = [
            ("Config schema", about_info.get("Config schema", "")),
            ("Quick Commands", about_info.get("Quick Commands", "0")),
            ("Runtime mode", about_info.get("Runtime mode", "")),
            ("Primary screen", about_info.get("Primary screen", "")),
        ]
        for row, (key, value) in enumerate(display_items):
            key_label = QLabel(key)
            key_label.setObjectName("aboutKey")
            info_grid.addWidget(key_label, row, 0)

            value_label = QLabel(str(value))
            value_label.setObjectName("aboutValue")
            value_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            info_grid.addWidget(value_label, row, 1)
        info_grid.setColumnStretch(1, 1)
        info_layout.addLayout(info_grid)
        layout.addWidget(info_card)

        config_card = QFrame()
        config_card.setObjectName("scSectionCard")
        config_card.setStyleSheet(section_card_style())
        config_layout = QVBoxLayout(config_card)
        config_layout.setContentsMargins(14, 12, 14, 12)
        config_layout.setSpacing(9)

        config_title = QLabel("User Configuration")
        config_title.setObjectName("aboutCardTitle")
        config_layout.addWidget(config_title)

        for key, value in (
            ("JSON file", about_info.get("Config file", "")),
            ("Directory", about_info.get("Config directory", "")),
        ):
            key_label = QLabel(key)
            key_label.setObjectName("aboutKey")
            config_layout.addWidget(key_label)

            path_edit = QLineEdit(str(value))
            path_edit.setReadOnly(True)
            path_edit.setCursorPosition(0)
            path_edit.setStyleSheet(dialog_line_edit_style(size=11, min_height=22, padding="3px 7px"))
            path_edit.setFixedHeight(28)
            config_layout.addWidget(path_edit)
            config_layout.addSpacing(4)

        reset_info = QLabel(
            "Reset restores Serial, RX/TX, display, custom, history, and window settings to defaults. "
            "Quick Commands are kept unchanged."
        )
        reset_info.setObjectName("aboutResetHint")
        reset_info.setWordWrap(True)
        config_layout.addWidget(reset_info)

        reset_btn = QPushButton("Reset User JSON...")
        reset_btn.setObjectName("dlgCancelBtn")
        reset_btn.setCursor(Qt.PointingHandCursor)
        reset_btn.setAutoDefault(False)
        reset_btn.setDefault(False)
        reset_btn.clicked.connect(self._on_reset_user_json_clicked)

        reset_row = QHBoxLayout()
        reset_row.addWidget(reset_btn)
        reset_row.addStretch()
        config_layout.addLayout(reset_row)

        layout.addWidget(config_card)

        layout.addStretch()
        scroll.setWidget(content)
        return scroll

    # ---- helpers ----

    def _on_reset_user_json_clicked(self):
        parent = self.parent()
        if parent is not None and hasattr(parent, "_sc_reset_user_config_keep_quick_commands"):
            if parent._sc_reset_user_config_keep_quick_commands(self):
                self.reject()

    def _browse_log_path(self):
        current = self.log_save_path_edit.text().strip()
        if not current or not os.path.isdir(current):
            current = last_dir("save_log", current)
        path = QFileDialog.getExistingDirectory(self, "Select Log Save Directory", current)
        if path:
            self.log_save_path_edit.setText(path)
            remember_dir("save_log", path)

    @staticmethod
    def _section_title(text):
        lbl = QLabel(text)
        lbl.setObjectName("dlgSectionTitle")
        return lbl

    @staticmethod
    def _separator():
        sep = QFrame()
        sep.setObjectName("dlgSep")
        sep.setFrameShape(QFrame.HLine)
        sep.setFixedHeight(1)
        return sep
