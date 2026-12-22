# ui/pages/oscilloscope — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。

## 加载指针

- 自动识别策略 → @see ADR [002-oscilloscope-auto-detect](../../../docs/ai/decisions/002-oscilloscope-auto-detect.md)
- 示波器驱动与 16×时基坑 → [instruments/scopes/AGENTS.md](../../../instruments/scopes/AGENTS.md)

## 接口契约与局部约定

- 自动识别按 `*IDN?` 分派（`KEYSIGHT,DSO-X`→`dsox4034a`、`TEKTRONIX,MSO`→`mso64b`），UI 只依赖 `OscilloscopeBase` 与 `core/controllers/OscilloscopeControllerEx`；新增型号同步驱动/factory/自动识别三处。
- **单位动态切换与记忆**：Keysight 偏移用秒、Tektronix 用百分比（`_update_time_offset_mode` 动态改 label）；`TimeScaleEdit._last_unit_mult` 记忆上次倍率，无单位纯数字复用上次倍率而非默认基本单位。
- **`set_compact_mode(compact)`（主窗口最小视图契约）**：True 时将 Capture/Invert/Run&Stop/Single 四钮 reparent 至 `_compact_panel` 隐藏其余，False 按原索引归还（capture header 3/4、trigger action_row 0/1）；自绘 `RunStopToggle` 紧凑态须 `setMinimumWidth(110)` 防压扁。

## 局部坑点

- **`session_id` 解析（03§28）**：`mso64b_top.scope_type` 可能是自由文本（如 `"DSO-X 4034A"`），`_resolve_scope_session_id` 禁靠它匹配类型，须按 slot 遍历真实 session；连接/断开按钮 enable 须在 manager 各出口成对恢复。
