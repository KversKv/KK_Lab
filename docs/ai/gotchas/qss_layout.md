# 03 坑点 · QSS / 布局 / 控件（§N 索引见 [03_GOTCHAS.md](../03_GOTCHAS.md)）

> 📌 何时读我：改 QSS / `ui/styles/` / `ui/theme/`、控件高度、SVG 图标、容器与导航布局时。
> §N 编号全局稳定、**永不重排**；跨文件引用一律写 `03§N`。
> 本文件是 [03_GOTCHAS.md](../03_GOTCHAS.md) 索引登记的分域正文，坑点唯一事实源。

---

## 4. `HoverFixStyle`

`QProxyStyle` 子类统一给 `QWidget` 打开 `Qt.WA_Hover`，解决 Fusion 风格下 `:hover` 伪类在部分控件失效的问题。替换 QStyle 时注意保留。

## 23. SVG 图标禁止使用 `QPixmap.setDevicePixelRatio()`

**现象**：在 DPR > 1 的高 DPI 屏幕上，通过 `QPixmap(px_size, px_size)` + `setDevicePixelRatio(dpr)` 渲染的 SVG 图标在 `QLabel.setPixmap()` 或 `QIcon` 中只显示左上角一部分（被放大裁剪）。

**根因**：当前 PySide6 版本中，`QLabel` 和 `QIcon` 在渲染带 DPR 标记的 pixmap 时，不能正确识别 `devicePixelRatio` 标记——会把物理像素大小（如 24×24）直接当作逻辑像素大小来显示，在逻辑大小为 16×16 的 label 中只能看到左上 16×16 部分。

**规则**：

- 渲染 SVG 到 `QPixmap` 时，**直接用逻辑大小** `QPixmap(size, size)` 创建，**不要** `setDevicePixelRatio`。
- Qt 的 High DPI 缩放系统会在底层自动处理设备像素映射。
- `QSvgRenderer.render(painter)` 无参数版本即可填满整个 pixmap。
- `CompositionMode_SourceIn` + `fillRect(pixmap.rect(), color)` 实现着色。

**正确模式**：

```python
pixmap = QPixmap(size, size)
pixmap.fill(Qt.transparent)
painter = QPainter(pixmap)
painter.setRenderHint(QPainter.Antialiasing)
painter.setRenderHint(QPainter.SmoothPixmapTransform)
renderer.render(painter)
painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
painter.fillRect(pixmap.rect(), QColor(color))
painter.end()
```

**错误模式（禁止）**：

```python
px_size = int(size * dpr)
pixmap = QPixmap(px_size, px_size)
pixmap.setDevicePixelRatio(dpr)  # ← 禁止
```

**参考实现**：[icon_utils.py](../../../ui/utils/icon_utils.py)

## 24. `get_page_base_qss()` 禁止全局 `min-height`

**现象**：使用 `get_page_base_qss()` 的页面中，嵌入的模块面板（如 N6705C 连接面板）内的 QComboBox / QPushButton 被强制拉高，挤占了 `setSpacing()` 定义的布局间距，视觉上"完全没有间距"。而同一模块面板单独运行时间距正常。

**根因**：`get_page_base_qss()` 曾定义全局 `QPushButton { min-height: 32px; }` / `QComboBox { min-height: 28px; }`。Qt QSS 中，父 widget 的 stylesheet 的 `min-height` 属性会级联覆盖子 widget 的 `setFixedHeight()` / `setMinimumHeight()` 代码设置。

**规则**：

- `get_page_base_qss()` 中**不允许**定义全局 `min-height`（QLineEdit / QPushButton / QComboBox / QSpinBox）。
- 需要标准高度的控件，应在各页面的 `page_extra` 中为**特定 objectName** 设置 `min-height`（如 `QPushButton#smallActionBtn { min-height: 28px; }`）。
- 通用控件的高度由代码中 `setFixedHeight()` / `setMinimumHeight()` 精确控制。

**参考实现**：[page_styles.py](../../../ui/styles/page_styles.py)

### 24.1 可复用控件嵌入页面时的高度治理（DarkComboBox 实战）

**现象**：`DarkComboBox` 在不同页面/位置表现不一致——同一控件在 `vmin_hunter_ui.py` 的 MCU PWR / N6705C 区域被压扁成几像素的细条，而 UART 区域与其它页面（如 `pmu_dcdc_efficiency.py`）正常。规律是：**设了 `setFixedHeight()` 的 combo 正常；没设的被压扁或被撑高。**

