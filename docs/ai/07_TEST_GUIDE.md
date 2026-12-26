# 07 - 测试流程参考

> 📌 何时读我：需要查 core 测试流程的三件套关系、线程模型、停止语义、落盘与芯片配置读取时。
> ⚠️ 操作流程与骨架已抽到 skill `.agents/skills/add-ui-page/SKILL.md`（含 core 测试流程骨架）；本文件只保留参考信息，避免双份漂移。

---

## 1. 测试功能 = UI + Core + 仪器三件套

```
┌────────────────┐        ┌─────────────────┐        ┌─────────────────┐
│ ui/pages/xxx/  │  ───▶  │ core/<feature>/ │  ───▶  │ instruments/... │
│ 参数 / 展示     │        │ 流程编排 / 线程  │        │ 仪器驱动         │
└────────────────┘  ◀───  └─────────────────┘  ◀───  └─────────────────┘
        Signal/Slot             Signal/Slot
```

## 2. 线程模型 & 停止

- **禁止**继承 `QThread` 再 override `run`；统一 `QObject + moveToThread`。
- 停止走 `_abort` 软停，下一轮循环检测；长阻塞等待拆 50ms 片轮询停止标志。
- **每条退出路径**都要 `emit finished(...)`（含异常 / 提前停止），防 UI 死等。
- `finally` 中 `thread.quit(); thread.wait()`；Worker 回收延后（`QTimer.singleShot(>=50ms)`，03§26）。
- 强制停止场景（仪器长阻塞）需驱动层支持超时。

## 3. 数据与落盘

- 参数 / 单次结果用 `dataclass`；跨线程传递用 Signal（`Signal(object)`）。
- 结果写 `Results/`，文件名带时间戳 + 芯片型号；CSV / XLSX / PDT / PDF **禁入 git 追踪路径**（红线 #13）。
- 测量失败**不得补 0.0** 参与判定；缺通道 / NaN / Inf 不得误判 PASS。

## 4. 芯片配置

测试需要芯片参数（寄存器地址、默认电压）时走 `chips/bes_chip_configs/`：

```python
from chips.bes_chip_configs.main_chips.bes1307p import BES1307P_Config

cfg = BES1307P_Config()
vbat_default = cfg.pmu.vbat_default
```

## 5. 反模式（禁止）

- ❌ `time.sleep(...)` 塞在主线程 / `while not done:` 忙等
- ❌ 子线程直接 `self.ui_widget.setText(...)`
- ❌ 读写同一仪器从两个线程不加锁
- ❌ 忘记在 `finally` 里 `thread.quit(); wait()`
- ❌ 失败路径不 `emit finished(False, ...)`
