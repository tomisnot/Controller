"""
stubs_pyserial
==============

最小可用的 pyserial stub，仅为线程链路在无硬件单机上不 import 失败。

被 sim_bootstrap.enable_serial_stub() 通过 sys.modules 注入。
真实 pyserial 若已存在则不会被覆盖。
"""

from __future__ import annotations

import threading
from typing import Any, List, Optional, Union


class DummySerial:
    def __init__(self, port: Union[str, int] = "COM0", baudrate: int = 9600,
                 *args, **kwargs) -> None:
        self.port = port
        self.baudrate = baudrate
        self.write_log: List[bytes] = []
        self.read_log: List[int] = []
        self.closed: bool = False
        self.in_waiting: int = 0
        self.out_waiting: int = 0
        self._lock = threading.Lock()

    # ----- 写入 -----
    def write(self, data: Union[bytes, bytearray, str]) -> int:
        if isinstance(data, str):
            data = data.encode("ascii", errors="replace")
        with self._lock:
            self.write_log.append(bytes(data))
            self.out_waiting += len(data)
        return len(data)

    def writelines(self, lines) -> None:
        for ln in lines:
            self.write(ln)

    # ----- 读取 -----
    def read(self, size: int = 1) -> bytes:
        with self._lock:
            self.read_log.append(size)
        return b""

    def readline(self, size: int = -1) -> bytes:
        with self._lock:
            self.read_log.append(size)
        return b""

    def read_all(self) -> bytes:
        with self._lock:
            self.read_log.append(-1)
        return b""

    def read_until(self, expected: bytes = b"\n", size: Optional[int] = None) -> bytes:
        return b""

    # ----- 控制 -----
    def close(self) -> None:
        self.closed = True

    def reset_input_buffer(self) -> None:
        with self._lock:
            self.in_waiting = 0
            self.read_log.clear()

    def reset_output_buffer(self) -> None:
        with self._lock:
            self.out_waiting = 0
            self.write_log.clear()

    def flush(self) -> None:
        return

    def is_open(self) -> bool:
        return not self.closed

    @property
    def last_write(self) -> Optional[bytes]:
        with self._lock:
            return self.write_log[-1] if self.write_log else None

    def __repr__(self) -> str:
        return (f"<DummySerial port={self.port!r} baud={self.baudrate} "
                f"closed={self.closed} writes={len(self.write_log)}>")