**根因（三处高度来源互相打架）**：

1. 页面父级 QSS 的裸类型选择器 `QComboBox { min-height; padding }` 会**级联穿透**到嵌套模块内部的每个 combo。
2. 可复用控件 `DarkComboBox` 自身 QSS 若用**相同特异度**的 `QComboBox` 选择器，Qt 中**祖先 stylesheet 优先**，子控件写的值反而不生效（见 #24 现象）。
3. `min-height` 与上下 `padding` 会**叠加进最终高度**：`min-height:24 + padding:4+4 ≈ 32px`，造成"过高"；把自身 `min-height` 删成 0 又失去兜底，没设 `setFixedHeight` 的 combo 被压扁。

**业内正确做法（控件高度治理三原则）**：

- **单一权威来源**：一个控件的高度不要同时由"父级 QSS min-height + 自身 QSS padding + 代码 setFixedHeight"三方决定，必混乱。
- **可复用控件必须自洽**：通用控件（如 `DarkComboBox`）应在**自身 QSS** 中用**足够高特异度的选择器**（ID 选择器 `QComboBox#objectName`，特异度 `(0,1,0,0)` > 类型选择器 `(0,0,0,1)`）钉死 `min-height` / `padding` / `border`，**绝不依赖父页面恰好给了 min-height 才长得对**。
- **特异度只决定"谁的值生效"，不决定"值设多少"**：用 ID 选择器反超父级后，还要把 `min-height` 设为标准值（本项目 = **22px**），并把上下 `padding` 收到 **2px**，避免叠加过高。需要特殊高度的场景（如要与按钮/开关精确对齐）再由调用处 `setFixedHeight()` 指定。

**本项目落地（基准值）**：

- `DarkComboBox` 全局标准高度 = `min-height: 22px` + 上下 `padding: 2px`，且选择器用 `QComboBox#darkCombo_<id>`（实例唯一 objectName）。见 [dark_combobox.py](../../../ui/widgets/dark_combobox.py)。
- MCU IO 模块的 combo / 按钮 / 开关统一走常量 `MCU_IO_BTN_HEIGHT = 22`，一处改动全局对齐。见 [mcu_io_module_frame.py](../../../ui/modules/mcu_io_module_frame.py)。
- 页面父级 QSS 仍**禁止**用裸 `QComboBox { min-height }`（见 #24 规则）；可复用控件靠自身 ID 选择器自洽，二者配合才稳。

## 25. Tab 状态样式的盒模型必须一致

**现象**：`power_analyzer_analyser_ui.py` 中，连接 N6705C 后切换通道标签到 CH4，页面内容会向上偏移几个像素，底部控件看起来被牵动；CH1~CH3 切换不明显。

**根因**：通道标签使用 `QPushButton` 模拟 tab，`checked` 与未选中状态的 QSS 盒模型不一致：

- active 状态使用更小的垂直 `padding`；
- active 状态使用 `border-bottom: none`，比未选中状态少 1px border；
- Qt 会按当前样式重新计算 `sizeHint()`，最后一个 tab（CH4）激活时更容易暴露为整体上移。

**规则**：

- 用 `QPushButton` / 自绘控件模拟 tab 时，active / inactive / disabled 状态必须保持一致的 `padding`、`border` 宽度与 `margin`。
- 需要做"选中 tab 与内容区连成一体"的视觉效果时，不要用 `border-bottom: none`；改用 `border-bottom: 1px solid <内容区背景色>`。
- 不要为了修这种几像素跳动而全局固定父区域或底部控件高度，否则容易造成页面底部控件截断。

**参考实现**：[power_analyzer_analyser_ui.py:_build_channel_tab_style](../../../ui/pages/power_analyzer/power_analyzer_analyser_ui.py)

## 29. Card `cardContent` 的 `border-top` 被 `border-radius` clip path 裁成圆角（高频视觉坑）

**现象**：`Card`（`QFrame#Card`）设了 `border-radius: $radius_lg`，其内容区 `QFrame#cardContent` 用 `border-top: 1px solid $border_subtle` 画 header 下方分割线。预期分割线两端直角，实际两端呈渐变抗锯齿圆角（像素分析：左端 x=299~301、右端 x=1106~1108 颜色从 `card_bg` 渐变到 `border_subtle`），视觉上像"分割线两端被磨圆"。

