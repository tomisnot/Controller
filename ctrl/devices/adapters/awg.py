"""
devices/adapters/awg.py — AWG 波形适配器（Siglent SDG 系列）

WaveformPort 子类：
- SiglentSDGAdapter — 参数化 AWG 适配器，支持 device_name 覆盖多台 AWG

统一参数名映射（docs/bridge_param_names.md §3.8）：
    waveform_name   — 波形槽位名称（已上传波形标识）
    output_state   — 输出开关（ON/OFF）
    frequency      — 载波频率（Hz）
    voltage        — 电压幅度（Vpp）
    offset         — 直流偏移（V）
    phase          — 相位（°）
    waveform_type  — 波形类型（SINE/DC/RAMP/PULSE/ARB）

SCPI 命令（对齐 sim/scpi_devices.py siglent_sdg_table）：
    C{n}:BSWV WVTP,<type>   — 波形类型
    C{n}:BSWV FRQ,<val>Hz   — 频率
    C{n}:BSWV AMP,<val>Vpp  — 幅度
    C{n}:BSWV OFST,<val>    — 直流偏移
    C{n}:BSWV PHSE,<val>    — 相位
    C{n}:WVDT WVNM,<name>,FREQ,<f>,AMPL,<a>,OFST,<o>,PHASE,<p>,WAVEDATA,<data>
                              — 上传波形（含 data payload，latin-1 编码）
    C{n}:ARWV NAME,<name>   — 激活已有波形
    C{n}:OUTP ON|OFF        — 输出开关
    *TRG                    — 触发

双路径 I/O（对齐 ElectrodeAdapter）：
- SIM（wiring 已激活）：直接调用 sim.scpi_engine.Engine.write/query，
  完全绕过 socket 和 ack 排空问题；
- 真机：经 bridge.connection.ConnectionManager → socket 后端。

实现策略：ConnectionManager + SCPI 命令（策略②）。
原因：驱动类 OneAWG 强依赖 Qt GUI（QtWidgets.QMainWindow），无法独立实例化。
适配器用 SCPI 命令自行实现，与 ElectrodeAdapter 一致，sim 可测。

黑盒纪律：不修改任何现有文件；不 import 线程/GUI 模块；独立可测。
"""

from __future__ import annotations

import os
import re
import socket
import struct
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple, Union

# 确保项目根在 sys.path（供 bridge / sim 导入）
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ctrl.bridge.ports import DevicePort, DeviceStatus, WaveformPort, Waveform
from ctrl.bridge.connection import get_manager
# t82 R2：socket 后端连接失效自动重连+单次重试
from ctrl.devices.adapters._conn_retry import run_with_reconnect
from ctrl.devices.adapters.protocols import PROTOCOLS


# ---------------------------------------------------------------------------
# sim wiring 探测（缓存成功结果）
# ---------------------------------------------------------------------------

_WIRING_MOD: Optional[Any] = None


def _active_wiring() -> Optional[Any]:
    """返回 sim.wiring.Wiring 实例（未安装 → None）。"""
    global _WIRING_MOD
    if _WIRING_MOD is None:
        try:
            from ctrl.sim import wiring as mod
            _WIRING_MOD = mod
        except ImportError:
            return None
    return _WIRING_MOD.get_wiring()


def _is_sim_mode() -> bool:
    v = os.environ.get("SIM_MODE", "").strip().lower()
    return v in ("1", "true", "yes", "on")


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

_AWG_REGISTRY_CMD_TABLE = "siglent_sdg"


# ---------------------------------------------------------------------------
# _AWGSocketBackend — 真机 socket 后端（hardware 路径用）
# ---------------------------------------------------------------------------

