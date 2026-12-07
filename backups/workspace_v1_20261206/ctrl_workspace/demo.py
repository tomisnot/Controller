"""A demo document shaped like a real run: three timing scopes and every device.

The numbers are the ones in the reference backup
(``params/Calibrations/spectrum_addressing_night_20230920_1``): 39 steps and their
durations, 24 DO + 8 AO channels, 16 delay-generator edges, a PulseStreamer
sequence, ten instrument setpoints and six waveform task files.

What is *not* from the archive: the 24 DO / 8 AO channel names. The archive stores
levels only, so these names are the physical roles each line drives, taken from the
instrument registry (``ctrl/devices/retired`` and ``instrument_registry.json``).
They are for reading the picture, not for loading a run.

This is a fixture: it is not a saved experiment and must not be loaded as one, and it
is not an orchestration. See ``docs/gui/frontend_requirements.md`` §5.
"""

from __future__ import annotations

from .contracts import (
    CELL_HOLD, EDGES, END_BOUND, END_EXPLICIT, END_OPEN, GRID, PREEMPT_PAUSE, TIMING,
)
from .document import Block, CanvasDocument, Channel, Parameter
from ctrl.device_manager.model import DeviceSpec

from .timing import declarations_from_specs, plan_scopes, scope_id_for

MS = 1e6
US = 1e3
NS = 1.0

# Declarations, not literals: each device says what it is. A scope says which role it
# nests into; a device says which role times it. Swapping instruments changes this
# table only - the canvas and the document never learn a model name.
DECLARATIONS = (
    DeviceSpec("ni6534", "DAQ 步骤序列", "ni_daq", settings=
                      {"timing": {"role": "grid", "resolution_ns": US,
                                  "span_ns": 419_628_000.0, "channels": 32,
                                  "trigger": "Detector 触发盒 的 'e' 沿 → 触发盒 → PFI6/7"}}),
    DeviceSpec("dg_a", "DG535 (A)", "dg535_a", settings=
                      {"timing": {"role": "dg_a", "resolution_ns": 1.0,
                                  "span_ns": 21_000.0, "parent_role": "grid", "kind": "edges",
                                  "channels": 8}}),
    DeviceSpec("dg_b", "DG535 (B)", "dg535_b", settings=
                      {"timing": {"role": "dg_b", "resolution_ns": 1.0,
                                  "span_ns": 21_000.0, "parent_role": "grid", "kind": "edges",
                                  "channels": 8}}),
    DeviceSpec("pulser", "PulseStreamer 8/2", "pulse_streamer", settings=
                      {"timing": {"role": "ps", "resolution_ns": 1.0,
                                  "span_ns": 6750.0, "parent_role": "grid", "kind": "edges",
                                  "channels": 4}}),
    DeviceSpec("awg_ch1", "蓝光 AWG", "awg_ch1", settings=
                      {"timed_by": "dg_a"}),
    DeviceSpec("awg_ch2", "红光 AWG", "awg_ch2", settings=
                      {"timed_by": "dg_a"}),
    DeviceSpec("vsg", "VSG", "vsg_sinolink", settings={"timed_by": "dg_a"}),
    DeviceSpec("aom420", "420 EOM 驱动", "red_eom", settings={"timed_by": "ps"}),
    DeviceSpec("aom1013", "1013 AOM 驱动", "op_rf", settings={"timed_by": "ps"}),
)
_ORDERED, TIMED_BY, ROOTS = plan_scopes(declarations_from_specs(DECLARATIONS))
SCOPE = {device.timing.role: scope_id_for(device.timing.role) for device, decl in _ORDERED}


# The 39 step durations and names of the archive, in µs.
STEP_US = [200, 30000, 20000, 60000, 20000, 90000, 20000, 2100, 2000, 200, 10000, 4,
           30000, 10000, 40000, 8000, 1, 100, 101, 0, 0, 100, 1, 5000, 20000, 18, 1,
           1000, 1, 1, 25000, 2000, 2000, 200, 20000, 200, 200, 1000, 200]
