"""Deterministic virtual instruments for the NEW kernel; no old SIM_MODE/global patching."""
import math
from dataclasses import asdict

from .backend import DriverLoader
from .model import Action, DeviceError, Observation, Parameter, clone, require


def virtual_identity(name):
    return {"kind": "reported", "issuer": "virtual", "value": name, "source": "virtual-inventory"}


def enumerate_virtual():
    return [{"endpoint": {"transport": "sim", "name": name}, "identity": virtual_identity(name)}
            for name in ("dc", "spare-awg")]


VIRTUAL_ACTIONS = {
    "identify": Action("识别设备", mutates=False),
    "upload": Action("装载波形", {
        "samples": Parameter("样本", "samples", minimum=-1, maximum=1, max_items=200000),
        "sample_rate_hz": Parameter("采样率", unit="Sa/s", minimum=1, maximum=1e9),
    }),
    "acquire": Action("短时采集", {
        "count": Parameter("样本数", "integer", minimum=2, maximum=4096),
        "sample_rate_hz": Parameter("采样率", unit="Sa/s", minimum=1, maximum=1e6),
    }),
}


class VirtualBackend:
    def __init__(self, spec):
        require(spec.simulated is True, "invalid_backend", "虚拟驱动不能标记为真实设备")
        self.spec = spec
        self.connected = False
        self.values = {name: self._neutral(parameter) for name, parameter in spec.parameters.items()}
        require(set(self.values) == set(spec.parameters), "invalid_schema", "虚拟设备必须提供每个参数的初始值")
        for k, value in self.values.items():
            spec.parameters[k].validate(value, k)
        require(not self.values.get("output_enabled", False), "invalid_schema", "连接不能自动打开输出")
        for name, action in spec.actions.items():
            require(name in VIRTUAL_ACTIONS, "invalid_schema", "虚拟驱动不支持声明的动作")
            require(action.mutates is (name != "identify"), "invalid_schema", "动作的副作用声明与驱动不一致")
            expected = VIRTUAL_ACTIONS[name]
            require(clone(asdict(action))["parameters"] == clone(asdict(expected))["parameters"],
                    "invalid_schema", "动作参数声明与虚拟驱动契约不一致")
        if "output_enabled" in spec.parameters:
            require(spec.parameters["output_enabled"].kind == "boolean", "invalid_schema", "输出开关必须是布尔参数")
        self.waveform = None
        self.writes = []
        self.fail_next = None  # Test injection only: not an AI command or persisted setting.

    @staticmethod
    def _neutral(parameter):
        if parameter.choices:
            return parameter.choices[0]
        if parameter.kind == "boolean":
            return False
        if parameter.kind == "string":
            return ""
        if parameter.kind == "samples":
            return [0.0]
        value = 0.0
        if parameter.minimum is not None:
            value = max(value, parameter.minimum)
        if parameter.maximum is not None:
            value = min(value, parameter.maximum)
        return int(value) if parameter.kind == "integer" else value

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
        return virtual_identity(self.spec.endpoint.get("name") or self.spec.id)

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


DRIVER_VERSION = "1"


def create_backend(spec):
    return VirtualBackend(spec)


def virtual_driver_loader():
    loader = DriverLoader()
    loader.register_enumerator("sim", enumerate_virtual)
    return loader
