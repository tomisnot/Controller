"""Waveform device block: the minimal page, the task dialog and the workbench.

The block is the only waveform front end; AWG and VSG share it and the driver
profile decides the output kind and channel set. In the minimal view the block
shows the tuned task frames; the full view is the four-page waveform editor
with its tab bar visible.
"""
from __future__ import annotations

from copy import deepcopy
import importlib

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import ComplexBlock, device_id, device_label, set_glow
from ctrl.device_manager.model import validate_driver_path
from ctrl.param_state import field_style
from ctrl.pick import Slot

from .fields import read_field
from .minimal import CHANNEL_COLORS, MinimalPage, TaskFrame
from .task_dialog import TaskDialog
from .task_session import TaskSession
from .tasks import TaskDefinition
from .workbench import WaveformWorkbench

CHANNELS = {"AWG": ("Y",), "VSG": ("I", "Q")}


def load_waveform_profile(device):
    """Read the driver's output capability; legacy fallback only for old data."""
    path = device.get("driver") if isinstance(device, dict) else getattr(device, "driver", "")
    if path:
        try:
            relative = validate_driver_path(path).replace("\\", "/")
            module = importlib.import_module(relative[:-3].replace("/", "."))
            profile = getattr(module, "WAVEFORM_PROFILE", None) or {}
            channels = tuple(str(item) for item in profile.get("channels") or ())
            if channels:
                return {"kind": str(profile.get("kind") or "AWG"), "channels": channels}
        except Exception:
            pass
    return {"kind": "AWG", "channels": tuple(CHANNELS["AWG"])}


