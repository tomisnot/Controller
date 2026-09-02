"""
devices/adapters/protocols.py — SCPI 协议命令模式声明（t118 单一事实源）

把 sim/scpi_devices.py 的命令表知识全部搬进设备适配器层：
每条命令 = {param, pattern(正则), kind(record/respond/capture/log),
           state_key(可含 {ch}/{idx} 模板), parser(解析器名:提取组),
           responder(回包器声明)}。协议按族分组（PROTOCOLS 表），
适配器族基类用 ``COMMAND_PATTERNS = PROTOCOLS["<族>"]`` 引用
（一条命令知识一处；sim 引擎构建器据此重建 PatternSpec 列表）。

声明契约（sim 侧 adapter-table 构建器消费，行为与旧表逐条等价）：
  pattern     — 正则字符串（构建时 re.compile + re.IGNORECASE，与原表一致）
  kind        — "record" / "respond" / "capture" / "log"
  state_key   — str 或 None。含模板（如 "{ch}"、"{ch}_seg{idx}"）→ 生成
                channel 字典写入器（f"key_ch{m['ch']}" 语义，与原
                dict-return 解析器等价）；固定字符串 → 直接写 state[key]。
  parser      — "解析器名[:提取组]"（组缺省 "val"；None = 无解析器）。
                解析器名见本模块 _PARSERS（纯 SCPI 数值/枚举工具，不过问设备）。
  responder   — None（默认读 state_key，回 str(st.get(key, 0.0))）|
                "const:<text>" | "state:<key>" | "state_int:<key>" |
                自包含 callable(st, m)。state:<key> 的 key 可含 {ch} 模板。
  capture_ext / capture_field — capture 类命令落盘参数（WVDT 等）。

等价性：本模块逐条转录 sim/scpi_devices.py 各 *_table()（t118 S1），
sim 侧构建器据此重建 PatternSpec；引擎行为与旧命令表逐一相同。

族名（PROTOCOLS 键）即 cmd_table 值：
  siglent_sdg / siglent_sdg_md / keysight_awg / keysight_eom / vsg_slvs44a
  / dg535 / addressing_xy / kdt259420 / demo_source
"""

from __future__ import annotations

import re as _re
from typing import Any, Callable, Dict, List, Optional, Union

# ---------------------------------------------------------------------------
# 纯 SCPI 数值/枚举解析器（自包含，不依赖 sim；供 parser 名字引用）
# ---------------------------------------------------------------------------

_FREQ_SUFFIX: Dict[str, float] = {
    "GHZ": 1e9, "MHZ": 1e6, "KHZ": 1e3, "UHZ": 1e-6, "HZ": 1.0,
}


def parse_freq(s: str) -> float:
    """FREQ 100e6 / 100MHz / 100000000Hz 都接受，返 Hz（与 scpi_engine 同语义）。

    顺序敏感：GHZ/MHZ/KHZ/UHZ 须先于 HZ（"1000UHZ" 也 endswith HZ）。
    """
    s = s.strip() if isinstance(s, str) else ""
    if not s:
        return 0.0
    s_up = s.upper()
    mul = 1.0
    for suffix, factor in [("GHZ", 1e9), ("MHZ", 1e6), ("KHZ", 1e3),
                           ("UHZ", 1e-6), ("HZ", 1.0)]:
        if s_up.endswith(suffix):
            s = s[:-len(suffix)]
            mul = factor
            break
    return float(s) * mul


def parse_voltage(s: str) -> float:
    s = s.strip() if isinstance(s, str) else ""
    return float(s) if s else 0.0


def parse_int(s: str) -> int:
    return int(float(s.strip()))


def _on_off(v: str) -> bool:
    return v in ("ON", "1")


def _on_off_true(v: str) -> bool:
    return v in ("ON", "1", "True")


def _on_off_true_lower(v: str) -> bool:
    return v.lower() in ("on", "1", "true")


# ---------------------------------------------------------------------------
# 解析器注册表：名 → fn(m, group) → 值（组缺省 "val"）
# ---------------------------------------------------------------------------
_PARSERS: Dict[str, Callable[[Any, str], Any]] = {}


def _reg(name: str) -> Callable:
    def deco(fn: Callable[[Any, str], Any]) -> Callable:
        _PARSERS[name] = fn
        return fn
    return deco


def _g(m: Any, g: str) -> Any:
    """取 match/dict 的组：re.Match 用 m[g]（组不存在返 ""），dict 用 m.get。"""
    try:
        if isinstance(m, dict):
            return m.get(g, "")
        return m[g] if g in m.re.groupindex else ""
    except Exception:  # noqa: BLE001
        return ""