STEP_NAMES = ["MOT load", "MOT off", "Init Image", "Assembler", "Init Image1", "Assembler2",
              "Image2", "new", "new", "Comp-on", "MOT cool", "initialize_Bz", "rotate_Bz",
              "Pumping", "RSBC1", "Wait_Raman", "RSBC2", "Wait_Raman", "RSBC3", "opt_pump",
              "Mod_freq", "Spectro", "init_Bx", "Rot_Bx", "CC", "Trig_exp", "Experiment",
              "prep ovula", "ovula", "blue deexc", "CCoff", "Push out", "wait_trap",
              "Ramp_up_trap", "Recap", "new", "new", "fly", "Complete"]
TOTAL_NS = sum(STEP_US) * US

# Physical roles of the 24 digital lines, in harness order.
DO_CHANNELS = [
    ("do_mot", "MOT 光", "#c0392b"),
    ("do_repump", "泵浦光", "#b5a017"),
    ("do_image", "成像光", "#1f6fd0"),
    ("do_push", "推离光", "#8a55c9"),
    ("do_raman_repump", "拉曼泵浦", "#b8478f"),
    ("do_op", "光泵浦", "#5f9b2e"),
    ("do_trap840", "840 陷阱", "#178a7c"),
    ("do_tweezer", "移动镊子", "#0e8f96"),
    ("do_rb1", "RB1", "#1c93b5"),
    ("do_rb2", "RB2", "#4b58c9"),
    ("do_rb3", "RB3", "#6b7785"),
    ("do_ryd_red", "里德堡红", "#b8478f"),
    ("do_ryd_blue", "里德堡蓝", "#1f6fd0"),
    ("do_aom420", "AOM 420", "#5f9b2e"),
    ("do_aom1013", "AOM 1013", "#3f9b4a"),
    ("do_mw", "微波开关", "#c47f1a"),
    ("do_eom_blue", "蓝 EOM 门", "#c0392b"),
    ("do_eom_red", "红 EOM 门", "#b5a017"),
    ("do_camera", "相机触发", "#b8478f"),
    ("do_shutter", "快门", "#6b7785"),
    ("do_electrode_en", "电极使能", "#178a7c"),
    ("do_pumpback", "反抽", "#8a55c9"),
    ("do_comp_coil", "补偿线圈", "#1c93b5"),
    ("do_spare", "备用 DO23", "#8b97a5"),
]
AO_CHANNELS = [
    ("ao_coil_x", "MOT 线圈 X", "#3f9b4a"),
    ("ao_coil_y", "MOT 线圈 Y", "#1f9fd0"),
    ("ao_coil_z", "MOT 线圈 Z", "#4b58c9"),
    ("ao_push", "推离场", "#1f6fd0"),
    ("ao_elec_x", "电极 X", "#178a7c"),
    ("ao_elec_y", "电极 Y", "#0e8f96"),
    ("ao_elec_z", "电极 Z", "#3f9b4a"),
    ("ao_comp", "补偿场", "#8a55c9"),
]

# Which steps each digital line is on. Ranges are step indices into STEP_NAMES.
DO_ON = {
    "do_mot": [(0, 1), (4, 5), (6, 7), (9, 10), (36, 37), (38, 39)],
    "do_repump": [(8, 31)],
    "do_image": [(2, 3), (6, 7), (21, 22), (30, 31), (34, 35)],
    "do_push": [(3, 4), (5, 6), (31, 32)],
    "do_raman_repump": [(12, 19)],
    "do_op": [(13, 14), (19, 20)],
    "do_trap840": [(33, 38)],
    "do_tweezer": [(24, 26)],
    "do_rb1": [(14, 15)],
    "do_rb2": [(16, 17)],
    "do_rb3": [(18, 19)],
    "do_ryd_red": [(24, 27)],
    "do_ryd_blue": [(25, 26)],
    "do_aom420": [(15, 19), (28, 29)],
    "do_aom1013": [(22, 25)],
    "do_mw": [(20, 21), (22, 24)],
    "do_eom_blue": [(17, 18)],
    "do_eom_red": [(27, 28)],
    "do_camera": [(21, 22), (30, 31)],
    "do_shutter": [(0, 2), (34, 36)],
    "do_electrode_en": [(3, 39)],
    "do_pumpback": [(31, 33)],
    "do_comp_coil": [(10, 12)],
}
AO_VALUES = {
    "ao_coil_x": (3.5, 1.2), "ao_coil_y": (0.0, 0.4), "ao_coil_z": (0.8, 0.2),
    "ao_push": (0.0, 1.5), "ao_elec_x": (0.0, 3.5), "ao_elec_y": (0.0, 3.5),
    "ao_elec_z": (0.0, 11.0), "ao_comp": (0.0, 0.6),
}


