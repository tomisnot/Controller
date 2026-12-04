"""Dense three-view workbench sharing one recipe and the existing worker bridge."""
from copy import deepcopy
import json

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets as W
import pyqtgraph as pg

from .widget import WaveformEditor as WorkerEditor, label
from .model import validate_definition, script_from_definition
from .recipe import ENVELOPES, TEMPLATES, PARAMETERS, preset, block, group, resolve, evaluate
from .engine import parameter_values
from .calibration_dialog import CalibrationDialog


STYLE = """
QWidget#WaveformEditor { background: #edf1f5; color: #26394c; }
QLabel { color: #405368; }
QLabel#hint { color: #6b7c8e; font-size: 11px; }
QLabel#sectionTitle { color: #17364b; font-weight: 600; }
QLabel#metric { color: #14786e; font-size: 11px; }
QLineEdit, QComboBox, QPlainTextEdit, QTableWidget {
 background: white; color: #233b50; border: 1px solid #ccd6df;
 border-radius: 2px; padding: 0px 2px; selection-background-color: #c4e9e2;
}
QLineEdit, QComboBox { min-height: 18px; max-height: 22px; }
QLineEdit:focus, QPlainTextEdit:focus { border-color: #188c7d; }
QPushButton { background: #fff; color: #344b60; border: 1px solid #cad5df;
 border-radius: 2px; padding: 0px 5px; min-height: 19px; max-height: 22px; }
QPushButton:hover { background: #e0f1ed; border-color: #55a99b; }
QPushButton:checked { background: #d8eee8; color: #126d61; }
QPushButton:disabled { color: #9ca9b4; background: #eef1f4; }
QPushButton#primary { color: white; background: #168575; border-color: #168575; }
QPushButton#primary:disabled { background: #9cbfb8; border-color: #9cbfb8; }
QTabWidget::pane { border: 1px solid #d1dbe4; background: #fff; }
QTabBar::tab { background: #e2e8ee; padding: 2px 10px; color: #52667a; }
QTabBar::tab:selected { background: white; color: #117868; border-top: 2px solid #168575; }
QHeaderView::section { background: #e9eff4; border: 0; padding: 1px; color: #536b80; }
QTableWidget { gridline-color: #e5ebf0; }
QTableWidget::item:selected { color: #145e54; background: #d9eee8; }
QPlainTextEdit#code { background: #1b2c3d; color: #d6e9e4; }
QScrollArea { border: 0; background: white; }
QFrame#card { background: white; border: 1px solid #d1dbe4; }
QSplitter::handle { background: #d2dce5; }
QToolTip { background: white; color: #26394c; border: 1px solid #cad5df; }
"""


