# ui/pages/gpio — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。完整页面功能清单见 [GPIO_CONTROL_UI.md](./GPIO_CONTROL_UI.md)（功能变更同步维护）。

## 架构与文件布局

- **拆分布局**：`gpio_control_ui.py` 为瘦壳入口（`__init__ / append_log / closeEvent / __main__` 不动），多继承装配 [gpio_control/](./gpio_control/) 子包：`style.py` / `utils.py` / `pin_card.py` / `view_build.py` / `state_refresh.py` / `ops_mixin.py` / `features_mixin.py`。新增方法按职责落对应 Mixin，底层业务走 `core/gpio/`。
- **新芯片配置模板**：在 [json_example/](./json_example/)，生成目标为 `chips/gpio_configs/<chip>.json`（字段规则见 `core/gpio/gpio_config.py`）。

## 硬件与寄存器契约

- **仅真机控制（无仿真）**：所有读写经 `core/gpio/` Worker 到 USB-I2C（固定 `BIT_32`，`dev` 取 `chip_info["main_die_i2c_addr"]` 0x11/0x31）；必须先 `bes_chip_check()`（Load Profile 也需先 Detect）。
- **寄存器偏移与读写类型**：各 bank 统一 `Out Set=+0x00 / Dir Set=+0x04 / Out Clr=+0x0C / Dir Clr=+0x10 / Input Read=+0x50`（每 bank 32 GPIO，`bit=(group%4)*8+pin`）。**Set/Clr 寄存器整写 1 生效；PU/PD/drv 为普通 RW 寄存器，必须 `OP_BITS` 位域写禁整写覆盖其他脚**。
- **配置扩展字段**：bank 可选 `groups`（1~4）隐藏不存在高位组；`drv` 支持 `group_bases` 逐组地址或 `base`（单地址或含 `null` 列表）+ `pins_per_field`（相邻多脚共用一位域）；`func_sel` 配置后控制 GPIO 前自动前置写 `gpio_value`（RegMap/Raw 入口不前置），`func_sel.functions` 驱动卡片功能标签与右键 `Set Function` 菜单。
- **影子寄存器模型**：方向寄存器无回读地址，状态由 `_dir_shadow / _out_shadow / _reg_shadow` 维护；所有写操作统一走 `_apply_actions()` 管道；Detect / Load Profile 后自动 `_start_read_all_banks` 同步影子并记录 `[I2C] READ`。

## 交互、AI 与 UI 坑点

- **线程链**：Worker `finished` 后再起读线程统一走 `_defer_read`（单发 `QTimer >=50ms` 合并，@see 03§26）；QThread 不挂父对象，关窗经 `cleanup_threads()` 清理（@see 03§39）。
- **Ctrl 多选与 Export Config**：`_selected_pins` 有序列表，右键已选脚不重置多选；多选时方向/电平按 bank 合掩码一次下发。右键 Export Config 收集 `(group, pin, mode)` 持久化至 `get_user_data_dir("gpio")/export_items.json`，脚本与 Exec 按钮共用 `_export_item_actions()`（含 func_sel 前置与输出态清 PU/PD）。
- **AI 边界**：`_register_ai_ui_actions()`（`page_key="gpio"`）**仅登记只读/会话态动作**（detect/load_profile/read_all/refresh_regmap/poll_toggle/sniff_export），**禁止登记任何写 DUT 硬件状态动作**。
- **UI 专属坑**：
  - 顶栏 `#gpioTab` **例外禁钉固定高**（靠 `QSizePolicy.Expanding` 撑满标题+副标题两行）；其余控件走 `_GPIO_PAGE_QSS` `min-height==max-height`。
  - Matrix 稀疏 bank 两列必须始终保持各 16 槽（无效高位用 `#matrixBitEmpty` 占位防纵向拉伸）；INPUT 时电平按钮禁用置灰。
  - `stack` 视图页与 `QScrollArea` 须设 `objectName`（`gpioViewPage` / `gpioScroll`）并在页 QSS 钉背景色，防默认浅 palette 下发白。
  - 图标：`resources/icons/gpio-pins.svg`（顶栏）与 `gpio_control_ui.ico`（`gpio_control_ui.spec` 与 `__main__` 同步）。
