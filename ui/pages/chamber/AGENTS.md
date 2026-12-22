# ui/pages/chamber — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [ui/pages/AGENTS.md](../AGENTS.md)。

## 局部契约与坑点

- 驱动位于 [instruments/chambers/](../../../instruments/chambers/)（VT6002 Modbus / MT3065 / WT2040 网口），经 `factory.create_chamber` 创建，状态由 `InstrumentStatePoller` 周期回读。
- `chamber_control_ui.py` 顶部保留 `sys.path` 注入以兼容直接运行（@see 03§22）。
- 温箱稳温为分钟级异步流程（@see 03§7），VT6002 Modbus RTU 超时建议 2–3s（@see 03§13）。
