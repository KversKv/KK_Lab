# Datalog 波形分段：从 6 段到 31 段

2026-12-17 · 样本 `Temp_Docs/test.csv` · 通道 `A-I1` · 97,656 点 · 0～1.999974 s · 平均采样间隔 20.48 µs

**判断分段是否有效，先看关键边界、平台均值和短脉冲间隙，再看总段数。** 这份样本的 31 段是默认配置下的实测结果，不是算法目标。换一条波形，不应沿用样本的时间、电流或段数作为阈值。

## 1. 为什么最初只看到 6 段

原算法先用 LTTB 把 97,656 点压到 3,000 点，再用相邻点绝对差的中位数估计全局噪声。LTTB 优先保留峰谷，尤其在最后约 1 秒的密集脉冲区，选出的点经常在基线和脉冲峰值之间跳变。

| 指标 | 原始采样 | LTTB 后 |
|---|---:|---:|
| 全程相邻点绝对差中位数 | 3.231 µA | 471.219 µA |
| 955 ms 后相邻点绝对差中位数 | 2.04 µA | 520 µA |

原 PELT 的惩罚为 `pen × σ² × ln(N)`，其中 `σ ≈ 1.4826 × median(abs(diff)) / √2`。降采样后估计的 σ 放大约 146 倍，结果是启动前四个微安级平台被合并，347.238～954.634 ms 也被压成一个均值为 1.376 mA 的长段，掩盖了峰值 4.072 mA 的突增。

| 实验 | 段数 | 判断依据 |
|---|---:|---|
| 原算法，`pen=6` | 6 | 漏掉微安台阶和工作平台切换 |
| 原算法，`pen=0.12 / 0.10` | 20 / 22 | 仍漏掉 316、331、333 ms 附近的台阶，不能靠降低全局惩罚解决 |
| 人工标注 | 26 | 用于对照波形行为，部分爬升和过渡边界有主观性 |
| 原始窗口统计、局部 PELT | 27 | 恢复微安台阶和孤立尖峰，但连续三个脉冲仍算作一个高段 |
| 再增加短脉冲组细分 | 31 | 一个高段拆成高、低、高、低、高，净增 4 段 |

## 2. 实际调用路径与参数

[Extraction Preview](../../../ui/pages/power_analyzer/datalog/view_import_export.py) 调用 [build_waveform_digest](../../../ui/pages/power_analyzer/datalog/view_recording.py)，从 `AISettings` 读取 `waveform_event_algo` 和该算法的参数，经 [waveform_provider.py](../providers/waveform_provider.py) 的 `build_digest → detect_event_ranges → detect_event_result` 进入 [PeltAlgorithm.run](./pelt.py)。预览绘制的是原始区间的均值，瞬态峰值要看 `peak`。

Waveform Summary、AI 波形摘要和预览共享事件算法。**Stage Resample 导出**走 [datalog_resample.py](../../n6705c/datalog_resample.py) 的 `resample_stages`，修改其 `beta` 或 `abs_tol` 不会改变预览。直接调用 `detect_change_points` 也不能复现完整预览。

默认参数：`lttb_threshold=3000`、`max_n=4000`、`pen=6.0`、`min_size=3`、`auto_scale=True`、`max_report=40`。输入时间用 s，原始电流用 A；本文用 ms、mA、µA 展示。算法内部不按通道硬编码单位。

## 3. 当前实现的关键取舍

1. **区分长波形和小窗。** NumPy 可用、开启自动缩放且 LTTB 实际减少了点数时，走 `_adaptive_cuts`。否则走常规 PELT。裁剪后重新运行可能改变检测窗口和分段结果。`max_n` 约束检测点数；若降采样后仍超限，可能只返回基线段。
2. **用原始点判平台。** 设原始点数为 `n`、降采样点数为 `m`，基本窗宽为 `max(min_size, 16, ceil(2n/m))`，本例为 66 点。利用原始点的和及平方和比较相邻窗口的均值差，以局部标准误和相对下限约束灵敏度。短窗寻找方向相反的强边缘，再逐级扩大窗口识别持续变化。
3. **孤立尖峰单独定位。** LTTB 提供候选极值，在原始采样局部运行 PELT，并向两侧检查峰沿。首个尖峰的 4.49 mA 上升沿若误归前段，会把约 17 µA 的平台均值抬到 37.7 µA。
4. **短脉冲组保留低谷。** `_split_pulse_bursts` 只复核两侧有基线、长度在 `3 × min_size` 到 `4 × 基本窗宽` 之间的候选段。以两侧中位数为基线，按段内偏移归一化，正负脉冲共用 0.5 交叉门限。检查振幅、完整边缘对、最短连续点数和各段中位数。剩余段数预算不足时保留整组，避免只拆一半。
5. **按原始索引统计。** 变点 `k` 属于后段，前段结束于 `k-1`。各段 `i0`、`i1` 都是闭区间端点。检查相邻索引连续、首末点覆盖、总点数守恒。报告限段时保留尾部数据；摘要不再把 PELT 结果二次截断到 30 段。

