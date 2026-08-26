# SLM 参数状态管理方案 — 依赖调查与移植可行性审计

> 状态：只读调查完成（未改任何代码）｜日期：2025 团队 phase2 启动
> 调查对象：`SLM\src\service\registry.py`（538 行，纯 Python）+ 配套 service/组件
> 目的：为 Controller 新版 GUI 复用"ParamSpec + ParamRegistry + bind_widget 一行式绑定 + 两阶段提交（触摸变黄/提交变绿）"做依赖与移植评估。

---

## 0. 结论速览（TL;DR）

| 模块 | 行数 | Qt 依赖 | 移植判定 |
|---|---|---|---|
| `registry.py` | 538 | **零**（仅 stdlib：dataclass/typing） | ✅ **可直接整体搬**（删 `_infer_source_from_keys` 业务段即可） |
| `param_widgets.py` | 190 | pyqtgraph.Qt（PyQt5）| 🟡 需适配：去 pyqtgraph 依赖，改直连 PyQt5；QShortcut 位置注意 |
| `ParamGroup.py` | 402 | pyqtgraph.Qt（PyQt5）| 🟡 可搬（纯 Qt 控件，无业务耦合），非必需（Controller 可先用自绘容器） |
| `panel_registry.py` | 60 | 零 | 🟢 参考价值（装配模式），非必需 |
| `component_protocol.py` | 28 | 零 | 🟢 参考价值（InstallContext DI），非必需 |
| 面板组件（trap/cgh/correction） | — | PyQt5 + 业务 | 🔴 业务耦合，不可搬，只学用法 |

**核心结论**：两阶段提交的"发动机" `ParamRegistry` 是 100% 可移植的纯 Python 类（连 `setStyleSheet` 都是鸭子类型调用，不 import Qt）。移植工作量集中在：① 去 pyqtgraph shim；② 用 `bridge.set/get` 替换 SLM 的 `Stage.set_param/get_param`；③ 用 Controller 自己的"提交后动作"替换 `_infer_source_from_keys` + `suggested_source_type` 管线推断。

---

## 1. 依赖图与 API 摘要

### 1.1 registry.py 内部结构（文件内零外部依赖）

```
ParamRegistry
├── 状态
│   ├── _bindings: {full_name: (stage, read_fn, write_fn)}          (L83)
│   ├── _widget_map: {full_name: widget}                            (L85)  # 高亮定位
│   ├── _highlight_widgets: set[widget]                             (L87)  # 已绿
│   ├── _pending: {full_name: {widget, old_value, new_value}}       (L89)  # 已黄未提交
│   ├── _last_committed: {full_name: value}                         (L91)  # 比较基准
│   ├── _after_write_callbacks: list                                (L93)
│   └── suggested_source_type: str                                  (L95)  # ← SLM 管线耦合点
├── 注册
│   ├── register(group, stage)                                      (L99)  # 批量注册 Stage._param_specs
│   ├── bind(full_name, stage, read_fn, write_fn, widget)           (L113) # 四步增强：补读写/继承stage/合并写/绿高亮
│   └── bind_widget(full_name, widget, kind, ...)                   (L170) # 一行式：类型探测+自动读写+自动接线
├── 两阶段提交
│   ├── mark_touched(full_name, new_value)                          (L298) # 阶段一：记录+变黄
│   ├── commit_pending(suppress_after_write=False)                  (L334) # 阶段二：diff→写→变绿→回调
│   ├── discard_pending()                                           (L403)
│   └── _values_differ(a, b)                                        (L414) # 相对容差 1e-9（科学计数友好）
├── 高亮
│   ├── mark_updated(widget)                                        (L437) # 外部直接标绿（回读刷新用）
│   ├── _clear_highlights()                                         (L447)
│   └── _apply_style(widget, qss)                                   (L455) # set_highlight 优先，setStyleSheet 兜底
├── 立即写
│   └── set(full_name, value)                                       (L472) # 绕过 pending（外部程序用）
├── 快照
│   ├── collect() → {full_name: read_fn()}                          (L493)
│   └── load(data)                                                  (L497) # 批量载入（先记 _last_committed 再写控件）
└── 回调
    └── on_after_write(callback)                                    (L290)
```

