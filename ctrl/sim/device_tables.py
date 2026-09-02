"""
sim/device_tables.py — 从适配器说明书生成 sim 引擎命令表与注册（t118 S3）
=========================================================================

替代 sim/scpi_devices.py：SCPI 命令表知识已迁入设备适配器层
（devices/adapters/protocols.py 的 PROTOCOLS 族表 + 各族 CMD_TABLE/
COMMAND_PATTERNS 声明——一条命令知识一处）。本模块只做机械转换与编排：

  - build_pattern_specs(patterns)  协议声明 dict 列表 → List[PatternSpec]
    （声明契约见 devices/adapters/protocols.py 模块 docstring；行为与原
    scpi_devices 各 *_table() 逐条等价）
  - table_for(family)              族名（= cmd_table）→ PatternSpec 列表
  - register_all_from_registry(engine, registry=None)  registry 等价设备
    （spec 带 cmd_table）注册——旧签名保留，registry 参数不再消费
  - register_3d_electrode_devices(engine)  电极 labels V000-V111 注册

注册规则（与旧 register_all_from_registry 等价）：
  - 跳过 PyDAQmx_fake / DummySerial / PulseStreamer 驱动与无 cmd_table 的 spec
  - 每台设备 state = PROTOCOLS[family]["state"]（与旧 initial_state_factory 一致）
  - meta 携带连接信息（driver/ip/port/address/channel——wiring/审计用）

构建器语义（对齐 sim.scpi_engine.Engine.write/query 的执行分支）：
  - RECORD：
      · state_key 含 {ch}/{idx} 模板 → parser 包装为 dict 写入器
        （{fmt(state_key): 值} —— 与原"parser 返 dict"行为一致）
      · state_key=None 且 parser 本身返 dict（freq_mode/eom_freq_opt 等）→ 原样
      · 其余（无模板固定 key）→ 包装为单键 dict 写入器
  - RESPOND：responder 声明（None/"const:"/"state:"/"state_int:"/callable）
    经 protocols.make_responder 转回包器（None → 读 state_key 模板键）
  - CAPTURE / LOG：原样映射
"""

from __future__ import annotations

import re as _re
from typing import Any, Dict, List, Optional

from ctrl.sim.scpi_engine import ActionKind, Engine, PatternSpec

# 协议声明源（设备说明书侧；import 失败 = 适配器包损坏，让调用方尽早暴露）
from ctrl.devices.adapters.protocols import PROTOCOLS, get_parser, make_responder

# 不进 SCPI 引擎的驱动（与旧 register_all_from_registry SKIP 语义一致）
_SKIP_DRIVERS = {"PyDAQmx_fake", "DummySerial", "PulseStreamer"}

_KIND_MAP = {
    "record": ActionKind.RECORD,
    "respond": ActionKind.RESPOND,
    "capture": ActionKind.CAPTURE,
    "log": ActionKind.LOG,
}


def _fmt_key(tpl: str, m: Any) -> str:
    """state_key 模板（{ch}/{idx}/...）→ 按 match 组格式化；缺组保持原样。"""
    groups = _re.findall(r"\{(\w+)\}", tpl)
    if not groups:
        return tpl
    try:
        return tpl.format(**{g: str(m[g]) for g in groups if g in m.re.groupindex})
    except Exception:  # noqa: BLE001
        return tpl


def _dict_writer(state_key: str, parser):
    """RECORD 模板键包装：返回 {fmt(state_key): parser(m)} 的 dict 写入器。

    parser 为 None 时值 = 匹配串首个非空组（原 engine 兜底 value 语义简化——
    本项目声明里 RECORD 均有 parser）。
    """
    if parser is None:
        def _p(m: Any) -> Dict[str, Any]:
            return {_fmt_key(state_key, m): (m.group(1) if m.lastindex else "")}
        return _p

    def _pw(m: Any) -> Dict[str, Any]:
        return {_fmt_key(state_key, m): parser(m)}
    return _pw


