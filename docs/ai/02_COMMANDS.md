# 02 - 运行 / 打包 / 调试命令

> 📌 何时读我：需要运行 / 打包 / 清理产物 / 查找仪器资源 / 新增命令时。

> ⚠️ 本项目开发环境是 **Windows PowerShell**（部分终端/CI 为 PowerShell 5.1），全部命令使用 PowerShell 语法：
> - 兼容 PowerShell 5.1 时**禁用 `&&` / `||`**（用 `;` 分隔并检查 `$LASTEXITCODE` / `$?`）；
> - **不支持 bash heredoc**（`$(cat <<'EOF' ... EOF)`），多行消息改用多个 `-m` 参数（如 `git commit -m "标题" -m "正文"`）或临时文件。

---

## 1. 环境准备

> 📌 项目自带虚拟环境 **`.venv/`**（位于仓库根目录），**所有命令都应在激活该环境后执行**。

```powershell
# 激活虚拟环境（PowerShell）
.\.venv\Scripts\Activate.ps1

# 激活虚拟环境（CMD，备用）
.\.venv\Scripts\activate.bat

# 确认使用的是 .venv 内的解释器（建议 Python 3.12+ x64）
python --version
where.exe python   # 第一条应指向 .venv\Scripts\python.exe

# 安装运行时与打包依赖（requirements.txt 为直接依赖唯一事实源）
python -m pip install -r requirements.txt

# 或通过 pyproject 安装（动态读取同一 requirements.txt）
python -m pip install -e .

# 开发环境：额外安装 pytest / ruff / mypy
python -m pip install -e ".[dev]"
```

> 若未激活，也可直接用 `.\.venv\Scripts\python.exe <脚本>` 调用虚拟环境内的解释器。

## 2. 运行

```powershell
# 启动主程序（源码）
python main.py
```

### 切换日志级别

在 [main.py:L27-L31](../../main.py#L27-L31) 中改：

```python
setup_logging(level=logging.DEBUG)    # 全部输出
setup_logging(level=logging.INFO)     # 默认
setup_logging(level=logging.WARNING)  # 仅警告和错误
setup_logging(level=logging.ERROR)    # 仅错误
```

### 开启 Mock 模式（无硬件调试）

在 [debug_config.py](../../debug_config.py) 中：

```python
DEBUG_MOCK = True
```

## 3. 打包

```powershell
# 主程序
python -m PyInstaller spec/kk_lab.spec --clean --noconfirm

# N6705C Datalog 独立工具
python -m PyInstaller spec/n6705c_datalog.spec --clean --noconfirm

# Chamber Control 独立工具
python -m PyInstaller spec/chamber_control_ui.spec --clean --noconfirm

# Chamber Control 单文件版
$env:KK_BUILD_MODE="onefile"; python -m PyInstaller spec/chamber_control_ui.spec --clean --noconfirm

# 左侧导航独立工具 / 二级子项
python -m PyInstaller spec/n6705c_analyser.spec --clean --noconfirm
python -m PyInstaller spec/oscilloscope.spec --clean --noconfirm
python -m PyInstaller spec/pmu_test.spec --clean --noconfirm
python -m PyInstaller spec/pmu_dcdc_efficiency.spec --clean --noconfirm
python -m PyInstaller spec/pmu_output_voltage.spec --clean --noconfirm
python -m PyInstaller spec/pmu_is_gain.spec --clean --noconfirm
python -m PyInstaller spec/pmu_oscp.spec --clean --noconfirm
python -m PyInstaller spec/pmu_gpadc.spec --clean --noconfirm
python -m PyInstaller spec/pmu_clk.spec --clean --noconfirm
python -m PyInstaller spec/charger_test.spec --clean --noconfirm
python -m PyInstaller spec/charger_config_traverse.spec --clean --noconfirm
python -m PyInstaller spec/charger_status_register.spec --clean --noconfirm
python -m PyInstaller spec/charger_iterm.spec --clean --noconfirm
python -m PyInstaller spec/charger_regulation_voltage.spec --clean --noconfirm
python -m PyInstaller spec/consumption_test.spec --clean --noconfirm
python -m PyInstaller spec/consumption_auto_test.spec --clean --noconfirm
python -m PyInstaller spec/consumption_high_low_temp.spec --clean --noconfirm
python -m PyInstaller spec/custom_test.spec --clean --noconfirm
```

打包产物默认在 `dist/` 目录。

## 4. 清理

```powershell
# 清理打包产物
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue

# 清理 __pycache__
Get-ChildItem -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
```

## 5. 查找仪器资源

使用 Python 快速列出 VISA 资源：

```powershell
python -c "import pyvisa; print(pyvisa.ResourceManager().list_resources())"
```

列出串口：

```powershell
python -c "from serial.tools import list_ports; [print(p.device, p.description) for p in list_ports.comports()]"
```

## 6. 常用调试

```powershell
# 在 Mock 模式下启动（需先设 DEBUG_MOCK=True）
python main.py

# 仅跑 I2C Demo
python lib/i2c/i2c_demo_x64.py
```

## 7. 质量检查

```powershell
# 首次使用或依赖变化后安装开发工具
python -m pip install -e ".[dev]"

# 静态检查；mypy 当前仅检查 core/module_test 的纯数据模型
python -m ruff check .
python -m mypy

# 无需 Qt 的自动测试
python -m pytest -m "not qt" --junitxml=Temp_Docs/quality/unit-results.xml

# Qt 离屏自动测试
$env:QT_QPA_PLATFORM="offscreen"
python -m pytest -m qt --junitxml=Temp_Docs/quality/qt-results.xml
```

pytest 根据测试源码自动添加 `unit` / `qt` 标记；独立手工 GUI / 诊断脚本登记在
`tests/conftest.py` 的 `collect_ignore`，不进入自动收集，需按各脚本入口单独运行。

文档与红线守卫随 pytest 一起跑（无需额外命令）：

| 测试文件 | 把关内容 |
|---|---|
| `tests/test_ai_docs.py` | 文档链接可解析、禁 `file:///` 链接、篇幅预算（bullet ≤ 300 字 / 路由层 ≤ 4 KB / 叶子 ≤ 5 KB，超标只减不增）、`03§N` 存在、子模块地图与磁盘 `AGENTS.md` 一致 |
| `tests/test_redline_ratchets.py` | `print()` / `setFixedHeight()` / 写死 `'@py'` / Emoji 存量只减不增（基线内嵌，修订后同步下调） |
| `tests/test_architecture_layers.py` | `core/` 与 `instruments/` 禁 import `QtWidgets` 与 `ui/`；`ui/models/` 禁 import `QtWidgets` |

Windows CI 使用同一组命令并上传 JUnit 结果，工作流见 `.github/workflows/quality.yml`。
真机验收不纳入自动测试。

## 8. Git 常用

```powershell
git status
git diff
git log -n 20 --oneline
```

> ⚠️ **禁止** AI 自行 `git commit` / `git push`，必须用户明确指示才执行。