def _as_groups(m: Any) -> Dict[str, Any]:
    """把 re.Match 归一为 dict（named groups → 值；未参与组 = None）。

    t118 S3：dict 风格解析器/回包器（m.get）与引擎 re.Match 的双向兼容。
    """
    if isinstance(m, dict):
        return m
    if m is None:
        return {}
    try:
        return m.groupdict()
    except Exception:  # noqa: BLE001
        return {}


def get_parser(name: Optional[str]) -> Optional[Callable[[Any], Any]]:
    """解析 "name[:group]" → callable[m] → 值（None = 名字未知/空）。

    返回的 callable 接受 re.Match 或 dict（组名为 str）；re.Match 先归一为
    dict（named groups）——dict 风格解析器（m.get）与 Match 风格通用。
    """
    if not name:
        return None
    if ":" in name:
        pname, group = name.split(":", 1)
    else:
        pname, group = name, "val"

    def _wrap(m: Any) -> Any:
        return _PARSERS[pname](_as_groups(m), group)
    return _wrap if pname in _PARSERS else None


@_reg("parse_freq")
def _p_freq(m: Any, g: str) -> float:
    return parse_freq(str(_g(m, g)))


@_reg("parse_voltage")
def _p_volt(m: Any, g: str) -> float:
    return parse_voltage(str(_g(m, g)))


@_reg("parse_int")
def _p_int(m: Any, g: str) -> int:
    return parse_int(str(_g(m, g)))


@_reg("float")
def _p_float(m: Any, g: str) -> float:
    v = _g(m, g)
    return float(v) if v is not None and v != "" else 0.0


@_reg("int")
def _p_plain_int(m: Any, g: str) -> int:
    v = _g(m, g)
    return int(v) if v is not None and v != "" else 0


@_reg("identity")
def _p_ident(m: Any, g: str) -> Any:
    return _g(m, g)


@_reg("strip")
def _p_strip(m: Any, g: str) -> str:
    return str(_g(m, g)).strip()


@_reg("on_off")
def _p_on_off(m: Any, g: str) -> bool:
    return _on_off(str(_g(m, g)))


@_reg("on_off_true")
def _p_on_off_true(m: Any, g: str) -> bool:
    return _on_off_true(str(_g(m, g)))


@_reg("on_off_true_lower")
def _p_on_off_true_lower(m: Any, g: str) -> bool:
    return _on_off_true_lower(str(_g(m, g)))


@_reg("const_true")
def _p_const_true(m: Any, g: str) -> bool:
    return True


@_reg("const_fsk")
def _p_const_fsk(m: Any, g: str) -> str:
    return "FSK"


@_reg("const_ext")
def _p_const_ext(m: Any, g: str) -> str:
    return "EXT"


@_reg("const_mdsp")
def _p_const_mdsp(m: Any, g: str) -> str:
    return "MDSP,SINE"


# ---- 特殊解析器（原表 lambda 的唯一逻辑，逐条等价转录）----
@_reg("freq_mode")
def _p_freq_mode(m: Any, g: str) -> Dict[str, float]:
    """keysight_awg SOURn:FREQ:CW|STARt|STOP|CENTer|SPAN <val>。

    与原 keysight_awg_table 第一条 parser 完全等价（mode 组缺省 ":CW"）。
    """
    mode = str(_g(m, "mode") or ":CW").upper()
    if mode.endswith("START"):
        key = "freq_start_ch"
    elif mode.endswith("STOP"):
        key = "freq_stop_ch"
    elif mode.endswith("CENTER"):
        key = "freq_center_ch"
    elif mode.endswith("SPAN"):
        key = "freq_span_ch"
    else:
        key = "freq_cw_ch"
    return {f"{key}{_g(m, 'ch')}": parse_freq(str(_g(m, g)))}


@_reg("eom_freq_opt")
def _p_eom_freq_opt(m: Dict[str, Any], g: str) -> Dict[str, float]:
    """keysight_eom SOURn:FREQ[ <val>]：有值写 freq_hz，无值返回 {}。"""
    v = m.get(g)
    return {"freq_hz": parse_freq(str(v))} if v else {}


@_reg("parse_freq_plus_hz")
def _p_freq_plus_hz(m: Dict[str, Any], g: str) -> float:
    """MDWV HFRQ,<freq>：regex 已吃单位，无单位值补 Hz（原表语义）。"""
    return parse_freq(str(m.get(g, "")) + "Hz")


@_reg("wseg_fs")
def _p_wseg_fs(m: Dict[str, Any], g: str) -> float:
    """WSEGment FS <idx>,<freq>：值带字母直接 parse，纯数字补 Hz（原表语义）。"""
    freq = str(m.get(g, ""))
    if any(c.isalpha() for c in freq):
        return parse_freq(freq)
    if freq.endswith(("MHz", "GHz", "kHz", "Hz")):
        return parse_freq(freq + "Hz")
    return parse_freq(freq)


