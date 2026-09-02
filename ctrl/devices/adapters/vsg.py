"""
devices/adapters/vsg.py — VSG 波形适配器（Sinolink SLVS44A / R&S SMM100A）

WaveformPort 子类：
- VSGAdapter — Sinolink SLVS44A
- SM100AAdapter — R&S SMM100A

统一参数名（docs/bridge_param_names.md §3.7）：
    waveform_name  — 波形槽位名称
    arb_state    — 任意波形使能（0/1）
    iq_state     — IQ 调制开关（0/1）
    frequency    — 载波频率（Hz）
    power        — 输出功率（dBm）
    output_state — 输出开关（ON/OFF）

SCPI 命令（对齐 sim/scpi_devices.py vsg_slvs44a_table）：
    SOURce:BB:ARBitrary:STATe ON|OFF    — IQ/ARB 开关
    SOURce:IQ:STATe 0|1                — IQ 调制使能
    SOURce1:FREQuency:CW <freq>         — CW 载波频率
    SOURce1:POWer:LEVel:IMMediate:AMPlitude <val>
                                           — 载波功率
    SOURce:BB:POFFset,<phase>          — IQ 偏移
    SOURce:BB:ARBitrary:WSEGment:...   — 波形片段配置（.wv 传输）

双路径 I/O（对齐 ElectrodeAdapter / SiglentSDGAdapter）：
- SIM（wiring 已激活）：直接调用 Engine.write/query，完全绕过 socket；
- 真机：经 ConnectionManager → socket 后端。

注意：.wv 二进制文件上传（HISLIP/FTP）由驱动层处理；
本适配器通过 WSEGment SCPI 命令配置设备感知到波形数据。

黑盒纪律：不修改任何现有文件；不 import 线程/GUI 模块；独立可测。
"""

from __future__ import annotations

import os
import socket
import struct
import sys
import threading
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
# _VSGSocketBackend — 真机 socket 后端（hardware 路径用）
# ---------------------------------------------------------------------------

