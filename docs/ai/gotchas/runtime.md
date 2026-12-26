# 03 坑点 · 运行时 / 环境（§N 索引见 [03_GOTCHAS.md](../03_GOTCHAS.md)）

> 📌 何时读我：改 `main.py` / `log_config` / `debug_config`、独立运行入口、IDE 写盘异常时。
> §N 编号全局稳定、**永不重排**；跨文件引用一律写 `03§N`。
> 本文件是 [03_GOTCHAS.md](../03_GOTCHAS.md) 索引登记的分域正文，坑点唯一事实源。

---

## 3. Qt `QPainter::end` 警告刷屏

Fusion + 自绘图表组合，偶尔刷 `QPainter::end` 警告。已通过 `custom_message_handler` 过滤（[main.py:L72-L75](../../../main.py#L72-L75)），请保留。

## 9. DEBUG_MOCK 切换

- `debug_config.DEBUG_MOCK` 是**模块级常量**，代码里多处 `from debug_config import DEBUG_MOCK` 按值 import。
- 改值后**必须重启**应用；运行时热切换不生效。
- 新增仪器务必同步加 Mock 类，否则 Mock 模式下会崩。

## 17. 日志级别切错

生产运行建议 `INFO`，长测试切 `WARNING`，排查问题切 `DEBUG`。
**不要提交** `DEBUG` 级别进默认配置，刷屏会打爆日志。

## 18. 不要删除 `faulthandler.enable()`

[main.py:L18](../../../main.py#L18) 用于抓 C 扩展段错误（pyvisa / Qt plugin），崩溃时可见原生堆栈。

## 22. UI 模组文件的"直接运行"入口（`ModuleNotFoundError: No module named 'ui'`）

**现象**：`ui/modules/*_module_frame.py` 顶部 `#python -m ui.modules.xxx` 只说明了"按模块运行"方式。当用户直接：

```powershell
python ui\modules\keysight_53230a_module_frame.py
```

启动，Python 把 `sys.path[0]` 设为脚本所在目录 `ui/modules/`，导致顶层包 `resource_path` / `ui.*` / `instruments.*` / `debug_config` 全部无法解析：

```
ModuleNotFoundError: No module named 'ui'
```

**根因**：`python -m <pkg>` 会把 **CWD** 注入 `sys.path[0]`；而 `python <path>.py` 只会注入 **脚本所在目录**，不是项目根。

**规则**：凡 `ui/modules/*_module_frame.py` 带 `if __name__ == "__main__":` Demo 块、且顶部直接 `from ui.xxx import ...` 的文件，必须在 **最顶部、任何 `from ui.*` / `from instruments.*` 之前** 注入项目根：

```python
#python -m ui.modules.xxx_module_frame
import os
import sys

if __name__ == "__main__" and __package__ in (None, ""):
    _PROJECT_ROOT = os.path.abspath(
        os.path.join(os.path.dirname(__file__), os.pardir, os.pardir)
    )
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)

from resource_path import get_resource_base
# ... 其余顶层 import 照常
```

**要点**：
- 用 `__name__ == "__main__" and __package__ in (None, "")` 双守卫，仅"脚本模式"触发，不污染正常 `import` 路径。
- 用 `sys.path.insert(0, ...)` 抢占优先级，避免同名 `ui` 包冲突。
- 用 `_PROJECT_ROOT not in sys.path` 保证幂等，防止反复运行时堆积路径条目。

**参考实现**：[keysight_53230a_module_frame.py:1-13](../../../ui/modules/keysight_53230a_module_frame.py#L1-L13)

**新增 UI 模组自检**：同时支持两种启动方式——`python -m ui.modules.xxx` 与 `python ui\modules\xxx.py`，均应能弹出 Demo 窗口。

## 40. IDE 文件工具写 `resources/icons/` 偶发不落盘（报成功但磁盘未变）

**现象**：Write/SearchReplace 改写 `resources/icons/*.svg` 返回成功且 Read 回显新内容，但磁盘文件长度/mtime 未变（Grep、Qt 渲染均为旧内容），疑似环境（DLP/EDR）拦截。

**对策**：改写 `resources/` 下文件后以 OS 层为准校验（`Get-Item Length/LastWriteTime` 或离屏渲染确认）；未生效时改用 PowerShell `[System.IO.File]::WriteAllText(...)` 落盘并复核。

