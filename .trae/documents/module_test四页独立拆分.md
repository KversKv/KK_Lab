# Module Test 四页独立拆分计划

## Context

当前 Module Test 只有 LDO、DCDC 两个子页。需要将原页面显示为 **BES LDO / BES DCDC**，并以其当前实现为基线新增 **Single LDO / Single DCDC**。用户明确要求 Single 的页面和测试项完全独立、后续会分别修改，因此不能只继承原具体页面或共享测试注册表；本次复制当前功能，不额外裁剪 I2C、Module Config 或测试项目。

## 实施方案

### 1. 建立独立的 Single 页面与测试实现

- 保留原内部键 `ldo / dcdc`、原 `PAGE_KEY` 和存量配置；仅将导航、顶栏、配置管理器、AI 和帮助中的显示名改为 BES LDO / BES DCDC。
- 新增 `single_ldo_test_ui.py`、`single_dcdc_test_ui.py`：`SingleLDOTestUI / SingleDCDCTestUI` 直接继承 `ModuleTestSubPageBase`，使用 `MODULE_TYPE=single_ldo/single_dcdc`、独立 `PAGE_KEY`、独立 Runner、注册表及 standalone item keys；四页增加 `DISPLAY_NAME` 供顶栏和配置管理器显示。
- 将 `core/module_test/ldo/`、`dcdc/` 分别复制为 `single_ldo/`、`single_dcdc/`，包含各自 Runner、`items/__init__.py` 和包入口。新 Runner/注册表命名为 `SingleLDOTestRunner / SingleDCDCTestRunner`、`SINGLE_LDO_ITEMS / SINGLE_DCDC_ITEMS`。
- 仅在 Single 副本中把测试项 key 全部改为 `single_ldo_* / single_dcdc_*`，同步注册表键、局部 `item_key`、CSV/日志键、helper 实参及 `STANDALONE_ITEMS`。通用函数名和 `_common.py` 等共享基础框架不变，避免误改共享 import；原 BES 文件不改测试逻辑。

### 2. 补齐新模块类型和新 item key 的通用映射

- [judge.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/core/module_test/judge.py)：为所有 Single item key 增加独立判定映射，指标定义沿用原项；Single LDO 保留 `load_reg_mv_per_a`。
- [_runner_base.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/core/module_test/_runner_base.py)：LDO 专属 Load Regulation 回填指标同时覆盖 `single_ldo`；通用 `_load_reg → _ripple` 后缀逻辑保持复用。
- [config_store.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/module_test/_sections/config_store.py)、[left_rail.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/module_test/_sections/left_rail.py)、[config_manager_dialog.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/module_test/dialogs/config_manager_dialog.py)：LDO 的 Vin 字段、1800mV 默认值和旧 override 清理逻辑覆盖 `single_ldo`，清理列表改用 Single 新 key。
- 全面检索 Single 副本及 report、judge、saved-results、导出链路中的精确旧 key/模块类型引用；report 已按 item 后缀识别的逻辑不复制，确保没有 Single 项误回退到 BES 实现。
- `MODULE_TYPE` 继续作为配置和结果命名空间，使 ConfigMemory、命名配置、Card 展开状态、`Results/module_test/<module_type>/` 及 saved/final 结果自然隔离，不另建存储机制。

### 3. 接入四页导航和外围能力

- [module_test_ui.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/module_test/module_test_ui.py)：按 BES LDO、BES DCDC、Single LDO、Single DCDC 顺序扩展 `TEST_TAB_MAP`、`_SUBPAGE_ATTRS` 和隐藏 Segmented；`_build_subpage()` 改为四项显式 key→class 映射，保持首次仅创建 BES LDO 及其余页面懒加载。
- [nav_controller.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/nav_controller.py)：同步四页地图、子菜单文案和路由；[command_bar.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/pages/module_test/_sections/command_bar.py) 在 `bind_subpage()` 时刷新当前 `DISPLAY_NAME`。
- [main_window.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/ui/main_window.py)：扩展帮助/AI 页键映射；[profiles.py](file:///d:/CodeProject/TRAE_Projects/KK_Lab/core/ai/profiles.py) 将原 profile 改为 BES 身份，新增两个 Single profile，能力范围与各自当前测试项一致。
- 原 `helps/module_test_ldo.html`、`module_test_dcdc.html` 更新 BES 名称；复制并新增 `module_test_single_ldo.html`、`module_test_single_dcdc.html`，替换页面身份和 item key 说明。`spec/kk_lab.spec` 已整体包含 helps，无需改打包配置。
- 同步 `DIRECTORY_STRUCTURE.txt` 与本次实际改动层的 `ui/pages/module_test/AGENTS.md`、`core/AGENTS.md`：记录四页契约及 Single 测试项独立演进、无需与 BES 双向同步的约定。无新依赖，不改 `requirements.txt`。

## 验证

1. 扩展 `tests/test_p3_smoke.py`：验证四页顺序、导航切换、懒加载与实例复用、顶栏标题、独立类/Runner/注册表、Single 默认值及全局 item key 无冲突。
2. 增加配置隔离回归：在临时用户目录中让 BES/Single 使用相同芯片和配置名，验证自动记忆、命名配置、参数 override、判定标准互不串用；断言四类 Runner 输出目录分离。
3. 扩展 `tests/test_module_judge.py` 和相关 Module Test 守卫测试：覆盖全部新 key 的判定映射、Single LDO 额外指标、非法参数/空数据/停止语义及 BES 原行为回归。
4. 使用 Mock 分别运行 Single LDO、Single DCDC 流程，检查各 item 均由新副本执行，CSV、HTML、保存结果和聚合导出使用新 key 与独立目录；再执行 BES 回归。
5. 在 offscreen Qt 环境运行目标 pytest，执行 Ruff、py_compile/mypy 及 `git diff --check`，最后核对同步矩阵，不提交 Git。
