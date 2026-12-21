# DA9168 正常充电条件 与 充电电流设置

以下内容全部依据你提供的 Datasheet Rev 2.2（Renesas DA9168）整理。核心结论先给出：

> **要让 DA9168 充电，必须同时满足「硬件 CHG_EN_N 引脚拉低」+「I²C 写 CHG_EN=1」+「VBUS 有效且不在任何 Halt 条件」三件事。**
> **充电电流在寄存器 0x19（PMC_CHG_03）设置：bit7 = CHG_RANGE 选量程，bit[6:0] = CHG_ICHG 选电流值。**

---

## 一、让它正常充电的完整条件清单

### 1. 硬件（板级）必备

| 项目 | 要求 | 依据 |
|---|---|---|
| CHG_EN_N (E3) | **必须为低电平**（高 = 禁止充电）。芯片内部下拉默认关闭（IO_CHG_EN_N_PD=0），所以**不能悬空**，需 MCU 驱动低或外部下拉电阻 | Table 1 / Table 22 / 0x1B bit5 |
| VBUS_SNS (A5) | 必须接到 VBUS，并配 1 µF | Table 66 |
| VBAT_SNS (F3) | 必须接电池正极，配 0.1 µF（充电环路靠它检测电池电压，漏接会导致充电异常） | Table 1 / Table 66 |
| CHG_LX 电感 | 2.2 µH，饱和电流 ≥ 限流值 | Table 66 |
| VMID / VSYS | 各 10 µF × 2 | Table 66 |
| VBTS | 47 nF 自举电容（缺失则高侧管无法驱动，不开关） | Table 66 |
| REF | 4.7 µF（REF 是内部偏置与门驱电源，容值不当或过流 → E_REF_OC） | Table 66 / §4.4.14 |
| ILIMIT (C5) | 当前 OTP 版本该脚**仅作为 TMP_SNS 分压电阻的供电轨**；若想用寄存器设输入限流，把 ILIMIT_EN=0（默认）即可 | Table 1 备注 / 0x10 bit5 |
| TMP_SNS (D3) | 若使用电池 NTC，必须按 Equation 1/2 配 R(HI)/R(LO)；**不用 NTC 时保持温度检测关闭**（默认关闭），否则会判为 HOT/COLD → 停充并进入 Ship mode | §4.2.3/4.2.4、Table 21 |

### 2. 输入电压条件（否则不进入 Active Power / 充电区）

- VBUS > VBUS_UV_RISE ≈ **4.2 V**（低于 4.0 V falling 则充电被 disable）
- VBUS < VBUS_OV 阈值：由 `VBUS_OVSEL`(0x15[5:4]) 决定，**默认 0x1 = 6.2 V**。用 9 V 适配器必须先改成 0x2(8.5 V) 或 0x3(10.5 V)，否则一直 OV 停充
- VBUS − VBAT > 160 mV（VBUS_SLEEP_HYS），否则进入 SLEEP → 停充
- VINDPM 别设太高：默认 `VINDPM`(0x0F[3:0]) = 0x0B = **4.5 V**，5 V USB 线损大时会一直被 VINDPM 限流（表现为"电流很小"），建议改 4.2 V（0x08）左右

### 3. 电池 / 温度条件

- VBAT < 4.6 V（VBAT_OV）且未触发 VSYS_OV(4.8 V)
- VBAT < 2.2 V 时只有 **trickle 电流（默认 2.5 mA 平均值）**，看起来"几乎不充"是正常现象；2.2 V～3.1 V 为 pre-charge；>3.1 V 才进入 fast charge
- 电池温度处于 COOL～WARM 之间（若开启了 BTS）

### 4. 软件（I²C，从地址 **0x68**，寄存器地址单字节 0x00–0x44）

**关键：`CHG_EN`(0x16 bit0) 复位值为 0，即上电默认不充电，必须写 1。**

最小使能序列：