@_reg("arp_rate")
def _p_arp_rate(m: Dict[str, Any], g: str) -> float:
    """ARB SRATe：值带字母直接 parse，纯数字补 Hz（原表语义）。"""
    freq = str(m.get(g, ""))
    if any(c.isalpha() for c in freq):
        return parse_freq(freq)
    return parse_freq(freq + "Hz")


@_reg("delay_inner")
def _p_delay_inner(m: Dict[str, Any], g: str) -> Dict[str, Any]:
    """dg535 dlay：内层 {ch, ref, delay} 字典（原表语义）。"""
    return {
        "ch": parse_int(str(m.get("ch", "0"))),
        "ref": parse_int(str(m.get("ref", "0"))),
        "delay": parse_voltage(str(m.get("delay", "0"))),
    }


# ---------------------------------------------------------------------------
# 回包器（responder）工厂：None / "const:..." / "state:..." / "state_int:..."
# ---------------------------------------------------------------------------

def make_responder(decl: Optional[Union[str, Callable[[Any, Any], str]]],
                   state_key: Optional[str]) -> Optional[Callable[[Any, Any], str]]:
    """把声明转成 responder(st, m) callable（None → 默认读 state_key）。

    decl 支持：
      None               → 默认：str(st.get(state_key, 0.0))（state_key 含
                           {ch} 模板 → 按 m 组格式化后读取）
      "const:<text>"     → 恒回 <text>
      "state:<key>"      → str(st.get(<key>, 0.0))（key 可含 {ch} 模板）
      "state_int:<key>"  → str(int(bool(st.get(<key>, False))))
      callable           → 原样（自包含回包器）
    """
    if callable(decl):
        return decl
    if isinstance(decl, str) and decl.startswith("const:"):
        text = decl[len("const:"):]
        return lambda st, m: text
    if isinstance(decl, str) and decl.startswith("state_int:"):
        key = decl[len("state_int:"):]

        def _r_int(st: Any, m: Any, _k: str = key) -> str:
            return str(int(bool(st.get(_fmt_key(_k, m), False))))
        return _r_int
    if isinstance(decl, str) and decl.startswith("state:"):
        key = decl[len("state:"):]

        def _r_state(st: Any, m: Any, _k: str = key) -> str:
            return str(st.get(_fmt_key(_k, m), 0.0))
        return _r_state
    sk = state_key or ""

    def _r_default(st: Any, m: Any, _k: str = sk) -> str:
        return str(st.get(_fmt_key(_k, m), 0.0))
    return _r_default


def _fmt_key(tpl: str, m: Any) -> str:
    """把 {ch}/{idx} 等模板键按 match 组格式化；缺组保持原样。"""
    groups = _re.findall(r"\{(\w+)\}", tpl)
    if not groups:
        return tpl
    try:
        gd = _as_groups(m)
        return tpl.format(**{g: str(gd.get(g, "")) for g in groups})
    except Exception:  # noqa: BLE001 — 格式异常时退回原模板
        return tpl


# ---------------------------------------------------------------------------
# 协议族命令表（PROTOCOLS[<族名>] = {"patterns": [...], "state": {...}}）
# ---------------------------------------------------------------------------
# 每条 pattern 声明字段：
#   param  — 关联统一参数名（说明书语义；"_" = 无参数命令）
#   其余字段见模块 docstring。顺序与原 scpi_devices 表逐条一致。

