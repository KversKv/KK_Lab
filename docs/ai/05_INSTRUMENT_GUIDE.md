# 05 - 仪器驱动参考

> 📌 何时读我：需要查目录归属、基类 / 形态、驱动契约、参考实现、反模式等**参考信息**时。
> ⚠️ 操作流程与骨架已抽到 skill `.agents/skills/add-instrument-driver/SKILL.md`（按 description 触发）；本文件只保留参考信息，避免双份漂移。

---

## 1. 目录归属

```
instruments/
├── scopes/<厂商>/<型号>.py          # 示波器
├── power/<厂商>/<型号>.py           # 电源分析仪
├── chambers/<型号>.py               # 温箱 / 负载
├── adapters/<型号>.py               # 通信适配器
├── digitMultimeter/ · frequencyCounter/ · MCU_IO/ · wirelessConnectivityTester/ · audioPrecision/
└── base/ · factory.py · mock/
```

## 2. 基类与形态

| 通信方式 | 建议 |
|---|---|
| VISA（USB / GPIB / TCPIP / Serial-VISA） | 继承 [base/visa_instrument.py](../../instruments/base/visa_instrument.py)，或按同目录惯例写独立类 |
| 原生 pyserial / Modbus | 继承 [base/instrument_base.py](../../instruments/base/instrument_base.py) |
| USB-HID / 自定义 DLL | 继承 `InstrumentBase`，自行实现读写 |

业务异常统一抛 [base/exceptions.py](../../instruments/base/exceptions.py)（`InstrumentError` / `InstrumentConnectionError` / `MeasurementError`）。

## 3. 驱动必备契约

- 实现 `connect / disconnect / is_connected / identify` + 业务方法；`is_connected()` 不假设恒真，读写前设超时保护（03§6）。
- 日志统一 `log_config.get_logger(__name__)`；异常 `logger.error(..., exc_info=True)`；禁 `print`、禁裸 `except`。
- VISA 后端：默认 `ResourceManager()` + 可选 `visa_library` + 失败回退 `'@py'`（03§21）；**禁** `rm.close()`（03§43）。
- 地址强制传参、禁硬编码（空串抛 `ValueError`；实验室预设统一读 `resources/instrument_addresses.json`）。
- 数值解析用 `strip()`，**禁** `[:-1]`（会截掉指数末位）。
- **禁** import `QtWidgets`（红线 #2）；Raw Socket 须配 `read_termination = write_termination = "\n"`。

## 4. 参考实现

| 类型 | 参考 |
|---|---|
| VISA 独立类 + 后端回退 | [keysight_53230A.py](../../instruments/frequencyCounter/keysight_53230A.py) |
| 电源分析仪 | [n6705c.py](../../instruments/power/keysight/n6705c.py) |
| 示波器基类风格 | [dsox4034a.py](../../instruments/scopes/keysight/dsox4034a.py) |
| 工厂 + Mock | [factory.py](../../instruments/factory.py) · [mock_instruments.py](../../instruments/mock/mock_instruments.py) |

## 5. 反模式（禁止）

- ❌ 仪器类里 `from PySide6.QtWidgets import ...`
- ❌ 仪器类里 `print()` / `except: pass` 吞异常
- ❌ 硬编码 VISA 资源 / 写死 `'@py'` / 调 `rm.close()`
- ❌ 忘记写 `MockXxx` 或忘记在 factory 注册