| 步 | 寄存器 | 写入建议 | 说明 |
|---|---|---|---|
| 0 | 读 0x42 | 应为 0xE7 | 确认 I²C 通信正常 |
| 1 | 0x15 | 按输入源改 `VBUS_OVSEL` | 5 V 用 0x1；9 V 用 0x2/0x3；确认 `HIZ_MODE`=0 |
| 2 | 0x0F | 例：0x38 | VSYS_MIN=3.7 V, VINDPM=4.2 V |
| 3 | 0x10 | 例：0x4E | ILIMIT_EN=0, IINDPM=0x0E=**1.5 A** |
| 4 | 0x1A | 例：0x17 | 电池目标电压 4.20 V（10 mV/step） |
| 5 | **0x19** | **充电电流，见第二节** | 例：0xB2 = 1000 mA |
| 6 | 0x18 | 预充/终止电流 | 见第二节 |
| 7 | 0x17 | 例：0x40 | 主安全定时器 10 h（默认仅 5 h，大电池小电流容易超时被锁定） |
| 8 | 0x11 | 有 NTC 才置 BTS_*_EN=1 | 无 NTC 保持 0x01 |
| 9 | **0x16** | **0x0F** | 在默认 0x0E 基础上置 `CHG_EN`=1 |
| 10 | 0x0A–0x0E | 清相应 mask 位 | 需要中断上报时使用 |
| 11 | 读 0x03 | 观察 S_CHG_TRICKLE/PRE/CC/CV/DONE | 确认充电状态 |

> ⚠️ 看门狗：本 OTP 默认 `WD_EN`=0（0x12=0x34），不用管。若你开启了 WD（WD_TMR 40/80/160 s），必须周期性做 I²C 访问，否则超时会 **重载 OTP + 重启 VSYS**，`CHG_EN` 被清零 → 充电停止。这是"充一会儿就停"的常见原因。

### 5. 排查：哪些状态会停充（Table 23 摘要）

| 状态位 (0x00–0x02) | 后果 | 处理 |
|---|---|---|
| S_VBUS_UV | 充电 disable | 提高输入电压/换线 |
| S_VBUS_OV | Halt | 调 VBUS_OVSEL |
| S_VBUS_VINDPM / IINDPM | 降流（不停充） | 调低 VINDPM、调高 IINDPM |
| S_CHG_SLEEP | Halt | VBUS 需高于 VBAT+160 mV |
| S_CHG_SPLMT | Halt | 系统负载超过输入限流 |
| S_VBAT_OV / S_VSYS_OV | Halt | 检查电池、VBATREG 设定 |
| S_TS_HOT / S_TS_COLD | Halt **且进入 Ship mode** | 无 NTC 就关闭 BTS；或检查分压网络 |
| S_CHG_TIMER | **锁死（latched-off）** | 必须拔 VBUS，或 CHG_EN 写 0 再写 1，或 CHG_EN_N 拉高再拉低 |
| S_WD_TIMER | Halt + OTP 重载 | 周期 I²C 喂狗或关 WD |
| S_TSD_WARN/CRIT | Halt / 电源循环 | 降功耗、改散热：$P_{DISS} < \dfrac{118^\circ C - T_A}{R_{TH\_JA}}$ |
| HIZ_MODE=1 | 停充、定时器停止 | 写 0 |

---

## 二、充电电流在哪里设置

### 1. 快充电流（Fast Charge CC）— 寄存器 **0x0019 (PMC_CHG_03)**，复位值 0x19

| 位 | 名称 | 含义 |
|---|---|---|
| [7] | **CHG_RANGE** | 0 = 5 mA～500 mA，**5 mA/step**（同时强制 IPRE/ITERM 走小量程）<br>1 = 20 mA～2000 mA，**20 mA/step** |
| [6:0] | **CHG_ICHG** | 电流码值，0x00 保留 |

计算公式：

$$
I_{CHG} = \text{CHG\_ICHG} \times
\begin{cases}
5\ \text{mA}, & \text{CHG\_RANGE}=0\\
20\ \text{mA}, & \text{CHG\_RANGE}=1
\end{cases}
$$

- 默认 0x19 = CHG_RANGE=0、CHG_ICHG=0x19(25) → **125 mA**（这就是很多人"充电电流很小"的原因）
- 寄存器最大可写到 2000 mA，但**器件规格上限为 1500 mA**，请勿超过

**常用示例（写入 0x19 的字节值）：**

