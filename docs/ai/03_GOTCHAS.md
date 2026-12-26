# 03 - 坑点与重要注意事项（索引）⭐

> 📌 何时读我：需要查坑点时**先读本索引**（每节一行），再按 §N 只读命中的分域文件；**禁止通读全部分域文件**。
> §N 编号全局稳定、**永不重排**；子模块 `AGENTS.md` 的 `@see 03§N` 指针与历史文档引用一律以此索引为准。

## 分域文件

| 分域 | 覆盖范围 | 文件 |
|---|---|---|
| VISA / 仪器 | 驱动、VISA 后端、仪器会话、Modbus、Datalog、截图 | [gotchas/visa.md](./gotchas/visa.md) |
| 打包 / 资源 | PyInstaller、spec、Results、帮助路径、DLP 追踪路径 | [gotchas/packaging.md](./gotchas/packaging.md) |
| 运行时 / 环境 | 入口兜底、DEBUG_MOCK、日志级别、IDE 写盘 | [gotchas/runtime.md](./gotchas/runtime.md) |
| 线程 / 生命周期 | QThread、Worker、对象析构、模态框时序 | [gotchas/threading.md](./gotchas/threading.md) |
| QSS / 布局 / 控件 | 高度权威、盒模型、SVG、容器与导航 | [gotchas/qss_layout.md](./gotchas/qss_layout.md) |
| AI 助手 | 上下文污染、落盘位置、流式渲染 | [gotchas/ai.md](./gotchas/ai.md) |
| 串口 | Auto-Baud、拔插闪退 | [gotchas/serial.md](./gotchas/serial.md) |

## §N 索引

