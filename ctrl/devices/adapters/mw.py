"""
devices/adapters/mw.py — 微波发生器 SetpointPort 适配器 ×3（C4b）

覆盖设备（instrument_registry.json / config.json 一致）：
    MWCarrier      GPIB::19   — 微波载波（Keysight 合成器族）
    MWGenerator_1  GPIB::23   — 微波源 #1
    MWGenerator_2  GPIB::24   — 微波源 #2

统一参数名（docs/bridge_param_names.md §3.2）：
    frequency（Hz，SI）— 兼容设备原生别名 'freq'；unit 可显式给 MHz/GHz/kHz/Hz

设备命令格式（grep ThreadRunExperiment16_Le_withelectrode.py 确认，只读）：
    configMWCarrier     L2419:  vis.write('FREQ {mhz} MHz')   （param 值单位为 MHz）
    configMWGenerator_1 L2346:  vis.write('FREQ {mhz}e6')     （param 值单位为 MHz）
    configMWGenerator_2 L2360:  vis.write('FREQ {mhz}e6')

visa 连接策略：
    sim-mode 下 pyvisa 被 sim_bootstrap 注入 stub（StubResourceManager →
    StubInstrument → SCPI Engine 路由），open_resource('GPIB::XX') 与
    ThreadRunExperiment16 完全同路径（t2/t5/t6 已验证）。
    为什么不用 bridge.connection.VisaBackend：其 is_open() 读 pyvisa resource 的
    .session 属性，而 StubInstrument 没有该属性 → stub 下 is_open 恒 False，
    所有 write 抛 'not open'（t37 probe 证实）。按任务允许的『直接 stub 资源
    调用』路线实现，并在模块内按 VISA address 做连接池复用（与 ConnectionManager
    的连接复用语义等价）。

黑盒纪律：不 import 线程/窗口；不改任何现有文件；独立可测。

用法：
    from ctrl.devices.adapters.mw import MWCarrierAdapter, MWGenerator1Adapter
    a = MWCarrierAdapter()          # 默认 GPIB::19
    a.open()
    a.set("frequency", 7.39e9)      # → visa.write('FREQ 7390.0 MHz')
    a.set("freq", 7390.0, "MHz")    # 别名 + 显式单位
    a.get("frequency")              # → 7.39e9（Hz，本地缓存）
"""

from __future__ import annotations

import os
import sys
import threading
from typing import Any, Dict, Optional, Union

# 确保项目根在 sys.path（供 bridge / stub 导入）
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ctrl.bridge.ports import DevicePort, DeviceStatus, SetpointPort
from ctrl.devices.adapters.protocols import PROTOCOLS


# ---------------------------------------------------------------------------
# visa 资源池（按 VISA address 复用，模块级线程安全）
# ---------------------------------------------------------------------------

_RM: Optional[Any] = None
_RM_LOCK = threading.Lock()
_POOL: Dict[str, Any] = {}
_POOL_LOCK = threading.Lock()


def _get_visa_rm() -> Any:
    """获取 ResourceManager 单例。

    sim 下 pyvisa 已被 sim_bootstrap 注入 stub；真机下取真实 PyVISA。
    项目内旧代码用 `import pyvisa as visa`（ThreadRunExperiment16 L12），
    此处同样优先 pyvisa，回退 visa（老别名）。
    """
    global _RM
    if _RM is None:
        with _RM_LOCK:
            if _RM is None:
                rm_mod = None
                for mod_name in ("pyvisa", "visa"):  # pyvisa 规范名 + 老别名
                    try:
                        rm_mod = __import__(mod_name)
                        break
                    except ImportError:
                        continue
                if rm_mod is None:
                    raise ConnectionError(
                        "neither 'pyvisa' nor 'visa' importable — install PyVISA "
                        "(real mode) or run sim_bootstrap.enable_visa_stub(force=True) "
                        "(sim mode) before opening MW adapters"
                    )
                _RM = rm_mod.ResourceManager()
    return _RM


def _pooled_resource(address: str) -> Any:
    """按 address 打开（或复用）VISA resource，幂等。"""
    with _POOL_LOCK:
        res = _POOL.get(address)
        if res is not None and not getattr(res, "closed", False):
            return res
        rm = _get_visa_rm()
        res = rm.open_resource(address, read_termination="\n")
        _POOL[address] = res
        return res


def _close_pooled(address: str) -> None:
    with _POOL_LOCK:
        res = _POOL.pop(address, None)
        if res is not None:
            try:
                res.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 公共基类
# ---------------------------------------------------------------------------