class _VSGSocketBackend:
    """真机 VSG socket 后端（hardware 路径）。

    注意：sim 路径不走此类，由 VSGAdapter._send() 直接调用 Engine。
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

    def write(self, data: str) -> None:
        """发送命令字符串，后跟 "\n"（ASCII 编码）。

        t82 R2：连接失效（真机 10053/10054/peer closed）→ 自动重连一次+
        重试该命令一次。
        """
        with self._lock:
            if not self.is_open():
                raise ConnectionError(f"VSG[{self.ip}:{self.port}]: not open")
            run_with_reconnect(self, self._write_once, data,
                               log_tag=f" VSG[{self.ip}:{self.port}]")

    def _write_once(self, data: str) -> None:
        self._sock.sendall(data.encode("ascii") + b"\n")  # type: ignore[union-attr]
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
                raise ConnectionError(f"VSG[{self.ip}:{self.port}]: not open")
            return run_with_reconnect(self, self._query_once, cmd, timeout,
                                      log_tag=f" VSG[{self.ip}:{self.port}]")

    def _query_once(self, cmd: str, timeout: float = 2.0) -> str:
        self._sock.sendall(cmd.encode("ascii") + b"\n")  # type: ignore[union-attr]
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
        return b"".join(chunks).decode("ascii", errors="replace").strip()


# ---------------------------------------------------------------------------
# VSGAdapter — Sinolink SLVS44A
# ---------------------------------------------------------------------------

class VSGAdapter(WaveformPort):
    """Sinolink SLVS44A 矢量信号发生器适配器（WaveformPort）。

    双路径 I/O（对齐 ElectrodeAdapter / SiglentSDGAdapter）：
    - SIM（wiring 已激活）：直接调用 Engine.write/query，完全绕过 socket；
    - 真机：经 ConnectionManager → _VSGSocketBackend。

    参数化字段：
        device_name — 设备逻辑名（registry 一致）
        ip         — SCPI IP（默认 192.168.1.27）
        port       — SCPI 端口（默认 5025）
        channel    — RF 通道编号（默认 1）

    统一参数名（set/get）：
        frequency（Hz）、power（dBm）、arb_state（ON/OFF）、
        iq_state（ON/OFF）、output_state（ON/OFF）、waveform_name（str）

    upload_waveform 流程（SCPI 命令）：
        1. SOURce:BB:ARBitrary:STATe OFF   — 关闭旧 ARB
        2. SOURce:IQ:STATe 0              — 关闭 IQ
        3. SOURce1:FREQuency:CW <freq>     — 设载波频率
        4. SOURce1:POWer:LEVel:IMMediate:AMPlitude <power> — 设功率
        5. SOURce:BB:POFFset,<phase>       — 设 IQ 偏移
        6. 配置 WSEGment：STATe 0 / NEW / FS / STATe 1
        7. SOURce:BB:ARBitrary:STATe ON    — 开启 ARB

    注意：.wv 二进制文件上传（HISLIP/FTP）由驱动层处理；
    本适配器通过 WSEGment SCPI 命令配置设备感知到波形数据。
    """

    DEVICE_NAME: str = "VSG_SinolinkSLVS44A"
    DEFAULT_IP: str = "192.168.1.27"
    DEFAULT_PORT: int = 5025
    DEFAULT_CHANNEL: int = 1
    # ------------------------------------------------------------------
    # 说明书（t68 P0b-3：复杂族迁移）
    # ------------------------------------------------------------------
    DEVICE_META = dict(
        name="VSG_SinolinkSLVS44A",
        kind="complex",       # IQ/ARB 波形编辑
        # t118 S2：连接说明书（单一事实源）。channel 不在此声明：registry 顶层
        # 无 channel 字段（DEFAULT_CHANNEL=1 兜底构造），spec.channel 保持 0。
        connection=dict(driver="socket", ip="192.168.1.27", port=5025),
    )
    _PARAMS: Dict[str, dict] = {
        "frequency":      dict(aliases=("freq",),      type="float", unit="Hz",     timing=True),
        "power":          dict(aliases=("pow",),       type="float", unit="dBm",    timing=False),
        "arb_state":      dict(aliases=("arb",),       type="enum",  options=("ON","OFF")),
        "iq_state":       dict(aliases=("iq",),        type="enum",  options=("ON","OFF")),
        "output_state":   dict(aliases=("outp",),      type="enum",  options=("ON","OFF")),
    }
    # 复杂设备命令模式：IQ/ARB/WSEGment 上传流程序列（doc-only）
    UPLOAD_FLOW = [
        "SOURce:BB:ARBitrary:STATe OFF",  # 关闭旧 ARB
        "SOURce:IQ:STATe 0",              # 关闭 IQ
        "SOURce1:FREQuency:CW <freq>",    # 设载波频率
        "SOURce1:POWer:LEVel:IMMediate:AMPlitude <power>",  # 设功率
        "SOURce:BB:POFFset,<phase>",      # 设 IQ 偏移
        "SOURce:BB:ARBitrary:WSEGment:...",  # WSEGment 配置
        "SOURce:BB:ARBitrary:STATe ON",   # 开启 ARB
    ]
    # t118 S1：协议声明（单一事实源）——VSG SLVS44A registry cmd_table=vsg_slvs44a
    CMD_TABLE: str = "vsg_slvs44a"
    COMMAND_PATTERNS: Any = PROTOCOLS["vsg_slvs44a"]
    # 旧声明保留（兼容层 fallback）
    _SUPPORTED_PARAMS: Tuple[str, ...] = (
        "frequency", "power", "arb_state", "iq_state", "output_state",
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
        self._backend: Optional[_VSGSocketBackend] = None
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
        """把一条 SCPI 写命令发到设备（sim → 引擎；真机 → socket）。"""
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
        """设定 VSG 参数。

        支持：frequency（Hz）、power（dBm）、arb_state（ON/OFF）、
        iq_state（ON/OFF）、output_state（ON/OFF）。
        """
        ch = self._channel
        if param == "frequency":
            hz = float(value)
            self._send(f"SOURce{ch}:FREQuency:CW {hz}")
        elif param == "power":
            self._send(f"SOURce{ch}:POWer:LEVel:IMMediate:AMPlitude {float(value)}")
        elif param == "arb_state":
            v = "ON" if value in (1, True, "ON", "1") else "OFF"
            self._send(f"SOURce:BB:ARBitrary:STATe {v}")
        elif param == "iq_state":
            v = "1" if value in (1, True, "ON", "1") else "0"
            self._send(f"SOURce:IQ:STATe {v}")
        elif param == "output_state":
            v = "ON" if value in (1, True, "ON", "1") else "OFF"
            self._send(f"OUTPut{ch} {v}")
        else:
            raise ValueError(f"{self._device_name}: unknown param {param!r}")

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取 VSG 参数。"""
        if param == "arb_state":
            resp = self._query(f"SOURce:BB:ARBitrary:STATe?").strip()
            return 1 if resp in ("1", "ON") else 0
        elif param == "frequency":
            resp = self._query(f"SOURce{self._channel}:FREQuency:CW?").strip()
            return float(resp)
        elif param == "power":
            resp = self._query(
                f"SOURce{self._channel}:POWer:LEVel:IMMediate:AMPlitude?"
            ).strip()
            return float(resp)
        raise NotImplementedError(
            f"{self._device_name}: get({param!r}) not implemented"
        )

    # ------------------------------------------------------------------
    # WaveformPort 核心接口
    # ------------------------------------------------------------------

    def upload_waveform(self, waveform: Waveform) -> None:
        """上传波形到 VSG。

        Waveform.name      — 波形标识名
        Waveform.arrays    — {"iq": (i_data, q_data)} 或 {"ch1": [...]}
        Waveform.params    — 可选 extra：
            frequency（Hz）  载波频率，默认 1e9
            power（dBm）     输出功率，默认 0.0
            clock（Hz）       采样时钟，默认 1e9
        """
        ch = self._channel
        name = waveform.name or "default_vsg_waveform"

        # 提取参数
        freq = waveform.params.get("frequency", 1e9)   # Hz
        power = waveform.params.get("power", 0.0)       # dBm
        clock = waveform.params.get("clock", 1e9)        # Hz

        # 步骤 1-2：关闭旧状态
        self._send("SOURce:BB:ARBitrary:STATe OFF")
        self._send("SOURce:IQ:STATe 0")

        # 步骤 3-4：设载波
        self._send(f"SOURce{ch}:FREQuency:CW {freq}")
        self._send(f"SOURce{ch}:POWer:LEVel:IMMediate:AMPlitude {power}")

        # 步骤 5：IQ 偏移
        self._send("SOURce:BB:POFFset,0")

        # 步骤 6：配置 WSEGment（.wv 传输通过 WSEGment 命令）
        # 驱动层用 HISLIP/FTP 传 .wv；SCPI WSEGment 配置设备内波形数据区域。
        # sim 引擎 vsg_slvs44a_table 捕获 WSEGment 命令并记录到日志。
        self._send(f"SOURce{ch}:BB:ARBitrary:WSEGment:STATe 0")
        self._send(
            f"SOURce{ch}:BB:ARBitrary:WSEGment:CONFigure:NEW "
            f"Sense:CHANnel{ch}:BB:ARBitrary:SEGMent:ALL"
        )
        self._send(
            f"SOURce{ch}:BB:ARBitrary:WSEGment:CONFigure:FS 0,{int(clock)}"
        )
        self._send(f"SOURce{ch}:BB:ARBitrary:WSEGment:STATe 1")

        # 步骤 7：开启 ARB
        self._send("SOURce:BB:ARBitrary:STATe ON")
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
        """触发 VSG 播放已配置的波形。

        发 *TRG 通用触发命令。
        """
        self._send("*TRG")