class _AWGSocketBackend:
    """真机 AWG socket 后端（hardware 路径）。

    注意：sim 路径不走此类，由 SiglentSDGAdapter._send() 直接调用 Engine。
    """
    __slots__ = ("ip", "port", "_sock", "_lock")

    def __init__(self, ip: str, port: int) -> None:
        self.ip = ip
        self.port = port
        self._sock: Optional[socket.socket] = None
        self._lock = threading.RLock()

    def is_open(self) -> bool:
        if self._sock is None:
            return False
        try:
            return not self._sock._closed  # type: ignore[attr-defined]
        except Exception:
            return False

    def open(self) -> None:
        with self._lock:
            if self.is_open():
                return
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._sock.settimeout(5.0)
            self._sock.connect((self.ip, self.port))

    def close(self) -> None:
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    self._sock.close()
                except Exception:
                    pass
                self._sock = None

    def write(self, data: str, encoding: str = "latin-1") -> None:
        """发送命令字符串，后跟 "\n"。

        编码默认 latin-1：Siglent AWG WVDT WAVEDATA 字段携带原始 16-bit
        采样值（latin-1），必须用 latin-1 而非 ascii 才能正确传输。

        t82 R2：连接失效（真机 10053/10054/peer closed）→ 自动重连一次+
        重试该命令一次。
        """
        with self._lock:
            if not self.is_open():
                raise ConnectionError(f"AWG[{self.ip}:{self.port}]: not open")
            run_with_reconnect(self, self._write_once, data, encoding,
                               log_tag=f" AWG[{self.ip}:{self.port}]")

    def _write_once(self, data: str, encoding: str = "latin-1") -> None:
        if isinstance(data, str):
            data = data.encode(encoding)
        self._sock.sendall(data + b"\n")  # type: ignore[union-attr]
        # 短暂排空真机可能的 echo（200ms 超时）
        try:
            self._sock.settimeout(0.2)  # type: ignore[union-attr]
            while True:
                try:
                    chunk = self._sock.recv(64)  # type: ignore[union-attr]
                    if not chunk:
                        break
                except socket.timeout:
                    break
        except Exception:
            pass
        finally:
            try:
                self._sock.settimeout(5.0)  # type: ignore[union-attr]
            except Exception:
                pass

    def query(self, cmd: str, timeout: float = 2.0) -> str:
        """t82 R2：连接失效自动重连一次+重试一次（同 write）。"""
        with self._lock:
            if not self.is_open():
                raise ConnectionError(f"AWG[{self.ip}:{self.port}]: not open")
            return run_with_reconnect(self, self._query_once, cmd, timeout,
                                      log_tag=f" AWG[{self.ip}:{self.port}]")

    def _query_once(self, cmd: str, timeout: float = 2.0) -> str:
        self._sock.sendall(cmd.encode("latin-1") + b"\n")  # type: ignore[union-attr]
        self._sock.settimeout(timeout)  # type: ignore[union-attr]
        chunks: List[bytes] = []
        try:
            while True:
                try:
                    chunk = self._sock.recv(4096)  # type: ignore[union-attr]
                    if not chunk:
                        break
                    chunks.append(chunk)
                except socket.timeout:
                    break
        finally:
            self._sock.settimeout(5.0)  # type: ignore[union-attr]
        return b"".join(chunks).decode("latin-1", errors="replace").strip()


# ---------------------------------------------------------------------------
# SiglentSDGAdapter — 波形适配器基类
# ---------------------------------------------------------------------------

