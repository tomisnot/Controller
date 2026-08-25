"""
sim_bootstrap
=============

在用户进程入口最顶部调用 `enable()` 系列函数，把后续
    import PyDAQmx / import pyvisa / import serial
全部重定向到本仓库根目录的 fake/stub 实现。

约定：
- 通过 `sys.modules` 注入，**不**修改项目内 `PyDAQmx/` 目录。
- 真实驱动若已加载（pip 安装的 pyvisa / pyserial 等），不会覆盖。
- 默认仅 `SIM_MODE=1` 时启用；`force=True` 强制注入。

典型用法（t2 集成时）：

    from sim_bootstrap import enable, enable_visa_stub, enable_serial_stub
    enable(force=True)
    enable_visa_stub(force=True)
    enable_serial_stub(force=True)
    # 之后所有 import 都会落到 stub
    import PyDAQmx
    import pyvisa as visa
    import serial
"""

from __future__ import annotations

import importlib.util
import os
import sys
from types import ModuleType
from typing import Optional

# 加载本仓库根目录下的 fake/stub 单文件模块（**不**触发 PyDAQmx/ 子包）
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))

_FAKE_KEY   = "_pydaqmx_fake_impl"
_VISA_KEY   = "_pyvisa_stub_impl"
_SERIAL_KEY = "_pyserial_stub_impl"

_FAKE_PATH   = os.path.join(_THIS_DIR, "PyDAQmx_fake.py")
_VISA_PATH   = os.path.join(_THIS_DIR, "stubs_pyvisa.py")
_SERIAL_PATH = os.path.join(_THIS_DIR, "stubs_pyserial.py")

# 防止重复加载的标志位
_FAKE_DONE   = False
_VISA_DONE   = False
_SERIAL_DONE = False
_WIRING_DONE = False


# -----------------------------------------------------------------------------
# 内部工具
# -----------------------------------------------------------------------------
def _is_sim_mode() -> bool:
    return os.environ.get("SIM_MODE", "").strip() in ("1", "true", "TRUE", "yes", "YES", "on", "ON")


def _load_file_as(key: str, path: str) -> ModuleType:
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module from {path!r}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


def _already_loaded(name: str) -> bool:
    """真实驱动是否已被某个上游 import 加载（pip 安装版等）。"""
    return name in sys.modules


# -----------------------------------------------------------------------------
# 1) PyDAQmx fake
# -----------------------------------------------------------------------------
def enable(force: bool = False) -> bool:
    """让 `import PyDAQmx` 解析到 fake。

    - `force=True` 即便 SIM_MODE 未设也强制注入；
    - 默认行为：仅 SIM_MODE=1 时注入。
    - 真实 'PyDAQmx' 若已加载，**不**覆盖（fail-soft）。
    返回 True 表示已生效，False 表示未生效。
    """
    global _FAKE_DONE
    if _FAKE_DONE:
        return True
    if not (force or _is_sim_mode()):
        return False
    if _already_loaded("PyDAQmx") and not force:
        return False

    fake = _load_file_as(_FAKE_KEY, _FAKE_PATH)

    pkg = ModuleType("PyDAQmx")
    pkg.__file__ = _FAKE_PATH
    pkg.__loader__ = None  # type: ignore[assignment]
    pkg.__package__ = ""

    _EXPORTS = [
        "Task", "bool32", "byref",
        "DAQmx_Val_Rising", "DAQmx_Val_Falling",
        "DAQmx_Val_FiniteSamps", "DAQmx_Val_ContSamps",
        "DAQmx_Val_ChanPerLine", "DAQmx_Val_ChanForAllLines",
        "DAQmx_Val_Volts",
        "DAQmx_Val_GroupByChannel", "DAQmx_Val_GroupByScanNumber",
        "DAQmx_Val_OnDemand", "DAQmx_Val_AllowRegen",
        "DAQmxError",
        "get_timeline", "dump_timeline_csv", "reset_timeline",
        "fire_trigger", "reset_all", "module_version",
        "wait_all_done", "registered_tasks",
        "TimelineRecorder", "TimelineEntry", "TriggerBus",
    ]
    for name in _EXPORTS:
        setattr(pkg, name, getattr(fake, name))

    sys.modules["PyDAQmx"] = pkg
    sys.modules["PyDAQmx.PyDAQmx_fake"] = fake  # 便于 isinstance / 调试

    _FAKE_DONE = True
    return True


