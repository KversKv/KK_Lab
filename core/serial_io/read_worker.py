from PySide6.QtCore import QObject, QThread, Qt, Signal

from log_config import get_logger

logger = get_logger(__name__)


class SerialReadWorker(QObject):
    data_received = Signal(bytes)
    error = Signal(str)
    finished = Signal()

    def __init__(self, serial_conn):
        super().__init__()
        self._serial_conn = serial_conn
        self._running = True
        self._close_on_exit = False

    def stop(self):
        self._running = False

    def close_on_exit(self):
        """读线程阻塞在驱动调用里无法即时退出时，由 worker 退出前自行关闭句柄。

        设备拔出后主线程若直接 close() 仍被读线程占用的句柄，属跨线程未定义行为，
        可能触发原生 abort；改由本方法把关闭动作移交到读线程自身执行。
        """
        self._close_on_exit = True

    def run(self):
        try:
            while self._running:
                try:
                    if self._serial_conn is None or not self._serial_conn.is_open:
                        break
                    if self._serial_conn.in_waiting > 0:
                        data = self._serial_conn.read(self._serial_conn.in_waiting)
                        if data:
                            self.data_received.emit(data)
                    else:
                        QThread.msleep(50)
                except Exception as e:
                    if self._running:
                        self.error.emit(str(e))
                    break
        finally:
            if self._close_on_exit and self._serial_conn is not None:
                try:
                    self._serial_conn.close()
                except Exception:
                    logger.warning("Serial close on worker exit failed", exc_info=True)
            self.finished.emit()


# 超时未退出的读线程保活列表：worker 无父对象，若主线程丢弃最后一个 Python 引用，
# 会在主线程跨线程析构仍运行于读线程的 QObject，破坏 Qt 内部状态导致 abort。
# 此处保留引用直至线程真正结束（下次 retire 时惰性清理已结束项）。
_retired_read_threads = []


def retire_read_thread(thread, worker):
    """读线程 wait() 超时后的安全收尾（仅主线程调用）。

    句柄关闭移交 worker 退出前执行；线程/worker 引用保活到线程真正 finished，
    避免跨线程析构。调用方此后不得再 close() 同一句柄。
    """
    if worker is not None:
        worker.close_on_exit()
    if thread is None:
        return
    _retired_read_threads[:] = [
        (t, w) for t, w in _retired_read_threads if not t.isFinished()
    ]
    _retired_read_threads.append((thread, worker))
    logger.warning(
        "Serial read thread did not exit within timeout; "
        "handle close deferred to worker exit (device removed?)"
    )


def start_serial_read(serial_conn, data_received, error, parent=None, on_finished=None):
    """创建并启动标准读线程，返回 (thread, worker)。"""
    worker = SerialReadWorker(serial_conn)
    thread = QThread(parent)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.data_received.connect(data_received)
    worker.error.connect(error)
    worker.finished.connect(thread.quit, Qt.DirectConnection)
    thread.finished.connect(worker.deleteLater)
    if on_finished is not None:
        thread.finished.connect(on_finished)
        thread._serial_finished_slot = on_finished
    thread.start()
    return thread, worker


def stop_serial_read(thread, worker, timeout_ms=2000):
    """停止读线程；超时由 retire_read_thread 保活并延迟关闭句柄。"""
    if worker is not None:
        worker.stop()
    stopped = True
    if thread is not None and thread.isRunning():
        thread.quit()
        stopped = thread.wait(timeout_ms)
        if not stopped:
            finished_slot = getattr(thread, "_serial_finished_slot", None)
            if finished_slot is not None:
                try:
                    thread.finished.disconnect(finished_slot)
                except (RuntimeError, TypeError):
                    pass
            retire_read_thread(thread, worker)
    return stopped
