"""
stubs_pyvisa
============
最小可用的 pyvisa stub，仅为线程链路在无硬件单机上不 import 失败。

被 sim_bootstrap.enable_visa_stub() 通过 sys.modules 注入。
真实 pyvisa 若已存在则不会被覆盖。

t5 扩展：若 sim.wiring 已 install，则 StubInstrument.write/query 改走
sim.scpi_engine.Engine（按 address → device name 路由）。
无 wiring 时保持原 no-op 行为（向后兼容 t1 test_visa_stub_basic）。
"""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, List, Optional


_QUERY_DEFAULT = os.environ.get("DAQ_FAKE_VISA_QUERY_DEFAULT", "0.0")


def _try_route_to_engine(address: str):
    """查询 sim.wiring 是否已安装且能路由此 address。

    返回 (engine, device_name) 或 (None, None)。
    异常一律吞掉并返 None（保证 t1 no-op 行为不被破坏）。
    """
    try:
        # sim.wiring 在 controller 根目录的 sim 包内；避免循环 import 用 sys.modules 探测
        wiring_mod = __import__("sim.wiring", fromlist=["get_wiring"])
        w = wiring_mod.get_wiring()
    except Exception:
        return None, None
    if w is None:
        return None, None
    name = w.name_from_visa_address(address)
    if name is None:
        return None, None
    return w.get_engine(), name


class StubInstrument:
    def __init__(self, address: str) -> None:
        self.address = address
        self.write_log: List[str] = []
        self.query_log: List[str] = []
        self.closed: bool = False
        self._lock = threading.Lock()
        # t5: 若 sim.wiring 路由命中，记下 engine + device name
        self._scpi_engine, self._scpi_name = _try_route_to_engine(address)

    def _routed(self) -> bool:
        return getattr(self, "_scpi_engine", None) is not None and getattr(self, "_scpi_name", None) is not None

    # ----- 写入 -----
    def write(self, command: str, *args, **kwargs) -> None:
        # 接受 t1 verifier 期望的 encoding kwarg（newAWG_control_AOM_addressing 实际用）
        with self._lock:
            self.write_log.append(command)
        if self._routed():
            try:
                self._scpi_engine.write(self._scpi_name, command)
            except Exception as e:
                # 不污染 write_log（t1 行为保留）；只在 t5 wiring 下报 warn
                pass

    def write_raw(self, data: bytes) -> None:
        with self._lock:
            self.write_log.append(f"<raw {len(data)}B>")
        # write_raw 走 engine 时不解析（与 t1 no-op 行为一致）

    # ----- 查询 -----
    def query(self, command: str, *args, **kwargs) -> str:
        with self._lock:
            self.query_log.append(command)
        if self._routed():
            try:
                return self._scpi_engine.query(self._scpi_name, command)
            except Exception:
                return ""
        # 兜底：每次 query 时读 env（兼容 t1 test 运行时改 env 的设计）
        default = os.environ.get("DAQ_FAKE_VISA_QUERY_DEFAULT", _QUERY_DEFAULT)
        if "FREQ?" in command:
            return default
        if "?" in command:
            return default
        return ""

    def query_ascii_values(self, command: str, *args, **kwargs) -> List[float]:
        with self._lock:
            self.query_log.append(command)
        if self._routed():
            try:
                resp = self._scpi_engine.query(self._scpi_name, command)
                if not resp:
                    return []
                # 简单逗号分割（VISA 标准 ascii_values 格式）
                return [float(x.strip()) for x in resp.split(",") if x.strip()]
            except Exception:
                return []
        return []

    def query_binary_values(self, command: str, *args, **kwargs) -> List[int]:
        with self._lock:
            self.query_log.append(command)
        if self._routed():
            try:
                resp = self._scpi_engine.query(self._scpi_name, command)
                if not resp:
                    return []
                return [int(x.strip()) for x in resp.split(",") if x.strip()]
            except Exception:
                return []
        return []

    def read(self, *args, **kwargs) -> str:
        # 接受 encoding kwarg（与 write 保持兼容；verifier 测试用）
        return ""

    def read_raw(self, size: Optional[int] = None) -> bytes:
        return b""

    # ----- 控制 -----
    def clear(self) -> None:
        return

    def close(self) -> None:
        self.closed = True

    def flush(self, *args, **kwargs) -> None:
        return

    # 调试 / 测试断言
    @property
    def last_write(self) -> Optional[str]:
        with self._lock:
            return self.write_log[-1] if self.write_log else None

    @property
    def last_query(self) -> Optional[str]:
        with self._lock:
            return self.query_log[-1] if self.query_log else None

    @property
    def last_query_result(self) -> str:
        """t5 扩展：返回上一次 query 回包（占位实现）。
        若需精确回包，建议走 wiring.get_engine().get_command_log(name) 直接查。
        """
        return ""

    def __repr__(self) -> str:
        return f"<StubInstrument addr={self.address!r} closed={self.closed} writes={len(self.write_log)} queries={len(self.query_log)} routed={self._routed()}>"


class StubResourceManager:
    def __init__(self) -> None:
        self.open_calls: List[str] = []
        self._lock = threading.Lock()

    def open_resource(self, address: str, *args, **kwargs) -> StubInstrument:
        with self._lock:
            self.open_calls.append(address)
        return StubInstrument(address)

    def list_resources(self) -> List[str]:
        return []

    def close(self) -> None:
        return

    def __repr__(self) -> str:
        return f"<StubResourceManager opens={len(self.open_calls)}>"


# 模块对外暴露
def ResourceManager() -> StubResourceManager:
    return StubResourceManager()
