# 08 - 新功能开发 Checklist ⭐

> 📌 何时读我：任务收尾回归期逐项自检；「工程清单同步矩阵」的唯一事实源。

> 在完成任务前，逐项过一遍对应 Checklist，防止漏项。

---

## ✅ 通用（每次改动都过一遍）

> 条目按根 [AGENTS.md](../../AGENTS.md) 硬红线编号对齐；**红线条文以根文件为唯一事实源**，此处只做勾选，不重复抄写。

- [ ] 红线 #1：无 `print()`（统一 `log_config.get_logger(__name__)`）；无裸 `except:`；异常带 `exc_info=True`。
- [ ] 红线 #2：分层未破——`ui/` 无阻塞 IO（走 `core/` 或 QThread + Signal/Slot）；`core/` 与 `instruments/` 未 import `QtWidgets`。
- [ ] 红线 #3：仪器经 `instruments/factory.py` 创建；无硬编码 VISA / 串口地址；未写死 `'@py'`。
- [ ] 红线 #4 / #6 / #7：图标仅 SVG 且无 Emoji；数值 `QLabel` 带单位；`ExecutionLogsFrame` 经 `wrap_with(...)` + `QSplitter(Qt.Vertical)`。
- [ ] 红线 #5：`QDialog` 均传 `parent=self`；OK/Cancel 显式二元化。
- [ ] 红线 #8：未使用 `setFixedHeight()`；父级 QSS 无裸 `min-height`。
- [ ] 红线 #9 / #11：中文为简体；未增删无关注释；DEBUG 临时文件落在 `./tests/`。
- [ ] 红线 #10 / #13 / #15：未写死版本号；CSV / XLSX / PDT / PDF 未入 git 追踪路径；未使用 `pythonw.exe`。
- [ ] 红线 #12 / #14：CCLoad 未在开启态设 0 mA；示波器改时基 / 量程后已按 `16×时基` 等待。
- [ ] 未主动新增说明性 `*.md` / README（除非用户要求）。
- [ ] 未执行 `git commit`（除非用户要求）。
- [ ] 手工运行 / Mock 验证通过。

### 工程清单同步（同步矩阵）

凡是改动落到磁盘，必须按下表**同步**对应清单文件；无对应触发条件则无需改。

| 触发条件 | 必须同步 |
|---|---|
| 新增 / 删除 / 重命名**目录或顶层重要文件**（含 `.py` / `.md` / 资源子目录） | [DIRECTORY_STRUCTURE.txt](../../DIRECTORY_STRUCTURE.txt) 对应段落 |
| 新增 `resources/` 子目录 / `lib/` 下新 DLL / `chips/` 子目录 / 任何**运行时**需要进入安装包的资源 | [spec/kk_lab.spec](../../spec/kk_lab.spec) 的 `datas`（必要时补 `hiddenimports`） |
| 新增 / 重命名**功能页面**或顶层功能入口 | [helps/](../../helps/) 对应 HTML 帮助文件 |
| 源码 `import` 了**新第三方包**或锁定版本变动 | [requirements.txt](../../requirements.txt) |
| 仅新增 / 修改 `docs/ai/*.md` / `AGENTS.md` / `.trae/rules/*` 等**纯文档** | 只需同步 [DIRECTORY_STRUCTURE.txt](../../DIRECTORY_STRUCTURE.txt)；spec / helps / requirements **不改** |

> ⚠️ 盲区提醒：`DIRECTORY_STRUCTURE.txt` 与 `requirements.txt` 历来最易被 AI 遗漏，务必在回归期逐项复查。

- [ ] 新增 / 删除 / 重命名目录或顶层重要文件 → 已同步 [DIRECTORY_STRUCTURE.txt](../../DIRECTORY_STRUCTURE.txt)
- [ ] 新增运行时资源 / DLL / `resources/` 子目录 → 已同步 [spec/kk_lab.spec](../../spec/kk_lab.spec) 的 `datas`（必要时 `hiddenimports`）
- [ ] 新增 / 重命名功能页面 → 已同步 [helps/](../../helps/) 对应 HTML
- [ ] 源码引入新第三方包或版本变动 → 已同步 [requirements.txt](../../requirements.txt)

## ✅ 新增仪器

- [ ] 驱动文件路径正确：`instruments/<类型>/<厂商?>/<型号>.py`
- [ ] 继承 `InstrumentBase` 或 `VisaInstrument`
- [ ] 实现 `connect / disconnect / is_connected / identify`
- [ ] 在 `instruments/factory.py` 注册
- [ ] 在 `instruments/mock/mock_instruments.py` 添加 `MockXxx`
- [ ] 包 `__init__.py` 已导出
- [ ] Mock 模式下业务链路跑通
- [ ] 真机验证连接 / 核心方法
- [ ] 打包测试（若引入新 DLL / 资源）

