"""ConfigManagerDialog — 按芯片与版本分类管理配置（打开 / 新增 / 重命名 / 移动 / 删除）。

目录结构：``<root>/<芯片名>/[版本/]<配置名>.json``；无版本配置仍直接放在芯片目录。
由 ``_base_subpage._ConfigManagerDialog`` 拆出，样式走
``apply_qss(self, "dialog")``（token 化，视觉与旧 DIALOG_QSS 一致）。

独立文件后子页基类只面对 ``ConfigManagerDialog(root, module_type, parent)``
+ ``selected_path()`` / ``selected_identity()`` 接口。
"""
from __future__ import annotations

import json
import os
import re
import shutil

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton,
    QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from log_config import get_logger
from resource_path import get_resource_base
from ui.pages.module_test._sections.config_store import migrate_legacy_chip_versions
from ui.theme import apply_qss, current_theme
from ui.utils.icon_utils import tinted_svg_icon

from lib.i2c.Bes_I2CIO_Interface import I2CWidthFlag

_logger = get_logger(__name__)

_CONFIG_SCHEMA_VERSION = 1
_ICONS_DIR = os.path.join(get_resource_base(), "resources", "icons")


class ConfigManagerDialog(QDialog):
    """配置管理器：按芯片与版本管理（打开 / 新增 / 重命名 / 移动归属 / 删除）配置。"""

    def __init__(self, root: str, module_type: str, parent=None,
                 display_name: str = ""):
        super().__init__(parent)
        self._root = root
        self._module_type = module_type
        self.setWindowTitle(f"{display_name or module_type.upper()} Config Manager")
        self.setMinimumSize(520, 480)
        apply_qss(self, "dialog")
        self._selected_path: str | None = None
        self._selected_identity: tuple[str, str] | None = None
        self._all_expanded = False
        migrate_legacy_chip_versions(self._root)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        layout.addWidget(QLabel("按芯片与版本分类管理配置，双击打开；右侧按钮进行管理："))

        body = QHBoxLayout()
        body.setSpacing(8)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["名称", "归属芯片", "芯片版本"])
        self.tree.setColumnWidth(0, 180)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.currentItemChanged.connect(self._on_current_changed)

        self.expand_btn = QToolButton(self.tree.header())
        self.expand_btn.setObjectName("configExpandAllBtn")
        self.expand_btn.setAutoRaise(True)
        self.expand_btn.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.expand_btn.setFocusPolicy(Qt.NoFocus)
        self.expand_btn.setCursor(Qt.PointingHandCursor)
        self.expand_btn.setFixedWidth(24)
        self.expand_btn.setIconSize(QSize(16, 16))
        self.expand_btn.clicked.connect(self._on_toggle_expand_all)
        header = self.tree.header()
        header.sectionResized.connect(self._position_expand_button)
        header.sectionMoved.connect(self._position_expand_button)
        self.tree.horizontalScrollBar().valueChanged.connect(self._position_expand_button)
        body.addWidget(self.tree, 1)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(6)
        self.open_btn = QPushButton("打开")
        self.open_btn.setDefault(True)
        self.open_btn.setAutoDefault(True)
        self.new_btn = QPushButton("新增配置…")
        self.rename_btn = QPushButton("重命名…")
        self.move_btn = QPushButton("移动归属…")
        self.delete_btn = QPushButton("删除")
        for _b in (self.open_btn, self.new_btn, self.rename_btn, self.move_btn, self.delete_btn):
            _b.setMinimumWidth(88)
            _b.setCursor(Qt.PointingHandCursor)
        self.open_btn.clicked.connect(self._accept_selection)
        self.new_btn.clicked.connect(self._on_new_config)
        self.rename_btn.clicked.connect(self._on_rename)
        self.move_btn.clicked.connect(self._on_move)
        self.delete_btn.clicked.connect(self._on_delete)
        btn_col.addWidget(self.open_btn)
        btn_col.addWidget(self.new_btn)
        btn_col.addWidget(self.rename_btn)
        btn_col.addWidget(self.move_btn)
        btn_col.addWidget(self.delete_btn)
        btn_col.addStretch()
        body.addLayout(btn_col)
        layout.addLayout(body, 1)

        close_btn = QPushButton("关闭")
        close_btn.setDefault(False)
        close_btn.setAutoDefault(False)
        close_btn.setMinimumWidth(88)
        close_btn.clicked.connect(self.reject)
        close_row = QHBoxLayout()
        close_row.addStretch()
        close_row.addWidget(close_btn)
        layout.addLayout(close_row)

        self._populate()
        self._position_expand_button()
        QTimer.singleShot(0, self._position_expand_button)
        self._on_current_changed(self.tree.currentItem(), None)

    # ------------------------------------------------------------------ data
    @staticmethod
    def _safe(text: str, fallback: str) -> str:
        cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (text or "").strip()).strip(" .")
        return cleaned or fallback

    def _chip_names(self) -> list[str]:
        if not os.path.isdir(self._root):
            return []
        return sorted(
            d for d in os.listdir(self._root)
            if os.path.isdir(os.path.join(self._root, d))
        )

    def _config_entries(self) -> list[tuple[str, str, str]]:
        entries: list[tuple[str, str, str]] = []
        for chip in self._chip_names():
            chip_path = os.path.join(self._root, chip)
            for filename in sorted(f for f in os.listdir(chip_path)
                                   if f.lower().endswith(".json")):
                entries.append((chip, "", os.path.join(chip_path, filename)))
            for version in sorted(d for d in os.listdir(chip_path)
                                  if os.path.isdir(os.path.join(chip_path, d))):
                version_path = os.path.join(chip_path, version)
                for filename in sorted(f for f in os.listdir(version_path)
                                       if f.lower().endswith(".json")):
                    entries.append((chip, version, os.path.join(version_path, filename)))
        return entries

    def _version_names(self, chip: str) -> list[str]:
        return sorted({version for entry_chip, version, _path in self._config_entries()
                       if entry_chip == chip and version})

    def _populate(self, select_path: str | None = None) -> None:
        self.tree.clear()
        entries = self._config_entries()
        select_item: QTreeWidgetItem | None = None
        chip_nodes: dict[str, QTreeWidgetItem] = {}
        version_nodes: dict[tuple[str, str], QTreeWidgetItem] = {}
        for chip, version, cfg_path in entries:
            chip_node = chip_nodes.get(chip)
            if chip_node is None:
                chip_node = QTreeWidgetItem([chip, "", ""])
                chip_node.setFlags(Qt.ItemIsEnabled)
                chip_node.setData(0, Qt.UserRole, None)
                self.tree.addTopLevelItem(chip_node)
                chip_nodes[chip] = chip_node
            parent_node = chip_node
            if version:
                version_key = (chip, version)
                version_node = version_nodes.get(version_key)
                if version_node is None:
                    version_node = QTreeWidgetItem([version, "", ""])
                    version_node.setFlags(Qt.ItemIsEnabled)
                    version_node.setData(0, Qt.UserRole, None)
                    chip_node.addChild(version_node)
                    version_nodes[version_key] = version_node
                parent_node = version_node
            name = os.path.splitext(os.path.basename(cfg_path))[0]
            cfg_node = QTreeWidgetItem([name, chip, version or "—"])
            cfg_node.setData(0, Qt.UserRole, cfg_path)
            cfg_node.setData(1, Qt.UserRole, chip)
            cfg_node.setData(2, Qt.UserRole, version)
            parent_node.addChild(cfg_node)
            if select_path and os.path.normpath(cfg_path) == os.path.normpath(select_path):
                select_item = cfg_node
        if not entries:
            placeholder = QTreeWidgetItem(["（暂无已保存的配置）", "", ""])
            placeholder.setFlags(Qt.ItemIsEnabled)
            placeholder.setData(0, Qt.UserRole, None)
            self.tree.addTopLevelItem(placeholder)
        if select_item is not None:
            self.tree.setCurrentItem(select_item)
        self._set_all_expanded(self._all_expanded)

    def _position_expand_button(self, *_args) -> None:
        header = self.tree.header()
        section = 2
        section_size = header.sectionSize(section)
        x = (header.sectionViewportPosition(section) + section_size
             - self.expand_btn.width() - 4)
        y = max(0, (header.height() - self.expand_btn.height()) // 2)
        self.expand_btn.move(x, y)
        self.expand_btn.setVisible(section_size >= self.expand_btn.width() + 24)
        self.expand_btn.raise_()

    def _set_all_expanded(self, expanded: bool) -> None:
        self._all_expanded = expanded
        if expanded:
            self.tree.expandAll()
        else:
            self.tree.collapseAll()
        action_text = "全部折叠" if expanded else "全部展开"
        icon_name = "tree-collapse-all.svg" if expanded else "tree-expand-all.svg"
        self.expand_btn.setIcon(tinted_svg_icon(
            os.path.join(_ICONS_DIR, icon_name), current_theme().text_secondary, 16))
        self.expand_btn.setToolTip(action_text)
        self.expand_btn.setAccessibleName(action_text)

    def _on_toggle_expand_all(self) -> None:
        self._set_all_expanded(not self._all_expanded)

    def _current_cfg(self) -> tuple[str | None, str | None, str | None]:
        """返回 (配置路径, 归属芯片, 芯片版本)，未选中配置返回空三元组。"""
        item = self.tree.currentItem()
        if not item:
            return None, None, None
        path = item.data(0, Qt.UserRole)
        chip = item.data(1, Qt.UserRole)
        version = item.data(2, Qt.UserRole)
        if not path:
            return None, None, None
        return path, chip, version

    def _on_current_changed(self, current: QTreeWidgetItem, _prev) -> None:
        is_cfg = bool(current and current.data(0, Qt.UserRole))
        self.open_btn.setEnabled(is_cfg)
        self.rename_btn.setEnabled(is_cfg)
        self.move_btn.setEnabled(is_cfg)
        self.delete_btn.setEnabled(is_cfg)

    # ------------------------------------------------------------------ open
    def _on_item_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        if item and item.data(0, Qt.UserRole):
            self._selected_path = item.data(0, Qt.UserRole)
            self._selected_identity = (
                item.data(1, Qt.UserRole), item.data(2, Qt.UserRole) or "")
            self.accept()

    def _accept_selection(self) -> None:
        path, chip, version = self._current_cfg()
        if path:
            self._selected_path = path
            self._selected_identity = (chip, version or "")
            self.accept()

    def selected_path(self) -> str | None:
        return self._selected_path

    def selected_identity(self) -> tuple[str, str] | None:
        return self._selected_identity

    # ------------------------------------------------------------------ manage
    def _on_new_config(self) -> None:
        chips = self._chip_names()
        chip, ok = QInputDialog.getItem(
            self, "新增配置", "归属芯片（可输入新名称新建分类）：",
            chips, 0, True)
        if not ok or not chip.strip():
            return
        chip = self._safe(chip, "未分类芯片")
        version, ok = QInputDialog.getItem(
            self, "新增配置", "芯片版本（无版本可留空）：",
            self._version_names(chip), 0, True)
        if not ok:
            return
        version = self._safe(version, "")
        category = f"{chip} / {version}" if version else chip
        name, ok = QInputDialog.getText(
            self, "新增配置", f"配置名称（归入「{category}」）：",
            text=self._module_type)
        if not ok:
            return
        name = self._safe(name, self._module_type)
        target_dir = os.path.join(self._root, chip)
        if version:
            target_dir = os.path.join(target_dir, version)
        path = os.path.join(target_dir, f"{name}.json")
        if os.path.exists(path):
            QMessageBox.warning(self, "新增失败", f"配置「{name}」已存在。")
            return
        default_cfg = self._default_config(chip, version)
        payload = {
            "schema_version": _CONFIG_SCHEMA_VERSION,
            "module_type": self._module_type,
            "config": default_cfg,
        }
        try:
            os.makedirs(target_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        except OSError:
            _logger.error("新增配置文件失败：%s", path, exc_info=True)
            QMessageBox.warning(self, "新增失败", "配置写入失败，详见日志。")
            return
        self._populate(select_path=path)

    def _default_config(self, chip: str, version: str = "") -> dict:
        config = {
            "selected_items": [],
            "chip_name": chip,
            "chip_version": version,
            "module_name": "",
            "operator": "",
            "temp_test_enabled": False,
            "temperature": "",
            "temp_soak_s": 300,
            "temp_tolerance_c": 2,
            "temp_wait_s": 1800,
            "vbat_channel": "CH 1",
            "vin_channel": "CH 2",
            "vout_channel": "CH 2",
            "iload_channel": "CH 3",
            "force_channel": "CH 2",
            "vout_nominal_mv": (
                1800 if self._module_type in ("ldo", "single_ldo") else 1200),
            "device_addr": "0x00",
            "width_flag": int(I2CWidthFlag.BIT_10),
            "scope_vout_channel": 1,
            "item_overrides": {},
        }
        if self._module_type in ("ldo", "single_ldo"):
            config["vin_v"] = 3.8
        return config

    def _on_rename(self) -> None:
        path, _chip, _version = self._current_cfg()
        if not path:
            return
        old_name = os.path.splitext(os.path.basename(path))[0]
        name, ok = QInputDialog.getText(
            self, "重命名配置", "新的配置名称：", text=old_name)
        if not ok:
            return
        name = self._safe(name, old_name)
        if name == old_name:
            return
        new_path = os.path.join(os.path.dirname(path), f"{name}.json")
        if os.path.exists(new_path):
            QMessageBox.warning(self, "重命名失败", f"配置「{name}」已存在。")
            return
        try:
            os.replace(path, new_path)
        except OSError:
            _logger.error("重命名配置失败：%s -> %s", path, new_path, exc_info=True)
            QMessageBox.warning(self, "重命名失败", "无法重命名，详见日志。")
            return
        self._populate(select_path=new_path)

    def _on_move(self) -> None:
        path, chip, version = self._current_cfg()
        if not path:
            return
        chips = self._chip_names()
        current_idx = chips.index(chip) if chip in chips else 0
        target, ok = QInputDialog.getItem(
            self, "移动归属", "将配置移到哪个芯片分类（可输入新名称）：",
            chips, current_idx, True)
        if not ok or not target.strip():
            return
        target = self._safe(target, chip)
        versions = self._version_names(target)
        version_idx = versions.index(version) if version in versions else 0
        target_version, ok = QInputDialog.getItem(
            self, "移动归属", "目标芯片版本（无版本可留空）：",
            versions, version_idx, True)
        if not ok:
            return
        target_version = self._safe(target_version, "")
        if target == chip and target_version == (version or ""):
            return
        fname = os.path.basename(path)
        target_dir = os.path.join(self._root, target)
        if target_version:
            target_dir = os.path.join(target_dir, target_version)
        new_path = os.path.join(target_dir, fname)
        if os.path.exists(new_path):
            category = f"{target} / {target_version}" if target_version else target
            QMessageBox.warning(
                self, "移动失败",
                f"「{category}」下已存在同名配置「{os.path.splitext(fname)[0]}」。")
            return
        try:
            os.makedirs(target_dir, exist_ok=True)
            shutil.move(path, new_path)
        except OSError:
            _logger.error("移动配置失败：%s -> %s", path, new_path, exc_info=True)
            QMessageBox.warning(self, "移动失败", "无法移动配置，详见日志。")
            return
        self._populate(select_path=new_path)

    def _on_delete(self) -> None:
        path, chip, version = self._current_cfg()
        if not path:
            return
        name = os.path.splitext(os.path.basename(path))[0]
        category = f"{chip} / {version}" if version else chip
        resp = QMessageBox.question(
            self, "删除确认",
            f"确定删除配置「{name}」（「{category}」）？此操作不可恢复。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if resp != QMessageBox.Yes:
            return
        try:
            os.remove(path)
        except OSError:
            _logger.error("删除配置失败：%s", path, exc_info=True)
            QMessageBox.warning(self, "删除失败", "无法删除配置，详见日志。")
            return
        self._populate()
