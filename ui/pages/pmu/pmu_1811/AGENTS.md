# ui/pages/pmu/pmu_1811 — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../../AGENTS.md)。本文件仅保留 1811 PMU 页核心架构约束与坑点；完整寄存器序列、数据模型与扩展指南见同目录 [REFERENCE.md](./REFERENCE.md)。

## 加载指针

- 寄存器写入序列 / VMIC / BUCK 特例 / 数据模型与画布几何 → [REFERENCE.md](./REFERENCE.md)
- 芯片寄存器表 / 原始 CSV → [chips/bes1811_pmu.py](../../../../chips/bes1811_pmu.py) · `Temp_Docs/ui/pages/pmu/pmu_1811/data/`
- I2C DLL 坑 → @see [03_GOTCHAS §11](../../../../docs/ai/03_GOTCHAS.md)

## 三层分离与契约

- 设备通信：USB-I2C（设备地址 `0x17`，10 位地址，16 位数据）。
- **严格分层**：`models.py`（纯算法/布局，无 Qt ← `chips/`）· `workers.py`（QThread 四件套 `LdoReadAll / LdoReadOne / LdoWrite / PairWriteWorker`，信号 `finished/error/log`，无 QtWidgets ← `core/bes1811_pmu_controller.py`）· `page.py + widgets/`（纯 UI）。
- 对外导出 `Pmu1811UI`；`spec/kk_lab.spec` 已登记全部子模块 `hiddenimports`；`page.py` 顶部保留 `sys.path` 注入以支持直接运行（@see 03§22）。

## 硬件控制核心不变量（详细位域见 REFERENCE.md）

- **使能真值**：LDO/BUCK 读 `pu_status` 状态位（禁读配置位 `pu`）；SW 与 VMIC 无独立状态位，读配置位。
- **写入铁律**：先置驱动位 `*_dr=1` 再写配置位；BUCK 调压走专用 5 步序列（含 `bg_en`/`sw_en` 前后置）；LDO 电压查找表索引为**十六进制**，BUCK 为**十进制**。
- **SW 默认状态**：Check 成功后 `LdoReadAllWorker._apply_sw_defaults` 对可控 SW（`SW_REG_MAPS`）主动写默认通断并重读；不可控 SW 仅本地显示。
- **并联对偶互锁**：开启存在对偶的模块走 `PairWriteWorker`，在**单次 I2C 会话内先开自己再关对偶**；关闭走 `LdoWriteWorker` 不影响对偶。
- **VMIC 特例**：走独立 `VMIC_REG_MAPS`（`is_vmic(id)`），仅支持 `enable`/`voltage`；`BUCK_01~06` 模式切换（Normal/LP/ULP）仍待补全。

## 局部坑点

- **写入保护与短连接**：`_start_write` 在 `controllable==False` 直接返回、`_i2c_connected==False` 仅本地更新、`_worker_thread` 非空丢弃并 WARN；每次操作自建/销毁 controller（`finally` 必 `disconnect()`），不持持久 I2C 会话；`_cleanup_worker` 必 `quit() + wait()`。
- **首次显示与失败锁画布**：`showEvent` 用 `QTimer.singleShot(0, self._on_check)` 触发初始 Check；失败经 `_BlockedOverlay` 盖住 `_body_container` 拦截交互（`resizeEvent` 同步几何），成功后解锁。
- **渐变图标禁着色**：`resources/pages/pmu_1811_SVGs/pmu_1811.svg` 必须走 `icon_utils.svg_pixmap()` 原色渲染（`tinted` 会把渐变染成单色）。
- **独立预览 Frameless 壳（4 坑）**：① `QApplication` 级事件过滤器需先做 `isinstance(obj, QWidget)` 防护；② 坐标经 `obj.mapTo(shell, pos)` 换算并用 `obj.setCursor()` 设光标；③ 边缘组合用 `Qt.Edge(0)` 起始再 `|=`（PySide6 中 `int |= Edge` 报 TypeError）；④ 纯 `QWidget` 壳与标题栏必设 `setAttribute(Qt.WA_StyledBackground, True)` 否则露白底。
