# -*- coding: utf-8 -*-
"""
bridge/device_hotload.py — 设备整包热加载（t87 S2，原则七"热加载必须"）

兑现：改一个设备插件（devices/adapters/<file>.py 的 adapter 代码 + 说明书）
→ **不重启生效**。此前 gui/loader.py 只热加载 UI 类（设备底层改动需重启）。

链路（整包 = adapter 代码 + _PARAMS/DEVICE_META 说明书）：
  文件 → AST 语法预检 → importlib 以**真模块名**装载新代（sys.modules 占位，
  失败即恢复旧对象）→ 类约束校验（DevicePort 子类、本模块定义、非 '_' 前缀、
  有声明名）→ 经 device_discovery 从新代说明书重新派生登记 {设备名: (类, kwargs)}
  → 热替换：bridge detach 旧实例 → attach 新类重建（attach 同步更新工厂登记，
  重连/后续 create 均见新代）→ 尽力 open（失败不弹回——status 呈 failed，
  与 P3b 重连语义一致）。

安全（回滚模型）：
  - 装载期失败：_load_new_module 内部即时恢复 sys.modules 旧对象（若有），零副作用；
  - 提交期失败（attach 等）：用**入口快照** old_mod（旧模块对象）恢复 sys.modules
    + 工厂登记回挂旧类 + 原 live 设备逐个 attach 回旧类（旧类重新构造=行为等价
    旧代；不复用已 detach/shutdown 的旧实例）→ 返回失败；
  - 实验锁：bridge.is_locked() → 拒绝（P3a set_locked 复用；UI 层另有守卫双保险）；
  - 约束：新模块至少含 1 个"有声明名的 DevicePort 子类"，否则视为错包拒绝
    （防把 UI/空文件当设备包重载导致全体设备被卸）。

已知边界（v1，docs/device_hotload.md 同步）：
  - 新代删除某设备声明 → 该名 detach 不回挂（UI 块呈断连，页面刷新）；
    新代新增设备 → 适配器层可 set/get，设备页建块仍走加号 UI 流程；
  - connection 地址变更不重导 sim 路由（路由在 wiring.install 按 registry 构建）；
  - 热替换为**同进程**操作；跨进程 CLI 无法触达运行中 GUI 地址空间，
    CLI 入口用于脚本/测试自检。
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

_ADAPTER_PKG = "ctrl.devices.adapters"


class ReloadResult:
    """热重载结果（结构化，UI/CLI/测试共用）。"""

    __slots__ = ("ok", "module_name", "swapped", "detached", "detail")

    def __init__(self, ok: bool, module_name: str = "",
                 swapped: Optional[List[str]] = None,
                 detached: Optional[List[str]] = None,
                 detail: str = "") -> None:
        self.ok = ok
        self.module_name = module_name
        self.swapped = swapped or []      # 新代在位的设备名
        self.detached = detached or []    # 新代移除、未回挂的设备名
        self.detail = detail

    def __repr__(self) -> str:
        return (f"ReloadResult(ok={self.ok}, module={self.module_name!r}, "
                f"swapped={self.swapped}, detached={self.detached}, "
                f"detail={self.detail!r})")


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------

def _repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _resolve_module(file_path: str,
                    module_name: Optional[str]) -> Tuple[str, str]:
    """(module 全名, 文件路径)。二者给其一。"""
    if module_name:
        stem = module_name.split(".")[-1]
        path = os.path.join(_repo_root(), "ctrl", "devices", "adapters", f"{stem}.py")
        return module_name, os.path.normpath(path)
    stem = os.path.splitext(os.path.basename(file_path))[0]
    return f"{_ADAPTER_PKG}.{stem}", os.path.normpath(file_path)


def _module_owned_names(module_name: str) -> List[str]:
    """当前工厂登记中，类属于该模块的设备名集合。"""
    from ctrl.bridge.core import _AdapterFactory
    return [n for n, (c, _kw) in _AdapterFactory._REGISTRY.items()
            if getattr(c, "__module__", "") == module_name]


def _load_new_module(full_name: str, path: str,
                     old_mod: Optional[Any]) -> Tuple[Any, Optional[str]]:
    """AST 预检 + 以真模块名装载新代；失败恢复 old_mod（零副作用）。"""
    if not os.path.isfile(path):
        return None, f"文件不存在: {path}"
    try:
        with open(path, "r", encoding="utf-8") as f:
            source = f.read()
    except OSError as exc:
        return None, f"读取失败: {exc}"

    try:
        compile(source, path, "exec")           # AST 预检（不触 sys.modules）
    except SyntaxError as exc:
        return None, f"AST 语法预检失败: {exc}"

    try:
        spec = importlib.util.spec_from_file_location(full_name, path)
        if spec is None or spec.loader is None:
            return None, "importlib spec 构造失败"
        new_mod = importlib.util.module_from_spec(spec)
        sys.modules[full_name] = new_mod        # 真名占位（自引用/dataclass 需要）
        spec.loader.exec_module(new_mod)
    except BaseException as exc:  # noqa: BLE001  模块体任意异常皆回滚
        _put_back(full_name, old_mod)
        return None, f"模块执行失败: {type(exc).__name__}: {exc}"

    try:
        from ctrl.bridge.ports import DevicePort
        from ctrl.bridge.device_discovery import declared_names
        ok = any(
            isinstance(obj, type)
            and getattr(obj, "__module__", "") == full_name
            and issubclass(obj, DevicePort) and obj is not DevicePort
            and not obj.__name__.startswith("_")
            and declared_names(obj)
            for obj in vars(new_mod).values())
        if not ok:
            _put_back(full_name, old_mod)
            return None, ("新模块不含『有声明名的 DevicePort 适配器类』"
                          "（拒绝 UI/空文件当设备包重载）")
    except Exception as exc:  # noqa: BLE001
        _put_back(full_name, old_mod)
        return None, f"类约束校验失败: {exc}"

    return new_mod, None


def _put_back(full_name: str, old_mod: Optional[Any]) -> None:
    if old_mod is not None:
        sys.modules[full_name] = old_mod
    else:
        sys.modules.pop(full_name, None)


def _rollback(full_name: str, old_mod: Optional[Any],
              old_registry: Dict[str, Tuple[type, Dict[str, Any]]],
              was_live: List[str], bridge: Any) -> None:
    """提交期失败回滚：模块/工厂登记/活设备三层恢复旧代。"""
    _put_back(full_name, old_mod)
    try:
        importlib.invalidate_caches()
    except Exception:
        pass
    from ctrl.bridge.core import _AdapterFactory
    for name, (cls, kwargs) in old_registry.items():
        _AdapterFactory._REGISTRY[name] = (cls, dict(kwargs))
    for name in was_live:
        entry = old_registry.get(name)
        if entry is None:
            continue
        cls, kwargs = entry
        try:
            bridge.detach_adapter(name)
            ok, msg = bridge.attach_adapter(name, cls, **kwargs)
            if not ok:
                print(f"[device_hotload] 回滚 attach({name}) 失败: {msg}")
                continue
            bridge.open(name)
        except Exception as exc:  # noqa: BLE001
            print(f"[device_hotload] 回滚 {name} 异常: {exc}")


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def reload_adapter_package(
    file_path: Optional[str] = None,
    *,
    module_name: Optional[str] = None,
    bridge: Any = None,
) -> ReloadResult:
    """热重载一个设备包（devices/adapters/<stem>.py）。同进程生效。"""
    from ctrl.bridge.core import _AdapterFactory, get_bridge as _get_bridge

    if file_path is None and module_name is None:
        return ReloadResult(False, detail="需给 file_path 或 module_name 之一")
    full_name, path = _resolve_module(file_path or "", module_name)
    if bridge is None:
        bridge = _get_bridge()

    try:
        if bridge.is_locked():
            return ReloadResult(False, full_name,
                                detail="实验运行中（locked），禁止热重载设备包")
    except Exception:  # noqa: BLE001
        pass

    # ── 入口快照（回滚依据）：旧模块对象 + 工厂登记 + live 实例名单 ──
    old_mod = sys.modules.get(full_name)
    old_registry: Dict[str, Tuple[type, Dict[str, Any]]] = {
        n: (c, dict(kw)) for n, (c, kw) in _AdapterFactory._REGISTRY.items()
        if getattr(c, "__module__", "") == full_name}
    live = getattr(bridge, "_adapters", {})
    was_live = [n for n in live if n in old_registry]

    # ── ① 装载新代（失败零副作用） ──
    new_mod, err = _load_new_module(full_name, path, old_mod)
    if new_mod is None:
        return ReloadResult(False, full_name, detail=f"拒绝重载：{err}")

    # ── ② 新代说明书 → 登记派生 ──
    try:
        from ctrl.bridge.device_discovery import discover_device_registrations
        all_regs = discover_device_registrations()
    except Exception as exc:  # noqa: BLE001
        _rollback(full_name, old_mod, old_registry, was_live, bridge)
        return ReloadResult(False, full_name,
                            detail=f"发现器重派生失败，已回滚旧代: {exc}")
    new_owned: Dict[str, Tuple[type, Dict[str, Any]]] = {
        n: (c, kw) for n, (c, kw) in all_regs.items()
        if getattr(c, "__module__", "") == full_name}

    # ── ③ 提交热替换（任一 attach 失败 → 全量回滚） ──
    names = sorted(set(old_registry) | set(new_owned))
    swapped: List[str] = []
    detached: List[str] = []
    for name in names:
        was_live_here = name in was_live
        if was_live_here:
            bridge.detach_adapter(name)
        if name in new_owned:
            cls, kwargs = new_owned[name]
            ok, msg = bridge.attach_adapter(name, cls, **kwargs)
            if not ok:
                _rollback(full_name, old_mod, old_registry, was_live, bridge)
                return ReloadResult(False, full_name,
                                    detail=f"attach({name}) 失败，已回滚旧代: {msg}")
            try:
                bridge.open(name)           # 尽力 open；失败呈 failed 不回滚
            except Exception:  # noqa: BLE001
                pass
            swapped.append(name)
        elif was_live_here:
            detached.append(name)           # 新代删除该设备
        else:
            _AdapterFactory._REGISTRY.pop(name, None)   # 未装配且已不声明：清登记

    return ReloadResult(True, full_name, swapped=swapped, detached=detached,
                        detail=(f"新代 {full_name} 生效：替换 {len(swapped)} 台"
                                + (f"，移除 {detached}" if detached else "")))


# ---------------------------------------------------------------------------
# 变更检测（可选入口辅助：按 mtime/哈希找出"改动过的设备包"）
# ---------------------------------------------------------------------------

_SNAPSHOTS: Dict[str, Tuple[float, int]] = {}


def scan_changed_packages(adapters_dir: Optional[str] = None) -> List[str]:
    """相对上次快照，返回 (mtime,size) 变化的 devices/adapters/*.py 模块名列表。

    快照记录在进程内（_SNAPSHOTS）；首次调用 = 建基线返回 []。
    显式入口（菜单/API 指定文件）不依赖本函数——此为"自动发现更新"的轻量实现。
    """
    d = adapters_dir or os.path.join(_repo_root(), "ctrl", "devices", "adapters")
    changed: List[str] = []
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        full = os.path.join(d, fn)
        try:
            stat = os.stat(full)
        except OSError:
            continue
        key = f"{_ADAPTER_PKG}.{fn[:-3]}"
        sig = (stat.st_mtime, stat.st_size)
        prev = _SNAPSHOTS.get(key)
        _SNAPSHOTS[key] = sig
        if prev is not None and prev != sig:
            changed.append(key)
    return changed
