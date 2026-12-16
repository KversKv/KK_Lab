# -*- coding: utf-8 -*-
"""SerialLogPanel 手动保存的统一文件生命周期。"""

import os
import re

from datetime import datetime

from PySide6.QtWidgets import QDialog, QMessageBox

from log_config import get_logger
from ui.modules.serialCom_module.dialogs.save_dialog import _SerialSaveDialog
from ui.modules.serialCom_module.file_dialog_memory import last_dir, remember_dir

logger = get_logger(__name__)


def strip_log_timestamp(raw):
    return re.sub(r"^\d{2}:\d{2}:\d{2}\.\d{3}\s", "", raw)


class SerialSaveController:
    def __init__(
        self,
        parent,
        panel,
        *,
        default_name,
        default_dir="",
        fallback_dir="",
        buffer_writer=None,
        on_message=None,
    ):
        self.parent = parent
        self.panel = panel
        self.default_name = default_name
        self.default_dir = default_dir
        self.fallback_dir = fallback_dir
        self.buffer_writer = buffer_writer
        self.on_message = on_message
        self.handle = None
        self.path = None
        self.keep_timestamp = True

    @staticmethod
    def _value(value):
        return value() if callable(value) else value

    def _message(self, text):
        if self.on_message is not None:
            self.on_message(text)

    def start(self):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = self._value(self.default_name) or f"serial_log_{timestamp}.txt"
        default_dir = last_dir("save_log", self._value(self.default_dir))
        dialog = _SerialSaveDialog(
            self.parent,
            default_dir=default_dir,
            default_name=default_name,
            keep_timestamp=self.keep_timestamp,
        )
        if dialog.exec() != QDialog.Accepted:
            return False
        config = dialog.get_config()
        save_dir = config["directory"] or self._value(self.fallback_dir)
        name = config["name"] or default_name
        if not name.lower().endswith(".txt"):
            name += ".txt"
        if not save_dir:
            self._message("[ERROR] Save: no directory selected")
            return False
        try:
            os.makedirs(save_dir, exist_ok=True)
        except OSError as exc:
            logger.error("Save: cannot create directory %s", save_dir, exc_info=True)
            QMessageBox.warning(self.parent, "Save", f"Cannot create directory:\n{exc}")
            return False
        file_path = os.path.join(save_dir, name)
        if os.path.exists(file_path):
            reply = QMessageBox.question(
                self.parent,
                "Save",
                f"File already exists:\n{file_path}\n\nOverwrite it?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return False
        try:
            handle = open(file_path, "w", encoding="utf-8")
        except OSError as exc:
            logger.error("Save: cannot open file %s", file_path, exc_info=True)
            QMessageBox.warning(self.parent, "Save", f"Cannot open file:\n{exc}")
            return False

        self.keep_timestamp = bool(config["keep_timestamp"])
        try:
            if self.buffer_writer is not None:
                self.buffer_writer(handle, self.keep_timestamp)
            else:
                for raw, _html, _line_no in self.panel.all_logs:
                    line = raw if self.keep_timestamp else strip_log_timestamp(raw)
                    handle.write(line + "\n")
            handle.flush()
        except OSError:
            logger.error("Save: failed writing buffer to %s", file_path, exc_info=True)
            try:
                handle.close()
            except OSError:
                pass
            QMessageBox.warning(self.parent, "Save", "Failed to write existing buffer.")
            return False

        self.handle = handle
        self.path = file_path
        remember_dir("save_log", save_dir)
        self._message(f"[INFO] Save started: {file_path}")
        return True

    def _reset_button(self):
        button = self.panel.save_btn
        if button is not None and button.isChecked():
            button.setChecked(False)

    def stop(self):
        if self.handle is None:
            return
        path = self.path
        try:
            self.handle.flush()
            self.handle.close()
        except OSError:
            pass
        self.handle = None
        self.path = None
        if path:
            self._message(f"[INFO] Save stopped: {path}")
        self._reset_button()

    def write(self, raw):
        if self.handle is None:
            return
        line = raw if self.keep_timestamp else strip_log_timestamp(raw)
        try:
            self.handle.write(line + "\n")
            self.handle.flush()
        except OSError:
            logger.error("Save: failed appending to %s", self.path, exc_info=True)
            try:
                self.handle.close()
            except OSError:
                pass
            self.handle = None
            self.path = None
            self._reset_button()