**关键设计点（移植时必须保留的语义）**：
- `bind_widget` 的类型探测顺序（L202-213）：`currentText`→combobox；`isChecked and not text`→checkbox；`value+setValue`→spinbox；`text+setText`→lineedit；否则 custom。**注意顺序**：QComboBox 也有 `text()`，必须先查 currentText。
- `mark_touched` 的旧值取 `_last_committed`（L310）而非控件当前值——**这是"回填不误报"的根基**（见 §5 风险 3）。
- `commit_pending` 先清黄/清绿（L344-353）**再**逐个 diff 写（L359-377）——写失败时控件会"既不黄也不绿"（见 §5 风险 5）。
- `load()` 里 `_last_committed[full_name] = value` 在 `write_fn(value)` **之前**（L526-528）——写控件触发 textChanged→mark_touched 时 pending 里 old==new，随后 L532 直接清 pending，不产生假触摸。
- 提交只写"确实改变"的参数（`_values_differ` 相对容差 L414-433），未变的保持无色。

### 1.2 param_widgets.py — 控件工厂（190 行，全部薄封装）

导入：`from pyqtgraph.Qt import QtWidgets, QtGui, QtCore` + `from service.ParamGroup import ParamGroup`。

| 工厂 | 签名 | 职责 | 底层控件 | 提交方式 |
|---|---|---|---|---|
| `lineedit` | `(reg, full_name, text='', width=None, **kw)` | 单行文本参数 | QLineEdit | 回车 `commit_pending` |
| `combobox` | `(reg, full_name, items=None, current=None, **kw)` | 枚举参数 | QComboBox | `commit_on_change` 默认 False（保持旧行为） |
| `checkbox` | `(reg, full_name, text='', checked=False, **kw)` | 布尔参数 | QCheckBox | **改变即提交**（默认 True） |
| `scientific` | `(reg, full_name, value=0.0, min, max, step, width=100, precision=6, **kw)` | 科学计数法物理量 | QLineEdit + QDoubleValidator | 回车提交 |
| `plaintext` | `(reg, full_name, value='', width=200, height=60, **kw)` | 多行文本 | QPlainTextEdit | Ctrl+Return（QShortcut，L95） |
| `multext` | `(reg, full_name, value='', btn_text='编辑/查看…', **kw)` | 按钮+弹窗编辑 | QPushButton+QDialog | 弹窗 OK 时 `mark_touched+commit_pending` |
| `label` / `funcbtn` | — | 只读显示 / 纯动作按钮 | QLabel / QPushButton | **不参与参数架构** |
| `group` | `(reg, full_name, title, params, values=None, **kw)` | 参数组一次绑定 | ParamGroup | enabled 复选框→整组高亮；子参数 lineedit 回车提交 |

`group()` 的绑定细节（L165-190）：
- `{full_name}.enabled` 绑到 `pg.checkbox`，但 `highlight=pg`（L181-184）→ 勾选时**整组**变黄/绿；
- 每个子参数 `{full_name}.{pname}` 绑到 `getattr(pg, pg._name_to_key(pname))`（L186-189）。

### 1.3 ParamGroup.py — 折叠参数组（402 行，纯 Qt 控件）