class SiglentSDGAdapter(WaveformPort):
    """Siglent SDG 系列 AWG 波形适配器（WaveformPort）。

    双路径 I/O（对齐 ElectrodeAdapter）：
    - SIM（wiring 已激活）：直接调用 Engine.write/query，完全绕过 socket；
    - 真机：经 ConnectionManager → _AWGSocketBackend。

    参数化字段：
        device_name    — 设备逻辑名（对应 instrument_registry.json engine_name）
        ip             — TCP IP 地址
        port           — TCP 端口（默认 5025）
        channel        — 物理通道编号（1 或 2，默认 1）

    统一参数名（set/get）：
        waveform_name  — 波形槽位名称（已上传波形标识）
        output_state   — 输出开关（"ON" / "OFF"）
        frequency      — 载波频率（Hz）
        voltage        — 电压幅度（Vpp）
        offset         — 直流偏移（V，默认 0）
        phase          — 相位（°，默认 0）
        waveform_type  — 波形类型（SINE / DC / RAMP / PULSE / ARB）

    SCPI 命令流（upload_waveform）：
        1. C{n}:BSWV WVTP,ARB      — 设波形类型为 ARB
        2. C{n}:WVDT WVNM,<name>,FREQ,<freq>,AMPL,<amp>,OFST,<ofst>,
              PHASE,<phase>,WAVEDATA,<data>
                                       — 上传波形（latin-1 编码 payload）
        3. C{n}:ARWV NAME,<name>    — 激活波形

    trigger()：发送 "*TRG"（通用触发命令）。
    """

    # ------------------------------------------------------------------
    # 说明书（t68 P0b-3：复杂族迁移）
    # ------------------------------------------------------------------
    DEVICE_META = dict(
        name="AWG",           # 子类覆写具体名
        kind="complex",       # 波形编辑/独立窗口入口
        connection=dict(driver="socket", ip=None, port=5025, channel=None),  # 子类覆写
    )
    # _PARAMS 单表替代 _SUPPORTED_PARAMS：规范名→{别名/类型/单位/可时序}
    # 兼容层：bridge.ports._declared_param_names() 有 _PARAMS 时优先 dict 键序
    _PARAMS: Dict[str, dict] = {
        "frequency":      dict(aliases=("freq",),        type="float", unit="Hz",     timing=True),
        "voltage":        dict(aliases=("volt", "amp"),  type="float", unit="Vpp",   timing=False),
        "offset":         dict(aliases=("ofst",),        type="float", unit="V",     timing=False),
        "phase":          dict(aliases=("phse",),        type="float", unit="deg",   timing=False),
        "output_state":   dict(aliases=("outp",),        type="enum",  options=("ON","OFF")),
        "waveform_type":  dict(aliases=("wvtp",),        type="enum",  options=("SINE","DC","RAMP","PULSE","ARB")),
    }
    # 复杂设备命令模式：波形上传流程序列（doc-only，引擎表另见 COMMAND_PATTERNS）
    UPLOAD_FLOW = [
        "{ch}:BSWV WVTP,ARB",
        '{ch}:WVDT WAVENAME,<name>,FREQ,<f>,AMPL,<a>,OFST,<o>,PHASE,<p>,WAVEDATA,<data>',
        "{ch}:ARWV NAME,<name>",
    ]
    # t118 S1：协议声明（单一事实源）——Siglent AWG 族 registry cmd_table=siglent_sdg
    CMD_TABLE: str = "siglent_sdg"
    COMMAND_PATTERNS: Any = PROTOCOLS["siglent_sdg"]
    # 旧声明保留（兼容层 fallback；_declared_param_names() 有 _PARAMS 时不读此属性）
    _SUPPORTED_PARAMS: Tuple[str, ...] = (
        "frequency", "voltage", "offset", "phase",
        "output_state", "waveform_type",
    )

    def __init__(
        self,
        device_name: Optional[str] = None,
        ip: Optional[str] = None,
        port: Optional[int] = None,
        channel: Optional[int] = None,
        **kwargs: Any,
    ) -> None:
        self._device_name = device_name or self.DEVICE_NAME
        self._ip = ip or self.DEFAULT_IP
        self._port = port if port is not None else self.DEFAULT_PORT
        self._channel = channel if channel is not None else self.DEFAULT_CHANNEL
        self._backend: Optional[_AWGSocketBackend] = None
        self._mgr = get_manager()
        self._registered = False
        self._opened = False
        self._params: Dict[str, Any] = {}
        # W1 t74：已上传波形缓存 {name: Waveform}（list/preview 数据源）
        self._waveforms: Dict[str, "Waveform"] = {}
        DevicePort.register_instance(self)

    # ------------------------------------------------------------------
    # DevicePort 公共接口
    # ------------------------------------------------------------------

    @property
    def name(self) -> str:
        return self._device_name

    def open(self) -> None:
        """建立连接（幂等）。

        SIM（wiring 在）：标记 opened，无需真实 socket。
        真机：ConnectionManager socket 后端建立持久连接。
        """
        if self._opened:
            return
        w = _active_wiring()
        if w is not None:
            if not w.get_engine().has(self._device_name):
                raise ConnectionError(
                    f"[{self._device_name}] sim wiring installed but engine lacks device; "
                    f"registry may be outdated"
                )
            self._opened = True
            return
        if _is_sim_mode():
            raise ConnectionError(
                f"[{self._device_name}] SIM_MODE set but sim wiring not installed; "
                f"call sim_bootstrap.enable_wiring_all() before opening"
            )
        # 真机路径
        self._ensure_registered()
        entry = self._mgr.get(self._device_name)
        entry.open()
        self._opened = True

    def close(self) -> None:
        if not self._opened:
            return
        if _active_wiring() is None:
            self._mgr.close(self._device_name)
        self._opened = False

    def status(self) -> DeviceStatus:
        return DeviceStatus(
            connected=self._opened,
            extra={"ip": self._ip, "channel": self._channel, "port": self._port},
        )

    # ------------------------------------------------------------------
    # 内部通道（双路径）
    # ------------------------------------------------------------------

    def _ensure_registered(self) -> None:
        """幂等注册到 ConnectionManager（真机 socket 路径用）。"""
        if not self._registered:
            self._mgr.register(
                name=self._device_name,
                backend_type="socket",
                config={"ip": self._ip, "port": self._port},
            )
            self._registered = True

    def _send(self, cmd: str) -> None:
        """把一条 SCPI 写命令发到设备（sim → 引擎；真机 → socket）。

        latin-1 编码：WVDT 的 WAVEDATA 携带 16-bit 采样值。
        """
        w = _active_wiring()
        if w is not None:
            eng = w.get_engine()
            if not eng.has(self._device_name):
                raise ConnectionError(
                    f"[{self._device_name}] engine lacks device (registry outdated?)"
                )
            eng.write(self._device_name, cmd)
            return
        if _is_sim_mode():
            raise ConnectionError(
                f"[{self._device_name}] SIM_MODE set but sim wiring not installed; "
                f"call sim_bootstrap.enable_wiring_all() first"
            )
        self._ensure_registered()
        entry = self._mgr.get(self._device_name)
        entry.write(cmd + "\n")  # 注意：ConnectionEntry.write() 不自动加 \n

    def _query(self, cmd: str) -> str:
        """发一条 SCPI 查询，返回响应（sim → 引擎；真机 → socket）。"""
        w = _active_wiring()
        if w is not None:
            eng = w.get_engine()
            if not eng.has(self._device_name):
                raise ConnectionError(
                    f"[{self._device_name}] engine lacks device (registry outdated?)"
                )
            return eng.query(self._device_name, cmd)
        if _is_sim_mode():
            raise ConnectionError(
                f"[{self._device_name}] SIM_MODE set but sim wiring not installed; "
                f"call sim_bootstrap.enable_wiring_all() first"
            )
        self._ensure_registered()
        entry = self._mgr.get(self._device_name)
        return entry.query(cmd)

    # ------------------------------------------------------------------
    # SetpointPort 兼容方法
    # ------------------------------------------------------------------

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定 AWG 参数（统一参数名）。

        支持参数：
            frequency（Hz）、voltage（Vpp）、offset（V）、
            phase（°）、output_state（ON/OFF）、waveform_type（类型名）。
        """
        ch = self._channel
        if param == "frequency":
            hz = float(value)
            self._send(f"C{ch}:BSWV FRQ,{hz}Hz")
        elif param == "voltage":
            self._send(f"C{ch}:BSWV AMP,{float(value)}Vpp")
        elif param == "offset":
            self._send(f"C{ch}:BSWV OFST,{float(value)}")
        elif param == "phase":
            self._send(f"C{ch}:BSWV PHSE,{float(value)}")
        elif param == "output_state":
            v = "ON" if value in (1, True, "ON", "1") else "OFF"
            self._send(f"C{ch}:OUTP {v}")
        elif param == "waveform_type":
            self._send(f"C{ch}:BSWV WVTP,{value}")
        else:
            raise ValueError(f"{self._device_name}: unknown param {param!r}")

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取 AWG 参数（目前仅 output_state 可直接读）。"""
        if param == "output_state":
            resp = self._query(f"C{self._channel}:OUTP?")
            return resp.strip()
        raise NotImplementedError(
            f"{self._device_name}: get({param!r}) not implemented for AWG"
        )

    # ------------------------------------------------------------------
    # WaveformPort 核心接口
    # ------------------------------------------------------------------

    def upload_waveform(self, waveform: Waveform) -> None:
        """上传波形到 AWG。

        Waveform.name       — 波形在设备内的标识名
        Waveform.arrays     — {"ch1": [...]} 或 {"ch1": [...], "ch2": [...]}
                              若只有一路数据，使用 self._channel
        Waveform.time_axis  — 秒（shape N），用于从 arrays 还原采样率
        Waveform.params     — 可选 extra：
            frequency（Hz）   载波频率，默认 1e6
            amplitude（Vpp）  幅度，默认 1.0
            offset（V）       直流偏移，默认 0
            phase（°）        相位，默认 0
        """
        ch = self._channel
        name = waveform.name or "default_waveform"

        # 从 params 取载波参数
        freq = waveform.params.get("frequency", 1e6)   # Hz
        amp = waveform.params.get("amplitude", 1.0)    # Vpp
        offset = waveform.params.get("offset", 0.0)    # V
        phase = waveform.params.get("phase", 0.0)      # deg

        # 从 arrays 取波形数据
        if not waveform.arrays:
            raise ValueError(f"{self._device_name}: Waveform.arrays is empty")

        # 取本通道对应的数据（默认取第一个 channel key）
        ch_keys = list(waveform.arrays.keys())
        data_key = ch_keys[0]
        data_array = waveform.arrays[data_key]

        # 归一化 data_array 到 [-1, 1] float 序列
        numeric_data = self._normalize_to_16bit(data_array)

        # 编码为 latin-1 字符串（AWG WVDT WAVEDATA 要求）
        encoded_data = self._encode_16bit_latin1(numeric_data)

        # 步骤 1：设波形类型为 ARB
        self._send(f"C{ch}:BSWV WVTP,ARB")

        # 步骤 2：发 WVDT（完整命令，含 latin-1 waveform data payload）
        # sim 引擎 siglent_sdg_table WVDT 模式捕获 WAVEDATA 到 .wv.csv
        wd_pattern = (
            f"C{ch}:WVDT WVNM,{name},"
            f"FREQ,{freq},"
            f"AMPL,{amp},"
            f"OFST,{offset},"
            f"PHASE,{phase},"
            f"WAVEDATA,{encoded_data}"
        )
        self._send(wd_pattern)

        # 步骤 3：激活波形
        self._send(f"C{ch}:ARWV NAME,{name}")
        # W1 t74：记录缓存（list_waveforms/preview_waveform 数据源）
        self._waveforms[name] = waveform

    # ------------------------------------------------------------------
    # W1 t74：波形能力（list/preview）——供 bridge.list_waveforms /
    # preview_waveform 鸭子分发；未上传波形时安全返回
    # ------------------------------------------------------------------

    def list_waveforms(self) -> list:
        """列出已上传波形名（本适配器缓存；设备侧槽位枚举属后续增强）。"""
        return list(self._waveforms.keys())

    def preview_waveform(self, name: Optional[str] = None) -> dict:
        """返回波形预览数据（供 GUI pyqtgraph 绘制）。

        Returns:
            {name, time_axis, arrays}——arrays 为 {channel: list/ndarray}；
            未找到指定波形时返回空 dict（调用方画空图）。
        """
        wf = None
        if name is not None:
            wf = self._waveforms.get(name)
        elif self._waveforms:
            wf = next(iter(self._waveforms.values()))
        if wf is None:
            return {"name": name or "", "time_axis": [], "arrays": {}}
        return {
            "name": wf.name,
            "time_axis": list(wf.time_axis or []),
            "arrays": wf.arrays,
        }

    def trigger(self) -> None:
        """触发 AWG 播放已上传的波形。

        AWG 触发模式必须在 upload_waveform 之前用 set(output_state=ON) 配置好。
        本方法发 "*TRG" 通用触发命令。
        """
        self._send("*TRG")

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_to_16bit(data) -> List[float]:
        """将波形数据归一化到 [-1.0, 1.0] float 列表。"""
        try:
            import numpy as np
            arr = np.asarray(data, dtype=float)
        except Exception:
            arr = data

        try:
            import numpy as np
            max_abs = float(np.max(np.abs(arr)))
        except Exception:
            vals = [abs(float(v)) for v in data]
            max_abs = max(vals) if vals else 1.0

        if max_abs == 0:
            return [0.0] * len(arr)

        try:
            import numpy as np
            return (arr / max_abs).tolist()
        except Exception:
            return [float(v) / max_abs for v in data]

    @staticmethod
    def _encode_16bit_latin1(norm_data: List[float]) -> str:
        """将 [-1, 1] float 归一化数据编码为 latin-1 字符串（AWG 协议）。

        AWG 使用 little-endian 16-bit 2's complement。
        """
        import struct
        encoded_bytes = b"".join(
            struct.pack("<h", int(max(-32767, min(32767, round(v * 32767)))))
            for v in norm_data
        )
        return encoded_bytes.decode("latin-1", errors="replace")


