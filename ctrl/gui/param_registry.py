# -*- coding: utf-8 -*-
"""
gui/param_registry.py — 参数注册表：两阶段提交（SLM 移植，t56）

从 SLM `src/service/registry.py`（538 行，零 Qt 依赖）移植核心：
  bind / bind_widget / mark_touched / commit_pending / discard_pending
  / _values_differ（相对容差）/ collect / load / mark_updated / on_after_write
删除 SLM 业务段：register(stage)/_infer_source_from_keys/suggested_source_type
（Controller 无 SLM 管线）。

**新增红色失败态**（SLM 原版缺红，设计 §3.2）：
  commit_pending 对每个写入包 try/except——失败 → 行标红（RED）+ 记录
  last_error_map[full_name]；下次触摸/提交清除红。

参数全名规范：`{device}.{param}`（t1 §4.1 / A 稿 §3.2）。
每设备一个 registry 实例（隔离失败域，t1 §5 风险 4）。

样式（行级容器背景）：
  YELLOW #fff3cd（已编辑未提交）/ GREEN #d4edda（已提交）/ RED #f8d7da（提交失败）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass
class ParamSpec:
    """参数元数据（声明用；Controller 模板按 _PARAM_META 生成）。"""

    type: type = str
    default: Any = None
    unit: str = ""
    desc: str = ""
    range: Optional[tuple] = None
    options: Optional[list] = None
    scientific: bool = False


class ParamRegistry:
    """两阶段提交参数注册表（每设备一个实例）。"""

    YELLOW = "background-color: #fff3cd;"
    GREEN = "background-color: #d4edda;"
    RED = "background-color: #f8d7da;"

    # ── 科学计数法格式化 / 解析 ──

    @staticmethod
    def format_scientific(value: Any, precision: int = 6) -> str:
        if value == 0:
            return "0.0"
        return f"{value:.{precision}g}"

    @staticmethod
    def parse_scientific(text: str) -> float:
        try:
            return float(text)
        except (ValueError, TypeError):
            s = str(text).strip().replace("×10^", "e").replace("×10⁻", "e-")
            s = s.replace("×10", "e").replace("E", "e")
            s = s.replace("−", "-").replace("＋", "+")
            try:
                return float(s)
            except ValueError:
                return 0.0

    def __init__(self):
        # full_name → (read_fn, write_fn)
        self._bindings: Dict[str, tuple] = {}
        # full_name → 高亮目标（行容器）
        self._widget_map: Dict[str, Any] = {}
        self._highlight_widgets: set = set()
        # full_name → {'widget','old_value','new_value'}
        self._pending: Dict[str, dict] = {}
        # 最后一次成功提交的值（比较基准）
        self._last_committed: Dict[str, Any] = {}
        # t56：最近一次提交失败的错误信息（红态）；成功后清除
        self._last_error_map: Dict[str, str] = {}
        self._after_write_callbacks: list = []

    # ── 绑定 ──

    def bind(self, full_name: str, read_fn: Callable, write_fn: Callable,
             widget: Any = None, display_fn: Callable = None):
        """绑定参数。

        read_fn    读控件值（触摸/collect 用）
        write_fn   提交写入（commit_pending/set 走它——Controller 下为 bridge.set）
        display_fn 只写控件显示（load 初始填充走它——绝不触发 bridge.set）
        """
        if display_fn is None:
            display_fn = write_fn   # 显式 bind 未给 display 时保持兼容（=write_fn）
        if widget is not None:
            self._widget_map[full_name] = widget
            original_write = write_fn

            def _green_write(v, ow=original_write, w=widget):
                ow(v)
                self._last_error_map.pop(full_name, None)
                self._highlight_widgets.add(w)
                try:
                    self._apply_style(w, self.GREEN)
                except Exception as exc:
                    print(f"[param_registry] 绿色高亮失败: {exc}")

            write_fn = _green_write
        self._bindings[full_name] = (read_fn, write_fn, display_fn)

    def bind_widget(self, full_name: str, widget: Any, kind: Optional[str] = None,
                    read_fn: Callable = None, write_fn: Callable = None,
                    commit_on_change: Optional[bool] = None,
                    on_return: Optional[Callable] = ...,
                    highlight: Any = None):
        """一行式控件绑定（SLM bind_widget 移植）。

        kind 自动探测顺序：combobox（currentText）→ checkbox（isChecked）
        → spinbox（value/setValue）→ lineedit（text/setText）→ custom。
        checkbox/combobox 默认变更即提交；lineedit/scientific 回车提交。
        """
        if kind is None:
            if hasattr(widget, "currentText"):
                kind = "combobox"
            elif hasattr(widget, "isChecked") and not hasattr(widget, "text"):
                kind = "checkbox"
            elif hasattr(widget, "value") and hasattr(widget, "setValue"):
                kind = "spinbox"
            elif hasattr(widget, "text") and hasattr(widget, "setText"):
                kind = "lineedit"
            else:
                kind = "custom"

        if read_fn is None:
            if kind == "combobox":
                read_fn = lambda: widget.currentText()
            elif kind == "checkbox":
                read_fn = lambda: widget.isChecked()
            elif kind == "spinbox":
                read_fn = lambda: widget.value()
            elif kind == "scientific":
                read_fn = lambda: self.parse_scientific(widget.text())
            elif kind == "lineedit":
                read_fn = lambda: widget.text()
            else:
                read_fn = lambda: getattr(widget, "value", lambda: widget.text())()
        if write_fn is None:
            if kind == "combobox":
                write_fn = lambda v: self._set_combobox_value(widget, v)
            elif kind == "checkbox":
                write_fn = lambda v, w=widget: w.setChecked(
                    bool(v) if not isinstance(v, str)
                    else v.strip().lower() in ("true", "1", "yes", "on"))
            elif kind == "spinbox":
                write_fn = lambda v: widget.setValue(int(v))
            elif kind == "scientific":
                write_fn = lambda v: widget.setText(self.format_scientific(v))
            elif kind == "lineedit":
                write_fn = lambda v: widget.setText(str(v))
            else:
                write_fn = lambda v: widget.setText(str(v))

        # t60：display_fn = 只写控件（初始载入显示；t61 起无轮询回读），与 write_fn（提交走 bridge.set）分离
        if kind == "combobox":
            display_fn = lambda v: self._set_combobox_value(widget, v)
        elif kind == "checkbox":
            display_fn = lambda v, w=widget: w.setChecked(
                bool(v) if not isinstance(v, str)
                else v.strip().lower() in ("true", "1", "yes", "on"))
        elif kind == "spinbox":
            display_fn = lambda v: widget.setValue(int(v))
        elif kind == "scientific":
            display_fn = lambda v: widget.setText(self.format_scientific(v))
        elif kind == "lineedit":
            display_fn = lambda v: widget.setText(str(v))
        else:
            display_fn = lambda v: widget.setText(str(v))

        hl = highlight if highlight is not None else widget
        self.bind(full_name, read_fn, write_fn, widget=hl, display_fn=display_fn)

        # 触摸信号
        touch_sig = None
        if kind == "combobox":
            touch_sig = widget.currentIndexChanged
        elif kind == "checkbox":
            touch_sig = widget.stateChanged
        elif kind == "spinbox":
            touch_sig = widget.valueChanged
        elif kind in ("lineedit", "scientific"):
            touch_sig = widget.textChanged
        if touch_sig is not None:
            touch_sig.connect(
                lambda *_, fn=full_name, r=read_fn:
                self.mark_touched(fn, self._safe_read(r)))

        # 提交信号
        if kind in ("lineedit", "scientific"):
            if on_return is not ...:
                if on_return is not None:
                    widget.returnPressed.connect(on_return)
            else:
                widget.returnPressed.connect(self.commit_pending)
        elif kind in ("combobox", "checkbox"):
            commit = commit_on_change if commit_on_change is not None else (kind == "checkbox")
            if commit and touch_sig is not None:
                touch_sig.connect(
                    lambda *_, fn=full_name, r=read_fn:
                    (self.mark_touched(fn, r()), self.commit_pending()))
        # plaintext 无 returnPressed；multext 提交由工厂手动触发

    @staticmethod
    def _safe_read(r: Callable) -> Any:
        """安全读值（read_fn 可能做 bridge I/O 并抛异常——t56 防 Qt 槽崩溃）。"""
        try:
            return r()
        except Exception as exc:
            print(f"[param_registry] 读值失败: {exc}")
            return None

    @staticmethod
    def _set_combobox_value(widget: Any, value: Any) -> None:
        """combobox 写值（t80 交接加固，enum 播种值形制）：精确匹配 → 大小写
        不敏感匹配 → 无匹配保持当前选择。

        QComboBox.setCurrentText 对大小写不匹配的值会静默落空/将 index 置 -1
        （选择被清空）——播种基准与实际显示不一致，破坏两阶段提交 diff 语义。
        """
        text = str(value)
        if widget.findText(text) >= 0:
            widget.setCurrentText(text)
            return
        lowered = text.lower()
        for i in range(widget.count()):
            if widget.itemText(i).lower() == lowered:
                widget.setCurrentIndex(i)
                return
        # 无匹配：保持当前选择（避免 setCurrentText 的 index=-1 副作用）

    # ── after_write ──

    def on_after_write(self, callback: Callable):
        self._after_write_callbacks.append(callback)

    # ── 两阶段提交 ──

    def mark_touched(self, full_name: str, new_value: Any):
        entry = self._bindings.get(full_name)
        if entry is None:
            return
        _, read_fn, _ = entry
        if full_name not in self._pending:
            old_value = self._last_committed.get(full_name)
            if old_value is None:
                try:
                    old_value = read_fn()
                except Exception:
                    old_value = new_value
            self._pending[full_name] = {
                "widget": self._widget_map.get(full_name),
                "old_value": old_value,
                "new_value": new_value,
            }
        else:
            self._pending[full_name]["new_value"] = new_value
        w = self._widget_map.get(full_name)
        if w is not None:
            try:
                self._apply_style(w, self.YELLOW)
            except Exception as exc:
                print(f"[param_registry] 黄色高亮失败: {exc}")

    def commit_pending(self, suppress_after_write: bool = False):
        """阶段二：diff → 只写改变项 → 成功绿 / 失败红（t56 新增红态）。"""
        if not self._pending:
            return
        self._clear_highlights()
        for info in self._pending.values():
            w = info.get("widget")
            if w is not None:
                try:
                    self._apply_style(w, "")
                except Exception as exc:
                    print(f"[param_registry] 清除 pending 黄色失败: {exc}")

        committed = False
        for fn, info in list(self._pending.items()):
            entry = self._bindings.get(fn)
            if entry is None:
                continue
            old_v, new_v = info["old_value"], info["new_value"]
            w = info.get("widget")
            if not self._values_differ(old_v, new_v):
                continue  # 未变：保持无色
            _, write_fn, _ = entry
            try:
                write_fn(new_v)
                self._last_committed[fn] = new_v
                self._last_error_map.pop(fn, None)  # 成功清除红
                committed = True
            except Exception as exc:
                # t56：提交失败 → 红 + 错误记录 + tooltip
                self._last_error_map[fn] = str(exc)
                if w is not None:
                    try:
                        self._apply_style(w, self.RED)
                        w.setToolTip(f"提交失败: {exc}")
                    except Exception:
                        pass
                print(f"[param_registry] 提交 {fn} 失败: {exc}")

        self._pending.clear()
        if committed and not suppress_after_write:
            for cb in self._after_write_callbacks:
                try:
                    cb()
                except Exception as exc:
                    print(f"[param_registry] after_write 异常: {exc}")

    def discard_pending(self):
        for info in self._pending.values():
            w = info.get("widget")
            if w is not None:
                try:
                    self._apply_style(w, "")
                except Exception as exc:
                    print(f"[param_registry] discard_pending 清除样式失败: {exc}")
        self._pending.clear()

    @staticmethod
    def _values_differ(a: Any, b: Any) -> bool:
        """相对容差比较（兼容科学计数极小值）。"""
        try:
            fa = float(a) if a is not None else 0.0
            fb = float(b) if b is not None else 0.0
            diff = abs(fa - fb)
            if diff == 0.0:
                return False
            scale = max(abs(fa), abs(fb))
            if scale > 0:
                return diff / scale > 1e-9
            return True
        except (ValueError, TypeError):
            return str(a) != str(b)

    # ── 高亮管理 ──

    def mark_updated(self, widget: Any):
        self._clear_highlights()
        self._highlight_widgets.add(widget)
        try:
            self._apply_style(widget, self.GREEN)
        except Exception as exc:
            print(f"[param_registry] mark_updated 高亮失败: {exc}")

    def _clear_highlights(self):
        for w in self._highlight_widgets:
            try:
                self._apply_style(w, "")
            except Exception as exc:
                print(f"[param_registry] _clear_highlights 失败: {exc}")
        self._highlight_widgets.clear()

    @staticmethod
    def _apply_style(widget: Any, qss: str):
        if hasattr(widget, "set_highlight"):
            try:
                widget.set_highlight(qss)
                return
            except Exception:
                pass
        widget.setStyleSheet(qss)

    # ── 立即写入 / 快照 ──

    def set(self, full_name: str, value: Any):
        entry = self._bindings.get(full_name)
        if entry is None:
            raise KeyError(f"[param_registry] 未注册的参数: {full_name}")
        self.discard_pending()
        self._clear_highlights()
        _, write_fn, _ = entry
        write_fn(value)
        self._last_committed[full_name] = value
        for cb in self._after_write_callbacks:
            try:
                cb()
            except Exception as exc:
                print(f"[param_registry] after_write 回调异常: {exc}")

    def collect(self) -> Dict[str, Any]:
        return {fn: read_fn() for fn, (read_fn, _, _) in self._bindings.items()}

    def load(self, data: Dict[str, Any], *, suppress_after_write: bool = False,
             tolerant: bool = False):
        """批量载入显示（走 display_fn 只写控件，**绝不经 write_fn/bridge.set**）。

        先记 _last_committed 再写控件（回填不误报黄，t1 §5 风险 3）。
        tolerant=True（初始填充场景）：None/'' 值跳过（不显示、不更新基准、不打日志刷屏）；
        display 异常同样静默跳过。
        """
        self.discard_pending()
        self._clear_highlights()
        for full_name, value in data.items():
            entry = self._bindings.get(full_name)
            if entry is None:
                continue
            _, _, display_fn = entry
            if tolerant and (value is None
                             or (isinstance(value, str) and not value.strip())):
                continue  # t60：空值容错——不显示、不更新基准、不打日志
            try:
                self._last_committed[full_name] = value  # 先更新基准
                display_fn(value)                        # 只写控件显示（不触发 bridge.set）
            except Exception as exc:
                if not tolerant:
                    print(f"[param_registry] load {full_name} 失败: {exc}")
                # tolerant：静默跳过（显示容错，不刷屏）
        self._pending.clear()
        if not suppress_after_write:
            for cb in self._after_write_callbacks:
                try:
                    cb()
                except Exception as exc:
                    print(f"[param_registry] after_write 回调异常: {exc}")

    # ── 查询（t56：红态错误 / pending 数量） ──

    def last_error(self, full_name: str) -> str:
        return self._last_error_map.get(full_name, "")

    def has_pending(self) -> bool:
        return bool(self._pending)
