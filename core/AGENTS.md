# core/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../AGENTS.md)。本文件覆盖 `core/` 通用编排契约与跨子包坑点；专题指引见 [core/ai/AGENTS.md](./ai/AGENTS.md) 与 [core/module_test/AGENTS.md](./module_test/AGENTS.md)。

## 加载指针

- AI 子系统 → [ai/AGENTS.md](./ai/AGENTS.md)
- Module Test 测试项与报告 → [module_test/AGENTS.md](./module_test/AGENTS.md) · [module_test/report/AGENTS.md](./module_test/report/AGENTS.md)
- 测试流程 / 架构 / 重构范式 → @see [07_TEST_GUIDE](../docs/ai/07_TEST_GUIDE.md) · [04_ARCHITECTURE](../docs/ai/04_ARCHITECTURE.md) · ADR [005](../docs/ai/decisions/005-monolith-refactor.md)

## 职责与核心契约

- **无 UI 依赖**：`core/` 禁 import `QtWidgets` / `QtGui`（Worker 仅用 `QtCore`）；需用户决策时走「信号请求 + `threading.Event` 阻塞应答（可响应 Stop）」范式（参考 [pmu_test/gpadc/gpadc_worker.py](./pmu_test/gpadc/gpadc_worker.py)）。
- **四分范式（ADR 005）**：新功能按 `*_ui.py`（`ui/pages/`）/ `*_controller.py` / `*_worker.py`（仅 QtCore）/ `*_analysis.py`（**纯 Python 无 Qt**，pytest 直测）拆分。
- **测试类统一接口**：信号 `progress(int)` / `point_ready(object)` / `finished(bool, str)` + `start()` / `stop()`；线程用 `QObject + moveToThread`（禁继承 `QThread.run`），`finally` 必 `thread.quit(); thread.wait()`；`stop()` 以 `_abort` 软停止为主，不得断开共享会话。
- **基础设施唯一入口**：
  - 串口 IO 唯一入口 = `core/serial_io/`（`serial_backend` 无 Qt，`serial_session(+manager)` 仅 QtCore），UI 禁 `import serial`；`SerialReadWorker.run()` 结束（含异常）必发 `finished`，调用方据此 `quit + deleteLater + 清引用`。
  - VISA `*IDN?` 扫描唯一入口 = `core/instruments/visa_scan.py`（`discover_visa_by_idn` / `VisaIdnScanWorker`）；连接态单点订阅走 [instruments/connection_hub.py](./instruments/connection_hub.py)。
  - 芯片配置读 [chips/bes_chip_configs/](../chips/bes_chip_configs/)，结果落 `Results/<功能>_<型号>_<时间戳>.csv`（写前 `makedirs`）。

## 局部约定与坑点

- **VISA 探测禁止并发**：`n6705c/search_worker.py` 与 `visa_scan.py` 必须串行探测——IVI-VISA 多线程并发 `viOpen/viRead/viClose` 会触发堆损坏崩溃（`0xc0000374`）；纯 socket 网段扫描可并发。
- **Worker `finished` 槽链重启线程**：禁 `QTimer.singleShot(0, ...)`（与清理竞态致无声闪退），须 `singleShot(>=50ms)`（@see 03§26）。
- **`dcdc_analysis.generate_current_points`**：Linear/Log 必含 `end_current_a`（近重 `1e-9` 去重）；Custom 取 `custom_points`（abs/剔 0/去重/升序，空表回落 `[start_a, end_a]`）。
- **Orchestrator 裸变量名校验**：`schema.validate_param_schema(node, known_variables=None)` 仅放行前序节点已产生的变量名，外部注入变量必须用 `${name}`。
