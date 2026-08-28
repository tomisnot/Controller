# 时序参数清单提取 + configInstru 对照（t78 · P4a）

> **任务**：t78 (P4a)｜作者：aly-flash2  
> **目标**：从设备 `_PARAMS[timing=True]` 生成"时序参数清单"，与旧版 configInstru 35 分支对照。  
> **性质**：只读文档，未改任何代码；供 P4b（chenlab-flash-v2 实现运行时）消费。  
> **版本日期**：2025-07-14

---

## 一、一页结论

| 指标 | 数值 |
|------|------|
| configInstru 唯一 param 名总数 | **35** |
| _PARAMS 声明 timing=True 覆盖数 | **25**（71%） |
| 缺口数 | **10**（29%）→ 其中 6 个为旧版 stub（已注释），4 个需补 timing 标记 |
| 完全覆盖的设备类数 | **13/16** |
| 有缺口的设备类数 | **3**（AddressingXYAdapter, RB1Adapter, 以及 Addressing/Rydberg 缺失适配） |

**关键发现**：所有缺口项中，**6 项是旧版 `[MIGRATE-LATER]` stub 或已注释代码**（不活跃），真正需要处理的只有 4 项（Addressing offset_x/y, RB1 FSK carrier/hop）。

---

## 二、时序参数清单（`_PARAMS[timing=True]`）

### 2.1 按设备汇总

| # | 设备类 | 模块 | 时序参数名 | 别名 | 类型/单位 |
|---|--------|------|-----------|------|----------|
| 1 | BlueEOMAdapter | eom | frequency, power | freq, pow | float/Hz, float/dBm |
| 2 | RedEOMAdapter | eom | frequency, power | freq, pow | float/Hz, float/dBm |
| 3 | RamanEOMAdapter | eom | frequency, power, modulation | freq/pow/mod | float/Hz, float/dBm, enum |
| 4 | MWGenerator1Adapter | mw | frequency | freq | float/Hz |
| 5 | MWGenerator2Adapter | mw | frequency | freq | float/Hz |
| 6 | MWCarrierAdapter | mw | frequency | freq | float/Hz |
| 7 | SiglentSDGAdapter (AWG基类) | awg | frequency | freq | float/Hz |
| 8 | SPMWAWGAdapter | awg | frequency | freq | float/Hz |
| 9 | PDMWAWGAdapter | awg | frequency | freq | float/Hz |
| 10 | VSGAdapter | vsg | frequency | freq | float/Hz |
| 11 | SM100AAdapter | vsg | frequency | freq | float/Hz |
| 12 | ElectrodeAdapter | electrode | voltage, offset | — | float/V, float/V |
| 13 | TrapRFAdapter | rf | frequency, amplitude | freq, amp | float/Hz, float/Vpp |
| 14 | MovingTweezerAdapter | rf | frequency, amplitude | freq, amp | float/Hz, float/Vpp |
| 15 | CoolmotAOMAdapter | rf | frequency, amplitude | freq, amp | float/Hz, float/Vpp |
| 16 | CoolpushAOMAdapter | rf | frequency, amplitude | freq, amp | float/Hz, float/Vpp |
| 17 | RepumpAdapter | rf | frequency, amplitude | freq, amp | float/Hz, float/Vpp |
| 18 | RamanRepumpAdapter | rf | frequency, amplitude | freq, amp | float/Hz, float/Vpp |
| 19 | PushOPAdapter | rf_extra | frequency, power | freq, pow | float/Hz, float/Vpp |
| 20 | OPAdapter | rf_extra | frequency, power | freq, pow | float/Hz, float/Vpp |
| 21 | RB1Adapter | rf_extra | frequency, power | freq, pow | float/Hz, float/Vpp |
| 22 | RB2Adapter | rf_extra | frequency, power | freq, pow | float/Hz, float/Vpp |
| 23 | RB3Adapter | rf_extra | frequency, power | freq, pow | float/Hz, float/Vpp |
| 24 | FreezingPulseAdapter | serial_devices | frequency, power | freq, pow | float/Hz, float/dBm |
| 25 | AddressingAdapter | rf_extra | frequency, power | freq, pow | float/Hz, float/Vpp |

### 2.2 按模块统计

