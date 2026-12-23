import importlib

MODULE_VERSION = "0.0.0"

_LAZY_EXPORTS = {
    "ExecutionLogsFrame": ("ui.modules.execution_logs_module_frame", "ExecutionLogsFrame"),
    "N6705CConnectionMixin": ("ui.modules.n6705c_module_frame", "N6705CConnectionMixin"),
    "OscilloscopeConnectionMixin": ("ui.modules.oscilloscope_module_frame", "OscilloscopeConnectionMixin"),
    "ChamberConnectionMixin": ("ui.modules.chamber_module_frame", "ChamberConnectionMixin"),
    "SerialComMixin": ("ui.modules.serialCom_module.serialCom_module_frame", "SerialComMixin"),
    "McuIoConnectionMixin": ("ui.modules.mcu_io_module_frame", "McuIoConnectionMixin"),
    "I2cMixin": ("ui.modules.IIC_Module.i2c_mixin", "I2cMixin"),
}

__all__ = list(_LAZY_EXPORTS.keys())


def __getattr__(name: str):
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    value = getattr(importlib.import_module(mod_name), attr_name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(list(globals().keys()) + __all__)