| 类/函数 | 关键 API | 职责 |
|---|---|---|
| `CollapseBox` | `set_highlight(qss)` (L67)、`toggle()`、`is_checked()/set_checked()`、`add_widget(w,row,col,rowspan,colspan)` (L127) | 复选框+标题+折叠按钮容器；**局部高亮**：正则提取颜色替换边框 `#c0c0c0`（L75-81），不破坏整体 QSS |
| `ParamGroup` | `create_params(params, values, edit_width)` (L170)、`_name_to_key` (L185)、`get_values/get_nums/set_values` | 网格排布 label+QLineEdit 对，`self.edits[key]` 索引 |
| `ScrollableParamGroup` | `set_visible_height(rows)` (L283) | QScrollArea 变体（`visible_rows=4` 默认）——**对 32 台设备/长参数表有参考价值** |
| `save_groups/load_groups` | (L336/L348) | 旧式快照（组名_参数名 扁平时） |
| `label_to_CheckBox/get_checked_widget/CheckBox_to_label` | (L366-401) | 旧式"勾选启用"辅助，**不推荐搬** |

`CollapseBox.set_highlight` 是 registry `_apply_style` 的"协议接口"（`hasattr(widget, 'set_highlight')` 检测，registry L462-464）——**Controller 若用自绘容器，实现这个方法即可无缝接入高亮协议**。

### 1.4 面板如何消费 registry（用法范式，来自 cgh/correction 面板）

- **范式 A — Stage 声明 + 批量注册**：面板 `_create_stages()` 里 `registry.register('主控页', stage)`（cgh_panel.py L219），stage 的 `_param_specs` 即参数清单（cgh L94-98）；读写经 `Stage.get_param/set_param`（pipeline.py L135-171，含类型转换/范围校验/auto-enable）。
- **范式 B — 创建即绑定**：`self.cgh_method_cb = combobox(reg, '主控页.CGHParam.method', items=..., current=3)`（cgh L243-244）——一行完成创建+注册+接线。
- **范式 C — 参数组**：`group(reg, '主控页.DC', title='衍射矫正', params=['factorX','factorY'], values=[...])`（cgh L259-261）。
- **范式 D — 批量手工网格**：17 个 Zernike 系数循环 `reg.bind_widget(f'主控页.SH.{name}', edit, 'lineedit')`（correction_panel.py L475-483）。
- **回调挂接**：`self.registry.on_after_write(self.refresh_display)`（SLM1.0.py L426）；`refresh_display` 读 `registry.suggested_source_type` 决定管线入口（SLM1.0.py L840-851）。
- **会话存取**：`registry.collect()` → SessionManager.save；`registry.load(data['params'])`（SLM1.0.py L689/L719）。
- **热更新**：reload 组件前 `collect()` 快照、装回后 `load(snapshot)`（SLM1.0.py L264/L309）——Controller 若做面板热更新可直接抄这个模式。

---

## 2. Qt 版本 / 依赖清单

### 2.1 事实

| 项 | SLM | Controller |
|---|---|---|
| Qt 绑定 | **PyQt5**（`SLM1.0.py L14 from PyQt5.QtGui import QFont`；src 内多处直连 PyQt5，如 `ip_connect.py`、`slm_driver.py`、`linear_assign.py`） | **PyQt5**（全项目 65 处 `from PyQt5`，含 `gui/device_panel.py L31`、`main/ControlExp_v20.py L41`） |
| Qt 入口 | 多数经 `pyqtgraph.Qt` shim（pyqtgraph 依安装情况解析到 PyQt5） | 直连 PyQt5，无 pyqtgraph |
| Python | 3.x（用了 `dict[str,...]`/`| None` 语法） | 3.x（device_panel 同样用 `Dict[...]` 新语法，`from __future__ import annotations`） |

> 本机探测：PATH 上系统 Python 3.14.7 **未装 PyQt5**；SLM `.venv` 与 Controller 均无独立 venv（SLM `.venv` 仅 pip/setuptools）——两个项目实际跑在别的解释器（实验室机器），**移植后需在目标解释器验证 PyQt5 版本**。语法层面（`from __future__ import annotations` + dataclass）两项目一致，无版本断层。

### 2.2 PyQt5 兼容性逐点判定

