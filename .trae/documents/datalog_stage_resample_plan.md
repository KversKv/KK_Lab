# Datalog 按阶段重采样（Stage Resample）实施计划

## Context

需求来自 [datalog_algorithm.md](../../docs/plans/datalog_algorithm.md)：把 ~20.48 µs 采样的原始电流波形压缩为「阶段边界时间 + 阶段均值」序列（stages.txt + stages_stats.txt），保留电平跳变 / 短尖峰 / 平台，并预留参数调整接口。

用户指定的 `power_analyzer_datalog_ui.py` 只是兼容 re-export 入口（页级 AGENTS 明确「改功能请进子包」），故按项目分层落地：**算法 → core/n6705c/（纯 numpy 无 Qt）；UI → datalog/ 子包；入口文件追加 re-export**。

关键技术结论（已实测）：
- ruptures / pandas 均未安装，**不新增依赖**。现有 `core/ai/algorithms/pelt.py::detect_change_points` 为纯 Python DP，48k 点 >120 s 不可用（其 max_n=4000 保护即因此）；**numpy 向量化 PELT 原型实测 48k 点 4.8 s、边界准确**，放入 QThread 可接受，jump 参数可进一步加速。
- 页面数据 `self.datalog_data = {label: {"time":[s], "values":[mA/mV/mW]}}`；导出统一走有效时间 `_ai_waveform_data()`，值 ÷1000 转 SI（A/V/W）后调算法，与 md 验收表量纲一致。
- `_show_export_dialog` 唯一调用方是 `_on_export`（改返回值安全）；基类 `N6705CDatalogUI` **没有** `_show_capture_toast`（仅 standalone/suite 壳有），新代码直接用 `ToastNotification`。
- 设置持久化 `load_datalog_app_settings` 忽略未知顶层键 → 新键必须先加进 `_DEFAULT_SETTINGS`。
- 验收数据文件 `datalog_test_1s_20us.txt` 不在工作区，md §4 期望表无法逐点对照，用合成波形近似验证（测试中说明）。

## 改动清单

### 1. 新建 core/n6705c/datalog_resample.py（纯 numpy，禁 Qt/print，log_config.get_logger）

- `ResampleConfig` dataclass（即参数调整接口的核心 API，全部字段可 kwargs 覆盖）：
  `min_size=3, beta=10.0, jump=1, L_short=3, abs_tol=3.0, rel_tol=0.08, pull_pre_spike=False, pull_max_len=5, spike_ratio=2.0, time_mode="next_start", step_format=False, round_t=6, round_y=4, stage_log=None`
- `noise_sigma(y)`：1.4826·MAD(diff(y))/√2。
- 向量化 PELT：前缀和 SSE 代价，penalty = beta·σ²·ln N（σ² 下限 1e-12 防常量波形），候选评估/剪枝 numpy 向量化，prev 数组回溯；支持 jump 网格（必含 n）；N < 2·min_size 退化单段。
- 后处理严格按 md §5 伪代码：`absorb_short`（≤L_short 段并入均值更近邻段，迭代至收敛）→ `merge_close`（左到右，容差 max(abs_tol, rel_tol·max|m|)）→ `pull_pre_spike`（可选，尖峰前一点前拉）。
- `stage_log` 优先：`np.searchsorted` 按日志时刻切分，跳过自动检测。
- `resample_stages(t, y, cfg) -> (rows, stats, metrics)`：
  - rows：首段额外 (t[0], m)，每段 (边界时间, m)；time_mode = next_start/midpoint/last；step_format=True 每段起止两点；
  - stats：t_start/t_end/n/mean/max/min/std；
  - metrics：dt、σ、阶段数、压缩比、电荷量误差 %（∫I dt 梯形积分，分母≈0 时报绝对误差）、RMS 误差。
- `write_stage_files(out_path, rows, stats, time_header, value_header, cfg)`：手写 tab 分隔 txt（不用 pandas），输出 `<base>.txt` + `<base>_stats.txt`，按 round_t/round_y 舍入。
- 单位无关（调用方传 SI）；不实现 diff_k 退化方案（自研 PELT 恒可用，无 ruptures 依赖，此为对 md 的唯一裁剪）。

### 2. 设置对话框 power_analyzer_settings_dialog.py（参数调整 UI）

- `_DEFAULT_SETTINGS`（L182-186 waveform_summary 块后）加顶层键 `stage_resample`（13 字段全默认）。
- 新增 `stage_resample_params()` 访问器（仿 `waveform_summary_params` L224-243，逐字段钳位：min_size≥2、jump≥1、time_mode 枚举校验、round 0..9）。
- tab 注册 L685 后插 `addTab(self._build_stage_resample_tab(), "Stage Resample")`（Update Log 前）；`_build_stage_resample_tab` 仿 `_build_waveform_tab`（L1045-1118），QScrollArea + QFormLayout，13 个控件（Spin/DoubleSpin/Combo/Check，英文标签带单位，如 "Min Stage Size (points)" / "Abs Tol (A/V/W)"）。
- `_apply_all`（L1403-1408 附近）整键写 `stage_resample`（控件覆盖全字段即不丢键）；`_on_reset_json`（L1342 附近）回填默认；类 docstring「六标签页」→ 七标签页。
- `_UPDATE_LOG_ENTRIES`（L61 起）：今日 2026-12-01 条目已存在则同日并入，追加 EN/中文要点各一条。

