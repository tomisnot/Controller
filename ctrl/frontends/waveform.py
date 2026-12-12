"""Waveform front end: one device, one editor, its own output set.

AWG and VSG are two thin modules next to this one; each states its own kind, so
nothing has to be inferred from the registry.
"""
from __future__ import annotations

from copy import deepcopy
import importlib

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import ComplexBlock, device_id, device_label, set_glow
from ctrl.device_manager.model import validate_driver_path
from ctrl.param_state import field_style
from ctrl.pick import Slot
from ctrl.waveform_editor import WaveformEditor
from ctrl.waveform_editor.tasks import TaskDefinition

CHANNELS = {"AWG": ("Y",), "VSG": ("I", "Q")}
CHANNEL_COLORS = ("#2f6fd0", "#e07b39", "#2f9e6b", "#a855f7", "#d9467a", "#0f9aa8")


def load_waveform_profile(device, kind):
    """Read the driver's channel capability; legacy fallback only for old data."""
    path = device.get("driver") if isinstance(device, dict) else getattr(device, "driver", "")
    if path:
        try:
            relative = validate_driver_path(path).replace("\\", "/")
            module = importlib.import_module(relative[:-3].replace("/", "."))
            profile = getattr(module, "WAVEFORM_PROFILE", None)
            channels = tuple(str(item) for item in (profile or {}).get("channels") or ())
            if channels:
                return {"kind": str((profile or {}).get("kind") or kind), "channels": channels}
        except Exception:
            pass
    return {"kind": kind, "channels": tuple(CHANNELS[kind])}


class _GroupCard(QtWidgets.QFrame):
    """One task instance: dashed border, channel-count badge, script and params."""

    clicked = QtCore.pyqtSignal()

    def __init__(self, channels, task, definitions, colors, parent=None):
        super().__init__(parent)
        color = colors.get(channels[0], CHANNEL_COLORS[0])
        self.setObjectName("waveformGroupCard")
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setStyleSheet(
            f"QFrame#waveformGroupCard {{ border: 2px dashed {color}; border-radius: 6px;"
            f" background: #ffffff; }}")
        self.fields = {}
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(9, 6, 9, 7)
        root.setSpacing(4)
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        badge = QtWidgets.QLabel(str(len(channels)))
        badge.setObjectName("waveformChannelCount")
        badge.setStyleSheet(
            f"background: {color}; color: white; border-radius: 3px; padding: 1px 5px;")
        badge.setFixedSize(22, 18)
        badge.setAlignment(QtCore.Qt.AlignCenter)
        badge.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        head.addWidget(badge, 0, QtCore.Qt.AlignVCenter)
        name = QtWidgets.QLabel(task.meta.get("name") or "任务")
        name.setObjectName("waveformTaskName")
        name.setStyleSheet("color:#2f6fd0; font-weight:600; font-size:14px;")
        name.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        head.addWidget(name, 1, QtCore.Qt.AlignVCenter)
        head.addStretch(0)
        root.addLayout(head)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(2)
        parameters = task.meta.get("parameters") or []
        show_channels = len(channels) > 1
        parameter_row = 1 if show_channels else 0
        for index, channel in enumerate(channels):
            channel_color = colors.get(channel, CHANNEL_COLORS[0])
            if show_channels:
                chip = QtWidgets.QLabel(str(channel))
                chip.setStyleSheet(f"color: {channel_color}; font-weight: 600;")
                chip.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
                grid.addWidget(chip, 0, index)
            values = (definitions.get(channel) or {}).get("parameters") or {}
            column = QtWidgets.QVBoxLayout()
            column.setSpacing(1)
            channel_fields = {}
            for field in parameters:
                key, kind = field["key"], field["type"]
                value = values.get(key, field.get("default"))
                row = QtWidgets.QHBoxLayout()
                row.setSpacing(4)
                caption = QtWidgets.QLabel(field["label"])
                caption.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
                row.addWidget(caption)
                if kind == "boolean":
                    widget = QtWidgets.QCheckBox()
                    widget.setChecked(bool(value))
                    widget.setEnabled(False)
                elif kind == "enum":
                    widget = QtWidgets.QComboBox()
                    widget.addItems(field["choices"])
                    widget.setCurrentText(str(value))
                    widget.setEnabled(False)
                else:
                    widget = QtWidgets.QLineEdit()
                    widget.setReadOnly(True)
                    widget.setText(str(value))
                    widget.setMaximumWidth(90)
                widget.installEventFilter(parent)
                row.addWidget(widget, 1)
                if field.get("unit"):
                    unit = QtWidgets.QLabel(field["unit"])
                    unit.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
                    row.addWidget(unit)
                channel_fields[key] = widget
                column.addLayout(row)
            self.fields[channel] = channel_fields
            holder = QtWidgets.QWidget()
            holder.setLayout(column)
            grid.addWidget(holder, parameter_row, index)
        root.addLayout(grid)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