| registry.py 用到的 Qt 面 | PyQt5 判定 |
|---|---|
| `widget.setStyleSheet(qss)`（L468） | ✅ PyQt5 原生 |
| `widget.set_highlight(qss)`（鸭子类型，L462） | ✅ 自定义协议，与 Qt 版本无关 |
| 信号：`currentIndexChanged/stateChanged/valueChanged/textChanged/returnPressed/clicked`（bind_widget L260-286） | ✅ 均为 PyQt5 QWidget 标准信号，PyQt5/PyQt6 同名 |
| 无其他 Qt 面（不 import 任何 Qt 模块） | ✅ **零依赖** |

**结论：registry.py 对 Qt 版本完全免疫**——它连 Qt 都不 import，`_apply_style` 的 setStyleSheet 调用是运行时鸭子类型。

| param_widgets.py 用到的 Qt 面 | PyQt5 判定 |
|---|---|
| `QtGui.QDoubleValidator` + `setNotation(ScientificNotation)`（L73-74） | ✅ PyQt5.QtGui 原生（Qt6 移到 QtGui 同位置） |
| `QtGui.QShortcut(QKeySequence('Ctrl+Return'))`（L95-96） | ⚠️ **PyQt5 规范位置是 `QtWidgets.QShortcut`**（Qt6 才在 QtGui）；SLM 经 pyqtgraph.Qt shim 拿到它。直连 PyQt5 时改 `QtWidgets.QShortcut`，`setContext(QtCore.Qt.WidgetShortcut)` 不变 |
| `QtWidgets.QLineEdit/QComboBox/QCheckBox/QPlainTextEdit/QPushButton/QDialog/QDialogButtonBox/QTextEdit/QLabel` | ✅ 全部 PyQt5 标准控件 |
| `QtCore.Qt.AlignRight|AlignVCenter`（label L150） | ✅ |
| `QPlainTextEdit` 无 `returnPressed`（注释 L285） | ✅ PyQt5 同理，必须走 QShortcut |

### 2.3 scientific lineedit 实现要点（`scientific()` L64-80 + registry L60-79）

1. `QDoubleValidator(min, max, 6)` + `setNotation(QDoubleValidator.ScientificNotation)` 约束输入（L73-74）；
2. **先** `setText(reg.format_scientific(value, precision))` **再** `bind_widget`（L77-78）——避免初始 setText 触发 `textChanged→mark_touched` 产生无意义 pending（与 load() 的 L526-528 同思路）；
3. 显示格式：`format_scientific(value, precision=6)` → `f"{v:.{p}g}"`，零返回 `"0.0"`（L60-65）；
4. 解析：`parse_scientific(text)` 兼容 `×10^`、`×10⁻`、Unicode 减号 `−`、全角加号 `＋`（L67-79）；
5. 读走 `parse_scientific(widget.text())`、写走 `format_scientific(v)`（bind_widget L224/L246）；
6. `_values_differ` 用**相对容差**（L414-433）——绝对阈值会把 `9.11e-31` 这类极小值误判为"未改变"（L419-420 注释原话）。

---

## 3. 移植可行性分级

### 3.1 ✅ 可直接搬（零/近零改动）

| 内容 | 改动 |
|---|---|
| `registry.py` 全部状态机（ParamSpec/ParamRegistry 的 bind/bind_widget/mark_touched/commit_pending/discard_pending/_values_differ/mark_updated/_apply_style/set/collect/load/on_after_write） | 只需删 `_infer_source_from_keys`（L391-401）与 `suggested_source_type`（L95）两个 SLM 业务字段（或改造成通用"提交后回调参数"） |
| `format_scientific/parse_scientific`（L60-79） | 直接搬 |
| `CollapseBox.set_highlight` 协议约定（`hasattr(widget,'set_highlight')`） | 直接搬协议，容器实现自选 |

### 3.2 🟡 需适配（移植后改动）

