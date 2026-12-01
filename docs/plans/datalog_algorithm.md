1. 角色与任务
你是信号处理与 Python 数据处理方面的工程师。请对一份电流采样数据做按阶段重采样：把大约 20 µs 一个点的原始波形，压缩成"阶段边界时间 + 阶段电流值"的序列。要求尽量保留波形细节，也就是电平跳变、短尖峰和平台都不能丢。

2. 输入数据
文本文件，用空白分隔，带表头：Time_A-I1(s) A-I1
时长 1 s，共 48828 点。实际采样周期是 20.48 µs，不是 20 µs，所以时间戳尾数会出现 0.000041、0.000082 这样的值。
波形特征：
基线约 4~7 A，会缓慢漂移；
平台有约 16 A、约 25 A、约 31 A 几种；
大脉冲约 200 A，持续约 9 点；
短尖峰约 80~156 A，持续 3~5 点；
噪声约 ±1 A，另有零星毛刺；
阶段之间有 1~3 个过渡点，例如 -1.6、8.5、24.3。
3. 重采样规则（已用期望结果逐点验证）
阶段值 = 阶段内全部采样点的算术平均，过渡点也计入。
时间 = 阶段的结束边界，取下一阶段第一个采样点的时刻，误差不超过 1 个采样。
输出第一行额外写 (0, 第 1 阶段均值)，之后每个阶段输出一行 (结束边界, 均值)。
阶段边界来源有两种，优先级从高到低：
① 如果提供了外部阶段日志（切换时刻列表），直接按日志切分；
② 否则从波形自动检测。
4. 验收数据（前 10 个阶段）
阶段	原始点范围	点数	期望时间	期望均值
1	0 ~ 0.009605	470	0 / 0.009625	4.7264
2	0.009626 ~ 0.009789	9	0.009792	177.1925
3	0.009810 ~ 0.009994	10	0.010014	25.6288
4	0.010015 ~ 0.010076	4	0.010094	87.3495
5	0.010097 ~ 0.010240	8	0.010260	31.2996
6	0.010260 ~ 0.010342	5	0.010343	75.2096
7	0.010363 ~ 0.010568	11	0.010571	30.7765
8	0.010588 ~ 0.010670	5	0.010683	18.7595
9	0.010691 ~ 0.010772	5	0.010773	29.4278
10	0.010793 ~ 0.010895	6	0.010911	19.0678
验收标准：

阶段划分与上表一致，点数允许 ±1；
均值误差 < 0.5 A；
时间误差 ≤ 1 个采样周期（约 20.5 µs）。
已知特殊情况：阶段 4 和阶段 6 在尖峰前多包含了 1 个与前一平台同电平的点（32.3 A、34.0 A），单靠波形推不出这个划分。这种情况通过参数 pull_pre_spike 近似处理；如果有阶段日志，以日志为准。

5. 算法流程（伪代码）
输入: t[], y[], CFG
dt    ← median(diff(t))
σ     ← 1.4826 · MAD(diff(y)) / √2                  # 鲁棒噪声估计
if CFG.stage_log 存在:
    segs ← 按日志时刻 searchsorted 切分
else:
    segs ← PELT(y, 代价=L2, min_size, penalty = beta·σ²·ln N)   # 均值变点检测
    重复直到无变化:                                    # 吸收过渡段
        对长度 ≤ L_short 的段 s:
            并入均值与 mean(s) 更接近的相邻段
    从左到右:                                          # 合并漂移碎段
        若 |mean(前段) − mean(当前段)| ≤ max(abs_tol, rel_tol·max(|m1|,|m2|)):
            合并两段
    if pull_pre_spike:                                 # 可选：尖峰前一点并入尖峰
        对长度 ≤ pull_max_len 且 mean > spike_ratio·mean(前段) 的段:
            把前段最后 1 个点移入该段
for 每段 [s, e):
    m ← mean(y[s:e])
    t_end ← 按 time_mode 取 t[e]、(t[e-1]+t[e])/2 或 t[e-1]
    输出 (t_end, m)；首段额外输出 (t[s], m)
    记录统计量 n / max / min / std
校验: 用阶梯重建 rec，计算电荷量误差 ∫I dt 与 RMS 误差
6. 参考实现（Python 3，依赖 numpy、pandas，可选 ruptures）
import numpy as np
import pandas as pd
try:
    import ruptures as rpt                     # pip install ruptures
except ImportError:
    rpt = None
