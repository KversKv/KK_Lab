# 03 坑点 · 线程 / 生命周期（§N 索引见 [03_GOTCHAS.md](../03_GOTCHAS.md)）

> 📌 何时读我：改 QThread / Worker / `moveToThread`、页面销毁、模态框时序时。
> §N 编号全局稳定、**永不重排**；跨文件引用一律写 `03§N`。
> 本文件是 [03_GOTCHAS.md](../03_GOTCHAS.md) 索引登记的分域正文，坑点唯一事实源。

---

## 7. 长耗时 IO 阻塞 UI（高频坑）

- VISA `query` 动辄几十 ms 到数秒。
- `dldtool.exe` 下载过程秒级。
- 温箱温度稳定等待分钟级。

**一律放到 QThread 或 `QTimer.singleShot(0, ...)` 异步回调**。违反会卡死界面。

## 8. QThread 生命周期

- 使用 `QObject + moveToThread`，不要继承 `QThread` 再 override `run`（项目约定风格）。
- 线程结束必须 `quit() → wait()`，否则主窗口关闭时会崩溃。
- 跨线程只用 Signal/Slot，禁止在子线程直接操作主线程 Widget。

## 19. `QApplication` 只能创建一次

若在子脚本 / 工具里复用模块，注意不要重复 `QApplication(sys.argv)`。使用 `QApplication.instance()` 判断。

## 39. 内嵌子页面销毁不走 closeEvent → 运行中 QThread 随页面析构崩溃（access violation）

**现象**：GPIO 页开启 Poll 0x50 轮询（或读写进行中）时关窗 / 销毁页面，进程 `Windows fatal exception: access violation`，faulthandler 指向页面文件。

**根因**：`QWidget.closeEvent` 只发给被 `close()` 的顶层窗口，MainWindow 内嵌子页面销毁时**收不到 closeEvent**；页内三条"死后仍触发"通道叠加：① `QThread(self)` 挂页面为父 → 运行中线程随父对象析构（Qt fatal）；② 静态 `QTimer.singleShot(ms, callable)` 无上下文对象 → 页面销毁后依然触发；③ `worker.finished.connect(lambda 捕获 self)` → 不随接收者销毁自动断开。

**修复范式**（[gpio_control_ui.py](../../../ui/pages/gpio/gpio_control_ui.py) 已落地）：

- `QThread()` **不挂父对象**，由 `finished → deleteLater` 自清理；
- 延迟回调一律用**页内子对象 QTimer**（`setSingleShot(True)`，销毁自动失效），禁静态 `singleShot(ms, callable)`；
- worker → 页面回调**只连绑定方法**（销毁自动断开）：闭包存页面属性（如 `_worker_done_cb`），信号统一经绑定分发器（`_on_worker_done`）调用；
- 页面实现 `cleanup_threads()` 并在 `CleanupMixin._perform_close_cleanup` 注册，兜底关窗清理；
- `thread.finished` 清理槽加 `sender()` 校验，防旧线程 finished 晚到清掉新线程引用。

## 44. QWidget 居首的多继承把 Mixin 里的 `eventFilter` 遮蔽成 QObject 空实现

**现象**：Datalog 页波形点击无法选中（连带通道拖拽 offset、选中通道滚轮缩放、Marker 线拖拽、清除标记按钮 hover 图标全部静默失效），无任何报错。

**根因**：`class N6705CDatalogUI(QWidget, ConnectionViewMixin, ..., PlotViewMixin, ...)` —— QWidget 居首继承时，C3 MRO 中 `QObject` 排在所有 Mixin **之前**，`eventFilter` 属性解析命中最先的 `QObject.eventFilter`（C++ 空实现，返回 False），`PlotViewMixin.eventFilter` 永远不会被分派。巨石拆分（ea2bf1f，2026-10-23）把 `eventFilter` 从页面类本体挪进 Mixin 后即引入。

**规则**：

- **页面类 = QWidget + Mixin 列表时，Mixin 内禁止定义与 QObject/QWidget 同名的虚函数**（`eventFilter` / `event` / `closeEvent` / `resizeEvent` / `paintEvent` / `changeEvent` / `enterEvent` / `leaveEvent` 等），一律在页面类本体显式绑定，如 `eventFilter = PlotViewMixin.eventFilter`（[datalog_ui.py](../../../ui/pages/power_analyzer/datalog/datalog_ui.py) 类首）。
- Mixin 内**禁止** `super().eventFilter(obj, event)`：Mixin 位于 MRO 尾段，`super()` 链上只剩 `object`，直接 `AttributeError`；不拦截事件就 `return False`（等效基类实现）。遮蔽修复前该调用是死代码，遮蔽解除后才暴露。
- 排查这类"事件静默不响应"先看类声明顺序，再确认目标方法是否被 MRO 前段的 Qt 基类遮蔽。
- Qt 事件调试注意：手工 `QMouseEvent(...)` + `QApplication.sendEvent` 在 Qt6 不触发 scene→item 的 press 配送（复现结果是假的），必须用 `QTest.mouseClick`。

## 48. Windows 原生输入回调中同步打开模态对话框（0x8001010d）

**现象**：打包版间歇性无声退出，`faulthandler` 记录 `Windows fatal exception: code 0x8001010d`；可仅停在主 `app.exec()`，也可停在 Settings 的 `QDialog.exec()`，无 Python 异常。

**根因**：`0x8001010d = RPC_E_CANTCALLOUT_ININPUTSYNCCALL`。按钮 `clicked` 等原生输入回调里直接创建模态窗口并进入嵌套 `exec()`，Windows 仍在分发输入同步调用，Qt 的 OLE / UI Automation 出站 COM 调用可能被拒绝并导致原生 abort。

**规则**：从鼠标 / 键盘输入槽打开模态对话框时，把整个“构造 + exec”入口经 `QTimer.singleShot(0, self, bound_method)` 投递到下一轮事件循环，禁止只延迟对话框内部某一阶段；必须带 `self` 上下文防页面销毁后回调。参考 `toolbar_mixin.py` Settings 绑定与 `test_serialcom_mixin_assembly.py` 的异步回归用例。

