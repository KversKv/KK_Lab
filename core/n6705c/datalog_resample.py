# -*- coding: utf-8 -*-
"""Datalog 按阶段重采样（算法规格见 docs/plans/datalog_algorithm.md）。

把高采样率原始波形压缩为「阶段边界时间 + 阶段均值」序列：
向量化 PELT 均值变点检测 → 短段吸收 → 相邻合并 → 可选尖峰前拉。
纯 numpy 实现，无 Qt / ruptures / pandas 依赖，单位无关（调用方传 SI：A/V/W）。

参数调整接口：ResampleConfig 全字段可经 resample_stages(..., **overrides) 覆盖，
UI 侧持久化于 datalog_settings.json 的 stage_resample 键。
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, fields, replace

import numpy as np

from log_config import get_logger

logger = get_logger(__name__)

_trapezoid = getattr(np, "trapezoid", None) or np.trapz

_TIME_MODES = ("next_start", "midpoint", "last")


@dataclass
class ResampleConfig:
    """阶段重采样参数（默认值与算法规格文档一致）。"""

    # —— 变点检测 ——
    min_size: int = 3          # 一个阶段的最少点数
    beta: float = 10.0         # PELT 惩罚系数（penalty = beta·σ²·ln N）
    jump: int = 1              # PELT 候选点步长，越大越快但边界越粗
    # —— 后处理 ——
    L_short: int = 3           # 长度 ≤ L_short 的段视为过渡段，并入邻段
    abs_tol: float = 3.0       # 相邻段均值差绝对容差（与输入同单位）
    rel_tol: float = 0.08      # 相对容差，用于大电流段
    pull_pre_spike: bool = False  # 尖峰前一点并入尖峰阶段
    pull_max_len: int = 5      # 只对长度 ≤ 该值的尖峰段执行前拉
    spike_ratio: float = 2.0   # 尖峰判定：段均值 > ratio × |前段均值|
    # —— 输出 ——
    time_mode: str = "next_start"  # next_start | midpoint | last
    step_format: bool = False      # True: 每段输出起止两点（真阶梯）
    round_t: int = 6
    round_y: int = 4
    stage_log: list[float] | None = None  # 外部阶段切换时刻(s)，提供时优先使用


def config_from_dict(params: dict) -> ResampleConfig:
    """从持久化 dict 构建配置，忽略未知键（防旧版本残留字段）。"""
    known = {f.name for f in fields(ResampleConfig)}
    return ResampleConfig(**{k: v for k, v in params.items() if k in known})


def noise_sigma(y: np.ndarray) -> float:
    """鲁棒噪声估计：1.4826 · MAD(diff(y)) / √2。"""
    d = np.diff(y)
    if d.size == 0:
        return 0.0
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / math.sqrt(2.0))


def _detect_change_points(y: np.ndarray, sigma: float, cfg: ResampleConfig) -> list[int]:
    """向量化 PELT（L2 均值代价），返回变点索引（不含 0 与 N）。

    penalty = beta·σ²·ln N；候选评估与剪枝按 numpy 向量批量计算，
    jump>1 时只在网格点上评估（边界误差 ±jump，速度近似线性提升）。
    """
    n = len(y)
    if n < 2 * cfg.min_size:
        return []
    sigma2 = max(sigma * sigma, 1e-12)
    pen = cfg.beta * sigma2 * math.log(max(n, 2))
    cs = np.concatenate(([0.0], np.cumsum(y)))
    cs2 = np.concatenate(([0.0], np.cumsum(y * y)))

    F = np.full(n + 1, np.inf)
    F[0] = -pen
    prev = np.zeros(n + 1, dtype=np.int64)
    R = np.array([0], dtype=np.int64)

    jump = max(1, int(cfg.jump))
    taus = list(range(cfg.min_size, n + 1, jump))
    if taus[-1] != n:
        taus.append(n)
    for tau in taus:
        m = tau - R
        cost = (cs2[tau] - cs2[R]) - (cs[tau] - cs[R]) ** 2 / np.maximum(m, 1)
        cand = F[R] + cost + pen
        cand[m < cfg.min_size] = np.inf
        k = int(np.argmin(cand))
        F[tau] = cand[k]
        prev[tau] = R[k]
        keep = (F[R] + cost) <= F[tau]
        R = np.append(R[keep], tau)

    cps: list[int] = []
    i = n
    while prev[i] > 0:
        i = int(prev[i])
        cps.append(i)
    cps.reverse()
    return cps


def _segments_from_log(t: np.ndarray, times: list[float]) -> list[list[int]]:
    """按外部阶段日志时刻 searchsorted 切分（优先级最高）。"""
    cut = np.searchsorted(t, np.asarray(times, dtype=float))
    edges = [0] + [int(i) for i in cut if 0 < i < len(t)] + [len(t)]
    edges = sorted(set(edges))
    return [[s, e] for s, e in zip(edges[:-1], edges[1:]) if e > s]


def _seg_mean(y: np.ndarray, sg: list[int]) -> float:
    return float(y[sg[0]:sg[1]].mean())


def _absorb_short(y: np.ndarray, segs: list[list[int]], L: int) -> list[list[int]]:
    """长度 ≤ L 的过渡段并入均值更接近的邻段，迭代至无变化。"""
    changed = True
    while changed and len(segs) > 1:
        changed = False
        for k, sg in enumerate(segs):
            if sg[1] - sg[0] > L:
                continue
            m = _seg_mean(y, sg)
            dp = abs(m - _seg_mean(y, segs[k - 1])) if k > 0 else math.inf
            dn = abs(m - _seg_mean(y, segs[k + 1])) if k < len(segs) - 1 else math.inf
            if dn < dp:
                segs[k + 1][0] = sg[0]
            else:
                segs[k - 1][1] = sg[1]
            segs.pop(k)
            changed = True
            break
    return segs


def _merge_close(y: np.ndarray, segs: list[list[int]],
                 abs_tol: float, rel_tol: float) -> list[list[int]]:
    """从左到右合并均值差 ≤ max(abs_tol, rel_tol·max|m|) 的相邻段（漂移碎段）。"""
    out = [segs[0][:]]
    for sg in segs[1:]:
        m1, m2 = _seg_mean(y, out[-1]), _seg_mean(y, sg)
        if abs(m1 - m2) <= max(abs_tol, rel_tol * max(abs(m1), abs(m2))):
            out[-1][1] = sg[1]
        else:
            out.append(sg[:])
    return out


def _pull_pre_spike(y: np.ndarray, segs: list[list[int]],
                    max_len: int, ratio: float, min_size: int) -> list[list[int]]:
    """可选：把尖峰前一个点移入尖峰段（复现阶段 4/6 类划分）。"""
    for k in range(1, len(segs)):
        p, s = segs[k - 1], segs[k]
        if (s[1] - s[0] <= max_len and p[1] - p[0] > min_size
                and _seg_mean(y, s) > ratio * abs(_seg_mean(y, p))):
            p[1] -= 1
            s[0] -= 1
    return segs


def _boundary_time(t: np.ndarray, e: int, dt: float, mode: str) -> float:
    if mode == "last":
        return float(t[e - 1])
    nxt = float(t[e]) if e < len(t) else float(t[-1]) + dt
    if mode == "midpoint":
        return (float(t[e - 1]) + nxt) / 2.0
    return nxt


def resample_stages(t, y, cfg: ResampleConfig | None = None, **overrides):
    """按阶段重采样主入口。

    参数:
        t, y: 时间(s)与幅值数组（单位无关，建议 SI）。
        cfg: 基础配置；overrides 为逐字段覆盖（参数调整接口）。
    返回:
        (rows, stats, metrics)
        rows: [(time, mean), ...] 输出序列（首段额外含起点行）。
        stats: [{"t_start","t_end","n","mean","max","min","std"}, ...]
        metrics: {"dt","sigma","n_points","n_stages","compression",
                  "charge_error_pct","charge_error_abs","rms_error"}
    """
    c = replace(cfg, **overrides) if cfg is not None else ResampleConfig(**overrides)
    if c.time_mode not in _TIME_MODES:
        logger.warning("未知 time_mode=%r，回退 next_start", c.time_mode)
        c = replace(c, time_mode="next_start")
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    n = len(y)
    if n == 0 or len(t) != n:
        return [], [], {"dt": 0.0, "sigma": 0.0, "n_points": n, "n_stages": 0,
                        "compression": 0.0, "charge_error_pct": None,
                        "charge_error_abs": 0.0, "rms_error": 0.0}

    dt = float(np.median(np.diff(t))) if n > 1 else 0.0
    sig = noise_sigma(y)

    if c.stage_log:
        segs = _segments_from_log(t, c.stage_log)
        if not segs:
            logger.warning("stage_log 切分结果为空，回退自动检测")
            segs = [[0, n]]
    else:
        cps = _detect_change_points(y, sig, c)
        edges = [0] + cps + [n]
        segs = [[s, e] for s, e in zip(edges[:-1], edges[1:]) if e > s]
        segs = _absorb_short(y, segs, c.L_short)
        segs = _merge_close(y, segs, c.abs_tol, c.rel_tol)
        if c.pull_pre_spike:
            segs = _pull_pre_spike(y, segs, c.pull_max_len, c.spike_ratio, c.min_size)

    rows: list[tuple[float, float]] = []
    stats: list[dict] = []
    rec = np.empty_like(y)
    for k, (s, e) in enumerate(segs):
        seg = y[s:e]
        m = float(seg.mean())
        rec[s:e] = m
        te = _boundary_time(t, e, dt, c.time_mode)
        if c.step_format:
            rows.append((float(t[s]), m))
            rows.append((te, m))
        else:
            if k == 0:
                rows.append((float(t[s]), m))
            rows.append((te, m))
        stats.append({"t_start": float(t[s]), "t_end": te, "n": e - s, "mean": m,
                      "max": float(seg.max()), "min": float(seg.min()),
                      "std": float(seg.std())})

    q = float(_trapezoid(y, t))
    qr = float(_trapezoid(rec, t))
    charge_abs = qr - q
    charge_pct = (charge_abs / q * 100.0) if abs(q) > 1e-12 else None
    metrics = {
        "dt": dt, "sigma": sig, "n_points": n, "n_stages": len(segs),
        "compression": (n / len(rows)) if rows else 0.0,
        "charge_error_pct": charge_pct, "charge_error_abs": charge_abs,
        "rms_error": float(np.sqrt(np.mean((y - rec) ** 2))),
    }
    return rows, stats, metrics


def read_stage_log(path: str) -> list[float]:
    """读取外部阶段日志：每行一个时刻(s)，容忍表头/注释/逗号分隔。"""
    times: list[float] = []
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            token = line.replace(",", " ").split()[0]
            try:
                times.append(float(token))
            except ValueError:
                continue  # 表头等非数值行
    return sorted(times)


def write_stage_files(out_path: str, rows: list, stats: list,
                      time_header: str, value_header: str,
                      cfg: ResampleConfig) -> tuple[str, str]:
    """写 stages.txt + stages_stats.txt（tab 分隔），返回两文件路径。"""
    base, _ext = os.path.splitext(out_path)
    stages_path = base + ".txt"
    stats_path = base + "_stats.txt"
    parent = os.path.dirname(stages_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    rt, ry = cfg.round_t, cfg.round_y
    with open(stages_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{time_header}\t{value_header}\n")
        for tv, mv in rows:
            f.write(f"{tv:.{rt}f}\t{mv:.{ry}f}\n")
    with open(stats_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("t_start\tt_end\tn\tmean\tmax\tmin\tstd\n")
        for s in stats:
            f.write(f"{s['t_start']:.{rt}f}\t{s['t_end']:.{rt}f}\t{s['n']}\t"
                    f"{s['mean']:.{ry}f}\t{s['max']:.{ry}f}\t"
                    f"{s['min']:.{ry}f}\t{s['std']:.{ry}f}\n")
    return stages_path, stats_path