SIGLENT_SDG_PATTERNS: List[Dict[str, Any]] = [
    # ---- 写命令（record）----
    dict(param="amplitude", pattern=r"^C(?P<ch>[12]):BSWV\s+AMP,\s*(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="amp_ch{ch}", parser="parse_voltage"),
    # t41: AMP with Vpp/Vrms/dBm unit suffix (RF adapters / legacy code)
    dict(param="amplitude", pattern=(
        r"^C(?P<ch>[12]):BSWV\s+AMP,\s*(?P<val>[-+0-9.eE]+)(?P<unit>Vpp|Vrms|dBm)$"),
         kind="record", state_key="amp_ch{ch}", parser="parse_voltage"),
    dict(param="frequency", pattern=(
        r"^C(?P<ch>[12]):BSWV\s+FRQ,\s*(?P<val>[-+0-9.eE]+(?:MHz|kHz|Hz|uHz)?)$"),
         kind="record", state_key="frq_ch{ch}", parser="parse_freq"),
    dict(param="offset", pattern=r"^C(?P<ch>[12]):BSWV\s+OFST,\s*(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="ofst_ch{ch}", parser="parse_voltage"),
    dict(param="phase", pattern=r"^C(?P<ch>[12]):BSWV\s+PHSE,\s*(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="phse_ch{ch}", parser="parse_voltage"),
    dict(param="waveform_type", pattern=r"^C(?P<ch>[12]):BSWV\s+WVTP,\s*(?P<val>\w+)$",
         kind="record", state_key="wvtp_ch{ch}", parser="identity"),
    # Sweep wave (SWWV)
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+TRST,\s*(?P<val>\w+)$",
         kind="record", state_key="trst_ch{ch}", parser="identity"),
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+EDGE,\s*(?P<val>\w+)$",
         kind="record", state_key="edge_ch{ch}", parser="identity"),
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+WVTP,\s*(?P<val>\w+)$",
         kind="record", state_key="swwv_wvtp_ch{ch}", parser="identity"),
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+STATE,\s*(?P<val>\w+)$",
         kind="record", state_key="state_ch{ch}", parser="identity"),
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+TIME,\s*(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="time_ch{ch}", parser="parse_voltage"),
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+START,\s*(?P<val>[-+0-9.eE]+(?:MHz|kHz|Hz)?)$",
         kind="record", state_key="start_ch{ch}", parser="parse_freq"),
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+STOP,\s*(?P<val>[-+0-9.eE]+(?:MHz|kHz|Hz)?)$",
         kind="record", state_key="stop_ch{ch}", parser="parse_freq"),
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+SWMD,\s*(?P<val>\w+)$",
         kind="record", state_key="swmd_ch{ch}", parser="identity"),
    dict(param="sweep", pattern=r"^C(?P<ch>[12]):SWWV\s+DIR,\s*(?P<val>\w+)$",
         kind="record", state_key="dir_ch{ch}", parser="identity"),
    # Burst wave
    dict(param="burst", pattern=r"^C(?P<ch>[12]):BursTWaVe\s+STATE,\s*(?P<val>\w+)$",
         kind="record", state_key="burst_state_ch{ch}", parser="identity"),
    dict(param="burst", pattern=r"^C(?P<ch>[12]):BursTWaVe\s+TRSR,\s*(?P<val>\w+)$",
         kind="record", state_key="burst_trsr_ch{ch}", parser="identity"),
    # Wave define (WVDT) — 捕获 WAVEDATA 到 .wv.csv
    dict(param="_waveform_upload", pattern=(
        r"^C(?P<ch>[12]):WVDT\s+WVNM,(?P<name>[^,]+),FREQ,(?P<freq>[-+0-9.eE]+),"
        r"AMPL,(?P<ampl>[-+0-9.eE]+),OFST,(?P<ofst>[-+0-9.eE]+),"
        r"PHASE,(?P<phase>[-+0-9.eE]+),WAVEDATA,(?P<data>.*)$"),
         kind="capture", capture_ext=".wv.csv", capture_field="data"),
    # ARWV — 加载/激活波形
    dict(param="waveform_name", pattern=r"^C(?P<ch>[12]):ARWV\s+NAME,(?P<name>.*)$",
         kind="record", state_key="arwv_name_ch{ch}", parser="identity:name"),
    # 输出开关
    dict(param="output_state", pattern=r"^C(?P<ch>[12]):OUTP\s+(?P<val>ON|OFF|1|0)$",
         kind="record", state_key="outp_ch{ch}", parser="on_off"),
    # t41: OUTP LOAD,50 / OUTPut LOAD,50
    dict(param="_load", pattern=r"^C(?P<ch>[12]):OUTP(?:ut)?\s+LOAD,\s*(?P<val>\d+)$",
         kind="record", state_key="outp_load_ch{ch}", parser="int"),
    # IDN / 复位
    dict(param="_idn", pattern=r"^\*IDN\?$", kind="respond",
         responder="const:Siglent Technologies,SDG2042X,SDG2XCAXXXXX,1.01.01.01R1"),
    dict(param="_reset", pattern=r"^\*RST$", kind="log"),
    dict(param="_clear", pattern=r"^\*CLS$", kind="log"),
]

