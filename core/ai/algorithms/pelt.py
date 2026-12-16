"""多尺度平台检测与局部 PELT 瞬态分段。

C10：PELT 均值变点检测，把信号切成均质段（专抓 RX/电平/DVFS 平台）。
C11：classify_segment 按 宽度 + 峰均比 + 均值层级 给段贴标签。
C3：segment_features 对每段算 均值/峰值/峰均比/宽度/上升/积分电荷/能量并贴标签。

自研均值代价（SSE）实现，零依赖；复杂度近 O(n)（剪枝后），最坏 O(n^2)，
为保护性能仅对 max_n 内小窗启用（drill-down 子窗）。需 numpy。禁 import Qt。
"""
from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass

from core.ai.algorithms.base import (
    Event,
    EventResult,
    Segment,
    Signal,
    WaveformAlgorithm,
    statistics,
    trapezoid,
)
from core.ai.algorithms.downsample import lttb_downsample
from core.ai.algorithms.registry import register

try:
    import numpy as np

    _HAS_NUMPY = True
except ImportError:  # pragma: no cover
    np = None  # type: ignore[assignment]
    _HAS_NUMPY = False


@dataclass
class PeltParams:
    """LTTB + PELT 参数，默认值与原 Waveform Summary 一致。"""

    lttb_threshold: int = 3000
    pen: float = 6.0
    min_size: int = 3
    max_n: int = 4000
    auto_scale: bool = True
    factor: float = 1.0
    max_report: int = 40


def detect_change_points(
    values: list[float],
    *,
    pen: float = 6.0,
    min_size: int = 3,
    max_n: int = 4000,
    auto_scale: bool = True,
) -> list[int]:
    """返回变点索引列表（不含 0 与 N）。保留原 detect_segments_pelt 行为。

    auto_scale=True：按 BIC 把惩罚缩放为 pen · sigma² · log(n)，sigma² 取相邻差分
    的鲁棒噪声估计（MAD），使 pen 对量纲（A vs mA）鲁棒。
    """
    n = len(values)
    if not _HAS_NUMPY or n < 2 * min_size or n > max_n:
        return []
    v = np.asarray(values, dtype=float)
    if auto_scale:
        diffs = np.abs(np.diff(v))
        noise_mad = float(np.median(diffs)) if diffs.size else 0.0
        sigma = noise_mad * 1.4826 / math.sqrt(2.0)
        sigma2 = max(sigma * sigma, 1e-12)
        pen = pen * sigma2 * math.log(max(n, 2))
    cs = np.concatenate(([0.0], np.cumsum(v)))
    cs2 = np.concatenate(([0.0], np.cumsum(v * v)))

    def _cost(a: int, b: int) -> float:
        m = b - a
        if m <= 0:
            return 0.0
        s = cs[b] - cs[a]
        s2 = cs2[b] - cs2[a]
        return float(s2 - s * s / m)

    F = np.full(n + 1, np.inf)
    F[0] = -pen
    cp: list[list[int]] = [[] for _ in range(n + 1)]
    R = [0]
    for tau in range(min_size, n + 1):
        best = math.inf
        arg = 0
        for s in R:
            if tau - s < min_size:
                continue
            c = F[s] + _cost(s, tau) + pen
            if c < best:
                best, arg = c, s
        F[tau] = best
        cp[tau] = cp[arg] + [arg]
        R = [s for s in R if F[s] + _cost(s, tau) <= F[tau]] + [tau]
    return [c for c in cp[n] if c > 0]