class WaveformBlock(ComplexBlock):
    """Minimal/full presentation of one waveform device."""

    waveformModeChanged = QtCore.pyqtSignal(str, str)

    def __init__(self, device, ports=None, parent=None):
        super().__init__(device, None, parent, placeholder=False)
        self.profile = load_waveform_profile(device)
        self.kind = self.profile["kind"]
        self.channels = tuple(self.profile["channels"])
        self.active_channel = self.channels[0] if self.channels else ""
        self.selected_channels = {self.active_channel} if self.active_channel else set()
        self.mode = "compact"
        self.fields = {}
        self._field_info = {}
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
        self.sessions = {}
        self._workbench = None
        self._dialog = None
        self._closed = False
        self._switching = False
        self._syncing = False
        self._loaded = False
        self._expanded_for = None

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

        self.minimal = MinimalPage(self, self)
        self.minimal.taskRequested.connect(self._open_task_dialog)
        self.layout().addWidget(self.minimal)

        self._apply_mode()
        self._refresh()

    @property
    def editor(self):
        if self._workbench is None:
            self._workbench = WaveformWorkbench(self.kind, self)
            self._workbench.hide()
            self._workbench.tabs.currentChanged.connect(self._tab_changed)
        return self._workbench

    @property
    def default_size(self):
        return (4, 4) if self.mode == "full" else (2, 2)

    def header_action(self):
        """Channel tabs and the full switch share the device-name row."""
        return self.header_controls

    # -- mode -------------------------------------------------------------- #
    def _apply_mode(self):
        full = self.mode == "full"
        self.header_channels.setVisible(not full)
        if full:
            self._show_full()
        else:
            self._show_compact()

    def _show_compact(self):
        workbench = self._workbench
        if workbench is not None:
            index = workbench.tabs.indexOf(self.minimal)
            if index >= 0:
                workbench.tabs.removeTab(index)
            if self.layout().indexOf(workbench) >= 0:
                self.layout().removeWidget(workbench)
            workbench.hide()
            workbench.setParent(self)
        if self.minimal.parent() is not self:
            self.minimal.setParent(None)
            self.minimal.setParent(self)
        if self.layout().indexOf(self.minimal) < 0:
            self.layout().addWidget(self.minimal, 1)
        self.minimal.show()

    def _show_full(self):
        workbench = self.editor
        self._expand_active()
        if self.layout().indexOf(self.minimal) >= 0:
            self.layout().removeWidget(self.minimal)
        self.minimal.setParent(None)
        if workbench.tabs.indexOf(self.minimal) < 0:
            workbench.tabs.addTab(self.minimal, "04 极简")
        if self.layout().indexOf(workbench) < 0:
            self.layout().addWidget(workbench, 1)
        workbench.show()
        self._select_tab(workbench.tabs.indexOf(self.minimal))

    def _select_tab(self, index):
        self._switching = True
        try:
            self.editor.tabs.setCurrentIndex(index)
        finally:
            self._switching = False

    def _tab_changed(self, index):
        """Picking the minimal page in the full view folds the block back."""
        if self._switching or self.mode != "full":
            return
        if index != self.editor.tabs.indexOf(self.minimal):
            return
        self.mode = "compact"
        self._apply_mode()
        self._refresh()
        self.waveformModeChanged.emit(device_id(self.device), self.mode)
        self.commitRequested.emit(self.device_id())

    def set_view(self, mode):
        """Restore the component variant without emitting an edit."""
        if mode not in ("compact", "full"):
            mode = "compact"
        if mode == self.mode:
            return
        self.mode = mode
        self._apply_mode()
        self._refresh()

    def _full_clicked(self):
        if self.mode == "full":
            return
        self.mode = "full"
        self._apply_mode()
        self._refresh()
        self.waveformModeChanged.emit(device_id(self.device), self.mode)
        self.commitRequested.emit(self.device_id())

    def _expand_active(self):
        channel = self._channel()
        session = self.sessions.get(channel)
        if session is None or session.task is None:
            return
        key = (channel, session.revision)
        if self._expanded_for == key:
            return
        stored = (self._definitions.get(channel) or {}).get("resolved")
        parameters = (self._definitions.get(channel) or {}).get("parameters") or {}
        if not (isinstance(stored, dict) and stored.get("schema_version") == 2):
            if session.parameters != parameters:
                return
        try:
            definition = (deepcopy(stored) if isinstance(stored, dict) and stored.get("schema_version") == 2
                          else session.expanded_definition())
        except (ValueError, TypeError):
            return
        self._expanded_for = key
        try:
            self.editor.set_definition(definition)
        except (ValueError, KeyError, TypeError):
            self._expanded_for = None

    # -- compact page ------------------------------------------------------ #
    def _refresh(self):
        if self._syncing:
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
            self.selected_channels = set(self.selected_channels)
            self._refresh_compact()
            self._open_task_dialog(list(self.selected_channels))
            return
        self.selected_channels = {channel}
        self.active_channel = channel
        self._refresh_compact()
        self._open_task_dialog([channel])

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

        self.minimal.refresh()
        self.group_cards = self.minimal.cards
        self.fields = {}
        self._field_info = {}
        for card in self.group_cards:
            channel = str(card.channels[0]) if card.channels else ""
            declared = {item["key"]: item for item in (card.task.meta.get("parameters") or [])}
            for name, widget in card.fields.items():
                key = f"{channel}~{name}"
                self.fields[key] = widget
                if name in declared:
                    self._field_info[key] = (channel, declared[name], card.task)
        groups = self._groups()
        if groups:
            self.active_channel = groups[0][1][0]
        elif empty:
            self.active_channel = next(iter(self.selected_channels), empty[0])

    def _group_parameters(self, channels):
        """The task's one parameter set, taken from the first channel that owns it."""
        for channel in channels:
            definition = self._definitions.get(channel)
            if isinstance(definition, dict):
                return dict(definition.get("parameters") or {})
        return {}

    def _task_edited(self, commit=True):
        """Edit the task's parameter set; every channel output follows the same set."""
        card = self.sender()
        if not isinstance(card, TaskFrame):
            card = self.group_cards[0] if self.group_cards else None
        if card is None or card.task is None:
            return
        channels = [channel for channel in card.channels if channel in self._definitions]
        if not channels:
            return
        task = card.task
        definition = self._definitions[channels[0]]
        parameters = task.defaults()
        parameters.update(definition.get("parameters") or {})
        try:
            for field in task.meta["parameters"]:
                widget = card.fields.get(field["key"])
                if widget is not None:
                    parameters[field["key"]] = read_field(field, widget)
            parameters = task.validate_parameters(parameters)
        except (TypeError, ValueError) as exc:
            message = str(exc)
            for field in task.meta["parameters"]:
                self.validationChanged.emit(self.device_id(), f"{channels[0]}~{field['key']}", message)
            return
        for field in task.meta["parameters"]:
            self.validationChanged.emit(self.device_id(), f"{channels[0]}~{field['key']}", "")
        changed = False
        for channel in channels:
            current = self._definitions.get(channel)
            if not isinstance(current, dict):
                continue
            if (current.get("parameters") or {}) == parameters:
                continue
            updated = deepcopy(current)
            updated["parameters"] = parameters
            updated.pop("resolved", None)
            self._definitions[channel] = updated
            changed = True
        if changed:
            self.active_channel = channels[0]
            self.draftChanged.emit(self.device_id())
        if commit:
            self._syncing = True
            try:
                for channel in channels:
                    session = self.sessions.get(channel)
                    if session is not None and session.task is not None:
                        try:
                            session.set_parameters(parameters)
                        except (ValueError, TypeError):
                            pass
            finally:
                self._syncing = False
            self.commitRequested.emit(self.device_id())

    def _open_task_dialog(self, channels):
        channels = [channel for channel in self.channels if channel in set(channels)]
        if not channels:
            return
        self._sync_sessions()
        sessions = {channel: self.session_for(channel) for channel in channels}
        dialog = TaskDialog(self.kind, channels, sessions, self._colors, self, host=self)
        dialog.adopted.connect(self._adopted_definitions)
        dialog.deleted.connect(self._delete_channels)
        self._dialog = dialog
        try:
            dialog.exec_()
        finally:
            dialog.shutdown()
            dialog.deleteLater()
            self._dialog = None
            self._prune_sessions()
            self._refresh()

    # -- sessions ---------------------------------------------------------- #
    def channels_for_task(self, count, current):
        """Channels a task with ``count`` outputs should occupy on this device."""
        current = [channel for channel in self.channels if channel in set(current)]
        if count <= len(current):
            return current[:count]
        chosen = list(current)
        used = set(self._definitions) | set(chosen)
        order = list(self.channels)
        if current:
            start = order.index(current[-1]) + 1
            order = order[start:] + order[:start]
        for channel in order:
            if len(chosen) >= count:
                break
            if channel in used:
                continue
            chosen.append(channel)
        return chosen if len(chosen) == count else None

    def session_for(self, channel):
        session = self.sessions.get(channel)
        if session is None:
            session = TaskSession(self.kind, self, channel=channel)
            session.changed.connect(self._refresh)
            self.sessions[channel] = session
        return session

    @property
    def session(self):
        channel = self._channel()
        if not channel:
            channel = "Y"
        return self.session_for(channel)

    def _sync_sessions(self):
        self._syncing = True
        try:
            for _group, channels in self._groups():
                parameters = self._group_parameters(channels)
                for channel in channels:
                    definition = self._definitions.get(channel) or {}
                    source = (definition.get("task") or {}).get("source")
                    session = self.session_for(channel)
                    try:
                        if session.task is None or session.task.source != source:
                            session.set_source(source, parameters)
                        elif session.parameters != parameters:
                            session.set_parameters(parameters)
                    except (ValueError, TypeError):
                        continue
        finally:
            self._syncing = False

    def _prune_sessions(self):
        keep = set(self._definitions)
        for channel in list(self.sessions):
            if channel in keep:
                continue
            session = self.sessions.pop(channel)
            try:
                session.changed.disconnect(self._refresh)
            except TypeError:
                pass
            session.shutdown()
            session.deleteLater()

    # -- adoption ---------------------------------------------------------- #
    def assign_task(self, channels, source, parameters=None):
        """Scripted entry: load a task source into the given channels."""
        for channel in channels:
            session = self.session_for(channel)
            session.set_source(source, parameters)
        if channels:
            self.active_channel = channels[0]
        self._refresh()

    def generate_task(self, channels=None):
        for channel in channels or list(self.sessions):
            session = self.sessions.get(channel)
            if session is not None and session.task is not None:
                session.generate()

    def adopt_task(self, channels=None):
        definitions = {}
        for channel in channels or list(self.sessions):
            session = self.sessions.get(channel)
            if session is None or session.task is None:
                continue
            try:
                definitions[channel] = session.definition()
            except (ValueError, TypeError):
                continue
        self._adopted_definitions(definitions)

    def _adopted_definitions(self, definitions):
        definitions = {channel: definition for channel, definition in (definitions or {}).items()
                       if channel in self.channels and isinstance(definition, dict)}
        if not definitions:
            return
        source = ((next(iter(definitions.values())).get("task") or {}).get("source"))
        task = self._task(source)
        if task is None:
            return
        channels = [channel for channel in self.channels if channel in definitions]
        existing = ((self._definitions.get(channels[0]) or {}).get("task") or {}).get("group")
        group = existing or task.group_id(channels)
        parameters = (definitions[channels[0]] or {}).get("parameters")
        slices = {}
        for channel in channels:
            try:
                slices[channel] = task.slice(channel, parameters, group)
            except (ValueError, TypeError):
                continue
        if not slices:
            return
        self._definitions.update(slices)
        self.selected_channels = set()
        self.active_channel = channels[0]
        self._sync_sessions()
        self._refresh_compact()
        self.draftChanged.emit(self.device_id())
        self.commitRequested.emit(self.device_id())

    def _delete_channels(self, channels):
        removed = [channel for channel in channels
                   if self._definitions.pop(channel, None) is not None]
        if not removed:
            return
        self.selected_channels -= set(removed)
        if self.active_channel in removed:
            self.active_channel = next(iter(self._definitions),
                                       self.channels[0] if self.channels else "")
        self._prune_sessions()
        self._refresh_compact()
        self.commitRequested.emit(self.device_id())

    # -- picking ----------------------------------------------------------- #
    def mark_selected(self, paths):
        self._selected_paths = set(paths)
        self._apply_marks()

    def _path(self, channel, name):
        return f"{self.device_id()}/waveform[{channel}].{name}"

    def _apply_marks(self):
        for key, (channel, field, _task) in self._field_info.items():
            set_glow(self.fields[key], self._path(channel, field["key"]) in self._selected_paths)

    def pick_fields(self):
        """Task parameters are sweepable only while the minimal form shows them."""
        if self.mode != "compact":
            return {}
        return dict(self.fields)

    def pick_slot(self, key):
        info = self._field_info.get(key)
        if info is None:
            raise ValueError(f"未知参数：{key}")
        channel, field, _task = info
        values = (self._definitions.get(channel) or {}).get("parameters") or {}
        uid = self.device_id()
        return Slot(uid, self._path(channel, field["key"]), "waveform.task_param",
                    {"channel": channel, "parameter": field["key"]},
                    value=values.get(field["key"], field.get("default")),
                    unit=field.get("unit", ""),
                    label=f"{device_label(self.device)} · {field.get('label', field['key'])}",
                    type=field.get("type", "number")).as_dict()

    def eventFilter(self, obj, event):
        if self._picking and event.type() == QtCore.QEvent.MouseButtonPress:
            key = next((name for name, field in self.pick_fields().items() if field is obj), "")
            if key:
                self.slotPicked.emit(self.pick_slot(key))
            return True
        return super().eventFilter(obj, event)

    def status_keys(self):
        return tuple(self.fields)

    def set_status(self, uid, key, state, text):
        field = self.fields.get(key)
        if field is None or uid != self.device_id():
            return
        self._statuses[key] = (state, text)
        field.setStyleSheet(field_style(state))
        field.setToolTip(text or key)

    # -- snapshot ---------------------------------------------------------- #
    def load(self, config):
        parameters = (config or {}).get("parameters") or {}
        view = ((parameters.get("view") or {}).get("target")) or "compact"
        waveforms = {}
        for cid, entry in parameters.items():
            target = entry.get("target") if isinstance(entry, dict) else None
            if isinstance(target, dict) and "definition" in target:
                waveforms[cid] = {"definition": target["definition"],
                                  "unit": target.get("unit", self._units.get(cid, "V"))}
        incoming = {}
        for cid, value in waveforms.items():
            definition = value.get("definition", value) if isinstance(value, dict) else value
            if isinstance(definition, dict):
                incoming[cid] = definition
        current = {cid: self._clean(item) for cid, item in self._definitions.items()}
        changed = {cid: self._clean(item) for cid, item in incoming.items()} != current
        if waveforms and changed:
            self.set_adopted(waveforms)
        self._loaded = True
        self._sync_sessions()
        view_changed = view != self.mode
        if view_changed:
            self.set_view(view)
        if changed or view_changed:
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

    def removed_parameters(self, config):
        """Snapshot parameter keys this block no longer owns: deleted channels and legacy Y."""
        if not self._loaded:
            return ()
        parameters = (config or {}).get("parameters") or {}
        return tuple(key for key in parameters
                     if key != "view" and key not in self._definitions)

    def _field_value(self, key):
        info = self._field_info.get(key)
        widget = self.fields.get(key)
        if info is None or widget is None:
            return None
        return read_field(info[1], widget)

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
        for key, (channel, field, _task) in self._field_info.items():
            try:
                value = self._field_value(key)
            except (TypeError, ValueError):
                keys.append(key)
                continue
            entry = self._committed_entry(parameters, channel)
            committed = ((entry.get("target") or {}).get("definition") or {}).get("parameters") or {}
            if committed.get(field["key"]) != value:
                keys.append(key)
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
                if target is not None:
                    definitions[target] = definitions.pop(channel)
            self._definitions = definitions
            if self.active_channel not in definitions:
                self.active_channel = next(iter(definitions))
        except (ValueError, KeyError, TypeError):
            pass
        self._refresh()

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        if self._dialog is not None:
            self._dialog.reject()
            self._dialog = None
        for session in list(self.sessions.values()):
            try:
                session.changed.disconnect(self._refresh)
            except TypeError:
                pass
            session.shutdown()
        self.sessions = {}
        if self._workbench is not None:
            self._workbench.shutdown()


def build_block(device, ports=None, parent=None, values=None):
    block = WaveformBlock(device, ports, parent)
    block.setToolTip(device_label(device))
    return block