SIGLENT_SDG_MD_PATTERNS: List[Dict[str, Any]] = (
    list(SIGLENT_SDG_PATTERNS) + [
        # C{n}:MDWV 调制命令（RB1 / CoolmotAOM / CoolpushAOM）
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\s+DSBAM(?:\s*,(?P<extra>.*))?$",
             kind="record", state_key="mdwv_dsbam_ch{ch}", parser="const_true"),
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\s+DSBAM,SRC,EXT$",
             kind="record", state_key="mdwv_dsbam_src_ch{ch}", parser="const_ext"),
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\s+FSK$",
             kind="record", state_key="mdwv_mode_ch{ch}", parser="const_fsk"),
        dict(param="hop_freq", pattern=r"^C(?P<ch>[12]):MDWV\s+HFRQ,(?P<freq>[0-9.eE+]+)$",
             kind="record", state_key="mdwv_hfrq_ch{ch}", parser="parse_freq_plus_hz:freq"),
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\s+FSK_SRC,EXT$",
             kind="record", state_key="mdwv_fsk_src_ch{ch}", parser="const_ext"),
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\s+STATE,(?P<state>ON|OFF|1|0)$",
             kind="record", state_key="mdwv_state_ch{ch}", parser="on_off:state"),
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\s+AM,MDSP,SINE$",
             kind="record", state_key="mdwv_am_ch{ch}", parser="const_mdsp"),
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\s+AM,(?P<type>\w+)$",
             kind="record", state_key="mdwv_am_type_ch{ch}", parser="identity:type"),
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\s+STATE\?$",
             kind="respond", state_key="mdwv_state_ch{ch}", responder="state_int:mdwv_state_ch{ch}"),
        dict(param="modulation", pattern=r"^C(?P<ch>[12]):MDWV\?$",
             kind="respond", responder="const:1"),
    ]
)