def classify_segment(
    mean: float, peak: float, width_s: float, baseline: float, std: float
) -> str:
    """按 宽度 + 峰均比 + 均值层级 给段贴标签（保留原行为）。

    返回 spike（尖峰）/ plateau（平台）/ valley（低谷）/ ramp（缓变）。
    """
    pk_mean = (peak / mean) if mean > 1e-12 else float("inf")
    above = mean - baseline
    band = max(abs(baseline) * 0.2, 1e-9)
    peak_above = peak - baseline
    narrow = width_s <= 1e-3
    if narrow and peak_above >= 4.0 * max(band, 1e-9):
        return "spike"
    if pk_mean >= 1.8 and width_s <= 5e-3:
        return "spike"
    if above < -band:
        return "valley"
    if above > band and pk_mean < 1.5:
        return "plateau"
    if pk_mean >= 1.8:
        return "spike"
    return "ramp"


def segment_features(
    times: list[float],
    values: list[float],
    segments: list[tuple[int, int]],
    *,
    baseline: float | None = None,
    std: float = 0.0,
    max_report: int = 30,
) -> list[Segment]:
    """对每段算特征并贴标签，返回归一化 Segment 列表（不做量纲换算）。

    电荷 = ∫i·dt（梯形积分，A·s/3600 → mAh ×1000 → µAh）。量纲换算在 to_dict(factor)。
    """
    n = len(values)
    if n == 0 or not segments:
        return []
    if baseline is None:
        baseline = (sum(values) / n) if n else 0.0
    dt = abs(times[1] - times[0]) if n >= 2 else 0.0
    out: list[Segment] = []
    for i0, i1 in segments:
        i0 = max(0, i0)
        i1 = min(n - 1, i1)
        if i1 < i0:
            continue
        seg_v = values[i0:i1 + 1]
        m = len(seg_v)
        seg_mean = sum(seg_v) / m
        seg_peak = max(seg_v, key=abs)
        width_s = abs(times[i1] - times[i0])
        rise = seg_v[-1] - seg_v[0]
        charge_raw = trapezoid(values[i0:i1 + 1], dt)
        charge_uah = (charge_raw / 1000.0) / 3.6
        label = classify_segment(seg_mean, abs(seg_peak), width_s, baseline, std)
        pk_mean = (seg_peak / seg_mean) if abs(seg_mean) > 1e-12 else 0.0
        out.append(
            Segment(
                start=times[i0],
                end=times[i1],
                label=label,
                mean=seg_mean,
                peak=seg_peak,
                peak_to_mean=pk_mean,
                width_ms=width_s * 1e3,
                rise=rise,
                charge_uAh=charge_uah,
                point_count=m,
            )
        )
        if len(out) >= max_report:
            break
    return out


