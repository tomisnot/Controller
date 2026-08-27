"""
wiring — t5 SCPI 引擎接入层

把 sim/scpi_engine.py（t4）接到 ThreadRunExperiment16_Le_withelectrode.py 的
真实代码路径上，**不改 ThreadRunExperiment16 一行**。

两条接入路径：
1. **visa 路径**：stubs_pyvisa.StubInstrument.write/query 在 init 时查询
   instrument_registry 的 address→name 映射，若匹配则改走
   sim.scpi_engine.Engine.write/query。
2. **socket 路径**：monkey-patch `socket.create_connection`，把
   192.168.1.X:5025 的连接重定向到本机 ScpiTCPServer。
   每个设备独立 server（127.0.0.1:0 → OS 分配端口），首行协议 "DEVICE <name>"
   把当前 socket 关联到 Engine 中的具体 device。

用法（被 sim_bootstrap.enable_wiring 调用）：
    from sim.wiring import Wiring, install, uninstall
    w = install(registry_path="sim/instrument_registry.json")
    # ... 测试 ...
    uninstall()

设计原则：
- 全部 sim 模式内（SIM_MODE=1 + force=True）
- 真实 socket 行为零影响（patch 只在 install/uninstall 之间）
- StubInstrument 不在 registry 中时保持 t1 的 no-op 行为（向后兼容）
- 进程内 Engine + TCP server 双端点共用同一命令表
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple

# 兼容 sim 包外的 import（Controller 根目录 import）
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from sim.scpi_engine import Engine, ScpiTCPServer
from sim.scpi_devices import register_all_from_registry, register_3d_electrode_devices


# 防止重复 patch
_PATCH_DONE = False
_ORIG_CREATE_CONNECTION: Optional[Any] = None

# 进程内单例（被 enable_wiring 与 StubInstrument 共享）
_wiring: Optional["Wiring"] = None


def get_wiring() -> Optional["Wiring"]:
    """供 StubInstrument 等查询当前 wiring 状态。"""
    return _wiring


# -----------------------------------------------------------------------------
# 路由表构建
# -----------------------------------------------------------------------------
def _build_address_routes(registry: Dict[str, Any]) -> Dict[str, str]:
    """构建 visa address → engine device name 的映射。

    支持格式：
      - "GPIB::19"               → "MWCarrier"
      - "GPIB0::10::INSTR"       → "AWG_Vx"
      - "USB0::0x0957::..."      → "AWG_Vy"/"AWG_Vz"/"AWGGenerator"
      - "TCPIP::192.168.1.27"    → 走 socket 路径（仍可查 name，SCPI 由 socket 端处理）
    """
    routes: Dict[str, str] = {}
    for name, info in registry.get("instruments", {}).items():
        if not isinstance(info, dict):
            continue  # 跳过注释键（_comment_*）等非设备条目
        if name in ("NI_DAQ", "Arduino"):
            continue
        for addr_key in ("address", "visa_address", "gpib", "addr"):
            a = info.get(addr_key)
            if a:
                routes[str(a)] = name
    return routes


def _build_socket_routes(registry: Dict[str, Any]):
    """构建 socket 路由（t70 三元身份：不再互相覆盖）。

    返回 (routes, devices_by_address)：
      - routes: {(ip, port): primary_name}  —— patch 重定向/默认设备用；
        primary = 该地址**最先注册**的设备（原实现后注册者覆盖先注册者，
        RB2 被 RB3 顶掉 → RB2 命令语义错位进 RB3，t64 附发 bug①）。
      - devices_by_address: {(ip, port): [name, ...]} —— 同 IP 多通道设备的
        完整枚举（RB2/RB3、Coolmot/Coolpush、Repump/RamanRepump、
        TrapRF/MT、OP/PushOP、3D 电极 labels 等）。TCP 层只有 (ip,port)
        两级坐标，通道(channel)不在连接地址上——同一物理盒子多逻辑设备的
        **每次连接归属**由首行 "DEVICE <name>" 协议区分（ScpiTCPServer
        已支持；rf/rf_extra 后端负责发送）。channel 值仍随 meta 记录，
        供审计与 (ip,port,channel) 三元交叉校验。
    """
    routes: Dict[Tuple[str, int], str] = {}
    devices_by_address: Dict[Tuple[str, int], List[str]] = {}

    def _add(ip: str, port: int, name: str) -> None:
        key = (ip, port)
        names = devices_by_address.setdefault(key, [])
        if name not in names:
            names.append(name)
        routes.setdefault(key, name)  # 先注册者为 primary（不再 last-wins 覆盖）

    for name, info in registry.get("instruments", {}).items():
        if not isinstance(info, dict):
            continue  # 跳过注释键（_comment_*）等非设备条目
        ip = info.get("ip")
        port = info.get("port")
        if ip and port:
            _add(str(ip), int(port), name)
        # 3D 电极：labels 子表里每个 label 一个独立设备
        labels = info.get("labels")
        if isinstance(labels, dict):
            for label, linfo in labels.items():
                l_ip = linfo.get("ip") if isinstance(linfo, dict) else None
                l_port = linfo.get("port") if isinstance(linfo, dict) else None
                if l_port is None:
                    l_port = info.get("port")
                if l_ip and l_port:
                    _add(str(l_ip), int(l_port), linfo.get("engine_name", label))
    return routes, devices_by_address


# -----------------------------------------------------------------------------
# Wiring 主体
# -----------------------------------------------------------------------------
class Wiring:
    """进程内 SCPI 引擎接入管理器。

    - engine：sim.scpi_engine.Engine（已注册 15 仪器）
    - visa_routes：address → name
    - socket_routes：(ip, port) → primary name（该地址最先注册设备；patch 重定向用）
    - devices_by_address：(ip, port) → [name,...]（t70：同址多通道全枚举，不覆盖）
    - tcp_servers：device name → ScpiTCPServer（同址设备共享该地址唯一 server）
    - socket_to_device：socket file descriptor → device name（首行 DEVICE 协议）
    """
    def __init__(self, engine: Engine, visa_routes: Dict[str, str],
                 socket_routes: Dict[Tuple[str, int], str],
                 tcp_servers: Dict[str, ScpiTCPServer],
                 port_map: Dict[Tuple[str, int], int],
                 waveform_root: str,
                 devices_by_address: Optional[Dict[Tuple[str, int], List[str]]]
                 = None) -> None:
        self.engine = engine
        self.visa_routes = visa_routes
        self.socket_routes = socket_routes
        self.tcp_servers = tcp_servers
        self.port_map = port_map  # (ip, port) -> actual local port
        self.waveform_root = waveform_root
        # t70：同址设备全枚举（缺省按 primary 单值兼容构造）
        self.devices_by_address: Dict[Tuple[str, int], List[str]] = (
            devices_by_address
            if devices_by_address is not None
            else {k: [v] for k, v in socket_routes.items()})

    def name_from_visa_address(self, address: str) -> Optional[str]:
        return self.visa_routes.get(address)

    def name_from_socket_target(self, ip: str, port: int) -> Optional[str]:
        return self.socket_routes.get((ip, port))

    def names_from_socket_target(self, ip: str, port: int) -> List[str]:
        """该 (ip,port) 地址上全部逻辑设备（t70 三元身份，含同 IP 双通道）。"""
        return list(self.devices_by_address.get((ip, port), []))

    def address_of_device(self, name: str) -> Optional[Tuple[str, int]]:
        """设备名 → 其 (ip,port) 原地址（每台可匹配自己；含被 primary 让位的设备）。"""
        for key, names in self.devices_by_address.items():
            if name in names:
                return key
        return None

    def get_engine(self) -> Engine:
        return self.engine

    def get_command_log(self, name: str) -> List[Dict[str, Any]]:
        return self.engine.get_command_log(name)

    def get_state(self, name: str) -> Dict[str, Any]:
        return self.engine.get_state(name)

    def get_captured_paths(self, name: str) -> List[str]:
        return self.engine.get_captured_paths(name)

    def summary(self) -> Dict[str, Any]:
        return {
            "visa_routes": dict(self.visa_routes),
            "socket_routes": {f"{ip}:{p}": n for (ip, p), n in self.socket_routes.items()},
            # t70：同址全枚举（审计"每台可匹配自己"）
            "devices_by_address": {
                f"{ip}:{p}": list(names)
                for (ip, p), names in self.devices_by_address.items()
            },
            "port_map": {f"{ip}:{p}": actual for (ip, p), actual in self.port_map.items()},
            "engine_summary": self.engine.summary(),
            "waveform_root": self.waveform_root,
        }


# -----------------------------------------------------------------------------
# socket monkey-patch — 复用原始 create_connection（无五重复分支）
# -----------------------------------------------------------------------------
def _patched_create_connection(address, *args, **kwargs):
    """socket.create_connection 的 monkey-patch。

    若目标在 wiring.socket_routes 中 → 改连 127.0.0.1:actual_local_port。
    否则保持原行为（透传给原始 create_connection）。
    """
    global _ORIG_CREATE_CONNECTION
    _orig = _ORIG_CREATE_CONNECTION or socket.create_connection

    if _wiring is None:
        return _orig(address, *args, **kwargs)

    # 解析 address
    if isinstance(address, tuple) and len(address) == 2:
        host, port = address
    else:
        return _orig(address, *args, **kwargs)

    target = _wiring.name_from_socket_target(host, port)
    if target is None:
        return _orig(address, *args, **kwargs)

    actual_port = _wiring.port_map.get((host, port))
    if actual_port is None:
        return _orig(address, *args, **kwargs)

    return _orig(("127.0.0.1", actual_port), *args, **kwargs)


# -----------------------------------------------------------------------------
# install / uninstall
# -----------------------------------------------------------------------------
def install(registry_path: Optional[str] = None,
            waveform_root: Optional[str] = None) -> Wiring:
    """安装 SCPI 引擎接线（visa + socket）。

    - 注册 15 仪器到 Engine（按 t4 规则）
    - 给每个 socket-route 设备起 ScpiTCPServer（127.0.0.1:OS 分配）
    - monkey-patch socket.create_connection
    - 暴露给 stubs_pyvisa 通过 get_wiring()

    **幂等**：若已安装，直接返回现有实例。
    **异常安全**：初始化中途抛异常时，自动调 uninstall() 完整回滚。

    返回 Wiring 对象供 t6 / verifier 查命令日志/状态/波形。
    """
    global _PATCH_DONE, _ORIG_CREATE_CONNECTION, _wiring

    # B2 fix: 幂等 — 已安装则直接返回现有实例
    if _wiring is not None:
        return _wiring

    # 默认注册表路径
    if registry_path is None:
        registry_path = os.path.join(_ROOT, "sim", "instrument_registry.json")
    if not os.path.isfile(registry_path):
        raise FileNotFoundError(f"instrument_registry.json not found: {registry_path}")
    with open(registry_path, "r", encoding="utf-8") as f:
        registry = json.load(f)

    # 默认波形根
    if waveform_root is None:
        waveform_root = os.path.join(_ROOT, "sim_output", "waveforms")
    os.makedirs(waveform_root, exist_ok=True)

    # B3 fix: 异常安全 — 所有初始化步骤包在 try 内，失败时 uninstall 回滚
    try:
        # 构造 Engine + 注册 15 仪器
        engine = Engine(waveform_root=waveform_root)
        register_all_from_registry(engine, registry)
        # t22: 3D 电极 labels (V000~V111) 逐个注册进 Engine（labels 不走 register_all_from_registry）
        register_3d_electrode_devices(engine)

        # 构造 visa 路由表 + socket 路由（t70：primary 映射 + 同址全枚举）
        visa_routes = _build_address_routes(registry)
        socket_routes, devices_by_address = _build_socket_routes(registry)

        # 给每个 socket-route **地址**起一个 TCP server（同址多逻辑设备共用
        # 唯一 server——TCP 地址无法区分 channel，每次连接归属由首行
        # "DEVICE <name>" 协议区分；default_device 只兜底无问候连接）。
        tcp_servers: Dict[str, ScpiTCPServer] = {}
        port_map: Dict[Tuple[str, int], int] = {}
        for (ip, port), primary in socket_routes.items():
            srv = ScpiTCPServer(engine, host="127.0.0.1", port=0, default_device=primary)
            actual = srv.start()
            port_map[(ip, port)] = actual
            # t70：该地址上**全部**设备都登记 server 引用与引擎 meta
            #（原实现只给覆盖者/last-winner 登记，被覆盖设备无 port_map/meta，
            #  verifier/instr_driver 反查不到——"每台可匹配自己"不成立）
            for dev in devices_by_address.get((ip, port), [primary]):
                tcp_servers[dev] = srv
                if engine.has(dev):
                    d = engine.get(dev)
                    # 直接赋值（registry instruments 带 "sim_port": 0 占位键，
                    # setdefault 永不相写入——预存死 meta，含旧覆盖者路径）
                    d.meta["sim_port"] = actual
                    d.meta.setdefault("sim_original_ip", ip)
                    d.meta.setdefault("sim_original_port", port)

        wiring = Wiring(
            engine=engine,
            visa_routes=visa_routes,
            socket_routes=socket_routes,
            tcp_servers=tcp_servers,
            port_map=port_map,
            waveform_root=waveform_root,
            devices_by_address=devices_by_address,
        )
    except Exception:
        # 初始化中途失败：完整回滚（uninstall 内部已有 try/except）
        uninstall()
        raise  # 重新抛出原异常， caller 能看到

    # B2 fix 延续：_wiring 赋值在 patch 之前 → 原子性由 try 保证
    # monkey-patch socket.create_connection（仅第一次）
    if not _PATCH_DONE:
        _ORIG_CREATE_CONNECTION = socket.create_connection
        socket.create_connection = _patched_create_connection
        _PATCH_DONE = True

    _wiring = wiring
    return wiring


def uninstall() -> None:
    """拆除接线：恢复 socket、停止 server、清空 _wiring。"""
    global _PATCH_DONE, _ORIG_CREATE_CONNECTION, _wiring
    if _wiring is not None:
        # 停所有 server（t70：同址多设备共享同一 server 实例——按 id 去重，
        # 避免对同一 server 重复 stop）
        stopped: set = set()
        for srv in _wiring.tcp_servers.values():
            if id(srv) in stopped:
                continue
            stopped.add(id(srv))
            try:
                srv.stop()
            except Exception:
                pass
        # 清路由 + 状态
        _wiring = None
    if _PATCH_DONE:
        if _ORIG_CREATE_CONNECTION is not None:
            socket.create_connection = _ORIG_CREATE_CONNECTION
        _ORIG_CREATE_CONNECTION = None
        _PATCH_DONE = False


# 兼容旧名（sim_bootstrap 调用）
enable = install
disable = uninstall