class WaveformWorkbench(WorkerEditor):
    COLUMNS = [("name", "信号块", 90), ("start", "起点 · s", 110),
               ("duration", "时长 · s", 100), ("amplitude", "强度", 105),
               ("frequency", "频率 · Hz", 110), ("phase", "相位 · °", 70),
               ("repeat", "重复", 65)]

    def __init__(self, profile=None, parent=None, *, task_bindings=None, device_id=None, task_slot="default"):
        self._special_options = dict(bindings=task_bindings, device_id=device_id, slot=task_slot)
        self._history = []
        self._future = []
        self._inspector_row = 0
        self._scope = ()
        self._initializing = True
        super().__init__(profile, parent)
        self.setStyleSheet(STYLE)
        for layout in self.findChildren(W.QLayout):
            layout.setSpacing(min(2, max(0, layout.spacing())))
        self._initializing = False

    def _button(self, text, callback, layout):
        button = W.QPushButton(text)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def _field(self, callback=None):
        field = W.QLineEdit()
        field.editingFinished.connect(callback or self._edited)
        return field

    def _build(self):
        root = W.QVBoxLayout(self)
        root.setContentsMargins(3, 3, 3, 3)
        root.setSpacing(2)
        header = W.QHBoxLayout()
        header.setSpacing(3)
        header.addWidget(label("波形工作台", "sectionTitle"))
        self.name_edit = self._field()
        self.name_edit.setMaximumWidth(190)
        header.addWidget(self.name_edit)
        header.addWidget(label(self.profile.kind, "hint"))
        header.addStretch()
        self.undo_button = self._button("撤销", self.undo, header)
        self.redo_button = self._button("重做", self.redo, header)
        self._button("打开", self._open, header)
        self._button("保存", self._save, header)
        self.export_button = self._button("导出", self._export, header)
        self._button("总线校准", lambda: self._calibration("root"), header)
        settings_button = self._button("输出设置", lambda: self.settings.setVisible(not self.settings.isVisible()), header)
        settings_button.setToolTip("采样率、尾部空闲、RF 载波和功率")
        self.general_header = W.QWidget()
        self.general_header.setLayout(header)
        root.addWidget(self.general_header)

        self.settings = W.QWidget()
        settings = W.QHBoxLayout(self.settings)
        settings.setContentsMargins(0, 0, 0, 0)
        self.rate_edit = self._field()
        self.duration_edit = self._field()
        self.tail_edit = self._field()
        self.carrier_edit = self._field()
        self.power_edit = self._field()
        for title, field in (("MSa/s", self.rate_edit), ("总长 µs", self.duration_edit),
                             ("尾部 µs", self.tail_edit), ("载波 GHz", self.carrier_edit), ("dBm", self.power_edit)):
            field.setMaximumWidth(90)
            settings.addWidget(label(title, "hint"))
            settings.addWidget(field)
        settings.addStretch()
        root.addWidget(self.settings)
        self.settings.hide()

        self.tabs = W.QTabWidget()
        self.tabs.addTab(self._quick_page(), "01 快捷")
        self.tabs.addTab(self._composition_page(), "02 组合")
        self.tabs.addTab(self._custom_page(), "03 自定义")
        from .specialized import SpecializedWaveformEditor
        self.specialized = SpecializedWaveformEditor(self.profile, **self._special_options)
        self.specialized.definition_changed.connect(self._special_changed)
        self.specialized.waveform_ready.connect(self._special_ready)
        self.specialized.adopted.connect(self.adopted)
        self.specialized.generation_failed.connect(self.generation_failed)
        self.specialized.freeRequested.connect(self._expand_specialized)
        self.tabs.addTab(self.specialized, "04 专用")
        self.tabs.currentChanged.connect(self._view_changed)
        self.splitter = W.QSplitter(QtCore.Qt.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(3)
        self.splitter.addWidget(self.tabs)
        self.preview_panel = self._plot_panel()
        self.splitter.addWidget(self.preview_panel)
        self.splitter.setStretchFactor(1, 1)
        root.addWidget(self.splitter, 1)
        self._view_changed(0)

        footer = W.QHBoxLayout()
        self.auto = W.QCheckBox("自动预览")
        self.auto.setChecked(True)
        self.auto.toggled.connect(self._auto_changed)
        footer.addWidget(self.auto)
        self.preview_button = self._button("生成", self.generate_preview, footer)
        self.cancel_button = self._button("取消", self.cancel_generation, footer)
        self.cancel_button.setEnabled(False)
        self.status = label("", "hint")
        self.status.setTextFormat(QtCore.Qt.PlainText)
        self.status.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        footer.addWidget(self.status, 1)
        self.adopt_button = self._button("采用波形", self.adopt_current, footer)
        self.adopt_button.setObjectName("primary")
        self.general_footer = W.QWidget()
        self.general_footer.setLayout(footer)
        root.addWidget(self.general_footer)

    def _quick_page(self):
        page = W.QWidget()
        layout = W.QVBoxLayout(page)
        layout.setContentsMargins(3, 2, 3, 2)
        layout.setSpacing(2)
        row = W.QHBoxLayout()
        row.addWidget(label("配方"))
        self.template = W.QComboBox()
        for key, name in TEMPLATES.items():
            self.template.addItem(name, key)
        self.template.currentIndexChanged.connect(self._choose_template)
        row.addWidget(self.template)
        self.quick_shape = W.QComboBox()
        for key, name in ENVELOPES.items():
            self.quick_shape.addItem(name, key)
        self.quick_shape.currentIndexChanged.connect(self._quick_shape_changed)
        row.addWidget(label("公共包络", "hint"))
        row.addWidget(self.quick_shape)
        self.summary = label("", "hint")
        row.addWidget(self.summary, 1)
        self._button("参数关系", self._edit_parameters, row)
        layout.addLayout(row)
        controls = W.QHBoxLayout()
        controls.setSpacing(4)
        self.parameter_fields = {}
        for key, (title, unit, scale) in PARAMETERS.items():
            column = W.QVBoxLayout()
            column.setSpacing(0)
            title = title + (f" · {unit}" if unit else f" · {self.profile.unit}" if key == "amplitude" else "")
            column.addWidget(label(title, "hint"))
            field = self._field()
            field.setToolTip(f"共享参数 {key}，组合表可直接引用；内部采用 SI 单位")
            self.parameter_fields[key] = field
            column.addWidget(field)
            controls.addLayout(column)
        layout.addLayout(controls)
        return page

    def _composition_page(self):
        page = W.QWidget()
        layout = W.QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        navigation = W.QHBoxLayout()
        navigation.setSpacing(2)
        self._button("上层", self.leave_group, navigation)
        self._button("进入组", self.enter_group, navigation)
        self.breadcrumb = label("根配方", "hint")
        navigation.addWidget(self.breadcrumb, 1)
        self._button("属性", lambda: self.inspector_scroll.setVisible(not self.inspector_scroll.isVisible()), navigation)
        layout.addLayout(navigation)
        body = W.QHBoxLayout()
        self.table = W.QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels([column[1] for column in self.COLUMNS])
        self.table.verticalHeader().setMinimumSectionSize(20)
        self.table.verticalHeader().setDefaultSectionSize(21)
        self.table.verticalHeader().setDefaultAlignment(QtCore.Qt.AlignCenter)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.itemChanged.connect(self._edited)
        self.table.itemSelectionChanged.connect(self._select_row)
        body.addWidget(self.table, 1)
        self.inspector = W.QWidget()
        form = W.QFormLayout(self.inspector)
        form.setContentsMargins(2, 0, 2, 0)
        form.setSpacing(1)
        self.detail_fields = {}
        for key, title, choices in (
            ("shape", "包络", ENVELOPES),
            ("output", "输出", {"modulated": "调制波形", "direct": "直接电平"}),
            ("phase_reference", "相位", {"local": "每次重置", "global": "全局单音参考",
                                      "continuous": "连续累计（含空闲）", "hold": "空闲保持累计"}),
            ("arrangement", "组编排", {"parallel": "并行 / 叠加", "sequence": "顺序接续"}),
            ("reset_phase", "重复时", {False: "沿用相位参考", True: "新建相位参考"}),
        ):
            combo = W.QComboBox()
            for value, name in choices.items():
                combo.addItem(name, value)
            combo.currentIndexChanged.connect(self._detail_edited)
            self.detail_fields[key] = combo
            form.addRow(title, combo)
        for key, title in (("end_frequency", "终频 Hz"), ("period", "周期 s"),
                           ("frame", "相位参考名"), ("light_shift", "光移 Hz / A²"),
                           ("gap", "组间隔 s"), ("sigma", "σ / 时长"), ("edge", "边沿比例")):
            field = self._field(self._detail_edited)
            self.detail_fields[key] = field
            form.addRow(title, field)
        for title, callback in (("包络曲线 / 导入", lambda: self._edit_points("points")),
                                ("频偏曲线 Hz", lambda: self._edit_points("frequency_points")),
                                ("附加相位曲线 °", lambda: self._edit_points("phase_points")),
                                ("包络校准链", lambda: self._calibration("envelope")),
                                ("块 / 组输出校准", lambda: self._calibration("node"))):
            button = W.QPushButton(title)
            button.clicked.connect(callback)
            form.addRow(button)
        self.inspector_scroll = W.QScrollArea()
        self.inspector_scroll.setWidgetResizable(True)
        self.inspector_scroll.setWidget(self.inspector)
        self.inspector_scroll.setFixedWidth(206)
        body.addWidget(self.inspector_scroll)
        layout.addLayout(body, 1)
        buttons = W.QHBoxLayout()
        for title, callback in (("＋接续", self.add_segment), ("＋叠加", self.add_parallel),
                                ("成组", self.group_selected), ("复制", self.duplicate_segment),
                                ("删除", self.remove_segment)):
            self._button(title, callback, buttons)
        buttons.addWidget(label("支持参数表达式 · SI 单位 · 双击单元格编辑", "hint"), 1)
        layout.addLayout(buttons)
        return page

    def _custom_page(self):
        page = W.QWidget()
        layout = W.QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        row = W.QHBoxLayout()
        self.code = W.QPlainTextEdit()
        self.code.setObjectName("code")
        self.code.setFont(QtGui.QFont("Consolas", 9))
        self.code.setLineWrapMode(W.QPlainTextEdit.NoWrap)
        self.code.textChanged.connect(self._edited)
        row.addWidget(self.code, 3)
        self.parameters = W.QPlainTextEdit()
        self.parameters.setFont(QtGui.QFont("Consolas", 9))
        self.parameters.setMaximumWidth(230)
        self.parameters.setPlaceholderText("脚本参数 JSON")
        self.parameters.textChanged.connect(self._edited)
        row.addWidget(self.parameters, 1)
        layout.addLayout(row, 1)
        buttons = W.QHBoxLayout()
        self._button("配方 → 脚本", self.promote_to_script, buttons)
        self._button("启用脚本", self._enable_script, buttons)
        self._button("使用组合配方", self._enable_recipe, buttons)
        buttons.addWidget(label("t · fs · duration · params · np → samples；可信本地 Python", "hint"), 1)
        layout.addLayout(buttons)
        return page

    def _plot_panel(self):
        panel = W.QFrame()
        panel.setObjectName("card")
        layout = W.QVBoxLayout(panel)
        layout.setContentsMargins(2, 1, 2, 1)
        layout.setSpacing(0)
        header = W.QHBoxLayout()
        header.addWidget(label("OUTPUT", "sectionTitle"))
        self.preview_note = label("等待生成", "hint")
        header.addWidget(self.preview_note, 1)
        self.spectrum_toggle = W.QCheckBox("频谱")
        self.spectrum_toggle.toggled.connect(lambda checked: self.spectrum_plot.setVisible(checked))
        header.addWidget(self.spectrum_toggle)
        self._button("适应", self._reset_view, header)
        layout.addLayout(header)
        self.timeline = pg.PlotWidget(background="w")
        self.timeline.setFixedHeight(38)
        self.timeline.hideAxis("bottom")
        self.timeline.hideAxis("left")
        self.timeline.setMouseEnabled(x=False, y=False)
        self.timeline.setMenuEnabled(False)
        self.timeline.hideButtons()
        layout.addWidget(self.timeline)
        plots = W.QHBoxLayout()
        self.time_plot = pg.PlotWidget(background="w")
        self.spectrum_plot = pg.PlotWidget(background="w")
        for plot in (self.time_plot, self.spectrum_plot):
            plot.showGrid(x=True, y=True, alpha=.13)
            plot.setMenuEnabled(False)
            plot.hideButtons()
            plot.setMinimumHeight(100)
            for axis in ("left", "bottom"):
                plot.getAxis(axis).setTextPen("#6b7c8e")
                plot.getAxis(axis).setPen("#d6e0e7")
            plots.addWidget(plot, 1)
        self.time_plot.setLabel("bottom", "时间", units="s")
        self.time_plot.setLabel("left", self.profile.unit)
        self.time_plot.addLegend(offset=(5, 0), labelTextColor="#53657b")
        self.spectrum_plot.setLabel("bottom", "频率 / 频偏", units="Hz")
        self.spectrum_plot.setLabel("left", "相对幅度", units="dB")
        self.spectrum_plot.hide()
        layout.addLayout(plots, 1)
        self.metrics = label("", "metric")
        layout.addWidget(self.metrics)
        return panel

    def set_definition(self, definition):
        if definition.get("schema_version") == 3:
            self.specialized.set_definition(definition)
            self.tabs.setCurrentIndex(3)
            return
        if hasattr(self, "tabs") and self.tabs.currentIndex() == 3:
            self.tabs.setCurrentIndex(2 if definition.get("mode") == "script" else 1)
        if definition.get("schema_version") == 1:
            old = validate_definition(definition, self.profile)
            definition = preset(self.profile.kind)
            if not self._initializing:
                definition.update(mode="script", name=old["name"], sample_rate_hz=old["sample_rate_hz"],
                                  duration_s=old["duration_s"], carrier_hz=old["carrier_hz"],
                                  power_dbm=old["power_dbm"], script=script_from_definition(old),
                                  script_params=old["script_params"])
        definition = validate_definition(definition, self.profile)
        changed = definition != self._definition or bool(self._draft_error)
        self._loading = True
        try:
            self._definition = deepcopy(definition)
            self.name_edit.setText(definition["name"])
            for field, key, scale in ((self.rate_edit, "sample_rate_hz", 1e6),
                                       (self.duration_edit, "duration_s", 1e-6),
                                       (self.tail_edit, "tail_s", 1e-6),
                                       (self.carrier_edit, "carrier_hz", 1e9),
                                       (self.power_edit, "power_dbm", 1)):
                field.setText(f"{definition[key] / scale:.10g}")
            parameters = parameter_values(definition)
            for key, field in self.parameter_fields.items():
                raw = definition['parameters'].get(key, 0)
                field.setText(f"{parameters.get(key, 0) / PARAMETERS[key][2]:.10g}")
                field.setReadOnly(isinstance(raw, str))
                field.setToolTip(f"{key} = {raw}；字符串为派生参数，可在参数关系中修改")
            self.template.setCurrentIndex(self.template.findData(definition.get("template")))
            items = resolve(definition)
            shapes = {item['shape'] for item in items}
            self.quick_shape.setCurrentIndex(self.quick_shape.findData(next(iter(shapes))) if len(shapes) == 1 else -1)
            try:
                rows = self._rows(definition)
            except (IndexError, KeyError):
                self._scope = ()
                rows = self._rows(definition)
            self.breadcrumb.setText("根配方" + "".join(f" / {index + 1}" for index in self._scope))
            self.table.setRowCount(len(rows))
            for r, item in enumerate(rows):
                for c, (key, _, _) in enumerate(self.COLUMNS):
                    cell = W.QTableWidgetItem(str(item.get(key, "自动" if key == "duration" else "—")))
                    if "children" in item and key not in ("name", "start", "repeat"):
                        cell.setFlags(cell.flags() & ~QtCore.Qt.ItemIsEditable)
                    cell.setToolTip(f"{key} = {item.get(key, '派生')}\n参数引用采用 SI 单位")
                    self.table.setItem(r, c, cell)
            self.code.setPlainText(definition["script"])
            self.parameters.setPlainText(json.dumps(definition["script_params"], ensure_ascii=False, indent=2))
            self._inspector_row = min(self._inspector_row, len(rows) - 1)
            self.table.selectRow(self._inspector_row)
            self._load_details()
        finally:
            self._loading = False
        self.undo_button.setEnabled(bool(self._history))
        self.redo_button.setEnabled(bool(self._future))
        if changed:
            self._changed()

    def _rows(self, definition=None):
        rows = (definition or self._definition)["blocks"]
        for index in self._scope:
            rows = rows[index]["children"]
        return rows

    def enter_group(self):
        if self._draft_error:
            return
        if "children" in self._rows()[self._inspector_row]:
            self._scope += (self._inspector_row,)
            self._inspector_row = 0
            self.set_definition(self._definition)

    def leave_group(self):
        if self._scope and not self._draft_error:
            self._inspector_row = self._scope[-1]
            self._scope = self._scope[:-1]
            self.set_definition(self._definition)

    def group_selected(self):
        selected = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        if not selected:
            return
        def action(rows):
            children = [deepcopy(rows[index]) for index in selected]
            for index in reversed(selected):
                rows.pop(index)
            rows.insert(selected[0], group("脉冲组", children))
            self._inspector_row = selected[0]
        self._modify_blocks(action)

    def _read(self):
        definition = deepcopy(self._definition)
        definition["name"] = self.name_edit.text().strip()
        for field, key, scale in ((self.rate_edit, "sample_rate_hz", 1e6),
                                   (self.duration_edit, "duration_s", 1e-6),
                                   (self.tail_edit, "tail_s", 1e-6),
                                   (self.carrier_edit, "carrier_hz", 1e9),
                                   (self.power_edit, "power_dbm", 1)):
            definition[key] = evaluate(field.text(), {}) * scale
        for key, field in self.parameter_fields.items():
            if not field.isReadOnly():
                definition["parameters"][key] = evaluate(field.text(), {}) * PARAMETERS[key][2]
        for r, item in enumerate(self._rows(definition)):
            for c, (key, _, _) in enumerate(self.COLUMNS):
                if "children" not in item or key in ("name", "start", "repeat"):
                    item[key] = self.table.item(r, c).text()
        definition["script"] = self.code.toPlainText()
        definition["script_params"] = json.loads(self.parameters.toPlainText())
        return validate_definition(definition, self.profile)

    def _edited(self, *_):
        if self._loading:
            return
        try:
            definition = self._read()
            if definition != self._definition:
                self._remember()
                self._definition = definition
            self._changed()
        except (ValueError, TypeError, KeyError) as exc:
            self._invalid(exc)

    def _invalid(self, exc):
        self._revision += 1
        self._draft_error = str(exc)
        self._debounce.stop()
        self._set_result_actions(False)
        self.status.setText(f"输入无效 · {exc}")
        self.status.setToolTip(str(exc))
        self.preview_note.setText("输入尚未生效 · 保留上次结果")

    def _changed(self):
        self._revision += 1
        self._draft_error = ""
        self._debounce.stop()
        self._set_result_actions(False)
        self.duration_edit.setReadOnly(self._definition["mode"] != "script")
        self.duration_edit.setText(f"{self._definition['duration_s'] * 1e6:.10g}")
        self.preview_note.setText(f"配方 r{self._revision} · 预览待刷新")
        count = len(resolve(self._definition))
        source = "脚本生效" if self._definition["mode"] == "script" else "组合配方"
        self.summary.setText(f"{len(self._definition['blocks'])} 顶层项 / {count} 脉冲 · {source}")
        self.status.setText("已修改 · " + ("脚本需点击生成" if self._definition["mode"] == "script" else "等待预览"))
        self.undo_button.setEnabled(bool(self._history))
        self.redo_button.setEnabled(bool(self._future))
        self.definition_changed.emit(self.get_definition())
        if self.auto.isChecked() and self._definition["mode"] != "script":
            self._debounce.start()

    def _remember(self):
        self._history.append(deepcopy(self._definition))
        self._history = self._history[-50:]
        self._future.clear()

    def _replace(self, definition):
        try:
            definition = validate_definition(definition, self.profile)
            self._remember()
            self.set_definition(definition)
        except (ValueError, TypeError, KeyError) as exc:
            self._invalid(exc)

    def undo(self):
        if self._history:
            self._future.append(deepcopy(self._definition))
            self.set_definition(self._history.pop())

    def redo(self):
        if self._future:
            self._history.append(deepcopy(self._definition))
            self.set_definition(self._future.pop())

    def _choose_template(self):
        if self._loading or self.template.currentData() is None:
            return
        definition = preset(self.profile.kind, self.template.currentData())
        self._scope = ()
        for key in ("sample_rate_hz", "carrier_hz", "power_dbm"):
            definition[key] = self._definition[key]
        self._replace(definition)

    def _quick_shape_changed(self):
        if self._loading:
            return
        definition = deepcopy(self._definition)
        def change(rows):
            for item in rows:
                if "children" in item:
                    change(item["children"])
                else:
                    item["shape"] = self.quick_shape.currentData()
        change(definition["blocks"])
        self._replace(definition)

    def _view_changed(self, index):
        specialized = index == 3
        self.general_header.setVisible(not specialized)
        if hasattr(self, "general_footer"):
            self.general_footer.setVisible(not specialized)
        if hasattr(self, "preview_panel"):
            self.preview_panel.setVisible(not specialized)
        if specialized:
            self.settings.hide()
            self._debounce.stop()
            if self._process is not None:
                super().cancel_generation()
            self.tabs.setMinimumHeight(0)
            self.tabs.setMaximumHeight(16777215)
            if self.specialized.session.task and not self.specialized.session.draft_error:
                self._special_changed(self.specialized.get_definition())
            return
        self.tabs.setMinimumHeight((93, 155, 140)[index])
        self.tabs.setMaximumHeight(93 if index == 0 else 16777215)
        if hasattr(self, "splitter"):
            height = max(400, self.splitter.height())
            desired = (93, 210, 210)[index]
            self.splitter.setSizes([desired, height - desired])

    def _special_changed(self, definition):
        if self.tabs.currentIndex() == 3:
            self.definition_changed.emit(definition)

    def _special_ready(self, result):
        if self.tabs.currentIndex() == 3:
            self.waveform_ready.emit(result)

    def _expand_specialized(self, definition):
        self.tabs.setCurrentIndex(2 if definition["mode"] == "script" else 1)
        self._replace(definition)

    def load_task_file(self, path):
        self.specialized.load_task_file(path)
        self.tabs.setCurrentIndex(3)

    def get_definition(self):
        if hasattr(self, "tabs") and self.tabs.currentIndex() == 3:
            return self.specialized.get_definition()
        return super().get_definition()

    def generate_preview(self):
        if hasattr(self, "tabs") and self.tabs.currentIndex() == 3:
            return self.specialized.generate_preview()
        return super().generate_preview()

    def current_result(self):
        if self.tabs.currentIndex() == 3:
            return self.specialized.current_result()
        return super().current_result()

    def adopt_current(self):
        if self.tabs.currentIndex() == 3:
            return self.specialized.adopt_current()
        return super().adopt_current()

    def shutdown(self):
        self.specialized.shutdown()
        super().shutdown()

    def _load_details(self):
        item = self._rows()[self._inspector_row]
        defaults = dict(block(), arrangement="parallel", reset_phase=False, frame="main", light_shift="0", gap="0")
        is_group = "children" in item
        previous = self._loading
        self._loading = True
        try:
            for key, field in self.detail_fields.items():
                field.setEnabled(key in ("period", "reset_phase") or (is_group and key in ("arrangement", "gap"))
                                 or (not is_group and key not in ("arrangement", "gap")))
                if isinstance(field, W.QComboBox):
                    field.setCurrentIndex(field.findData(item.get(key, defaults[key])))
                else:
                    field.setText(str(item.get(key, defaults[key])))
        finally:
            self._loading = previous

    def _select_row(self):
        if not self._loading and self.table.currentRow() >= 0:
            self._inspector_row = self.table.currentRow()
            self._load_details()

    def _detail_edited(self):
        if self._loading:
            return
        try:
            definition = self._read()
            item = self._rows(definition)[self._inspector_row]
            for key, field in self.detail_fields.items():
                if field.isEnabled():
                    item[key] = field.currentData() if isinstance(field, W.QComboBox) else field.text()
            self._replace(definition)
        except (ValueError, KeyError, TypeError) as exc:
            self._invalid(exc)

    def _modify_blocks(self, operation):
        try:
            definition = self._read()
            operation(self._rows(definition))
            self._replace(definition)
        except (ValueError, IndexError) as exc:
            self.status.setText(str(exc))

    def add_segment(self):
        sequential = False
        if self._scope:
            parent_rows = self._definition["blocks"]
            for index in self._scope[:-1]:
                parent_rows = parent_rows[index]["children"]
            sequential = parent_rows[self._scope[-1]].get("arrangement") == "sequence"
        if sequential:
            self._modify_blocks(lambda rows: rows.append(block(f"脉冲 {len(rows) + 1}", start="gap")))
            return
        def chain(rows):
            existing = group("已有编排", deepcopy(rows))
            rows[:] = [group("接续组", [existing, block("接续脉冲", start="gap")], arrangement="sequence")]
            self._inspector_row = 0
        self._modify_blocks(chain)
        if not self._draft_error:
            self.enter_group()

    def add_parallel(self):
        start = self._rows()[self._inspector_row]["start"]
        self._modify_blocks(lambda rows: rows.append(block(f"叠加 {len(rows) + 1}", start=start, amplitude="amplitude / 2")))

    def duplicate_segment(self):
        self._modify_blocks(lambda rows: rows.insert(self._inspector_row + 1, deepcopy(rows[self._inspector_row])))

    def remove_segment(self):
        if len(self._rows()) > 1:
            self._modify_blocks(lambda rows: rows.pop(self._inspector_row))

    def promote_to_script(self):
        definition = self.get_definition()
        definition["mode"] = "segments"
        definition["script"] = script_from_definition(definition)
        definition["mode"] = "script"
        self._replace(definition)
        self.tabs.setCurrentIndex(2)

    def _enable_script(self):
        self._edited()
        if not self._draft_error:
            definition = self.get_definition()
            definition["mode"] = "script"
            self._replace(definition)

    def _enable_recipe(self):
        definition = self.get_definition()
        definition["mode"] = "segments"
        self._replace(definition)

    def _edit_points(self, target="points"):
        if "children" in self._rows()[self._inspector_row]:
            self.status.setText("请进入组后选择一个信号块编辑曲线")
            return
        dialog = W.QDialog(self)
        dialog.setWindowTitle("控制点 · 线性插值")
        dialog.resize(430, 320)
        layout = W.QVBoxLayout(dialog)
        layout.addWidget(label("每行 位置,值；位置从 0 到 1，区间内线性插值", "hint"))
        editor = W.QPlainTextEdit()
        item = self._rows()[self._inspector_row]
        fallback = [[0, 0], [1, 0]] if target != "points" else item["points"]
        editor.setPlainText("\n".join(f"{x:g}, {y:g}" for x, y in item.get(target, fallback)))
        layout.addWidget(editor)
        error = label("", "hint")
        layout.addWidget(error)
        buttons = W.QHBoxLayout()

        def load():
            path, _ = W.QFileDialog.getOpenFileName(dialog, "导入两列 CSV", "", "CSV (*.csv);;文本 (*.txt)")
            if not path:
                return
            try:
                data = np.loadtxt(path, delimiter="," if path.lower().endswith(".csv") else None)
                if data.ndim != 2 or data.shape[1] != 2 or not 2 <= len(data) <= 4096 or not np.isfinite(data).all() or np.any(np.diff(data[:, 0]) <= 0):
                    raise ValueError("需要 2–4096 行、两列有限数值，时间递增；文件不含表头")
                data[:, 0] = (data[:, 0] - data[0, 0]) / (data[-1, 0] - data[0, 0])
                editor.setPlainText("\n".join(f"{x:.12g}, {y:.12g}" for x, y in data))
                error.setText("时间轴已归一化到 0–1；实际时长使用信号块时长，值保留原数值")
            except (ValueError, OSError) as exc:
                error.setText(str(exc))

        def apply():
            try:
                points = [[float(v) for v in line.split(",")] for line in editor.toPlainText().splitlines() if line.strip()]
                definition = self.get_definition()
                selected = self._rows(definition)[self._inspector_row]
                selected[target] = points
                if target == "points":
                    selected["shape"] = "points"
                validate_definition(definition, self.profile)
                self._replace(definition)
                dialog.accept()
            except (ValueError, TypeError) as exc:
                error.setText(str(exc))

        self._button("导入数据", load, buttons)
        if target != "points":
            def clear():
                definition = self.get_definition()
                self._rows(definition)[self._inspector_row].pop(target, None)
                self._replace(definition)
                dialog.accept()
            self._button("恢复参数曲线", clear, buttons)
        buttons.addStretch()
        self._button("应用", apply, buttons)
        self._button("取消", dialog.reject, buttons)
        layout.addLayout(buttons)
        dialog.exec_()

    def _draw(self):
        super()._draw()
        self.timeline.clear()
        if self._definition["mode"] == "script":
            text = pg.TextItem("自定义样本 · 时间编排由脚本决定", color="#6b7c8e")
            self.timeline.addItem(text)
            return
        colors = ["#168575", "#597fbc", "#9971b5", "#c29749"]
        for index, item in enumerate(resolve(self._definition)):
            lane = -index
            for r in range(min(item["repeat"], 32)):
                start = item["start"] + r * item["period"]
                curve = self.timeline.plot([start, start + item["duration"]], [lane, lane],
                                           pen=pg.mkPen(colors[index % 4], width=7))
                curve.setCurveClickable(True, width=12)
                curve.sigClicked.connect(lambda _, event=None, path=item["path"]: self._timeline_select(path))
            text = pg.TextItem(item["name"] + (f" ×{item['repeat']}" if item["repeat"] > 1 else ""),
                               color="#405368", anchor=(0, 1))
            text.setPos(item["start"], lane)
            self.timeline.addItem(text)
        self.timeline.setXRange(0, self._result.duration_s, padding=.02)
        self.timeline.setYRange(-len(resolve(self._definition)), 1, padding=.1)

    def _timeline_select(self, path):
        if self._draft_error:
            return
        self._scope = path[:-1]
        self._inspector_row = path[-1]
        self.set_definition(self._definition)
        self.tabs.setCurrentIndex(1)
        self.table.selectRow(self._inspector_row)

    def _calibration(self, location):
        try:
            definition = self.get_definition()
            selected = definition if location == "root" else self._rows(definition)[self._inspector_row]
            if location == "envelope" and "children" in selected:
                raise ValueError("包络校准作用于信号块，请进入组后选择脉冲")
            key = "envelope_transforms" if location == "envelope" else "transforms"
            dialog = CalibrationDialog(selected.get(key, []), self, envelope=location == "envelope")
            if dialog.exec_() == W.QDialog.Accepted:
                selected[key] = dialog.chain
                self._replace(definition)
        except ValueError as exc:
            self.status.setText(str(exc))

    def _edit_parameters(self):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("共享参数与派生关系 · SI 单位")
        dialog.resize(450, 300)
        layout = W.QVBoxLayout(dialog)
        editor = W.QPlainTextEdit(json.dumps(self._definition["parameters"], ensure_ascii=False, indent=2))
        layout.addWidget(label('数值为独立参数，字符串为表达式，例如 "gap": "2 * width"', "hint"))
        layout.addWidget(editor)
        error = label("", "hint")
        layout.addWidget(error)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        def apply():
            try:
                definition = self.get_definition()
                definition["parameters"] = json.loads(editor.toPlainText())
                validate_definition(definition, self.profile)
                self._replace(definition)
                dialog.accept()
            except (ValueError, TypeError, KeyError) as exc:
                error.setText(str(exc))
        buttons.accepted.connect(apply)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec_()
