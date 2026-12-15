"""ModuleConfigStore — 配置的收集 / 回填 / 文件读写（从 _base_subpage 拆出）。

职责：
- ``collect()``：从 ``DutConfigPanel`` + ``TestPlanPanel`` + ``_item_overrides``
  收集完整 cfg；
- ``restore(cfg)``：把完整配置回填到控件（含勾选 / 参数覆写）；
- 配置文件读写（schema_version 包装）与命名弹窗（另存为）。

为什么这样拆：配置 IO 是"数据装配"而非"页面行为"，独立后子页基类只留
信号接线与 run flow；键集合变化只需改这一个文件。
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox,
    QVBoxLayout,
)

from log_config import get_logger
from resource_path import get_user_data_dir
from ui.theme import apply_qss

_logger = get_logger(__name__)

_CONFIG_SCHEMA_VERSION = 1
_LEGACY_1860_VERSIONS = {"BES1860": "A版", "BES1860verB": "B版"}


def normalize_chip_identity(chip_name: str, chip_version: str = "") -> tuple[str, str]:
    """归一化芯片归属；兼容 1860 旧版以芯片名区分 A/B 版的配置。"""
    name = (chip_name or "").strip()
    version = (chip_version or "").strip()
    legacy_version = _LEGACY_1860_VERSIONS.get(name)
    if legacy_version is not None:
        return "BES1860", version or legacy_version
    return name, version


def _set_payload_identity(payload: dict, chip_name: str, chip_version: str) -> None:
    cfg = payload.get("config")
    if not isinstance(cfg, dict):
        raise ValueError("配置文件缺少 config 对象")
    cfg["chip_name"] = chip_name
    if "chip_version" in cfg:
        cfg["chip_version"] = chip_version
        return
    updated = {}
    for key, value in cfg.items():
        updated[key] = value
        if key == "chip_name":
            updated["chip_version"] = chip_version
    payload["config"] = updated


def migrate_legacy_chip_versions(root: str) -> None:
    """把旧 BES1860/BES1860verB 目录迁移为 BES1860/A版、B版。"""
    for legacy_name, version in _LEGACY_1860_VERSIONS.items():
        source_dir = os.path.join(root, legacy_name)
        if not os.path.isdir(source_dir):
            continue
        target_dir = os.path.join(root, "BES1860", version)
        for filename in sorted(f for f in os.listdir(source_dir)
                               if f.lower().endswith(".json")):
            source_path = os.path.join(source_dir, filename)
            target_path = os.path.join(target_dir, filename)
            if os.path.exists(target_path):
                _logger.warning("跳过版本迁移，目标配置已存在：%s", target_path)
                continue
            try:
                with open(source_path, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                if not isinstance(payload, dict):
                    raise ValueError("配置文件根节点不是对象")
                _set_payload_identity(payload, "BES1860", version)
                with open(source_path, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False, indent=2)
                os.makedirs(target_dir, exist_ok=True)
                os.replace(source_path, target_path)
            except (OSError, json.JSONDecodeError, ValueError):
                _logger.error("迁移芯片版本配置失败：%s", source_path, exc_info=True)
        if legacy_name != "BES1860":
            try:
                os.rmdir(source_dir)
            except OSError:
                _logger.debug("旧芯片目录非空或无法移除：%s", source_dir, exc_info=True)


class _SaveConfigDialog(QDialog):
    """另存配置对话框，显式展示并允许调整芯片版本。"""

    def __init__(self, parent, chip_name: str, chip_version: str,
                 default_name: str):
        super().__init__(parent)
        self.setWindowTitle("另存配置")
        root = QVBoxLayout(self)
        form = QFormLayout()
        form.addRow("芯片名称：", QLabel(chip_name))
        self.version_edit = QLineEdit(chip_version)
        self.version_edit.setPlaceholderText("无版本可留空")
        form.addRow("芯片版本：", self.version_edit)
        self.name_edit = QLineEdit(default_name)
        form.addRow("配置名称：", self.name_edit)
        root.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok_btn = btns.button(QDialogButtonBox.Ok)
        ok_btn.setText("保存")
        ok_btn.setDefault(True)
        ok_btn.setAutoDefault(True)
        cancel_btn = btns.button(QDialogButtonBox.Cancel)
        cancel_btn.setText("取消")
        cancel_btn.setDefault(False)
        cancel_btn.setAutoDefault(False)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)
        apply_qss(self, "dialog")
        self.name_edit.setFocus()
        self.name_edit.selectAll()


class ModuleConfigStore:
    """Module Test 配置存取助手（每子页一个实例）。"""

    def __init__(self, *, module_type: str, dut_panel, test_plan,
                 item_overrides: dict, items_registry, module_config_panel=None,
                 judge_criteria: dict | None = None):
        self._module_type = module_type
        self._dut = dut_panel
        self._plan = test_plan
        self._overrides = item_overrides  # 子页持有的 dict（共享引用）
        self._registry = items_registry
        self._modcfg = module_config_panel
        self._judge = judge_criteria  # 子页持有的 dict（共享引用，None=不持久化）

    # ------------------------------------------------------------------ 收集
    def collect(self) -> dict[str, Any]:
        """收集完整配置（键集合与旧 get_test_config 一致）。"""
        dut = self._dut
        temp_enabled = dut.temp_test_check.isChecked()
        chip_name, chip_version = normalize_chip_identity(
            dut.chip_name_edit.text(), dut.chip_version_edit.text())
        config = {
            "selected_items": self._plan.selected_keys(),
            "chip_name": chip_name,
            "chip_version": chip_version,
            "module_name": dut.module_name_edit.text().strip(),
            "test_condition": dut.test_condition_edit.text().strip(),
            "operator": dut.operator_edit.text().strip(),
            "temp_test_enabled": temp_enabled,
            "temperature": dut.temperature_edit.text().strip() if temp_enabled else "",
            "temp_soak_s": dut.temp_soak_spin.value(),
            "temp_tolerance_c": dut.temp_tolerance_spin.value(),
            "temp_wait_s": dut.temp_wait_spin.value(),
            # Vbat 通道：DUT 主供电（旧配置无 vbat_channel 键时 restore 回落 vin_channel）
            "vbat_channel": dut.vbat_ch_combo.currentText(),
            # Vin 通道：独立输入源（Dropout / Output Voltage Scan 输入偏置专用）
            "vin_channel": dut.vin_ch_combo.currentText(),
            "vout_channel": dut.vout_ch_combo.currentText(),
            "iload_channel": dut.iload_ch_combo.currentText(),
            # quiescent 静态电流差分测量的 Vout 外供源通道（旧配置无此键回落 vout_channel）
            "force_channel": dut.force_ch_combo.currentText(),
            # 电压测试方式：n6705c=Vout 通道电压表 / scope=示波器平均值（旧配置无此键回落 n6705c）
            "volt_method": dut.volt_method_combo.currentData() or "n6705c",
            "vout_nominal_mv": dut.vout_nominal_spin.value(),
            # 设计最大带载电流（mA）：测试开始前 Vbat 限流 = max_iload_ma/1000 + 0.1 A
            "max_iload_ma": dut.max_iload_spin.value(),
            # 示波器输出电压通道：控件为 "CH n"，存整数 n 供 core cfg 直接 int 用
            "scope_vout_channel": dut.scope_vout_ch_combo.currentIndex() + 1,
            "item_overrides": {k: dict(v) for k, v in self._overrides.items()},
            # 判定标准（PASS/FAIL Criteria）随模块配置一并保存
            "judge_enabled": self._plan.judge_enabled(),
            "judge_criteria": (
                {k: {"enabled": v.get("enabled", True),
                     "rules": [dict(r) for r in v.get("rules", ())]}
                 for k, v in self._judge.items() if isinstance(v, dict)}
                if self._judge is not None else {}),
        }
        # I2C 配置与 Module Config（测试前模块 I2C 配置）仅 BES 页面持久化；
        # Single 页面无这些控件，配置中不含对应键
        if dut.device_addr_edit is not None:
            config["device_addr"] = dut.device_addr_edit.text().strip()
            config["width_flag"] = dut.width_flag_combo.currentData()
        if self._modcfg is not None:
            config["module_config_enabled"] = self._modcfg.is_enabled()
            config["module_config_yaml"] = self._modcfg.config_text()
        if self._module_type in ("ldo", "single_ldo"):
            config["vin_v"] = dut.vin_bias_spin.value()
        return config

    # ------------------------------------------------------------------ 回填
    def restore(self, cfg: dict) -> None:
        """把一份完整配置回填到所有控件（含通道 / 温度 / 勾选 / 参数覆写）。"""
        dut = self._dut

        def _set_combo(combo, value):
            if value is None:
                return
            idx = combo.findText(str(value))
            if idx >= 0:
                combo.setCurrentIndex(idx)

        if "chip_name" in cfg or "chip_version" in cfg:
            chip_name, chip_version = normalize_chip_identity(
                str(cfg.get("chip_name", dut.chip_name_edit.text())),
                str(cfg.get("chip_version", "")))
            dut.chip_name_edit.setText(chip_name)
            dut.chip_version_edit.setText(chip_version)
        if "module_name" in cfg:
            dut.module_name_edit.setText(str(cfg["module_name"]))
        if "test_condition" in cfg:
            dut.test_condition_edit.setText(str(cfg["test_condition"]))
        if "operator" in cfg:
            dut.operator_edit.setText(str(cfg["operator"]))
        # Vbat 通道：新配置读 vbat_channel；旧配置无此键回落 vin_channel（旧语义即 Vbat）
        _set_combo(dut.vbat_ch_combo, cfg.get("vbat_channel", cfg.get("vin_channel")))
        # Vin 通道：仅新格式（含 vbat_channel 键）回填；旧配置的 vin_channel 是
        # Vbat 语义，不能误填到新 Vin 通道（保持控件默认值）
        if "vbat_channel" in cfg:
            _set_combo(dut.vin_ch_combo, cfg.get("vin_channel"))
        _set_combo(dut.vout_ch_combo, cfg.get("vout_channel"))
        _set_combo(dut.iload_ch_combo, cfg.get("iload_channel"))
        _set_combo(dut.force_ch_combo,
                   cfg.get("force_channel", cfg.get("vout_channel")))
        if "volt_method" in cfg:
            _idx = dut.volt_method_combo.findData(str(cfg["volt_method"]))
            if _idx >= 0:
                dut.volt_method_combo.setCurrentIndex(_idx)
        if "scope_vout_channel" in cfg:
            _idx = int(cfg["scope_vout_channel"]) - 1
            if 0 <= _idx < dut.scope_vout_ch_combo.count():
                dut.scope_vout_ch_combo.setCurrentIndex(_idx)
        if self._module_type in ("ldo", "single_ldo") and "vin_v" in cfg:
            dut.vin_bias_spin.setValue(float(cfg["vin_v"]))
        if "vout_nominal_mv" in cfg:
            dut.vout_nominal_spin.setValue(int(cfg["vout_nominal_mv"]))
        if "max_iload_ma" in cfg:
            dut.max_iload_spin.setValue(int(cfg["max_iload_ma"]))
        if "device_addr" in cfg and dut.device_addr_edit is not None:
            dut.device_addr_edit.setText(str(cfg["device_addr"]))
        if "width_flag" in cfg and dut.width_flag_combo is not None:
            idx = dut.width_flag_combo.findData(int(cfg["width_flag"]))
            if idx >= 0:
                dut.width_flag_combo.setCurrentIndex(idx)

        if "temp_test_enabled" in cfg:
            dut.temp_test_check.setChecked(bool(cfg["temp_test_enabled"]))
        if "temperature" in cfg:
            dut.temperature_edit.setText(str(cfg["temperature"]))
        if "temp_soak_s" in cfg:
            dut.temp_soak_spin.setValue(int(cfg["temp_soak_s"]))
        if "temp_tolerance_c" in cfg:
            dut.temp_tolerance_spin.setValue(int(cfg["temp_tolerance_c"]))
        if "temp_wait_s" in cfg:
            dut.temp_wait_spin.setValue(int(cfg["temp_wait_s"]))

        # 测试项勾选
        selected = cfg.get("selected_items")
        if isinstance(selected, list):
            self._plan.set_checked_keys(set(selected))

        # 参数覆写
        overrides = cfg.get("item_overrides")
        if isinstance(overrides, dict):
            self._overrides.clear()
            self._overrides.update(
                {k: dict(v) for k, v in overrides.items()
                 if k in self._registry and isinstance(v, dict)})
            # LDO 固定偏置已收敛到 DUT 配置，清除旧配置中的项级 VIN 覆盖
            if self._module_type in ("ldo", "single_ldo"):
                prefix = "single_ldo" if self._module_type == "single_ldo" else "ldo"
                for key in (f"{prefix}_ripple", f"{prefix}_load_reg",
                            f"{prefix}_current_limit", f"{prefix}_quiescent",
                            f"{prefix}_output_noise"):
                    values = self._overrides.get(key)
                    if values is None:
                        continue
                    values.pop("vin_v", None)
                    if not values:
                        self._overrides.pop(key)
            for key in self._registry:
                self._plan.set_item_customized(key, key in self._overrides)

        # Module Config（测试前模块 I2C 配置）
        if self._modcfg is not None:
            if "module_config_enabled" in cfg:
                self._modcfg.set_enabled(bool(cfg["module_config_enabled"]))
            if "module_config_yaml" in cfg:
                self._modcfg.set_config_text(str(cfg["module_config_yaml"]))

        # 判定标准（PASS/FAIL Criteria）
        if "judge_enabled" in cfg:
            self._plan.set_judge_enabled(bool(cfg["judge_enabled"]))
        criteria = cfg.get("judge_criteria")
        if self._judge is not None and isinstance(criteria, dict):
            self._judge.clear()
            self._judge.update(
                {k: {"enabled": v.get("enabled", True),
                     "rules": [dict(r) for r in v.get("rules", ())
                               if isinstance(r, dict)]}
                 for k, v in criteria.items()
                 if k in self._registry and isinstance(v, dict)})

    # ------------------------------------------------------------------ 文件
    def configs_root(self) -> str:
        """配置文件根目录：user_data/module_test_configs/<module_type>。"""
        return get_user_data_dir("module_test_configs", self._module_type)

    @staticmethod
    def safe_name(text: str, fallback: str) -> str:
        """把用户输入清洗成合法文件/目录名。"""
        cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (text or "").strip()).strip(" .")
        return cleaned or fallback

    def write_file(self, path: str, cfg: dict) -> bool:
        payload = {
            "schema_version": _CONFIG_SCHEMA_VERSION,
            "module_type": self._module_type,
            "config": cfg,
        }
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            return True
        except OSError:
            _logger.error("写入配置文件失败：%s", path, exc_info=True)
            return False

    def read_file(self, path: str) -> dict | None:
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError):
            _logger.error("读取配置文件失败：%s", path, exc_info=True)
            return None
        if not isinstance(payload, dict):
            return None
        cfg = payload.get("config")
        return cfg if isinstance(cfg, dict) else None

    def prompt_save_path(self, parent) -> tuple[str, str] | None:
        """弹出另存对话框，返回目标路径与确认后的芯片版本。"""
        cfg = self.collect()
        chip_name, chip_version = normalize_chip_identity(
            cfg.get("chip_name", ""), cfg.get("chip_version", ""))
        chip = self.safe_name(chip_name, "未分类芯片")
        default_name = self.safe_name(
            cfg.get("module_name", "") or self._module_type, self._module_type)

        dlg = _SaveConfigDialog(parent, chip_name or "未分类芯片",
                                chip_version, default_name)
        if dlg.exec() != QDialog.Accepted:
            return None
        name = self.safe_name(dlg.name_edit.text(), default_name)
        _, chip_version = normalize_chip_identity(
            chip_name, dlg.version_edit.text())
        version = self.safe_name(chip_version, "")

        target_dir = os.path.join(self.configs_root(), chip)
        if version:
            target_dir = os.path.join(target_dir, version)
        path = os.path.join(target_dir, f"{name}.json")
        if os.path.exists(path):
            # 覆盖确认同样用实例化 QMessageBox + apply_qss，保持暗色一致
            confirm = QMessageBox(
                QMessageBox.Question, "覆盖确认",
                f"配置「{name}」已存在，是否覆盖？",
                QMessageBox.Yes | QMessageBox.No, parent)
            apply_qss(confirm, "dialog")
            if confirm.exec() != QMessageBox.Yes:
                return None
        return path, version