| 内容 | 适配点 |
|---|---|
| `param_widgets.py` | ① `from pyqtgraph.Qt import ...` → `from PyQt5 import QtCore, QtGui, QtWidgets`；② `QtGui.QShortcut` → `QtWidgets.QShortcut`（plaintext L95）；③ 按 Controller 风格补充 docstring |
| `ParamGroup.py` | 若直接搬：同样改 import。**但建议仅搬 `CollapseBox` 思想**（set_highlight 局部高亮），Controller 的参数布局（设备分页/合并）用 QTableWidget 或自绘网格更贴合 DeviceSpec 驱动 |
| `group()` 工厂 | 若 Controller 走"设备分组折叠"路线可直接搬；若走表格路线则用等价封装（见 §4.3） |
| `bind_widget` 的 `'scientific'` kind | 可直接用（依赖只有 format/parse + QDoubleValidator） |

### 3.3 🔴 业务耦合不可搬（只学用法）

| 内容 | 耦合点 |
|---|---|
| `register(group, stage)`（L99-111） | 依赖 SLM `Stage.param_specs/get_param/set_param`（pipeline.py L131-171）。Controller 无 Stage，改用 `bind/bind_widget` 显式传 `read_fn/write_fn`（桥接 bridge） |
| `bind()` 的"合并写 stage"增强（L142-151） | 同上，Controller 不需要 stage 增强，write_fn 即 `bridge.set` |
| `_infer_source_from_keys`（L391-401）+ `suggested_source_type`（L95） | 硬编码 SLM 管线名（`.TrapTransform.`、`CGHParam`、`DC.`、`IC.`、`PC.`、`EC.` → 'traps'/'raw_holo'...） |
| `commit_pending` 的 `suppress_after_write` 参数（L334/L758） | 语义是"trap 参数回车自行触发后续管线"，Controller 若用可保留为通用 `suppress` 开关，但无对应场景可删 |
| 全部面板组件（trap_panel/cgh_panel/correction_panel/equalization/slm_output） | 业务计算 + 硬件 + 管线，仅 cgh_panel._build_controls（L224-293）与 correction_panel.init_ui（L418-516）作为"工厂用法示范"阅读 |
| `panel_registry.py` / `component_protocol.py` | 热更新装配架构（InstallContext/PanelSpec/install(ctx)）。Controller 的 `gui/registry.py`（WINDOWS+get_window 工厂）已是同类物，**不需要引入**；如需面板热更新再参考其 snapshot/restore 模式 |

---

## 4. Controller 适配建议

### 4.1 总体架构（最小侵入方案）

```
Controller/gui/
├── param_registry.py        ← 从 SLM 移植：ParamSpec + ParamRegistry（删业务段，约 470 行）
├── param_widgets.py         ← 从 SLM 移植：lineedit/combobox/checkbox/scientific（改 PyQt5 直连）
└── device_panel.py          ← 改造：DevicePanel 吸收两阶段提交 + 黄绿指示
```

**桥接方式（黑盒纪律不变）**：
- `read_fn = lambda: bridge.get(device, param, unit=unit)`（等价 `DevicePanel._on_get` L439 的调用）
- `write_fn = lambda v: bridge.set(device, param, v, unit=unit)`（等价 `_on_set` L419 的调用）
- 绑定：`reg.bind_widget(f'{device}.{param}', widget, kind=..., read_fn=..., write_fn=...)`
- 参数全名规范：`f'{device}.{param}'`（如 `'V101.voltage'`）——与现有 `collect/load` 的 dict 键天然对齐，存档键唯一且含设备前缀，不会跨设备冲突。
- 每次成功 `bridge.set` 后（写入已发生），调用 `reg.mark_updated(widget)`（L437）→ 控件绿——若直接走 `bind_widget` 的 write_fn 包装，commit 时自动变绿（`_green_write` L157-164）。

### 4.2 DevicePanel 逐块吸收（对照现有实现）