# ---- Keysight AWG（SOURce*/OUTPut* 体系）：VSG SLVS44A、MW、AWG_Vx/Vy/Vz ----
KEYSIGHT_AWG_PATTERNS: List[Dict[str, Any]] = [
    # 频率（CW/起始/终止/中心/跨度）— mode 组驱动 key
    dict(param="frequency", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ(?:uency)?(?P<mode>:?CW|:?STARt|:?STOP|:?CENTer|:?SPAN)?"
        r"\s+(?P<val>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?)$"),
         kind="record", state_key=None, parser="freq_mode"),
    # 频率（无 mode 简化形式）
    dict(param="frequency", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ(?:uency)?\s+(?P<val>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?)$"),
         kind="record", state_key="freq_cw_ch{ch}", parser="parse_freq"),
    # 功率
    dict(param="power", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):POWer(?::LEVel)?(?::IMMediate)?(?::AMPlitude)?\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="pow_ch{ch}", parser="parse_voltage"),
    # 相位（PHAS 缩写兼容）
    dict(param="phase", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):PHASe?(?:\s+(?P<val>[-+0-9.eE]+))?(?:\s+DEG)?$"),
         kind="record", state_key="phase_ch{ch}", parser="float"),
    # 输出开关
    dict(param="output_state", pattern=r"^:?OUTP(?:ut)?(?P<ch>\d+):STATe\s+(?P<state>ON|OFF|1|0)$",
         kind="record", state_key="outp_ch{ch}", parser="on_off:state"),
    # VOLTage 模式（AWG_V* 电压型 — 单位 mV 原值）
    dict(param="voltage_offset", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):VOLTag(?:e)?:OFFSet\s+(?P<val>[-+0-9.eE]+)(?:\s*(?P<unit>mV|V))?$"),
         kind="record", state_key="offset_mv_ch{ch}", parser="float"),
    dict(param="voltage", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):VOLTag(?:e)?:LEVel:IMMediate:AMPLitude\s+(?P<val>[-+0-9.eE]+)(?:\s*(?P<unit>mV|V))?$"),
         kind="record", state_key="ampl_mv_ch{ch}", parser="float"),
    dict(param="voltage", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):VOLTag(?:e)?:AMPLitude\s+(?P<val>[-+0-9.eE]+)(?:\s*(?P<unit>mV|V))?$"),
         kind="record", state_key="ampl_mv_ch{ch}", parser="float"),
    # 函数（波形类型）
    dict(param="waveform_type", pattern=r"^:?SOUR(?:ce)?(?P<ch>\d+):FUNC(?:tion)?\s+(?P<func>\w+)$",
         kind="record", state_key="func_ch{ch}", parser="identity:func"),
    # Sweep
    dict(param="sweep", pattern=r"^:?SOUR(?:ce)?(?P<ch>\d+):SWEep:STATe\s+(?P<state>ON|OFF|1|0)$",
         kind="record", state_key="sweep_state_ch{ch}", parser="on_off:state"),
    dict(param="sweep", pattern=r"^:?SOUR(?:ce)?(?P<ch>\d+):SWEep:TIME\s+(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="sweep_time_ch{ch}", parser="parse_voltage"),
    # ---- BB ARBitrary（含通道号 / 全局双版本）----
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WAVeform:SELect\s+\"(?P<path>[^\"]+)\"$"),
         kind="record", state_key="bb_waveform_ch{ch}", parser="identity:path"),
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?:BB:ARBitrary:WAVeform:SELect\s+\"(?P<path>[^\"]+)\"$"),
         kind="record", state_key="bb_waveform", parser="identity:path"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:SEQuence\s+(?P<val>\w+)$"),
         kind="record", state_key="bb_trig_seq_ch{ch}", parser="identity"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:SEQuence\s+(?P<val>\w+)$"),
         kind="record", state_key="bb_trig_seq", parser="identity"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:SLENgth\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_trig_slen_ch{ch}", parser="parse_int"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:SLENgth\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_trig_slen", parser="parse_int"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:SOURce\s+(?P<val>\w+)$"),
         kind="record", state_key="bb_trig_src_ch{ch}", parser="identity"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:SOURce\s+(?P<val>\w+)$"),
         kind="record", state_key="bb_trig_src", parser="identity"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:EXTernal:SYNChronize:OUTPut\s+(?P<val>ON|OFF|1|0)$"),
         kind="record", state_key="bb_trig_sync_out_ch{ch}", parser="on_off"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:EXTernal:SYNChronize:OUTPut\s+(?P<val>ON|OFF|1|0)$"),
         kind="record", state_key="bb_trig_sync_out", parser="on_off"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:EXTernal:DELay\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_trig_ext_delay_ch{ch}", parser="parse_voltage"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:EXTernal:DELay\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_trig_ext_delay", parser="parse_voltage"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:TRIGger:EXTernal:INHibit\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_trig_ext_inhibit_ch{ch}", parser="parse_voltage"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:EXTernal:INHibit\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_trig_ext_inhibit", parser="parse_voltage"),
    dict(param="arb_state", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:STATe\s+(?P<val>ON|OFF|1|0)$"),
         kind="record", state_key="bb_state_ch{ch}", parser="on_off"),
    dict(param="arb_state", pattern=(
        r"^:?SOUR(?:ce)?:BB:ARBitrary:STATe\s+(?P<val>ON|OFF|1|0)$"),
         kind="record", state_key="bb_state", parser="on_off"),
    # ---- WSEGment（Sinolink SLVS44A）----
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:OFILe\s+(?P<path>.+)$"),
         kind="record", state_key="bb_wseg_file_ch{ch}", parser="strip:path"),
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:STATe\s+(?P<val>ON|OFF|1|0)$"),
         kind="record", state_key="bb_wseg_state_ch{ch}", parser="on_off"),
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:NEW\s+(?P<path>.+)$"),
         kind="record", state_key="bb_wseg_new_ch{ch}", parser="strip:path"),
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:SEGMent:APPend\s+(?P<path>.+)$"),
         kind="record", state_key="bb_wseg_append_ch{ch}", parser="strip:path"),
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:FS\s+(?P<idx>\d+)\s*,\s*(?P<freq>[-+0-9.eE]+)(?:kHz|Hz|Mhz|GHz)?$"),
         kind="record", state_key="bb_wseg_fs_ch{ch}_seg{idx}", parser="wseg_fs:freq"),
    dict(param="_wseg", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:CONFigure:LEVel:MODEUNCH$"),
         kind="log", state_key="bb_wseg_level_mode"),
    dict(param="_wseg", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:TRIGger:SMODe\s+(?P<mode>\w+)$"),
         kind="record", state_key="bb_wseg_trig_mode_ch{ch}", parser="identity:mode"),
    dict(param="_wseg", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:NEXT:\s+(?P<n>\d+)$"),
         kind="record", state_key="bb_wseg_next_ch{ch}", parser="int:n"),
    dict(param="_wseg", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARBitrary:WSEGment:NEXT:SOURce\s+\w+$"),
         kind="log", state_key="bb_wseg_next_src"),
    dict(param="phase", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:POFFset\s+(?P<phase>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_poffset_ch{ch}", parser="float:phase"),
    dict(param="phase", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:POFFset,\s*(?P<phase>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_poffset_ch{ch}", parser="float:phase"),
    dict(param="arb_state", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:SWITCH\s+(?P<val>ON|OFF|1|0|True|False)$"),
         kind="record", state_key="bb_switch_ch{ch}", parser="on_off_true"),
    dict(param="arb_state", pattern=(
        r"^:?SOUR(?:ce)?:BB:SWITCH\s+(?P<val>ON|OFF|1|0|True|False)$"),
         kind="record", state_key="bb_switch", parser="on_off_true"),
    # KSWVSG02 ARB 短写命令
    dict(param="arb_state", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:SWITCH\s+(?P<val>ON|OFF|1|0|True|False)$"),
         kind="record", state_key="bb_arp_switch_ch{ch}", parser="on_off_true"),
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:TYPE\s+(?P<type>\w+)$"),
         kind="record", state_key="bb_arp_type_ch{ch}", parser="identity:type"),
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:SINgle:FILE\s+(?P<path>.+)$"),
         kind="record", state_key="bb_arp_single_file_ch{ch}", parser="strip:path"),
    dict(param="waveform_name", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:SRATe:VALue\s+(?P<freq>[-+0-9.eE]+)(?:Hz|kHz|MHz|GHz)?$"),
         kind="record", state_key="bb_arp_rate_ch{ch}", parser="arp_rate:freq"),
    dict(param="arb_state", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:LOAD\s+(?P<val>ON|OFF|1|0|true|false|True|False)$"),
         kind="record", state_key="bb_arp_load_ch{ch}", parser="on_off_true_lower"),
    dict(param="power", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:ARB:RMSLEVEL:VAlue\s+(?P<val>[-+0-9.eE]+)(?:dBFS)?$"),
         kind="record", state_key="bb_arp_rms_ch{ch}", parser="float"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:TRIGger:MODE\s+(?P<mode>\w+)$"),
         kind="record", state_key="bb_trig_mode_ch{ch}", parser="identity:mode"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:TRIGger:SOURce\s+(?P<src>\w+)$"),
         kind="record", state_key="bb_trig_src_ch{ch}", parser="identity:src"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:TRIGger:EXTernal:POLARity\s+(?P<poly>\w+)$"),
         kind="record", state_key="bb_trig_polarity_ch{ch}", parser="identity:poly"),
    dict(param="trigger", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):BB:TRIGger:EXTernal:DELAY:VALue\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="bb_trig_extdelay_ch{ch}", parser="float"),
    # ---- query 类 ----
    dict(param="_trig_ptime", pattern=r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:PTIMe\?$",
         kind="respond", responder="const:0"),
    dict(param="frequency", pattern=r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ(?:uency)?:CW\?$",
         kind="respond", state_key="freq_cw_ch{ch}", responder="state:freq_cw_ch{ch}"),
    dict(param="frequency", pattern=r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ:CW\?$",
         kind="respond", state_key="freq_cw_ch{ch}", responder="state:freq_cw_ch{ch}"),
    dict(param="frequency", pattern=r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQuency\?$",
         kind="respond", state_key="freq_cw_ch{ch}", responder="state:freq_cw_ch{ch}"),
    dict(param="frequency", pattern=r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ\?$",
         kind="respond", state_key="freq_cw_ch{ch}", responder="state:freq_cw_ch{ch}"),
    dict(param="_trig_ptime", pattern=r"^:?SOUR(?:ce)?:BB:ARBitrary:TRIGger:PTIMe\?$",
         kind="respond", responder="const:0"),
]

