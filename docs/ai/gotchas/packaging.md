# 03 坑点 · 打包 / 资源（§N 索引见 [03_GOTCHAS.md](../03_GOTCHAS.md)）

> 📌 何时读我：改 `spec/`、打包、资源路径、`Results/`、帮助 HTML、git 追踪路径时。
> §N 编号全局稳定、**永不重排**；跨文件引用一律写 `03§N`。
> 本文件是 [03_GOTCHAS.md](../03_GOTCHAS.md) 索引登记的分域正文，坑点唯一事实源。

---

## 2. 打包后 `sys.stdout` 为 `None`

PyInstaller `--windowed` 模式下 `sys.stdout / sys.stderr` 为 `None`，直接 `print` 或 `logging` 写入会炸。
入口已处理（[main.py:L13-L16](../../../main.py#L13-L16)）：

```python
if sys.stdout is None: sys.stdout = open(os.devnull, "w")
if sys.stderr is None: sys.stderr = open(os.devnull, "w")
```

新增日志 / 打印代码不要重新引入 `print`。

## 10. HTML 帮助路径

`helps/*.html` 在打包后位于 `sys._MEIPASS` 下：

```python
base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
html_path = os.path.join(base, "helps", "xxx.html")
```

直接写相对路径在开发态没问题，打包后必挂。

## 11. I2C DLL 加载

`lib/i2c/config/*.dll` 是 64 位 DLL，必须：
- 32 位 Python **不兼容**；
- 打包时需在 spec 中显式 `datas/binaries` 收集；
- 运行时以绝对路径 `LoadLibrary`。

## 12. PyInstaller + pyqtgraph

pyqtgraph 动态导入资源，必须启用 `hooks/hook-pyqtgraph.py` 并在 spec 的 `hookspath` 中注册。否则打包后图表空白。

## 16. Results 目录

- Git **不跟踪**内容（`.gitkeep` 占位）。
- 文件名必须带时间戳，避免覆盖历史结果。
- 写文件前必须 `os.makedirs(..., exist_ok=True)`。

## 32. 开发环境 DLP 加密 CSV/XLSX/PDT/PDF → 禁止入 git 追踪路径

**现象**：本机开发环境（DLP 终端管控）对 `*.csv` / `*.xlsx` / `*.pdt` / `*.pdf` 四类格式**落盘即透明加密**；git 提交的是密文，无 DLP 环境的机器克隆后无法打开（Excel 报格式损坏等）。

**处理（2026-08 已执行）**：

- `.gitignore` 全局忽略 `*.csv / *.xlsx / *.pdt / *.pdf` 与 `Temp_Docs/`，从机制上拦截误提交（gitignore 不影响已追踪文件）。
- git 追踪路径内的 14 个此类文件已迁至 `Temp_Docs/`（gitignored，按原相对路径结构存放：`docs/user/**`、`ui/pages/pmu/pmu_1811/data/**`、`tests/_report_smoke/**`）。
- 根 [AGENTS.md](../../../AGENTS.md) 硬红线 14：这四类格式禁止出现在任何 git 追踪路径；文档/参考资料放 `Temp_Docs/`，运行期产物写 `Results/` 等已忽略目录。

**遗留与注意**：

- `.trae/skills/` 与 `.agents/skills/` 下 60 个技能数据 CSV 仍被 git 追踪（**经确认保留现状**，避免破坏 ui-ux-pro-max 技能）；若未来被 DLP 重写加密，需评估 `git rm --cached` 停止追踪。
- `tests/_report_smoke/` 每次跑 `tests/_smoke_report.py` 会重新生成 CSV——已被全局 `*.csv` 忽略兜底，不会再入库。
- 需要给他人共享此类文件时走仓库外通道（网盘/IM），不要 `git add -f` 强推。

## 33. 独立模块 spec 打包缺 `ui/theme/qss` → 启动即 `FileNotFoundError`

**现象**：用 `spec/serialcom_module.spec` 打包独立串口窗口，EXE 启动即报 `FileNotFoundError: ...\_internal\ui\theme\qss\log_splitter.qss`，窗口打不开。

**根因**：入口 `serialCom_module_frame.py` import `ui.modules.*` 时必先执行 [ui/modules/__init__.py](../../../ui/modules/__init__.py)，其顶部 `from ui.modules.execution_logs_module_frame import ExecutionLogsFrame`（try/except 只吞 `ImportError`）；该模块在**模块级**调 `load_qss("log_splitter") / load_qss("log_frame")` 读 `ui/theme/qss/`。qss 是数据文件，PyInstaller 不会自动收集；spec 的 `datas` 只打了 `resources/` 两目录，缺 `ui/theme/qss` 即崩。

**规则**：

- 任何独立 spec（入口落在 `ui/modules/**` 或 `ui/pages/**` 下，如 `serialcom_module.spec` / `n6705c_datalog.spec`）必须在 `datas` 打包整目录 `(ui/theme/qss → ui/theme/qss)`（覆盖 `log_splitter / log_frame / start_button` 等全部模块级 `load_qss`），与 [kk_lab.spec](../../../spec/kk_lab.spec) 保持一致。`ui/pages/**` 入口经 `ui.styles` → `ui.widgets.start_sequence` 同样触发模块级 `load_qss("start_button")`（2026-09 n6705c_datalog 复发）。
- `try/except ImportError` 防不住**模块级文件读取**的 `FileNotFoundError`——新增带模块级资源加载的模块时，独立 spec 同步核对 `datas`。
- 参考修复：[serialcom_module.spec](../../../spec/serialcom_module.spec) `datas` 注释处（2026-08）；[n6705c_datalog.spec](../../../spec/n6705c_datalog.spec)（2026-09）；[_standalone_ui_common.py](../../../spec/_standalone_ui_common.py)（2026-11）。
- windowed 包的启动 traceback 会转成错误对话框，进程可能继续存活，关闭后仅表现为 ExitCode=1；smoke 禁止只凭“进程未退出”判成功，须确认真实首帧/清理日志，必要时用临时 console 构建取得异常。

## 42. onefile 打包退出弹 "Failed to remove temporary directory"（%TEMP%\_MEIxxxxx 残留）

**现象**：onefile 单文件 exe 关闭窗口后弹 Warning 提示无法删除临时目录，`%TEMP%` 残留大量 `_MEIxxxxxx` 目录；直接跑 `main.py` 无此问题。

**根因**：onefile 运行需把全部 DLL 解压到 `%TEMP%\_MEIxxxxxx`，退出时由 bootloader 父进程删除该目录；本机安全软件（AisEsmEdr / SSDLP）的驱动在进程终止阶段挂住进程（实测进程 0 线程僵尸态存活 1h+，DLL 文件锁不释放），bootloader 清理必然失败。属驱动级拦截，应用层代码无法修复。

**对策**：打包统一用 **onedir（COLLECT）形态，禁 onefile**（模板见 [spec/kk_lab.spec](../../../spec/kk_lab.spec)：`EXE(exclude_binaries=True)` + `COLLECT`，`upx=False`）。onedir 无解压/清理环节，彻底规避且启动更快。历史残留 `_MEI*` 目录在无 KK_Lab 进程运行时可手动删除。

