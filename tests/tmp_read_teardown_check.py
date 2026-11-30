import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QThread

app = QApplication([])

# 1) save_toggled 缺参修复
from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel

panel = SerialLogPanel(title="t", show_save_button=True)
got = []
panel.save_toggled.connect(lambda v: got.append(v))
panel.save_btn.click()
app.processEvents()
assert got == [True], got
panel.save_btn.click()
app.processEvents()
assert got == [True, False], got
print("save_toggled OK:", got)

# 2) 阻塞读线程超时 retire：句柄由 worker 退出前关闭，引用保活
from core.serial_io.read_worker import SerialReadWorker, retire_read_thread, _retired_read_threads

release = threading.Event()


class BlockedConn:
    is_open = True
    closed = False

    @property
    def in_waiting(self):
        release.wait(5)  # 模拟阻塞在驱动调用
        return 0

    def read(self, n):
        return b""

    def close(self):
        self.closed = True


conn = BlockedConn()
worker = SerialReadWorker(conn)
thread = QThread()
worker.moveToThread(thread)
thread.started.connect(worker.run)
from PySide6.QtCore import Qt
worker.finished.connect(thread.quit, Qt.DirectConnection)
thread.start()
QThread.msleep(100)

worker.stop()
thread.quit()
exited = thread.wait(300)
assert not exited, "should still be blocked"
retire_read_thread(thread, worker)
assert (thread, worker) in _retired_read_threads
assert not conn.closed, "main thread must not close handle"
release.set()  # 解除阻塞 → worker 退出前自行 close
assert thread.wait(3000), "thread should finish after release"
app.processEvents()
assert conn.closed, "worker should close handle on exit"
print("retire/close_on_exit OK; retired entries:", len(_retired_read_threads))
print("ALL OK")