# ---------------------------------------------------------------------------
# 具体设备适配器（参数化 SiglentSDGAdapter）
# ---------------------------------------------------------------------------

class BlueAWGAdapter(SiglentSDGAdapter):
    """Blue 激光 AOM AWG（192.168.1.22 CH1）。

    对应 device_inventory_baseline.md §2：AWG#1 CH1。
    """
    DEVICE_NAME = "AWG_BlueAOM"
    # t69 P1a：登记名（SCPI 引擎名）——与 limb_map 登记一致，发现器据此装配
    DEVICE_NAMES = ("AWGGenerator", "AWG_BlueAOM")
    DEFAULT_IP = "192.168.1.22"
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 1
    # t118：registry cmd_table=keysight_awg（AWGGenerator 引擎表）
    CMD_TABLE: str = "keysight_awg"
    COMMAND_PATTERNS: Any = PROTOCOLS["keysight_awg"]
    # t118 S2：连接说明书（单一事实源）——connections 按名声明：仅 AWGGenerator
    # 是 registry/spec 设备（pyvisa USB）；AWG_BlueAOM 为 registry 外 AWG 页卡片
    # （无 spec/引擎派生，构造走 DEFAULT_IP 兜底）。
    DEVICE_META = dict(
        kind="complex",
        connections={
            "AWGGenerator": dict(
                driver="pyvisa", address="USB0::0x0957::0x5407::MY53700323::0::INSTR"),
        },
    )