# VSG SLVS44A：与原 vsg_slvs44a_table 等价（= keysight_awg 内容）
VSG_SLVS44A_PATTERNS: List[Dict[str, Any]] = list(KEYSIGHT_AWG_PATTERNS)

# ---- Keysight EOM（Blue/Red/Raman EOM）----
KEYSIGHT_EOM_PATTERNS: List[Dict[str, Any]] = [
    # SOURn:FREQ[ <val>]（可选值）
    dict(param="frequency", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):FREQ(?:uency)?(?:\s+(?P<val>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?))?$"),
         kind="record", state_key=None, parser="eom_freq_opt"),
    # 简写 FREQ <val>
    dict(param="frequency", pattern=r"^:?(?P<cmd>FREQ)\s+(?P<val>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?)$",
         kind="record", state_key="freq_hz", parser="parse_freq"),
    # SOURn:POWer[...] <val>
    dict(param="power", pattern=(
        r"^:?SOUR(?:ce)?(?P<ch>\d+):POWer(?::LEVel)?(?::IMMediate)?(?::AMPlitude)?\s+(?P<val>[-+0-9.eE]+)$"),
         kind="record", state_key="pow_dbm", parser="parse_voltage"),
    # 简写 POW
    dict(param="power", pattern=r"^:?(?P<cmd>POW)\s+(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="pow_dbm", parser="parse_voltage"),
    # 输出开关（完整/简写三形态）
    dict(param="output_state", pattern=r"^:?OUTP(?:ut)?(?P<ch>\d+):STATe\s+(?P<val>ON|OFF|1|0)$",
         kind="record", state_key="outp_ch{ch}", parser="on_off"),
    dict(param="output_state", pattern=r"^:?OUTP(?:ut)?(?P<ch>\d+)\s+(?P<val>ON|OFF|1|0)$",
         kind="record", state_key="outp_ch{ch}", parser="on_off"),
    dict(param="output_state", pattern=r"^OUTP(?P<ch>\d+)\s+(?P<val>ON|OFF|1|0)$",
         kind="record", state_key="outp_ch{ch}", parser="on_off"),
    dict(param="output_state", pattern=r"^OUTP\s+(?P<val>ON|OFF|1|0)$",
         kind="record", state_key="outp", parser="on_off"),
    # query 类
    dict(param="frequency", pattern=r"^:FREQ:CW\?$",
         kind="respond", state_key="freq_hz", responder="state:freq_hz"),
    dict(param="frequency", pattern=r"^:FREQ\?$",
         kind="respond", state_key="freq_hz", responder="state:freq_hz"),
    dict(param="frequency", pattern=r"^FREQ\?$",
         kind="respond", state_key="freq_hz", responder="state:freq_hz"),
    dict(param="power", pattern=r"^:POW\?$",
         kind="respond", state_key="pow_dbm", responder="state:pow_dbm"),
    dict(param="power", pattern=r"^POW\?$",
         kind="respond", state_key="pow_dbm", responder="state:pow_dbm"),
]

