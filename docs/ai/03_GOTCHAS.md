# 03 - 坑点与重要注意事项 ⭐

> 📌 何时读我：跨模块坑点总库（唯一事实源，全文保留）。改代码前排查同类坑；子模块 AGENTS.md「局部坑点」均以 §N 回指本文件对应章节。

> 本文档汇总了开发 / 维护过程中踩过的"坑"。AI 在修改代码前**必读**，以免重复掉坑。

---

## 1. PyVisa 清理时崩溃（已处理）

PyVisa `ResourceManager.__del__` 在解释器退出时偶尔抛异常，导致退出崩溃。
主入口已做了防御性 patch，不要删除：

参考 [main.py:L52-L59](file:///d:/CodeProject/TRAE_Projects/KK_Lab/main.py#L52-L59)

```python
_original_rm_del = pyvisa.ResourceManager.__del__
def _safe_rm_del(self):
    try:
        _original_rm_del(self)
    except Exception:
        pass
pyvisa.ResourceManager.__del__ = _safe_rm_del
```

## 2. 打包后 `sys.stdout` 为 `None`

PyInstaller `--windowed` 模式下 `sys.stdout / sys.stderr` 为 `None`，直接 `print` 或 `logging` 写入会炸。
入口已处理（[main.py:L13-L16](file:///d:/CodeProject/TRAE_Projects/KK_Lab/main.py#L13-L16)）：

```python
if sys.stdout is None: sys.stdout = open(os.devnull, "w")
if sys.stderr is None: sys.stderr = open(os.devnull, "w")
```

新增日志 / 打印代码不要重新引入 `print`。

## 3. Qt `QPainter::end` 警告刷屏

Fusion + 自绘图表组合，偶尔刷 `QPainter::end` 警告。已通过 `custom_message_handler` 过滤（[main.py:L72-L75](file:///d:/CodeProject/TRAE_Projects/KK_Lab/main.py#L72-L75)），请保留。

## 4. `HoverFixStyle`

`QProxyStyle` 子类统一给 `QWidget` 打开 `Qt.WA_Hover`，解决 Fusion 风格下 `:hover` 伪类在部分控件失效的问题。替换 QStyle 时注意保留。

## 5. VISA 资源路径硬编码

**绝不允许**在业务代码写死 VISA 地址（如 `USB0::0x...::INSTR`）。必须：
1. 通过 `ui/styles/*_module_frame.py` 的搜索按钮扫描；
2. 用户在下拉框中选择；
3. 传给 `instruments.factory.create_xxx`。

## 6. 仪器断线重连

仪器长时间空闲或 USB 被抢占会掉线。仪器类 `is_connected()` 不要假设恒真；
调用 `read/write` 前要有超时保护；异常要落盘日志并通知 UI。

## 7. 长耗时 IO 阻塞 UI（高频坑）

- VISA `query` 动辄几十 ms 到数秒。
- `dldtool.exe` 下载过程秒级。
- 温箱温度稳定等待分钟级。

**一律放到 QThread 或 `QTimer.singleShot(0, ...)` 异步回调**。违反会卡死界面。

## 8. QThread 生命周期

- 使用 `QObject + moveToThread`，不要继承 `QThread` 再 override `run`（项目约定风格）。
- 线程结束必须 `quit() → wait()`，否则主窗口关闭时会崩溃。
- 跨线程只用 Signal/Slot，禁止在子线程直接操作主线程 Widget。

## 9. DEBUG_MOCK 切换

- `debug_config.DEBUG_MOCK` 是**模块级常量**，代码里多处 `from debug_config import DEBUG_MOCK` 按值 import。
- 改值后**必须重启**应用；运行时热切换不生效。
- 新增仪器务必同步加 Mock 类，否则 Mock 模式下会崩。

## 10. HTML 帮助路径

`helps/*.html` 在打包后位于 `sys._MEIPASS` 下：

```python
base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
html_path = os.path.join(base, "helps", "xxx.html")
```

直接写相对路径在开发态没问题，打包后必挂。

## 11. I2C DLL 加载

`lib/i2c/config/*.dll` 是 64 位 DLL，必须：
- 32 位 Python **不兼容**；
- 打包时需在 spec 中显式 `datas/binaries` 收集；
- 运行时以绝对路径 `LoadLibrary`。

## 12. PyInstaller + pyqtgraph

pyqtgraph 动态导入资源，必须启用 `hooks/hook-pyqtgraph.py` 并在 spec 的 `hookspath` 中注册。否则打包后图表空白。

## 13. 温箱 Modbus CRC

VT6002 使用 Modbus RTU（CRC16）。串口波特率、奇偶校验、起止位需严格匹配；超时默认 1s 不够，建议 2-3s。

## 14. N6705C Datalog 格式

Datalog 导出是二进制 + CSV 混合格式，解析走 [n6705c_datalog_process.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/instruments/power/keysight/n6705c_datalog_process.py)，不要重复造轮子。

## 15. 示波器截图

DSOX4034A / MSO64B 的截图 SCPI 指令不同：
- DSOX：`:DISP:DATA? PNG, COLor`；
- MSO64B：`HARDCopy` 系列；
建议在基类保留 `capture_screen(path)` 接口，子类各自实现。

## 16. Results 目录

- Git **不跟踪**内容（`.gitkeep` 占位）。
- 文件名必须带时间戳，避免覆盖历史结果。
- 写文件前必须 `os.makedirs(..., exist_ok=True)`。

## 17. 日志级别切错

生产运行建议 `INFO`，长测试切 `WARNING`，排查问题切 `DEBUG`。
**不要提交** `DEBUG` 级别进默认配置，刷屏会打爆日志。

## 18. 不要删除 `faulthandler.enable()`

[main.py:L18](file:///d:/CodeProject/TRAE_Projects/KK_Lab/main.py#L18) 用于抓 C 扩展段错误（pyvisa / Qt plugin），崩溃时可见原生堆栈。

## 19. `QApplication` 只能创建一次

若在子脚本 / 工具里复用模块，注意不要重复 `QApplication(sys.argv)`。使用 `QApplication.instance()` 判断。

## 20. `pyvisa_py.tcpip` 警告

`pyvisa-py` 的 TCPIP 模块在 Windows 下会 emit 警告，已过滤（[main.py:L50](file:///d:/CodeProject/TRAE_Projects/KK_Lab/main.py#L50)）。不要删这行 `filterwarnings`。

## 21. VISA 后端选择（禁止硬编码 `'@py'`）

**现象**：USBTMC 仪器（如 Keysight 53230A / N6705C、Tektronix MSO64B）在 NI MAX 能正常通信，但 Python 运行时抛：

```
File ".../pyvisa_py/protocols/usbtmc.py", line 199, in __init__
    raise ValueError("No device found.")
```

**根因**：驱动层写死 `pyvisa.ResourceManager('@py')`，强制使用 `pyvisa-py`。而 Windows 上仪器的 USBTMC 驱动由 NI-VISA / Keysight IO Libraries 接管，走 `pyvisa-py`（依赖 libusb / WinUSB）时无法枚举到设备。

**规则**：

- 驱动层禁止写死 `'@py'`；默认调用 `pyvisa.ResourceManager()`，由系统自动选择 NI-VISA 等后端。
- 构造函数需提供 `visa_library` 可选参数，允许外部显式指定（`'@ni'` / `'@py'` / `r'C:\Windows\System32\visa64.dll'`）。
- 打开失败（`OSError` / `ValueError` / `pyvisa.errors.VisaIOError`）时回退到 `'@py'`，并 `logger.warning` 记录。
- 连接成功后 `logger.debug("<Class> visalib=%s", self.rm.visalib)`，便于日志快速判定后端。
- Raw Socket 必须配置 `read_termination = write_termination = "\n"`；自动识别复用其他型号驱动探测时也要配置，否则 `*IDN?` 可能因命令未结束而读取超时。

**参考实现**：
- [keysight_53230A.py:20-38](file:///d:/CodeProject/TRAE_Projects/KK_Lab/instruments/frequencyCounter/keysight_53230A.py#L20-L38)
- [n6705c.py:41-55](file:///d:/CodeProject/TRAE_Projects/KK_Lab/instruments/power/keysight/n6705c.py#L41-L55)
- [mso64b.py:8-23](file:///d:/CodeProject/TRAE_Projects/KK_Lab/instruments/scopes/tektronix/mso64b.py#L8-L23)
- 示波器基类风格见 [dsox4034a.py:70-79](file:///d:/CodeProject/TRAE_Projects/KK_Lab/instruments/scopes/keysight/dsox4034a.py#L70-L79)。

**新增仪器驱动自检**：搜 `ResourceManager\('@py'\)`，凡驱动层命中一律替换为默认 + 回退模式。

## 22. UI 模组文件的"直接运行"入口（`ModuleNotFoundError: No module named 'ui'`）

**现象**：`ui/modules/*_module_frame.py` 顶部 `#python -m ui.modules.xxx` 只说明了"按模块运行"方式。当用户直接：

```powershell
python ui\modules\keysight_53230a_module_frame.py
```

启动，Python 把 `sys.path[0]` 设为脚本所在目录 `ui/modules/`，导致顶层包 `resource_path` / `ui.*` / `instruments.*` / `debug_config` 全部无法解析：

```
ModuleNotFoundError: No module named 'ui'
```

**根因**：`python -m <pkg>` 会把 **CWD** 注入 `sys.path[0]`；而 `python <path>.py` 只会注入 **脚本所在目录**，不是项目根。

**规则**：凡 `ui/modules/*_module_frame.py` 带 `if __name__ == "__main__":` Demo 块、且顶部直接 `from ui.xxx import ...` 的文件，必须在 **最顶部、任何 `from ui.*` / `from instruments.*` 之前** 注入项目根：

```python
#python -m ui.modules.xxx_module_frame
import os
import sys

if __name__ == "__main__" and __package__ in (None, ""):
    _PROJECT_ROOT = os.path.abspath(
        os.path.join(os.path.dirname(__file__), os.pardir, os.pardir)
    )
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)

from resource_path import get_resource_base
# ... 其余顶层 import 照常
```

**要点**：
- 用 `__name__ == "__main__" and __package__ in (None, "")` 双守卫，仅"脚本模式"触发，不污染正常 `import` 路径。
- 用 `sys.path.insert(0, ...)` 抢占优先级，避免同名 `ui` 包冲突。
- 用 `_PROJECT_ROOT not in sys.path` 保证幂等，防止反复运行时堆积路径条目。

**参考实现**：[keysight_53230a_module_frame.py:1-13](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/modules/keysight_53230a_module_frame.py#L1-L13)

**新增 UI 模组自检**：同时支持两种启动方式——`python -m ui.modules.xxx` 与 `python ui\modules\xxx.py`，均应能弹出 Demo 窗口。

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

**参考实现**：[icon_utils.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/utils/icon_utils.py)

## 24. `get_page_base_qss()` 禁止全局 `min-height`

**现象**：使用 `get_page_base_qss()` 的页面中，嵌入的模块面板（如 N6705C 连接面板）内的 QComboBox / QPushButton 被强制拉高，挤占了 `setSpacing()` 定义的布局间距，视觉上"完全没有间距"。而同一模块面板单独运行时间距正常。

**根因**：`get_page_base_qss()` 曾定义全局 `QPushButton { min-height: 32px; }` / `QComboBox { min-height: 28px; }`。Qt QSS 中，父 widget 的 stylesheet 的 `min-height` 属性会级联覆盖子 widget 的 `setFixedHeight()` / `setMinimumHeight()` 代码设置。

**规则**：

- `get_page_base_qss()` 中**不允许**定义全局 `min-height`（QLineEdit / QPushButton / QComboBox / QSpinBox）。
- 需要标准高度的控件，应在各页面的 `page_extra` 中为**特定 objectName** 设置 `min-height`（如 `QPushButton#smallActionBtn { min-height: 28px; }`）。
- 通用控件的高度由代码中 `setFixedHeight()` / `setMinimumHeight()` 精确控制。

**参考实现**：[page_styles.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/styles/page_styles.py)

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

- `DarkComboBox` 全局标准高度 = `min-height: 22px` + 上下 `padding: 2px`，且选择器用 `QComboBox#darkCombo_<id>`（实例唯一 objectName）。见 [dark_combobox.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/widgets/dark_combobox.py)。
- MCU IO 模块的 combo / 按钮 / 开关统一走常量 `MCU_IO_BTN_HEIGHT = 22`，一处改动全局对齐。见 [mcu_io_module_frame.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/modules/mcu_io_module_frame.py)。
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

**参考实现**：[power_analyzer_analyser_ui.py:_build_channel_tab_style](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/power_analyzer/power_analyzer_analyser_ui.py)

## 26. AI Agent「上下文自我污染」与「强制重试启新 worker 的时序闪退」

**现象 A（多次设置不生效）**：新对话第一次让 AI"打开通道 1"能真控制仪器，第二次起 AI 只回"✅ CH1 输出已开启，系统已弹出确认框…"之类文字，但**不再发 tool_call**，仪器不动。

**根因 A —— 上下文自我污染**：AI 第一次真调工具成功后，它编造的"系统已弹出确认框/确认后即执行"叙述被写入 `history` 并由 `PromptManager.build_messages` 原样回灌；第二次起模型照抄这段文本、不再发 `tool_call` → `ActionDispatcher` 无动作可执行。

**修复 A —— 动作轮强制要求 tool_call**（[ai_service.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/core/ai/ai_service.py)）：
- `_looks_like_fake_execution(content)` 识别"嘴上执行"关键词；
- 仅当 `_agent_rounds == 0 and not _agent_forced_retry`（真·首轮、一次工具都没调过）才触发，避免误判多轮真执行后的合法总结；
- 回灌 `_FORCE_TOOL_NUDGE` 强约束提示，`_agent_forced_retry=True`，重跑一轮逼模型改用工具。

**现象 B（强制重试后窗口闪退）**：实施修复 A 后，触发强制重试时进程**无声退出**（非 segfault，`faulthandler` 抓不到栈、写文件为空 → 这是关键判据：空 faulthandler ≈ Qt 内部状态损坏 abort，而非野指针）。

**根因 B —— QThread 清理时序竞争**：强制重试在首轮 worker 的 `finished` 回调链里用 `QTimer.singleShot(0, ...)` 再起新 worker，回调被排到**首轮 QThread 的 `finished → _cleanup_thread`（deleteLater）之前**，二者交织破坏 Qt 线程对象状态。

**修复 B**：把重试延后量从 `0ms` 改为 `QTimer.singleShot(50, self._run_forced_retry)`，让首轮线程的 `finished`/`deleteLater` 先排空，竞争消失。`_run_forced_retry` 为独立延后入口（先 `_teardown_thread` 再 `_run_next_agent_round`）。

**规则**：
- AI 历史回灌是污染传播路径；凡"声称已执行控制类动作"的轮次必须强制走真 tool_call，禁止用文字假装完成。
- 在 worker `finished` 信号槽链里**再起新 QThread worker**，必须用**带正延迟**的 `singleShot`（≥50ms）或等首轮线程 `finished` 完全处理后再启动，禁止 `singleShot(0)` 直接重入，否则与上一轮线程清理竞态导致闪退。
- 排查"无声闪退"时：`faulthandler` 输出为空往往指向 Qt 线程/对象生命周期问题，而非 C 段错误；用分步 `logger.warning` 埋点夹逼定位（注意 `StreamHandler` 默认每条 flush，最后一条日志可信）。

## 27. AI 经验沉淀写盘：`resources/` 打包后只读，必须写本机 `.local` 覆盖文件

**现象**：开发态把 AI「一键沉淀」的纠偏片段、快捷指令、项目规则直接写回随包的 `resources/ai/nudges.json` 看似可行；PyInstaller 打包（frozen）后，`resources/` 落在只读安装目录（甚至 `_MEI` 临时解包目录），运行时写入会 `PermissionError` 或写到临时目录被下次启动丢弃。

**根因**：随包资源是只读发布物；用户态可写数据必须落在 `get_user_data_dir()`（`user_data/`），二者不能混。

**修复（本机 `.local` 覆盖方案）**：
- 随包只读：`resources/ai/nudges.json`（出厂片段库）。
- 本机可写：`user_data/ai/nudges.local.json` / `quick_actions.local.json` / `project_rules.local.md` / `user_prompt.md` 与 `tests/ai_eval/cases/local_*.json`。
- 加载侧合并：[nudges.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/core/ai/nudges.py) 按 `id` 合并（本机优先覆盖随包）；[profiles.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/core/ai/profiles.py) 按 `page_key` 合并快捷指令；[prompt_manager.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/core/ai/prompt_manager.py) 把本机项目规则插在「项目层之后、Profile 之前」。
- 写入侧统一走 [curator.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/core/ai/curator.py)，只写 `.local`；`reset_local()` 只删本机沉淀，不动随包出厂项。

**规则**：
- 凡运行时需写入的 AI 配置/经验，一律写 `get_user_data_dir()` 下的 `.local` 文件，禁止写 `resources/`。
- 「随包出厂 + 本机覆盖」按稳定主键（`id` / `page_key`）合并，本机优先；删除/重置只作用于本机层。

## 28. 示波器断开失灵 → 重连报 "Session already connected"（session_id 解析依赖 model 文案 + 异步断开时序）

**现象**：示波器点 Disconnect 后立刻 Connect，报 `Session dsox4034a:main_scope already connected, disconnect first`；且 Connect 按钮在断开期间永久卡禁用，界面没有 `"Disconnecting"` 之后的任何 manager 断开日志。

**根因（双坑叠加）**：

1. **`MSO64BTop._resolve_scope_session_id` 用 `self.scope_type` 猜 instrument_type**。但 `scope_type` 在 manager 连接路径下被赋为 `session.model`（如 `"DSO-X 4034A"`），`.lower()` 后是 `"dso-x 4034a"`，不在已知类型表 `("mso64b","dsox4034a")`，被**静默回退成 `mso64b`** → 解析出 `mso64b:main_scope`，而真实 session 是 `dsox4034a:main_scope`。`get_session` 返回 None → 跳过 `manager.disconnect_async()`，只走 `self.mso64b.disconnect()` 关了 VISA，**manager 里 session 永远 `connected=True`**。重连必撞 already connected。
2. **UI 在异步断开未完成时就同步复位按钮**（早期实现），或反过来等待永不到来的 `session_disconnected`（修复不当）导致按钮卡死。

**修复**：

- [mso64b_top.py `_resolve_scope_session_id`](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/oscilloscope/mso64b_top.py#L27)：改为**优先按 slot 遍历 `("dsox4034a","mso64b")` 找 manager 里真实 `connected=True` 的 session**，文案解析仅作兜底，且兼容 `"dso-x"`/`"dsox"` 前缀。
- [oscilloscope_module_frame.py `_on_disconnect_scope`](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/modules/oscilloscope_module_frame.py#L571) 与 [oscilloscope_base_ui.py `_disconnect_instrument`](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/oscilloscope/oscilloscope_base_ui.py#L1840)：manager 异步路径调 `disconnect_async` 后**保持按钮禁用直接 return**，由 `session_disconnected` / `connection_changed` 信号在后台 VISA 真正关闭后复位；另订阅 `disconnect_failed` 兜底恢复按钮防卡死。

**规则**：

- **凡要把"仪器型号/类型"映射到 manager session_id，禁止用 `session.model` / 用户可读文案做匹配**——model 是自由文本（`"DSO-X 4034A"`），必须用稳定的 `instrument_type` 枚举或直接按 slot 遍历真实 session。
- **`connect_async` 前 `setEnabled(False)` 后，所有状态同步出口（`sync_*_from_top` / `*_top_changed` / `session_disconnected` / `connect/disconnect_failed`）都必须成对 `setEnabled(True)`**；断开完成（`session_disconnected`）才是真正放行 Connect 的时机，不能 fire-and-forget 后立刻复位。
- 排查"Disconnect 没反应"先确认 `disconnect_async` 是否真被调到：调了 manager 入口就有日志，没日志=断在更上层的 id 解析/分支判断。

## 29. Card `cardContent` 的 `border-top` 被 `border-radius` clip path 裁成圆角（高频视觉坑）

**现象**：`Card`（`QFrame#Card`）设了 `border-radius: $radius_lg`，其内容区 `QFrame#cardContent` 用 `border-top: 1px solid $border_subtle` 画 header 下方分割线。预期分割线两端直角，实际两端呈渐变抗锯齿圆角（像素分析：左端 x=299~301、右端 x=1106~1108 颜色从 `card_bg` 渐变到 `border_subtle`），视觉上像"分割线两端被磨圆"。

**根因**：Qt QStyleSheet 实现 `border-radius` 时，会把控件（含其子控件绘制区域）clip 成圆角矩形。`cardContent` 的 `border-top` 是 `cardContent` 自身边框，贯穿 `cardContent` 全宽（紧贴 `Card` 内宽），其两端落在 `Card` 圆角弧线的 clip path 边界上，被 clip path 裁剪 + 抗锯齿，产生渐变圆角效果。即便 `cardContent` 的 y 已在 `Card` 直边段（y > radius），`border-top` 作为 `cardContent` 自身边框仍会被父级 clip path 影响。

**修复**：去掉 `cardContent` 的 `border-top`，改用独立的 separator widget 画分割线：

- [card.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/widgets/card.py#L63-L82)：在 `content_layout` 顶部加 `QFrame#cardSeparator`（`setFixedHeight(1)`），`content_layout` margins `(10, 0, 10, 10)`，separator 后 `addSpacing(7)` 保持原视觉间距。
- [controls.qss](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/theme/qss/controls.qss#L318-L329)：`QFrame#cardContent { border: none; }`；新增 `QFrame#cardSeparator { background-color: $border_subtle; border: none; margin: 0; }`。

separator 是 `content_layout` 内的独立 widget，受其 margins 缩进（左右各 10px），两端悬空在 `Card` 圆角外框内侧的"直边段"区域，是纯净的 1px 直角横线（像素验证：左端 x=30→x=31 从 `card_bg` 直接切换到 `border_subtle`，无渐变）。

**规则**：

- **凡是在带 `border-radius` 的容器（`Card` / 圆角 `QFrame`）内部画贯穿宽度的横线/分割线，禁止用子控件的 `border-top` / `border-bottom`**——会被父级 clip path 裁成圆角。必须用独立的 separator widget（`QFrame` + `setFixedHeight(1)` + `background-color`），并让 separator 受容器内 layout 的 margins 缩进，两端不与圆角弧线相接。
- **若需分割线横贯容器全宽（两端贴边框）**：separator 不能放在带 margins 的内层 layout 里，需用 `paintEvent` 自绘（`QPainter.drawLine` 从 `x=radius` 到 `x=width-radius`，跳过圆角弧线区域），或把 separator 直接挂在容器根 layout（margins=0）且 y 落在直边段（y > radius 且 y < height-radius）。单纯 `border-top` 方案不可行。
- 排查"分割线两端圆角"先用 PIL 读渲染图像素，确认两端是否有颜色渐变（抗锯齿）——有渐变即是被 clip path 裁剪。

## 30. 祖先裸选择器 QSS 级联"补全"控件 padding，撑高单元格内控件（表格行内控件变形）

**现象**：模块/页面**独立运行**（自带 Demo 入口）时表格行内控件正常，**嵌入 MainWindow** 后同行控件被纵向拉伸、超出表格行高（如 IIC 模块 `BitsTable` 的 Val 列 bit 按钮圆角框上下顶破行边界，行高仍 30px 但按钮被撑成 36px 被裁切）。

**根因**：Qt 样式表对**同优先级**选择器是**属性级合并（cascade）**，而非"谁近谁全赢"。当控件自身 QSS（如 `QPushButton { min-height:22px; max-height:22px }`，作用域=该按钮自身）只声明了 `min/max-height` 却没声明 `padding`，而祖先链上存在**同优先级**的裸选择器规则（如 MainWindow 的 `QPushButton { padding: 6px 12px }`，[main_window.py `_setup_style`](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/main_window.py#L445)），未声明的 `padding` 会被祖先规则**补全合并**进最终渲染属性。结果控件总高 = 自身 `max-height`(24) + 祖先 `padding`(上下 12) = 36px，撑破表格行。独立运行时无祖先 QSS，故正常。

**实测**（`BitsTable` 8bit 行，Fusion）：
- 独立：按钮 24px、行高 30px；
- 嵌入 MainWindow：按钮 36px（24+6+6）、行高仍 30px → 裁切；
- 控件自身 QSS 补 `padding:0` 后恢复 24px。

**修复**：可复用控件的**自身 QSS 必须盒模型自洽**——凡钉了 `min/max-height` 的控件，同一条规则里**显式声明 `padding`**（紧凑控件用 `padding:0`），不要假设祖先不会注入 padding。参见 [i2c_styles.py `_bit_val_style`](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/modules/IIC_Module/i2c_styles.py#L76)（已补 `padding:0px`）。

**规则**：

- 这是 §24.1「控件高度自洽」的**具体机制**：问题不只是 `min-height` 被覆盖，更是 `padding` 等未声明属性被祖先**合并补全**。控件 QSS 里 `min/max-height` 与 `padding` 必须**成对写全**。
- 排查"嵌入后表格行内控件变形/撑高"：先量控件 `sizeHint().height()`，若大于 `max-height` 即被祖先 padding 补全；在控件自身 QSS 补 `padding:0`（或目标值）即可。
- **禁止**反过来在页面/MainWindow 侧加全局豁免或改共享常量——会影响其它页面；只在**出问题的控件自身 QSS** 内补全盒模型属性。
- 易中招的控件：`QTableWidget.setCellWidget` 放进单元格的 `QPushButton` / `QComboBox` / `QSpinBox`（这类控件常以自身 `setStyleSheet` 钉高，且行高由 `verticalHeader` 钉死，padding 一多就破行）。

## 31. 共享控件 `setVisible` 在 `addWidget` 前调用 → 构造期独立小窗闪现（standalone 运行高频坑）

**现象**：页面 standalone 运行（`python ui\pages\xxx.py`）时，主窗弹出前会先闪过几个几乎全白的小窗口（尺寸常为 12×12 / 24×12 / 256×192），一闪即逝。嵌入 `MainWindow` 内运行时无此现象。

**根因**：Qt 机制——**无 parent 的控件调 `setVisible(True)` 会立即成为独立顶层窗口（`isWindow()==True`）并 `Show`**。共享控件在构造期把 `setVisible(...)` 用在尚未挂到任何 layout（或 layout 本身无 parent widget）的子控件上，子控件 parent=None → 短暂成为独立顶层窗闪现，直到后续 `addWidget` 把它 reparent 进父 widget 才隐藏。

典型错误顺序（[form.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/widgets/form.py) `FormRow.__init__` 修复前）：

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
- 同理 `QStackedLayout`：必须先 `root.addLayout(self._stack, 1)` 挂到父，再 `addWidget(view)`，否则 `setCurrentWidget` 触发的 `Show` 会让无 parent 的子控件独立成窗（[result_table.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/widgets/result_table.py)）。
- `EmptyState` 的 `self._hint.setVisible(bool(hint))` 同坑（[empty_state.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/widgets/empty_state.py)）——`lay.addWidget(self._hint)` 须在 `setVisible` 之前。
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

**修复**：standalone `__main__` 块复刻 `main.py` + `MainWindow._setup_style()` 的 app 级初始化（[module_test_ui.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/module_test/module_test_ui.py#L184-L231)）：

1. `configure_high_dpi()`（须在 `QApplication` 之前）
2. `app.setStyle("Fusion")`
3. `app.setPalette(深色 QPalette)`——色值逐字复刻 `MainWindow._setup_style`
4. `app.setFont(QFont("Segoe UI", 9))`
5. `app.setStyleSheet(QToolTip 深底 QSS)`——复刻 `main.py:101`（QToolTip 是顶级窗口，不继承 palette）

**规则**：凡带 `__main__` 块的页面/模组 standalone 运行后样式异常（发白/控件变形），先检查是否复刻了 `MainWindow._setup_style` 的 app 级 palette + font；与 §30（祖先 QSS 补全）是两类不同机制——§30 是 QSS 级联问题，本节是 palette 缺失问题。

## 32. 开发环境 DLP 加密 CSV/XLSX/PDT/PDF → 禁止入 git 追踪路径

**现象**：本机开发环境（DLP 终端管控）对 `*.csv` / `*.xlsx` / `*.pdt` / `*.pdf` 四类格式**落盘即透明加密**；git 提交的是密文，无 DLP 环境的机器克隆后无法打开（Excel 报格式损坏等）。

**处理（2026-08 已执行）**：

- `.gitignore` 全局忽略 `*.csv / *.xlsx / *.pdt / *.pdf` 与 `Temp_Docs/`，从机制上拦截误提交（gitignore 不影响已追踪文件）。
- git 追踪路径内的 14 个此类文件已迁至 `Temp_Docs/`（gitignored，按原相对路径结构存放：`docs/user/**`、`ui/pages/pmu/pmu_1811/data/**`、`tests/_report_smoke/**`）。
- 根 [AGENTS.md](../../AGENTS.md) 硬红线 14：这四类格式禁止出现在任何 git 追踪路径；文档/参考资料放 `Temp_Docs/`，运行期产物写 `Results/` 等已忽略目录。

**遗留与注意**：

- `.trae/skills/` 与 `.agents/skills/` 下 60 个技能数据 CSV 仍被 git 追踪（**经确认保留现状**，避免破坏 ui-ux-pro-max 技能）；若未来被 DLP 重写加密，需评估 `git rm --cached` 停止追踪。
- `tests/_report_smoke/` 每次跑 `tests/_smoke_report.py` 会重新生成 CSV——已被全局 `*.csv` 忽略兜底，不会再入库。
- 需要给他人共享此类文件时走仓库外通道（网盘/IM），不要 `git add -f` 强推。

## 33. 独立模块 spec 打包缺 `ui/theme/qss` → 启动即 `FileNotFoundError`

**现象**：用 `spec/serialcom_module.spec` 打包独立串口窗口，EXE 启动即报 `FileNotFoundError: ...\_internal\ui\theme\qss\log_splitter.qss`，窗口打不开。

**根因**：入口 `serialCom_module_frame.py` import `ui.modules.*` 时必先执行 [ui/modules/__init__.py](../../../ui/modules/__init__.py)，其顶部 `from ui.modules.execution_logs_module_frame import ExecutionLogsFrame`（try/except 只吞 `ImportError`）；该模块在**模块级**调 `load_qss("log_splitter") / load_qss("log_frame")` 读 `ui/theme/qss/`。qss 是数据文件，PyInstaller 不会自动收集；spec 的 `datas` 只打了 `resources/` 两目录，缺 `ui/theme/qss` 即崩。

**规则**：

- 任何独立 spec（入口落在 `ui/modules/**` 或 `ui/pages/**` 下，如 `serialcom_module.spec` / `n6705c_datalog.spec`）必须在 `datas` 打包整目录 `(ui/theme/qss → ui/theme/qss)`（覆盖 `log_splitter / log_frame / start_button` 等全部模块级 `load_qss`），与 [kk_lab.spec](../../../spec/kk_lab.spec) 保持一致。`ui/pages/**` 入口经 `ui.styles` → `ui.widgets.start_sequence` 同样触发模块级 `load_qss("start_button")`（2026-09 n6705c_datalog 复发）。
- `try/except ImportError` 防不住**模块级文件读取**的 `FileNotFoundError`——新增带模块级资源加载的模块时，独立 spec 同步核对 `datas`。
- 参考修复：[serialcom_module.spec](../../../spec/serialcom_module.spec) `datas` 注释处（2026-08）；[n6705c_datalog.spec](../../../spec/n6705c_datalog.spec)（2026-09）；[_standalone_ui_common.py](../../../spec/_standalone_ui_common.py)（2026-11）。
- windowed 包的启动 traceback 会转成错误对话框，进程可能继续存活，关闭后仅表现为 ExitCode=1；smoke 禁止只凭“进程未退出”判成功，须确认真实首帧/清理日志，必要时用临时 console 构建取得异常。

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

## 39. 内嵌子页面销毁不走 closeEvent → 运行中 QThread 随页面析构崩溃（access violation）

**现象**：GPIO 页开启 Poll 0x50 轮询（或读写进行中）时关窗 / 销毁页面，进程 `Windows fatal exception: access violation`，faulthandler 指向页面文件。

**根因**：`QWidget.closeEvent` 只发给被 `close()` 的顶层窗口，MainWindow 内嵌子页面销毁时**收不到 closeEvent**；页内三条"死后仍触发"通道叠加：① `QThread(self)` 挂页面为父 → 运行中线程随父对象析构（Qt fatal）；② 静态 `QTimer.singleShot(ms, callable)` 无上下文对象 → 页面销毁后依然触发；③ `worker.finished.connect(lambda 捕获 self)` → 不随接收者销毁自动断开。

**修复范式**（[gpio_control_ui.py](../../../ui/pages/gpio/gpio_control_ui.py) 已落地）：

- `QThread()` **不挂父对象**，由 `finished → deleteLater` 自清理；
- 延迟回调一律用**页内子对象 QTimer**（`setSingleShot(True)`，销毁自动失效），禁静态 `singleShot(ms, callable)`；
- worker → 页面回调**只连绑定方法**（销毁自动断开）：闭包存页面属性（如 `_worker_done_cb`），信号统一经绑定分发器（`_on_worker_done`）调用；
- 页面实现 `cleanup_threads()` 并在 `CleanupMixin._perform_close_cleanup` 注册，兜底关窗清理；
- `thread.finished` 清理槽加 `sender()` 校验，防旧线程 finished 晚到清掉新线程引用。

## 40. IDE 文件工具写 `resources/icons/` 偶发不落盘（报成功但磁盘未变）

**现象**：Write/SearchReplace 改写 `resources/icons/*.svg` 返回成功且 Read 回显新内容，但磁盘文件长度/mtime 未变（Grep、Qt 渲染均为旧内容），疑似环境（DLP/EDR）拦截。

**对策**：改写 `resources/` 下文件后以 OS 层为准校验（`Get-Item Length/LastWriteTime` 或离屏渲染确认）；未生效时改用 PowerShell `[System.IO.File]::WriteAllText(...)` 落盘并复核。

## 41. APx500 在 SSH 会话 0 运行 Batch 测量触发模态窗口异常

**现象**：Signal Analyzer 抛出 `RunMeasurementError`，内部为 `InvalidOperationException: UserInteractive=False`；设置 `apx.Visible=False` 无效。

**对策**：APx `Start()` / Sequence Batch 必须在 Guest 交互桌面执行；Host 通过交互式计划任务启动 Guest 进程，并用 SSH 反向转发保持命令会话。Signal Analyzer 保持 `FFTSpectrum.Checked=True`，调用测量对象 `Start()` 返回后直接读取双通道；`AcquisitionCount=1` 是正常状态，不等待它达到 `Averages`，也不调用不存在的 `Stop()`。Demo Mode 不得作为真机验证结果。

**PSRR 实时监控**：切换到 Signal Analyzer / DC Level Sequence 可能关闭 Signal Path Setup Generator。PSRR 必须始终停留 Signal Path Setup，以 `SignalMeters.LevelMeter` 读取双路 Level，以 `FftSpectrumSignalMonitor.FFTSpectrum` 读取实时频谱，不调用 `Start()` / Sequence，也不使用 Bench Mode。VIN 首次读取时 ResetAverages 并缓存双通道，VOUT 复用同帧；必须用 `GetAllXValues/GetAllYValues(channel, VerticalAxis.Left)` 读取原始频谱，`GetXValues/GetValues` 会受当前图表显示范围裁剪（实测 10 Hz 被 20 Hz 显示下限剔除）。原始频率轴允许包含 0 Hz DC bin。扫频不得改写 OUTPUT 开关，只能由显式 OUTPUT OFF 或 Disconnect 关闭。

## 42. onefile 打包退出弹 "Failed to remove temporary directory"（%TEMP%\_MEIxxxxx 残留）

**现象**：onefile 单文件 exe 关闭窗口后弹 Warning 提示无法删除临时目录，`%TEMP%` 残留大量 `_MEIxxxxxx` 目录；直接跑 `main.py` 无此问题。

**根因**：onefile 运行需把全部 DLL 解压到 `%TEMP%\_MEIxxxxxx`，退出时由 bootloader 父进程删除该目录；本机安全软件（AisEsmEdr / SSDLP）的驱动在进程终止阶段挂住进程（实测进程 0 线程僵尸态存活 1h+，DLL 文件锁不释放），bootloader 清理必然失败。属驱动级拦截，应用层代码无法修复。

**对策**：打包统一用 **onedir（COLLECT）形态，禁 onefile**（模板见 [spec/kk_lab.spec](../../../spec/kk_lab.spec)：`EXE(exclude_binaries=True)` + `COLLECT`，`upx=False`）。onedir 无解压/清理环节，彻底规避且启动更快。历史残留 `_MEI*` 目录在无 KK_Lab 进程运行时可手动删除。

## 43. 任何 `rm.close()` 都会误杀其它仪器连接（pyvisa 共享 RM，双后端均中招）

**现象**：A 槽 N6705C（HiSLIP）已连接，再自动连接 B 槽 IT2705 后，A 的所有读写抛 `InvalidSession: Invalid session handle`（Datalog 混合录制 Start 直接失败）；disconnect / 扫描后其它仪器"莫名断线"也属此类。

**根因**：pyvisa `ResourceManager.close()`（highlevel.py）会**先逐个 close 该 RM 创建过的所有资源（`_created_resources`）再关 RM session**，docstring 明写 *"will also terminate connections obtained from other ResourceManager instances"*。且 IVI/system VISA 后端下 library 进程级单例、多次 `ResourceManager()` 返回**同一共享 RM**（`highlevel.py:2994` 复用）；pyvisa-py 后端实测同样跨 RM 误伤 HiSLIP session。factory `auto` 探测 IT2705 的一次性 probe `disconnect()` 触发 `rm.close()` 恰好踩雷（`tests/_visa_trace.log` 真机抓栈实锤）。

**规则**：

- **应用代码任何位置都禁止调用 `rm.close()`**——RM 生命周期归进程（退出由 pyvisa atexit 兜底），驱动 `disconnect()` 只关自身 `instr.close()`；扫描/探测只关自己打开的 probe session。`Resource.close()`（仅关本 session）不受影响可正常用。
- 已全量清理：驱动层（n6705c / it2705 / visa_instrument 基类 / mso64b / dsox4034a / 53230A / 34461A / rohde_schwarz base）、core 扫描（search_worker / visa_scan / registry 三处）、UI 断开与清理（cleanup_mixin / n6705c_module_frame / consumption_test view_device）。新驱动/新扫描照此办理。
- 此前"判 `@py` 后端再跳过"的条件守卫不充分——系统 VISA 可用的机器同样中招（本机真机环境即 visa32.dll 正常工作），故改为无条件禁止。

## 44. QWidget 居首的多继承把 Mixin 里的 `eventFilter` 遮蔽成 QObject 空实现

**现象**：Datalog 页波形点击无法选中（连带通道拖拽 offset、选中通道滚轮缩放、Marker 线拖拽、清除标记按钮 hover 图标全部静默失效），无任何报错。

**根因**：`class N6705CDatalogUI(QWidget, ConnectionViewMixin, ..., PlotViewMixin, ...)` —— QWidget 居首继承时，C3 MRO 中 `QObject` 排在所有 Mixin **之前**，`eventFilter` 属性解析命中最先的 `QObject.eventFilter`（C++ 空实现，返回 False），`PlotViewMixin.eventFilter` 永远不会被分派。巨石拆分（ea2bf1f，2026-10-23）把 `eventFilter` 从页面类本体挪进 Mixin 后即引入。

**规则**：

- **页面类 = QWidget + Mixin 列表时，Mixin 内禁止定义与 QObject/QWidget 同名的虚函数**（`eventFilter` / `event` / `closeEvent` / `resizeEvent` / `paintEvent` / `changeEvent` / `enterEvent` / `leaveEvent` 等），一律在页面类本体显式绑定，如 `eventFilter = PlotViewMixin.eventFilter`（[datalog_ui.py](../../ui/pages/power_analyzer/datalog/datalog_ui.py) 类首）。
- Mixin 内**禁止** `super().eventFilter(obj, event)`：Mixin 位于 MRO 尾段，`super()` 链上只剩 `object`，直接 `AttributeError`；不拦截事件就 `return False`（等效基类实现）。遮蔽修复前该调用是死代码，遮蔽解除后才暴露。
- 排查这类"事件静默不响应"先看类声明顺序，再确认目标方法是否被 MRO 前段的 Qt 基类遮蔽。
- Qt 事件调试注意：手工 `QMouseEvent(...)` + `QApplication.sendEvent` 在 Qt6 不触发 scene→item 的 press 配送（复现结果是假的），必须用 `QTest.mouseClick`。

## 45. Tab 容器一次性构建全部子页 → 首次导航卡顿数秒（Windows 真机）

**现象**：PMU Test 首次进入（侧边栏直点任一子项）卡顿数秒；offscreen 平台复现不明显（构造 ~1.9s vs 真机 ~5.5s）。

**根因**：两层叠加——① Windows 真机进程内**首个大型样式化控件树的 polish/渲染**（典型落点 `ExecutionLogsFrame.wrap_with` 的 `QSplitter.addWidget`，实测单次 ~2.15s）是一次性成本，被第一个构建的页面吸收；② `PMUTestUI._create_layout` 曾一次性构建全部 8 个子页（含两个 GPADC 级重型页），把所有一次性成本 + 全量构造都压在首次导航上。

**规则**：

- 隐藏 tabBar 的 Tab 容器子页一律**懒加载**：占位 `QWidget()` 占槽位，`set_current_test` 经 `_ensure_subpage` 首次选中才构建并 `removeTab/insertTab` 原位替换（保持索引/标签不变），信号连接与仪器同步随构建执行；未构建子页属性为 `None`，`get_test_config` 等分发接口对 `None` 降级（范式见 [pmu_test_ui.py](../../ui/pages/pmu_test/pmu_test_ui.py)）。已铺开：pmu_test / charger_test / consumption_test / vmin_hunter；module_test 为 `QStackedWidget` 变体（`removeWidget/insertWidget` 替换期间必须 `blockSignals` 防索引平移误触发 `currentChanged`→CommandBar 误绑占位页）。容器构造时先建默认子页，`set_current_test(selected)` 再建目标页——直选非默认子页首进会建 2 页，属预期。
- 性能排查须区分**真机 vs offscreen**：offscreen 无真实 polish/字体/主题初始化，构造耗时差 3 倍属正常；真机测量可用 `widget.grab()` 强制渲染（不弹窗）。进程级一次性成本勿误判为某页面自身缺陷（换序构建对照即可定位）。
- **计时/冒烟脚本禁污染 user_data**：`ConfigMemory.bind` 也挂变更信号自动写盘（不止 `watch`），`aboutToQuit` 还会兜底 `save_now`——脚本须同时禁 `watch/restore/bind/save_now`，或先补丁 `resource_path.get_user_data_dir` 到临时目录再 import UI（后导入的 from-import 才绑到隔离路径）。真实 MainWindow 冒烟曾把用户 consumption 芯片/固件配置覆写为 Mock 默认值（靠 git restore 找回）。

## 46. Auto-Baud 运行时重扫后日志出现大段假 `[RX(HEX)] 00 00`（驱动垃圾缓冲未清）

**现象**：串口日志偶发数千字节的全 00 HEX 突发，常紧跟二进制握手帧（如 `BE 19 ...`）之后；其它串口工具看同一设备无此现象。

**根因**：二进制帧被 `score_rx_data` 评低分 → Auto-Detect runtime rescan 在**活连接**上逐个切候选波特率；设备仍按原波特率发流，错误波特率下 Windows 驱动收进大量帧错误字节（典型 0x00）塞满 RX 缓冲。扫描结束 `_restore_baudrate` 只恢复波特率不清缓冲，`_sc_on_auto_baud_thread_cleanup` 重启读线程后把积压垃圾一次性读进日志。系统日志默认隐藏（`_sc_show_system_log=False`），rescan 提示不可见，故看似"凭空出现"。

**规则**：

- 凡在活连接上做过波特率试探/切换，恢复读线程前必须 `reset_input_buffer()` 清驱动 RX 缓冲（错误波特率期间的字节全是垃圾，丢弃是正确语义）；统一在 `_sc_on_auto_baud_thread_cleanup` 重启读线程前执行。
- 禁止改为在显示层过滤全 00 段——违反"保留原始 HEX"契约（见 ui/modules/AGENTS.md ASCII-HEX 条），会误杀真实数据。
- 排查此类"假数据"先怀疑本工具自身的旁路操作（重扫/切参数/双读线程），再怀疑设备；对照其它串口工具是有效判据。

## 47. 串口设备拔出闪退（abort）：wait 超时后跨线程关句柄 / 析构 worker

**现象**：连接中的串口物理拔出后进程无声 abort；`serial_crash.log` faulthandler 仅主线程停在 `app.exec()`（无 Python 槽帧），`serial_diag.log` 无 CRITICAL。判据同 §26：仅主线程的 abort ≈ Qt 线程/对象生命周期损坏，而非野指针。另一铁证：切端口日志里 `Read error: 句柄无效` 出现在新 `Connected` **之后**——旧读线程仍阻塞时句柄已被主线程 close。

**根因**：设备拔出后读线程阻塞在 Win32 `ClearCommError`/`ReadFile`，`_stop_serial_read` 的 `wait(2000)` 超时后仍：① 置空无父对象 worker 的最后 Python 引用 → 主线程跨线程析构运行中线程的 QObject；② 调用方继续 `conn.close()` 关掉仍被读线程占用的句柄（跨线程未定义行为）。另 `worker.finished → thread.quit` 默认队列连接（QThread 对象亲和主线程），主线程阻塞在 wait() 时 quit 无法送达，线程滞留放大竞态。

**修复**：
- `core/serial_io/read_worker.py` 增 `SerialReadWorker.close_on_exit()` + 模块级 `retire_read_thread(thread, worker)`：wait 超时把句柄关闭移交 worker 退出前执行，线程/worker 引用保活到真正 finished（惰性清理），调用方不得再 close。
- 三处读线程装配 `worker.finished.connect(thread.quit, Qt.DirectConnection)`（quit 线程安全）。
- 主/额外/浮窗/`SerialSession` 断开路径据 `_stop_*` 返回 bool 决定是否 close；`close_serial` 先停读线程再 `cleanup_all()`（session.cleanup 会 close 主句柄）。
- 热插拔重扫 `singleShot(0)` → `singleShot(50)`（§26 规则：finished 回调链里再起 QThread 须正延迟）。

**规则**：凡 `QThread.wait()` 可能超时的 IO 线程，超时后禁止丢引用/跨线程关资源句柄；资源关闭移交 worker 自身退出前执行，引用保活到 finished。`clicked` 等带默认参信号禁直连 `xxx.emit`（0 参发射致缺参 TypeError），用 lambda 显式传值。

## 48. Windows 原生输入回调中同步打开模态对话框（0x8001010d）

**现象**：打包版间歇性无声退出，`faulthandler` 记录 `Windows fatal exception: code 0x8001010d`；可仅停在主 `app.exec()`，也可停在 Settings 的 `QDialog.exec()`，无 Python 异常。

**根因**：`0x8001010d = RPC_E_CANTCALLOUT_ININPUTSYNCCALL`。按钮 `clicked` 等原生输入回调里直接创建模态窗口并进入嵌套 `exec()`，Windows 仍在分发输入同步调用，Qt 的 OLE / UI Automation 出站 COM 调用可能被拒绝并导致原生 abort。

**规则**：从鼠标 / 键盘输入槽打开模态对话框时，把整个“构造 + exec”入口经 `QTimer.singleShot(0, self, bound_method)` 投递到下一轮事件循环，禁止只延迟对话框内部某一阶段；必须带 `self` 上下文防页面销毁后回调。参考 `toolbar_mixin.py` Settings 绑定与 `test_serialcom_mixin_assembly.py` 的异步回归用例。

## 49. `QScrollArea` 内表格 / 代码块撑宽容器 → 关闭横向滚动条后直接裁右缘

**现象**：AI 回复含 Markdown 表格时，聊天内容最小宽度超过面板视口；外层 `QScrollArea` 又关闭横向滚动条，导致同一气泡内正文与表格右侧一起被裁。

**根因**：`QLabel.wordWrap=True` 仍可能把最长单词宽度计入 `minimumSizeHint`，经 `QGridLayout → 气泡 → QScrollArea.widget` 逐级向上传播；`QPlainTextEdit.NoWrap` 的默认最小宽度也会撑宽代码块。

**规则**：GFM 表格统一由 [markdown_renderer.py](../../ui/ai/markdown_renderer.py) 生成 Styled HTML，在 `_RichTextView` 内按视口 `setTextWidth()` 重排并精确测高，水平 `minimumSizeHint` 必须为 0；不换行代码编辑器保持 `QSizePolicy.Ignored`，只在自身视口内提供横向滚动。禁止恢复原生 `_DataTable` / `_TableCellLabel`，此类修复须覆盖窄面板及反复 resize，不能只隐藏横向滚动条。

## 50. AI 流式长回复逐 token 重建控件 / 附件线程双向析构卡顿

**现象**：Single DCDC 附件生成多表格测试序列时，UI 连续数十秒不响应，内存可涨数 GiB；PDF 附件选择也有秒级停顿。

**根因与修复**：
- `ChatView.append_stream_delta` 旧实现每个增量都销毁并重建全部 Markdown / 代码 / 表格控件，长回复形成二次增长的布局与 DeferredDelete 队列。现保留 80ms 合并节流，并由 `_MarkdownBubble` 仅扫描未提交后缀：闭合块进入 `_committed_blocks` 永久冻结，唯一活跃尾部原地渲染 Styled HTML / 更新代码编辑器；结束先补齐未 flush 增量再定型，全文不一致才回退全量渲染。禁止重绘已提交块，智能粘底不得抢用户滚动条。
- PDF/文本读取在 [ai_assist_panel.py](../../ui/ai/ai_assist_panel.py) 统一走 `_AttachmentWorker`，解析期间禁止发送；`pypdf` 首次导入还会扫描 PATH 中的 `jbig2dec`，必须留在后台线程。
- PySide6 下主线程析构 QThread 等待工作线程、工作线程析构 Worker 又等待 GIL 可形成死锁；Worker/QThread 回收延后 50ms，并在定时回调闭包中保留 Worker 引用，禁止同帧跨线程 `deleteLater` 后立刻释放包装对象。

## 51. 左侧导航固定实体宽度，由外层视口裁切（零跳变）

**规则**：`left_nav` 永远固定为展开宽 `187px`，动画只改变 `left_nav_overlay` 的 `52↔187px` 裁切宽度；实体导航仅在主内容区 Resize 时同步高度，动画运行中须同步更新 `startValue/endValue` 高度。顶部使用固定 `28px` 槽位，分组使用固定 `16px` 的 `SidebarGroupHeader` 自绘细线 / 英文标题，禁止靠显隐头部或分组改变布局。

- 展开期禁止逐帧重排 `left_nav`、对头部显隐或 `unpolish/polish`；覆盖阴影用主内容区渐变条，Unpinned Hover 不得改变 `main_splitter.sizes()`，Pinned 才切换占位宽度。
- 按钮、Help 与分组线的可见宽度必须扣除右侧 `6px` 边距及 `1px` overlay 边框，保证收起态左右各留 `6px` 且不压盖边框；overlay 需启用 `WA_StyledBackground`。
- overlay 与自绘按钮启用 `WA_Hover`，连续滑入监听 `QEvent.HoverMove`；Pinned 下键盘快捷键切页仅在 `sender.underMouse()` 时请求子菜单，避免快捷键误弹浮层。
- 参考实现：[nav_controller.py](../../../ui/nav_controller.py)、[sidebar_nav_button.py](../../../ui/widgets/sidebar_nav_button.py)、[instrument_status.py](../../../ui/instrument_status.py)；回归见 [tests/test_nav_layout_smoke.py](../../../tests/test_nav_layout_smoke.py) 与 [tests/test_sidebar_hover_smoke.py](../../../tests/test_sidebar_hover_smoke.py)。
