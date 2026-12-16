# 左侧导航栏 Hover 折叠与覆盖展开

## Context

当前从 `main.py` 启动后，左侧导航固定占用 187px，图标、文字、分组和仪器状态始终完整显示。目标是将默认导航收窄为约 58px，仅显示页面 SVG 图标；鼠标进入后平滑展开至 187px，方便识别和选择页面，离开后自动收起。采用覆盖式展开，避免主测试页面随 Hover 反复压缩、平移；保留现有导航结构、快捷键、选中态、子菜单和 966×640 最小窗口约束。

## 实施方案

### 1. 建立固定窄占位与覆盖导航

修改 [ui/main_window.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/main_window.py)：

- 在 `mainContentSplitter` 第 0 列放置固定 58px 的 `left_nav_slot`，右侧仍是最小 400px 的 `right_content`；保留 splitter 拉伸及禁折叠设置。
- 新增共同父容器承载 splitter 与覆盖导航。完整 `left_nav` 保持 187px，由 58/187px 宽的覆盖视口裁剪；覆盖层与 splitter 为兄弟节点并 `raise_()`，展开时覆盖主内容而不改变 splitter 尺寸。
- 同步覆盖层的几何、高度和窗口 resize；AI 开启/关闭两条装配路径均使用同一父容器。
- 页面紧凑视图下同时隐藏窄占位和覆盖层、停止动画并关闭子菜单；退出后恢复默认窄态。主窗口最小尺寸继续保持 966×640。

### 2. 统一 Hover 动画与子菜单状态

修改 [ui/nav_controller.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/nav_controller.py)：

- 复用 Qt `QPropertyAnimation`，以约 160ms 动画控制覆盖视口宽度；快速 Enter/Leave 时从当前宽度反向，避免跳变及旧回调覆盖新状态。
- 统一处理导航和子菜单的 Hover 意图，沿用现有 220ms 子菜单延迟，覆盖导航到子菜单之间的鼠标间隙；仅当光标已离开两者时收起。
- 折叠态 Hover 带子菜单的按钮时，先记录最新目标，待展开完成后再按现有定位逻辑显示；切页、收起和紧凑视图清理待显示项。
- 保持原页面路由、`QButtonGroup` 选中逻辑和 Ctrl+快捷键不变。

### 3. 完善窄态视觉，保持纵向位置稳定

修改 [ui/widgets/sidebar_nav_button.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/widgets/sidebar_nav_button.py) 与 [ui/instrument_status.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/instrument_status.py)，并配合 `NavController`：

- 为导航按钮增加折叠展示接口：窄态隐藏文字和箭头，仅保留原位置 SVG 图标及选中背景；展开后恢复文字，箭头仍由选中状态决定。
- Logo 和分组标题在窄态只隐藏视觉内容，不移除固定高度槽位，避免展开前后图标上下跳动。
- 底部 Help 和动态仪器状态提供紧凑展示，完整名称放入英文 ToolTip；新增状态行同步当前折叠状态。
- 沿用 `setup_shortcuts()` 生成的英文名称与快捷键 ToolTip，不引入新图标或中文 UI。

## 验证

扩展 [tests/test_nav_layout_smoke.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/tests/test_nav_layout_smoke.py)，并运行现有几何回归：

1. 启动默认 58px，Hover 展开 187px、离开后收回；全过程 `main_splitter.sizes()` 与 `right_content` 几何不变。
2. 折叠时仅显示导航 SVG，展开前后图标中心及各固定槽位稳定；选中态、ToolTip、快捷键与点击切页正常。
3. 快速往返无宽度跳变；子菜单等待展开后显示，跨越间隙不误收起，切页后无残留子菜单。
4. comfortable/compact/dense 密度、低高度滚动、Logo/底部固定段、页面紧凑视图、AI 面板开合及 966×640 最小尺寸不回归。
5. 执行 `QT_QPA_PLATFORM=offscreen` 的导航与几何测试，再从 `main.py` 在 Windows 实机检查首帧、Hover 覆盖、最大化/缩放和不同 DPI 下的裁剪与层级。
