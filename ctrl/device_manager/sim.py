"""Deterministic virtual instruments for the NEW kernel; no old SIM_MODE/global patching."""
import math
from dataclasses import asdict

from .backend import DriverRegistry
from .model import Action, DeviceError, DeviceSpec, Observation, Parameter, clone, require


def virtual_identity(name):
    return {"kind": "reported", "issuer": "virtual", "value": name, "source": "virtual-inventory"}


def enumerate_virtual():
    return [{"endpoint": {"transport": "sim", "name": name}, "identity": virtual_identity(name)}
            for name in ("dc", "spare-awg")]


def demo_specs():
    output = Parameter("输出使能", "boolean")
    return [
        DeviceSpec("dc", "直流源 · 虚拟", "virtual", "sim://dc",
                   parameters={"ch1.voltage": Parameter("CH1 电压", unit="V", minimum=-10, maximum=10),
                               "ch2.voltage": Parameter("CH2 电压", unit="V", minimum=-10, maximum=10),
                               "output_enabled": output},
                   channels={"ch1": {"kind": "analog_output", "unit": "V"}, "ch2": {"kind": "analog_output", "unit": "V"}},
                   actions={"identify": Action("识别设备", mutates=False)},
                   settings={"initial": {"ch1.voltage": 0.0, "ch2.voltage": 0.0, "output_enabled": False}}),
        DeviceSpec("rf", "微波源 · 虚拟", "virtual", "sim://rf",
                   parameters={"frequency": Parameter("频率", unit="Hz", minimum=1e6, maximum=6e9),
                               "power": Parameter("功率", unit="dBm", minimum=-120, maximum=20),
                               "output_enabled": output},
                   channels={"rf": {"kind": "rf_output", "unit": "dBm"}},
                   actions={"identify": Action("识别设备", mutates=False)},
                   settings={"initial": {"frequency": 100e6, "power": -30.0, "output_enabled": False}}),
        DeviceSpec("awg", "AWG · 虚拟", "virtual", "sim://awg",
                   parameters={"amplitude": Parameter("幅度", unit="V", minimum=0, maximum=1), "output_enabled": output},
                   channels={"ch1": {"kind": "waveform_output", "unit": "V"}},
                   actions={"upload": Action("装载波形", {"samples": Parameter("样本", "samples", minimum=-1, maximum=1, max_items=200000),
                                                         "sample_rate_hz": Parameter("采样率", unit="Sa/s", minimum=1, maximum=1e9)}),
                            "identify": Action("识别设备", mutates=False)},
                   settings={"initial": {"amplitude": 0.5, "output_enabled": False}}),
        DeviceSpec("daq", "采集卡 · 虚拟", "virtual", "sim://daq",
                   parameters={"gain": Parameter("增益", minimum=0.1, maximum=10)},
                   channels={"ch1": {"kind": "analog_input", "unit": "V"}},
                   actions={"acquire": Action("短时采集", {"count": Parameter("样本数", "integer", minimum=2, maximum=4096),
                                                           "sample_rate_hz": Parameter("采样率", unit="Sa/s", minimum=1, maximum=1e6)}),
                            "identify": Action("识别设备", mutates=False)}, settings={"initial": {"gain": 1.0}}),
    ]


class VirtualBackend:
    def __init__(self, spec):
        require(spec.simulated is True, "invalid_backend", "虚拟驱动不能标记为真实设备")
        self.spec = spec
        self.connected = False
        self.values = clone(spec.settings.get("initial", {}))
        require(set(self.values) == set(spec.parameters), "invalid_schema", "虚拟设备必须提供每个参数的初始值")
        for k, value in self.values.items():
            spec.parameters[k].validate(value, k)
        require(not self.values.get("output_enabled", False), "invalid_schema", "连接不能自动打开输出")
        for name, action in spec.actions.items():
            require(name in ("identify", "upload", "acquire"), "invalid_schema", "虚拟驱动不支持声明的动作")
            require(action.mutates is (name != "identify"), "invalid_schema", "动作的副作用声明与驱动不一致")
            expected = next(s.actions[name] for s in demo_specs() if name in s.actions)
            require(clone(asdict(action))["parameters"] == clone(asdict(expected))["parameters"],
                    "invalid_schema", "动作参数声明与虚拟驱动契约不一致")
        if "output_enabled" in spec.parameters:
            require(spec.parameters["output_enabled"].kind == "boolean", "invalid_schema", "输出开关必须是布尔参数")
        self.waveform = None
        self.writes = []
        self.fail_next = None  # Test injection only: not an AI command or persisted setting.

    def _check(self, op):
        require(self.connected, "not_connected", "虚拟设备未连接")
        if self.fail_next == op:
            self.fail_next = None
            raise TimeoutError(f"injected {op} timeout")

    def connect(self):
        if self.fail_next == "connect":
            self.fail_next = None
            raise TimeoutError("injected connect timeout")
        self.connected = True

    def disconnect(self):
        self._check("disconnect")
        self.connected = False

    def identify_identity(self):
        self._check("identify")
        return virtual_identity(self.spec.endpoint.get("name", self.spec.address) or self.spec.id)

    def activity(self):
        self._check("activity")
        return "active" if self.values.get("output_enabled", False) else "idle"

    def read(self, parameter):
        self._check("read")
        return Observation(self.values[parameter], "virtual-register", "confirmed")

    def write(self, parameter, value):
        self._check("write")
        self.spec.parameters[parameter].validate(value, parameter)
        self.values[parameter] = clone(value)
        self.writes.append((parameter, clone(value)))
        if self.fail_next == "write_after":
            self.fail_next = None
            raise TimeoutError("acknowledgment lost after virtual write")
        return Observation(value, "virtual-register", "confirmed")

    def stop(self):
        self._check("stop")
        if "output_enabled" in self.values:
            self.values["output_enabled"] = False
        return {"stopped": True, "source": "virtual-register", "simulated": True}

    def invoke(self, action, arguments):
        self._check(action)
        if action == "identify":
            return {"model": "Controller virtual instrument", "device": self.spec.id, "simulated": True, "model_version": "1"}
        if action == "upload":
            self.waveform = clone(arguments)
            return {"samples": len(arguments["samples"]), "sample_rate_hz": arguments["sample_rate_hz"], "simulated": True}
        if action == "acquire":
            count, rate = arguments["count"], arguments["sample_rate_hz"]
            values = [self.values["gain"] * math.sin(2 * math.pi * i / 32) for i in range(count)]
            return {"samples": values, "sample_rate_hz": rate, "unit": "V", "synthetic": True,
                    "model": "deterministic-sine-v1", "physical_measurement": False}
        raise DeviceError("unsupported", f"虚拟驱动未实现动作 {action}")


def virtual_drivers():
    registry = DriverRegistry()
    registry.register("virtual", VirtualBackend, version="1")
    registry.register_enumerator("sim", enumerate_virtual)
    return registry


def seed_demo(manager):
    """Only populate an empty store. Never replace saved definitions or restore outputs."""
    if not manager.snapshot()["devices"]:
        for spec in demo_specs():
            result = manager.execute("register", {"spec": spec.to_dict()})
            require(result["status"] == "completed", "demo_failed", "演示设备注册失败", receipt=result)