def _split_pulse_bursts(y, cuts, width, minimum, limit):
    """在两侧基线相近的短暂抬升或下探中，按原始点恢复完整的脉冲组。"""
    bounds = [0, *sorted(cuts), len(y)]
    refined = set(cuts)
    for prev, left, right, following in zip(bounds, bounds[1:], bounds[2:], bounds[3:]):
        if len(refined) + 2 > limit or not 3 * minimum <= right - left <= 4 * width:
            continue
        pad = min(width // 2, (left - prev) // 2, (following - right) // 2)
        if pad < minimum:
            continue
        start = left - pad
        raw = y[start:right + pad]
        sides = np.concatenate((raw[:pad], raw[-pad:]))
        base = np.median(sides)
        shift = np.median(raw[pad:-pad]) - base
        if not abs(shift) > 4 * np.percentile(np.abs(sides - base), 90):
            continue
        level = (raw - base) / shift
        active = level >= .5
        edges = np.flatnonzero(active[1:] != active[:-1]) + 1
        if active[0] or active[-1] or len(edges) < 4:
            continue
        if np.diff(np.r_[0, edges, len(raw)]).min() < minimum:
            continue
        if any((np.median(run) < .75 if i % 2 else np.median(run) > .25)
               for i, run in enumerate(np.split(level, edges))):
            continue
        if len(refined) + len(edges) - 2 <= limit:
            refined.difference_update((left, right))
            refined.update(int(start + edge) for edge in edges)
    return sorted(refined)


def _adaptive_cuts(times, values, ds_t, ds_v, params: PeltParams) -> list[int]:
    """原始窗口比较均值，LTTB 只定位孤立尖峰，不用其差分估算噪声。"""
    n, count = len(values), len(ds_v)
    minimum = max(1, params.min_size)
    limit = max(0, params.max_report - 1)
    if not limit or count > params.max_n or n < 2 * minimum:
        return []
    y = np.asarray(values, dtype=float)
    width = max(minimum, 16, math.ceil(2 * n / count))
    threshold = math.sqrt(max(params.pen, 0.0) * math.log(count) * 2 / 3)
    cuts: list[int] = []

    # 只在显著高于两侧包络的孤立极值附近精分，避免重复脉冲占满报告。
    peaks = np.asarray(ds_v)
    if count >= 9:
        windows = np.lib.stride_tricks.sliding_window_view(peaks, 9)
        contrast = np.abs(windows[:, 4] - np.median(windows, axis=1))
        sides = windows[:, [0, 1, 2, 6, 7, 8]]
        isolated = np.flatnonzero(contrast > max(3, threshold / 2) * np.ptp(sides, axis=1))
        radius = min(width, 96, (params.max_n - 1) // 2)
        for j in isolated[np.argsort(-contrast[isolated])][:limit]:
            peak = bisect_left(times, ds_t[j + 4])
            if peak < radius or peak + radius >= n or radius < minimum:
                continue
            local = y[peak - radius:peak + radius + 1]
            height = abs(y[peak] - np.median(local))
            flank = np.concatenate((local[:radius // 2], local[-(radius // 2):]))
            if height <= 3 * np.ptp(flank) or min(abs(y[peak] - local[0]), abs(y[peak] - local[-1])) < height / 2:
                continue
            changes = detect_change_points(local.tolist(), pen=params.pen * height**2 / 64,
                                           min_size=minimum, max_n=params.max_n, auto_scale=False)
            if len(changes) < 2 or len(cuts) + 2 > limit:
                continue
            left, right = peak - radius + changes[0], peak - radius + changes[-1]
            while left > peak - radius and abs(y[left - 1] - local[0]) > height * .1:
                left -= 1
            while right < peak + radius and abs(y[right] - local[-1]) > height * .1:
                right += 1
            if (left <= peak < right and minimum <= left and right <= n - minimum
                    and all(k < left - minimum or k > right + minimum for k in cuts)):
                cuts.extend((left, right))

    # 限制长记录的候选网格；前缀和仍包含每一个原始采样。
    stride = max(1, width // 64)
    grid = np.arange(0, n, stride)
    sums = np.r_[0., np.add.reduceat(y, grid).cumsum()]
    squares = np.r_[0., np.add.reduceat(y * y, grid).cumsum()]
    platform = math.ceil(width / stride)
    w = max(math.ceil(minimum / stride), platform // 4) if platform >= 64 else platform
    end = n // stride
    while 2 * w <= end and len(cuts) < limit:
        size = w * stride
        mean = (sums[w:end + 1] - sums[:end + 1 - w]) / size
        var = np.maximum(0., (squares[w:end + 1] - squares[:end + 1 - w]) / size - mean**2)
        error = np.sqrt((var[w:] + var[:-w]) / size)
        floor = .002 * (np.abs(mean[w:]) + np.abs(mean[:-w]))
        score = np.abs(mean[w:] - mean[:-w]) / np.maximum(np.maximum(error, floor), 1e-15)

        def suppress(index):
            score[max(0, index // stride - 2 * w + 1):math.ceil(index / stride)] = 0

        for k in cuts:
            suppress(k)
        if w < platform:
            # 短窗只接收相邻且方向相反的强边缘，避免把平台纹波当作阶跃。
            delta = mean[w:] - mean[:-w]
            strong = np.flatnonzero(score > 1.75 * threshold)
            for i in strong[np.argsort(-score[strong])][:limit]:
                if len(cuts) + 2 > limit or not score[i]:
                    continue
                neighbors = np.arange(max(0, i - 2 * w), min(len(score), i + 2 * w + 1))
                opposite = neighbors[(np.abs(neighbors - i) >= w) & (delta[neighbors] * delta[i] < 0)]
                if not opposite.size:
                    continue
                j = opposite[score[opposite].argmax()]
                if score[j] > 1.75 * threshold:
                    for edge in sorted((i, j)):
                        cut = int((edge + w) * stride)
                        cuts.append(cut)
                        suppress(cut)
            w = platform
            continue
        while len(cuts) < limit:
            i = int(score.argmax())
            if score[i] <= threshold or not math.isfinite(score[i]):
                break
            cut = (i + w) * stride
            cuts.append(cut)
            suppress(cut)
        w *= 2
    return _split_pulse_bursts(y, cuts, width, minimum, limit)


@register
class PeltAlgorithm(WaveformAlgorithm):
    name = "pelt"
    kind = "event"
    params_cls = PeltParams

    def run(self, signal: Signal, params: PeltParams | None = None) -> EventResult:
        params = params or PeltParams()
        times = list(signal.times)
        values = list(signal.values)
        if not values:
            return EventResult(events=[], info={"algorithm": self.name})

        if len(values) > params.lttb_threshold:
            ds_t, ds_v = lttb_downsample(times, values, params.lttb_threshold)
        else:
            ds_t, ds_v = times, values
        _, _, avg, std = statistics(values)
        if _HAS_NUMPY and params.auto_scale and len(values) > len(ds_v):
            cps = _adaptive_cuts(times, values, ds_t, ds_v, params)
        else:
            changes = detect_change_points(
                ds_v,
                pen=params.pen,
                min_size=params.min_size,
                max_n=params.max_n,
                auto_scale=params.auto_scale,
            )
            indices = {bisect_left(times, ds_t[c]) for c in changes}
            cps = sorted(i for i in indices if 0 < i < len(values))[:max(0, params.max_report - 1)]

        if not cps:
            event = Event(
                start=times[0],
                end=times[-1],
                type="level",
                trigger=self.name,
                avg=avg,
                peak=max(values, key=abs),
                minimum=min(values),
                duration_ms=abs(times[-1] - times[0]) * 1e3,
                i0=0,
                i1=len(values) - 1,
                extra={"label": "baseline", "baseline": True},
            )
            return EventResult(
                events=[event],
                info={
                    "algorithm": self.name,
                    "change_points": 0,
                    "segments": 1,
                    "downsampled_points": len(ds_v),
                },
            )

        bounds = [0] + cps + [len(values)]
        ranges = [(a, b - 1) for a, b in zip(bounds, bounds[1:])]
        segments = segment_features(
            times, values, ranges, baseline=avg, std=std,
            max_report=params.max_report,
        )
        events: list[Event] = []
        for (i0, i1), seg in zip(ranges, segments):
            label = seg.label
            events.append(
                Event(
                    start=seg.start,
                    end=seg.end,
                    type=(
                        "spike" if label == "spike"
                        else "dip" if label == "valley"
                        else "level"
                    ),
                    trigger=self.name,
                    avg=seg.mean,
                    peak=seg.peak,
                    minimum=min(values[i0:i1 + 1]),
                    duration_ms=seg.width_ms,
                    i0=i0,
                    i1=i1,
                    extra={"label": label, "baseline": False},
                )
            )

        if events:
            means = [event.avg for event in events]
            lo, hi = min(means), max(means)
            band = max((hi - lo) * 0.08, abs(avg) * 0.02, 1e-12)
            for event in events:
                if event.avg <= lo + band:
                    event.type = "level"
                    event.extra["label"] = "baseline"
                    event.extra["baseline"] = True
        return EventResult(
            events=events,
            info={
                "algorithm": self.name,
                "change_points": len(cps),
                "segments": len(events),
                "downsampled_points": len(ds_v),
            },
        )
