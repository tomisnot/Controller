# -*- coding: utf-8 -*-
"""
gui/waveform_register.py — AWG 波形 py 注册表（t107 · AWG 页重构）

旧机制（devices/awg/newAWG_control_*.py load_waveform）：os.chdir + importlib 动态
加载波形模块，按 `parameter_list`/`parameter_initial` 动态建 UI，计算函数
（power_sweep(t,args)/freq_sweep(t,args) 逐点返回标量）生成波形数组。

新机制（与设备说明书同思路）：扫描指定文件夹 `waveforms/awg_waveforms/` →
注册 {模块名: 路径}；importlib 加载（sys.modules 清理支持热更新/换 py）；
模块契约沿用旧约定：
    parameter_list   = [参数名, ...]
    parameter_initial = [初值, ...]
    power_sweep(t, args) / freq_sweep(t, args) / compute(t, args)  → 标量
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

_HERE = Path(__file__).resolve().parent
# P3: 文件在 ctrl/gui/ → 父+父 = 项目根
_ROOT = _HERE.parent.parent

WAVEFORM_DIR = _ROOT / "waveforms" / "awg_waveforms"


def waveform_dir() -> Path:
    d = Path(os.environ.get("AWG_WAVEFORM_DIR", WAVEFORM_DIR))
    d.mkdir(parents=True, exist_ok=True)
    return d


def scan_waveforms() -> Dict[str, Path]:
    """扫描波形 py 文件夹 → {模块名: 路径}（跳过 _ 前缀/__init__）。"""
    out: Dict[str, Path] = {}
    d = waveform_dir()
    for p in sorted(d.glob("*.py")):
        if p.name.startswith("_"):
            continue
        out[p.stem] = p
    return out


def load_waveform_module(name: str, *, reload: bool = False):
    """importlib 加载波形模块（热更新：先清 sys.modules 再加载）。

    reload=True 时强制重载（py 文件改动生效）；默认若已在 sys.modules 则复用。
    """
    d = waveform_dir()
    sys.path.insert(0, str(d))
    try:
        if reload or name not in sys.modules:
            sys.modules.pop(name, None)
            mod = importlib.import_module(name)
        else:
            mod = sys.modules[name]
        return mod
    finally:
        try:
            sys.path.remove(str(d))
        except ValueError:
            pass


def unload_waveform_module(name: str) -> None:
    """卸载模块（热更新/换 py 时清理，防旧代残留）。"""
    sys.modules.pop(name, None)


def module_params(mod: Any) -> List[str]:
    """模块 parameter_list（无则空）。"""
    return list(getattr(mod, "parameter_list", []) or [])


def module_initial(mod: Any) -> List[Any]:
    """模块 parameter_initial（无则按 parameter_list 补 0）。"""
    initials = list(getattr(mod, "parameter_initial", []) or [])
    params = module_params(mod)
    return [initials[i] if i < len(initials) else 0.0 for i in range(len(params))]


def compute_waveform(mod: Any, t_array: List[float], args: Dict[str, Any],
                    fn_name: Optional[str] = None) -> List[float]:
    """按模块计算函数逐点生成波形数组。

    默认取 power_sweep → freq_sweep → compute（旧约定）；fn_name 可显式指定。
    """
    fn: Optional[Callable] = None
    for candidate in (fn_name, "power_sweep", "freq_sweep", "compute"):
        if candidate and callable(getattr(mod, candidate, None)):
            fn = getattr(mod, candidate)
            break
    if fn is None:
        raise AttributeError(
            f"波形模块 {getattr(mod, '__name__', '?')} 无 power_sweep/freq_sweep/compute")
    values: List[float] = []
    for t in t_array:
        try:
            v = fn(t, args)
        except TypeError:
            v = fn(t, **args)   # 兼容 kwargs 风格
        values.append(float(v))
    return values