详见：[05_INSTRUMENT_GUIDE.md](./05_INSTRUMENT_GUIDE.md) · 操作流程 skill：`.agents/skills/add-instrument-driver/SKILL.md`

## ✅ 新增 UI 页面

- [ ] 放在 `ui/pages/<分组>/`
- [ ] `QWidget` + 对应 Mixin（`ui/modules/` 下 `N6705CConnectionMixin`、`OscilloscopeConnectionMixin`、`ChamberConnectionMixin` 等）
- [ ] 复用 `ui/styles/` 里的样式常量
- [ ] 侧边栏按钮在 `main_window.py` 注册
- [ ] `QStackedWidget` 插入索引正确
- [ ] 对应 HTML 帮助放在 `helps/` 并能打开
- [ ] 仪器通过 `factory.create_*` 获取
- [ ] 业务走 `core/` + QThread
- [ ] 结果输出到 `Results/<功能>_<chip>_<时间戳>.csv`
- [ ] 关闭窗口时线程能干净退出

详见：[06_PAGE_GUIDE.md](./06_PAGE_GUIDE.md) · 操作流程 skill：`.agents/skills/add-ui-page/SKILL.md`

## ✅ 新增 UI 模组（`ui/modules/*_module_frame.py`）

- [ ] 文件放 `ui/modules/`，类名形如 `XxxConnectionMixin`
- [ ] 复用 `resources/modules/SVG_Common/` 下通用图标（search / link / unlink），不新增位图
- [ ] 搜索/连接/断开走 `QThread + QObject` 后台 Worker，绝不阻塞 UI
- [ ] 仪器实例通过 `instruments.factory.create_*` 获取（禁止直接 `new`）
- [ ] 支持 `DEBUG_MOCK` 分支，使用 `instruments.mock.mock_instruments.Mockxxx`
- [ ] 顶部 Demo 块注入 `sys.path` 兼容"直接运行"入口（见 [03_GOTCHAS.md §22](./03_GOTCHAS.md)）
- [ ] 两种启动方式均跑通：`python -m ui.modules.xxx` 与 `python ui\modules\xxx.py`
- [ ] `DIRECTORY_STRUCTURE.txt` 的 `ui/modules/` 段落同步新增条目

## ✅ 新增测试流程

- [ ] `core/test_xxx.py` 使用 `QObject + moveToThread`
- [ ] 参数 / 结果用 `dataclass`
- [ ] 支持 `start / stop / finished / progress` 至少这 4 个信号
- [ ] `finally` 中 `thread.quit(); thread.wait()`
- [ ] 异常捕获并 `emit finished(False, err)`
- [ ] 结果写入 `Results/`，含时间戳 / 芯片型号
- [ ] Mock 模式跑通
- [ ] 真机跑通

详见：[07_TEST_GUIDE.md](./07_TEST_GUIDE.md)

## ✅ 修改 / 重构现有代码

- [ ] 先阅读相关文件的上下文、导入、风格
- [ ] 分层约束未被破坏（UI 不调 VISA、驱动不依赖 UI）
- [ ] 未新增冗余注释
- [ ] 未改动与任务无关的文件
- [ ] 若动到公共 Mixin / 样式，所有受影响页面回归
- [ ] Mock 模式下 smoke test
- [ ] 若可能，真机验证

## ✅ 打包前

- [ ] `debug_config.DEBUG_MOCK = False`（除非有意发 Mock 版）
- [ ] 日志级别 `INFO` 或 `WARNING`，非 `DEBUG`
- [ ] spec 中新资源 / DLL 已加入 `datas / binaries`
- [ ] `sys._MEIPASS` 路径兼容已测
- [ ] 打包命令成功：
      `python -m PyInstaller spec/kk_lab.spec --clean --noconfirm`
- [ ] `dist/` 下产物可独立运行

## ✅ 文档沉淀

- [ ] 重要架构决策写入 `docs/ai/decisions/NNN-xxx.md`
- [ ] 长期偏好 / 约定写入 `docs/ai/memory.md`（**不记变更履历**，历史改动查 `git log`）
- [ ] 若新增了 lint / test 命令，更新 `02_COMMANDS.md` + `AGENTS.md`
- [ ] 若踩坑可归纳，追加到对应 `docs/ai/gotchas/*.md` 分域文件，并在 `03_GOTCHAS.md` 索引登记 §N
- [ ] 改动所在层级的 `AGENTS.md` 已按需同步（只维护真正改动的那一级）
