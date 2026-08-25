"""
bridge/spec.py — DeviceSpec / DeviceState 数据结构 + load_specs()

DeviceSpec：静态元数据，从 instrument_registry.json 加载
DeviceState：运行时状态，由适配器维护，桥接层汇总

设计依据：
    docs/device_layer_design.md §4
    docs/device_inventory.md（设备盘点表）
    docs/bridge_param_names.md（统一参数名规范）

本模块不修改任何现有文件，纯新增。
"""

from __future__ import annotations

import json
import os
import pathlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# DeviceSpec — 静态元数据（dataclass）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DeviceSpec:
    """设备静态规格（从 instrument_registry.json 加载）。

    所有字段由 JSON 直接填充；不支持的字段存入 extra。
    frozen=True 保证不可变，适配器只读不写。

    字段说明（向后兼容 instrument_registry.json v1.1）：
        name            设备逻辑名（唯一标识）
        mode            "fake" | "real" — fake 走模拟层，real 走真机
        driver          "PyDAQmx_fake" | "pyvisa" | "socket" | "DummySerial" |
                        "PulseStreamer" | "Serial" — sim 路由依据
        engine_name     SCPI 引擎内设备名（socket/ visa 注册时用）
        address         VISA 地址（GPIB::N / USB0::... / TCPIP::...）
        ip              TCP IP 地址（socket 设备）
        port            TCP 端口（socket 设备）
        cmd_table       SCPI 命令表键名（"keysight_awg" / "siglent_sdg" / ...）
        scpi_family     设备 SCPI 族（"KEYSIGHT" / "SDG2042X" / ...）
        channel         主通道编号（AWG_Vx/Vy/Vz 等单通道设备）
        unit            参数默认单位（如 "mV"）
        channels        通道数（如 DG535 有 8 通道）
        serial_port     串口端口（COM3 等）
        baudrate        串口波特率
        labels          3D 电极子设备映射 {label_name: sub_info}
        extra           所有其他字段（向前兼容）
    """
    name: str
    mode: str = "fake"
    driver: str = ""
    engine_name: Optional[str] = None
    address: str = ""
    ip: str = ""
    port: int = 0
    cmd_table: str = ""
    scpi_family: str = ""
    channel: int = 0
    unit: str = ""
    channels: int = 0
    serial_port: str = ""
    baudrate: int = 0
    labels: Dict[str, Any] = field(default_factory=dict)
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_json(cls, name: str, info: Dict[str, Any]) -> "DeviceSpec":
        """从 instrument_registry.json 的单个 instrument 条目构造 DeviceSpec。

        所有 registry 字段都被接收；未知字段存入 extra 向后兼容。
        """
        KNOWN_FIELDS = {
            "name", "mode", "driver", "engine_name",
            "address", "ip", "port", "cmd_table", "scpi_family",
            "channel", "unit", "channels",
            "serial_port", "baudrate", "labels",
        }
        # JSON 内部字段（注释/元数据/别名）不传入 dataclass
        _INTERNAL_KEYS = {
            "_comment", "_alias_for", "_purpose", "_version",
            "_author", "_date", "_design_doc",
            "_comment_t35_C2_section", "_comment_t35_C2_scope",
            "_comment_VSG_section", "_comment_VSG_note",
        }
        # 把 _alias_for 展开为 name（alias 指向的逻辑名）
        if "_alias_for" in info:
            resolved_name = info["_alias_for"]
        else:
            resolved_name = name

        known = {}
        extra = {}
        for k, v in info.items():
            if k == "name":
                continue  # resolved separately below
            if k in KNOWN_FIELDS:
                known[k] = v
            elif k not in _INTERNAL_KEYS and not k.startswith("_"):
                extra[k] = v

        return cls(name=resolved_name, **known, extra=extra)

    def __repr__(self) -> str:
        return (f"DeviceSpec(name={self.name!r}, mode={self.mode!r}, "
                f"driver={self.driver!r}, ip={self.ip!r}, port={self.port})")


# ---------------------------------------------------------------------------
# DeviceState — 运行时状态（dataclass）
# ---------------------------------------------------------------------------

