# SerialCom 日志性能优化方案（纯 Python / Qt）

> 评估日期：2026-12-12
>
> 适用范围：主仓库 `ui/modules/serialCom_module/serial_log_panel.py`，覆盖主面板、额外内嵌面板、独立浮窗三处共用的 `SerialLogPanel`。`ui/modules/serialcom_module_standalone/` 保持原实现，仅作为内存对照基线。
>
> 状态：P0、P1 与 P2-2 已实施并验收；其余 P2 按需，P3 不做。

## 1. 结论

10 MB 量级日志下 Filter / Highlight 卡顿的根因是 **`QTextEdit` 富文本文档整体重建**，不是匹配算法，也不是 Python 计算速度。匹配 17 万行只需 0.04 s，而每次 Filter / Highlight 都会把命中行重新生成 HTML 并逐行 `append` 进 `QTextEdit`，耗时 7–13 s。

优化方向是**换显示模型，不换语言**：

1. 主方案：`QTextEdit` + HTML → `QPlainTextEdit` + `QSyntaxHighlighter`，`all_logs` 改为结构化条目，不再存 HTML。实测 Filter / Highlight 从 13 s 降到约 0.5–0.7 s，RX 显示吞吐提升约 8 倍。
2. 备选方案（仅当需要 100 万行以上时）：虚拟化 model/view，只渲染可见行。

Rust 方案已评估：可替换部分只占 Filter 耗时的约 12%（`render_entry` 1.6 s / 13 s），且主方案会直接删除这部分计算，因此不采用。

## 2. 实测数据

测试环境：项目 `.venv`，PySide6 离屏（`QT_QPA_PLATFORM=offscreen`），面板尺寸 1400×900。数据为 17 万行、约 12.5 MB 的模拟固件日志（2% 为 `[ERROR]`）。实测在屏幕上绘制时 Qt 部分只会更慢。

### 2.1 现状：SerialLogPanel（QTextEdit + HTML）

| 操作 | 总耗时 | 其中 `QTextEdit.append` | 其余（clear / 排版 / render_entry） | 文档行数 |
|---|---:|---:|---:|---:|
| `rebuild_view`（无过滤全量渲染） | 8.71 s | 5.32 s | 3.39 s | 170000 |
| Filter `ERROR`（命中 2%） | 0.43 s | 0.15 s | 0.28 s | 3400 |
| Filter `OK`（命中 100%） | **13.04 s** | 8.06 s | 4.98 s | 170000 |
| Filter 正则 `vbat=38\d\d`（命中 50%） | 6.98 s | 4.21 s | 2.77 s | 85000 |
| Highlight Only `ERROR` | **9.92 s** | 5.59 s | 4.33 s | 170000 |
| 右键高亮新增关键词 `vbat` | **13.32 s** | 8.06 s | 5.25 s | 170000 |
| 纯匹配 `matched_indices('ERROR')` | 0.043 s | — | — | — |
| 纯 `render_entry` 全量 | 1.62 s | — | — | — |

RX 实时链路（2 Mbaud、每块 10 KB）：纯文本约 5250 行/s，开关键词高亮约 3870 行/s。Qt 排版与绘制占 62–70%，Python 字符串 / HTML 处理占 21–26%，逐行 `flush()` 约 3.5%。把逐行 `append` 合并成一次 `insertHtml` 没有提升（4659 行/s），说明瓶颈在富文本文档模型本身。

### 2.2 候选：同数据量下的替代视图

| 操作 | QPlainTextEdit | 虚拟化 QListView + model |
|---|---:|---:|
| 显示全部 17 万行 | 0.53 s | 0.42 s |
| Filter 命中 100% 重建 | 0.48 s | 0.49 s |
| Filter 命中 2% 重建 | 0.016 s | 0.021 s |
| 高亮规则变更 | 0.72 s（`QSyntaxHighlighter` 全文档重刷） | 0.018 s（只重绘可见行） |
| 文档已满时追加 4000 行（20 批） | 0.09 s（约 4.4 万行/s） | — |

### 2.3 卡顿的放大因素（代码层）

