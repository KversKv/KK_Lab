---
name: release-version
description: 在 KK_Lab 改版本号、发版、打包出包时使用。覆盖 version.py 唯一事实源与 0.x 递增规则、模块 MODULE_VERSION、打包前检查、PyInstaller 命令与产物验证、质量门禁、收尾同步。
---

# 发版 / 改版本号（操作流程）

> 版本规则与模块清单见 [10_VERSIONING.md](../../../docs/ai/10_VERSIONING.md)；打包前勾选项见 [08_CHECKLISTS.md](../../../docs/ai/08_CHECKLISTS.md)「✅ 打包前」；命令细节见 [02_COMMANDS.md](../../../docs/ai/02_COMMANDS.md)。
> 硬红线以根 [AGENTS.md](../../../AGENTS.md) 为准（#10 版本号唯一事实源 / #15 禁 `pythonw.exe`）。

## 步骤

1. **改版本号**：只改根 [version.py](../../../version.py) 的 `__version__`（打包当天可同步手填 `__build__`）；其它位置一律 `from version import ...`，**禁**写死版本号字符串。
2. **递增规则（0.x 阶段）**：攒一波功能发包 → `MINOR +1`；急修重发 → `PATCH +1`；日常提交 → 不动。不打 tag、不从 git 反推版本。
3. **模块子版本**：单独迭代的模块在自身 `__init__.py` 的 `MODULE_VERSION` +1，不牵动主版本（范围见 10_VERSIONING §4）。
4. **打包前检查**：`debug_config.DEBUG_MOCK = False`（除非有意发 Mock 版）；日志级别 `INFO` / `WARNING`；`spec/kk_lab.spec` 的 `datas` / `binaries` / `hiddenimports` 已含新资源与懒加载子模块；`sys._MEIPASS` 路径兼容已测。
5. **打包**：
   ```powershell
   .\.venv\Scripts\Activate.ps1
   python -m PyInstaller spec/kk_lab.spec --clean --noconfirm
   ```
   子工具用 `spec/n6705c_datalog.spec` / `spec/serialcom_module.spec` 等对应 spec。
6. **产物验证**：`dist/` 下 exe 可独立启动、正常关闭（`ExitCode=0`）；改动涉及资源 / DLL 时重点验证首帧与关闭路径。
7. **质量门禁**：`python -m ruff check .` → `python -m mypy` → `python -m pytest -m "not qt"` → `$env:QT_QPA_PLATFORM="offscreen"; python -m pytest -m qt`。
8. **收尾**：按 [closeout-sync](../closeout-sync/SKILL.md) 同步清单；`git commit` / tag 不强制，与版本号解耦，未获用户指令不提交。

## 交付前自检

- 版本号只在 `version.py` 改过，无其它写死字符串。
- 打包成功且 `dist/` 产物可独立运行；质量门禁全绿。
- 未执行 `git commit`（除非用户要求）。