def build_pattern_specs(patterns: List[Dict[str, Any]]) -> List[PatternSpec]:
    """协议声明 dict 列表 → 引擎 PatternSpec 列表（与原 scpi_devices 表等价）。"""
    out: List[PatternSpec] = []
    for decl in patterns:
        pat = str(decl["pattern"])
        kind = _KIND_MAP.get(str(decl.get("kind", "record")), ActionKind.RECORD)
        sk = decl.get("state_key")
        parser = get_parser(decl.get("parser"))
        resp_decl = decl.get("responder")

        if kind == ActionKind.RECORD:
            if sk and "{" in sk:
                # 模板键：dict 写入器（state.update 语义，与原 dict-return 等价）
                out.append(PatternSpec.make(
                    pat, ActionKind.RECORD,
                    state_key=None, parser=_dict_writer(sk, parser)))
            elif parser is not None:
                # 固定键或 parser 自返 dict：按声明 state_key 原样构建。
                # parser 返 dict（freq_mode/eom_freq_opt/delay_inner 内层）时
                # state_key 必须为 None（engine 走 state.update）；单值 + 固定
                # state_key 直接写键（原表等价——原 dict-return 也是单键写）。
                out.append(PatternSpec.make(pat, ActionKind.RECORD,
                                            state_key=sk, parser=parser))
            else:
                out.append(PatternSpec.make(pat, ActionKind.RECORD, state_key=sk))
        elif kind == ActionKind.RESPOND:
            responder = make_responder(resp_decl, sk)
            out.append(PatternSpec.make(pat, ActionKind.RESPOND,
                                        state_key=sk, responder=responder))
        elif kind == ActionKind.CAPTURE:
            out.append(PatternSpec.make(
                pat, ActionKind.CAPTURE,
                capture_ext=decl.get("capture_ext", ".bin"),
                capture_field=decl.get("capture_field")))
        else:  # LOG
            out.append(PatternSpec.make(pat, ActionKind.LOG, state_key=sk))
    return out


def table_for(family: str) -> List[PatternSpec]:
    """族名（cmd_table 值）→ PatternSpec 列表。

    Raises:
        KeyError: 族名不在 PROTOCOLS（适配器声明了不存在的族）
    """
    if family not in PROTOCOLS:
        raise KeyError(
            f"cmd_table={family!r} 不在 PROTOCOLS"
            f"（可选: {sorted(PROTOCOLS)}）——适配器声明与协议表漂移"
        )
    return build_pattern_specs(PROTOCOLS[family]["patterns"])


def state_for(family: str) -> Dict[str, Any]:
    """族初始 state（与原 _CMD_TABLE_FACTORIES initial_state_factory 一致）。"""
    return dict(PROTOCOLS[family]["state"])


# -----------------------------------------------------------------------------
# 族级表函数（drop-in：与原 scpi_devices 同名同语义）
# -----------------------------------------------------------------------------

def siglent_sdg_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("siglent_sdg")


def keysight_awg_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("keysight_awg")


def dg535_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("dg535")


def keysight_eom_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("keysight_eom")


def vsg_slvs44a_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("vsg_slvs44a")


def _siglent_sdg_md_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("siglent_sdg_md")


def _addressing_xy_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("addressing_xy")


def _kdt259420_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("kdt259420")


def demo_source_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return table_for("demo_source")


# 兼容旧模块名引用（scpi_devices 时代的"命令表键名 → 工厂"）
_CMD_TABLE_FACTORIES: Dict[str, tuple] = {
    key: (lambda f=key: table_for(f), lambda f=key: state_for(f))
    for key in PROTOCOLS
}


# -----------------------------------------------------------------------------
# 注册编排（registry 等价设备 ← load_specs 说明书派生）
# -----------------------------------------------------------------------------

def _specs_with_cmd_table(specs: Optional[Dict[str, Any]] = None):
    """从 spec（缺省 load_specs）取"引擎应注册"的设备（driver 非跳过 + cmd_table 非空）。"""
    if specs is None:
        from ctrl.bridge.spec import load_specs
        specs = load_specs()
    out = []
    for spec in specs.values():
        if spec.driver in _SKIP_DRIVERS or not spec.cmd_table:
            continue
        out.append(spec)
    return out