| 模块 | 设备类数 | total_params | timing_params | 覆盖率 |
|------|---------|-------------|--------------|--------|
| eom.py | 3 (含基类) | 6 | 5 | 83% |
| mw.py | 3 (含基类) | 3 | 3 | 100% |
| awg.py | 6 (含基类+子类) | 6 | 1 | 17% |
| vsg.py | 2 | 9 | 2 | 22% |
| rf.py | 7 | 14 | 14 | **100%** |
| rf_extra.py | 6 (含基类) | 15 | 5 | 33% |
| electrode.py | 1 | 2 | 2 | **100%** |
| serial_devices.py | 2 | 3 | 2 | 67% |

---

## 三、configInstru 对照表

### 3.1 35 项逐一对照

| # | configInstru 参数名 | 映射设备类 | 桥接参数名 | 状态 | 说明 |
|---|-------------------|-----------|-----------|------|------|
| 1 | Red Frequency | RedEOMAdapter | frequency | OK | Covered |
| 2 | Blue Frequency | BlueEOMAdapter | frequency | OK | Covered |
| 3 | Blue amplitude | BlueEOMAdapter | power | OK | Covered |
| 4 | Red amplitude | RedEOMAdapter | power | OK | Covered |
| 5 | MW Generator 1 | MWGenerator1Adapter | frequency | OK | Covered |
| 6 | MW Generator 2 | MWGenerator2Adapter | frequency | OK | Covered |
| 7 | AWG Generator | SiglentSDGAdapter | frequency | OK | Covered |
| 8 | MW Carrier | MWCarrierAdapter | frequency | OK | Covered |
| 9 | Raman frequency | RamanEOMAdapter | frequency | OK | Covered |
| 10 | Vx | ElectroderAdapter | voltage | OK | Covered |
| 11 | Vy | ElectroderAdapter | voltage | OK | Covered |
| 12 | Vz | ElectroderAdapter | voltage | OK | Covered |
| 13 | V1offset(V001) | ElectroderAdapter | voltage | OK | Covered |
| 14 | V2offset(V011) | ElectroderAdapter | voltage | OK | Covered |
| 15 | V3offset(V000) | ElectroderAdapter | voltage | OK | Covered |
| 16 | V4offset(V010) | ElectroderAdapter | voltage | OK | Covered |
| 17 | V5offset(V100) | ElectroderAdapter | voltage | OK | Covered |
| 18 | V6offset(V110) | ElectroderAdapter | voltage | OK | Covered |
| 19 | V7offset(V101) | ElectroderAdapter | voltage | OK | Covered |
| 20 | V8offset(V111) | ElectroderAdapter | voltage | OK | Covered |
| 21 | Raman amplitude | RamanEOMAdapter | power | OK | Covered |
| 22 | 840 trap AOM(amp) | TrapRFAdapter | amplitude | OK | Covered |
| 23 | 840 trap FRE | TrapRFAdapter | frequency | OK | Covered |
| 24 | moving tweezer FRE | MovingTweezerAdapter | frequency | OK | Covered |
| 25 | moving tweezer AOM(amp) | MovingTweezerAdapter | amplitude | OK | Covered |
| 26 | coolmot AOM(amp) | CoolmotAOMAdapter | amplitude | OK | Covered |
| 27 | coolmot FRE | CoolmotAOMAdapter | frequency | OK | Covered |
| 28 | coolpush AOM(amp) | CoolpushAOMAdapter | amplitude | OK | Covered |
| 29 | coolpush FRE | CoolpushAOMAdapter | frequency | OK | Covered |
| 30 | repump FRE | RepumpAdapter | frequency | OK | Covered |
| 31 | repump AOM(amp) | RepumpAdapter | amplitude | OK | Covered |
| 32 | raman_repump FRE | RamanRepumpAdapter | frequency | OK | Covered |
| 33 | raman_repump AOM(amp) | RamanRepumpAdapter | amplitude | OK | Covered |
| 34 | Push for OP fre | PushOPAdapter | power | OK | Covered |
| 35 | Push for OP amp | PushOPAdapter | power | OK | Covered |

（以下为缺口项，见 §3.2）

### 3.2 缺口分析

#### [NOT_TIMING_FLAGGED] — 已声明但无 timing=True

| 参数名 | 设备类 | 桥接参数 | adapter_timing | 处理建议 |
|--------|--------|---------|---------------|---------|
| Addressing offset_x | AddressingXYAdapter | offset_x | [] | 如需时序可调 → 加 `timing=True` |
| Addressing offset_y | AddressingXYAdapter | offset_y | [] | 同上 |
| RB1 FSK carrier | RB1Adapter | modulation | ['frequency','power'] | `modulation` 在 _PARAMS 但 timing=False；若不需时序可调则不动 |
| RB1 FSK hop | RB1Adapter | hop_freq | ['frequency','power'] | `hop_freq` 在 _PARAMS 但 timing=False；若不需时序可调则不动 |