class WaveformBlock(ComplexBlock):
    """Compact or full editor presentation, selected by the current snapshot."""

    waveformModeChanged = QtCore.pyqtSignal(str, str)

    def __init__(self, device, ports=None, parent=None, kind="AWG"):
        super().__init__(device, None, parent, placeholder=False)
        self.profile = load_waveform_profile(device, kind)
        self.kind = self.profile["kind"]
        self.channels = tuple(self.profile["channels"])
        self.active_channel = self.channels[0] if self.channels else ""
        self.selected_channels = {self.active_channel} if self.active_channel else set()
        self.mode = "compact"
        self.editor = WaveformEditor(self.kind, self)
        self.session = self.editor.specialized.session
        self.fields = {}
        self._statuses = {}
        self._selected_paths = set()
        self._definitions = {}
        self._units = {cid: ("V" if self.kind == "AWG" else "FS") for cid in self.channels}
        self._channels = set(self.channels)
        self._task_cache = {}
        self._colors = {channel: CHANNEL_COLORS[index % len(CHANNEL_COLORS)]
                        for index, channel in enumerate(self.channels)}
        self.channel_buttons = {}
        self.group_cards = []

        self.header_controls = QtWidgets.QWidget()
        header_layout = QtWidgets.QHBoxLayout(self.header_controls)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(3)
        self.header_channels = QtWidgets.QWidget()
        self.header_channel_layout = QtWidgets.QHBoxLayout(self.header_channels)
        self.header_channel_layout.setContentsMargins(0, 0, 0, 0)
        self.header_channel_layout.setSpacing(2)
        header_layout.addWidget(self.header_channels)
        self.full_button = QtWidgets.QPushButton("完整")
        self.full_button.setObjectName("waveformFull")
        self.full_button.clicked.connect(self._full_clicked)
        header_layout.addWidget(self.full_button)

        self.groups_container = QtWidgets.QWidget(self)
        self.groups_layout = QtWidgets.QVBoxLayout(self.groups_container)
        self.groups_layout.setContentsMargins(0, 0, 0, 0)
        self.groups_layout.setSpacing(6)
        self.layout().addWidget(self.groups_container)

        self.session.changed.connect(self._refresh)
        self.editor.specialized.taskDeleted.connect(self._task_deleted)
        self.editor.adopted.connect(self._adopted)
        self.editor.definition_changed.connect(self._waveform_edited)
        self._dialog = None
        self._apply_mode()
        self._refresh()

    @property
    def default_size(self):
        return (4, 4) if self.mode == "full" else (2, 2)

    def header_action(self):
        """Channel tabs and the full switch share the device-name row."""
        return self.header_controls

    def _apply_mode(self):
        full = self.mode == "full"
        self.header_channels.setVisible(not full)
        self.full_button.setText("极简" if full else "完整")
        self.groups_container.setVisible(not full)
        if full:
            group = self._group_channels(self.active_channel) or ([self.active_channel] if self.active_channel else [])
            definitions = {channel: self._definitions[channel] for channel in group
                           if channel in self._definitions}
            if definitions:
                self._prepare_editor()
            else:
                self._load_active_editor()
            if self.layout().indexOf(self.editor) < 0:
                self.layout().addWidget(self.editor, 1)
            self.editor.show()
        else:
            self.editor.hide()
            self.layout().removeWidget(self.editor)

    def set_view(self, mode):
        """Restore the component variant without emitting an edit."""
        if mode not in ("compact", "full"):
            mode = "compact"
        if mode == self.mode:
            return
        self.mode = mode
        self._apply_mode()
        self._refresh()

    def _toggle_mode(self):
        self.set_view("full" if self.mode == "compact" else "compact")
        self.waveformModeChanged.emit(device_id(self.device), self.mode)
        self.commitRequested.emit(self.device_id())

    def _full_clicked(self):
        self._toggle_mode()

    def _refresh(self):
        if self.mode == "full":
            return
        self._refresh_compact()

    def _empty_channels(self):
        return [channel for channel in self.channels if channel not in self._definitions]

    def _groups(self):
        seen = set()
        groups = []
        order = list(self.channels) + [channel for channel in self._definitions
                                       if channel not in self.channels]
        for channel in order:
            definition = self._definitions.get(channel)
            if not isinstance(definition, dict):
                continue
            group = (definition.get("task") or {}).get("group")
            if group:
                if group in seen:
                    continue
                seen.add(group)
                groups.append((group, self._group_channels(channel)))
            else:
                groups.append((None, [channel]))
        return groups

    def _channel_clicked(self, channel, modifiers=QtCore.Qt.NoModifier):
        if channel not in self._empty_channels():
            return
        multi = bool(modifiers & (QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier))
        if multi:
            if channel in self.selected_channels:
                self.selected_channels.discard(channel)
            else:
                self.selected_channels.add(channel)
            self.active_channel = channel
            self._refresh_compact()
            return
        if len(self.selected_channels) > 1 and channel in self.selected_channels:
            self.active_channel = channel
            self._refresh_compact()
            self._open_task_editor(list(self.selected_channels))
            return
        self.selected_channels = {channel}
        self.active_channel = channel
        self._refresh_compact()
        self._open_task_editor([channel])

    def _prepare_editor(self, draft=None):
        specs = []
        for _group, channels in self._groups():
            definitions = {channel: self._definitions[channel] for channel in channels
                           if channel in self._definitions}
            specs.append({"channels": channels, "definitions": definitions})
        draft = [channel for channel in self.channels if channel in set(draft or [])
                 and channel not in self._definitions]
        if draft:
            specs.append({"channels": draft, "definitions": {}})
        if specs:
            self.editor.specialized.set_groups(specs)
        else:
            self.editor.specialized.reset()
        self.editor.tabs.setCurrentIndex(3)
        self.session = self.editor.specialized.session

    def _open_task_editor(self, channels):
        channels = [channel for channel in self.channels if channel in set(channels)]
        if not channels:
            return
        self.active_channel = channels[0]
        self._prepare_editor(draft=channels)
        self._open_editor()

    def _group_channels(self, channel):
        definition = self._definitions.get(channel)
        if not isinstance(definition, dict):
            return []
        group = (definition.get("task") or {}).get("group")
        if not group:
            return [channel]
        found = [cid for cid, item in self._definitions.items()
                 if (item.get("task") or {}).get("group") == group]
        return sorted(found, key=lambda cid: (self.channels.index(cid) if cid in self.channels else 99))

    def _task(self, source):
        key = str(source or "")
        if key not in self._task_cache:
            try:
                self._task_cache[key] = TaskDefinition(key)
            except (ValueError, TypeError, SyntaxError):
                self._task_cache[key] = None
        return self._task_cache[key]

    def _refresh_compact(self):
        empty = self._empty_channels()
        self.selected_channels &= set(empty)

        while self.header_channel_layout.count():
            item = self.header_channel_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.channel_buttons = {}
        for channel in empty:
            color = self._colors.get(channel, CHANNEL_COLORS[0])
            button = QtWidgets.QToolButton()
            button.setText(str(channel))
            button.setCheckable(True)
            button.setChecked(channel in self.selected_channels)
            button.setMinimumWidth(26)
            button.setStyleSheet(
                f"QToolButton {{ border:1px solid {color}; border-radius:3px; color:{color};"
                f" padding:0 4px; }}"
                f"QToolButton:checked {{ background:{color}; color:white; }}")
            button.clicked.connect(
                lambda _checked=False, cid=channel: self._channel_clicked(
                    cid, QtWidgets.QApplication.keyboardModifiers()))
            self.header_channel_layout.addWidget(button)
            self.channel_buttons[channel] = button
        if not empty:
            label = QtWidgets.QLabel("任务已分配")
            label.setStyleSheet("color:#8b93a1;")
            self.header_channel_layout.addWidget(label)

        while self.groups_layout.count():
            item = self.groups_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.group_cards = []
        groups = self._groups()
        self.fields = {}
        for group, channels in groups:
            definition = self._definitions.get(channels[0]) or {}
            task = self._task((definition.get("task") or {}).get("source"))
            if task is None:
                continue
            card = _GroupCard(channels, task, self._definitions, self._colors, self)
            card.clicked.connect(lambda members=tuple(channels): self._edit_group(list(members)))
            self.groups_layout.addWidget(card)
            self.group_cards.append(card)
        if not groups:
            placeholder = QtWidgets.QLabel("点击上方空通道选择任务")
            placeholder.setStyleSheet("color:#8b93a1; padding:4px;")
            self.groups_layout.addWidget(placeholder)
        if groups and self.group_cards:
            first = groups[0][1]
            self.active_channel = first[0]
            self.fields = dict(self.group_cards[0].fields.get(self.active_channel) or {})
            for widget in self.fields.values():
                if isinstance(widget, QtWidgets.QLineEdit):
                    widget.textEdited.connect(lambda *_: self.draftChanged.emit(self.device_id()))
        elif empty:
            self.active_channel = next(iter(self.selected_channels), empty[0])

    def _edit_group(self, group):
        channel = group[0]
        definition = self._definitions.get(channel)
        if not isinstance(definition, dict):
            return
        self.active_channel = channel
        self._prepare_editor()
        self._open_editor()

    def _load_active_editor(self):
        definition = self._definitions.get(self.active_channel)
        if isinstance(definition, dict):
            try:
                self.editor.set_definition(definition)
            except (ValueError, KeyError, TypeError):
                pass

    def _active_task(self):
        definition = self._definitions.get(self._channel())
        if not isinstance(definition, dict):
            return None
        return self._task((definition.get("task") or {}).get("source"))

    def _open_editor(self):
        if self._dialog is not None:
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"{device_label(self.device)} · 波形编辑器")
        dialog.resize(760, 560)
        box = QtWidgets.QVBoxLayout(dialog)
        box.addWidget(self.editor)
        self.editor.show()
        self._dialog = dialog
        dialog.finished.connect(self._close_editor)
        dialog.exec_()

    def _close_editor(self):
        self.editor.setParent(self)
        self.editor.hide()
        self._dialog = None
        self._apply_mode()
        self._refresh()

    def mark_selected(self, paths):
        self._selected_paths = set(paths)
        self._apply_marks()

    def _apply_marks(self):
        prefix = f"{self.device_id()}/waveform["
        for key, field in self.fields.items():
            set_glow(field, any(path.startswith(prefix) and path.endswith("]." + key)
                                for path in self._selected_paths))

    def pick_fields(self):
        """Task parameters are sweepable only while the compact form shows them."""
        if self.mode != "compact":
            return {}
        return dict(self.fields)

    def pick_slot(self, key):
        task = self._active_task()
        fields = {item["key"]: item for item in (task.meta["parameters"] if task else [])}
        field = fields.get(key, {})
        channel = self._channel()
        definition = self._definitions.get(channel) or {}
        values = definition.get("parameters") or {}
        uid = self.device_id()
        return Slot(uid, f"{uid}/waveform[{channel}].{key}", "waveform.task_param",
                    {"channel": channel, "parameter": key},
                    value=values.get(key, field.get("default")),
                    unit=field.get("unit", ""),
                    label=f"{device_label(self.device)} · {field.get('label', key)}",
                    type=field.get("type", "number")).as_dict()

    def eventFilter(self, obj, event):
        if self._picking and event.type() == QtCore.QEvent.MouseButtonPress:
            key = next((name for name, field in self.pick_fields().items() if field is obj), "")
            if key:
                self.slotPicked.emit(self.pick_slot(key))
            return True
        return super().eventFilter(obj, event)

    def status_keys(self):
        if self._active_task() is None or not self.fields:
            return ()
        channel = self._channel()
        return tuple(f"{channel}~{key}" for key in self.fields)

    def set_status(self, uid, key, state, text):
        if uid != self.device_id():
            return
        if "~" not in key:
            if key in self._channels:
                for name in self.fields:
                    self.set_status(uid, f"{key}~{name}", state, text)
            return
        channel, name = key.split("~", 1)
        field = self.fields.get(name)
        if field is None:
            return
        self._statuses[name] = (state, text)
        field.setStyleSheet(field_style(state))
        field.setToolTip(text or name)

    def load(self, config):
        parameters = (config or {}).get("parameters") or {}
        view = ((parameters.get("view") or {}).get("target")) or "compact"
        waveforms = {}
        for cid, entry in parameters.items():
            target = entry.get("target") if isinstance(entry, dict) else None
            if isinstance(target, dict) and "definition" in target:
                waveforms[cid] = {"definition": target["definition"],
                                  "unit": target.get("unit", self._units.get(cid, "V"))}
        if waveforms:
            self.set_adopted(waveforms)
        self.set_view(view)
        self._refresh_compact()

    def _channel(self):
        return self.active_channel or (self.channels[0] if self.channels else "")

    def _definition(self, cid):
        return self._definitions.get(cid)

    @staticmethod
    def _clean(definition):
        if not isinstance(definition, dict):
            return definition
        return {key: value for key, value in deepcopy(definition).items() if key != "resolved"}

    def snapshot_fragment(self, config):
        parameters = {"view": {"target": self.mode}}
        for cid in (self._definitions or {self._channel(): None}):
            definition = self._definition(cid)
            if definition is None:
                continue
            parameters[cid] = {"target": {"definition": self._clean(definition),
                                          "unit": self._units.get(cid, "V")}}
        return {"parameters": parameters}

    def _field_value(self, name):
        widget = self.fields.get(name)
        if widget is None:
            return None
        task = self._active_task()
        field = next((item for item in (task.meta["parameters"] if task else [])
                      if item["key"] == name), {})
        kind = field.get("type", "number")
        if kind == "boolean":
            return widget.isChecked()
        if kind == "enum":
            return widget.currentText()
        text = widget.text().strip()
        if kind == "integer":
            return int(text)
        if kind == "number":
            return float(text)
        return text

    def _committed_entry(self, parameters, cid):
        entry = parameters.get(cid)
        if entry is None and cid == (self.channels[0] if self.channels else "") and "Y" in parameters:
            entry = parameters.get("Y")
        return entry or {}

    def dirty_keys(self, config):
        parameters = (config or {}).get("parameters") or {}
        keys = []
        if ((parameters.get("view") or {}).get("target") or "compact") != self.mode:
            keys.append("view")
        for cid, current in self._definitions.items():
            entry = self._committed_entry(parameters, cid)
            committed = (entry.get("target") or {}).get("definition")
            if self._clean(current) == self._clean(committed):
                continue
            keys.append(cid)
            old_params = (committed or {}).get("parameters") or {}
            new_params = (self._clean(current) or {}).get("parameters") or {}
            for name in set(old_params) | set(new_params):
                if old_params.get(name) != new_params.get(name):
                    keys.append(f"{cid}~{name}")
        cid = self._channel()
        old_entry = self._committed_entry(parameters, cid)
        old_params = ((old_entry.get("target") or {}).get("definition") or {}).get("parameters") or {}
        for name in self.fields:
            try:
                value = self._field_value(name)
            except (TypeError, ValueError):
                keys.append(f"{cid}~{name}")
                continue
            if old_params.get(name) != value:
                keys.append(f"{cid}~{name}")
        return tuple(dict.fromkeys(keys))

    def set_adopted(self, waveforms):
        if not waveforms:
            return
        try:
            definitions = {}
            for cid, value in waveforms.items():
                definition = value.get("definition", value) if isinstance(value, dict) else value
                if isinstance(definition, dict):
                    definitions[cid] = definition
            if not definitions:
                return
            for channel in list(definitions):
                if channel in self.channels:
                    continue
                target = None
                if channel == "Y" and self.channels:
                    target = self.channels[0]
                elif channel in self.channels:
                    target = channel
                if target is not None:
                    definitions[target] = definitions.pop(channel)
            self._definitions = definitions
            if self.active_channel not in definitions:
                self.active_channel = next(iter(definitions))
            self._load_active_editor()
        except (ValueError, KeyError, TypeError):
            pass
        self._refresh()

    def _task_deleted(self, channels):
        removed = False
        for channel in channels:
            if self._definitions.pop(channel, None) is not None:
                removed = True
        if not removed:
            return
        self.selected_channels -= set(channels)
        if self.active_channel in channels:
            self.active_channel = next(iter(self._definitions), self.channels[0] if self.channels else "")
        self.session = self.editor.specialized.session
        self._refresh_compact()
        self.commitRequested.emit(self.device_id())

    def _waveform_edited(self, _definition):
        return

    def _adoption_channels(self):
        selected = [channel for channel in self.channels if channel in self.selected_channels]
        if selected:
            return selected
        group = self._group_channels(self.active_channel)
        return group or ([self.active_channel] if self.active_channel else [])

    def _adopted(self, payload):
        definitions = payload.get("definitions") or {}
        if definitions:
            groups = [channels for _group, channels in self._groups()]
            draft = [channel for channel in self.channels if channel in self.selected_channels
                     and channel not in self._definitions]
            if draft:
                groups.append(draft)
            slices = {}
            for channels in groups:
                if not all(channel in definitions for channel in channels):
                    continue
                first = definitions[channels[0]]
                task = self._task((first.get("task") or {}).get("source"))
                if task is None or len(task.channels) != len(channels):
                    QtWidgets.QMessageBox.critical(
                        self, "任务通道不匹配",
                        f"任务声明 {len(task.channels)} 通道，任务块有 {len(channels)} 通道。")
                    return
                existing = (self._definitions.get(channels[0]) or {}).get("task", {}).get("group")
                group = existing or task.group_id(channels)
                for channel in channels:
                    slices[channel] = task.slice(
                        channel, definitions[channel].get("parameters"), group)
            if slices:
                self._definitions.update(slices)
                self.selected_channels = set()
                self.active_channel = next(iter(slices))
                self._refresh_compact()
                self.draftChanged.emit(self.device_id())
                self.commitRequested.emit(self.device_id())
            return
        definition = payload.get("definition")
        if not isinstance(definition, dict):
            return
        channels = self._adoption_channels()
        channels = [channel for channel in self.channels if channel in set(channels)]
        task = self._task((definition.get("task") or {}).get("source"))
        if task is None:
            return
        if len(task.channels) != len(channels):
            QtWidgets.QMessageBox.critical(
                self, "任务通道不匹配",
                f"该任务声明 {len(task.channels)} 通道，当前选中 {len(channels)} 通道。")
            return
        group = task.group_id(channels)
        parameters = definition.get("parameters") or task.defaults()
        slices = {channel: task.slice(channel, parameters, group) for channel in channels}
        self._definitions.update(slices)
        self.selected_channels = set()
        self.active_channel = channels[0]
        self._refresh_compact()
        self.draftChanged.emit(self.device_id())
        self.commitRequested.emit(self.device_id())

    def shutdown(self):
        if getattr(self, "_closed", False):
            return
        self._closed = True
        if self._dialog is not None:
            self._dialog.reject()
        self.editor.shutdown()


def build(device, ports, parent, values, kind):
    block = WaveformBlock(device, ports, parent, kind)
    block.setToolTip(device_label(device))
    return block