**根因**：Qt QStyleSheet 实现 `border-radius` 时，会把控件（含其子控件绘制区域）clip 成圆角矩形。`cardContent` 的 `border-top` 是 `cardContent` 自身边框，贯穿 `cardContent` 全宽（紧贴 `Card` 内宽），其两端落在 `Card` 圆角弧线的 clip path 边界上，被 clip path 裁剪 + 抗锯齿，产生渐变圆角效果。即便 `cardContent` 的 y 已在 `Card` 直边段（y > radius），`border-top` 作为 `cardContent` 自身边框仍会被父级 clip path 影响。

**修复**：去掉 `cardContent` 的 `border-top`，改用独立的 separator widget 画分割线：

- [card.py](../../../ui/widgets/card.py#L63-L82)：在 `content_layout` 顶部加 `QFrame#cardSeparator`（`setFixedHeight(1)`），`content_layout` margins `(10, 0, 10, 10)`，separator 后 `addSpacing(7)` 保持原视觉间距。
- [controls.qss](../../../ui/theme/qss/controls.qss#L318-L329)：`QFrame#cardContent { border: none; }`；新增 `QFrame#cardSeparator { background-color: $border_subtle; border: none; margin: 0; }`。

separator 是 `content_layout` 内的独立 widget，受其 margins 缩进（左右各 10px），两端悬空在 `Card` 圆角外框内侧的"直边段"区域，是纯净的 1px 直角横线（像素验证：左端 x=30→x=31 从 `card_bg` 直接切换到 `border_subtle`，无渐变）。

**规则**：

- **凡是在带 `border-radius` 的容器（`Card` / 圆角 `QFrame`）内部画贯穿宽度的横线/分割线，禁止用子控件的 `border-top` / `border-bottom`**——会被父级 clip path 裁成圆角。必须用独立的 separator widget（`QFrame` + `setFixedHeight(1)` + `background-color`），并让 separator 受容器内 layout 的 margins 缩进，两端不与圆角弧线相接。
- **若需分割线横贯容器全宽（两端贴边框）**：separator 不能放在带 margins 的内层 layout 里，需用 `paintEvent` 自绘（`QPainter.drawLine` 从 `x=radius` 到 `x=width-radius`，跳过圆角弧线区域），或把 separator 直接挂在容器根 layout（margins=0）且 y 落在直边段（y > radius 且 y < height-radius）。单纯 `border-top` 方案不可行。
- 排查"分割线两端圆角"先用 PIL 读渲染图像素，确认两端是否有颜色渐变（抗锯齿）——有渐变即是被 clip path 裁剪。

## 30. 祖先裸选择器 QSS 级联"补全"控件 padding，撑高单元格内控件（表格行内控件变形）

**现象**：模块/页面**独立运行**（自带 Demo 入口）时表格行内控件正常，**嵌入 MainWindow** 后同行控件被纵向拉伸、超出表格行高（如 IIC 模块 `BitsTable` 的 Val 列 bit 按钮圆角框上下顶破行边界，行高仍 30px 但按钮被撑成 36px 被裁切）。

**根因**：Qt 样式表对**同优先级**选择器是**属性级合并（cascade）**，而非"谁近谁全赢"。当控件自身 QSS（如 `QPushButton { min-height:22px; max-height:22px }`，作用域=该按钮自身）只声明了 `min/max-height` 却没声明 `padding`，而祖先链上存在**同优先级**的裸选择器规则（如 MainWindow 的 `QPushButton { padding: 6px 12px }`，[main_window.py `_setup_style`](../../../ui/main_window.py#L445)），未声明的 `padding` 会被祖先规则**补全合并**进最终渲染属性。结果控件总高 = 自身 `max-height`(24) + 祖先 `padding`(上下 12) = 36px，撑破表格行。独立运行时无祖先 QSS，故正常。

**实测**（`BitsTable` 8bit 行，Fusion）：
- 独立：按钮 24px、行高 30px；
- 嵌入 MainWindow：按钮 36px（24+6+6）、行高仍 30px → 裁切；
- 控件自身 QSS 补 `padding:0` 后恢复 24px。

**修复**：可复用控件的**自身 QSS 必须盒模型自洽**——凡钉了 `min/max-height` 的控件，同一条规则里**显式声明 `padding`**（紧凑控件用 `padding:0`），不要假设祖先不会注入 padding。参见 [i2c_styles.py `_bit_val_style`](../../../ui/modules/IIC_Module/i2c_styles.py#L76)（已补 `padding:0px`）。

**规则**：

- 这是 §24.1「控件高度自洽」的**具体机制**：问题不只是 `min-height` 被覆盖，更是 `padding` 等未声明属性被祖先**合并补全**。控件 QSS 里 `min/max-height` 与 `padding` 必须**成对写全**。
- 排查"嵌入后表格行内控件变形/撑高"：先量控件 `sizeHint().height()`，若大于 `max-height` 即被祖先 padding 补全；在控件自身 QSS 补 `padding:0`（或目标值）即可。
- **禁止**反过来在页面/MainWindow 侧加全局豁免或改共享常量——会影响其它页面；只在**出问题的控件自身 QSS** 内补全盒模型属性。
- 易中招的控件：`QTableWidget.setCellWidget` 放进单元格的 `QPushButton` / `QComboBox` / `QSpinBox`（这类控件常以自身 `setStyleSheet` 钉高，且行高由 `verticalHeader` 钉死，padding 一多就破行）。

## 31. 共享控件 `setVisible` 在 `addWidget` 前调用 → 构造期独立小窗闪现（standalone 运行高频坑）

**现象**：页面 standalone 运行（`python ui\pages\xxx.py`）时，主窗弹出前会先闪过几个几乎全白的小窗口（尺寸常为 12×12 / 24×12 / 256×192），一闪即逝。嵌入 `MainWindow` 内运行时无此现象。

**根因**：Qt 机制——**无 parent 的控件调 `setVisible(True)` 会立即成为独立顶层窗口（`isWindow()==True`）并 `Show`**。共享控件在构造期把 `setVisible(...)` 用在尚未挂到任何 layout（或 layout 本身无 parent widget）的子控件上，子控件 parent=None → 短暂成为独立顶层窗闪现，直到后续 `addWidget` 把它 reparent 进父 widget 才隐藏。

典型错误顺序（[form.py](../../../ui/widgets/form.py) `FormRow.__init__` 修复前）：

```python
line = QHBoxLayout()              # ← layout 无 parent widget
self._unit = QLabel(unit)
self._unit.setVisible(bool(unit)) # ← QLabel parent=None → 独立顶层窗 Show！
line.addWidget(self._unit)        # ← 此时才 reparent，但已闪过一次
root.addLayout(line)              # ← line 才挂到 root（self）
```

**修复**：调换顺序——**先让子布局挂到父 widget（`root.addLayout(line)`），再 `addWidget`（设子控件 parent），最后 `setVisible`**：

```python
line = QHBoxLayout()
root.addLayout(line)              # ← 先让 line 有 parent widget=self
self._unit = QLabel(unit)
line.addWidget(self._unit)        # ← addWidget 时 QLabel parent=self
self._unit.setVisible(bool(unit)) # ← 此时已有 parent，不再独立成窗
```

**要点**：

- `QHBoxLayout`/`QVBoxLayout` 本身**不是 widget**，`layout.addWidget(child)` 是否设 `child` 的 parent，取决于 layout 有没有 parent widget——没有时 `child.parent()==None`。故**先 `parent_layout.addLayout(child_layout)` 把子布局挂到有 parent widget 的祖先 layout，再在子布局上 `addWidget`**。
- 同理 `QStackedLayout`：必须先 `root.addLayout(self._stack, 1)` 挂到父，再 `addWidget(view)`，否则 `setCurrentWidget` 触发的 `Show` 会让无 parent 的子控件独立成窗（[result_table.py](../../../ui/widgets/result_table.py)）。
- `EmptyState` 的 `self._hint.setVisible(bool(hint))` 同坑（[empty_state.py](../../../ui/widgets/empty_state.py)）——`lay.addWidget(self._hint)` 须在 `setVisible` 之前。
- 嵌入 `MainWindow` 运行时不闪，是因为主窗已 `show`，子控件 reparent 时 Qt 不会把它们当独立顶层窗单独 `Show`；standalone 下页面构造发生在 `app.exec()` 之前，无主窗兜底，每个无 parent 的 `setVisible(True)` 都会真正弹独立窗。

**DEBUG 方式**（捕获短命窗口的标准手段，比 `topLevelWidgets()` 快照更准）：

```python
class _WinFilter(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Show and obj.isWindow():
            traceback.print_stack()  # 打印调用栈定位 setVisible 来源
        return False
app.installEventFilter(_WinFilter())
```

事件过滤器能捕获每个 `Show` 事件瞬间（含短命窗口），不会漏；`topLevelWidgets()` 快照受采样间隔限制，短命窗口易漏。

### 31.1 standalone `__main__` 块须复刻 `MainWindow._setup_style()` 的深色 palette（页面发白）

**现象**：页面 standalone 运行后样式异常——未设 QSS 的控件（含顶层 `QWidget` 背景）回落默认浅色，页面整体发白；而嵌入 `MainWindow` 内样式正常。

**根因**：`MainWindow._setup_style()` 在构造时设了深色 `QPalette`（Window `#020618` / Text `#c8c8c8` / Button `#32353a` 等）+ `QFont("Segoe UI", 9)`，app 级兜底；页面/控件级 QSS 只覆盖部分属性，未覆盖的回落 app palette。standalone `__main__` 块若只 `app.setStyle("Fusion")` 而不设 palette，未覆盖 QSS 的控件就回落系统默认浅色 → 发白。

**修复**：standalone `__main__` 块复刻 `main.py` + `MainWindow._setup_style()` 的 app 级初始化（[module_test_ui.py](../../../ui/pages/module_test/module_test_ui.py#L184-L231)）：

1. `configure_high_dpi()`（须在 `QApplication` 之前）
2. `app.setStyle("Fusion")`
3. `app.setPalette(深色 QPalette)`——色值逐字复刻 `MainWindow._setup_style`
4. `app.setFont(QFont("Segoe UI", 9))`
5. `app.setStyleSheet(QToolTip 深底 QSS)`——复刻 `main.py:101`（QToolTip 是顶级窗口，不继承 palette）

**规则**：凡带 `__main__` 块的页面/模组 standalone 运行后样式异常（发白/控件变形），先检查是否复刻了 `MainWindow._setup_style` 的 app 级 palette + font；与 §30（祖先 QSS 补全）是两类不同机制——§30 是 QSS 级联问题，本节是 palette 缺失问题。

## 34. 隐藏子面板后 `resize()` 被旧布局 minimum 顶回（紧凑/小窗视图切换）

**现象**：主窗口"紧凑视图"（隐藏大量子面板后把窗口 `resize` 到小尺寸）不生效——宽度正常变化，高度几乎保持原值（如 900 → 897），且 `QTimer.singleShot(0)` 里二次 `resize`、`layout().activate()`、`QApplication.processEvents()` 均救不回来。

**根因**：`widget.hide()` 只把布局标脏，**`QLayout` 的 minimumSize 缓存要等下一轮 posted 布局事件（LayoutRequest）处理后才刷新**（实测 0ms 时 min 仍为旧值 ~897，30ms 后才变 331）。窗口 `resize()` 到低于旧 minimum 的尺寸时，Qt 同步把窗口顶回旧 minimum。`singleShot(0)` 与 `processEvents()` 都可能赶在缓存刷新之前执行，白干。

**修复**：用 `setFixedSize(w, h)` **同步钉死**目标尺寸（显式 min/max 优先于布局计算值，立即生效）；退出紧凑视图时 `setMinimumSize(*_MIN_WINDOW_SIZE)`（原为 `(0, 0)`，现还原全局最小约束 966×640）+ `setMaximumSize(16777215, 16777215)`（`QWIDGETSIZE_MAX`）解除固定尺寸，再 `restoreGeometry`。

**固定尺寸 → 自适应**：钉死的过渡尺寸若偏大（如固定 460 但内容只需 331）会留底部空白；在 posted LayoutRequest 处理完后再 `_fit_compact_size()`（实测 80ms 延迟足够）。Suite 场景的 `QStackedWidget` 会把隐藏 Datalog 页计入窗口级 hint，且旧 `sizeHint()` 可能保持切换前尺寸，故不能直接用窗口 `sizeHint()` / `minimumSizeHint()` 决定紧凑尺寸；应按当前可见 Analyser 的 `minimumSizeHint()` 与实际尺寸的差值修正窗口（`new = current + hint - actual`），宽度保留紧凑下限。这样只按可见 Quick Setup 收缩（约 220～230px），且当前页不被裁切。

**要点**：

- 若需要保留用户拖拽调窗能力，退而求其次可用**两级延迟**（`singleShot(0)` + `singleShot(60)`，第二级在缓存刷新后必然生效）；代价是窗口先大后小跳一下。
- 退出约束时注意**清掉同帧内其它 `setGeometry` 记忆**（如 `_restore_page_switch_geometry` 的切页 geometry 快照），否则切页恢复会用紧凑尺寸覆盖还原尺寸（紧凑态下程序切页场景，见 [main_window.py](../../../ui/main_window.py) `_on_compact_view_toggled`）。
- 参考实现：[main_window.py](../../../ui/main_window.py) `_COMPACT_VIEW_SIZE` / `_on_compact_view_toggled` / `_fit_compact_size`（2026-09，N6705C Quick Setup 最小视图）；冒烟脚本 [tests/diag_compact_view.py](../../../tests/diag_compact_view.py)。
- 相关坑：**默认首页（N6705C）装载早于 `top_bar` 创建**，挂在 `_fade_in_widget` 的按钮可见性同步会因 `top_bar is None` 跳过且再无触发——初始化序列里 `top_bar` 创建后须补一次显式同步（`_sync_compact_view_button`）。

## 35. QLabel 的 QSS `padding` 动态重 polish 后与尺寸约束失同步（分组标题被裁）

**现象**：left_nav 分组标题用 QSS `min-height == max-height` 钉高、`padding-top` 充当组间距，并按窗口密度经 `setProperty("density")` + `unpolish/polish` 切档。切到 dense 后标题文字几乎不可见——实测标题总高 24px 但 `contentsRect()` 仅 2px。

**根因**：QLabel 的 QSS `padding` 会在 polish 时物化进 `QWidget::contentsMargins`；动态属性切换重 polish 后，**min/max 尺寸约束按新规则（dense padding 8）更新，而 `contentsMargins` 仍按旧值（comfortable padding 20）扣减**，总高 24 − 旧 padding 22 = 2px 内容区。跨规则用 `padding` 简写整体覆盖亦非可靠路径（实测无效）。

**修复**：**随密度变化的东西别放 QSS padding**。组间距改由布局内 `QSpacerItem` 承担（`_apply_density` 里 `changeSize` + 布局 `invalidate`），标题 QSS 仅保留恒定的 `min/max-height: 14px` 与 `padding: 0px 4px`。导航按钮不受影响：其 QSS `padding: 0` 恒定，且文字区由内部 layout 提供、不经 `contentsRect`。

**要点**：

- 经验法则：动态属性（`[density="..."]` 类）驱动的 QSS 变体中，`min/max-height` 切档可靠；**`padding` 切档对 QLabel 不可靠**（尺寸路径与 contentsMargins 路径可能各自解析）。
- 参考实现：[nav_controller.py](../../../ui/nav_controller.py) `_LEFT_NAV_QSS` / `_add_group_title` / `_apply_density`；回归断言见 [tests/test_nav_layout_smoke.py](../../../tests/test_nav_layout_smoke.py)（dense 下标题内容区 ≥12px）。

## 36. `QLineEdit.addAction` 内嵌图标必须按 16px 渲染（小尺寸放大发虚）

**现象**：搜索框 `addAction(icon, LeadingPosition)` 内嵌的放大镜 SVG 模糊发虚，同页其它 SVG（QSS `image:` 渲染）却清晰；DPR=1 也复现，与高 DPI 无关。

**根因**：Qt6 中 `QLineEdit` action 按钮（`QLineEditIconButton`）`iconSize` 固定 **16×16**（实测 Fusion/Windows 一致）；`tinted_svg_icon(path, color, 14)` 只提供 14px pixmap，绘制时 14→16 放大插值 → 模糊。不是 §23 的 DPR 问题。

**规则**：

- 塞进 `QLineEdit.addAction` 的图标渲染尺寸一律取 **16**，勿凭视觉估 12/14；其它入口（`QPushButton.setIcon`、delegate `paint`）按各自实际 iconSize/绘制矩形取同名尺寸。
- 与 §23 一致：仍按逻辑大小渲染，禁 `setDevicePixelRatio`。
- 存量同坑：`execution_logs_module_frame` 日志搜索框用 12px，修复时按此规则改 16。

**参考**：[test_plan_panel.py](../../../ui/pages/module_test/_sections/test_plan_panel.py) 搜索框（14→16 修复点）。

## 37. pyqtgraph 可拖拽 GraphicsItem 禁用 `ItemIsMovable`（吞右键/破坏 scene 点击分发）

**现象**：给 `pg.TextItem` 加 `ItemIsMovable` 实现拖拽后，右键点在该 item 上时 `scene().sigMouseClicked` 不发射，挂在 signal 上的右键菜单成了死代码；左键拖拽却正常。

**根因**：`ItemIsMovable` 使 Qt 层 `QGraphicsItem::mousePressEvent` 连**右键按下也 accept** 并成为 mouseGrabber（实测 PySide6），release 直接给 grabber → `GraphicsScene.mouseReleaseEvent` 因 `mouseGrabberItem() is not None` 不生成 `MouseClickEvent` → `sigMouseClicked` 静默丢失。

**规则**：

- pyqtgraph item 的拖拽/点击一律走其原生分发：`hoverEvent` 里 `ev.acceptDrags(Qt.LeftButton)` 注册拖拽意愿 + `mouseDragEvent`（`isStart/buttonDownPos/isFinish` 三段式，参照 `InfiniteLine`）+ `mouseClickEvent`（任意按钮右键菜单在此 accept）。
- `mouseClickEvent` 里 `menu.exec()` 弹模态菜单是安全既有模式（同 `InfiniteLine.sigClicked` 链）；注意 `ev.screenPos()` 返回 `pg.Point`（QPointF 子类），`QMenu.exec` 只接受 `QPoint`，须先 `QPoint(int(sp.x()), int(sp.y()))` 转换，否则抛 `TypeError: wrong argument types`。
- 页面若对 ViewBox 挂了 `eventFilter` 抢左键（如通道拖拽/marker 拖拽），须先 hit-test 自定义 item 并放行，否则两套拖拽逻辑打架。

**参考**：[power_analyzer_datalog_ui.py](../../../ui/pages/power_analyzer/power_analyzer_datalog_ui.py) `PairAnnotationItem`。

## 38. 无边框主窗最大化→还原后标题栏顶部白条（WM_NCCALCSIZE 时序坑）

**现象**：`Qt.Window` + `WM_NCCALCSIZE` 返 0 的自绘标题栏方案下，最大化再点还原后，标题栏顶部出现一条白色横条，持续到下次 resize 才消失。

**根因**：`WM_NCCALCSIZE` 在窗口状态切换途中**先于** Qt 处理 `WM_WINDOWPOSCHANGED`（Qt 此刻才更新 windowState），故处理器里 `self.isMaximized()` 读到的是迁移前旧值：还原时仍为 `True`，把最大化专用的客户区内缩误套到还原后的普通窗口上 → 顶部多出非客户区，被系统按类背景刷成白色。该错误内缩随窗口保留，直到下一次 NCCALCSIZE。

**修复**：`changeEvent(WindowStateChange)` 里补 `SetWindowPos(..., SWP_FRAMECHANGED | NOMOVE | NOSIZE | NOZORDER | NOACTIVATE)`（封装 `_refresh_nc_frame()`）：状态落定后重发 `WM_NCCALCSIZE`，同一处理器用已定案的 `isMaximized()` 重算，错误内缩立即撤销。最大化方向同理（先漏加内缩，刷新后补上），终态与原逻辑一致。

**规则**：

- **禁在 `nativeEvent` 的 `WM_NCCALCSIZE` 处理器里调 `self.winId()`**：该消息在窗口创建期即到达，`winId()` 会强制原生创建、与进行中的创建流程重入 → access violation 启动即崩（faulthandler 抓到 `Windows fatal exception: access violation`）。
- **慎在创建期消息上下文里用 ctypes 调 Win32 查询函数**：本次在 NCCALCSIZE 里调 `user32.IsZoomed` 同样引发启动崩溃/处理异常（异常逃出 nativeEvent 后该消息走默认处理 → 系统标题栏整个出现，看似"被改成系统标题栏"）。状态判定等逻辑尽量留在 Qt 事件侧（changeEvent），nativeEvent 里只用消息自带数据。
- 重发 NCCALCSIZE 用 `SWP_FRAMECHANGED`，须在 Qt 事件上下文（如 changeEvent）里调，而非 nativeEvent 内。

**参考**：[main_window.py](../../../ui/main_window.py) `nativeEvent` / `_refresh_nc_frame`。

## 45. Tab 容器一次性构建全部子页 → 首次导航卡顿数秒（Windows 真机）

**现象**：PMU Test 首次进入（侧边栏直点任一子项）卡顿数秒；offscreen 平台复现不明显（构造 ~1.9s vs 真机 ~5.5s）。

**根因**：两层叠加——① Windows 真机进程内**首个大型样式化控件树的 polish/渲染**（典型落点 `ExecutionLogsFrame.wrap_with` 的 `QSplitter.addWidget`，实测单次 ~2.15s）是一次性成本，被第一个构建的页面吸收；② `PMUTestUI._create_layout` 曾一次性构建全部 8 个子页（含两个 GPADC 级重型页），把所有一次性成本 + 全量构造都压在首次导航上。

**规则**：

- 隐藏 tabBar 的 Tab 容器子页一律**懒加载**：占位 `QWidget()` 占槽位，`set_current_test` 经 `_ensure_subpage` 首次选中才构建并 `removeTab/insertTab` 原位替换（保持索引/标签不变），信号连接与仪器同步随构建执行；未构建子页属性为 `None`，`get_test_config` 等分发接口对 `None` 降级（范式见 [pmu_test_ui.py](../../../ui/pages/pmu_test/pmu_test_ui.py)）。已铺开：pmu_test / charger_test / consumption_test / vmin_hunter；module_test 为 `QStackedWidget` 变体（`removeWidget/insertWidget` 替换期间必须 `blockSignals` 防索引平移误触发 `currentChanged`→CommandBar 误绑占位页）。容器构造时先建默认子页，`set_current_test(selected)` 再建目标页——直选非默认子页首进会建 2 页，属预期。
- 性能排查须区分**真机 vs offscreen**：offscreen 无真实 polish/字体/主题初始化，构造耗时差 3 倍属正常；真机测量可用 `widget.grab()` 强制渲染（不弹窗）。进程级一次性成本勿误判为某页面自身缺陷（换序构建对照即可定位）。
- **计时/冒烟脚本禁污染 user_data**：`ConfigMemory.bind` 也挂变更信号自动写盘（不止 `watch`），`aboutToQuit` 还会兜底 `save_now`——脚本须同时禁 `watch/restore/bind/save_now`，或先补丁 `resource_path.get_user_data_dir` 到临时目录再 import UI（后导入的 from-import 才绑到隔离路径）。真实 MainWindow 冒烟曾把用户 consumption 芯片/固件配置覆写为 Mock 默认值（靠 git restore 找回）。

## 49. `QScrollArea` 内表格 / 代码块撑宽容器 → 关闭横向滚动条后直接裁右缘

**现象**：AI 回复含 Markdown 表格时，聊天内容最小宽度超过面板视口；外层 `QScrollArea` 又关闭横向滚动条，导致同一气泡内正文与表格右侧一起被裁。

**根因**：`QLabel.wordWrap=True` 仍可能把最长单词宽度计入 `minimumSizeHint`，经 `QGridLayout → 气泡 → QScrollArea.widget` 逐级向上传播；`QPlainTextEdit.NoWrap` 的默认最小宽度也会撑宽代码块。

**规则**：GFM 表格统一由 [markdown_renderer.py](../../../ui/ai/markdown_renderer.py) 生成 Styled HTML，在 `_RichTextView` 内按视口 `setTextWidth()` 重排并精确测高，水平 `minimumSizeHint` 必须为 0；不换行代码编辑器保持 `QSizePolicy.Ignored`，只在自身视口内提供横向滚动。禁止恢复原生 `_DataTable` / `_TableCellLabel`，此类修复须覆盖窄面板及反复 resize，不能只隐藏横向滚动条。

## 51. 左侧导航固定实体宽度，由外层视口裁切（零跳变）

**规则**：`left_nav` 永远固定为展开宽 `187px`，动画只改变 `left_nav_overlay` 的 `52↔187px` 裁切宽度；实体导航仅在主内容区 Resize 时同步高度，动画运行中须同步更新 `startValue/endValue` 高度。顶部使用固定 `28px` 槽位，分组使用固定 `16px` 的 `SidebarGroupHeader` 自绘细线 / 英文标题，禁止靠显隐头部或分组改变布局。

- 展开期禁止逐帧重排 `left_nav`、对头部显隐或 `unpolish/polish`；覆盖阴影用主内容区渐变条，Unpinned Hover 不得改变 `main_splitter.sizes()`，Pinned 才切换占位宽度。
- 按钮、Help 与分组线的可见宽度必须扣除右侧 `6px` 边距及 `1px` overlay 边框，保证收起态左右各留 `6px` 且不压盖边框；overlay 需启用 `WA_StyledBackground`。
- overlay 与自绘按钮启用 `WA_Hover`，连续滑入监听 `QEvent.HoverMove`；Pinned 下键盘快捷键切页仅在 `sender.underMouse()` 时请求子菜单，避免快捷键误弹浮层。
- 参考实现：[nav_controller.py](../../../ui/nav_controller.py)、[sidebar_nav_button.py](../../../ui/widgets/sidebar_nav_button.py)、[instrument_status.py](../../../ui/instrument_status.py)；回归见 [tests/test_nav_layout_smoke.py](../../../tests/test_nav_layout_smoke.py) 与 [tests/test_sidebar_hover_smoke.py](../../../tests/test_sidebar_hover_smoke.py)。
