"""
bridge/spec.py — DeviceSpec / DeviceState 数据结构 + load_specs()

DeviceSpec：静态元数据，从**适配器说明书**派生（t118：registry 单一事实源）
DeviceState：运行时状态，由适配器维护，桥接层汇总

派生源（说明书 = devices/adapters/*.py 类内声明）：
  - 设备集与连接：DEVICE_META.connection / DEVICE_META.connections
    （有连接声明的登记名 = 旧 instrument_registry.json 顶层 instruments）
  - 协议：CMD_TABLE / COMMAND_PATTERNS（sim 引擎命令表派生）
  - 参数：_PARAMS（GUI 模板/时序）

设计依据：
    docs/device_layer_design.md §4
    docs/device_inventory.md（设备盘点表）
    docs/bridge_param_names.md（统一参数名规范）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# DeviceSpec — 静态元数据（dataclass）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DeviceSpec:
    """设备静态规格（从适配器说明书派生，t118）。

    字段兼容旧 instrument_registry.json v1.2 语义（GUI/时序消费不变）：
        name            设备逻辑名（唯一标识；别名已展开，如 Arduino→synchroArduino）
        mode            "fake" | "real" — fake 走模拟层，real 走真机
        driver          "PyDAQmx_fake" | "pyvisa" | "socket" | "DummySerial" |
                        "PulseStreamer" | "Serial" — sim 路由依据
        engine_name     SCPI 引擎内设备名（非 SCPI 驱动 = None）
        address         VISA 地址（GPIB::N / USB0::... / TCPIP::...）
        ip              TCP IP 地址（socket 设备）
        port            TCP 端口（socket 设备）
        cmd_table       协议族键名（PROTOCOLS：keysight_awg / siglent_sdg / ...）
        scpi_family     设备 SCPI 族（兼容字段）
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
# load_specs — 从适配器说明书派生（t118 S2：registry 单一事实源）
# ---------------------------------------------------------------------------

# 不进 SCPI 引擎的驱动（engine_name 保持 None——旧 registry 同语义）
_NON_SCPI_DRIVERS = {"PyDAQmx_fake", "DummySerial"}

# connection 说明书中直接映射 DeviceSpec 字段的键
_CONN_FIELDS = {
    "driver", "address", "ip", "port", "scpi_family", "channel", "unit",
    "channels", "serial_port", "baudrate", "labels",
}


def _spec_from_manual(name: str, cls: type, conn: Dict[str, Any]) -> DeviceSpec:
    """由说明书（DEVICE_META.connection / 类 CMD_TABLE）构造 DeviceSpec。

    conn 字段语义与旧 registry instrument 条目对齐；未识别键入 extra。
    """
    driver = str(conn.get("driver", "") or "")
    spec_kwargs: Dict[str, Any] = dict(
        mode="fake",  # 旧 registry default_mode="fake"（hardware 由 config 驱动）
        driver=driver,
        engine_name=None if driver in _NON_SCPI_DRIVERS else name,
        address=str(conn.get("address", "") or ""),
        ip=str(conn.get("ip", "") or ""),
        port=int(conn["port"]) if conn.get("port") else 0,
        cmd_table=getattr(cls, "CMD_TABLE", None) or "",
        scpi_family=str(conn.get("scpi_family", "") or ""),
        channel=conn.get("channel") or 0,
        unit=str(conn.get("unit", "") or ""),
        channels=int(conn["channels"]) if conn.get("channels") else 0,
        serial_port=str(conn.get("serial_port", "") or ""),
        baudrate=int(conn["baudrate"]) if conn.get("baudrate") else 0,
    )
    labels = conn.get("labels")
    if isinstance(labels, dict):
        spec_kwargs["labels"] = dict(labels)
    extra = {k: v for k, v in conn.items()
             if k not in _CONN_FIELDS and k != "labels"}
    return DeviceSpec(name=name, extra=extra, **spec_kwargs)


def load_specs(
    skip_names: Optional[List[str]] = None,
    sim_mode: Optional[bool] = None,
) -> Dict[str, DeviceSpec]:
    """从适配器说明书派生所有设备规格（不再读 JSON）。

    spec 设备集 = 发现器登记名中**带连接声明**（DEVICE_META.connection /
    DEVICE_META.connections 按名解析）的名字——与旧 instrument_registry.json
    顶层 instruments（33 台）一一对应；registry 外设备（AWG 页卡片 / 电极
    labels V000-V111 / PushOP / AddressingRF 等）无连接声明 → 不进 spec。

    Args:
        skip_names:  要跳过的设备名列表
        sim_mode:    兼容参数（保留；mode 语义与旧 registry default_mode 一致）
    Returns:
        {device_name: DeviceSpec}

    Raises:
        RuntimeError: 发现器不可用（适配器包解析失败）
    """
    from ctrl.bridge.device_discovery import (connection_of, discover_device_registrations,
                                         resolved_spec_name)

    regs = discover_device_registrations()
    skip = set(skip_names or [])
    result: Dict[str, DeviceSpec] = {}
    for name, (cls, _kwargs) in regs.items():
        conn = connection_of(cls, name)
        if conn is None:
            continue  # 无连接声明（registry 外设备）——不进 spec
        resolved = resolved_spec_name(cls, name)
        if resolved in skip or name in skip:
            continue
        spec = _spec_from_manual(resolved, cls, conn)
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
