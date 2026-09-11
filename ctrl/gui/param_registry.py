# -*- coding: utf-8 -*-
"""gui/param_registry.py — 参数注册表（param_manager 独立库薄适配层）

2026-09-11 C1 换引擎：原 433 行自研实现（SLM 移植 + t56 红灯）退役，
心脏换成共享库 `Param manager/param_manager/core.py`（v1.1.1）。
本文件只剩 Controller 项目策略，框架逻辑零复制：

  · 引导：定位独立库（PARAM_MANAGER_HOME 或 code/python 同级目录）；
  · Controller 策略一（t60/t61 红线）：write_fn = bridge.set 纯下发硬件，
    display_fn 一律自动生成为"只写控件"——bind_widget 的 load/初始填充
    绝不触发硬件下发。纯 UI 软件（EL/SLM）display=write 同路，本策略
    是硬件项目专属，故落在适配层而非库；
  · Controller 策略二（提交触发器旧规）：checkbox 变更即提交；
    combobox/spinbox 默认只黄（攒批，等显式 commit_pending 或
    commit_on_change=True 覆盖）；lineedit/scientific 回车提交。
    库默认是 spinbox/combobox 变更即提交，这里按项目语义覆写默认值；
  · 兼容面：bind() 公开签名、mark_updated()、YELLOW/GREEN/RED 类常量、
    ParamSpec 名字 re-export（旧代码 import 不用改）。

库带来的增量红利（对既有调用点零要求）：元数据在册（schema/search 可查，
AI 接入的地基）、_coerce 校验、source 归因 + on_op 事件流、来源灯
（ai 紫实线 / remote 青虚线）、seed_baseline、防抖调度器接口。

参数全名规范：`{device}.{param}`（t1 §4.1）。每设备一个 registry 实例
（隔离失败域，t1 §5 风险 4）——实例化纪律不变。

样式（行级容器背景，库 RegistryStyle 默认主题）：
  YELLOW #fff3cd / GREEN #d4edda / RED #f8d7da（t56 红态 + tooltip）
"""
from __future__ import annotations

import os
import sys
from typing import Any, Callable, Dict

# ── 引导独立框架包（与 SLM/EL 同一份 param_manager，禁止拷贝分叉）──
if 'param_manager' not in sys.modules:
    _home = os.environ.get('PARAM_MANAGER_HOME')
    if not _home:
        _d = os.path.dirname(os.path.abspath(__file__))
        for _ in range(6):
            _c = os.path.join(_d, 'Param manager')
            if os.path.isdir(os.path.join(_c, 'param_manager')):
                _home = _c
                break
            _d = os.path.dirname(_d)
    if not _home:
        raise ImportError(
            "找不到 param_manager 独立库：设 PARAM_MANAGER_HOME 环境变量，"
            "或把库放在 code/python/Param manager（本文件向上 6 级内搜索）")
    if _home not in sys.path:
        sys.path.insert(0, _home)

from param_manager.core import (  # noqa: E402
    ParamRegistry as _LibParamRegistry,
    ParamSpec,
    RegistryStyle,
)

__all__ = ['ParamRegistry', 'ParamSpec', 'RegistryStyle']

_UNSET = object()          # display_fn "未显式传"哨兵（None=显式要默认同路）


class ParamRegistry(_LibParamRegistry):
    """Controller 策略的注册表（库 ParamRegistry 薄子类）。"""

    # 兼容旧代码的类常量（灯色与库默认主题一致，仅字面量导出）
    YELLOW = "background-color: #fff3cd;"
    GREEN = "background-color: #d4edda;"
    RED = "background-color: #f8d7da;"

    def bind_widget(self, full_name: str, widget: Any,
                    kind: str = None, spec: ParamSpec = None,
                    read_fn: Callable = None, write_fn: Callable = None,
                    display_fn: Callable = _UNSET,
                    commit_on_change=None, on_return=...,
                    highlight: Any = None, painter: str = ''):
        # 1) kind 探测（与库同序，先探出来才能按 kind 定项目默认）
        if kind is None:
            if hasattr(widget, 'currentText'):
                kind = 'combobox'
            elif hasattr(widget, 'isChecked') and not hasattr(widget, 'text'):
                kind = 'checkbox'
            elif hasattr(widget, 'value') and hasattr(widget, 'setValue'):
                kind = 'spinbox'
            elif hasattr(widget, 'text') and hasattr(widget, 'setText'):
                kind = 'lineedit'
            else:
                kind = 'custom'

        # 2) Controller 红线：display 一律只写控件（write_fn 是 bridge.set）。
        #    显式传 None 才回库默认（display=write，纯 UI 场景用）。
        if display_fn is _UNSET:
            display_fn = self._default_write(widget, kind)

        # 3) 提交触发器项目默认：checkbox 变更即提交；combobox/spinbox 只黄
        #    （攒批语义——调用点显式 commit_on_change=True 可覆盖，
        #    设备页模板对 combobox 就是这么做的）。
        if commit_on_change is None and kind in ('combobox', 'spinbox'):
            commit_on_change = False

        super().bind_widget(
            full_name, widget, kind=kind, spec=spec, read_fn=read_fn,
            write_fn=write_fn, display_fn=display_fn,
            commit_on_change=commit_on_change, on_return=on_return,
            highlight=highlight, painter=painter)

    # ── 兼容面（旧公开 API，新代码勿用：register()/note_change() 替代）──

    @property
    def _widget_map(self) -> Dict[str, Any]:
        """旧私有属性兼容视图：full_name → 高亮控件（smoke 脚本在用）。"""
        return {fn: b.widget for fn, b in self._bindings.items()
                if b.widget is not None}

    def bind(self, full_name: str, read_fn: Callable, write_fn: Callable,
             widget: Any = None, display_fn: Callable = None):
        """旧三元直绑（库 register 的薄包装）。"""
        self.register(full_name, ParamSpec('str'), read_fn, write_fn,
                      display_fn=display_fn, widget=widget)

    def mark_updated(self, widget: Any):
        """手动标绿某控件（外部确认写入后调用）。"""
        self._clear_highlights()
        try:
            self._apply_style(widget, self.GREEN)
        except Exception as exc:                       # noqa: BLE001
            print(f"[param_registry] mark_updated 高亮失败: {exc}")