def _parameter(key, label, unit, value, **kwargs):
    return Parameter(key=key, label=label, unit=unit, value=value, **kwargs)


def _steps_for(channel_id, values, fallback=0.0):
    """39 values for one channel: on-intervals expanded, otherwise the fallback."""
    steps = []
    for index in range(len(STEP_NAMES)):
        value = fallback
        for start, end in values.get(channel_id, ()):
            if start <= index < end:
                value = 1.0
        steps.append({"value": value, "mode": CELL_HOLD})
    return steps


def _grid(channel_id, name, colour, unit="", values=None, fallback=0.0):
    return Channel(id=channel_id, name=name, kind=GRID, unit=unit, color=colour,
                   steps=_steps_for(channel_id, values or {}, fallback),
                   durations_ns=[value * US for value in STEP_US])


def _channel_blocks(channel, scope_id, span_ns):
    """One block per wake-up: a device switched six times is six blocks."""
    runs = []
    at = 0.0
    for duration, step in zip(channel.durations_ns, channel.steps):
        value = step.get("value", channel.initial)
        if runs and runs[-1]["value"] == value and abs(runs[-1]["end"] - at) < 1e-9:
            runs[-1]["end"] = at + duration
        else:
            runs.append({"start": at, "end": at + duration, "value": value})
        at += duration
    device_id = f"dev_{channel.id}"
    starts = [run for run in runs
              if run["value"] != channel.initial and run["end"] - run["start"] > 0]
    blocks = []
    for index, run in enumerate(starts):
        blocks.append(Block(
            f"{device_id}#{index + 1}", channel.name, "software",
            device=f"{scope_id} line {channel.number}", device_id=device_id,
            parent=scope_id, start_ns=run["start"],
            duration_ns=run["end"] - run["start"], end=END_EXPLICIT,
            value=run["value"], color=channel.color,
            summary=f"{channel.name} · 接 {channel.id}"))
    if blocks:
        channel.device_id = device_id
    return blocks


def _vsg_parameters():
    """The task's whole parameter surface, not a "常用 5 个" summary."""
    values = [
        _parameter("carrier", "载频", "MHz", 16742.45, minimum=1000, maximum=40000,
                   desired=16742.45, observed=16742.45, observed_at="11:58:02", stale=True),
        _parameter("power", "功率", "dBm", -10.5, minimum=-120, maximum=20,
                   desired=-10.5, observed=-10.5, observed_at="11:58:02", stale=True),
        _parameter("ext_delay", "外部延时", "µs", 6.0, minimum=0, maximum=100),
        _parameter("trigger_edge", "触发沿", "", "上升", choices=("上升", "下降")),
        _parameter("n_pulses", "脉冲数", "", 6, minimum=1, maximum=12),
    ]
    for index in range(1, 7):
        values.extend([
            _parameter(f"pulse{index}_width", f"脉冲 {index} 宽", "ns", 26.0 + index,
                       minimum=1, maximum=1000),
            _parameter(f"pulse{index}_detuning", f"脉冲 {index} 失谐", "MHz", 5.0 - index,
                       minimum=-100, maximum=100),
            _parameter(f"pulse{index}_amp", f"脉冲 {index} 幅度", "", 0.8, minimum=0,
                       maximum=2),
            _parameter(f"pulse{index}_phase", f"脉冲 {index} 相位", "°", 0.0,
                       minimum=-360, maximum=360),
            _parameter(f"pulse{index}_ramp", f"脉冲 {index} 斜率", "MHz/µs", 0.0,
                       minimum=-50, maximum=50),
        ])
    values.extend([
        _parameter("chirp_total", "总啁啾", "MHz", 0.0, minimum=-200, maximum=200,
                   formula="Σ 脉冲失谐"),
        _parameter("envelope", "包络", "", "方", choices=("方", "高斯", "三角")),
        _parameter("iq_gain", "IQ 增益", "", 1.0, minimum=0, maximum=2),
        _parameter("iq_skew", "IQ 偏斜", "ns", 0.0, minimum=-5, maximum=5),
        _parameter("blank_after", "尾部静默", "µs", 2.0, minimum=0, maximum=100),
    ])
    return values


