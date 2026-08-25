"""
scpi_devices
============

按项目实际 SCPI 调用面（grep ThreadRunExperiment16_Le_withelectrode.py +
AWGpanel_v*/newAWG_control_*/VSG_* 的 .write/.query 字符串）构建的
设备命令表。**不**凭空发明未使用的 SCPI 命令。

覆盖的设备族：
- **Generic MW** (SMM100A / MWGenerator_1/2 / MWCarrier)：SOURce*:FREQ/POW/PHAS/...
- **Keysight AWG 33xxx** (AWG_Vx/Vy/Vz, 3D 电极 AWG, VSG SLVS44A)：
  SOURce*:FUNC/FREQ/SWEep/VOLT/POW/OUTPut*/...
- **Siglent SDG** (SDG2042X, 3D 电极 SDG)：C1:BSWV/C1:SWWV/C1:WVDT/C1:ARWV/C1:OUTP
- **DG** (DelayGenerator_1/2, SRS DG535)：tsrc / dlay
- **VSG SLVS44A**：FREQ/POW/OUTP/...
- **AWG_electrodes 3D** (SDG2042X C1/C2 channel pair)
- **EOM** (Blue/Red/Raman EOM via 5025 socket)：FREQ?/POW? 通用
- **RamanModAWG** (SDG2042X)

约定：所有命令在 `Engine.write` / `Engine.query` 时**强制**去除尾部
\\r 与空白；规则 pattern 用 `^...$` 包裹；解析失败不抛、记 warn。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from .scpi_engine import (
    ActionKind, Engine, PatternSpec,
    parse_freq, parse_voltage, parse_int,
)


# -----------------------------------------------------------------------------
# 通用 helper
# -----------------------------------------------------------------------------
def _r(pattern: str, flags: int = 0) -> re.Pattern:
    return re.compile(pattern, flags=flags)


# -----------------------------------------------------------------------------
# Keysight AWG (SOURce*/OUTPut* 体系) — 覆盖 VSG SLVS44A、AWG_Vx/Vy/Vz
# -----------------------------------------------------------------------------
def keysight_awg_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    """VSG SLVS44A / 33xxx 系列通用。"""
    s = state or {}
    return [
        # 频率（CW / 起始 / 终止 / 中心 / 跨度）— parser 返 dict，按 mode 写不同 key
        # t13: SOUR(?:ce)? — 兼容 SOUR1 (项目主用) 与 SOURce1 (老代码)
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ(?:uency)?(?P<mode>:?CW|:?STARt|:?STOP|:?CENTer|:?SPAN)?\s+(?P<val>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {
                             # t13: re.IGNORECASE 使 mode 可能全大写，.upper() 归一化
                             (("freq_cw_ch" if (m["mode"] or ":CW").upper().endswith("CW") else
                               "freq_start_ch" if (m["mode"] or "").upper().endswith("START") else
                               "freq_stop_ch" if (m["mode"] or "").upper().endswith("STOP") else
                               "freq_center_ch" if (m["mode"] or "").upper().endswith("CENTER") else
                               "freq_span_ch" if (m["mode"] or "").upper().endswith("SPAN") else
                               "freq_cw_ch") + str(m["ch"])): parse_freq(m["val"])
                         }),
        # 频率（无 mode 简化形式）— 兼容 SOUR1: / SOURce1:
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ(?:uency)?\s+(?P<val>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"freq_cw_ch{m['ch']}": parse_freq(m["val"])}),
        # 功率
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):POWer(?::LEVel)?(?::IMMediate)?(?::AMPlitude)?\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"pow_ch{m['ch']}": parse_voltage(m["val"])}),
        # 相位 — 兼容 PHAS / PHASe（AWGpanel_v8/v9 用 PHAS 缩写）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):PHASe?(?:\s+(?P<val>[-+0-9.eE]+))?(?:\s+DEG)?$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"phase_ch{m['ch']}": parse_voltage(m["val"]) if m["val"] else 0.0}),
        # 输出开关 — 兼容 OUTPut:STATe / OUTP:STATe（AOM 实际用 OUTP）
        PatternSpec.make(r"^:?OUTP(?:ut)?(?P<ch>\d+):STATe\s+(?P<state>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"outp_ch{m['ch']}": m["state"] in ("ON", "1")}),
        # ---- t12: VOLTage 模式（AWG_V* 电压型 — 单位 mV） ----
        # 注：项目用缩写 `SOUR1` / `SOUR2`（不带 ce），regex 用 SOUR(?:ce)? 同时兼容
        # 单位语义：state 存**用户给的原始数值**（mV 原值），key 后缀显式 _mv 避免歧义
        # OFFSet：项目实际命令 `SOUR1:VOLTage:OFFSet 163 mV`（带 mV 后缀）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):VOLTag(?:e)?:OFFSet\s+(?P<val>[-+0-9.eE]+)(?:\s*(?P<unit>mV|V))?$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"offset_mv_ch{m['ch']}": float(m["val"])}),
        # AMPLitude 完整路径：:VOLTage:LEVel:IMMediate:AMPLitude {val} [mV|V]
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):VOLTag(?:e)?:LEVel:IMMediate:AMPLitude\s+(?P<val>[-+0-9.eE]+)(?:\s*(?P<unit>mV|V))?$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"ampl_mv_ch{m['ch']}": float(m["val"])}),
        # AMPLitude 简写：:VOLTage:AMPLitude {val} [mV|V]
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):VOLTag(?:e)?:AMPLitude\s+(?P<val>[-+0-9.eE]+)(?:\s*(?P<unit>mV|V))?$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"ampl_mv_ch{m['ch']}": float(m["val"])}),
        # 函数（波形类型）— 兼容 FUNCtion 完整 + FUNC 缩写
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):FUNC(?:tion)?\s+(?P<func>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"func_ch{m['ch']}": m["func"]}),
        # Sweep 开关 / 时长 / 起始 / 终止 — 兼容 SWEep / SWE 缩写（AWGpanel_v6/v8/v9 实际用 SWEep）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):SWEep:STATe\s+(?P<state>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"sweep_state_ch{m['ch']}": m["state"] in ("ON", "1")}),
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):SWEep:TIME\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"sweep_time_ch{m['ch']}": parse_voltage(m["val"])}),
        # ---------------------------------------------------------------------------
        # BB Arbitrary waveform — 含通道号版本（t23：Sinolink SLVS44A / KSWVSG02）
        # ---------------------------------------------------------------------------
        # 通用原则：(?P<ch>\d+)? 匹配可选通道号；带通道的写 state_ch{ch}，无通道的写全局 state_key
        # ---- WAVeform:SELect ----
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WAVeform:SELect\s+\"(?P<path>[^\"]+)\"$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_waveform_ch{m['ch']}": m["path"]}),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:WAVeform:SELect\s+\"(?P<path>[^\"]+)\"$",
                         ActionKind.RECORD,
                         state_key="bb_waveform",
                         parser=lambda m: m["path"]),
        # ---- TRIGger:SEQuence / :SLENgth / :SOURce ----
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:SEQuence\s+(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_seq_ch{m['ch']}": m["val"]}),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:SEQuence\s+(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key="bb_trig_seq",
                         parser=lambda m: m["val"]),
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:SLENgth\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_slen_ch{m['ch']}": parse_int(m["val"])}),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:SLENgth\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key="bb_trig_slen",
                         parser=lambda m: parse_int(m["val"])),
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:SOURce\s+(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_src_ch{m['ch']}": m["val"]}),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:SOURce\s+(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key="bb_trig_src",
                         parser=lambda m: m["val"]),
        # ---- TRIGger:EXTernal:SYNChronize:OUTPut / DELay / INHibit ----
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:EXTernal:SYNChronize:OUTPut\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_sync_out_ch{m['ch']}": m["val"] in ("ON", "1")}),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:EXTernal:SYNChronize:OUTPut\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key="bb_trig_sync_out",
                         parser=lambda m: m["val"] in ("ON", "1")),
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:EXTernal:DELay\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_ext_delay_ch{m['ch']}": parse_voltage(m["val"])}),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:EXTernal:DELay\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key="bb_trig_ext_delay",
                         parser=lambda m: parse_voltage(m["val"])),
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:EXTernal:INHibit\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_ext_inhibit_ch{m['ch']}": parse_voltage(m["val"])}),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:EXTernal:INHibit\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key="bb_trig_ext_inhibit",
                         parser=lambda m: parse_voltage(m["val"])),
        # ---- STATe ----
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:STATe\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_state_ch{m['ch']}": m["val"] in ("ON", "1")}),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:STATe\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key="bb_state",
                         parser=lambda m: m["val"] in ("ON", "1")),
        # ---------------------------------------------------------------------------
        # t23：新增 Sinolink SLVS44A WSEGment 命令（带通道号）
        # ---------------------------------------------------------------------------
        # OFILe — 加载 binary list（.bin）到 arbitrary buffer
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:OFILe\s+(?P<path>.+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_wseg_file_ch{m['ch']}": m["path"].strip()}),
        # WSEGment:STATe — 片段使能
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:STATe\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_wseg_state_ch{m['ch']}": m["val"] in ("ON", "1")}),
        # WSEGment:CONfigure:NEW — 创建新片段
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:NEW\s+(?P<path>.+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_wseg_new_ch{m['ch']}": m["path"].strip()}),
        # WSEGment:CONfigure:SEGMent:APPend — 追加波形片段
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:SEGMent:APPend\s+(?P<path>.+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_wseg_append_ch{m['ch']}": m["path"].strip()}),
        # WSEGment:CONfigure:FS <idx>,<freq> — 设定片段时钟频率
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:FS\s+(?P<idx>\d+)\s*,\s*(?P<freq>[-+0-9.eE]+)(?:kHz|Hz|Mhz|GHz)?$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_wseg_fs_ch{m['ch']}_seg{m['idx']}": parse_freq(m["freq"]) if not m["freq"].endswith(("MHz","GHz","kHz","Hz")) else parse_freq(m["freq"] + "Hz")} if not any(c.isalpha() for c in m["freq"]) else {f"bb_wseg_fs_ch{m['ch']}_seg{m['idx']}": parse_freq(m["freq"])}),
        # WSEGment:CONfigure:LEVel:MODEUNCH — 电平模式未定义（信息性）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:LEVel:MODEUNCH$",
                         ActionKind.LOG,
                         state_key="bb_wseg_level_mode"),
        # WSEGment:TRIGger:SMODe SAME — 触发模式相同
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:TRIGger:SMODe\s+(?P<mode>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_wseg_trig_mode_ch{m['ch']}": m["mode"]}),
        # WSEGment:NEXT: <n> — 选择第 n 个片段
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:NEXT:\s+(?P<n>\d+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_wseg_next_ch{m['ch']}": int(m["n"])}),
        # WSEGment:NEXT:SOURce NSEGM — 下一段源
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:NEXT:SOURce\s+\w+$",
                         ActionKind.LOG,
                         state_key="bb_wseg_next_src"),
        # POFFset <phase> — 相位偏移（Sinolink SLVS44A 专有）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:POFFset\s+(?P<phase>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_poffset_ch{m['ch']}": float(m["phase"])}),
        # POFFset,<phase>（逗号分隔无空格）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:POFFset,\s*(?P<phase>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_poffset_ch{m['ch']}": float(m["phase"])}),
        # BB SWITCH — 带通道号版
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:SWITCH\s+(?P<val>ON|OFF|1|0|True|False)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_switch_ch{m['ch']}": m["val"] in ("ON", "1", "True")}),
        # BB SWITCH — 无通道号全局版
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:SWITCH\s+(?P<val>ON|OFF|1|0|True|False)$",
                         ActionKind.RECORD,
                         state_key="bb_switch",
                         parser=lambda m: m["val"] in ("ON", "1", "True")),
        # ---------------------------------------------------------------------------
        # t23：新增 KSWVSG02 ARB 短写命令（带通道号）
        # ---------------------------------------------------------------------------
        # ARB:SWITCH — KSWVSG02 用 ARB 而非 ARBitrary
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:SWITCH\s+(?P<val>ON|OFF|1|0|True|False)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_arp_switch_ch{m['ch']}": m["val"] in ("ON", "1", "True")}),
        # ARB:TYPE — 波形类型
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:TYPE\s+(?P<type>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_arp_type_ch{m['ch']}": m["type"]}),
        # ARB:SINgle:FILE — 单次文件路径
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:SINgle:FILE\s+(?P<path>.+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_arp_single_file_ch{m['ch']}": m["path"].strip()}),
        # ARB:SRATe:VALue — 采样率
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:SRATe:VALue\s+(?P<freq>[-+0-9.eE]+)(?:Hz|kHz|MHz|GHz)?$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_arp_rate_ch{m['ch']}": parse_freq(m["freq"]) if not any(c.isalpha() for c in m["freq"]) else parse_freq(m["freq"] + "Hz")} if not any(c.isalpha() for c in m["freq"]) else {f"bb_arp_rate_ch{m['ch']}": parse_freq(m["freq"])}),
        # ARB:LOAD — 加载（兼容 true/false/True/False/ON/OFF）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:LOAD\s+(?P<val>ON|OFF|1|0|true|false|True|False)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_arp_load_ch{m['ch']}": m["val"].lower() in ("on", "1", "true")}),
        # ARB:RMSLEVEL:VAlue — RMS 电平
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:RMSLEVEL:VAlue\s+(?P<val>[-+0-9.eE]+)(?:dBFS)?$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_arp_rms_ch{m['ch']}": float(m["val"])}),
        # TRIGger:MODE — 触发模式
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:TRIGger:MODE\s+(?P<mode>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_mode_ch{m['ch']}": m["mode"]}),
        # TRIGger:SOURce — 触发源
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:TRIGger:SOURce\s+(?P<src>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_src_ch{m['ch']}": m["src"]}),
        # TRIGger:EXTernal:POLARity — 触发极性
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:TRIGger:EXTernal:POLARity\s+(?P<poly>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_polarity_ch{m['ch']}": m["poly"]}),
        # TRIGger:EXTernal:DELAY:VALue — 触发延迟值
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:TRIGger:EXTernal:DELAY:VALue\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"bb_trig_extdelay_ch{m['ch']}": float(m["val"])}),
        # query — bb_trig:PTIme?（无通道号版，回归覆盖）
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:PTIMe\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: "0"),
        # query 类 — 兼容 SOUR1:FREQ? / SOURce1:FREQ? / SOUR1:FREQ:CW?
        # 注意：SCPI 中 FREQ? 是 FREQuency? 的标准缩写，所以两种形式都要支持
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ(?:uency)?:CW\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get(f"freq_cw_ch{m['ch']}", 0.0))),
        # FREQ:CW? 无 uency 缩写形式
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ:CW\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get(f"freq_cw_ch{m['ch']}", 0.0))),
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQuency\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get(f"freq_cw_ch{m['ch']}", 0.0))),
        # FREQ? 无 uency 缩写形式（SCPI 标准允许）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get(f"freq_cw_ch{m['ch']}", 0.0))),
        PatternSpec.make(r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:PTIMe\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: "0"),
    ]


# -----------------------------------------------------------------------------
# Siglent SDG (C1:BSWV / C1:SWWV / C1:WVDT / C1:ARWV / C1:OUTP) 体系
# -----------------------------------------------------------------------------
def siglent_sdg_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    s = state or {}
    return [
        # Basic wave (BSWV) — parser 返 dict，写入 state[<key>_ch<n>]
        PatternSpec.make(r"^C(?P<ch>[12]):BSWV\s+AMP,\s*(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"amp_ch{m['ch']}": parse_voltage(m["val"])}),
        PatternSpec.make(r"^C(?P<ch>[12]):BSWV\s+FRQ,\s*(?P<val>[-+0-9.eE]+(?:MHz|kHz|Hz|uHz)?)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"frq_ch{m['ch']}": parse_freq(m["val"])}),
        PatternSpec.make(r"^C(?P<ch>[12]):BSWV\s+OFST,\s*(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"ofst_ch{m['ch']}": parse_voltage(m["val"])}),
        PatternSpec.make(r"^C(?P<ch>[12]):BSWV\s+PHSE,\s*(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"phse_ch{m['ch']}": parse_voltage(m["val"])}),
        PatternSpec.make(r"^C(?P<ch>[12]):BSWV\s+WVTP,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"wvtp_ch{m['ch']}": m["val"]}),
        # Sweep wave (SWWV)
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+TRST,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"trst_ch{m['ch']}": m["val"]}),
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+EDGE,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"edge_ch{m['ch']}": m["val"]}),
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+WVTP,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"swwv_wvtp_ch{m['ch']}": m["val"]}),
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+STATE,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"state_ch{m['ch']}": m["val"]}),
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+TIME,\s*(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"time_ch{m['ch']}": parse_voltage(m["val"])}),
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+START,\s*(?P<val>[-+0-9.eE]+(?:MHz|kHz|Hz)?)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"start_ch{m['ch']}": parse_freq(m["val"])}),
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+STOP,\s*(?P<val>[-+0-9.eE]+(?:MHz|kHz|Hz)?)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"stop_ch{m['ch']}": parse_freq(m["val"])}),
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+SWMD,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"swmd_ch{m['ch']}": m["val"]}),
        PatternSpec.make(r"^C(?P<ch>[12]):SWWV\s+DIR,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"dir_ch{m['ch']}": m["val"]}),
        # Burst wave
        PatternSpec.make(r"^C(?P<ch>[12]):BursTWaVe\s+STATE,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"burst_state_ch{m['ch']}": m["val"]}),
        PatternSpec.make(r"^C(?P<ch>[12]):BursTWaVe\s+TRSR,\s*(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"burst_trsr_ch{m['ch']}": m["val"]}),
        # Wave define (WVDT) — 捕获 WAVEDATA 字段
        PatternSpec.make(r"^C(?P<ch>[12]):WVDT\s+WVNM,(?P<name>[^,]+),FREQ,(?P<freq>[-+0-9.eE]+),AMPL,(?P<ampl>[-+0-9.eE]+),OFST,(?P<ofst>[-+0-9.eE]+),PHASE,(?P<phase>[-+0-9.eE]+),WAVEDATA,(?P<data>.*)$",
                         ActionKind.CAPTURE,
                         capture_ext=".wv.csv",
                         capture_field="data"),
        # ARWV — 加载/激活波形
        PatternSpec.make(r"^C(?P<ch>[12]):ARWV\s+NAME,(?P<name>.*)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"arwv_name_ch{m['ch']}": m["name"]}),
        # 输出开关
        PatternSpec.make(r"^C(?P<ch>[12]):OUTP\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"outp_ch{m['ch']}": m["val"] in ("ON", "1")}),
        # IDN
        PatternSpec.make(r"^\*IDN\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: "Siglent Technologies,SDG2042X,SDG2XCAXXXXX,1.01.01.01R1"),
        # Reset/clear
        PatternSpec.make(r"^\*RST$", ActionKind.LOG),
        PatternSpec.make(r"^\*CLS$", ActionKind.LOG),
    ]


# -----------------------------------------------------------------------------
# DG (SRS DG535) — tsrc / dlay
# -----------------------------------------------------------------------------
def dg535_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return [
        # tsrc {trigger_source}
        PatternSpec.make(r"^tsrc\s+(?P<val>\d+)$",
                         ActionKind.RECORD,
                         state_key="trigger_source",
                         parser=lambda m: parse_int(m["val"])),
        # dlay {ch},{ref},{delay}e-9
        PatternSpec.make(r"^dlay\s+(?P<ch>\d+),(?P<ref>\d+),(?P<delay>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"delay_ch{m['ch']}": {
                             "ch": parse_int(m["ch"]),
                             "ref": parse_int(m["ref"]),
                             "delay": parse_voltage(m["delay"]),
                         }}),
        # ext
        PatternSpec.make(r"^ext\s+(?P<val>\w+)$",
                         ActionKind.RECORD,
                         state_key="ext",
                         parser=lambda m: m["val"]),
    ]


# -----------------------------------------------------------------------------
# 通用 EOM (Keysight 8163A / 等) — FREQ?/POW? 路由
# -----------------------------------------------------------------------------
def keysight_eom_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return [
        # SOURce*:FREQuency 形式（t13: 兼容 SOUR1 / SOURce1）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ(?:uency)?(?:\s+(?P<val>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?))?$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"freq_hz": parse_freq(m["val"])} if m["val"] else {}),
        # 简写 FREQ 1420e6
        PatternSpec.make(r"^:?(?P<cmd>FREQ)\s+(?P<val>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?)$",
                         ActionKind.RECORD,
                         state_key="freq_hz",
                         parser=lambda m: parse_freq(m["val"])),
        # 功率（t13: 兼容 SOUR1 / SOURce1）
        PatternSpec.make(r"^:?SOUR(?:ce)?(?P<ch>\d+):POWer(?::LEVel)?(?::IMMediate)?(?::AMPlitude)?\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"pow_dbm": parse_voltage(m["val"])}),
        # 简写 POW
        PatternSpec.make(r"^:?(?P<cmd>POW)\s+(?P<val>[-+0-9.eE]+)$",
                         ActionKind.RECORD,
                         state_key="pow_dbm",
                         parser=lambda m: parse_voltage(m["val"])),
        # 输出开关（含 :STATe 完整形式 + 简写 OUTPn/OUTP ON/OFF）
        PatternSpec.make(r"^:?OUTP(?:ut)?(?P<ch>\d+):STATe\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"outp_ch{m['ch']}": m["val"] in ("ON", "1")}),
        PatternSpec.make(r"^:?OUTP(?:ut)?(?P<ch>\d+)\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"outp_ch{m['ch']}": m["val"] in ("ON", "1")}),
        PatternSpec.make(r"^OUTP(?P<ch>\d+)\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key=None,
                         parser=lambda m: {f"outp_ch{m['ch']}": m["val"] in ("ON", "1")}),
        PatternSpec.make(r"^OUTP\s+(?P<val>ON|OFF|1|0)$",
                         ActionKind.RECORD,
                         state_key="outp",
                         parser=lambda m: m["val"] in ("ON", "1")),
        # query 类
        PatternSpec.make(r"^:FREQ:CW\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get("freq_hz", 0.0))),
        PatternSpec.make(r"^:FREQ\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get("freq_hz", 0.0))),
        PatternSpec.make(r"^FREQ\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get("freq_hz", 0.0))),
        PatternSpec.make(r"^:POW\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get("pow_dbm", 0.0))),
        PatternSpec.make(r"^POW\?$",
                         ActionKind.RESPOND,
                         responder=lambda st, m: str(st.get("pow_dbm", 0.0))),
    ]


# -----------------------------------------------------------------------------
# VSG SLVS44A：与 Keysight AWG 类似但用 5025 socket；命令集子集
# -----------------------------------------------------------------------------
def vsg_slvs44a_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return keysight_awg_table(state)


# -----------------------------------------------------------------------------
# 高阶 helper：注册 15 台仪器到 Engine（对齐 instrument_registry.json）
# -----------------------------------------------------------------------------
#
# cmd_table → factory 映射（B8 修复：cmd_table 字段优先于 scpi_family）
# 维护约定：instrument_registry.json 中每台仪器的 `cmd_table` 字段值
# 必须是下表 key 之一；不识别则走 fallback（按 scpi_family 推断）。
#
_CMD_TABLE_FACTORIES: Dict[str, tuple] = {
    # key            -> (table_factory, initial_state_factory)
    "keysight_awg":  (keysight_awg_table, lambda: {"freq_cw_ch1": 0.0, "pow_ch1": 0.0, "outp_ch1": False}),
    "keysight_eom":  (keysight_eom_table, lambda: {"freq_hz": 0.0, "pow_dbm": 0.0, "outp_ch1": False}),
    "siglent_sdg":   (siglent_sdg_table,  lambda: {}),
    "dg535":         (dg535_table,        lambda: {"trigger_source": 1, "delays": {}}),
    "vsg_slvs44a":   (vsg_slvs44a_table,  lambda: {"freq_cw_ch1": 0.0}),
}


def _resolve_table_and_state(name: str, info: Dict[str, Any]) -> tuple:
    """根据 cmd_table 字段（优先）或 scpi_family 字段（兜底）选表 + 初始 state。

    返回 (table: List[PatternSpec], initial: dict) 元组。
    未匹配时走 keysight_eom_table 兜底。
    """
    # 1) 优先：cmd_table 显式声明
    cmd_table_key = info.get("cmd_table")
    if cmd_table_key:
        entry = _CMD_TABLE_FACTORIES.get(cmd_table_key)
        if entry is not None:
            return entry[0](), entry[1]()
        # 未知 key：记 warning 但不抛（避免坏一个 device 拖垮整批）
        # 走 fallback

    # 2) 兜底：按 scpi_family 推断
    family = info.get("scpi_family", "").upper()
    if family in ("KEYSIGHT",):
        return keysight_eom_table(), {"freq_hz": 0.0, "pow_dbm": 0.0, "outp_ch1": False}
    if family in ("SDG2042X",):
        return siglent_sdg_table(), {}
    if "VSG" in name.upper() or "SLVS44A" in family:
        return vsg_slvs44a_table(), {"freq_cw_ch1": 0.0}
    if family in ("DG535",):  # 兼容旧版 registry（无 cmd_table 字段时）
        return dg535_table(), {"trigger_source": 1, "delays": {}}

    # 3) 最后兜底：通用 EOM
    return keysight_eom_table(), {"freq_hz": 0.0}


def register_all_from_registry(engine: Engine, registry: Dict[str, Any]) -> None:
    """根据 t2 建的 instrument_registry.json 把 15 台仪器全部注册到 engine。

    registry: dict 形态（从 JSON 加载）；instruments 字段是 15 台设备。
    **NI_DAQ 和 Arduino 不注册**（走 PyDAQmx fake / DummySerial）。

    B8 修复（2025-08）：选表逻辑改为 **cmd_table 字段优先** —— 若
    instrument_registry.json 的某台仪器显式写了 `cmd_table: "keysight_awg"`,
    则强制用 keysight_awg_table 而不是按 scpi_family 推断。fallback 仍按
    scpi_family 走，保留向后兼容。
    """
    SKIP_NAMES = {"NI_DAQ", "Arduino"}
    instruments = registry.get("instruments", {})
    for name, info in instruments.items():
        if name in SKIP_NAMES:
            continue
        if engine.has(name):
            continue
        table, initial = _resolve_table_and_state(name, info)
        engine.register(name, table, state=initial, meta=info)


def register_mw_carrier(engine: Engine) -> None:
    """MW 三件套：MWGenerator_1/2 (GPIB::23/24) + MWCarrier (GPIB::19)"""
    for name in ("MWGenerator_1", "MWGenerator_2", "MWCarrier"):
        if engine.has(name):
            continue
        engine.register(name, keysight_awg_table(),
                        state={"freq_cw_ch1": 0.0, "amp_dbm": 0.0})


def register_delay_generators(engine: Engine) -> None:
    """DelayGenerator_1/2 (GPIB::2/5) — DG535 协议"""
    for name in ("DelayGenerator_1", "DelayGenerator_2"):
        if engine.has(name):
            continue
        engine.register(name, dg535_table(),
                        state={"trigger_source": 1, "delays": {}})


def register_awg_voltage(engine: Engine) -> None:
    """AWG_Vx / AWG_Vy / AWG_Vz (GPIB0::10 / USB0::0x0957::0x2C07) — 电压型 AWG"""
    for name in ("AWG_Vx", "AWG_Vy", "AWG_Vz"):
        if engine.has(name):
            continue
        engine.register(name, keysight_awg_table(),
                        state={"freq_cw_ch1": 0.0, "amp_v": 0.0, "outp": False})


def register_awg_electrodes(engine: Engine) -> None:
    """AWG_electrodes (3D 8xSDG2042X) — Siglent SDG"""
    engine.register("AWG_electrodes", siglent_sdg_table(), state={})


def register_3d_electrode_devices(engine: Engine) -> None:
    """3D 电极 8 个独立 SDG2042X (V000..V111) — 每台独立 Siglent"""
    for label in ("V000", "V001", "V010", "V011", "V100", "V101", "V110", "V111"):
        if engine.has(label):
            continue
        engine.register(label, siglent_sdg_table(), state={})


def register_eom_devices(engine: Engine) -> None:
    """BlueEOM/RedEOM/RamanEOM (192.168.1.19/.45/.16) — Keysight EOM"""
    for name in ("BlueEOM", "RedEOM", "RamanEOM"):
        if engine.has(name):
            continue
        engine.register(name, keysight_eom_table(),
                        state={"freq_hz": 0.0, "pow_dbm": 0.0})


def register_raman_mod_awg(engine: Engine) -> None:
    engine.register("RamanModAWG", siglent_sdg_table(), state={})


def register_all(engine: Engine) -> None:
    """一键注册所有 15 台仪器（默认 dummy state）。"""
    register_mw_carrier(engine)
    register_delay_generators(engine)
    register_awg_voltage(engine)
    register_awg_electrodes(engine)
    register_3d_electrode_devices(engine)
    register_eom_devices(engine)
    register_raman_mod_awg(engine)