class BlueAWGAdapter_CH2(SiglentSDGAdapter):
    """Blue 激光 AOM AWG（192.168.1.22 CH2）。"""
    DEVICE_NAME = "AWG_BlueAOM_CH2"
    # t69 P1a：登记名（SCPI 引擎名）
    DEVICE_NAMES = ("AWG_RedAOM",)
    DEFAULT_IP = "192.168.1.22"
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 2
    # t118 S2：registry 外 AWG 页卡片——显式无连接声明（不进 spec/引擎派生）
    DEVICE_META = dict(kind="complex", connection=None)


class AddressingAWGAdapter(SiglentSDGAdapter):
    """寻址 AWG（192.168.1.24 CH2）。"""
    DEVICE_NAME = "AWG_Addressing"
    # t69 P1a：登记名（SCPI 引擎名）
    DEVICE_NAMES = ("AddressingAWG",)
    DEFAULT_IP = "192.168.1.24"
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 2
    # t118 S2：registry 外 AWG 页卡片——显式无连接声明
    DEVICE_META = dict(kind="complex", connection=None)


class SPMWAWGAdapter(SiglentSDGAdapter):
    """SPMW AWG（192.168.1.24 CH1）。"""
    DEVICE_NAME = "AWG_SPMW"
    # t69 P1a：登记名（SCPI 引擎名）
    DEVICE_NAMES = ("SPMW_AWG",)
    DEFAULT_IP = "192.168.1.24"
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 1
    # t118 S2：registry 外 AWG 页卡片——显式无连接声明
    DEVICE_META = dict(kind="complex", connection=None)


