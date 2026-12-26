# 03 坑点 · 串口（§N 索引见 [03_GOTCHAS.md](../03_GOTCHAS.md)）

> 📌 何时读我：改 `core/serial_io/`、`ui/modules/serialCom_module/`、串口读线程时。
> §N 编号全局稳定、**永不重排**；跨文件引用一律写 `03§N`。
> 本文件是 [03_GOTCHAS.md](../03_GOTCHAS.md) 索引登记的分域正文，坑点唯一事实源。

---

## 46. Auto-Baud 运行时重扫后日志出现大段假 `[RX(HEX)] 00 00`（驱动垃圾缓冲未清）

**现象**：串口日志偶发数千字节的全 00 HEX 突发，常紧跟二进制握手帧（如 `BE 19 ...`）之后；其它串口工具看同一设备无此现象。

**根因**：二进制帧被 `score_rx_data` 评低分 → Auto-Detect runtime rescan 在**活连接**上逐个切候选波特率；设备仍按原波特率发流，错误波特率下 Windows 驱动收进大量帧错误字节（典型 0x00）塞满 RX 缓冲。扫描结束 `_restore_baudrate` 只恢复波特率不清缓冲，`_sc_on_auto_baud_thread_cleanup` 重启读线程后把积压垃圾一次性读进日志。系统日志默认隐藏（`_sc_show_system_log=False`），rescan 提示不可见，故看似"凭空出现"。

**规则**：

- 凡在活连接上做过波特率试探/切换，恢复读线程前必须 `reset_input_buffer()` 清驱动 RX 缓冲（错误波特率期间的字节全是垃圾，丢弃是正确语义）；统一在 `_sc_on_auto_baud_thread_cleanup` 重启读线程前执行。
- 禁止改为在显示层过滤全 00 段——违反"保留原始 HEX"契约（见 ui/modules/AGENTS.md ASCII-HEX 条），会误杀真实数据。
- 排查此类"假数据"先怀疑本工具自身的旁路操作（重扫/切参数/双读线程），再怀疑设备；对照其它串口工具是有效判据。

## 47. 串口设备拔出闪退（abort）：wait 超时后跨线程关句柄 / 析构 worker

**现象**：连接中的串口物理拔出后进程无声 abort；`serial_crash.log` faulthandler 仅主线程停在 `app.exec()`（无 Python 槽帧），`serial_diag.log` 无 CRITICAL。判据同 §26：仅主线程的 abort ≈ Qt 线程/对象生命周期损坏，而非野指针。另一铁证：切端口日志里 `Read error: 句柄无效` 出现在新 `Connected` **之后**——旧读线程仍阻塞时句柄已被主线程 close。

**根因**：设备拔出后读线程阻塞在 Win32 `ClearCommError`/`ReadFile`，`_stop_serial_read` 的 `wait(2000)` 超时后仍：① 置空无父对象 worker 的最后 Python 引用 → 主线程跨线程析构运行中线程的 QObject；② 调用方继续 `conn.close()` 关掉仍被读线程占用的句柄（跨线程未定义行为）。另 `worker.finished → thread.quit` 默认队列连接（QThread 对象亲和主线程），主线程阻塞在 wait() 时 quit 无法送达，线程滞留放大竞态。

**修复**：
- `core/serial_io/read_worker.py` 增 `SerialReadWorker.close_on_exit()` + 模块级 `retire_read_thread(thread, worker)`：wait 超时把句柄关闭移交 worker 退出前执行，线程/worker 引用保活到真正 finished（惰性清理），调用方不得再 close。
- 三处读线程装配 `worker.finished.connect(thread.quit, Qt.DirectConnection)`（quit 线程安全）。
- 主/额外/浮窗/`SerialSession` 断开路径据 `_stop_*` 返回 bool 决定是否 close；`close_serial` 先停读线程再 `cleanup_all()`（session.cleanup 会 close 主句柄）。
- 热插拔重扫 `singleShot(0)` → `singleShot(50)`（§26 规则：finished 回调链里再起 QThread 须正延迟）。

**规则**：凡 `QThread.wait()` 可能超时的 IO 线程，超时后禁止丢引用/跨线程关资源句柄；资源关闭移交 worker 自身退出前执行，引用保活到 finished。`clicked` 等带默认参信号禁直连 `xxx.emit`（0 参发射致缺参 TypeError），用 lambda 显式传值。