| 现有 DevicePanel 实现 | 改造后 |
|---|---|
| `_build_param_list`（L256-282）从 `_PARAM_META` + `_infer_active_params`（L284-320）推断参数 | 不变——它已经解决了"规格驱动→参数清单"；改造点：把清单喂给 registry 而非直接建表格行 |
| 值列 = `QTableWidgetItem` 只读（L231-233），`_on_set` 弹 `QInputDialog`（L396-404） | **改为行内编辑控件**：值列放 `QLineEdit`（float/str）/`QComboBox`（枚举）/`QCheckBox`（bool），`setCellWidget`；每个控件 `bind_widget` 绑定；回车提交。**交互从"对话框确认"升级为"所见即所得 + 回车提交"**（用户三原则之一） |
| `_on_refresh`（L342-383）全表 `bridge.get` 后 setText | 保留"刷新"按钮，但回读值改走 `reg.load()`（L497，先记 `_last_committed` 再写控件）→ 无假触摸；回读成功自动变绿 |
| `_on_get` 弹 QMessageBox（L428-452） | 保留按钮或并入行内回读（`bridge.get` → `reg.mark_updated`） |
| `_parse_value`（L470-480） | 由 registry 的 kind 自动读写替代（combobox/checkbox/spinbox 各自转换）；float 型建议用 `'scientific'` kind（Controller 物理量极小值场景多） |
| `closeEvent` 关 bridge（L482-489） | 不变 |

**单位处理**：`bridge.set/get` 的 `unit` 参数（core.py L512-518/L551-556）照传；`_PARAM_META` 的 unit 继续作为展示列/传参来源。

### 4.3 分页/合并与高亮协议（供 GUI 总方案引用）

- **参数规模分页/合并**：`ScrollableParamGroup`（ParamGroup.py L209-334，`visible_rows=4`）的思路可直接用于"参数多的设备折叠成 N 行可见 + 滚动"；或按设备族（EOM/MW/RF/电极/波形——gui_discussion_agenda.md §2.2 已有此提议）分组折叠。
- **高亮协议**：容器控件实现 `set_highlight(qss)`（见 CollapseBox L67-81 的"替换边框色不破坏整体 QSS"做法）即可被 registry `_apply_style` 自动识别；对 QTableWidget 单元格，registry 的 widget 高亮机制不适用（QTableWidgetItem 无 setStyleSheet）——**要么行内用 cell widget，要么给 registry 增加"cell 高亮"钩子（item.setBackground）**，这是唯一需要给 registry 加代码的点。

### 4.4 时序控件 / TTL/IQ 波形辅助显示（与 registry 的关系）

- 时序/波形图是**消费端**：`registry.on_after_write(...)` 注册"提交后重绘时序图/波形图"回调（对应 SLM `on_after_write(refresh_display)` L426 的用法）——参数提交 → 自动刷新图形，保持"所见即所得"。
- `collect()/load()` 天然支持"整套参数存档/恢复"（SLM SessionManager 同款用法 L689/L719），可为时序配置提供快照。

---

## 5. 风险与注意点

