# 临时性能验收：P1 QPlainTextEdit 对比旧 QTextEdit（验证后可删）
import argparse
import ctypes
import gc
import os
import sys
import time
import tracemalloc

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rss_bytes():
    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ProcessMemoryCounters), ctypes.c_ulong,
    ]
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        raise OSError("GetProcessMemoryInfo failed")
    return counters.WorkingSetSize


def make_panel(max_lines):
    from ui.modules.serialCom_module.serial_log_panel import SerialLogPanel

    panel = SerialLogPanel(max_lines=max_lines, show_timestamp=False)
    panel.resize(1400, 900)
    panel.show()
    return panel


def firmware_line(index):
    tag = "ERROR" if index % 50 == 0 else "INFO"
    return (
        f"[{tag}] {index:06d}/ 1034/DSP/I/M0 / 1 | mpu[OK]: "
        f"addr=0x{index:08X} valid=1 mem_attr=15 mem_type=24 vbat={3800 + index % 200}"
    )


def populate(panel, count):
    for index in range(count):
        panel.append_log(firmware_line(index))


def measure_memory():
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    panel = make_panel(500000)
    panel.display_paused = True
    gc.collect()
    rss_before = rss_bytes()
    tracemalloc.start()
    started = time.perf_counter()
    populate(panel, 500000)
    elapsed = time.perf_counter() - started
    gc.collect()
    python_current, python_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_after = rss_bytes()
    print(
        f"MEMORY lines={len(panel.all_logs)} elapsed={elapsed:.3f}s "
        f"python_current={python_current / 1048576:.1f}MiB "
        f"python_peak={python_peak / 1048576:.1f}MiB "
        f"rss_delta={(rss_after - rss_before) / 1048576:.1f}MiB "
        f"rss_total={rss_after / 1048576:.1f}MiB"
    )
    panel.close()
    app.processEvents()


def set_filter(panel, pattern, highlight_only=False):
    panel.filter_highlight_only_cb.setChecked(highlight_only)
    panel.filter_input.setText(pattern)
    started = time.perf_counter()
    panel.apply_filter()
    return time.perf_counter() - started


def measure_performance():
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    panel = make_panel(200000)
    started = time.perf_counter()
    populate(panel, 170000)
    panel.flush_pending()
    app.processEvents()
    print(f"LOAD lines={len(panel.all_logs)} elapsed={time.perf_counter() - started:.3f}s")

    panel.filter_row.show()
    full_filter = set_filter(panel, "OK")
    print(f"FILTER_FULL seconds={full_filter:.3f} blocks={panel.log_edit.document().blockCount()}")
    sparse_filter = set_filter(panel, "ERROR")
    print(f"FILTER_SPARSE seconds={sparse_filter:.3f} blocks={panel.log_edit.document().blockCount()}")

    set_filter(panel, "")
    highlight_only = set_filter(panel, "ERROR", highlight_only=True)
    print(f"HIGHLIGHT_ONLY seconds={highlight_only:.3f}")
    set_filter(panel, "")
    started = time.perf_counter()
    panel.add_highlight_keyword("vbat")
    keyword = time.perf_counter() - started
    print(f"KEYWORD_ADD seconds={keyword:.3f}")

    panel.close()
    app.processEvents()
    panel = make_panel(20000)
    populate(panel, 20000)
    panel.flush_pending()
    app.processEvents()
    chunk_line = "123456/ 1034/DSP/I/M0 / 1 | mpu[OK]: addr=0x00000000 valid=1 vbat=3899\n"
    chunk = (chunk_line * (10000 // len(chunk_line) + 1)).encode("ascii")[:10000]
    lines_per_chunk = chunk.count(b"\n")
    total_lines = 0
    started = time.perf_counter()
    for _ in range(20):
        for _ in range(4000 // lines_per_chunk):
            panel.append_rx_data(chunk)
            total_lines += lines_per_chunk
        panel.flush_pending()
    app.processEvents()
    elapsed = time.perf_counter() - started
    print(
        f"RX lines={total_lines} seconds={elapsed:.3f} "
        f"lines_per_second={total_lines / elapsed:.0f}"
    )
    panel.close()
    app.processEvents()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--memory", action="store_true")
    args = parser.parse_args()
    if args.baseline:
        standalone = os.path.join(PROJECT_ROOT, "ui", "modules", "serialcom_module_standalone")
        sys.path.insert(0, standalone)
    else:
        sys.path.insert(0, PROJECT_ROOT)
    if args.memory:
        measure_memory()
    else:
        measure_performance()


if __name__ == "__main__":
    main()