# -----------------------------------------------------------------------------
# 2) pyvisa stub
# -----------------------------------------------------------------------------
def enable_visa_stub(force: bool = False) -> bool:
    """注入 pyvisa / pyvisa.visa stub。

    - 让 `import pyvisa` 与 `import pyvisa.visa` 都能解析。
    - 提供 `visa.ResourceManager()` 与 StubInstrument。
    - 真实 pyvisa 若已加载（除非 force=True）则不覆盖。
    """
    global _VISA_DONE
    if _VISA_DONE:
        return True
    if not (force or _is_sim_mode()):
        return False
    if _already_loaded("pyvisa") and not force:
        return False

    impl = _load_file_as(_VISA_KEY, _VISA_PATH)

    # 顶层 pyvisa
    pyvisa = ModuleType("pyvisa")
    pyvisa.__file__ = _VISA_PATH
    pyvisa.__path__ = []  # type: ignore[attr-defined]
    for name in ["ResourceManager", "StubResourceManager", "StubInstrument"]:
        setattr(pyvisa, name, getattr(impl, name))
    sys.modules["pyvisa"] = pyvisa

    # 子模块 pyvisa.visa（老代码常见 import 路径）
    pyvisa_visa = ModuleType("pyvisa.visa")
    pyvisa_visa.__file__ = _VISA_PATH
    pyvisa_visa.__path__ = []  # type: ignore[attr-defined]
    for name in ["ResourceManager", "StubResourceManager", "StubInstrument"]:
        setattr(pyvisa_visa, name, getattr(impl, name))
    sys.modules["pyvisa.visa"] = pyvisa_visa

    _VISA_DONE = True
    return True


# -----------------------------------------------------------------------------
# 3) pyserial stub
# -----------------------------------------------------------------------------
def enable_serial_stub(force: bool = False) -> bool:
    """注入 serial stub。"""
    global _SERIAL_DONE
    if _SERIAL_DONE:
        return True
    if not (force or _is_sim_mode()):
        return False
    if _already_loaded("serial") and not force:
        return False

    impl = _load_file_as(_SERIAL_KEY, _SERIAL_PATH)

    serial_mod = ModuleType("serial")
    serial_mod.__file__ = _SERIAL_PATH
    serial_mod.__path__ = []  # type: ignore[attr-defined]
    setattr(serial_mod, "Serial", getattr(impl, "DummySerial"))
    setattr(serial_mod, "DummySerial", getattr(impl, "DummySerial"))
    sys.modules["serial"] = serial_mod

    # 兼容 from serial import Serial 之类的子属性（serial.tools 等）
    sys.modules.setdefault("serial.tools", ModuleType("serial.tools"))
    sys.modules.setdefault("serial.tools.list_ports",
                           ModuleType("serial.tools.list_ports"))

    _SERIAL_DONE = True
    return True


# -----------------------------------------------------------------------------
# 4) 一次性启用全部（便利函数）
# -----------------------------------------------------------------------------
def enable_all(force: bool = False) -> dict:
    """按 PyDAQmx → visa → serial 顺序全部启用。返回各 stub 是否生效。"""
    return {
        "pydaqmx": enable(force=force),
        "pyvisa": enable_visa_stub(force=force),
        "serial": enable_serial_stub(force=force),
    }


# -----------------------------------------------------------------------------
# 5) SCPI 引擎接线（t5）
# -----------------------------------------------------------------------------
def enable_wiring(force: bool = False,
                  registry_path: Optional[str] = None,
                  waveform_root: Optional[str] = None) -> bool:
    """启用 SCPI 引擎接线（visa + socket 重定向）。

    - sim_bootstrap 自动加 sim/ 到 sys.path（按需）
    - 调用 sim.wiring.install(...)
    - 真实网络零影响（patch 仅在 install/uninstall 之间）
    - 与 enable_visa_stub / enable_serial_stub 配合使用：先 enable 那两个再 enable_wiring
    """
    global _WIRING_DONE
    if _WIRING_DONE:
        return True
    if not (force or _is_sim_mode()):
        return False
    try:
        # 延迟 import 避免循环（sim 目录是 package）
        from sim import wiring
    except ImportError as e:
        if force:
            raise
        print(f"[sim_bootstrap] enable_wiring: sim.wiring import failed: {e}")
        return False
    w = wiring.install(registry_path=registry_path, waveform_root=waveform_root)
    _WIRING_DONE = True if w is not None else False
    return _WIRING_DONE


