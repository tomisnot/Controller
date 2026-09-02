"""
devices/adapters/electrode.py — 3D 电极 SetpointPort 适配器（C4b）

单个 ElectrodeAdapter 覆盖一个电极（device_name 参数化：V000~V111，
对应 instrument_registry.json 的 AWG_electrodes.labels 子表）：

    V000 192.168.1.33 C1    V001 192.168.1.32 C1
    V010 192.168.1.33 C2    V011 192.168.1.32 C2
    V100 192.168.1.34 C1    V101 192.168.1.35 C1
    V110 192.168.1.34 C2    V111 192.168.1.35 C2

设备命令（grep ThreadRunExperiment16._write_electrodes L2514 确认）：
    {ch}:BSWV WVTP,DC,OFST,{v_volt}    （v_volt 单位 V；legacy 先把 mV/1000）

统一参数映射（docs/bridge_param_names.md §3.5 + 任务规格）：
    voltage → 输入单位 V（SI），映射同一 OFST 命令
    offset  → 输入单位 mV（legacy V_offset 语义），内部 /1000 → V
    unit 参数可显式覆盖（如 set('voltage', 163, 'mV') / set('offset', 0.163, 'V')）

连接策略（连接复用要求）：
    - 真机：bridge.connection.ConnectionManager socket 后端按 device_name 持久
      复用（(ip, 5025) TCP + '\n' 终止，与 legacy 逐条命令同协议）。
    - SIM：sim wiring 的 SCPI 引擎 native in-proc 路径
      （engine.write(self.name, cmd)），与 stubs_pyvisa / verifier path A 同一
      路由；命令按 Vijk 设备名落各自 log。
      为什么 sim 不走 ConnectionManager socket：SocketBackend 用
      socket.socket().connect() 直连真实 IP，而 sim wiring 只 patch
      socket.create_connection（t37 probe：直连超时），故 sim 走引擎是
      模拟层的原生路由。

黑盒纪律：不 import 线程/窗口；不改任何现有文件；独立可测。

用法：
    from devices.adapters.electrode import ElectrodeAdapter
    a = ElectrodeAdapter("V101")
    a.open()
    a.set("voltage", 0.163)        # → 'C1:BSWV WVTP,DC,OFST,0.163'
    a.set("offset", 163)           # mV → 同一命令
    a.get("voltage")               # → 0.163（本地缓存）
"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional, Union

# 确保项目根在 sys.path（供 bridge / sim 导入）
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bridge.connection import get_manager
from bridge.ports import DevicePort, DeviceStatus, SetpointPort
from devices.adapters.protocols import PROTOCOLS


# ---------------------------------------------------------------------------
# 电极 label 表（与 sim/instrument_registry.json AWG_electrodes.labels 一致；
# 优先从 registry 加载，加载失败时用它兜底）
# ---------------------------------------------------------------------------

_DEFAULT_LABELS: Dict[str, Dict[str, str]] = {
    "V111": {"ip": "192.168.1.35", "channel": "C2"},
    "V110": {"ip": "192.168.1.34", "channel": "C2"},
    "V101": {"ip": "192.168.1.35", "channel": "C1"},
    "V100": {"ip": "192.168.1.34", "channel": "C1"},
    "V011": {"ip": "192.168.1.32", "channel": "C2"},
    "V010": {"ip": "192.168.1.33", "channel": "C2"},
    "V001": {"ip": "192.168.1.32", "channel": "C1"},
    "V000": {"ip": "192.168.1.33", "channel": "C1"},
}

_MAX_VOLT = 10.0  # legacy MAX_V = 10000 mV → ±10V（Hi-Z）


def _registry_labels() -> Dict[str, Dict[str, str]]:
    """从 instrument_registry.json (AWG_electrodes.labels) 读电极映射。"""
    try:
        from bridge.spec import load_specs
        specs = load_specs()
        awg = specs.get("AWG_electrodes")
        if awg is not None and awg.labels:
            out: Dict[str, Dict[str, str]] = {}
            for label, info in awg.labels.items():
                if isinstance(info, dict):
                    out[label] = {
                        "ip": str(info.get("ip", "")),
                        "channel": str(info.get("channel", "")),
                    }
            if out:
                return out
    except Exception:
        pass
    return dict(_DEFAULT_LABELS)


# ---------------------------------------------------------------------------
# t85 P4e：电极批量复合（verbatim 移植自 ThreadRunExperiment16 L2513-2562，
# 逻辑不重写，仅把计算/写入下沉为模块函数供声明入口复用）
# ---------------------------------------------------------------------------

def compute_electrode_voltages(Vx: float, Vy: float, Vz: float,
                               offsets: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """Vx/Vy/Vz(mV) + 各电极 offset(mV) → 8 电极电压 dict（原线程方法 verbatim）。"""
    off = offsets or {}
    return {
        "V111": +Vx + Vy + Vz + off.get("V111", 0.0),
        "V110": +Vx + Vy - Vz + off.get("V110", 0.0),
        "V101": +Vx - Vy + Vz + off.get("V101", 0.0),
        "V100": +Vx - Vy - Vz + off.get("V100", 0.0),
        "V011": -Vx + Vy + Vz + off.get("V011", 0.0),
        "V010": -Vx + Vy - Vz + off.get("V010", 0.0),
        "V001": -Vx - Vy + Vz + off.get("V001", 0.0),
        "V000": -Vx - Vy - Vz + off.get("V000", 0.0),
    }


def write_axis_voltages(Vx: float, Vy: float, Vz: float,
                        offsets: Optional[Dict[str, float]] = None,
                        *, dry_run: bool = False) -> None:
    """三轴(mV) + offsets(mV) → 8 电极批量写 SDG2042X（原线程 _write_electrodes verbatim：
    每电极 OUTP OFF/LOAD,HZ → BSWV DC,OFST → OUTP ON 三命令，直连 socket）。"""
    import socket as _socket
    import time as _time

    voltages = compute_electrode_voltages(Vx, Vy, Vz, offsets)
    labels = _registry_labels()
    PORT, MAX_V = 5025, 10000  # ±10V Hi-Z
    for label, v in voltages.items():
        info = labels.get(label, {})
        ip = str(info.get("ip", ""))
        ch = str(info.get("channel", ""))
        if abs(v) > MAX_V:
            print(f"⚠ {label} {v}mV 超范围, 钳位至 ±{MAX_V}mV")
            v = max(-MAX_V, min(MAX_V, v))
        v_volt = v / 1000.0
        if dry_run:
            print(f"[DRY] {label}({ip}:{ch}): OFF,LOAD,HZ → BSWV DC,OFST,{v_volt} → ON")
            continue
        try:
            _time.sleep(0.1)  # 等前一个连接彻底释放，避免 C1/C2 冲突（原逻辑）
            s = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
            s.settimeout(3)
            s.connect((ip, PORT))
            s.sendall(f"{ch}:OUTP OFF,LOAD,HZ\n".encode())           # ① 关输出 + Hi-Z
            _time.sleep(0.05)
            s.sendall(f"{ch}:BSWV WVTP,DC,OFST,{v_volt}\n".encode())  # ② 设 DC 电压
            _time.sleep(0.05)
            s.sendall(f"{ch}:OUTP ON\n".encode())              # ③ 开输出
            s.close()
            print(f"OK {label}({ip}:{ch}) DC {v_volt} V ({v} mV)")
        except Exception as e:
            print(f"ERR {label}({ip}:{ch}) 失败: {e}")


def write_electrode_voltages(voltages: Dict[str, float],
                             *, dry_run: bool = False) -> None:
    """按电压 dict 批量写 SDG2042X（线程 _write_electrodes verbatim 的 dict 版，
    t85 兼容包装用；与 write_axis_voltages 共用同一写循环语义）。"""
    import socket as _socket
    import time as _time

    labels = _registry_labels()
    PORT, MAX_V = 5025, 10000  # ±10V Hi-Z
    for label, v in voltages.items():
        info = labels.get(label, {})
        ip = str(info.get("ip", ""))
        ch = str(info.get("channel", ""))
        if abs(v) > MAX_V:
            print(f"⚠ {label} {v}mV 超范围, 钳位至 ±{MAX_V}mV")
            v = max(-MAX_V, min(MAX_V, v))
        v_volt = v / 1000.0
        if dry_run:
            print(f"[DRY] {label}({ip}:{ch}): OFF,LOAD,HZ → BSWV DC,OFST,{v_volt} → ON")
            continue
        try:
            _time.sleep(0.1)
            s = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
            s.settimeout(3)
            s.connect((ip, PORT))
            s.sendall(f"{ch}:OUTP OFF,LOAD,HZ\n".encode())
            _time.sleep(0.05)
            s.sendall(f"{ch}:BSWV WVTP,DC,OFST,{v_volt}\n".encode())
            _time.sleep(0.05)
            s.sendall(f"{ch}:OUTP ON\n".encode())
            s.close()
            print(f"OK {label}({ip}:{ch}) DC {v_volt} V ({v} mV)")
        except Exception as e:
            print(f"ERR {label}({ip}:{ch}) 失败: {e}")


# ---------------------------------------------------------------------------
# sim wiring 探测（缓存成功结果）
# ---------------------------------------------------------------------------

_WIRING_MOD: Optional[Any] = None


def _active_wiring() -> Optional[Any]:
    """返回 sim wiring 实例（未安装 → None）。"""
    global _WIRING_MOD
    if _WIRING_MOD is None:
        try:
            from sim import wiring
        except Exception:
            return None
        _WIRING_MOD = wiring
    return _WIRING_MOD.get_wiring()


def _is_sim_mode() -> bool:
    return os.environ.get("SIM_MODE", "").strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------------------
# ElectrodeAdapter
# ---------------------------------------------------------------------------

class ElectrodeAdapter(SetpointPort):
    """单个 3D 电极（SDG2042X DC 电压）适配器。

    device_name：V000~V111 之一（与 registry labels / config.json 一致）。
    """

    # t66 P0b-1 设备说明书单表（docs/param_spec_sheet.md）：
    # voltage=通道 DC 电压（V）/ offset=电极偏移（mV 默认单位）——旧版
    # paramInstru Vx/Vy/Vz/V1-8offset 时序键的桥接落点，均 timing=True。
    _PARAMS: Dict[str, dict] = {
        "voltage": dict(type="float", unit="V", timing=True),
        "offset":  dict(type="float", unit="mV", timing=True),
    }
    # t85 P4e：电极批量复合声明——旧 paramInstru 复合名（Vx/Vy/Vz 三轴 +
    # V1-8offset）聚合为一次批量下发（aggregate 项），bulk 方法统一出口。
    # 计算/写入逻辑 verbatim 保留在模块函数（不重写），仅声明入口。
    _COMPOSITE_OPS: Dict[str, dict] = {
        "Vx": dict(aggregate=dict(slot="axes", index=0)),
        "Vy": dict(aggregate=dict(slot="axes", index=1)),
        "Vz": dict(aggregate=dict(slot="axes", index=2)),
        "V1offset(V001)": dict(aggregate=dict(slot="offsets", label="V001")),
        "V2offset(V011)": dict(aggregate=dict(slot="offsets", label="V011")),
        "V3offset(V000)": dict(aggregate=dict(slot="offsets", label="V000")),
        "V4offset(V010)": dict(aggregate=dict(slot="offsets", label="V010")),
        "V5offset(V100)": dict(aggregate=dict(slot="offsets", label="V100")),
        "V6offset(V110)": dict(aggregate=dict(slot="offsets", label="V110")),
        "V7offset(V101)": dict(aggregate=dict(slot="offsets", label="V101")),
        "V8offset(V111)": dict(aggregate=dict(slot="offsets", label="V111")),
    }
    _COMPOSITE_BULK: Dict[str, str] = {"method": "apply_axis_voltages"}

    # t118 S1：协议声明（单一事实源）——3D 电极走 Siglent SDG（C{ch}:BSWV WVTP,DC）
    CMD_TABLE: str = "siglent_sdg"
    COMMAND_PATTERNS: Any = PROTOCOLS["siglent_sdg"]

    @staticmethod
    def apply_axis_voltages(axes, offsets) -> None:
        """[t85 复合批量] 三轴(mV)+offsets(mV) → 8 电极批量写（模块函数 verbatim）。"""
        from devices.adapters.electrode import write_axis_voltages
        write_axis_voltages(float(axes[0]), float(axes[1]), float(axes[2]), offsets or {})

    def __init__(
        self,
        device_name: str = "V000",
        ip: Optional[str] = None,
        channel: Optional[str] = None,
        port: int = 5025,
        **kwargs: Any,
    ) -> None:
        """初始化。

        Args:
            device_name: 电极标签（V000~V111）
            ip:          覆盖 registry 的 IP（默认从 labels 解析）
            channel:     覆盖 registry 的通道（C1/C2）
            port:        TCP 端口（默认 5025）

        Raises:
            ValueError: device_name 不在 registry labels 中
        """
        labels = _registry_labels()
        info = labels.get(device_name)
        if info is None:
            raise ValueError(
                f"ElectrodeAdapter: unknown electrode {device_name!r}; "
                f"valid: {sorted(labels)}"
            )
        self.device_name = device_name
        self._ip = ip or info.get("ip", "")
        self._channel = (channel or info.get("channel", "")).upper()
        self._port = int(port)
        if not self._ip or self._channel not in ("C1", "C2"):
            raise ValueError(
                f"ElectrodeAdapter({device_name}): bad endpoint "
                f"ip={self._ip!r} channel={self._channel!r}"
            )
        self._cm = get_manager()
        self._registered = False
        self._opened = False
        self._params: Dict[str, float] = {}
        DevicePort.register_instance(self)

    # ----- DevicePort ABC -----

    @property
    def name(self) -> str:
        return self.device_name

    def open(self) -> None:
        """建立连接（幂等）。

        SIM（wiring 在）：引擎已就绪，标记 opened，无需真实 socket。
        真机：ConnectionManager socket 后端建立持久连接。
        """
        if self._opened:
            return
        w = _active_wiring()
        if w is not None:
            if not w.get_engine().has(self.device_name):
                raise ConnectionError(
                    f"[{self.device_name}] sim wiring installed but engine lacks "
                    f"device; registry may be outdated"
                )
            self._opened = True
            return
        if _is_sim_mode():
            raise ConnectionError(
                f"[{self.device_name}] SIM_MODE set but sim wiring not installed; "
                f"call sim_bootstrap.enable_wiring_all() before opening"
            )
        self._ensure_registered()
        try:
            self._cm.open(self.device_name)
        except Exception as exc:
            raise ConnectionError(f"[{self.device_name}] socket open failed: {exc}") from exc
        self._opened = True

    def close(self) -> None:
        """关闭连接（幂等）。"""
        if not self._opened:
            return
        if _active_wiring() is None:
            self._cm.close(self.device_name)
        self._opened = False

    def status(self) -> DeviceStatus:
        return DeviceStatus(
            connected=self._opened,
            extra={
                "ip": self._ip,
                "channel": self._channel,
                "port": self._port,
                "params": dict(self._params),
            },
        )

    def register_instance(self) -> None:
        DevicePort.register_instance(self)

    # ----- 内部通道 -----

    def _ensure_registered(self) -> None:
        """幂等注册到 ConnectionManager（真机 socket 路径用）。"""
        if not self._registered:
            self._cm.register(
                name=self.device_name,
                backend_type="socket",
                config={"ip": self._ip, "port": self._port},
            )
            self._registered = True

    def _send(self, cmd: str) -> None:
        """把一条 SCPI 写命令发到设备（sim → 引擎；真机 → socket）。"""
        w = _active_wiring()
        if w is not None:
            eng = w.get_engine()
            if not eng.has(self.device_name):
                raise ConnectionError(
                    f"[{self.device_name}] engine lacks device (registry outdated?)"
                )
            eng.write(self.device_name, cmd)
            return
        if _is_sim_mode():
            raise ConnectionError(
                f"[{self.device_name}] SIM_MODE set but sim wiring not installed; "
                f"call enable_wiring_all() first"
            )
        self._ensure_registered()
        entry = self._cm.get(self.device_name)
        entry.write(cmd + "\n")

    # ----- SetpointPort ABC -----

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定电极 DC 电压。

        Args:
            param: 'voltage'（默认单位 V）或 'offset'（默认单位 mV）
            value: 电压值
            unit:  显式单位覆盖（'' 用默认；'V'/'mV'）

        映射：'{ch}:BSWV WVTP,DC,OFST,{v_volt}'
        范围：±10V 钳位（legacy MAX_V=10000mV 语义）。
        """
        if self._resolve_param(param) is None:
            raise ValueError(
                f"{self.device_name}: unknown param {param!r}; "
                f"supported: ['voltage' (V), 'offset' (mV)]"
            )
        default_unit = "V" if param == "voltage" else "mV"
        u = (unit or default_unit).upper()
        v_volt = _to_volt(value, u)
        v_volt = max(-_MAX_VOLT, min(_MAX_VOLT, v_volt))  # 钳位 ±10V
        v_s = str(round(v_volt, 9))
        cmd = f"{self._channel}:BSWV WVTP,DC,OFST,{v_s}"
        self._params[param] = float(value)  # 缓存原始输入值
        self._send(cmd)

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取参数缓存值（未设置过返回 0.0）。"""
        if self._resolve_param(param) is None:
            raise KeyError(f"{self.device_name}: unknown param {param!r}")
        v = self._params.get(param, 0.0)
        if not unit:
            return v
        u = unit.upper()
        if u not in ("V", "MV"):
            raise ValueError(f"{self.device_name}: unsupported unit {unit!r}; use V/mV")
        default_unit = "V" if param == "voltage" else "mV"
        # 缓存按默认单位语义：voltage=V / offset=mV
        if u == default_unit:
            return v
        return v * (1000.0 if (default_unit == "V") else 1e-3)

    def __repr__(self) -> str:
        return (
            f"ElectrodeAdapter({self.device_name!r}, "
            f"{self._ip}:{self._port} {self._channel})"
        )


def _to_volt(value: Union[float, int, str], unit: str) -> float:
    """把电压值换算为 V。unit ∈ {'V','MV'}（大小写不敏感）。"""
    if unit == "V":
        return float(value)
    if unit == "MV":
        return float(value) / 1000.0
    raise ValueError(f"unsupported voltage unit {unit!r}; use V or mV")