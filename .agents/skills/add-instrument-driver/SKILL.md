---
name: add-instrument-driver
description: 在 KK_Lab 的 instruments/ 下新增或修改一款仪器驱动（示波器 / 电源分析仪 / 温箱 / 适配器 / 频率计）时使用。覆盖分类与基类选择、驱动骨架、factory 注册、Mock 同步、包导出、Mock 与真机验证、打包清单与收尾同步。
---

# 新增仪器驱动（操作流程）

> 参考信息（决策树、通信方式、代码骨架、反模式）见 [05_INSTRUMENT_GUIDE.md](../../../docs/ai/05_INSTRUMENT_GUIDE.md)；勾选项见 [08_CHECKLISTS.md](../../../docs/ai/08_CHECKLISTS.md)「✅ 新增仪器」；局部约定见 [instruments/AGENTS.md](../../../instruments/AGENTS.md)。
> 硬红线以根 [AGENTS.md](../../../AGENTS.md) 为准（#1 日志 / #2 分层 / #3 factory + Mock + 禁 `'@py'` + 禁硬编码地址）。坑点先查 [03_GOTCHAS.md](../../../docs/ai/03_GOTCHAS.md) 索引，再按 §N 读 `docs/ai/gotchas/visa.md`。

## 步骤

1. **定分类与路径**：`instruments/scopes/<厂商>/<型号>.py` · `instruments/power/<厂商>/<型号>.py` · `instruments/chambers/<型号>.py` · `instruments/adapters/<型号>.py` · `instruments/frequencyCounter/<厂商>/<型号>.py`。
2. **选基类 / 形态**：VISA（USB / GPIB / TCPIP / Serial-VISA）优先继承 `instruments/base/visa_instrument.py`；原生 pyserial / Modbus / USB-HID / 自定义 DLL 继承 `instruments/base/instrument_base.py`；也可按同目录既有驱动惯例写独立类（构造即打开资源 + `write` / `query` + `connect / disconnect / is_connected / identify`）。业务异常统一抛 `instruments/base/exceptions.py`。
3. **写驱动**：实现 `connect / disconnect / is_connected / identify` + 业务方法。
   - 日志统一 `log_config.get_logger(__name__)`；异常 `logger.error(..., exc_info=True)`；禁 `print`、禁裸 `except`。
   - **禁** import `QtWidgets`（红线 #2）；**禁**硬编码 VISA 地址（地址由调用方传入，空串抛 `ValueError`）。
   - **禁**写死 `ResourceManager('@py')`：默认 `ResourceManager()` + 可选 `visa_library` + 失败回退 `'@py'`（03§21）。
   - **禁**调 `rm.close()`（会误杀进程内其它 session，03§43）；`disconnect()` 只 `instr.close()`。
   - `is_connected()` 不假设恒真；读写前设超时保护。
4. **注册工厂**：在 `instruments/factory.py` 的 `create_xxx` 增加分支；`DEBUG_MOCK` 时返回 `MockXxx`。
5. **补 Mock（强制）**：在 `instruments/mock/mock_instruments.py` 加 `MockXxx`，方法签名与真机一致。
6. **包导出**：在对应 `__init__.py` 补 `from .xxx import Xxx` 与 `__all__`。
7. **UI 自动识别（可选）**：需出现在自动识别流程时，按 `*IDN?` 关键字匹配并实例化对应驱动。
8. **Mock 验证**：`debug_config.DEBUG_MOCK = True` → `python main.py`，跑通「搜索 → 连接 → 业务方法」。
9. **真机验证**：`DEBUG_MOCK = False`，用 `pyvisa.ResourceManager().list_resources()` 找设备，补超时与异常分支。
10. **打包清单**：新增 DLL / 资源时登记 `spec/kk_lab.spec` 的 `datas` / `binaries`（懒加载子模块补 `hiddenimports`），路径用 `sys._MEIPASS` fallback，打包后验证 `dist/` 可运行。
11. **收尾**：按 [closeout-sync](../closeout-sync/SKILL.md) 同步 `DIRECTORY_STRUCTURE.txt` / `spec` / `requirements.txt`；新坑点写 `docs/ai/gotchas/visa.md` 并在 `03_GOTCHAS.md` 索引登记 §N。

## 驱动骨架（最小可用，参照 [keysight_53230A.py](../../../instruments/frequencyCounter/keysight_53230A.py)）

```python
import pyvisa
from log_config import get_logger

logger = get_logger(__name__)


class MSO5:
    def __init__(self, resource, visa_library=None, timeout_ms=10000):
        if not str(resource).strip():
            raise ValueError("MSO5: resource is required")
        try:
            self.rm = pyvisa.ResourceManager(visa_library) if visa_library else pyvisa.ResourceManager()
        except (OSError, ValueError):
            logger.warning("MSO5: system VISA unavailable, fallback to '@py'", exc_info=True)
            self.rm = pyvisa.ResourceManager("@py")
        self.instr = self.rm.open_resource(str(resource).strip())
        self.instr.timeout = int(timeout_ms)
        self.instr.encoding = "utf-8"
        self._idn = self.query("*IDN?").strip()

    def _ensure_connected(self):
        if self.instr is None:
            raise RuntimeError("MSO5: instrument not connected")

    def write(self, cmd):
        self._ensure_connected()
        self.instr.write(cmd)

    def query(self, cmd):
        self._ensure_connected()
        return self.instr.query(cmd)

    def connect(self, device_address=None):
        return self.is_connected()

    def disconnect(self):
        if self.instr is not None:
            self.instr.close()   # 只关 instrument，禁 rm.close()
        self.instr = None
        return True

    def is_connected(self):
        return self.instr is not None

    def identify(self):
        return self._idn
```

- 需要统一抽象时可继承 `instruments/base/instrument_base.py`（抽象 `connect / disconnect`）或 `base/visa_instrument.py`；业务异常抛 `base/exceptions.py`。
- Mock 与真机方法签名保持一致（`MockMSO5` 返回固定值，`connect` 恒 `True`）。

## 交付前自检

- 驱动未 import `QtWidgets`；无 `print`；无裸 `except`；无硬编码地址 / `'@py'` / `rm.close()`。
- `connect / disconnect / is_connected / identify` 齐全。
- factory + Mock + `__init__` 三处齐全，Mock 模式全链路跑通。
- 未执行 `git commit`（除非用户要求）。