class _MWBase(SetpointPort):
    """微波设定型公共基类：参数映射 + visa 写通道 + 状态缓存。

    子类只需声明：
        device_name  — registry 设备名
        address      — 默认 VISA 地址
        cmd_template — 'FREQ {mhz} MHz'（载波）或 'FREQ {mhz}e6'（发生器）
    """

    device_name: str = ""
    address: str = ""
    cmd_template: str = ""

    # t66 P0b-1 设备说明书单表（docs/param_spec_sheet.md）：
    # 旧 _SUPPORTED_PARAMS=("frequency","freq") 规范名+别名混排元组 → 别名入
    # aliases 字段；'freq' 仍可提交（_resolve_param 归一），行为与迁移前一致。
    _PARAMS: Dict[str, dict] = {
        "frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True),
    }
    # t118 S1：协议声明（单一事实源）——MW 族按 registry cmd_table=keysight_awg
    CMD_TABLE: str = "keysight_awg"
    COMMAND_PATTERNS: Any = PROTOCOLS["keysight_awg"]

    def __init__(self, address: Optional[str] = None, **kwargs: Any) -> None:
        if not self.device_name:
            raise NotImplementedError("subclass must set device_name")
        self._address = address or self.address
        if not self._address:
            raise ValueError(f"{self.device_name}: no VISA address")
        self._resource: Optional[Any] = None  # 当前实例持有的 resource（读池引用）
        self._params: Dict[str, float] = {}   # 本地参数缓存（SI 单位缓存）
        self._opened = False
        DevicePort.register_instance(self)

    # ----- DevicePort ABC -----

    @property
    def name(self) -> str:
        return self.device_name

    def open(self) -> None:
        """打开 VISA 连接（幂等；sim 下落到 SCPI 引擎 stub）。"""
        if self._opened:
            return
        self._resource = _pooled_resource(self._address)
        self._opened = True

    def close(self) -> None:
        """关闭连接并归还池（幂等）。"""
        if self._resource is not None:
            try:
                self._resource.close()
            except Exception:
                pass
            self._resource = None
        _close_pooled(self._address)
        self._opened = False

    def status(self) -> DeviceStatus:
        connected = self._opened and self._resource is not None
        return DeviceStatus(
            connected=connected,
            extra={
                "address": self._address,
                "params": dict(self._params),
            },
        )

    # ----- 内部通道 -----

    def _write(self, cmd: str) -> None:
        if not self._opened or self._resource is None:
            self.open()  # 懒打开（幂等）
        elif getattr(self._resource, "closed", False):
            # 池中资源已被兄弟实例 close → 重新打开（幂等）
            self.open()
        try:
            self._resource.write(cmd)  # type: ignore[union-attr]
        except Exception as exc:
            raise ConnectionError(f"[{self.device_name}] visa write failed: {exc}") from exc

    # ----- SetpointPort ABC -----

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定频率。

        Args:
            param: 'frequency'（规范名）或 'freq'（别名）
            value: 频率数值，默认 SI 单位 Hz
            unit:  显式单位：''（默认 Hz）| 'Hz' | 'kHz' | 'MHz' | 'GHz'
        Raises:
            ValueError:      参数名不合法 / 单位不合法
            ConnectionError: 设备未连接（写失败）
        """
        if self._resolve_param(param) is None:
            raise ValueError(
                f"{self.device_name}: unknown param {param!r}; "
                f"supported: ['frequency' (alias 'freq')]"
            )
        hz = _to_hz(value, unit)
        mhz = hz / 1e6
        cmd = self.cmd_template.format(mhz=_fmt(mhz))
        self._params["frequency"] = hz
        self._write(cmd)

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取频率缓存值（SI Hz 缓存；unit 非空时换算返回）。"""
        if self._resolve_param(param) is None:
            raise KeyError(f"{self.device_name}: unknown param {param!r}")
        hz = self._params.get("frequency", 0.0)
        if not unit:
            return hz
        return _from_hz(hz, unit)

    def register_instance(self) -> None:
        DevicePort.register_instance(self)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(address={self._address!r})"


# ---------------------------------------------------------------------------
# 单位换算（频率：统一 SI = Hz）
# ---------------------------------------------------------------------------

_UNIT_TO_HZ = {
    "": 1.0, "HZ": 1.0, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9,
}
_HZ_TO_UNIT = {k: 1.0 / v for k, v in _UNIT_TO_HZ.items()}


def _to_hz(value: Union[float, int, str], unit: str) -> float:
    u = (unit or "").upper().replace(" ", "")
    if u not in _UNIT_TO_HZ:
        raise ValueError(f"unsupported frequency unit {unit!r}; use Hz/kHz/MHz/GHz")
    return float(value) * _UNIT_TO_HZ[u]


def _from_hz(hz: float, unit: str) -> float:
    u = unit.upper().replace(" ", "")
    if u not in _HZ_TO_UNIT:
        raise ValueError(f"unsupported frequency unit {unit!r}; use Hz/kHz/MHz/GHz")
    return hz * _HZ_TO_UNIT[u]


def _fmt(x: float) -> str:
    """稳定数值格式：与 legacy `str(value)` 输出一致（如 7390.0 / 255.0 / 0.163）。"""
    return str(round(x, 9))


# ---------------------------------------------------------------------------
# 具体适配器 ×3
# ---------------------------------------------------------------------------

class MWCarrierAdapter(_MWBase):
    """MWCarrier（GPIB::19）— 'FREQ {mhz} MHz'（configMWCarrier L2419）。"""

    device_name = "MWCarrier"
    address = "GPIB::19"
    cmd_template = "FREQ {mhz} MHz"
    # t118 S2：连接说明书（单一事实源，替代 registry 条目；pyvisa GPIB）
    DEVICE_META = dict(
        connection=dict(driver="pyvisa", address="GPIB::19", channel=None),
    )


class MWGenerator1Adapter(_MWBase):
    """MWGenerator_1（GPIB::23）— 'FREQ {mhz}e6'（configMWGenerator_1 L2346）。"""

    device_name = "MWGenerator_1"
    address = "GPIB::23"
    cmd_template = "FREQ {mhz}e6"
    # t118 S2：连接说明书（单一事实源）
    DEVICE_META = dict(
        connection=dict(driver="pyvisa", address="GPIB::23", channel=None),
    )


class MWGenerator2Adapter(_MWBase):
    """MWGenerator_2（GPIB::24）— 'FREQ {mhz}e6'（configMWGenerator_2 L2360）。"""

    device_name = "MWGenerator_2"
    address = "GPIB::24"
    cmd_template = "FREQ {mhz}e6"
    # t118 S2：连接说明书（单一事实源）
    DEVICE_META = dict(
        connection=dict(driver="pyvisa", address="GPIB::24", channel=None),
    )