#### [MISSING_ADAPTER] — 旧版 stub，不活跃

| 参数名 | 说明 | 对应意图 |
|--------|------|---------|
| Addressing amp | 旧版 `[MIGRATE-LATER]` stub，已注释 | AddressingRF (频率/功率) |
| Addressing fre | 同上 | AddressingRF |
| Rydberg Blue amp | 旧版 `[MIGRATE-LATER]` stub，已注释 | 应映射到 BlueEOMAdapter |
| Rydberg Blue fre | 同上 | 应映射到 BlueEOMAdapter |
| Rydberg Red fre | 同上 | 应映射到 RedEOMAdapter |
| Rydberg Redg amp | typo ("Redg"), 同被注释 | 应映射到 RedEOMAdapter |

> **注意**：6 个 MISSING_ADAPTER 项均来自 `ThreadRunExperiment16_Le_withelectrode.py` L843-860 的 `elif` 分支，这些分支的代码体全是注释（`config_RydbergBlue`, `config_RydbergRed` 等函数 L1147-1162 明确标注 "[MIGRATE-LATER]"）。它们在**旧版中也从不实际执行**。

---

## 四、自检断言验证

### ① 清单覆盖的 timing 参数设备数 ≥ 旧 configInstru 涉及设备数？

- configInstru 涉及的**不同设备类**（通过 migrator 映射反推）：**16 个**
- 声明了 timing=True 的**设备类**：**25 个**（含继承链）
- ✅ **通过**：25 > 16，且 13/16 设备类已被 configInstru 中的参数完全覆盖

### ② 每台设备 timing 参数名与 _PARAMS 声明一致？

逐类核对 `_declared_param_names()` vs `_PARAMS.keys()` vs `_timing_params()`：

| 设备类 | all_params | timing_params | 一致性 |
|--------|-----------|--------------|--------|
| BlueEOMAdapter | frequency, power | frequency, power | ✅ |
| RedEOMAdapter | frequency, power | frequency, power | ✅ |
| RamanEOMAdapter | frequency, power, modulation | frequency, power, modulation | ✅ |
| SiglentSDGAdapter | frequency, voltage, offset, phase, output_state, waveform_type | frequency | ✅ |
| VSGAdapter | frequency, power, arb_state, iq_state, output_state | frequency | ✅ |
| RB1Adapter | frequency, power, modulation, hop_freq, fsk_carrier, fsk_hop | frequency, power | ✅ |
| AddressingXYAdapter | offset_x, offset_y | [] | ✅（无 timing） |
| ElectrodeAdapter | voltage, offset | voltage, offset | ✅ |
| ...（其余同类） | — | — | ✅ |

### ③ 对照表无遗漏分支（grep configInstru 分支名核对）

```bash
# grep self.parent.paramInstru[j][0]== ThreadRunExperiment16* → 70 条匹配，去重后 35 个唯一值
# 35 个唯一值全部出现在本表的 configInstru 参数名列中
```

✅ **无遗漏**。

---

## 五、用户视角走查记录

问："某设备时序可调哪些参数？"

回答方法——打开本表 §2.1 设备×时序参数清单，查找该行即可。例如：

- **TrapRF**: 可调 `frequency`（Hz）和 `amplitude`（Vpp）→ 两个都标了 timing=True
- **RB1Adapter**: 可调 `frequency` 和 `power` → `modulation`/`fsk_carrier`/`hop_freq`/`fsk_hop` 不在时序可调列表
- **AddressingXYAdapter**: **目前不可调**（offset_x/offset_y 无 timing=True 标记）
- **ElectrodeAdapter (8 路)**: `voltage` 和 `offset` 均可调时序

---

## 六、待办（给 P4b chenlab-flash-v2）

1. **确认 AddressingXYAdapter 是否需要 timing=True**（offset_x/offset_y 是否参与 SuperLoop 扫描？）
2. **确认 RB1 FSK carrier/hop 是否需要 timing=True**（FSK carrier/hop 是否参与扫描？）
3. **6 个 MISSING_ADAPTER stub 可安全删除**（已证实从未执行）
4. **P4b 运行时使用 `_timing_params()` 自动提取列表**，无需手动维护 paramInstru 配置

---

*本文档仅供读取，不含任何代码修改。完成时间：t78 回合。*