_trapz = getattr(np, "trapezoid", None) or np.trapz
CFG = dict(
    # —— 变点检测 ——
    min_size=3,        # 一个阶段的最少点数
    beta=10.0,         # 惩罚系数，越大切得越少
    jump=1,            # PELT 候选点步长，越大越快但边界越粗
    diff_k=6.0,        # 未安装 ruptures 时：差分阈值 = diff_k·σ
    # —— 后处理 ——
    L_short=3,         # 长度 ≤ L_short 的段视为过渡段，并入邻段
    abs_tol=3.0,       # 相邻段均值差 ≤ abs_tol(A) 时合并
    rel_tol=0.08,      # 或相对差 ≤ rel_tol 时合并
    pull_pre_spike=False, pull_max_len=5, spike_ratio=2.0,
    # —— 输出 ——
    time_mode="next_start",   # next_start | midpoint | last
    step_format=False,        # True: 每段输出起止两点（真阶梯）
    round_t=6, round_y=4,
    stage_log=None,           # 外部阶段切换时刻列表(s)，提供时优先使用
)
def load(path):
    df = pd.read_csv(path, sep=r"\s+")
    return df.iloc[:, 0].to_numpy(float), df.iloc[:, 1].to_numpy(float)
def noise_sigma(y):
    d = np.diff(y)
    return 1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2)
def seg_mean(y, sg):
    return y[sg[0]:sg[1]].mean()
def detect(y, sig, c):
    n = len(y)
    if rpt is not None:
        pen = c["beta"] * sig**2 * np.log(n)
        bk = rpt.Pelt(model="l2", min_size=c["min_size"],
                      jump=c["jump"]).fit(y).predict(pen=pen)
    else:                                    # 退化方案：相邻差分阈值
        idx = np.where(np.abs(np.diff(y)) > c["diff_k"] * sig)[0] + 1
        bk = sorted(set(idx.tolist())) + [n]
    starts = [0] + bk[:-1]
    return [[s, e] for s, e in zip(starts, bk) if e > s]
def from_log(t, times):
    cut = np.searchsorted(t, np.asarray(times))
    edges = [0] + [int(i) for i in cut if 0 < i < len(t)] + [len(t)]
    return [[s, e] for s, e in zip(edges[:-1], edges[1:]) if e > s]
def absorb_short(y, segs, L):
    changed = True
    while changed and len(segs) > 1:
        changed = False
        for k, sg in enumerate(segs):
            if sg[1] - sg[0] > L:
                continue
            m = seg_mean(y, sg)
            dp = abs(m - seg_mean(y, segs[k-1])) if k > 0 else np.inf
            dn = abs(m - seg_mean(y, segs[k+1])) if k < len(segs)-1 else np.inf
            if dn < dp:
                segs[k+1][0] = sg[0]
            else:
                segs[k-1][1] = sg[1]
            segs.pop(k); changed = True
            break
    return segs
def merge_close(y, segs, abs_tol, rel_tol):
    out = [segs[0][:]]
    for sg in segs[1:]:
        m1, m2 = seg_mean(y, out[-1]), seg_mean(y, sg)
        if abs(m1 - m2) <= max(abs_tol, rel_tol * max(abs(m1), abs(m2))):
            out[-1][1] = sg[1]
        else:
            out.append(sg[:])
    return out
def pull_pre_spike(y, segs, max_len, ratio, min_size):
    for k in range(1, len(segs)):
        p, s = segs[k-1], segs[k]
        if (s[1]-s[0] <= max_len and p[1]-p[0] > min_size
                and seg_mean(y, s) > ratio * abs(seg_mean(y, p))):
            p[1] -= 1; s[0] -= 1
    return segs
def boundary_time(t, s, e, dt, mode):
    if mode == "last":
        return t[e-1]
    nxt = t[e] if e < len(t) else t[-1] + dt
    return nxt if mode == "next_start" else (t[e-1] + nxt) / 2
def resample(path, out="stages.txt", **kw):
    c = {**CFG, **kw}
    t, y = load(path)
    dt, sig = np.median(np.diff(t)), noise_sigma(y)
    if c["stage_log"] is not None:
        segs = from_log(t, c["stage_log"])
    else:
        segs = detect(y, sig, c)
        segs = absorb_short(y, segs, c["L_short"])
        segs = merge_close(y, segs, c["abs_tol"], c["rel_tol"])
        if c["pull_pre_spike"]:
            segs = pull_pre_spike(y, segs, c["pull_max_len"],
                                  c["spike_ratio"], c["min_size"])
    rows, stats = [], []
    rec = np.empty_like(y)
    for k, (s, e) in enumerate(segs):
        seg = y[s:e]; m = seg.mean(); rec[s:e] = m
        te = boundary_time(t, s, e, dt, c["time_mode"])
        if c["step_format"]:
            rows += [(t[s], m), (te, m)]
        else:
            if k == 0: rows.append((t[s], m))
            rows.append((te, m))
        stats.append((t[s], te, e - s, m, seg.max(), seg.min(), seg.std()))
    pd.DataFrame(rows, columns=["Time_A-I1(s)", "A-I1"]).round(
        {"Time_A-I1(s)": c["round_t"], "A-I1": c["round_y"]}
    ).to_csv(out, sep="\t", index=False)
    pd.DataFrame(stats, columns=["t_start", "t_end", "n", "mean", "max", "min", "std"]
    ).to_csv(out.replace(".txt", "_stats.txt"), sep="\t", index=False)
    q, qr = _trapz(y, t), _trapz(rec, t)
    print(f"dt={dt*1e6:.2f}us σ={sig:.3f}A 阶段数={len(segs)} "
          f"压缩比={len(y)/len(rows):.0f}x 电荷量误差={(qr-q)/q*100:.4f}% "
          f"RMS误差={np.sqrt(np.mean((y-rec)**2)):.3f}A")
    return segs