### 3. 导出链路 datalog/view_import_export.py

- `_show_export_dialog`（L270）：marker 块后加第 4 单选 `rb_stage` "Stage Resample (stages.txt)"（visible_count==0 禁用）+ hint + stage_log 文件行（只读 QLineEdit + Browse，`rb_stage.toggled` 联动 enable）；返回值改 `(mode, stage_log_path)`，`_on_export`（L256-268）同步分派。对话框仅固定宽 420、高度自适应，放得下。
- 新增 `_export_stage_resample(stage_log_path)`：QFileDialog（*.txt，默认名 stages.txt）→ `_get_visible_keys()` 排序 → `_ai_waveform_data()` 取有效时间 → 按 `_unit_for_label` ÷1000 转 SI → cfg = `stage_resample_params()` + stage_log → 启 worker；运行中拒绝重复导出。
- 文件命名：单通道 `{base}.txt` / `{base}_stats.txt`；多通道插净化 display_label（如 `stages_A-I1.txt`，`re.sub(r'[<>:"/\\|?*\s]', '_', disp)`）；表头 `Time_<disp>(s)\t<disp>`。
- 完成 Toast：直接 `ToastNotification().show_toast(msg, type, self)`，汇报各通道阶段数/压缩比/电荷量误差/RMS。

### 4. datalog/workers.py 追加 _StageResampleWorker(QObject)

- 先 Grep 确认 EOF 唯一锚点再追加（编辑铁律）。信号 `result_ready(object) / finished / error(str)`。
- 构造收通道数据列表 + base_path + cfg + stage_log_path；**stage_log 读取、计算、写盘全在 worker**（UI 禁阻塞 IO）；`stop()` 软标志按通道间检查；finally 必发 finished。

### 5. datalog_ui.py 生命周期

- L57-58 旁初始化 `_stage_resample_thread = None / _stage_resample_worker = None`。
- `closeEvent`（L231）仿 record 块（L237-241）加专块：`worker.stop(); thread.quit(); wait(3000)`（L242 的 tuple 循环无 stop，不能只加名字）。
- worker 启动仿 view_recording.py L663-682 模板（moveToThread + finished→quit + deleteLater），finished 槽置引用 None。

### 6. power_analyzer_datalog_ui.py（用户指定入口）

- 追加 re-export：`ResampleConfig / resample_stages / write_stage_files`（core）与 `_StageResampleWorker`（workers 导入块 L66-70）。

### 7. 测试 tests/test_datalog_resample.py（pytest.mark.unit，无 Qt）

- 合成波形：基线 4~7 A 漂移 + 16/25/31 A 平台 + 9 点 200 A 脉冲 + 3~5 点尖峰 + 1~3 过渡点 + ±1 A 噪声。
- 断言：阶段均值误差 <0.5、边界时间 ≤1 采样、点数 ±1、尖峰不丢；stage_log 优先且能复现任意划分；pull_pre_spike 前拉一点；step_format 行数；电荷量误差 <0.1%；write_stage_files 用 tmp_path 落盘校验格式。

### 8. 同步义务（收尾）

- `helps/datalog.html`：导出列表（L74-77）加 Stage Resample 条目、设置页签列表（L83-90）加一行；写明两点局限（均值削峰看 max 列；下游线性插值需 step_format=True）与 stage_log 优先规则。
- `_start_guide_tour` 导出步文案核对（若枚举导出模式则补）。
- `power_analyzer/AGENTS.md` 精简补一条契约；`DIRECTORY_STRUCTURE.txt` 加新文件；`tests/_settings_dialog_smoke.py` tab 数断言更新；`docs/ai/memory.md` 上下文同步；核对 08_CHECKLISTS 同步矩阵。
- 打包 spec 无需改（PyInstaller 静态追踪 import，先例 core.n6705c.search_worker）。

## 验证

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest tests/test_datalog_resample.py -q
python -m ruff check . ; python -m mypy
python -m pytest -m "not qt"
$env:QT_QPA_PLATFORM="offscreen"; python -m pytest -m qt
python ui\pages\power_analyzer\power_analyzer_datalog_ui.py   # DEBUG_MOCK 手测
```

手测路径：录制/导入波形 → Export → Stage Resample（可选 stage log）→ 检查 stages.txt / _stats.txt 内容与 Toast 指标 → 设置对话框 Stage Resample 页改参数（如 abs_tol、pull_pre_spike、time_mode）→ 重新导出验证生效。