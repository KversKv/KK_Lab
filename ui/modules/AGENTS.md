# ui/modules/ — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../AGENTS.md)。仅存放通用 UI 模组 / 连接 Mixin 契约；串口控制台全部细则见 [serialCom_module/AGENTS.md](./serialCom_module/AGENTS.md)。

## 加载指针

- 页面接入 Mixin → @see [docs/ai/06_PAGE_GUIDE.md](../../docs/ai/06_PAGE_GUIDE.md) · [01_CONVENTIONS §6](../../docs/ai/01_CONVENTIONS.md)
- 跨模块坑（`sys.path` / SVG DPR / 高度级联）→ @see [docs/ai/03_GOTCHAS.md](../../docs/ai/03_GOTCHAS.md) §22 / §23 / §24

## 职责与文件布局

- 通用连接 Mixin：`*_module_frame.py`（提供 `_build_<instrument>_frame()` 并维护仪器实例）；子包：`serialCom_module/`（见子指引）、`IIC_Module/`。
- 仪器搜索统一走 `core.instruments.visa_scan.VisaIdnScanWorker`（VISA）与 `core.serial_io.serial_backend.list_serial_ports()`（串口）；UI 禁止 `import pyvisa` / `import serial`。
- 预填地址经 `core.instruments.address_presets.get_address_preset` 读 `resources/instrument_addresses.json`（缺失为空串，禁硬编码）。

## 模组契约与局部约定

- **N6705CConnectionMixin（电源通道动态化）**：
  - 页面电源通道下拉统一登记 `register_power_channel_combo(combo, text_fmt="CH {}", with_data=False)`，连接态变化自动按实例 `VALID_CHANNELS`（N6705C 1–4 / IT2705 1–8）重建，未连接回退 1–4；示波器通道恒 1–4 **禁止登记**。
  - 连接卡片标题走 `register_power_title_card(card, default_title=..., connected_fmt="{model}...")` 显示真实型号；inline row 下拉限宽后行尾须 `addStretch(1)`。
- **ChamberConnectionMixin（推送+拉取双通道）**：`init_chamber_connection` 末尾补拉已有会话，页面构造尾部 / 容器 `_sync_from_top` 级联调用 `sync_chamber_from_manager()`（仅状态变化才 emit `chamber_connection_changed`）。
- **MCU 家族共享会话**：`McuIoConnectionMixin` 与 `Ch9114GpioMixin` 接入 `InstrumentManager`（`ch9114f:default` / `mcu_io:default`），manager 为 `None` 回退本地 worker；断开用 `_resolve_mcu_io_session_id()` 按已持实例反查防漏断。
- **McuPwrResetConfigMixin Status 行**：仅留 GPIO + 唤醒电平 High/Low（无 Pulse/Level，`status_polarity` 复用 `rising`/`falling`）；Ctrl 行保留 Pulse/Level。
- **ExecutionLogsFrame**：必须走 `ExecutionLogsFrame.wrap_with(main_content, show_progress=..., stretch=(4, 1))`，禁直接 `addWidget` 或 `setMaximumHeight`；含 Tab 行按等宽保空格渲染。行内红粗标记用 `LOG_MARK_START/END`（`\x01/\x02`，在 `&nbsp;` 转换后注入，复制/导出经 `strip_log_marks` 剥离）。

## 局部坑点

- **连接按钮 enable 必须成对恢复**：`connect_async` / `disconnect_async` 前 `setEnabled(False)` 后，所有状态出口（`sync_*_from_top` / `*_top_changed` / `connection_failed` / `disconnect_failed`）都必须恢复可点态，否则按钮永久灰掉或覆盖 Disconnect 红底。
- **独立 Demo 入口**：带 `if __name__ == "__main__":` 的模组文件须在顶部注入项目根 `sys.path`（@see 03§22）。
- **可复用控件高度自洽**：如 `DarkComboBox` 须用自身 `#objectName` ID 选择器钉死高度，防止被父页面 QSS 穿透（@see 03§24.1）。