def _edge(channel_id, name, colour, at_ns=None, ref="", delay_ns=0.0):
    return Channel(id=channel_id, name=name, kind=EDGES, color=colour,
                   at_ns=at_ns, ref_channel=ref, delay_ns=delay_ns)


def _vsg_recipe():
    """The task as the waveform editor shows it: a segment tree, not a flat row list."""
    groups = []
    for index in range(1, 7):
        groups.append({
            "name": f"脉冲 {index}",
            "kind": "高斯",
            "summary": f"σ {26 + index} ns · Δ {5 - index:+g} MHz · 幅度 0.8",
            "span_pct": 12,
        })
    return {"top": "任务「六高斯脉冲 + 失谐」", "groups": groups,
            "globals": "外部触发 · IQ 调制开 · 尾部静默 2 µs"}


def _scope(block_id, name, controller, start_ns, span_ns, resolution_ns, *, parent="",
           trigger_source="", trigger_note="", channels=(), color="#1c93b5",
           summary="", y=0.0):
    return Block(block_id, name, TIMING, device=controller, start_ns=start_ns,
                 duration_ns=span_ns, end=END_EXPLICIT, resolution_ns=resolution_ns,
                 parent=parent, trigger_source=trigger_source,
                 trigger_note=trigger_note, channels=list(channels), color=color,
                 summary=summary, y=y)