def register_all_from_registry(engine: Engine,
                               registry: Optional[Dict[str, Any]] = None) -> None:
    """把所有 SCPI 引擎设备注册到 engine（t118：从适配器说明书派生）。

    registry 参数语义（保留签名兼容）：
      - None / 旧 JSON 形态（含 "instruments" 键的 dict）→ 从 load_specs() 派生
      - DeviceSpec dict（{name: DeviceSpec}）→ 直接用（wiring 传入，避免重复加载）

    跳过 NI_DAQ / synchroArduino / PulseStreamer（非 SCPI 驱动，同旧 SKIP）。
    """
    if isinstance(registry, dict) and "instruments" in registry:
        registry = None  # 旧 JSON 形态：不再消费，改说明书派生
    for spec in _specs_with_cmd_table(registry):
        if engine.has(spec.name):
            continue
        family = spec.cmd_table
        meta = {
            "name": spec.name,
            "driver": spec.driver,
            "cmd_table": family,
            "ip": spec.ip,
            "port": spec.port,
            "address": spec.address,
            "channel": spec.channel,
            "serial_port": spec.serial_port,
            "baudrate": spec.baudrate,
        }
        engine.register(spec.name, table_for(family), state=state_for(family),
                        meta=meta)


def register_3d_electrode_devices(engine: Engine) -> None:
    """电极 labels V000-V111 逐个注册（说明书 = electrode 模块 label 表）。"""
    from ctrl.devices.adapters.electrode import _DEFAULT_LABELS
    for label, info in _DEFAULT_LABELS.items():
        if engine.has(label):
            continue
        engine.register(
            label, table_for("siglent_sdg"), state={},
            meta={"name": label, "driver": "socket",
                  "ip": info.get("ip", ""), "port": 5025,
                  "channel": info.get("channel", ""),
                  "cmd_table": "siglent_sdg"},
        )


# -----------------------------------------------------------------------------
# 旧 helper（drop-in 兼容：自测/脚本按名调用）
# -----------------------------------------------------------------------------

def register_mw_carrier(engine: Engine) -> None:
    for name in ("MWGenerator_1", "MWGenerator_2", "MWCarrier"):
        if engine.has(name):
            continue
        engine.register(name, keysight_awg_table(),
                        state={"freq_cw_ch1": 0.0, "amp_dbm": 0.0})


def register_delay_generators(engine: Engine) -> None:
    for name in ("DelayGenerator_1", "DelayGenerator_2"):
        if engine.has(name):
            continue
        engine.register(name, dg535_table(),
                        state={"trigger_source": 1, "delays": {}})


def register_awg_voltage(engine: Engine) -> None:
    for name in ("AWG_Vx", "AWG_Vy", "AWG_Vz"):
        if engine.has(name):
            continue
        engine.register(name, keysight_awg_table(),
                        state={"freq_cw_ch1": 0.0, "amp_v": 0.0, "outp": False})


def register_awg_electrodes(engine: Engine) -> None:
    engine.register("AWG_electrodes", siglent_sdg_table(), state={})


def register_eom_devices(engine: Engine) -> None:
    for name in ("BlueEOM", "RedEOM", "RamanEOM"):
        if engine.has(name):
            continue
        engine.register(name, keysight_eom_table(),
                        state={"freq_hz": 0.0, "pow_dbm": 0.0})


def register_raman_mod_awg(engine: Engine) -> None:
    if not engine.has("RamanModAWG"):
        engine.register("RamanModAWG", siglent_sdg_table(), state={})


def register_all(engine: Engine) -> None:
    """一键注册全部 SCPI 引擎设备（registry 等价 + 电极 labels）。

    t118：等价旧 register_all 的覆盖并扩展——表/state 全部来自说明书。
    """
    register_all_from_registry(engine)
    register_3d_electrode_devices(engine)
