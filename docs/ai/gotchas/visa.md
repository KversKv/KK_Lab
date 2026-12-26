# 03 坑点 · VISA / 仪器（§N 索引见 [03_GOTCHAS.md](../03_GOTCHAS.md)）

> 📌 何时读我：改 `instruments/`、仪器连接 / 会话、Datalog 解析、示波器截图时。
> §N 编号全局稳定、**永不重排**；跨文件引用一律写 `03§N`。
> 本文件是 [03_GOTCHAS.md](../03_GOTCHAS.md) 索引登记的分域正文，坑点唯一事实源。

---

## 1. PyVisa 清理时崩溃（已处理）

PyVisa `ResourceManager.__del__` 在解释器退出时偶尔抛异常，导致退出崩溃。
主入口已做了防御性 patch，不要删除：

参考 [main.py:L52-L59](../../../main.py#L52-L59)

```python
_original_rm_del = pyvisa.ResourceManager.__del__
def _safe_rm_del(self):
    try:
        _original_rm_del(self)
    except Exception:
        pass
pyvisa.ResourceManager.__del__ = _safe_rm_del
```

## 5. VISA 资源路径硬编码

**绝不允许**在业务代码写死 VISA 地址（如 `USB0::0x...::INSTR`）。必须：
1. 通过 `ui/styles/*_module_frame.py` 的搜索按钮扫描；
2. 用户在下拉框中选择；
3. 传给 `instruments.factory.create_xxx`。

## 6. 仪器断线重连

仪器长时间空闲或 USB 被抢占会掉线。仪器类 `is_connected()` 不要假设恒真；
调用 `read/write` 前要有超时保护；异常要落盘日志并通知 UI。

## 13. 温箱 Modbus CRC

VT6002 使用 Modbus RTU（CRC16）。串口波特率、奇偶校验、起止位需严格匹配；超时默认 1s 不够，建议 2-3s。

## 14. N6705C Datalog 格式

Datalog 导出是二进制 + CSV 混合格式，解析走 [n6705c_datalog_process.py](../../../instruments/power/keysight/n6705c_datalog_process.py)，不要重复造轮子。

## 15. 示波器截图

DSOX4034A / MSO64B 的截图 SCPI 指令不同：
- DSOX：`:DISP:DATA? PNG, COLor`；
- MSO64B：`HARDCopy` 系列；
建议在基类保留 `capture_screen(path)` 接口，子类各自实现。

## 20. `pyvisa_py.tcpip` 警告

`pyvisa-py` 的 TCPIP 模块在 Windows 下会 emit 警告，已过滤（[main.py:L50](../../../main.py#L50)）。不要删这行 `filterwarnings`。

## 21. VISA 后端选择（禁止硬编码 `'@py'`）

**现象**：USBTMC 仪器（如 Keysight 53230A / N6705C、Tektronix MSO64B）在 NI MAX 能正常通信，但 Python 运行时抛：

```
File ".../pyvisa_py/protocols/usbtmc.py", line 199, in __init__
    raise ValueError("No device found.")
```

**根因**：驱动层写死 `pyvisa.ResourceManager('@py')`，强制使用 `pyvisa-py`。而 Windows 上仪器的 USBTMC 驱动由 NI-VISA / Keysight IO Libraries 接管，走 `pyvisa-py`（依赖 libusb / WinUSB）时无法枚举到设备。

**规则**：

- 驱动层禁止写死 `'@py'`；默认调用 `pyvisa.ResourceManager()`，由系统自动选择 NI-VISA 等后端。
- 构造函数需提供 `visa_library` 可选参数，允许外部显式指定（`'@ni'` / `'@py'` / `r'C:\Windows\System32\visa64.dll'`）。
- 打开失败（`OSError` / `ValueError` / `pyvisa.errors.VisaIOError`）时回退到 `'@py'`，并 `logger.warning` 记录。
- 连接成功后 `logger.debug("<Class> visalib=%s", self.rm.visalib)`，便于日志快速判定后端。
- Raw Socket 必须配置 `read_termination = write_termination = "\n"`；自动识别复用其他型号驱动探测时也要配置，否则 `*IDN?` 可能因命令未结束而读取超时。

**参考实现**：
- [keysight_53230A.py:20-38](../../../instruments/frequencyCounter/keysight_53230A.py#L20-L38)
- [n6705c.py:41-55](../../../instruments/power/keysight/n6705c.py#L41-L55)
- [mso64b.py:8-23](../../../instruments/scopes/tektronix/mso64b.py#L8-L23)
- 示波器基类风格见 [dsox4034a.py:70-79](../../../instruments/scopes/keysight/dsox4034a.py#L70-L79)。

**新增仪器驱动自检**：搜 `ResourceManager\('@py'\)`，凡驱动层命中一律替换为默认 + 回退模式。

## 28. 示波器断开失灵 → 重连报 "Session already connected"（session_id 解析依赖 model 文案 + 异步断开时序）

**现象**：示波器点 Disconnect 后立刻 Connect，报 `Session dsox4034a:main_scope already connected, disconnect first`；且 Connect 按钮在断开期间永久卡禁用，界面没有 `"Disconnecting"` 之后的任何 manager 断开日志。

**根因（双坑叠加）**：

1. **`MSO64BTop._resolve_scope_session_id` 用 `self.scope_type` 猜 instrument_type**。但 `scope_type` 在 manager 连接路径下被赋为 `session.model`（如 `"DSO-X 4034A"`），`.lower()` 后是 `"dso-x 4034a"`，不在已知类型表 `("mso64b","dsox4034a")`，被**静默回退成 `mso64b`** → 解析出 `mso64b:main_scope`，而真实 session 是 `dsox4034a:main_scope`。`get_session` 返回 None → 跳过 `manager.disconnect_async()`，只走 `self.mso64b.disconnect()` 关了 VISA，**manager 里 session 永远 `connected=True`**。重连必撞 already connected。
2. **UI 在异步断开未完成时就同步复位按钮**（早期实现），或反过来等待永不到来的 `session_disconnected`（修复不当）导致按钮卡死。

**修复**：

- [mso64b_top.py `_resolve_scope_session_id`](../../../ui/pages/oscilloscope/mso64b_top.py#L27)：改为**优先按 slot 遍历 `("dsox4034a","mso64b")` 找 manager 里真实 `connected=True` 的 session**，文案解析仅作兜底，且兼容 `"dso-x"`/`"dsox"` 前缀。
- [oscilloscope_module_frame.py `_on_disconnect_scope`](../../../ui/modules/oscilloscope_module_frame.py#L571) 与 [oscilloscope_base_ui.py `_disconnect_instrument`](../../../ui/pages/oscilloscope/oscilloscope_base_ui.py#L1840)：manager 异步路径调 `disconnect_async` 后**保持按钮禁用直接 return**，由 `session_disconnected` / `connection_changed` 信号在后台 VISA 真正关闭后复位；另订阅 `disconnect_failed` 兜底恢复按钮防卡死。

**规则**：

- **凡要把"仪器型号/类型"映射到 manager session_id，禁止用 `session.model` / 用户可读文案做匹配**——model 是自由文本（`"DSO-X 4034A"`），必须用稳定的 `instrument_type` 枚举或直接按 slot 遍历真实 session。
- **`connect_async` 前 `setEnabled(False)` 后，所有状态同步出口（`sync_*_from_top` / `*_top_changed` / `session_disconnected` / `connect/disconnect_failed`）都必须成对 `setEnabled(True)`**；断开完成（`session_disconnected`）才是真正放行 Connect 的时机，不能 fire-and-forget 后立刻复位。
- 排查"Disconnect 没反应"先确认 `disconnect_async` 是否真被调到：调了 manager 入口就有日志，没日志=断在更上层的 id 解析/分支判断。

## 41. APx500 在 SSH 会话 0 运行 Batch 测量触发模态窗口异常

**现象**：Signal Analyzer 抛出 `RunMeasurementError`，内部为 `InvalidOperationException: UserInteractive=False`；设置 `apx.Visible=False` 无效。

**对策**：APx `Start()` / Sequence Batch 必须在 Guest 交互桌面执行；Host 通过交互式计划任务启动 Guest 进程，并用 SSH 反向转发保持命令会话。Signal Analyzer 保持 `FFTSpectrum.Checked=True`，调用测量对象 `Start()` 返回后直接读取双通道；`AcquisitionCount=1` 是正常状态，不等待它达到 `Averages`，也不调用不存在的 `Stop()`。Demo Mode 不得作为真机验证结果。

**PSRR 实时监控**：切换到 Signal Analyzer / DC Level Sequence 可能关闭 Signal Path Setup Generator。PSRR 必须始终停留 Signal Path Setup，以 `SignalMeters.LevelMeter` 读取双路 Level，以 `FftSpectrumSignalMonitor.FFTSpectrum` 读取实时频谱，不调用 `Start()` / Sequence，也不使用 Bench Mode。VIN 首次读取时 ResetAverages 并缓存双通道，VOUT 复用同帧；必须用 `GetAllXValues/GetAllYValues(channel, VerticalAxis.Left)` 读取原始频谱，`GetXValues/GetValues` 会受当前图表显示范围裁剪（实测 10 Hz 被 20 Hz 显示下限剔除）。原始频率轴允许包含 0 Hz DC bin。扫频不得改写 OUTPUT 开关，只能由显式 OUTPUT OFF 或 Disconnect 关闭。

## 43. 任何 `rm.close()` 都会误杀其它仪器连接（pyvisa 共享 RM，双后端均中招）

**现象**：A 槽 N6705C（HiSLIP）已连接，再自动连接 B 槽 IT2705 后，A 的所有读写抛 `InvalidSession: Invalid session handle`（Datalog 混合录制 Start 直接失败）；disconnect / 扫描后其它仪器"莫名断线"也属此类。

**根因**：pyvisa `ResourceManager.close()`（highlevel.py）会**先逐个 close 该 RM 创建过的所有资源（`_created_resources`）再关 RM session**，docstring 明写 *"will also terminate connections obtained from other ResourceManager instances"*。且 IVI/system VISA 后端下 library 进程级单例、多次 `ResourceManager()` 返回**同一共享 RM**（`highlevel.py:2994` 复用）；pyvisa-py 后端实测同样跨 RM 误伤 HiSLIP session。factory `auto` 探测 IT2705 的一次性 probe `disconnect()` 触发 `rm.close()` 恰好踩雷（`tests/_visa_trace.log` 真机抓栈实锤）。

**规则**：

- **应用代码任何位置都禁止调用 `rm.close()`**——RM 生命周期归进程（退出由 pyvisa atexit 兜底），驱动 `disconnect()` 只关自身 `instr.close()`；扫描/探测只关自己打开的 probe session。`Resource.close()`（仅关本 session）不受影响可正常用。
- 已全量清理：驱动层（n6705c / it2705 / visa_instrument 基类 / mso64b / dsox4034a / 53230A / 34461A / rohde_schwarz base）、core 扫描（search_worker / visa_scan / registry 三处）、UI 断开与清理（cleanup_mixin / n6705c_module_frame / consumption_test view_device）。新驱动/新扫描照此办理。
- 此前"判 `@py` 后端再跳过"的条件守卫不充分——系统 VISA 可用的机器同样中招（本机真机环境即 visa32.dll 正常工作），故改为无条件禁止。