@dataclass
class DeviceState:
    """设备运行时状态快照。

    由适配器维护（每完成一次 set/get 即更新）；
    桥接层定期汇总进 DeviceBridge 设备总览。

    fields:
        name            设备名（与 DeviceSpec.name 一致）
        connected       是否已建立物理连接
        last_error      最近一次错误信息（空字符串=正常）
        params          当前各统一参数名的值 {param: value}
        raw_state       SCPI 引擎原始 state dict（仅 SCPI 设备有）
        sim_mode        是否运行在 sim 模式
        extra           任意扩展字段
    """
    name: str
    connected: bool = False
    last_error: str = ""
    params: Dict[str, Any] = field(default_factory=dict)
    raw_state: Dict[str, Any] = field(default_factory=dict)
    sim_mode: bool = True
    extra: Dict[str, Any] = field(default_factory=dict)

    def is_ok(self) -> bool:
        return self.connected and not self.last_error

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "connected": self.connected,
            "last_error": self.last_error,
            "params": self.params,
            "raw_state": self.raw_state,
            "sim_mode": self.sim_mode,
            **self.extra,
        }

    def __repr__(self) -> str:
        ok = "OK" if self.is_ok() else "ERR"
        return f"DeviceState({self.name!r}, {ok}, params={list(self.params.keys())})"


# ---------------------------------------------------------------------------
# load_specs — 批量加载
# ---------------------------------------------------------------------------

_DEFAULT_REGISTRY_PATH: Optional[str] = None


def _default_registry_path() -> str:
    """返回默认 registry 路径（在 bridge 包外调用时自动推断）。

    使用 pathlib 避免 os.path.dirname 在非 ASCII 路径上的编码问题。
    """
    global _DEFAULT_REGISTRY_PATH
    if _DEFAULT_REGISTRY_PATH:
        return _DEFAULT_REGISTRY_PATH
    import bridge as _bridge_mod
    _bridge_path = pathlib.Path(_bridge_mod.__file__).resolve()
    _root = _bridge_path.parent.parent
    _DEFAULT_REGISTRY_PATH = str(_root / "sim" / "instrument_registry.json")
    return _DEFAULT_REGISTRY_PATH


def load_specs(
    registry_path: Optional[str] = None,
    skip_names: Optional[List[str]] = None,
) -> Dict[str, DeviceSpec]:
    """从 instrument_registry.json 加载所有设备规格。

    Args:
        registry_path: JSON 文件路径（默认自动推断 sim/instrument_registry.json）
        skip_names:     要跳过的设备名列表（默认跳过 NI_DAQ 内部设备标记行）
    Returns:
        {device_name: DeviceSpec} 字典

    Raises:
        FileNotFoundError:  registry 文件不存在
        json.JSONDecodeError: JSON 解析失败
    """
    if registry_path is None:
        registry_path = _default_registry_path()
    if not os.path.isfile(registry_path):
        raise FileNotFoundError(f"registry not found: {registry_path}")

    with open(registry_path, "r", encoding="utf-8") as f:
        registry = json.load(f)

    skip = set(skip_names or [])
    # 默认跳过无意义的顶层 key（下划线开头或纯注释）
    skip.update(k for k in registry if k.startswith("_"))
    # 跳过 instruments 内的注释字符串 key（如 _comment_t35_C2_section）
    skip.update(k for k in registry.get("instruments", {}) if isinstance(registry["instruments"][k], str))

    result: Dict[str, DeviceSpec] = {}
    instruments = registry.get("instruments", {})
    for name, info in instruments.items():
        if name in skip:
            continue
        spec = DeviceSpec.from_json(name, info)
        result[spec.name] = spec

    return result


def get_spec(name: str, specs: Optional[Dict[str, DeviceSpec]] = None) -> Optional[DeviceSpec]:
    """按名查询 DeviceSpec（便捷函数）。

    Args:
        name:   设备逻辑名
        specs:   load_specs() 返回的字典（None 时自动重新加载）
    Returns:
        DeviceSpec 或 None（未找到）
    """
    if specs is None:
        specs = load_specs()
    return specs.get(name)


def list_by_driver(
    driver: str,
    specs: Optional[Dict[str, DeviceSpec]] = None,
) -> List[DeviceSpec]:
    """筛选指定 driver 的所有设备。"""
    if specs is None:
        specs = load_specs()
    return [s for s in specs.values() if s.driver == driver]


def list_by_mode(
    mode: str,
    specs: Optional[Dict[str, DeviceSpec]] = None,
) -> List[DeviceSpec]:
    """筛选指定 mode（fake/real）的所有设备。"""
    if specs is None:
        specs = load_specs()
    return [s for s in specs.values() if s.mode == mode]


def print_summary(specs: Optional[Dict[str, DeviceSpec]] = None) -> None:
    """打印设备清单摘要（调试用）。"""
    if specs is None:
        specs = load_specs()
    print(f"\n=== DeviceSpec Summary ({len(specs)} devices) ===")
    for spec in sorted(specs.values(), key=lambda s: s.name):
        loc = ""
        if spec.ip:
            loc = f" {spec.ip}:{spec.port}"
        elif spec.address:
            loc = f" {spec.address}"
        elif spec.serial_port:
            loc = f" {spec.serial_port}"
        print(f"  {spec.name:<30} mode={spec.mode:<6} driver={spec.driver:<20} loc={loc}")
    print()