def demo_document():
    """The fixture: a root µs scope with a delay-generator and a pulser scope inside."""
    document = CanvasDocument(name="里德堡激发（真实规模演示）", axis_ns=TOTAL_NS)

    # ---- the µs scope: the DAQ plays all 39 steps -------------------------- #
    channels = [_grid(channel_id, name, colour, values=DO_ON)
                for channel_id, name, colour in DO_CHANNELS]
    for channel_id, name, colour in AO_CHANNELS:
        low, high = AO_VALUES[channel_id]
        channels.append(Channel(
            id=channel_id, name=name, kind=GRID, unit="V", color=colour,
            steps=[{"value": high if 22 <= index < 32 else low, "mode": CELL_HOLD}
                   for index in range(len(STEP_NAMES))],
            durations_ns=[value * US for value in STEP_US]))
    # One device per line: the DAQ's own devices sit inside its frame, each wired to
    # the line that switches it and carrying that line's segments.
    for channel in channels:
        document.blocks.extend(_channel_blocks(channel, SCOPE["grid"], TOTAL_NS))

    # ---- the ns scope inside it: two delay generators ---------------------- #
    dg_channels = [
        _edge("trig_schlag", "trig_schlag_box", "#4b58c9", at_ns=5000.0),
        _edge("trig_vsg", "trig_VSG_IQ", "#1c93b5", at_ns=0.0),
        _edge("red_blue", "red_blue_AWG", "#b8478f", ref="trig_schlag", delay_ns=-2100.0),
        _edge("switch_420", "Switch_rf_AOM_420", "#8a55c9", ref="trig_schlag", delay_ns=1500.0),
        _edge("switch_1013", "Switch_rf_AOM_1013", "#3f9b4a", ref="switch_420", delay_ns=700.0),
        _edge("ryd_blue", "Rydberg_blue_AOM", "#1f6fd0", ref="trig_schlag", delay_ns=2200.0),
        _edge("ryd_red", "Rydberg_red_AOM", "#c0392b", ref="ryd_blue", delay_ns=600.0),
        _edge("mw_switch", "MW_switch", "#c47f1a", ref="trig_schlag", delay_ns=300.0),
    ]
    dg_b_channels = [
        _edge("b_eom_blue", "EOM_blue_gate", "#c0392b", at_ns=1200.0),
        _edge("b_eom_red", "EOM_red_gate", "#b5a017", ref="b_eom_blue", delay_ns=800.0),
        _edge("b_camera", "camera_trigger", "#b8478f", at_ns=4200.0),
        _edge("b_detector", "detector_e", "#c47f1a", at_ns=200.0),
        _edge("b_shutter_open", "shutter_open", "#6b7785", at_ns=0.0),
        _edge("b_shutter_close", "shutter_close", "#6b7785", ref="b_shutter_open",
              delay_ns=16600.0),
        _edge("b_spare_a", "spare_A", "#8b97a5", at_ns=0.0),
        _edge("b_spare_b", "spare_B", "#8b97a5", at_ns=0.0),
    ]
    ps_channels = [
        _edge("eom_420", "EOM 420", "#5f9b2e", at_ns=100.0),
        _edge("aom_1013", "AOM 1013", "#3f9b4a", ref="eom_420", delay_ns=750.0),
        _edge("ps_trig_cam", "camera_expose", "#b8478f", ref="aom_1013", delay_ns=1200.0),
        _edge("ps_end", "seq_end", "#6b7785", ref="ps_trig_cam", delay_ns=4500.0),
    ]
    # Every scope is built from its declaration: role, kind, span, resolution,
    # parent role and trigger all come from the device, not from this function.
    channels_by_role = {"grid": channels, "dg_a": dg_channels,
                        "dg_b": dg_b_channels, "ps": ps_channels}
    start_ms = {"grid": 0.0, "dg_a": 129.901 * MS, "dg_b": 129.901 * MS,
                "ps": 130.0 * MS}
    # No common time axis exists: a scope starts when something triggers it. The
    # arrows on the canvas are these entries, nothing else.
    TRIGGER_SOURCE = {
        "grid": [{"source": "detector", "note": "触发盒 'e' 沿 → PFI6/7"}],
        "dg_a": [{"source": SCOPE["grid"], "note": "第 12 步 rotate_Bz"}],
        "dg_b": [{"source": SCOPE["grid"], "note": "第 12 步 rotate_Bz"}],
        "ps": [{"source": SCOPE["dg_a"], "note": "EOM_420 沿"}],
    }
    trigger_text = {"dg_a": "DAQ 第 12 步 rotate_Bz 开始",
                    "dg_b": "DAQ 第 12 步 rotate_Bz 开始",
                    "ps": "DG 的 EOM_420 沿"}
    for device, declaration in _ORDERED:
        role = declaration.role
        parent_id = SCOPE.get(declaration.parent_role, "") if declaration.parent_role else ""
        document.blocks.append(Block(
            SCOPE[role], device.label, TIMING, device=device.driver,
            start_ns=start_ms.get(role, 0.0), duration_ns=declaration.span_ns,
            end=END_EXPLICIT, resolution_ns=declaration.resolution_ns,
            parent=parent_id, trigger_source=declaration.trigger or trigger_text.get(role, ""),
            triggers=(TRIGGER_SOURCE[role] if role in TRIGGER_SOURCE else ()),
            channels=channels_by_role.get(role, []),
            color={"grid": "#1c93b5", "dg_a": "#c47f1a", "dg_b": "#b8478f",
                   "ps": "#5f9b2e"}.get(role, "#6b7785"),
            summary=f"{declaration.channels} 个通道 · 由设备声明"))

    # ---- devices timed by the ns scopes ------------------------------------ #
    document.blocks.append(Block(
        "awg_blue", "蓝光 AWG", "waveform", device="AWGGenerator CH1",
        color="#1f6fd0", parent=SCOPE["dg_a"], start_ns=0.0, duration_ns=12 * US,
        end=END_EXPLICIT, task="高斯 v2", task_version="2", y=0.0,
        summary="任务「高斯 v2」：稳态段 + 高斯段",
        recipe={"top": "任务「高斯 v2」",
                "groups": [{"name": "稳态段", "kind": "恒定", "summary": "110 MHz · 1.1 V", "span_pct": 20},
                           {"name": "高斯段", "kind": "高斯", "summary": "σ 0.28 µs · 中心 1.04 µs", "span_pct": 60}],
                "globals": "光移 0 MHz"},
        parameters=[
            _parameter("steady_freq", "稳态频率", "MHz", 110.0, minimum=1, maximum=500,
                       desired=110.0, observed=110.0, observed_at="12:03:10"),
            _parameter("amplitude", "幅度", "V", 1.10, minimum=0, maximum=2,
                       desired=1.10, observed=1.10, observed_at="12:03:10"),
            _parameter("sigma", "σ", "µs", 0.28, minimum=0.01, maximum=10),
            _parameter("center", "中心", "µs", 1.04, minimum=0, maximum=100),
            _parameter("light_shift", "光移", "MHz", 0.0, minimum=-10, maximum=10),
        ]))
    document.blocks.append(Block(
        "awg_red", "红光 AWG", "waveform", device="AWGGenerator CH2",
        color="#b8478f", parent=SCOPE["dg_a"], start_ns=2.0 * US, duration_ns=15 * US,
        end=END_EXPLICIT, task="高斯 + 去激发 v10", task_version="10", y=1.0,
        recipe={"top": "任务「高斯 + 去激发 v10」",
                "groups": [{"name": "高斯段", "kind": "高斯", "summary": "15 µs 窗 · 0.42 V", "span_pct": 40},
                           {"name": "去激发段", "kind": "方", "summary": "比值 1.0", "span_pct": 50}],
                "globals": "105 MHz · 外部触发"},
        parameters=[
            _parameter("steady_freq", "稳态频率", "MHz", 105.0, minimum=1, maximum=500,
                       desired=105.0, observed=105.0, observed_at="12:03:10"),
            _parameter("amplitude", "幅度", "V", 0.42, minimum=0, maximum=2,
                       desired=0.42, observed=0.42, observed_at="12:03:10"),
            _parameter("deexc_ratio", "去激发比", "", 1.0, minimum=0, maximum=2),
        ]))
    document.blocks.append(Block(
        "vsg", "VSG", "waveform", device="VSG_SinolinkSLVS44A",
        color="#8a55c9", parent=SCOPE["dg_a"], start_ns=5.0 * US, duration_ns=1.0 * US,
        end=END_EXPLICIT, task="六高斯脉冲 + 失谐 v12", task_version="12", y=2.0,
        summary="任务「六高斯脉冲 + 失谐」：6 组，每组 5 个参数",
        recipe=_vsg_recipe(),
        parameters=_vsg_parameters()[:6]))
    document.blocks.append(Block(
        "aom420_drv", "420 EOM 驱动", "software", device="RedEOM",
        color="#5f9b2e", parent=SCOPE["ps"], start_ns=0.0, duration_ns=6.75 * US,
        end=END_EXPLICIT, y=0.0,
        parameters=[
            _parameter("frequency", "频率", "MHz", 335.0, minimum=1, maximum=6000,
                       desired=335.0, observed=335.0, observed_at="11:58:02"),
            _parameter("power", "功率", "dBm", -9.0, minimum=-120, maximum=20,
                       desired=-9.0, observed=-9.0, observed_at="11:58:02"),
        ]))
    document.blocks.append(Block(
        "aom1013_drv", "1013 AOM 驱动", "software", device="OpticalPumpingRF",
        color="#3f9b4a", parent=SCOPE["ps"], start_ns=0.85 * US, duration_ns=5.9 * US,
        end=END_EXPLICIT, y=1.0,
        parameters=[
            _parameter("frequency", "频率", "MHz", 200.0, minimum=1, maximum=6000,
                       desired=200.0, observed=200.0, observed_at="11:58:02"),
            _parameter("amplitude", "幅度", "mV", 320.0, minimum=0, maximum=2000,
                       desired=320.0, observed=318.0, observed_at="11:58:02"),
        ]))

    # ---- steady devices: set once per scan point, no timing ----------------
    document.blocks.append(Block(
        "eom_blue", "蓝光 EOM", "software", device="BlueEOM", color="#c0392b",
        start_ns=0.0, end=END_OPEN,
        summary="每扫描点下发频率与功率；播放中不变，停止后保持输出",
        parameters=[
            _parameter("frequency", "频率", "MHz", 1418.5, minimum=1, maximum=6000,
                       desired=1418.5, sent=1418.5, observed=1418.5,
                       observed_at="12:03:10", source="人工"),
            _parameter("power", "功率", "dBm", -12.0, minimum=-120, maximum=20,
                       desired=-12.0, sent=-12.0, observed=-12.0, observed_at="12:03:10"),
        ]))
    document.blocks.append(Block(
        "eom_raman", "拉曼 EOM", "software", device="RamanEOM", color="#b5a017",
        start_ns=0.0, end=END_OPEN,
        parameters=[
            _parameter("frequency", "频率", "MHz", 6808.65, minimum=6000, maximum=8000,
                       desired=6808.65, sent=6808.65, observed=6808.65,
                       observed_at="12:03:10", pending=True),
            _parameter("power", "功率", "dBm", -15.0, minimum=-120, maximum=20,
                       desired=-15.0, sent=-15.0, observed=-11.0, observed_at="12:01:44",
                       failed="写入 -15.0 dBm，设备读回 -11.0 dBm"),
            _parameter("modulation", "调制", "", "开", choices=("开", "关"),
                       desired="开", observed="关", observed_at="12:01:44",
                       conflict="外部（AI，11:59）已改为「开」"),
        ]))
    document.blocks.append(Block(
        "mw1", "微波源 1", "software", device="MWGenerator_1", color="#3f9b4a",
        start_ns=0.0, end=END_OPEN,
        parameters=[
            _parameter("frequency", "频率", "MHz", 7488.0, minimum=1000, maximum=20000,
                       desired=7488.0, observed=7488.0, observed_at="11:58:02", stale=True),
            _parameter("power", "功率", "dBm", -10.0, minimum=-120, maximum=20,
                       desired=-10.0, observed=-10.0, observed_at="12:03:10"),
        ]))
    document.blocks.append(Block(
        "mw2", "微波源 2", "software", device="MWGenerator_2", color="#3f9b4a",
        start_ns=0.0, end=END_OPEN,
        parameters=[
            _parameter("frequency", "频率", "MHz", 9120.0, minimum=1000, maximum=20000,
                       desired=9120.0, observed=9120.0, observed_at="11:58:02"),
            _parameter("power", "功率", "dBm", -8.0, minimum=-120, maximum=20,
                       desired=-8.0, observed=-8.0, observed_at="11:58:02"),
        ]))
    document.blocks.append(Block(
        "mw_carrier", "MW 载波", "software", device="MWCarrier", color="#c47f1a",
        start_ns=0.0, end=END_OPEN,
        parameters=[_parameter("frequency", "频率", "MHz", 6820.0, minimum=1000,
                               maximum=20000, desired=6820.0, observed=6820.0,
                               observed_at="11:58:02")]))
    document.blocks.append(Block(
        "electrode", "三轴电极", "software", device="SDG2042X ×8", color="#178a7c",
        start_ns=0.0, end=END_OPEN,
        summary="Vx/Vy/Vz 经符号组合映射到 8 路电极电压",
        parameters=[
            _parameter("vx", "Vx", "mV", -40.0, minimum=-1000, maximum=1000,
                       desired=-40.0, observed=-40.0, observed_at="12:03:10"),
            _parameter("vy", "Vy", "mV", 266.5, minimum=-1000, maximum=1000,
                       desired=266.5, observed=266.5, observed_at="12:03:10"),
            _parameter("vz", "Vz", "mV", 11.0, minimum=-1000, maximum=1000,
                       desired=11.0, observed=11.0, observed_at="12:03:10"),
            _parameter("v001_offset", "V001 偏移", "mV", 0.0, minimum=-500, maximum=500,
                       draft=0.0, desired=0.0, observed=12.0, observed_at="12:03:10"),
            _parameter("v_sum", "Vx+Vy+Vz", "mV", 237.5, formula="Vx + Vy + Vz"),
        ]))
    for block_id, name, device in (
            ("rf_trap", "840 陷阱 AOM", "TrapRF"),
            ("rf_tweezer", "移动镊子 AOM", "MovingTweezer"),
            ("rf_coolmot", "冷却 MOT AOM", "CoolmotAOM"),
            ("rf_coolpush", "冷却推离 AOM", "CoolpushAOM"),
            ("rf_repump", "泵浦 AOM", "Repump"),
            ("rf_raman_repump", "拉曼泵浦 AOM", "RamanRepump"),
            ("rf_push_op", "光泵浦推离 AOM", "PushOP"),
            ("rf_op", "光泵浦射频", "OpticalPumpingRF"),
            ("rf_rb1", "RB1 射频", "RB1"),
            ("rf_rb2", "RB2 射频", "RB2"),
            ("rf_rb3", "RB3 射频", "RB3"),
            ("rf_ryd", "里德堡红 AOM", "RydbergRed")):
        document.blocks.append(Block(
            block_id, name, "software", device=device, color="#5f9b2e",
            start_ns=0.0, end=END_OPEN,
            parameters=[
                _parameter("frequency", "频率", "MHz", 80.0, minimum=1, maximum=1000,
                           desired=80.0, observed=80.0, observed_at="11:58:02"),
                _parameter("amplitude", "幅度", "mV", 200.0, minimum=0, maximum=2000,
                           desired=200.0, observed=200.0, observed_at="11:58:02"),
            ]))

    # ---- external devices -------------------------------------------------- #
    document.blocks.append(Block(
        "detector", "Detector 触发盒", "external", device="Detektor",
        color="#c47f1a", start_ns=0.0, duration_ns=TOTAL_NS, end=END_BOUND,
        external_state="running", y=0.0,
        triggers=[{"source": "arduino", "note": "Arduino 写 'r' 后由触发盒扇出"}],
        summary="掌握最终触发权；暂停是它本地 GUI 的勾选，本软件不知情"))
    document.blocks.append(Block(
        "camera", "原子相机", "external", device="Detector / Andor iXon",
        color="#b8478f", start_ns=212.7 * MS, duration_ns=20 * MS, end=END_BOUND,
        external_state="running", y=0.0,
        triggers=[{"source": SCOPE["dg_b"], "note": "camera_trigger 沿"}],
        summary="曝光窗口须落在 burst 内；有状态通道，无参数通道",
        parameters=[
            _parameter("exposure", "曝光", "ms", 20.0, minimum=0.01, maximum=1000,
                       desired=20.0, observed=20.0, observed_at="12:03:10"),
        ]))
    document.blocks.append(Block(
        "slm", "SLM", "external", device="SLM1.0", color="#8a55c9",
        start_ns=0.0, end=END_OPEN, external_state="unknown", y=1.0,
        summary="没有状态通道；三条通路都在外部程序里"))
    document.blocks.append(Block(
        "trapcam", "光强相机", "external", device="trapCamera_v14_Test",
        color="#178a7c", start_ns=0.0, end=END_OPEN, external_state="unknown", y=1.0,
        summary="没有状态通道；只能启动"))
    document.blocks.append(Block(
        "arduino", "Arduino 同步", "external", device="Arduino Nano",
        color="#6b7785", start_ns=0.0, duration_ns=1 * US, end=END_EXPLICIT,
        external_state="running", y=2.0,
        summary="只写一个 'r'：触发 Detector，其余由硬件链传递"))

    document.block(SCOPE["grid"]).nested = {
        "label": "39 步",
        "span_ns": TOTAL_NS,
        "steps": [{"name": name, "duration_ns": duration * US}
                  for name, duration in zip(STEP_NAMES, STEP_US)],
    }

    return document.validate()


def demo_plan():
    """A plan fixture: two nested axes over the fixture above.

    Like ``demo_document`` this is a fixture, not an orchestration policy. Real plans
    come from the orchestration layer.
    """
    from .plan import Axis, Plan

    return Plan(
        name="Raman 失谐 × 脉宽",
        origin="扫描策略 v1（演示）",
        axes=[
            Axis("eom_raman/frequency", "Raman 失谐",
                 tuple(6808.0 + 0.5 * index for index in range(11))),
            Axis("awg_blue/sigma", "高斯 σ", (0.20, 0.24, 0.28, 0.32)),
        ],
        iterations=100,
        gate_extra=("detector", "camera", "slm"),
        preempt=PREEMPT_PAUSE,
        note="演示用编排；点数、取值都是编的",
    )


def demo_facts():
    """What the execution layer reports today: readiness for some, silence for others."""
    return {
        "reads_status": {
            "detector": True, "camera": True,
            "slm": False, "trapcam": False,
        },
        "prepare_ns": {"eom_raman": 120_000_000.0, "awg_blue": None},
    }
