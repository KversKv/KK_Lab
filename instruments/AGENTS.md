# instruments/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../AGENTS.md)。本文件覆盖通用仪器驱动契约与基础坑点；具体仪器专题见下级 `AGENTS.md`。

## 加载指针

- 电源分析仪（N6705C / IT2705 / ELOG / ARB）→ [power/AGENTS.md](./power/AGENTS.md)
- 示波器（DSOX4034A / MSO64B / 16×时基 / FastCapture）→ [scopes/AGENTS.md](./scopes/AGENTS.md)
- Audio Precision（APx525 / VM-SSH 调试链）→ [audioPrecision/AGENTS.md](./audioPrecision/AGENTS.md)
- 新增驱动指南 / 跨模块坑 → @see [05_INSTRUMENT_GUIDE](../docs/ai/05_INSTRUMENT_GUIDE.md) · [03_GOTCHAS](../docs/ai/03_GOTCHAS.md)

## 驱动布局与通用契约

- **布局**：`instruments/<类型>/<厂商>/<型号>.py`（`scopes / power / chambers / digitMultimeter / frequencyCounter / MCU_IO / wirelessConnectivityTester / audioPrecision`）。
- **继承与异常**：继承 [base/instrument_base.py](./base/instrument_base.py)（实现 `connect / disconnect / is_connected / identify`），VISA 优先继承 [base/visa_instrument.py](./base/visa_instrument.py)；业务异常统一抛 [base/exceptions.py](./base/exceptions.py)。
- **工厂 + Mock 强制配对**：统一经 [factory.py](./factory.py) 创建，新增驱动须同步注册 factory 并在 [mock/mock_instruments.py](./mock/mock_instruments.py) 添加同接口 `MockXxx`（ADR 001；改 `DEBUG_MOCK` 需重启）。
- **VISA 后端与地址**：默认 `ResourceManager()`，构造接受可选 `visa_library`，失败回退 `'@py'`（@see 03§21）；地址强制传参禁硬编码（空串抛 `ValueError`，`__main__` 用 `KK_LAB_*_RESOURCE`，实验室预设统一读 `resources/instrument_addresses.json`）。

## 通用与外设坑点

- **禁调 `rm.close()`**：会连带关闭进程内其他仪器 session（IVI 与 `@py` 均复现，@see 03§43）；`disconnect()` 只 `instr.close()`，扫描只关自开 session。
- **VISA 数值解析禁 `[:-1]`**：必须用 `strip()`，无换行时 `[:-1]` 会截掉指数末位（`E-01 → E-0` 放大 10 倍）。
- **断线保护**：`is_connected()` 不假设恒真，读写前须设超时保护并记录日志（@see 03§6）。
- **温箱（VT6002 / Chambers）**：Modbus RTU（CRC16）超时建议 2–3s（@see 03§13）；USB-RS485 瞬时拒写（`WriteFile AccessDenied`）靠 `disconnect()+connect()` 恢复；`TemperatureStabilizer(max_read_failures>0)` 连续读失败抛 `RuntimeError` 防干等 watchdog。
- **CH9114F 高阻语义（`MCU_IO/ch9114f.py`）**：`iFuncSet=0` 会交回芯片默认功能（非高阻）；真高阻 = `iFuncSet=1`（保持 GPIO）+ `iSetDirOut=0`（浮空输入）。DLL 无独立上下拉 API，`in_pull` 等同浮空输入。
