# core/module_test/report — 局部 AI 协作指引

> 就近生效，继承根 [AGENTS.md](../../../AGENTS.md) 与 [core/module_test/AGENTS.md](../AGENTS.md)。本文件覆盖 Module Test 报告生成（`report/`、`xlsx_export.py`、`pdf_export.py`）与单项保存聚合（`saved_results.py`）。

## 包边界与输出目录

- **`report/` 封装**：拆为 `data.py`（REPORT_DATA 构建）/ `template.py`（HTML+CSS+JS）/ `api.py`（生成+落盘）；对外**只经 `__init__.py` 再导出**，调用方一律 `from core.module_test.report import ...`，禁直导子模块。
- **报告目录与元信息**：落 `Results/module_test/{module_type}/{芯片}_{模块}_{48字条件摘要}_{时间戳}/`（`_safe_dir_part` 清洗非法字符）；meta 包含 `module_name`、`test_condition`（完整原文）、`*IDN?` 仪器表（优先级 `identify_instrument → identify → instr.query("*IDN?")`，Mock 空串跳过）及可选 `item_timing`（`debug_config.REPORT_ITEM_TIMING=True` 时注入）。

## HTML 报告与前端契约

- **唯一出口**：`build_report_data(result)` → `build_module_html_report`；前端异常标红走 `table.rules`（与 `judge.py` PASS/FAIL 判定彼此独立）。
- **截图与版式**：测试项逐点截图写 `measured["screenshots"]` → `items[].attachments`（有 screenshots 时抑制单图 `waveform_png`）；Ripple 截图嵌入数据表末列（`kind:image` 存下标）；Load/Line Reg 用平滑折线；Vout Scan 首列 `fmt:vbit` 支持进制切换（`localStorage`）与 5×MAD 异常红柱。
- **复制表格 / 整卡截图**：`copyTableRich` 同时写 HTML 表格（图 240×135）+ TSV（飞书会剥离 `<img>`，toast 引导下载 XLSX）；`copyItemShot` 用 SVG `<foreignObject>` + 根 `data-theme` 光栅化 2× PNG，要求无外部 `url()` 依赖且图表颜色用显式属性。

## XLSX / PDF / 单项保存聚合

- **XLSX（`xlsx_export.py`，纯 Python）**：依赖 `openpyxl + Pillow`（缺失抛 `RuntimeError`，spec 已加 hiddenimports）；截图按 CSV 首列数值锚定行高 `px×0.75+4`。`save_html_report` 自动在报告目录 `XLSX/` 下按项生成 `{item_key}.xlsx`（best-effort），共用 `_write_item_sheet`。
- **PDF（`pdf_export.py`，`REPORT_PDF_EXPORT=True`）**：调用系统 Edge/Chrome 无头打印，经 `report._to_print_variant`（`__KK_PRINT__` 同步全量渲染，不依赖 `beforeprint`）输出 `<报告目录名>.pdf`；**`pdf_path` 必须 `os.path.abspath`**（Chromium 会把相对 `--print-to-pdf` 路径落进临时目录后清理导致静默丢失）。
- **单项保存与聚合导出（`saved_results.py`）**：按 `saved/{芯片}/{模块}/{item_key}/` 分层，同组合只留最新一套（rmtree 重建、资产相对路径拷贝）；聚合导出按当前 DUT 芯片/模块过滤，还原资产目录结构（碰撞文件名加 `item_key` 前缀），经 `SavedResultsExportWorker` 输出至 `final/{芯片}_{模块}_{条件}_{时间戳}/` 并复用 `save_html_report`。
