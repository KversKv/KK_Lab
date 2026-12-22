# PMU 1811 硬件寄存器与数据模型参考（按需读取）

> 本文件承接从 [AGENTS.md](./AGENTS.md) 剥离的硬件位域序列、数据模型与画布几何规格，仅在修改 1811 寄存器映射、VMIC/BUCK 时序或画布拓扑时按需查阅。

## 1. 核心数据模型（`models.py`）

- **`PmuModule`**：`id / type(LDO|BUCK|SW) / enabled / mode / voltage / min|max_voltage / step / input / controllable / rdson(SW) / output(SW)`；属性 `modes / reg_map / sw_reg_map`。
- **`LayoutRow`**：`kind="module"|"bus"`，`level=1` 直连 VSYS（`CARD_X_L1`）、`level=2` 二级支路（`CARD_X_L2`）、`pair` 为并联对偶伙伴。
- **`_LAYOUT_ROWS`**：22 模块 + 2 子母线（`vdd_l14_15` / `vdd_l5`）+ 7 个 SW；**4 组并联对偶**（输出短接互斥）：`BUCK_01↔LDO_01`、`BUCK_02↔LDO_02`、`BUCK_03↔LDO_03`、`BUCK_06↔LDO_06`（`models._PAIRS` / `get_pair_partner(id)`）。
- **`_default_modules()`**：按 `is_ldo_controllable → get_voltage_range → get_ldo_step + snap_range_to_step` 构建；默认电压 BUCK=1.0V，LDO=范围中点偏下并 `align_to_step`。
- **SW 默认表（`_SW_DEFAULT_ENABLED`）**：SW1/3/5/6 闭合、SW7/2/4 开路。

## 2. 电压与使能写入序列

- **使能/模式两步**：先 `pu_dr=1`（或 `en_dr=1` / `lp_dr=1`）→ 再写配置位。写入后 UI 立即更新为「期望状态」，真实状态须 Check 重读 `pu_status`。
- **LDO 电压 3 步**：查 `LDO_VOLTAGE_TABLES`（hex 索引）→ 写 `vbit_normal|dsleep|rc` → 若 `res_sel_dr==0` 置 1。
- **BUCK 电压 5 步**（`_buck_voltage_pre_seq` / `_buck_voltage_post_seq`）：
  1. `bg_en_dr=1, bg_en=1` + delay 1ms
  2. `sw_en=1`
  3. 查 `BUCK_VOLTAGE_TABLES`（dec 索引 0–255）写 vbit + `res_sel_dr=1`
  4. `sw_en=0` + delay
  5. `bg_en=0`

## 3. VMIC (`LDO_VMIC1/2`) 与 BUCK 寄存器特例

- **VMIC**：走 `VMIC_REG_MAPS`（无 `pu_status/lp/res_sel_dr/三档电压`）；使能 = `mic_ldoX_en`（`0x039[11]/[10]`）+ `mic_biasX_en`（`0x03B/0x03C[13]`）均为 1。
  - **开启序列**：EN VCM（`0x365[13]=0 → 0x365[12]=1 → 0x364[13]=1`）→ EN MIC_LDO（`0x122 lp_enable=1 → 0x06D dr=1 → 0x039 en=1`）→ EN MIC_BIAS（`0x03B/C[12:10]=0x4 → en=1`）。
  - **关闭**：仅写 `mic_ldoX_en=0` + `mic_biasX_en=0`。
  - **电压**：`reg_mic_biasX_vsel`（`0x074/0x075[13:9]`，5 bit，`VMIC_VOLTAGE_TABLES`，VMIC2 的 `0x10/0x11` 为 `None`）。注意 `0x074[7:0]` 与 `BUCK_01 vbit_rc` 同寄存器不同位，RMW 不冲突。
- **BUCK 特例**：
  - `BUCK_01`：`vbit_normal`/`vbit_dsleep` 共用 `0x046` 低/高字节，`vbit_rc` 在 `0x074`（RWS 写后自清）。
  - `BUCK_06`：`vbit_dsleep` 在 `0x35C`（跳过 `0x35B`）。
  - 共用寄存器：状态位 `0x05F`（`[0..7]=LDO_01~08`、`[8..13]=BUCK_01~06`）；`res_sel_dr` `0x2F0`（BUCK 占 `[0..5]`）。

## 4. 画布绘制与扩展步骤

- 几何常量集中于 `constants.py`；独立配色：VSYS `#f59e0b`、子母线 `#3b82f6`、对偶 `#a855f7`、使能 `#10B981`、SW `#ec4899`（`SwitchWidget` 拟物开关）。
- 新增模块：`chips/bes1811_pmu.py` 加映射 → `models._LAYOUT_ROWS` 加行；新增动作：`core/bes1811_pmu_controller.py` → `workers.py` → `page.py`。
- 完整位域表见 `Temp_Docs/ui/pages/pmu/pmu_1811/data/` CSV 与 [chips/bes1811_pmu.py](../../../../chips/bes1811_pmu.py)；UI 设计稿见 `docs/plans/1811_Tool_UI.md`。
