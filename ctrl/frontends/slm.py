"""SLM front end: the SLM parameter panels, driven over a stage link.

The panels and their stages come from the SLM repository; every parameter
write becomes one configure frame to the SLM host. Nothing here knows about
CGH, torch or the pipeline: those stay on the machine that owns the display.
"""

from __future__ import annotations

import math
import os

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import DeviceBlock, device_label, set_glow
from ctrl.frontends.slm_host import SlmHost, slm_import
from ctrl.frontends.slm_link import read_link, write_link
from ctrl.pick import Slot

DEVICES = {
    "X15213_02": "X15213_02.parameters_X15213_02",
    "X15213_03": "X15213_03.parameters_X15213_1013",
}


class _HostFace:
    """The few things the panels ask of a main window."""

    def __init__(self, block):
        self._block = block

    def compute_cgh(self, *_):
        self._block.request_run()

    def refresh_display(self, *_):
        return None


class _NullPipeline:
    output = None


class SlmBlock(DeviceBlock):
    """One device: a link to the SLM host, and the panels that edit it."""

    remoteEvent = QtCore.pyqtSignal(object)   # 主机自己改的参数，转回 GUI 线程

    def __init__(self, device, ports=None, parent=None):
        super().__init__(device, None, parent)
        self.host = None
        self.panels = []
        self.param = None
        self._saved = {}
        self.canvas = None
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)

        bar = QtWidgets.QHBoxLayout()
        link = read_link()
        self.host_edit = QtWidgets.QLineEdit(str(link["host"]))
        self.host_edit.setFixedWidth(110)
        self.port_edit = QtWidgets.QLineEdit(str(link["port"]))
        self.port_edit.setFixedWidth(60)
        self.connect_button = QtWidgets.QPushButton("连接")
        self.status = QtWidgets.QLabel("未连接 · 点「连接」读取 SLM 主机参数")
        self.status.setObjectName("slmStatus")
        bar.addWidget(QtWidgets.QLabel("主机"))
        bar.addWidget(self.host_edit)
        bar.addWidget(QtWidgets.QLabel("端口"))
        bar.addWidget(self.port_edit)
        bar.addWidget(self.connect_button)
        bar.addWidget(self.status, 1)
        box.addLayout(bar)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.container = QtWidgets.QWidget()
        self.panel_layout = QtWidgets.QVBoxLayout(self.container)
        self.panel_layout.setContentsMargins(2, 2, 2, 2)
        self.panel_layout.setSpacing(6)
        self.panel_layout.addStretch(1)
        self.scroll.setWidget(self.container)
        box.addWidget(self.scroll, 1)

        self.connect_button.clicked.connect(self._toggle_connection)
        self.host_edit.editingFinished.connect(self._save_link)
        self.port_edit.editingFinished.connect(self._save_link)
        self.remoteEvent.connect(self._apply_remote, QtCore.Qt.QueuedConnection)
        self._dirty = QtCore.QTimer(self)
        self._dirty.setSingleShot(True)
        self._dirty.setInterval(50)
        self._dirty.timeout.connect(lambda: self.draftChanged.emit(self.device_id()))

    @property
    def default_size(self):
        return (4, 4)

    def say(self, text, bad=False):
        self.status.setText(text)
        self.status.setStyleSheet("color:#c0392b" if bad else "color:#4a9d5f")

    def _save_link(self):
        """The frontend is the only editor of the SLM host address."""
        try:
            write_link(self.host_edit.text().strip(), int(self.port_edit.text().strip()))
        except (TypeError, ValueError, OSError) as error:
            self.say(f"连接配置未保存：{error}", bad=True)

    # ---- 连接 ----

    def _toggle_connection(self):
        if self.host is None:
            self._connect()
        else:
            self._disconnect()
            self.say("未连接")

    def _connect(self):
        try:
            write_link(self.host_edit.text().strip(), int(self.port_edit.text().strip()))
            host = SlmHost()
        except (TypeError, ValueError, OSError) as error:
            self.say(f"连接配置无效：{error}", bad=True)
            return
        try:
            host.connect()
        except ImportError as error:
            host.close()
            self.say(f"找不到 SLM 代码：{error}", bad=True)
            return
        except Exception as error:
            host.close()
            self.say(f"连接失败：{error}", bad=True)
            return
        self.host = host
        try:
            self._build_panels(host.stages)
        except Exception as error:
            self._disconnect()
            self.say(f"面板构建失败：{type(error).__name__}: {error}", bad=True)
            return
        self.host.registry.on_op(lambda _event: self._touch())
        self._watch_commits()
        self._watch_touches()
        self._push_saved()
        try:
            self.host.link.subscribe(self.remoteEvent.emit)   # 读者线程只发信号，不碰控件
            self.host.port.pull()
        except Exception as error:
            self.say(f"订阅失败：{error}", bad=True)
            return
        self.connect_button.setText("断开")
        self.say("已连接")

    def _touch(self):
        """One paint for a burst of host edits; the host compares at paint time."""
        if not self._dirty.isActive():
            self._dirty.start()

    def _watch_touches(self):
        """A panel touch is a draft; let the host repaint with its own lights."""
        touched = self.host.registry.mark_touched

        def watch(full_name, new_value):
            touched(full_name, new_value)
            self._touch()

        self.host.registry.mark_touched = watch

    def _watch_commits(self):
        """A panel's Enter commits on the host; write the same values into the snapshot."""
        submit = self.host.registry.submit_changes

        def watched(*args, **kwargs):
            reply = submit(*args, **kwargs)
            self.commitRequested.emit(self.device_id())
            return reply

        self.host.registry.submit_changes = watched

    def _push_saved(self):
        """The snapshot is this experiment's configuration: send it to the host."""
        known = {name: value for name, value in self._saved.items()
                 if name in self.host.registry._bindings}
        if not known:
            return
        try:
            reply = self.host.link.request("configure", changes=known, refresh=False)
        except Exception as error:
            self.say(f"回灌快照失败：{error}", bad=True)
            return
        self.host.registry.apply_values(reply.get("values") or {}, "snapshot")
        dropped = len(self._saved) - len(known)
        note = f"，忽略 {dropped} 个未知参数" if dropped else ""
        self.say(f"已回灌 {len(known)} 个快照参数{note}")

    def request_run(self):
        if self.host is None:
            self.say("未连接，无法运行", bad=True)
            return
        try:
            self.host.port.run()
        except Exception as error:
            self.say(f"运行失败：{error}", bad=True)
        else:
            self.say("已通知 SLM 主机运行")

    def _apply_remote(self, message):
        """Something the host changed: mirror it into this side."""
        if self.host is None:
            return
        if message.get("event") == "data":
            self.host.port.apply_event(message)
            return
        self.host.registry.apply_event(message)

    def _on_remote_data(self, data):
        """The host ran something: refresh the hologram view with its thumbnail."""
        if self.canvas is not None and data.final_holo is not None:
            self.canvas.holo_img.setImage(data.final_holo, levels=(0, 255))

    def _build_panels(self, stages):
        canvas_mod, basic, correction, cgh, output = slm_import(
            "components.canvas", "components.basic_control",
            "components.correction_panel", "components.cgh_panel",
            "components.slm_output")
        self.param = _device_params()
        self.host.port.on_data(self._on_remote_data)
        host = _HostFace(self)
        panels = {
            "basic": basic.BasicControlPanel(None, self.host.registry, stages),
            "correction": correction.CorrectionPanel(self.param, self._slm_name(),
                                                     self.host.registry, splitter=None,
                                                     stages=stages),
            "cgh": cgh.CGHControlPanel(self.param, self.host.registry, gui=host, stages=stages),
            "slm_panel": output.SLMOutputPanel(self.param, self.host.registry,
                                               _NullPipeline(), gui=host),
        }
        widgets = {key: panel.init_ui() for key, panel in panels.items()}
        self.panels = list(panels.values())
        self.canvas = canvas_mod.build_canvas(
            self.host.port, self.param,
            panel_widget=widgets.get, console_order=tuple(widgets),
            can_edit=None, runtime=None, pattern_dir="")
        self.panel_layout.insertWidget(self.panel_layout.count() - 1, self.canvas.root)
        self._disable_window_fit()
        for widget in self._pickable().values():
            widget.installEventFilter(self)

    def _disable_window_fit(self):
        """Embedded panels must never resize the console's own top-level window."""
        try:
            param_group = slm_import("service.ParamGroup")[0]
        except Exception:
            return
        for box in self.findChildren(param_group.CollapseBox):
            box.auto_fit_window = False

    def _slm_name(self):
        return os.environ.get("SLM_DEVICE", "X15213_02")

    def _disconnect(self):
        while self.panel_layout.count() > 1:
            item = self.panel_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._dirty.stop()
        self.panels, self.param = [], None
        self.canvas = None
        if self.host is not None:
            self.host.close()
            self.host = None
        self.connect_button.setText("连接")

    # ---- 设备块协议 ----

    def load(self, config):
        config = config or {}
        self._saved = dict(config.get("params") or {})

    def _wired(self):
        """Parameters a stage actually receives; the snapshot stores exactly these."""
        if self.host is None:
            return ()
        registry = self.host.registry
        return tuple(name for name in registry.wired() if name in registry._bindings)

    def _current(self, name):
        """The value the panel shows, in the parameter's own type."""
        registry = self.host.registry
        binding = registry._bindings[name]
        if binding.widget is None:
            return registry.committed()[name]
        return registry._coerce(binding.spec, binding.read())

    @staticmethod
    def _same(left, right):
        if left == right:
            return True
        try:
            return math.isclose(float(left), float(right), rel_tol=1e-9)
        except (TypeError, ValueError):
            return str(left) == str(right)

    def dirty_keys(self, config):
        if self.host is None:
            return ()
        saved = (config or {}).get("params") or {}
        keys = []
        for name in self._wired():
            try:
                value = self._current(name)
            except (TypeError, ValueError):
                keys.append(name)
                continue
            if name not in saved or not self._same(saved[name], value):
                keys.append(name)
        return tuple(keys)

    def snapshot_fragment(self, config):
        if self.host is None:
            return {}
        params = {name: self._current(name) for name in self._wired()}
        self._saved = dict(params)
        return {"params": params}

    def _pickable(self):
        if self.host is None:
            return {}
        sweepable = {"number", "integer", "boolean", "string"}
        return {name: binding.widget
                for name, binding in self.host.registry._bindings.items()
                if binding.widget is not None and binding.stage_write is not None
                and getattr(binding.spec, "writable", True)
                and binding.spec.type_name in sweepable}

    def _path(self, name):
        return f"{self.device_id()}/params/{name}"

    def pick_fields(self):
        return self._pickable()

    def pick_slot(self, name):
        binding = self.host.registry._bindings[name]
        spec = binding.spec
        try:
            value = self._current(name)
        except (TypeError, ValueError):
            value = self.host.registry._committed.get(name, binding.read())
        return Slot(self.device_id(), self._path(name), "slm.param", {"name": name},
                    value=value, unit=spec.unit, display_unit=spec.unit,
                    label=spec.desc or name.rsplit(".", 1)[-1],
                    type=spec.type_name).as_dict()

    def mark_selected(self, paths):
        for name, widget in self._pickable().items():
            set_glow(widget, self._path(name) in paths)

    def eventFilter(self, obj, event):
        if self._picking and event.type() == QtCore.QEvent.MouseButtonPress:
            name = next((item for item, widget in self._pickable().items() if widget is obj), "")
            if name:
                self.slotPicked.emit(self.pick_slot(name))
            return True
        return super().eventFilter(obj, event)

    def status_keys(self):
        if self.host is None:
            return ()
        registry = self.host.registry
        return tuple(name for name in self._wired()
                     if registry._bindings[name].widget is not None)

    def set_status(self, uid, key, state, text):
        if self.host is None or uid != self.device_id():
            return
        self.host.registry.paint(key, state, text)

    def shutdown(self):
        self._disconnect()


def _device_params():
    """The constants a panel needs (wavelength, resolution, pixel size)."""
    name = DEVICES.get(os.environ.get("SLM_DEVICE", "X15213_02"),
                       DEVICES["X15213_02"])
    return slm_import(name)[0]


def build_block(device, ports=None, parent=None, values=None):
    block = SlmBlock(device, ports, parent)
    block.setToolTip(device_label(device))
    return block
