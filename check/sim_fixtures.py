"""Small virtual device definitions used by the kernel and transport checks."""
from ctrl.device_manager.model import DeviceSpec, Parameter, require
from ctrl.device_manager.sim import VIRTUAL_ACTIONS


def instrument_specs():
    output = Parameter("输出使能", "boolean")
    return [
        DeviceSpec("dc", "直流源 · 虚拟", "ctrl/device_manager/sim.py", endpoint={"transport": "sim", "name": "dc"},
                   parameters={"ch1.voltage": Parameter("CH1 电压", unit="V", minimum=-10, maximum=10),
                               "ch2.voltage": Parameter("CH2 电压", unit="V", minimum=-10, maximum=10),
                               "output_enabled": output},
                   channels={"ch1": {"kind": "analog_output", "unit": "V"}, "ch2": {"kind": "analog_output", "unit": "V"}},
                   actions={"identify": VIRTUAL_ACTIONS["identify"]}),
        DeviceSpec("rf", "微波源 · 虚拟", "ctrl/device_manager/sim.py", endpoint={"transport": "sim", "name": "rf"},
                   parameters={"frequency": Parameter("频率", unit="Hz", minimum=1e6, maximum=6e9),
                               "power": Parameter("功率", unit="dBm", minimum=-120, maximum=20),
                               "output_enabled": output},
                   channels={"rf": {"kind": "rf_output", "unit": "dBm"}},
                   actions={"identify": VIRTUAL_ACTIONS["identify"]}),
        DeviceSpec("awg", "AWG · 虚拟", "ctrl/device_manager/sim.py", endpoint={"transport": "sim", "name": "awg"},
                   parameters={"amplitude": Parameter("幅度", unit="V", minimum=0, maximum=1), "output_enabled": output},
                   channels={"ch1": {"kind": "waveform_output", "unit": "V"}},
                   actions={"upload": VIRTUAL_ACTIONS["upload"],
                            "identify": VIRTUAL_ACTIONS["identify"]}),
        DeviceSpec("daq", "采集卡 · 虚拟", "ctrl/device_manager/sim.py", endpoint={"transport": "sim", "name": "daq"},
                   parameters={"gain": Parameter("增益", minimum=0.1, maximum=10)},
                   channels={"ch1": {"kind": "analog_input", "unit": "V"}},
                   actions={"acquire": VIRTUAL_ACTIONS["acquire"],
                            "identify": VIRTUAL_ACTIONS["identify"]}),
    ]


def register_instruments(manager):
    """Only populate an empty store. Never replace saved definitions or restore outputs."""
    if not manager.snapshot()["devices"]:
        for spec in instrument_specs():
            result = manager.execute("register", {"spec": spec.to_dict()})
            require(result["status"] == "completed", "fixture_failed", "测试设备注册失败", receipt=result)