def disable_wiring() -> None:
    """撤销 SCPI 引擎接线。"""
    global _WIRING_DONE
    try:
        from sim import wiring
        wiring.uninstall()
    except Exception:
        pass
    _WIRING_DONE = False


def enable_wiring_all(force: bool = False) -> dict:
    """一键：enable + enable_visa_stub + enable_serial_stub + enable_wiring。"""
    return {
        "pydaqmx": enable(force=force),
        "pyvisa": enable_visa_stub(force=force),
        "serial": enable_serial_stub(force=force),
        "wiring": enable_wiring(force=force),
    }


# -----------------------------------------------------------------------------
# 清理
# -----------------------------------------------------------------------------
def disable() -> None:
    """撤销 PyDAQmx fake 注入。"""
    global _FAKE_DONE
    sys.modules.pop("PyDAQmx", None)
    sys.modules.pop("PyDAQmx.PyDAQmx_fake", None)
    sys.modules.pop(_FAKE_KEY, None)
    _FAKE_DONE = False


def disable_visa_stub() -> None:
    global _VISA_DONE
    sys.modules.pop("pyvisa", None)
    sys.modules.pop("pyvisa.visa", None)
    sys.modules.pop(_VISA_KEY, None)
    _VISA_DONE = False


def disable_serial_stub() -> None:
    global _SERIAL_DONE
    sys.modules.pop("serial", None)
    sys.modules.pop("serial.tools", None)
    sys.modules.pop("serial.tools.list_ports", None)
    sys.modules.pop(_SERIAL_KEY, None)
    _SERIAL_DONE = False


def disable_all() -> None:
    disable()
    disable_visa_stub()
    disable_serial_stub()
    disable_wiring()


# -----------------------------------------------------------------------------
# 状态查询
# -----------------------------------------------------------------------------
def status() -> dict:
    return {
        "sim_mode": _is_sim_mode(),
        "pydaqmx": {
            "bootstrap_done": _FAKE_DONE,
            "sys_modules_has_PyDAQmx": "PyDAQmx" in sys.modules,
            "fake_path": _FAKE_PATH,
            "source": _module_source("PyDAQmx"),
        },
        "pyvisa": {
            "bootstrap_done": _VISA_DONE,
            "sys_modules_has_pyvisa": "pyvisa" in sys.modules,
            "stub_path": _VISA_PATH,
            "source": _module_source("pyvisa"),
        },
        "serial": {
            "bootstrap_done": _SERIAL_DONE,
            "sys_modules_has_serial": "serial" in sys.modules,
            "stub_path": _SERIAL_PATH,
            "source": _module_source("serial"),
        },
        "wiring": {
            "bootstrap_done": _WIRING_DONE,
        },
    }


def _module_source(name: str) -> str:
    """识别一个模块当前的来源："fake" / "stub" / "local_vendored" / "system_pip" / "not_loaded"。

    通过模块身份（class / function）而不是 __file__ 路径推断。
    """
    mod = sys.modules.get(name)
    if mod is None:
        return "not_loaded"
    if name == "PyDAQmx":
        Task = getattr(mod, "Task", None)
        if Task is None:
            return "unknown"
        # fake Task 在 PyDAQmx_fake.py 里有 .tid 字段
        if hasattr(Task, "tid"):
            return "fake"
        # vendored 真实 PyDAQmx/Task.py 用的是 ctypes handle
        return "local_vendored"
    if name == "pyvisa":
        RM = getattr(mod, "ResourceManager", None)
        if RM is None:
            return "unknown"
        mod_attr = getattr(RM, "__module__", "") or ""
        if "stub" in mod_attr.lower() or "_visa" in mod_attr:
            return "stub"
        cls_name = getattr(RM, "__name__", "")
        if "Stub" in cls_name:
            return "stub"
        return "local_vendored_or_pip"
    if name == "serial":
        Serial = getattr(mod, "Serial", None)
        if Serial is None:
            return "unknown"
        mod_attr = getattr(Serial, "__module__", "") or ""
        if "stub" in mod_attr.lower() or "_serial" in mod_attr:
            return "stub"
        cls_name = getattr(Serial, "__name__", "")
        if "Dummy" in cls_name:
            return "stub"
        return "local_vendored_or_pip"
    return "unknown"


if __name__ == "__main__":
    import json
    if "--enable" in sys.argv or "--enable-all" in sys.argv:
        enable_all(force=True)
    if "--disable" in sys.argv:
        disable_all()
    print(json.dumps(status(), indent=2, ensure_ascii=False))