| 目标电流 | CHG_RANGE | CHG_ICHG | 写入值 |
|---|---|---|---|
| 100 mA | 0 | 0x14 (20) | **0x14** |
| 300 mA | 0 | 0x3C (60) | **0x3C** |
| 500 mA | 1 | 0x19 (25) | **0x99** |
| 800 mA | 1 | 0x28 (40) | **0xA8** |
| 1000 mA | 1 | 0x32 (50) | **0xB2** |
| 1500 mA | 1 | 0x4B (75) | **0xCB** |

> 实际入电池的电流还会被 **IINDPM / VINDPM / 系统负载 / 热限制** 压低，所以设 1 A 时输入限流至少要给到 ~1.2 A 以上（0x10 中 IINDPM）。

### 2. 其他相关电流/电压寄存器

| 项目 | 寄存器 | 字段 | 说明 |
|---|---|---|---|
| **输入限流 IINDPM** | 0x10 | [4:0] | 0.1～2.5 A，100 mA/step（0x04=0.5 A 默认）；ILIMIT_EN=0 时才由寄存器决定 |
| 输入欠压门限 VINDPM | 0x0F | [3:0] | 3.8～4.8 V，0x00=禁用 |
| **预充电流 IPRE** | 0x18 | [1:0] + [7]CHG_IPRE_MSB + [5]CHG_RANGE_PRE | 小量程 0～35 mA(5 mA 步)，大量程 0～140 mA(20 mA 步) |
| **终止电流 ITERM** | 0x18 | [4:2] + [6]CHG_RANGE_TERM | 小量程 5～25 mA(5 mA)，大量程 20～100 mA(20 mA) |
| **涓流电流 ITRICKLE** | 0x21 | [1:0] CHG_TRICKLE + [2] CHG_TRICKLE_CYC | 5/14/38/64 mA（连续）或 2.5/7/19/32 mA（50% 周期，默认） |
| 低温降流 TS_ICHG | 0x1C | [6:0] | 需 0x1B 中 CHG_TS_COOL_I=1 才生效；量程跟随 CHG_RANGE |
| **电池目标电压 VBATREG** | 0x1A | [5:0] | 4.00～4.50 V，10 mV/step，默认 0x17=4.20 V |
| 复充门限 | 0x16 | [4] CHG_VRCHG | 100 mV / 200 mV |
| 终止使能 | 0x16 | [1] CHG_TERM_EN | 默认使能 |
| Top-off 定时 | 0x17 | [3:0] | 0（关）～60 min |

---

## 三、可直接照抄的最小配置（1 A 充电、4.2 V、5 V USB、无 NTC）

```c
// I2C 7-bit slave addr = 0x68
w(0x15, 0x56);  // VBUS_OV=6.2V, HIZ=0, 保持默认
w(0x0F, 0x38);  // VSYS_MIN=3.7V, VINDPM=4.2V
w(0x10, 0x4C);  // ILIMIT_EN=0, IINDPM=0x0C=1.3A
w(0x1A, 0x17);  // VBATREG = 4.20 V
w(0x19, 0xB2);  // CHG_RANGE=1, ICHG=50*20mA = 1000 mA
w(0x18, 0x4F);  // 大量程: ITERM/IPRE 按需 (示例)
w(0x17, 0x40);  // 主安全定时器 10h, 预充 30min, TOPOFF 关
w(0x11, 0x01);  // 无 NTC：BTS 关闭
w(0x16, 0x0F);  // ★ CHG_EN = 1（其余保持默认 0x0E）
// 硬件上确保 CHG_EN_N = LOW
r(0x03);        // 读充电状态：CC/CV/DONE...
```

---

### 一句话总结

**充电前提**：VBUS 4.2 V～OV 门限内且高于 VBAT+160 mV、CHG_EN_N 拉低、I²C 写 `CHG_EN`(0x16 bit0)=1、HIZ 关闭、无 TS/OV/Timer/WD 等 Halt 条件；
**电流设置**：主充电流在 **0x19**（bit7 选 5 mA 或 20 mA 步进，bit[6:0] 选级数），并配合 **0x10 的 IINDPM 输入限流**、0x18 的预充/终止电流、0x1A 的截止电压。