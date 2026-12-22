# lib/i2c/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md)。本文件覆盖 BES USB-I2C（CH341 桥接）底层封装与 eFuse 读写脚本契约。

## 加载指针

- I2C DLL 加载 / 64 位打包坑 → @see [docs/ai/03_GOTCHAS.md §11](../../docs/ai/03_GOTCHAS.md)
- 1307ph eFuse 回归基准 → [tests/verify_efuse_1307ph.py](../../tests/verify_efuse_1307ph.py)（改脚本或调用器后必跑）

## 职责与边界

- 禁 Qt 依赖；DLL 仅 64 位；库代码用 logger 禁 `print`，但 eFuse 脚本内 `print` 为厂商示例约定（被上位机捕获）可沿用。

## 接口与设备地址约定

- **底层 `BESI2CIO`（[Bes_I2CIO_Interface.py](./Bes_I2CIO_Interface.py)）**：ctypes 调 `config/BES_USBIO_I2C_X64.dll`，类级 `RLock` 线程安全；`write(..., high_bit=-1, low_bit=-1)` 非 `-1` 时 DLL 内部按位 RMW。枚举：`I2CSpeedMode`（20K/100K/400K/750K）、`I2CWidthFlag`（`BIT_8` / `BIT_10` / `BIT_32`）、`I2CError`。
- **高层 `I2CInterface`（[i2c_interface_x64.py](./i2c_interface_x64.py)）**：`WIDTH_8X8=88` 表示 8 位地址+8 位数据；`bes_chip_check()` 自动检测芯片；`.raw` 取底层 `BESI2CIO`。
- **设备地址**：main die=`0x11`（`0x31` 备选）、main-die PMU=`0x27`、独立 PMU=`0x17`；eFuse 控制器在 PMU `BIT_10` 地址空间，调用 `device_addr` 传 PMU 地址。

## eFuse 脚本契约

- **目录与签名**：旧芯片放 `config/EFUSE_SCRIPTS/efuse_<chip>.py`，1811/1860 等新芯片分目录放 `config/best<chip>/efuse_scripts/`（`EFuseScriptCaller(i2c, efuse_scripts_dir=...)`）；脚本必须提供 `read_efuse(reg_offset) -> int` 与 `write_efuse(reg_offset, data) -> bool`，经 `globals().get()` 取注入变量，禁 import 主程序模块。
- **1811/1860 PMU eFuse**：控制器 `0x1a8` / 结果 `0x1af`（idle 查 `[11:8]`）/ 时钟 `0x1b1[14]`+`0x1b3[2]/[9]`（dev `0x17` `BIT_10`）；`read_efuse(字索引)` 拼 4 字节为 32bit，FT trim 在低 16bit（幅度+独立符号位 sign-magnitude）。
- **1307ph 读取时序**：参考 `config/EFUSE_SCRIPTS/efuse_1307ph.py`（idle `0x158[3:0]==0` → osc `0x147[14]=1` → `0xb7` 触发读 `0xbd|0xbe` → 复原 32k）。

## 局部坑点

- **eFuse 写入不可逆**：写流程需先开 24M 时钟（`0x11` `0x40080004` bit28=1，读不需要）；1307ph 模板按 32bit「正常+备份」逐 bit 烧录。
- **`WIDTH_8X8` 整写防覆盖**：底层 8 位地址/16 位数据会连带覆盖 `reg+1`，`I2CInterface.write` 已回读保护，勿绕过封装直写。
- **DLL stdout 静默**：`BESI2CIO` 默认 fd 级 `_suppress_stdout` 抑制 C 层输出（窗口模式 `sys.stdout is None` 同样有效），仅 `verbose=True` 放行。