class PDMWAWGAdapter(SiglentSDGAdapter):
    """PDMW AWG（另一台，IP TBD CH1）。"""
    DEVICE_NAME = "AWG_PDMW"
    # t69 P1a：登记名（SCPI 引擎名）
    DEVICE_NAMES = ("PDM_AWG",)
    DEFAULT_IP = "192.168.1.25"
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 1
    # t118 S2：registry 外 AWG 页卡片——显式无连接声明
    DEVICE_META = dict(kind="complex", connection=None)


class AWGVxAdapter(SiglentSDGAdapter):
    """电极偏置 AWG Vx（Keysight 33600，t115 从模板转 AWG 页卡片）。"""
    DEVICE_NAME = "AWG_Vx"
    DEVICE_NAMES = ("AWG_Vx",)
    DEFAULT_IP = ""
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 1
    # t118：registry cmd_table=keysight_awg（Vx/Vy/Vz 走 keysight 引擎表）
    CMD_TABLE: str = "keysight_awg"
    COMMAND_PATTERNS: Any = PROTOCOLS["keysight_awg"]
    # t118 S2：连接说明书（pyvisa GPIB0::10，channel 1——与旧 registry 一致）
    DEVICE_META = dict(
        kind="complex",
        connection=dict(driver="pyvisa", address="GPIB0::10::INSTR", channel=1),
    )