1. **`_apply_style` 的 setStyleSheet 覆盖风险**（registry L455-468）：兜底分支 `widget.setStyleSheet(qss)` 会**整个覆盖**控件已有样式（如边框、字体、只读底色）。SLM 用 `set_highlight` 协议规避；Controller 移植时**任何带自定义 QSS 的控件必须实现 `set_highlight`**，否则黄绿指示会毁掉控件原样式。
2. **写失败无视觉反馈**：`commit_pending` 先清黄（L344-354）再写，若 `bridge.set` 抛异常（core.py 会 re-raise，L548），控件"既不黄也不绿"且只 print 一行（L374-375）。Controller 建议：commit 循环里 catch 后**重新标黄或标红**（给 `_apply_style` 加 RED 状态），并把错误并入现有命令日志（`bridge.command_log`，device_panel L456-468 已有展示）。
3. **回填必须走 `_last_committed` 先写后读的顺序**（L526-528）：`load()` 里若先写控件再记基准，textChanged 会触发假 pending（旧值读到的是新值，diff 恒 False → 永不提交）。移植时不要"优化"这个顺序。
4. **阻塞 I/O 卡 UI**：`bridge.set` 是真机 SCPI 往返（毫秒~秒级），`commit_pending` 是同步循环——一次回车提交多个参数会逐个阻塞 UI。32 台设备场景建议：① 每设备独立 registry 实例（隔离失败域）；② 若单次提交参数多，考虑后台线程提交（黄→提交中灰→绿/红），或至少给按钮加"提交中"态。
5. **`bind_widget` 类型探测顺序敏感**（L202-213）：QComboBox 同时有 `currentText` 和 `text`，探测顺序必须先 combobox 后 lineedit——移植时保持原顺序，否则 combobox 会被误判成 lineedit（读 `text()` 永远为空/错值）。
6. **checkbox 默认"改变即提交"**（L279-284）：设备使能类开关（`output_state`/`state`）契合；但普通布尔参数若想"改完再一起提交"，需显式 `commit_on_change=False`。移植时逐参数确认语义。
7. **`collect()` 是同步全量回读**（L493-495）：对 32 台设备全表刷新会串行 32×N 次 `bridge.get`（现 `_on_refresh` 已如此，L362-379）——可接受但慢；建议注册表只对**可见页**做 collect，或复用 DeviceWindow 的 2s 自动刷新节奏。
8. **QtGui.QShortcut 位置**（param_widgets L95）：PyQt5 规范在 `QtWidgets`，Qt6 才在 `QtGui`。Controller 直连 PyQt5 时必须改；若未来升 PyQt6 又要改回——建议封装 `_make_shortcut(key, widget)` 兼容函数。
9. **存档格式演进**：SLM 的存档键是 `'主控页.Stage.param'` 三段式；Controller 用 `'{device}.{param}'` 两段式即可，`load()` 的"未知参数/未覆盖参数"打印（L507-517）对旧存档迁移很有用，保留。
10. **参数范围校验缺失**：SLM 的 range 校验在 `Stage.set_param`（pipeline.py L167-170），registry 本身**不做**校验；Controller 的 DevicePanel 目前也无校验（QInputDialog 直接 parse）。移植时可在 write_fn 里补（或依赖 `scientific` 的 QDoubleValidator min/max 参数，param_widgets L72-75）。

---

## 附：移植文件清单建议（供后续任务引用）

```
新增：
  gui/param_registry.py    ← registry.py 移植（删 L391-401 _infer_source_from_keys 与 suggested_source_type）
  gui/param_widgets.py     ← 移植 lineedit/combobox/checkbox/scientific/group（PyQt5 直连）
改造：
  gui/device_panel.py      ← 行内编辑 + bind_widget + 回车提交 + 黄绿指示（§4.2）
可选：
  gui/param_group.py       ← CollapseBox.set_highlight 局部高亮容器（若走折叠分组路线）
```

## 附：调查依据（文件:行号）

- `SLM\src\service\registry.py`（538 行，全读）
- `SLM\src\service\param_widgets.py`（190 行，全读）
- `SLM\src\service\ParamGroup.py`（402 行，全读）
- `SLM\src\service\panel_registry.py`（60 行，全读）
- `SLM\src\service\component_protocol.py`（28 行，全读）
- `SLM\src\service\pipeline.py`（L97-184 Stage 参数接口）
- `SLM\src\components\cgh_panel.py`（全读 384 行）、`correction_panel.py`（L400-519 UI 构建）、`trap_panel.py`（L1-150）
- `SLM\SLM1.0.py`（L197-198/L426/L689/L719/L758/L840-851 registry 用法）
- `Controller\gui\device_panel.py`（513 行，全读）
- `Controller\bridge\core.py`（L316-699 DeviceBridge set/get/log）
- `Controller\bridge\spec.py`（L28-110 DeviceSpec）、`Controller\gui\registry.py`、`Controller\gui\base.py`