## 4. 回归时先看这些位置

| 时间位置 | 默认配置下应观察到的行为 |
|---|---|
| 0～337.777 ms | 四段均值约 2.65、8.01、12.45、17.16 µA；边界约 315.986、331.182、333.332 ms |
| 337.777、340.951 ms 附近 | 两个独立尖峰，峰值约 21.604、16.094 mA |
| 344～346.5 ms | 低、高、低、高、低、高、低，详见下表 |
| 349.532～349.860 ms | 短时抬升至约 1.437 mA，之后约 810 µA |
| 866.714、909.578 ms 附近 | 平台约 1.374 → 1.334 → 1.454 mA |
| 925～947 ms | 分出突增、回落、下探和恢复，保留 4.072 mA 峰值 |
| 954.307 ms～末点 | 密集窄脉冲维持一个工作段；均值约 59.40 µA，中位数约 30 µA |

### 三脉冲验收样例

CSV 时间是 **0.344～0.3465 s，即 344～346.5 ms**。两个低谷各只有 8 点，容易被 66 点窗口平滑掉。下表为完整 Stage 的首末采样时刻，首尾低段延伸到观察窗外。

| Stage | 电平 | 首点～末点 (ms) | 均值 (mA) |
|---:|---|---|---:|
| 8 | 低 | 341.012～344.945 | 0.420 |
| 9 | 高 | 344.965～345.272 | 5.056 |
| 10 | 低 | 345.293～345.436 | 0.769 |
| 11 | 高 | 345.457～345.764 | 5.344 |
| 12 | 低 | 345.784～345.928 | 0.886 |
| 13 | 高 | 345.948～346.255 | 5.876 |
| 14 | 低 | 346.276～348.160 | 0.598 |

中间五段点数应为 `16 / 8 / 16 / 8 / 16`。首末点时间差只跨越 `点数 - 1` 个采样间隔，不能直接当作整段占用的时长。

## 5. 复现与验证

在项目根目录运行以下 PowerShell 命令。合成回归覆盖微安台阶、正负脉冲组、单位缩放、报告上限和尾部覆盖；页面测试检查预览交互。真实样本另行核对，不能用页面测试替代。

```powershell
.\.venv\Scripts\Activate.ps1
$env:QT_QPA_PLATFORM = 'offscreen'
python -m pytest -q tests/core/ai/test_waveform_context_clip.py tests/test_n6705c_suite_smoke.py
```

本次上述 25 项通过。若本地保留对应样本，可用默认 PELT 参数独立复现预览统计：

```powershell
@'
import numpy as np
from core.ai.providers.waveform_provider import build_digest

t, y = np.loadtxt('Temp_Docs/test.csv', delimiter=',', skiprows=1).T
data = {'A-I1': {'time': t.tolist(), 'values': y.tolist()}}
stat = build_digest(data, event_aware=True, algo='pelt').stats[0]
stages = stat.segments
assert len(stages) == 31 and stat.unit == 'mA'
assert sum(s['point_count'] for s in stages) == len(t) == 97656
assert [s['point_count'] for s in stages[8:13]] == [16, 8, 16, 8, 16]
np.testing.assert_allclose([s['mean'] for s in stages[:4]], [0.00265, 0.00801, 0.01245, 0.01716], atol=0.0001)
'@ | python -
```

`Temp_Docs/` 为本地忽略目录。`test_stage_review.csv` 是人工标注，`test_stage_optimized.csv` 是最终实测明细，`test_pulse_burst.png` 是局部对照图。样本被替换后，应重新核对波形特征，不能沿用上述精确断言。