# ---------------------------------------------------------------------------
# SM100AAdapter — R&S SMM100A（备选）
# ---------------------------------------------------------------------------

class SM100AAdapter(VSGAdapter):
    """R&S SMM100A 矢量信号发生器适配器。

    与 VSGAdapter 基本兼容，但使用 keysight_awg 风格命令。
    地址：USB0::0x0AAD::0x0277::101586::0::INSTR（VISA）

    注：SMM100A 由 visa backend 处理；本适配器继承 VSGAdapter 语义，
    set/get 使用 keysight_awg 风格命令。
    """

    DEVICE_NAME = "VSG_RohdeSchwarz_SMM100A"
    DEFAULT_IP = "192.168.1.28"
    DEFAULT_PORT = 5025
    # t118：registry cmd_table=keysight_awg（SMM100A 走 keysight_awg 表）
    CMD_TABLE: str = "keysight_awg"
    COMMAND_PATTERNS: Any = PROTOCOLS["keysight_awg"]
    # t118 S2：连接说明书（单一事实源，替代 registry 条目；pyvisa USB TMC）
    DEVICE_META = dict(
        name="VSG_RohdeSchwarz_SMM100A",
        kind="complex",
        connection=dict(
            driver="pyvisa", address="USB0::0x0AAD::0x0277::101586::0::INSTR"),
    )
    # t68 P0b-3：SM100A 无 iq_state（继承基类 UPLOAD_FLOW）
    _PARAMS: Dict[str, dict] = {
        "frequency":      dict(aliases=("freq",),      type="float", unit="Hz",     timing=True),
        "power":          dict(aliases=("pow",),       type="float", unit="dBm",    timing=False),
        "arb_state":      dict(aliases=("arb",),       type="enum",  options=("ON","OFF")),
        "output_state":   dict(aliases=("outp",),      type="enum",  options=("ON","OFF")),
    }
    # 旧声明保留（兼容层 fallback）
    _SUPPORTED_PARAMS: Tuple[str, ...] = (
        "frequency", "power", "arb_state", "output_state",
    )

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """R&S SMM100A 参数设定（使用 Keysight AWG 风格命令）。"""
        ch = self._channel
        if param == "frequency":
            hz = float(value)
            self._send(f"SOURce{ch}:FREQuency {hz}")
        elif param == "power":
            self._send(f"SOURce{ch}:POWer:LEVel:IMMediate:AMPlitude {float(value)}")
        elif param == "arb_state":
            v = "ON" if value in (1, True, "ON", "1") else "OFF"
            self._send(f"SOURce:BB:ARBitrary:STATe {v}")
        elif param == "output_state":
            v = "ON" if value in (1, True, "ON", "1") else "OFF"
            self._send(f"OUTPut{ch} {v}")
        else:
            raise ValueError(f"{self._device_name}: unknown param {param!r}")
