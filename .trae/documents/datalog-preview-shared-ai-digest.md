# Datalog Extraction Preview 共用 AI Digest

## Context

当前 Extraction Preview 独立运行 Stage Resample，`abs_tol=3 A` 会把 mA 级波形合并成单阶段直线，而 AI Assistant 使用 `build_waveform_digest()` 的 LTTB+PELT 结果，二者结论不一致。目标是让 Preview 直接消费 AI 的同一公共 digest 构建入口和返回 Schema，只负责绘制；Stage Resample 继续独立服务磁盘导出，不改变其参数和文件格式。

## 实施方案

1. 在 `ui/pages/power_analyzer/datalog/workers.py` 增加轻量 `_WaveformDigestWorker`，后台调用传入的零参数 provider，提供 `result_ready/error/finished/stop()`，异常记录 `exc_info=True`。
2. 在 `datalog/view_import_export.py` 将 Preview 接线改为注入 `self.build_waveform_digest`（`x_range=None`、`marker=None`，全量有效时间波形）。复用现有 `_stage_resample_thread/_stage_resample_worker` 生命周期和导出互斥；结果槽仅按当前可见通道筛选 `digest.stats`，不做事件检测、重采样或文件写出。
3. 在 `datalog/view_layout.py` 将 `_render_waveform_preview()` 改为直接读取 `WaveformStat.segments` 的 `start/end/mean`，绘制阶段均值阶梯；幅值和范围文本直接使用 digest 已缩放的数值与 `stat.unit`，删除旧的按通道标签二次乘除 1000 逻辑。保留通道 band、颜色、单段处理、X 轴双向联动和关闭行为。同步第 9 步引导文案。
4. 保持 `_stage_resample_channels()`、`_export_stage_resample()`、`_StageResampleWorker`、`resample_stages()` 和 Stage Resample 设置不变，确保 CSV/XLSX/TXT 导出路径不受影响。Preview 不增加跨操作缓存；每次点击基于当前数据与 AISettings 重新构建，和 AI 使用完全相同的公共入口、算法及参数来源。
5. 修改 `tests/test_n6705c_suite_smoke.py::test_datalog_waveform_extraction_preview`：注入确定的 `WaveformDigest/WaveformStat`，断言 provider 只调用一次、Stage Resample 不被 Preview 调用、无文件写出；覆盖多段、单段、隐藏通道以及 mA/V 单位，保留线程清理、阶梯坐标、轴联动和关闭断言。
6. 同步 `helps/datalog.html`、`power_analyzer_settings_dialog.py` 的 Update Log，以及 `ui/pages/power_analyzer/AGENTS.md` 的局部契约：AI digest 供 Preview 绘制，Stage Resample 仅用于导出。无需修改 core Schema、算法或依赖。

## 验证

- 运行更新后的 Preview Qt 回归测试，以及 `test_datalog_resample.py`、`test_stage_resample_settings_apply.py`、Stage Resample AI action 测试。
- 运行 `tests/_smoke_stage_resample_export.py`，确认导出仍生成原格式且参数语义不变。
- 使用 `Temp_Docs/test.csv` 做 offscreen 端到端验证：Preview 与 `build_waveform_digest()` 返回的阶段数量、边界、均值一致，不再显示全窗单均值直线。
- 对修改的 Python 文件执行 Ruff，并检查 diff；不提交 git。