# ---- DG（SRS DG535）：tsrc / dlay / ext ----
DG535_PATTERNS: List[Dict[str, Any]] = [
    dict(param="trigger_source", pattern=r"^tsrc\s+(?P<val>\d+)$",
         kind="record", state_key="trigger_source", parser="parse_int"),
    dict(param="delay", pattern=r"^dlay\s+(?P<ch>\d+),(?P<ref>\d+),(?P<delay>[-+0-9.eE]+)$",
         kind="record", state_key="delay_ch{ch}", parser="delay_inner"),
    dict(param="ext", pattern=r"^ext\s+(?P<val>\w+)$",
         kind="record", state_key="ext", parser="identity"),
]

# ---- Addressing（非 SCPI 自定义协议）：XADJUST / YADJUST ----
ADDRESSING_XY_PATTERNS: List[Dict[str, Any]] = [
    dict(param="offset_x", pattern=r"^XADJUST,(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="trap_x", parser="float"),
    dict(param="offset_y", pattern=r"^YADJUST,(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="trap_y", parser="float"),
    # catch-all：任何其他命令都 log（防未记录命令崩溃）
    dict(param="_catchall", pattern=r"^(?P<cmd>.+)$",
         kind="log", state_key=None),
]

# ---- Freezing Pulse KDT259420（串口协议）----
KDT259420_PATTERNS: List[Dict[str, Any]] = [
    dict(param="frequency", pattern=r"^:FREQ\s+(?P<val>[0-9.eE+]+)$",
         kind="record", state_key="freq_khz", parser="float"),
    dict(param="power", pattern=r"^:POW\s+(?P<val>[-+0-9.eE]+)$",
         kind="record", state_key="power", parser="float"),
    dict(param="_idn", pattern=r"^\*IDN\?$",
         kind="respond", responder="const:KDT,KDT259420,1.0,SIM"),
]

# ---- DemoSource（t117 演示信号源）----
DEMO_SOURCE_PATTERNS: List[Dict[str, Any]] = [
    dict(param="frequency", pattern=r"^FREQ\s+(?P<val>[-+0-9.eE]+(?:Hz|kHz|MHz|GHz)?)$",
         kind="record", state_key="freq_hz", parser="parse_freq"),
    dict(param="power", pattern=r"^POW\s+(?P<val>[-+0-9.eE]+)(?:dBm)?$",
         kind="record", state_key="pow_dbm", parser="parse_voltage"),
    dict(param="_idn", pattern=r"^\*IDN\?$",
         kind="respond", responder="const:DemoSource,DS-2000,SN-DEMO-001,1.0"),
    dict(param="_reset", pattern=r"^\*RST$", kind="log"),
    dict(param="_clear", pattern=r"^\*CLS$", kind="log"),
]


# ---------------------------------------------------------------------------
# PROTOCOLS 表：族名（= cmd_table）→ {"patterns", "state"}
# ---------------------------------------------------------------------------
# 初始 state 与原 _CMD_TABLE_FACTORIES 的 initial_state_factory 等价。
PROTOCOLS: Dict[str, Dict[str, Any]] = {
    "siglent_sdg":   {"patterns": SIGLENT_SDG_PATTERNS,   "state": {}},
    "siglent_sdg_md": {"patterns": SIGLENT_SDG_MD_PATTERNS, "state": {}},
    "keysight_awg":  {"patterns": KEYSIGHT_AWG_PATTERNS,
                      "state": {"freq_cw_ch1": 0.0, "pow_ch1": 0.0, "outp_ch1": False}},
    "keysight_eom":  {"patterns": KEYSIGHT_EOM_PATTERNS,
                      "state": {"freq_hz": 0.0, "pow_dbm": 0.0, "outp_ch1": False}},
    "vsg_slvs44a":   {"patterns": VSG_SLVS44A_PATTERNS,
                      "state": {"freq_cw_ch1": 0.0}},
    "dg535":         {"patterns": DG535_PATTERNS,
                      "state": {"trigger_source": 1, "delays": {}}},
    "addressing_xy": {"patterns": ADDRESSING_XY_PATTERNS, "state": {}},
    "kdt259420":     {"patterns": KDT259420_PATTERNS,     "state": {}},
    "demo_source":   {"patterns": DEMO_SOURCE_PATTERNS,   "state": {}},
}