| §N | 坑点 | 分域 |
|---|---|---|
| 1 | PyVisa 清理时崩溃（已处理） | [visa](./gotchas/visa.md) |
| 2 | 打包后 `sys.stdout` 为 `None` | [packaging](./gotchas/packaging.md) |
| 3 | Qt `QPainter::end` 警告刷屏 | [runtime](./gotchas/runtime.md) |
| 4 | `HoverFixStyle` | [qss_layout](./gotchas/qss_layout.md) |
| 5 | VISA 资源路径硬编码 | [visa](./gotchas/visa.md) |
| 6 | 仪器断线重连 | [visa](./gotchas/visa.md) |
| 7 | 长耗时 IO 阻塞 UI（高频坑） | [threading](./gotchas/threading.md) |
| 8 | QThread 生命周期 | [threading](./gotchas/threading.md) |
| 9 | DEBUG_MOCK 切换 | [runtime](./gotchas/runtime.md) |
| 10 | HTML 帮助路径 | [packaging](./gotchas/packaging.md) |
| 11 | I2C DLL 加载 | [packaging](./gotchas/packaging.md) |
| 12 | PyInstaller + pyqtgraph | [packaging](./gotchas/packaging.md) |
| 13 | 温箱 Modbus CRC | [visa](./gotchas/visa.md) |
| 14 | N6705C Datalog 格式 | [visa](./gotchas/visa.md) |
| 15 | 示波器截图 | [visa](./gotchas/visa.md) |
| 16 | Results 目录 | [packaging](./gotchas/packaging.md) |
| 17 | 日志级别切错 | [runtime](./gotchas/runtime.md) |
| 18 | 不要删除 `faulthandler.enable()` | [runtime](./gotchas/runtime.md) |
| 19 | `QApplication` 只能创建一次 | [threading](./gotchas/threading.md) |
| 20 | `pyvisa_py.tcpip` 警告 | [visa](./gotchas/visa.md) |
| 21 | VISA 后端选择（禁止硬编码 `'@py'`） | [visa](./gotchas/visa.md) |
| 22 | UI 模组文件的"直接运行"入口（`ModuleNotFoundError: No module named 'ui'`） | [runtime](./gotchas/runtime.md) |
| 23 | SVG 图标禁止使用 `QPixmap.setDevicePixelRatio()` | [qss_layout](./gotchas/qss_layout.md) |
| 24 | `get_page_base_qss()` 禁止全局 `min-height` | [qss_layout](./gotchas/qss_layout.md) |
| 25 | Tab 状态样式的盒模型必须一致 | [qss_layout](./gotchas/qss_layout.md) |
| 26 | AI Agent「上下文自我污染」与「强制重试启新 worker 的时序闪退」 | [ai](./gotchas/ai.md) |
| 27 | AI 经验沉淀写盘：`resources/` 打包后只读，必须写本机 `.local` 覆盖文件 | [ai](./gotchas/ai.md) |
| 28 | 示波器断开失灵 → 重连报 "Session already connected"（session_id 解析依赖 model 文案 + 异步断开时序） | [visa](./gotchas/visa.md) |
| 29 | Card `cardContent` 的 `border-top` 被 `border-radius` clip path 裁成圆角（高频视觉坑） | [qss_layout](./gotchas/qss_layout.md) |
| 30 | 祖先裸选择器 QSS 级联"补全"控件 padding，撑高单元格内控件（表格行内控件变形） | [qss_layout](./gotchas/qss_layout.md) |
| 31 | 共享控件 `setVisible` 在 `addWidget` 前调用 → 构造期独立小窗闪现（standalone 运行高频坑） | [qss_layout](./gotchas/qss_layout.md) |
| 32 | 开发环境 DLP 加密 CSV/XLSX/PDT/PDF → 禁止入 git 追踪路径 | [packaging](./gotchas/packaging.md) |
| 33 | 独立模块 spec 打包缺 `ui/theme/qss` → 启动即 `FileNotFoundError` | [packaging](./gotchas/packaging.md) |
| 34 | 隐藏子面板后 `resize()` 被旧布局 minimum 顶回（紧凑/小窗视图切换） | [qss_layout](./gotchas/qss_layout.md) |
| 35 | QLabel 的 QSS `padding` 动态重 polish 后与尺寸约束失同步（分组标题被裁） | [qss_layout](./gotchas/qss_layout.md) |
| 36 | `QLineEdit.addAction` 内嵌图标必须按 16px 渲染（小尺寸放大发虚） | [qss_layout](./gotchas/qss_layout.md) |
| 37 | pyqtgraph 可拖拽 GraphicsItem 禁用 `ItemIsMovable`（吞右键/破坏 scene 点击分发） | [qss_layout](./gotchas/qss_layout.md) |
| 38 | 无边框主窗最大化→还原后标题栏顶部白条（WM_NCCALCSIZE 时序坑） | [qss_layout](./gotchas/qss_layout.md) |
| 39 | 内嵌子页面销毁不走 closeEvent → 运行中 QThread 随页面析构崩溃（access violation） | [threading](./gotchas/threading.md) |
| 40 | IDE 文件工具写 `resources/icons/` 偶发不落盘（报成功但磁盘未变） | [runtime](./gotchas/runtime.md) |
| 41 | APx500 在 SSH 会话 0 运行 Batch 测量触发模态窗口异常 | [visa](./gotchas/visa.md) |
| 42 | onefile 打包退出弹 "Failed to remove temporary directory"（%TEMP%\_MEIxxxxx 残留） | [packaging](./gotchas/packaging.md) |
| 43 | 任何 `rm.close()` 都会误杀其它仪器连接（pyvisa 共享 RM，双后端均中招） | [visa](./gotchas/visa.md) |
| 44 | QWidget 居首的多继承把 Mixin 里的 `eventFilter` 遮蔽成 QObject 空实现 | [threading](./gotchas/threading.md) |
| 45 | Tab 容器一次性构建全部子页 → 首次导航卡顿数秒（Windows 真机） | [qss_layout](./gotchas/qss_layout.md) |
| 46 | Auto-Baud 运行时重扫后日志出现大段假 `[RX(HEX)] 00 00`（驱动垃圾缓冲未清） | [serial](./gotchas/serial.md) |
| 47 | 串口设备拔出闪退（abort）：wait 超时后跨线程关句柄 / 析构 worker | [serial](./gotchas/serial.md) |
| 48 | Windows 原生输入回调中同步打开模态对话框（0x8001010d） | [threading](./gotchas/threading.md) |
| 49 | `QScrollArea` 内表格 / 代码块撑宽容器 → 关闭横向滚动条后直接裁右缘 | [qss_layout](./gotchas/qss_layout.md) |
| 50 | AI 流式长回复逐 token 重建控件 / 附件线程双向析构卡顿 | [ai](./gotchas/ai.md) |
| 51 | 左侧导航固定实体宽度，由外层视口裁切（零跳变） | [qss_layout](./gotchas/qss_layout.md) |

## 维护规则

- 新坑点追加到**对应分域文件末尾**，§N 顺延（`max(§N) + 1`），并在本索引登记一行。
- 跨模块 / 无法归域的坑点放 `runtime.md`；分域文件只增不改编号，不迁移已发布 §N。
- 子模块 `AGENTS.md` 只写精炼版 + `@see 03§N` 指针，不复制正文。