- **高亮变更全量重建**：[add_highlight_keyword / remove / clear](../../ui/modules/serialCom_module/serial_log_panel.py#L1154-L1180) 每次都调用 [rebuild_view](../../ui/modules/serialCom_module/serial_log_panel.py#L1037-L1052)，对全部行重新 `render_entry` 并重新 `append`。只改颜色也要重建整个文档。
- **Highlight Only 也是全量重建**：[apply_filter](../../ui/modules/serialCom_module/serial_log_panel.py#L987-L990) 在 highlight-only 模式下同样走 `rebuild_view`。
- **`all_logs` 存 HTML**：[append_log](../../ui/modules/serialCom_module/serial_log_panel.py#L606-L639) 为每行生成并保存 `(raw, html, line_no)`。HTML 体积约为 raw 的 2–3 倍，`max_lines` 上限可设到 50 万（[settings_dialog](../../ui/modules/serialCom_module/dialogs/settings_dialog.py#L312)），内存与重建成本同步放大。
- **同步阻塞 GUI 线程**：重建期间界面完全无响应，没有分批或进度提示。
- **显示速率上限**：[flush_pending](../../ui/modules/serialCom_module/serial_log_panel.py#L741-L752) 每 100 ms 最多刷 200 行，即每秒最多显示 2000 行。实时数据超过这个速率时 `pending_html` 会无限积压。

## 3. 优化方案

### 3.1 P0：低风险快修（不改显示控件，约 0.5 天）

只能缓解 RX 实时开销，**不能解决** Filter / Highlight 卡顿，可作为过渡。

| 项 | 改动 | 预期 |
|---|---|---|
| P0-1 | 落盘写入不再逐行 `flush()`，改为按块或 500 ms 定时器 flush，关闭和导出前强制 flush | RX 链路 -3.5% |
| P0-2 | `append_log` 的时间戳在同一批数据内只调用一次 `strftime` | RX 链路 -5% |
| P0-3 | `apply_keyword_highlights` 的合并正则与 `kw_lower_map` 在关键词变更时缓存，不再每行重建 | 高亮场景 -3% |
| P0-4 | `flush_pending` 的每批行数改为按积压量自适应（例如积压超过 2000 行时一次刷完），消除每秒 2000 行的上限 | 积压不再无限增长 |

### 3.2 P1：主方案，QPlainTextEdit + 结构化条目（约 3–5 天）

**数据模型**

- `all_logs` 改为 `deque[LogEntry]`；`LogEntry` 用 `__slots__` 仅保存 `raw`，全量行号由首行号 + 偏移派生，过滤视图使用平行行号列表。颜色、时间戳和 NTP 区间在可见行绘制时从 raw 恢复。
- raw 文本（用于落盘、Copy、Export、过滤匹配）由条目即时拼出，或作为字段缓存。**不再生成和存储 HTML**，`render_entry` / `preserve_html_spaces` / HTML 转义整体删除。纯文本天然保留连续空格，固件 `%4u` 对齐问题随之消失。

**显示**

- `log_edit` 换成 `QPlainTextEdit`（只读）。实时追加用 `QTextCursor` 按批次拼接插入，`setMaximumBlockCount` 裁行机制保持不变。
- 新增 `SerialLogHighlighter(QSyntaxHighlighter)`，`highlightBlock` 内依次处理：
  1. 按条目 `kind` 着色整行，时间戳段单独着色；
  2. 右键关键词高亮（多关键词多颜色）；
  3. Filter 匹配高亮（Highlight Only 模式或过滤命中行）；
  4. 行内异常值标记（原 `LOG_MARK_START/END`，改为条目中存储的区间）。
- 文本块与条目的对应关系：`view_entries` 与文档 block 一一对应；全量视图由首行号 + block 偏移定位，过滤视图用平行行号列表。
- 行号不再拼进文本，改用 `QPlainTextEdit` 标准的 LineNumberArea 侧栏绘制。开关行号无需重建文档。

**Filter / Highlight 流程**

- Filter：`matched_indices`（逻辑不变）→ 计算 Before/After 上下文 → 拼成纯文本 → 一次 `setPlainText` → 更新 `view_rows`。实测 17 万行命中 100% 时约 0.5 s。
- Highlight Only、右键高亮增删：**不再重建文档，只重算可见块的高亮**，滚动时补算新进入视口的块。
- 增量过滤（`_flush_filter_incremental`）逻辑不变，只把输出从 HTML 换成纯文本行。

**需要随之调整的外部引用**（已全部定位，范围可控）

- [log_panel_mixin.py](../../ui/modules/serialCom_module/mixins/log_panel_mixin.py)：`entry_renderer = self._sc_render_log_html`（行号前缀改由侧栏实现后删除），`_sc_log_edit` / `_sc_all_logs` 别名。
- [filter_save_mixin.py](../../ui/modules/serialCom_module/mixins/filter_save_mixin.py) L441、[independent_window.py](../../ui/modules/serialCom_module/independent_window.py) L313：按 `(raw, _html, _no)` 解包遍历 `all_logs`，改为统一调用组件公开方法（例如 `iter_raw_lines()`）。
- 模块内对 `log_edit` 用到的 API（`cursorForPosition`、`cursorRect`、`verticalScrollBar`、`viewport`、`document`、`textCursor`、`setLineWrapMode` 等）在 `QPlainTextEdit` 上都存在。差异只有 `append` → `appendPlainText`，以及 `LineWrapMode` 枚举。

**必须保持的现有契约**（见 [ui/modules/AGENTS.md](../../ui/modules/AGENTS.md) SerialCom 各条）

- ASCII / HEX 分段：`ascii_display_text` + `split_ascii_hex_segments` 规则不变，`[RX(HEX)]` 段独立成行，空洞并入 HEX 段，Show Raw HEX 开关语义不变。
- auto-scroll 冻结：`appending` 守卫、仅真实用户输入切换 auto-scroll、关闭时 `maximumBlockCount` 提到 `max_lines*4`。`QPlainTextEdit` 下补偿顶部裁行数；未裁行时首可见行锚点的像素位移须除以行高换算成滚动行数，禁止直接相加。
- 三处容器（主面板 / 额外面板 / 浮窗）仍共用同一组件，禁止另起平行实现。Save、Copy、Export、Clear All 输出保持纯 raw 文本。
- Copy / Export 输出与当前逐字节一致（含时间戳与 NTP 前缀格式）。

**选中 / 复制影响（2026-12-12 实测）**

| 场景 | QTextEdit（现状） | QPlainTextEdit（P1） | 结论 |
|---|---|---|---|
| 工具栏 Copy / Export / Save | 读 `all_logs` 的 raw | 不变 | 无影响 |
| Ctrl+C 纯文本 | 空格正确（Qt 复制时把 `&nbsp;` 还原为空格），带行号前缀 | 空格正确，不带行号（行号在侧栏） | 开启行号时，复制内容不再含行号 |
| Ctrl+C 富文本（粘贴到 Word / 飞书） | 保留颜色 | 不保留：`QSyntaxHighlighter` 的颜色不写入复制的 HTML | 粘贴为无色文本；需要保留时可重写 `createMimeDataFromSelection` |
| 右键 Filter / Highlight 选中文本 | `selectedText()` 返回 `\xa0` 而非空格，**选中含空格的片段时过滤和高亮匹配失败**（现存问题） | 返回真实空格，可正常匹配 | P1 顺带修复该问题 |
| 右键单词（`WordUnderCursor`） | 正常 | 正常 | 无影响 |
| 改高亮后的选区 | `rebuild_view` 清空文档，选区丢失 | 只 `rehighlight`，选区保留 | 改善 |
| 应用 Filter 后的选区 | 文档重建，选区丢失 | `setPlainText` 重建，选区丢失 | 行为一致 |
| 双击选词 / 三击选行 / Ctrl+A / 换行模式下选中 / 选区配色（QSS `selection-*`） | 原生支持 | 原生支持 | 无影响，需回归确认 |

**验收标准**（17 万行 / 约 12.5 MB，沿用第 2 节同一测试脚本）

| 指标 | 现状 | 目标 |
|---|---:|---:|
| Filter 命中 100% | 13.0 s | ≤ 1.0 s |
| Filter 命中 2% | 0.43 s | ≤ 0.1 s |
| Highlight Only / 右键高亮增删 | 9.9–13.3 s | ≤ 1.0 s |
| RX 显示吞吐（2 Mbaud 文本） | 5250 行/s | ≥ 20000 行/s |
| 50 万行常驻内存 | 待测 | 比现状下降 ≥ 50% |

此外需要回归 Copy / Export / Save 输出一致性、HEX 段显示、auto-scroll 冻结、三处容器行为，以及 `pytest -m qt` 相关用例。

### 3.3 P2：在 P1 基础上的增强（按需，约 1–2 天）

| 项 | 内容 | 触发条件 |
|---|---|---|
| P2-1 | 超大日志的 Filter 分批执行：匹配和拼文本按 2 万行一片经 `QTimer.singleShot(0)` 推进，状态栏显示进度，新输入的过滤条件会取消旧任务 | `max_lines` ≥ 30 万且体感仍卡 |
| P2-2 | 可见区高亮：`highlightBlock` 只在块进入视口附近时计算，滚动时补算，高亮规则变更从 0.7 s 降到毫秒级 | 频繁增删高亮关键词 |
| P2-3 | 正则保护：Filter 正则先在少量样本行上试跑并限时，超时提示"pattern too slow"，防止灾难性回溯冻结界面 | 允许用户输入任意正则时建议做 |
| P2-4 | 过滤输入防抖：保留回车触发，可选"输入停止 300 ms 自动应用" | 交互需求 |

### 3.4 P3：备选，虚拟化视图（只在需要 100 万行以上时考虑）

用 `QListView`（`setUniformItemSizes(True)`）+ 自定义 `QAbstractListModel` + 自绘 delegate 替代文本控件，只渲染可见行。Filter 只替换索引列表，高亮变更只重绘可见行（实测 0.018 s），内存只占条目本身。

代价是失去原生的跨行文字选择、选词右键高亮、自动换行，需要自行实现字符级选择和复制。工作量约为 P1 的 2–3 倍。当前 `max_lines` 上限 50 万行时 P1 已足够，不建议先做。

## 4. 实施顺序与风险

1. P0 四项可独立提交，先落地。
2. P1 在 `serial_log_panel.py` 内完成，外部只改 3 处引用。先写对比测试固定 Copy / Export / HEX 分段 / 增量过滤的输出，再替换控件。
3. P2 按验收结果决定是否需要。

| 风险 | 应对 |
|---|---|
| 富文本样式（圆角、padding、边框）在 `QTextCharFormat` 中不可用 | 高亮改为纯背景色 + 前景色，视觉上做一次确认 |
| `QSyntaxHighlighter` 在追加时逐块回调，会增加 RX 开销 | 仅做 `str.find` / 预编译正则，实测已含在 4.4 万行/s 内 |
| auto-scroll 冻结和锚点补偿逻辑需要重新验证 | 保留现有守卫语义，按 AGENTS.md 中列出的场景逐项回归 |
| 主仓库与 standalone 两份 `serial_log_panel.py` | 先在一份实现并验收，再同步另一份，同步后核对文件一致 |

## 5. 进度表

| 项 | 状态 | 验收证据 |
|---|---|---|
| P0-1 ~ P0-4 | 已完成 | 500 ms 批量 flush、RX 块共享时间戳、缓存高亮正则、积压自适应排空；Ruff / py_compile 通过 |
| P1 结构化条目 + QPlainTextEdit | 已完成 | 17 万行：全量 Filter 0.941 s，2% Filter 0.068 s，Highlight Only 0.028 s，新增关键词 0.003 s，RX 39,580 行/s；50 万行 Python 内存 202.3→90.7 MiB（-55.2%），RSS 增量 211.5→97.2 MiB（-54.0%） |
| P2-2 可见区高亮 | 已完成 | 批量重建期间挂起全量高亮，仅重算可见块，滚动时补算；上述 Filter / Highlight 验收通过 |
| P2-1 / P2-3 / P2-4 | 按需 | 当前验收已达标，无需实施 |
| P3 虚拟化视图 | 不做（除非出现 100 万行以上需求） | — |