# 用法:
# resample("datalog_test_1s_20us.txt")
# resample("datalog_test_1s_20us.txt", pull_pre_spike=True, abs_tol=2.5)
# resample("datalog_test_1s_20us.txt", stage_log=[0.009625, 0.009792, ...])
7. 参数说明与调整方法
参数	含义	默认	调大的效果	调小的效果	什么时候调
min_size	一个阶段至少包含的点数	3	短尖峰（3~5 点）可能被吞掉	单个毛刺可能被切成独立阶段	尖峰阶段丢失时调小到 2；毛刺成段时调大到 4
beta	PELT 惩罚系数（惩罚 = beta·σ²·ln N）	10	变点更少，阶段更粗	变点更多，基线容易碎	整体切得过碎或过粗时，先调这个
jump	PELT 候选变点的步长	1	速度更快，但边界误差 ±jump	更精确，速度更慢	数据量超过百万点或运行太慢时设为 2~5
diff_k	未安装 ruptures 时，差分阈值的倍数	6	只检测大跳变	噪声也会被当成跳变	只在退化方案下生效
L_short	长度 ≤ 该值的段视为过渡段，并入邻段	3	更多短段被吸收，短尖峰可能丢失	过渡点（-1.6、8.5）会单独成段	出现 1~2 点的碎阶段时调大；尖峰被吸收时调小（应不小于 min_size−1）
abs_tol	相邻段均值差的绝对容差（A），不超过就合并	3.0	更多合并，基线更完整	基线漂移（4↔6.5 A）会被切开	基线碎段时调到 3.5~4；约 18↔29 A 交替的阶段被合并时调到 2~2.5
rel_tol	相对容差，用于大电流段	0.08	200 A 附近 ±16 A 都会合并	大电流平台的小波动也会被切开	大电流平台被切碎时调大
pull_pre_spike	是否把尖峰前一点并入尖峰阶段	False	—	—	需要复现阶段 4、6 的划分时设为 True
pull_max_len	只对长度 ≤ 该值的尖峰段执行前拉	5	较长的脉冲（如 200 A，9 点）也会被前拉	只作用于最短的尖峰	阶段 2 被误拉时调小
spike_ratio	尖峰判定：段均值 > ratio × 前段均值	2.0	只有很高的尖峰才前拉	普通台阶也会被前拉	普通台阶被误拉时调大
time_mode	边界时间取法	next_start	—	—	next_start 与期望最接近；midpoint 偏差最对称；last 取阶段末点
step_format	每段输出起止两点	False	—	—	下游工具做线性插值时设为 True，否则阶梯会变成斜坡
round_t / round_y	输出保留的小数位	6 / 4	—	—	按下游精度要求设置
stage_log	外部阶段切换时刻	None	—	—	有日志时一定要用，精度最高，且能复现阶段 4、6 这类无法自动推断的划分
8. 推荐调参顺序
先跑默认参数，用第 4 节的表格对比前 10 个阶段。
碎段过多：依次增大 abs_tol → beta → L_short。
阶段丢失（尖峰被吞，或 18↔29 A 交替被合并）：依次减小 abs_tol → beta → min_size。
个别点归属不对（阶段 4、6）：打开 pull_pre_spike，再用 pull_max_len 和 spike_ratio 限定作用范围；如果仍然不符，改用 stage_log。
每次调参后检查电荷量误差（应 < 0.1%）、RMS 误差，以及 _stats.txt 中 std 是否异常偏大。std 偏大说明该段里混进了两个电平，需要拆开。
9. 交付要求
输出文件 stages.txt，格式与第 3 节一致，用制表符分隔。
输出统计文件 stages_stats.txt，包含每段的 t_start、t_end、n、mean、max、min、std。
提供前 10 个阶段与第 4 节验收表的对比结果，标出不一致的地方并说明原因。
报告最终使用的参数、阶段总数、压缩比、电荷量误差和 RMS 误差。
需要说明两点局限：
均值会削低平台峰值，例如阶段 2 的平台约 199 A，均值只有 177 A。关心峰值时应参考 max 列。
紧凑格式在下游做线性插值时会失真，这种情况应使用 step_format=True。