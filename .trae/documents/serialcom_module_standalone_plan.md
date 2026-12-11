# serialcom_module 独立源码目录实施计划

## Context

用户需要将现有 `ui/modules/serialCom_module` 单独分发为 `serialcom_module` 仓库。当前模块虽有独立窗口入口，但依赖 KK_Lab 的 `core`、公共 UI、根级工具和资源，不能只复制一个 UI 文件夹。

在 `D:/CodeProject/TRAE_Projects/KK_Lab/ui/modules/serialcom_module_standalone` 新建完整、可移动的独立源码目录。Windows 下 `serialcom_module` 与现有 `serialCom_module` 仅大小写不同，无法作为同级目录，故采用用户确认的目录名。此次制作独立源码快照，不修改原模块，不执行 `git init`、暂存或提交。

## 实施步骤

1. **建立独立目录骨架**
   - 在目标根下建立 `ui/`、`core/`、`resources/`、`spec/`、`hooks/`。
   - 保留现有包名和绝对导入，不批量重写 import，不新增启动器；继续使用 `ui/modules/serialCom_module/serialCom_module_frame.py` 的现有 `QApplication` 入口。

2. **复制完整 Python 运行闭包**
   - 原样复制整个 `ui/modules/serialCom_module/` 的 `.py` 文件及 `mixins/`、`dialogs/`、`controls/` 包，排除 `__pycache__`、`.pyc`、文档和本地状态。
   - 原样复制 `core/serial_io/`、`core/serial_script/`、`core/auto_baud_detector.py`。
   - 原样复制 `ui/styles/serial_tokens.py`、`ui/utils/icon_utils.py`、`ui/utils/__init__.py`。
   - 原样复制根级 `resource_path.py`、`log_config.py`、`debug_config.py`、`version.py`。
   - 不复制 `instruments/`、`ui/pages/`、`ui/widgets/`、`ui/theme/`、主程序及测试框架。

3. **切断无关父包副作用**
   - 新建最小 `ui/__init__.py`、`ui/modules/__init__.py`、`ui/styles/__init__.py`、`core/__init__.py`，仅保留 `__all__ = []`。
   - 保留串口包自身、`core/serial_io/`、`core/serial_script/` 的真实 `__init__.py`，避免破坏公开导出和懒加载关系。

4. **复制精确资源闭包**
   - 完整复制 `resources/modules/SVG_Common/`、`SVG_Serial/`、`SVG_Logs/`。
   - 仅复制 `resources/icons/` 下四个 `scrollbar-arrow-*.svg` 和 `serialcom_module.ico`。
   - 不复制现有 `user_data/`、`Results/`、日志或用户配置；这些目录由程序运行后按现有逻辑生成。

5. **配置独立依赖与仓库忽略规则**
   - 新建最小 `requirements.txt`：`PySide6>=6.8,<6.10`、`pyqtgraph>=0.13.7,<0.14`、`pyserial>=3.5,<4`、`numpy==2.4.4`、`pyinstaller>=6.0,<7`。
   - 新建 `.gitignore`，排除虚拟环境、Python 缓存、`build/`、`dist/`、`user_data/`、`Results/`、`Temp_Docs/`、日志及 DLP 限制的 CSV/XLSX/PDT/PDF。
   - 不创建 README 或其他说明文档。

6. **调整独立 PyInstaller 配置**
   - 复制 `spec/serialcom_module.spec` 与 `hooks/hook-pyqtgraph.py`。
   - 保留入口、`PROJECT_ROOT` 定位、动态浅色/深色皮肤、串口、QtSvg、pyqtgraph、numpy、懒加载对话框及 EXE 配置。
   - `datas` 收窄到三个 SVG 目录、四个滚动条 SVG 和 ICO；删除不再需要的 `ui/theme/qss` 数据项及 `ui.widgets*` hiddenimports。
   - 修正配置路径注释为实际的 `%APPDATA%/SerialCom` 和根级 `resource_path.py`，不改变程序行为。

7. **同步项目目录记录**
   - 更新 `DIRECTORY_STRUCTURE.txt` 的 `ui/modules/` 小节，登记 `serialcom_module_standalone/` 为可独立分发的串口源码快照。
   - 无新增局部接口契约或坑点时不额外修改 AGENTS.md，不同步主程序 `spec/kk_lab.spec`。

## 关键来源文件

- `ui/modules/serialCom_module/serialCom_module_frame.py`：现有独立入口，保持不变。
- `ui/modules/serialCom_module/serial_style.py`：动态皮肤与 SVG 路径。
- `core/serial_io/`、`core/serial_script/`、`core/auto_baud_detector.py`：串口运行闭包。
- `spec/serialcom_module.spec`、`hooks/hook-pyqtgraph.py`：独立打包蓝本。
- `requirements.txt`：复制所需依赖版本范围。

## 验证

1. 从目标根启动干净 Python 进程，导入串口入口及所有直接依赖，断言 `resource_path`、`ui`、`core` 等模块的真实 `__file__` 均位于目标根，且未加载 `instruments`、`ui.pages`、`ui.widgets`、ExecutionLogs 等无关模块。
2. 执行 `compileall` 和现有串口脚本的纯逻辑回归；在 `QT_QPA_PLATFORM=offscreen` 下装配完整串口窗口，验证首屏、SVG、设置对话框和 Chart/pyqtgraph 懒加载，然后正常清理退出。
3. 分别验证两种既有源码入口：
   - `python -m ui.modules.serialCom_module.serialCom_module_frame`
   - `python ui/modules/serialCom_module/serialCom_module_frame.py`
4. 执行一次真实 `onedir` PyInstaller 构建，构建与 dist 输出定向到系统临时目录，避免污染源码目录；检查打包后的窗口、资源和 Chart 冒烟。
5. 确认原 `serialCom_module` 未改动，目标目录不含用户配置、缓存、测试脚本或构建产物。