class AWGVyAdapter(SiglentSDGAdapter):
    """电极偏置 AWG Vy（Keysight 33600，t115 从模板转 AWG 页卡片）。"""
    DEVICE_NAME = "AWG_Vy"
    DEVICE_NAMES = ("AWG_Vy",)
    DEFAULT_IP = ""
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 1
    # t118：registry cmd_table=keysight_awg
    CMD_TABLE: str = "keysight_awg"
    COMMAND_PATTERNS: Any = PROTOCOLS["keysight_awg"]
    # t118 S2：连接说明书（pyvisa USB0::0x0957::0x2C07，channel 1）
    DEVICE_META = dict(
        kind="complex",
        connection=dict(
            driver="pyvisa", address="USB0::0x0957::0x2C07::MY52810696::0::INSTR",
            channel=1),
    )


class AWGVzAdapter(SiglentSDGAdapter):
    """电极偏置 AWG Vz（Keysight 33600，t115 从模板转 AWG 页卡片）。"""
    DEVICE_NAME = "AWG_Vz"
    DEVICE_NAMES = ("AWG_Vz",)
    DEFAULT_IP = ""
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 2
    # t118：registry cmd_table=keysight_awg
    CMD_TABLE: str = "keysight_awg"
    COMMAND_PATTERNS: Any = PROTOCOLS["keysight_awg"]
    # t118 S2：连接说明书（pyvisa USB0::0x0957::0x2C07 同机 CH2）
    DEVICE_META = dict(
        kind="complex",
        connection=dict(
            driver="pyvisa", address="USB0::0x0957::0x2C07::MY52810696::0::INSTR",
            channel=2),
    )


class RamanModAWGAdapter(SiglentSDGAdapter):
    """Raman 调制 AWG（Siglent SDG，t115 从模板转 AWG 页卡片）。"""
    DEVICE_NAME = "RamanModAWG"
    DEVICE_NAMES = ("RamanModAWG",)
    DEFAULT_IP = ""
    DEFAULT_PORT = 5025
    DEFAULT_CHANNEL = 1
    # t118 S2：连接说明书（registry 一致：ip 待定 TBD，端口 5025）
    DEVICE_META = dict(
        kind="complex",
        connection=dict(driver="socket", ip="TBD", port=5025, channel=None),
    )
