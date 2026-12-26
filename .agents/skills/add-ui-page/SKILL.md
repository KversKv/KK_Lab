---
name: add-ui-page
description: 在 KK_Lab 的 ui/pages/ 下新增或修改功能页面（含配套 core 测试流程）时使用。覆盖页面落位、Mixin 与样式复用、日志区装配、业务执行链、侧边栏注册、帮助 HTML、SVG 图标、ConfigMemory / AI 契约接入、Mock 与真机验证、收尾同步。
---

# 新增 UI 页面（操作流程）

> 参考信息（分包结构、代码骨架、参考页面、反模式）见 [06_PAGE_GUIDE.md](../../../docs/ai/06_PAGE_GUIDE.md)；core 侧测试流程见 [07_TEST_GUIDE.md](../../../docs/ai/07_TEST_GUIDE.md)；勾选项见 [08_CHECKLISTS.md](../../../docs/ai/08_CHECKLISTS.md)「✅ 新增 UI 页面 / 新增测试流程」。
> 共性契约见 [ui/pages/AGENTS.md](../../../ui/pages/AGENTS.md)；硬红线以根 [AGENTS.md](../../../AGENTS.md) 为准；UI 坑点先查 [03_GOTCHAS.md](../../../docs/ai/03_GOTCHAS.md) 索引，再按 §N 读 `docs/ai/gotchas/qss_layout.md` / `threading.md`。

## 步骤

1. **落位**：按功能归类放 `ui/pages/<分组>/`；全新大类新建子包并加 `__init__.py`（可声明 `MODULE_VERSION`，见 [10_VERSIONING.md](../../../docs/ai/10_VERSIONING.md)）。
2. **建页面**：多继承 `QWidget` + `ui/modules/` 下连接 Mixin（`n6705c_module_frame` / `oscilloscope_module_frame` / `chamber_module_frame` 等）。
   - 样式走 `ui/styles/` + `get_page_base_qss()` + `apply_qss(widget, name)`；**禁**散写大段 `setStyleSheet`；间距用 `dp()`。
   - **禁** `setFixedHeight()`、父级 QSS 禁裸 `min-height`（红线 #8，03§24）；控件钉高用纯 QSS `#objectName` 的 `min-height == max-height`。
   - 日志区经 `ExecutionLogsFrame.wrap_with(...)` + `QSplitter(Qt.Vertical)`（红线 #7）；数值 `QLabel` 带单位（红线 #6）；UI 文本一律专业简洁英文、无 Emoji（红线 #4）。
3. **业务执行链**：UI 只读参数 → 交 `core/<feature>/` 编排（`QObject + moveToThread`，禁继承 `QThread` 重写 `run`）→ 经 Signal/Slot 回写 UI；**禁**在槽函数阻塞 IO / `time.sleep` / 子线程直接改控件。
   - 停止与异常：每条退出路径都要 `emit finished(...)`，长等待拆 50ms 片轮询停止标志。
4. **侧边栏注册**：在 `ui/main_window.py` import 页面类、插入 `QStackedWidget`、加 `SidebarNavButton` 并连 `clicked → setCurrentIndex`；`Ctrl+1~0` 已被现有 10 页占用，新页用其它快捷键或无快捷键。
5. **帮助 HTML**：`helps/<page_key>.html`（样式参考同分组既有文件），页面「?」按钮用 `QDesktopServices.openUrl(QUrl.fromLocalFile(...))` 打开；改动页面功能须同步更新帮助与引导步骤。
6. **图标**：仅 SVG，放 `resources/` 对应子目录；禁位图、禁 Emoji。
7. **可选接入**：
   - 配置自动记忆：页尾接 `ConfigMemory("<group>/<ns>")`，接口页走 `bind_interface` + `apply(..., silent=True)` + `watch(self)`。
   - AI 受控：实现 `AIControllablePage`（`core/ai/page_contract.py`），以 `apply_config_to_controls` 作单一写入口（含线程边界校验）。
   - 多子页容器：占位 tab + `_ensure_subpage` 懒加载（03§45），未建子页属性为 `None`，分发/清理接口须 `None` 守卫。
8. **结果落盘**：`Results/<功能>_<chip>_<时间戳>.csv`（先 `os.makedirs("Results", exist_ok=True)`）；CSV / XLSX / PDT / PDF 禁入 git 追踪路径（红线 #13）。
9. **验证**：Mock 模式（`DEBUG_MOCK = True`）跑通全链路；有硬件时真机验证；动了公共 Mixin / 样式则列出受影响页面逐一回归；`$env:QT_QPA_PLATFORM="offscreen"; python -m pytest -m qt`。
10. **收尾**：按 [closeout-sync](../closeout-sync/SKILL.md) 同步 `DIRECTORY_STRUCTURE.txt` / `helps/` / `spec` / `requirements.txt`；新坑点写对应 `docs/ai/gotchas/*.md` 并在索引登记 §N。

## core 测试流程骨架（配套页面）

```python
from dataclasses import dataclass
from PySide6.QtCore import QObject, QThread, Signal
from log_config import get_logger

logger = get_logger(__name__)


@dataclass
class FreqResponseParams:
    chip: str
    freqs_hz: list[float]


@dataclass
class FreqResponsePoint:
    freq_hz: float
    gain_db: float


class FreqResponseTest(QObject):
    progress = Signal(int)
    point_ready = Signal(object)
    finished = Signal(bool, str)

    def __init__(self, params, n6705c, scope):
        super().__init__()
        self._params, self._n6705c, self._scope = params, n6705c, scope
        self._abort = False

    def start(self):
        self._thread = QThread()
        self.moveToThread(self._thread)
        self._thread.started.connect(self._run)
        self._thread.start()

    def stop(self):
        self._abort = True

    def _run(self):
        try:
            for i, f in enumerate(self._params.freqs_hz):
                if self._abort:
                    break
                self.point_ready.emit(FreqResponsePoint(f, self._scope.measure_amplitude(1)))
                self.progress.emit(int((i + 1) * 100 / len(self._params.freqs_hz)))
            self.finished.emit(True, "done")
        except Exception as e:
            logger.error("FreqResponseTest failed: %s", e, exc_info=True)
            self.finished.emit(False, str(e))
        finally:
            self._thread.quit()
            self._thread.wait()
```

- **禁**继承 `QThread` 重写 `run`；停止用 `_abort` 软停，长阻塞等待拆 50ms 片轮询。
- 每条退出路径都要 `emit finished(...)`；结果 CSV 落 `Results/`（时间戳 + 芯片型号）。

## 交付前自检

- 页面未直调仪器（经 `instruments.factory.create_*`）；槽函数无阻塞 IO；跨线程仅 Signal/Slot。
- 无 `print` / 裸 `except` / `setFixedHeight` / Emoji / 中文 UI 文本。
- 侧边栏入口 + `helps/` HTML + `Results/` 落盘齐全；Mock 模式跑通。
- 未执行 `git commit`（除非用户要求）。
