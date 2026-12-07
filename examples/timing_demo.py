"""A fixture a DAQ can be looked at without any other module: 24 DO + 8 AO."""
from __future__ import annotations

from ctrl.timing_ui.model import AO, DO, Device, Line, Param, Plan

US = 1_000.0

# (label, duration us, lines that are ON during it)
STEPS = [
    ("装载", 2000, ()),
    ("MOT 开", 200, ("do_mot", "do_mot_aom", "ao_coil_x", "ao_coil_y", "ao_coil_z")),
    ("MOT 光", 20000, ("do_mot", "do_pump", "do_repump", "ao_coil_x", "ao_coil_y")),
    ("冷却", 30200, ("do_mot", "do_pump", "do_repump", "ao_coil_x", "ao_coil_y",
                     "ao_coil_z", "do_mot_aom")),
    ("推离", 50000, ("do_push", "do_pump", "ao_coil_x")),
    ("光泵浦", 60000, ("do_op", "do_pump")),
    ("成像", 20000, ("do_image", "do_camera", "do_repump")),
    ("回泵", 5000, ("do_repump",)),
    ("拉曼 π/2", 92000, ("do_raman_repump", "do_rb1", "do_rb2")),
    ("飞行", 100000, ("do_tweezer", "ao_tweezer")),
    ("读出", 40000, ("do_image", "do_camera", "do_electrode_en", "ao_elec_x")),
    ("收尾", 5000, ()),
]

# id, label, kind, device label, params
LINES = [
    ("do_mot", "MOT 光", DO, "MOT 光闸", [Param("delay", "延时", "ns", 0.0, 0, 1e6)]),
    ("do_mot_aom", "MOT AOM", DO, "MOT AOM", [Param("freq", "频率", "MHz", 80.0, 1, 200),
                                             Param("amp", "幅度", "V", 0.8, 0, 5)]),
    ("do_pump", "泵浦光", DO, "泵浦 AOM", [Param("freq", "频率", "MHz", 80.0, 1, 200),
                                            Param("amp", "幅度", "V", 0.8, 0, 5)]),
    ("do_repump", "回泵", DO, "回泵 AOM", [Param("freq", "频率", "MHz", 78.0, 1, 200),
                                            Param("amp", "幅度", "V", 0.6, 0, 5)]),
    ("do_push", "推离光", DO, "推离 AOM", [Param("freq", "频率", "MHz", 110.0, 1, 200),
                                            Param("amp", "幅度", "V", 1.0, 0, 5)]),
    ("do_op", "光泵浦", DO, "光泵浦 AOM", [Param("freq", "频率", "MHz", 60.0, 1, 200),
                                             Param("amp", "幅度", "V", 0.6, 0, 5)]),
    ("do_image", "成像光", DO, "成像 AOM", [Param("freq", "频率", "MHz", 90.0, 1, 200),
                                              Param("amp", "幅度", "V", 1.2, 0, 5)]),
    ("do_camera", "相机触发", DO, "原子相机", [Param("exposure", "曝光", "ms", 20.0, 0, 100)]),
    ("do_raman_repump", "拉曼泵浦", DO, "拉曼 AOM", [Param("freq", "频率", "MHz", 120.0, 1, 200)]),
    ("do_rb1", "RB1", DO, "RB1 射频", [Param("freq", "频率", "MHz", 6.8, 1, 100)]),
    ("do_rb2", "RB2", DO, "RB2 射频", [Param("freq", "频率", "MHz", 6.8, 1, 100)]),
    ("do_rb3", "RB3", DO, "RB3 射频", [Param("freq", "频率", "MHz", 6.8, 1, 100)]),
    ("do_electrode_en", "电极使能", DO, "三轴电极", [Param("vx", "Vx", "V", 1.2, -10, 10),
                                                    Param("vy", "Vy", "V", 0.4, -10, 10)]),
    ("do_tweezer", "镊子", DO, "镊子 AOM", [Param("freq", "频率", "MHz", 95.0, 1, 200)]),
    ("do_shutter", "主快门", DO, "快门", [Param("delay", "延时", "ns", 0.0, 0, 1e6)]),
    ("do_raman_push", "拉曼推离", DO, "拉曼推离 AOM", [Param("freq", "频率", "MHz", 118.0, 1, 200)]),
    ("do_raman_rb", "拉曼 RB", DO, "拉曼 RB 射频", [Param("freq", "频率", "MHz", 6.8, 1, 100)]),
    ("do_ryd_red", "里德堡红", DO, "里德堡红 AOM", [Param("freq", "频率", "MHz", 105.0, 1, 200)]),
    ("do_ryd_blue", "里德堡蓝", DO, "里德堡蓝 AOM", [Param("freq", "频率", "MHz", 150.0, 1, 200)]),
    ("do_1013", "1013 AOM", DO, "1013 驱动", [Param("freq", "频率", "MHz", 101.3, 1, 200)]),
    ("do_420", "420 EOM", DO, "420 驱动", [Param("freq", "频率", "MHz", 420.0, 1, 800)]),
    ("do_mw", "微波", DO, "微波源 1", [Param("freq", "频率", "GHz", 6.8, 1, 40)]),
    ("do_spare", "备用 23", DO, "备用", []),
    ("do_sync", "同步输出", DO, "同步", []),
    ("ao_coil_x", "线圈 X", AO, "线圈驱动 X", [Param("current", "电流", "A", 3.5, 0, 10)]),
    ("ao_coil_y", "线圈 Y", AO, "线圈驱动 Y", [Param("current", "电流", "A", 0.8, 0, 10)]),
    ("ao_coil_z", "线圈 Z", AO, "线圈驱动 Z", [Param("current", "电流", "A", 0.2, 0, 10)]),
    ("ao_elec_x", "电极 X", AO, "电极 X", [Param("voltage", "电压", "V", 1.2, -10, 10)]),
    ("ao_elec_y", "电极 Y", AO, "电极 Y", [Param("voltage", "电压", "V", 0.4, -10, 10)]),
    ("ao_elec_z", "电极 Z", AO, "电极 Z", [Param("voltage", "电压", "V", 0.1, -10, 10)]),
    ("ao_tweezer", "镊子驱动", AO, "镊子驱动", [Param("voltage", "电压", "V", 2.5, -10, 10)]),
    ("ao_raman", "拉曼失谐", AO, "拉曼源", [Param("voltage", "电压", "V", 0.3, -10, 10)]),
]


def demo_plan():
    """The DAQ fixture: 32 lines, a dozen steps, every line's intervals derived."""
    span = sum(item[1] for item in STEPS) * US
    plan = Plan(name="DAQ 步骤序列", span_ns=span, resolution_ns=US)
    for index, (line_id, label, kind, device_label, params) in enumerate(LINES):
        plan.lines.append(Line(
            line_id, label, index, kind, "V" if kind == AO else "", 0.0, [],
            Device(line_id, device_label, params=params)))
    at = 0.0
    for label, duration, on_lines in STEPS:
        for line_id in on_lines:
            line = plan.line(line_id)
            if line is None:
                continue
            value = 1.0 if line.kind == DO else 3.5
            plan = plan.with_interval(line_id, at, at + duration * US, value)
        at += duration * US
    return plan.merged()
