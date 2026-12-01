# -*- coding: utf-8 -*-
"""Stage Resample 导出 worker 端到端冒烟（offscreen，临时调试用）。"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import QApplication

from ui.pages.power_analyzer.datalog.workers import _StageResampleWorker
from ui.pages.power_analyzer.power_analyzer_settings_dialog import stage_resample_params


def main():
    app = QApplication.instance() or QApplication([])
    dt = 20.48e-6
    n = 4000
    t = np.arange(n) * dt
    y = np.full(n, 5000.0)  # mA
    y[470:479] = 199000.0
    y[2000:2009] = 200000.0
    y += np.random.default_rng(1).normal(0, 300, n)
    channels = [
        {"label": "CH1 I", "display": "A-I1", "time": t, "values": y * 1e-3},
        {"label": "CH2 I", "display": "A-I2", "time": t, "values": y * 1e-3},
    ]
    out_dir = tempfile.mkdtemp()
    base = os.path.join(out_dir, "stages.txt")
    log_path = os.path.join(out_dir, "log.txt")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("Time(s)\n0.009625\n0.009792\n")

    params = stage_resample_params()
    results = {}

    def run_case(name, stage_log):
        worker = _StageResampleWorker(channels, base, params, stage_log)
        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.result_ready.connect(lambda payload: results.update({name: payload}))
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.start()
        while thread.isRunning():
            app.processEvents()
        app.processEvents()

    run_case("auto", "")
    run_case("log", log_path)

    auto = results["auto"]
    assert len(auto["channels"]) == 2
    assert len(auto["files"]) == 4
    for p in auto["files"]:
        assert os.path.isfile(p), p
    assert any("A-I1" in os.path.basename(p) for p in auto["files"])
    m = auto["channels"][0]["metrics"]
    assert m["n_stages"] >= 4 and abs(m["charge_error_pct"]) < 0.1
    logged = results["log"]
    assert logged["channels"][0]["metrics"]["n_stages"] == 3  # 日志切 3 段
    print("auto stages:", m["n_stages"], "compression: %.0fx" % m["compression"])
    print("log stages:", logged["channels"][0]["metrics"]["n_stages"])
    print("files:", [os.path.basename(p) for p in auto["files"]])
    print("STAGE RESAMPLE EXPORT SMOKE OK")
    QTimer.singleShot(0, app.quit)


if __name__ == "__main__":
    main()