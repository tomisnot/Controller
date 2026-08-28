# -*- coding: utf-8 -*-
"""
gui/device_page.py — 多列设备页容器（P1 集成 t48 + P2a 热加载接线 t49）

按设计 docs/gui_device_block_design.md v0.2：
- §4 数据驱动多列网格（QScrollArea + QGridLayout 动态列数，不硬编码位置）
- §3 热加载/卸载全流程：
    加号 → QFileDialog 选 py → loader.load_py_file 校验（类存在 + build_body 鸭子）
    → LimbSpec 注册（页面级统一块表 DeviceUIRegistry）→ 建块 → 插网格 → 重排
    删除 → 确认 → 实验运行中拒绝 → bridge.detach_adapter（若已装配）
    → body.disconnect_signals/deleteLater → 块表移除 → loader.unload（sys.modules 清理）
    → 网格重排
    同设备再加载同 py → 替换（先卸载旧块与旧模块，再装新）
- 统一块表：内置（registry 32 台）+ 用户热加载设备，每块记录
  (key, module_name, block_widget, body_ui) —— gui/device_ui_registry.py

信号：
  actionRequested(str, str)  — 块菜单动作（device_name, action）；P3 接 bridge 操作
  promptReconnect(str)      — 禁用态点击块体（N3）
  hotLoadRequested()        — 加号按钮（P2 已接热加载流程）
  limbInstalled(str) / limbRemoved(str) — 热加载/卸载通知（P4 主窗口可订阅）

sim 兼容：bridge 在 sim 下经 stub；未知设备状态 unknown 兜底不崩。
"""

from __future__ import annotations

import os
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

import json

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PyQt5 import QtCore, QtGui, QtWidgets

from gui.base_device_ui import DeviceUIBase
from gui.device_ui_registry import DeviceUIRegistry, LimbEntry
from gui.loader import DynamicModuleLoader, LoadResult
from gui.widgets.block_widget import BlockWidget
from gui.widgets.context_button import ContextButton
from gui.widgets.launcher_ui import LauncherUI
from gui.widgets.independent_ui import IndependentUI   # t89 S3

# 块最小宽度（t63：用户终值 = 80px，紧凑网格；列计算用）与列数上限封顶用
BLOCK_MIN_WIDTH = 80
GRID_SPACING = 6
MAX_GRID_COLS = 9

# t71：QSettings 工厂（生产 = 原生注册表；测试可注入临时 ini 路径验证持久化）
_SETTINGS_FACTORY = lambda: QtCore.QSettings("Controller", "DevicePage")  # noqa: E731


def is_launcher_device(name: str, spec: Any = None) -> bool:
    """判断设备是否为 AWG/VSG 启动器块（设计 §6，用户蓝图 #7 例外）。

    规则：
      - VSG_ 前缀（VSG_SinolinkSLVS44A / VSG_RohdeSchwarz_SMM100A / VSG_KSWVSG02）
      - AWGGenerator（Keysight 主 AWG，独立窗口编辑）
      - AWG_ 前缀但排除电极基座三件套（AWG_Vx/Vy/Vz 是 Keysight 33600 单参
        offset，走模板参数表）与 AWG_electrodes（8 电极矩阵，非独立窗口体系）
    """
    if not name:
        return False
    if name.startswith("VSG_"):
        return True
    if name == "AWGGenerator":
        return True
    if name.startswith("AWG_"):
        if name in ("AWG_Vx", "AWG_Vy", "AWG_Vz", "AWG_electrodes"):
            return False
        return True
    return False


class _TemplateBodyUI(DeviceUIBase):
    """设备页内使用的模板 body：footer 由 BlockWidget 承担（避免重复显示）。"""

    skip_footer = True


class DevicePage(QtWidgets.QWidget):
    """多列设备页容器（内置 32 台 + 用户热加载设备）。"""

    actionRequested = QtCore.pyqtSignal(str, str)
    promptReconnect = QtCore.pyqtSignal(str)
    hotLoadRequested = QtCore.pyqtSignal()
    limbInstalled = QtCore.pyqtSignal(str)
    limbRemoved = QtCore.pyqtSignal(str)
    # t87 S2：设备包热重载完成（携带新代生效的设备名列表）
    packageReloaded = QtCore.pyqtSignal(list)

    def __init__(
        self,
        parent: Optional[QtWidgets.QWidget] = None,
        bridge: Any = None,
        specs: Optional[Dict[str, Any]] = None,
        device_ui_factory=None,
        refresh_ms: int = 2000,
        experiment_guard: Optional[Callable[[], bool]] = None,
    ):
        super().__init__(parent)
        self._bridge = bridge
        self._specs = specs
        self._device_ui_factory = device_ui_factory  # P2 注入点：name,spec,bridge -> DeviceUIBase
        self._refresh_ms = int(refresh_ms)
        # 实验运行守卫（P3 主窗口注入 lambda: parent.performMeasurement；默认 False）
        self._experiment_running = experiment_guard or (lambda: False)

        # 懒初始化 bridge / specs（sim 默认）
        if self._bridge is None:
            from bridge.core import get_bridge
            self._bridge = get_bridge(sim_mode=True)
        if self._specs is None:
            from bridge.spec import load_specs
            self._specs = load_specs()

        # 统一块表（内置 + 用户热加载）
        self._registry = DeviceUIRegistry()
        # t89 S3：independent 型设备入口块（外部程序：Detector/trapCamera/SLM）
        # ——不进 registry/bridge（无适配器无 set/get），独立列表 + 状态探测
        self._independent_blocks: List[Tuple[str, BlockWidget]] = []
        # P3b：用户主动断连的设备集合（detach 后本地标记，refresh 覆盖灯态为 disconnected）
        self._disconnected: set = set()
        # t71：显示顺序（拖拽自定义序；None=registry 默认序）。只影响网格排列，
        # 不影响设备身份/registry 逻辑顺序（时序/装配仍按 registry 序——红线 3）
        self._display_order: Optional[List[str]] = None

        self._build_ui()
        self._fill()               # N1：首次装配（bulk 模式保持折叠）
        self._load_display_order()  # t71：恢复自定义显示序（QSettings 持久化）
        self._start_timer()

    # ------------------------------------------------------------------
    # 兼容访问器（t48 冒烟/页面使用；真源在 _registry）
    # ------------------------------------------------------------------
    @property
    def _blocks(self) -> Dict[str, BlockWidget]:
        return {k: e.block for k, e in self._registry.items()}

    @property
    def _ordered(self) -> List[Tuple[str, BlockWidget]]:
        return [(k, e.block) for k, e in self._registry.items()]

    @property
    def _bodies(self) -> Dict[str, Any]:
        return {k: e.body for k, e in self._registry.items()}

    def block(self, name: str) -> Optional[BlockWidget]:
        entry = self._registry.get(name)
        return entry.block if entry else None

    def body(self, name: str) -> Optional[Any]:
        entry = self._registry.get(name)
        return entry.body if entry else None

    # ------------------------------------------------------------------
    # UI 构建
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(4)

        # ── 工具条 ──
        toolbar = QtWidgets.QHBoxLayout()
        self.btn_collapse_all = QtWidgets.QPushButton("全部折叠")
        self.btn_expand_all = QtWidgets.QPushButton("全部展开")
        self.btn_refresh = QtWidgets.QPushButton("刷新")
        self.btn_restore_order = QtWidgets.QPushButton("恢复默认顺序")  # t71
        self.btn_restore_order.setToolTip("恢复 registry 默认显示顺序（清除拖拽自定义排序）")
        self.btn_restore_order.clicked.connect(self.restore_default_order)
        self.btn_save_params = QtWidgets.QPushButton("保存配置")      # t86 S1
        self.btn_save_params.setToolTip("保存全部设备参数快照（说明书驱动，不触发设备写入）")
        self.btn_save_params.clicked.connect(self._on_save_params_clicked)
        self.btn_load_params = QtWidgets.QPushButton("载入配置")       # t86 S1
        self.btn_load_params.setToolTip("从快照载入设备参数（display 通道回填）")
        self.btn_load_params.clicked.connect(self._on_load_params_clicked)
        self.lbl_count = QtWidgets.QLabel("")
        self.btn_collapse_all.clicked.connect(self.collapse_all)
        self.btn_expand_all.clicked.connect(self.expand_all)
        self.btn_refresh.clicked.connect(self.refresh_once)
        toolbar.addWidget(self.btn_collapse_all)
        toolbar.addWidget(self.btn_expand_all)
        toolbar.addWidget(self.btn_refresh)
        toolbar.addWidget(self.btn_restore_order)
        toolbar.addWidget(self.btn_save_params)
        toolbar.addWidget(self.btn_load_params)
        toolbar.addStretch()
        toolbar.addWidget(self.lbl_count)
        main_layout.addLayout(toolbar)

        # ── 滚动区 + 数据驱动网格 ──
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self._container = QtWidgets.QWidget()
        self._grid = QtWidgets.QGridLayout(self._container)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(GRID_SPACING)
        self._container.setLayout(self._grid)
        self.scroll.setWidget(self._container)
        main_layout.addWidget(self.scroll, stretch=1)

        # t71：网格容器作为拖拽落点（QDrag 视觉反馈 + 落位重排）
        self._container.setAcceptDrops(True)
        self._container.dragEnterEvent = self._on_container_drag_enter
        self._container.dragMoveEvent = self._on_container_drag_move
        self._container.dragLeaveEvent = self._on_container_drag_leave
        self._container.dropEvent = self._on_container_drop

        # ── 底部加号（P2 已接热加载流程） ──
        self.context_button = ContextButton()
        self.context_button.addRequested.connect(self._on_hot_load_requested)
        # t87 S2：设备包热重载入口（加号菜单②→文件选择→此处）
        self.context_button.packageReloadRequested.connect(self.hot_reload_package)
        main_layout.addWidget(self.context_button)

    # ------------------------------------------------------------------
    # 填充（N1：首次装配 bulk 模式保持折叠）
    # ------------------------------------------------------------------
    def _fill(self) -> None:
        """按 registry 顺序创建 32 块并装配（首次装配保持折叠——N1）。"""
        for name in self._specs.keys():
            if name in self._registry:
                continue
            spec = self._specs[name]
            block = BlockWidget(name)
            ui = self._make_body(name, spec)
            self._assemble_block(name, block, ui, spec=spec,
                                 builtin=True, module_name="")
            self._registry.add(LimbEntry(
                key=name, block=block, body=ui, spec=spec, builtin=True,
            ))

        # N1：全部块创建后进入批量模式 → 首次刷新 → 退出批量
        for _name, block in self._ordered:
            block.set_bulk_mode(True)
        self.refresh_once()
        for _name, block in self._ordered:
            block.set_bulk_mode(False)

        # t89 S3：independent 型设备入口块（外部程序，不进 registry/bridge）
        from devices.independent import INDEPENDENT_DEVICES
        for name in INDEPENDENT_DEVICES:
            block = BlockWidget(name)
            ui = IndependentUI(name, bridge=self._bridge)
            self._assemble_block(name, block, ui, spec=None, builtin=True,
                                 module_name="")
            ui.openProgramRequested.connect(self._on_open_independent_program)
            self._independent_blocks.append((name, block))

        self.relayout()
        self._update_count()

    def _make_body(self, name: str, spec: Any) -> DeviceUIBase:
        # P4b：AWG/VSG 特殊启动器块（设计 §6）——不建模板参数表
        if is_launcher_device(name, spec):
            ui = LauncherUI(name, spec=spec, bridge=self._bridge)
            ui.openWindowRequested.connect(self._on_open_window)
            return ui
        if self._device_ui_factory is not None:
            ui = self._device_ui_factory(name, spec, self._bridge)
            if ui is not None:
                return ui
        ui = _TemplateBodyUI(name, spec=spec, bridge=self._bridge)
        # t59：无声明占位由模板面板自身处理（"适配器未声明参数能力"），页面不重复添加
        return ui

    def _on_open_window(self, name: str) -> None:
        """打开旧版独立窗口（AWG/VSG 启动器块动作，设计 §6）。

        sim 模式：不实例化独立窗口（Null 兜底，打印提示）；真机走
        gui.registry.get_window 工厂取窗口类并实例化。
        """
        from gui.registry import get_window, WINDOWS
        # 设备名 → WINDOWS 逻辑名映射（内置启动器块）
        window_key = self._launcher_window_key(name)
        if window_key is None:
            print(f"[DevicePage] {name}: 无对应独立窗口条目（WINDOWS）")
            return
        if os.environ.get("SIM_MODE", "1") == "1":
            print(f"[DevicePage] sim 模式：不实例化独立窗口 {window_key}（{name}）")
            return
        try:
            window_cls = get_window(window_key)
            win = window_cls(parent=self)
            win.show()
        except Exception as exc:
            print(f"[DevicePage] 打开窗口 {window_key} 失败: {exc}")

    @staticmethod
    def _launcher_window_key(name: str) -> Optional[str]:
        """设备名 → gui.registry.WINDOWS 逻辑名（launcher 打开窗口用）。

        VSG 三型号、AWGGenerator 均有对应窗口条目；无则 None。
        """
        mapping = {
            "AWGGenerator": "AWG_with_Siglent",
            "VSG_SinolinkSLVS44A": "VSG_SinolinkSLVS44A",
            "VSG_RohdeSchwarz_SMM100A": "VSG_SMM100A",
            "VSG_KSWVSG02": "VSG_KSWVSG02",
        }
        return mapping.get(name)

    def _assemble_block(self, name: str, block: BlockWidget, ui: Any,
                        spec: Any, builtin: bool, module_name: str) -> None:
        """装配块：body 挂进内容区 + 信号接线（含实验锁状态同步）。"""
        block.add_content_widget(ui)
        block.set_ui_module(getattr(ui, "__class__", object).__module__)
        block.actionRequested.connect(
            lambda act, n=name: self._on_block_action(n, act)
        )
        block.promptReconnect.connect(self.promptReconnect)
        # t71：header 拖动 → 页面发起 QDrag（拖拽重排）
        block.dragStarted.connect(self._start_block_drag)
        # P3b：实验运行中菜单置灰同步
        running = self._experiment_running()
        block.indicator.set_actions_locked(bool(running))

    # ------------------------------------------------------------------
    # P3b：实验守卫（删除/断连/重连统一拒绝）
    # ------------------------------------------------------------------
    def set_experiment_running(self, running: bool) -> None:
        """实验运行状态注入（P4 主窗口接线 performMeasurement）。

        running=True → 所有块指示灯菜单置灰；动作处理层再经守卫拒绝（双保险）。
        """
        self._experiment_running = (lambda: True) if running else (lambda: False)
        for _name, block in self._ordered:
            block.indicator.set_actions_locked(bool(running))

    def _guard_reject(self, key: str, action: str) -> bool:
        """实验运行守卫：guard 回调或 bridge.is_locked() 任一为真 → 拒绝动作。

        返回 True=已拒绝（调用方应中止）；False=放行。
        """
        if self._experiment_running():
            self._show_error(f"实验运行中，禁止{action}设备「{key}」（请先停止实验）")
            return True
        is_locked = getattr(self._bridge, "is_locked", None)
        if callable(is_locked) and is_locked():
            self._show_error(f"设备页被锁定（实验运行中），禁止{action}「{key}」")
            return True
        return False

    # ------------------------------------------------------------------
    # 热加载全流程（P2a）
    # ------------------------------------------------------------------
    def _on_hot_load_requested(self) -> None:
        """加号 → QFileDialog 选 py → 加载 → 建块 → 重排。"""
        result = DynamicModuleLoader.user_load_dialog(self)
        if not result.ok:
            if result.error != "UserCancelled":
                self._show_error(f"加载失败：{result.reason or result.error}")
            return
        self._install_loaded(result, file_path="")

    def install_ui_file(self, file_path: str,
                        expected_class: Optional[str] = None) -> bool:
        """程序化热加载入口（冒烟/脚本用）：加载 py → 建块 → 重排。

        返回 True=安装成功；False=失败（原因已打印/上报）。
        """
        result = DynamicModuleLoader.load_py_file(file_path, expected_class)
        if not result.ok:
            self._show_error(f"加载失败：{result.reason or result.error}")
            return False
        return self._install_loaded(result, file_path=file_path)

    def _install_loaded(self, result: LoadResult, file_path: str) -> bool:
        """把已加载的模块安装为设备块（注册 → 建块 → 插网格 → 重排）。"""
        cls = result.cls_obj
        if cls is None:
            self._show_error("模块中未找到设备 UI 类（文件名推断失败，请命名 <设备名>DeviceUI）")
            return False

        # 设备 key：类声明 device_key 优先；否则按模块名推断
        key = getattr(cls, "device_key", "") or self._infer_key_from_module(result.module_name)
        if not key:
            self._show_error("无法确定设备 key（请设置类属性 device_key）")
            return False

        # 替换语义：同 key 已存在 → 先卸载旧块
        # （同文件替换时跳过模块 unload——新模块与旧模块同名，unload 会误删刚加载的新模块；
        #   不同文件替换则在此后显式卸载旧模块）
        old_module_name = ""
        existing = self._registry.get(key)
        if existing is not None:
            old_module_name = existing.module_name
            self._remove_block(key, confirm=False, unload_module=False)

        # 建块 + 实例化 body（约定构造签名同 DeviceUIBase）
        spec = self._specs.get(key)
        block = BlockWidget(key)
        body = DynamicModuleLoader.create_instance(
            cls, key, spec=spec, bridge=self._bridge, parent_block=block,
        )
        if body is None:
            block.deleteLater()
            self._show_error(f"实例化 {cls.__name__} 失败（构造签名需兼容 "
                             f"(device_name, spec=, bridge=, parent_block=)）")
            return False

        # 新模块重新入 sys.modules（替换路径旧同名模块已被摘除，此处重新断言）
        if result.module is not None:
            import sys as _sys
            _sys.modules[result.module_name] = result.module
        # 不同文件替换：清理旧模块（sys.modules 无残留）
        if old_module_name and old_module_name != result.module_name:
            DynamicModuleLoader.unload(old_module_name)

        self._assemble_block(key, block, body, spec=spec,
                             builtin=False, module_name=result.module_name)
        self._registry.add(LimbEntry(
            key=key, block=block, body=body,
            module_name=result.module_name, file_path=file_path,
            spec=spec, builtin=False,
        ))
        self.relayout()
        self._update_count()
        self.limbInstalled.emit(key)
        return True

    @staticmethod
    def _infer_key_from_module(module_name: str) -> str:
        """从动态模块名推断设备 key（_dynamic_{stem}_{hash} → stem）。"""
        parts = module_name.split("_dynamic_")
        if len(parts) >= 2:
            stem = parts[-1]
            # 去掉尾部 hash（最后一段 8 位 hex）
            tail = stem.rsplit("_", 1)
            if len(tail) == 2 and len(tail[1]) == 8 and tail[1].isalnum():
                stem = tail[0]
            return stem
        return ""

    # ------------------------------------------------------------------
    # t87 S2：设备整包热加载（adapter + 说明书 → 不重启生效）
    # ------------------------------------------------------------------
    def hot_reload_package(self, file_path: str) -> bool:
        """热重载设备包（devices/adapters/<stem>.py）并刷新受影响块。

        守卫双保险：UI 实验锁 + bridge.set_locked（manager 内查）。
        失败（AST/约束/替换）由 manager 回滚旧代，本方法仅提示。
        """
        if self._experiment_running():
            self._show_error("实验运行中，禁止重新加载设备包（请先停止实验）")
            return False
        from bridge.device_hotload import reload_adapter_package
        res = reload_adapter_package(file_path, bridge=self._bridge)
        if not res.ok:
            self._show_error(f"设备包重载失败（已保持旧代）：{res.detail}")
            return False
        for name in list(res.swapped) + list(res.detached):
            self.refresh_block_body(name)
        self.refresh_once()
        print(f"[DevicePage] {res.detail}")
        self.packageReloaded.emit(list(res.swapped))
        return True

    def refresh_block_body(self, name: str) -> bool:
        """按当前桥接适配器重建块 body（参数行/说明书即时更新）。

        块容器/指示灯/拖拽/菜单接线保持不变——仅换内容区 body：
        旧 body 走热更新协议拆除（disconnect_signals→shutdown），新 body 经
        _make_body 重建（模板页从新代 _PARAMS 派生；launcher 保持 launcher）。
        """
        entry = self._registry.get(name)
        if entry is None:
            return False
        old_body = entry.body
        new_body = self._make_body(name, entry.spec)
        entry.block.remove_content_widget(old_body)
        for method in ("disconnect_signals", "shutdown"):
            fn = getattr(old_body, method, None)
            if callable(fn):
                try:
                    fn()
                except Exception as exc:
                    print(f"[DevicePage] {name}.{method}() 失败: {exc}")
        entry.block.add_content_widget(new_body)
        entry.block.set_ui_module(getattr(new_body, "__class__", object).__module__)
        entry.body = new_body
        return True

    # ------------------------------------------------------------------
    # 指示灯操作接线（P3b）：断连/重连/删除
    # ------------------------------------------------------------------
    def _on_block_action(self, key: str, action: str) -> None:
        """块指示灯菜单动作分发（P3b 接线 bridge P3a API）。

        'delete'     → 删除/卸载肢体（§3.3）
        'disconnect' → detach_adapter（热卸载适配器，保留块；本地标记 disconnected）
        'reconnect'  → bridge.reconnect（适配器在位）或重装配（removed 后经工厂重建）
        'retry'      → unknown 态重试 ≈ 重连（UI 重载由 P2 加号流程承担）
        """
        # t89 S3：independent 型设备无 bridge 适配器——断连/重连/删除无意义，护栏忽略
        from devices.independent import is_independent
        if is_independent(key):
            print(f"[DevicePage][S3] independent 设备 {key} 不支持断连/重连/删除")
            return
        if self._guard_reject(key, {"delete": "删除", "disconnect": "断连",
                                    "reconnect": "重连", "retry": "重连"}.get(action, action)):
            return
        if action == "delete":
            self._remove_block(key, confirm=True)
        elif action == "disconnect":
            self._do_disconnect(key)
        elif action in ("reconnect", "retry"):
            self._do_reconnect(key)
        else:
            self.actionRequested.emit(key, action)  # 未识别动作转发

    def _do_disconnect(self, key: str) -> bool:
        """断连：bridge.detach_adapter（热卸载适配器，保留 LimbSpec 与块，可重连）。

        成功 → 本地标记 disconnected（refresh 覆盖灯态为"已断连"灰红+角标）。
        """
        if self._guard_reject(key, "断连"):
            return False
        bridge = self._bridge
        detach = getattr(bridge, "detach_adapter", None)
        if detach is None:
            self._show_error(f"bridge 未提供 detach_adapter（P3a 未就绪）")
            return False
        try:
            ok, msg = detach(key)
        except Exception as exc:
            self._show_error(f"断连 {key} 失败: {exc}")
            return False
        if not ok:
            self._show_error(f"断连 {key} 失败: {msg}")
            return False
        self._disconnected.add(key)
        self.refresh_once()
        self.actionRequested.emit(key, "disconnect")
        return True

    def _do_reconnect(self, key: str) -> bool:
        """重连：bridge.reconnect（适配器在位）；removed 后经工厂重建 + attach + open。

        成功 → 清除本地断连标记 → refresh（单块 failed/disconnected→connected 自动展开，§2.4/N1）。
        """
        if self._guard_reject(key, "重连"):
            return False
        bridge = self._bridge
        ok, msg = True, ""
        reconnect = getattr(bridge, "reconnect", None)
        if reconnect is not None:
            try:
                ok, msg = reconnect(key)
            except Exception as exc:
                ok, msg = False, str(exc)
        if not ok:
            # 适配器已卸载（断连/删除路径）：重装配（spec → 工厂重建 → attach → open）
            ok, msg = self._reattach_adapter(key)
        if not ok:
            self._show_error(f"重连 {key} 失败: {msg}")
            self.refresh_once()
            return False
        self._disconnected.discard(key)
        self.refresh_once()
        self.actionRequested.emit(key, "reconnect")
        return True

    def _reattach_adapter(self, key: str) -> tuple:
        """按 DeviceSpec 重建并装配适配器（detach 后重连路径，P3b）。

        复用 _AdapterFactory 的登记/推断/kwargs 逻辑，避免页面重复实现。
        返回 (True, "") 或 (False, 错误信息)。
        """
        spec = self._specs.get(key)
        if spec is None:
            return False, f"重装配 {key}: 无 DeviceSpec"
        try:
            from bridge.core import _AdapterFactory
            entry = _AdapterFactory._REGISTRY.get(spec.engine_name)
            if entry:
                adapter_cls, extra_kwargs = entry
                kwargs = {**extra_kwargs, **_AdapterFactory._build_kwargs(spec)}
            else:
                adapter_cls = _AdapterFactory._infer_class(spec)
                kwargs = _AdapterFactory._build_kwargs(spec)
            if adapter_cls is None:
                return False, f"重装配 {key}: 无适配器类可重建"
            # t73 F1：_ADAPTER_PARAM_FILTER 已删除——统一构造签名吞掉多余字段
        except Exception as exc:
            return False, f"重装配 {key}: 工厂解析失败 {exc}"
        attach = getattr(self._bridge, "attach_adapter", None)
        if attach is None:
            return False, "bridge 未提供 attach_adapter（P3a 未就绪）"
        try:
            ok, msg = attach(key, adapter_cls, **kwargs)
        except Exception as exc:
            return False, f"attach_adapter({key}) 异常: {exc}"
        if not ok:
            return False, msg
        # 装配后打开连接（sim 下 stub open 成功）
        try:
            self._bridge.open(key)
        except Exception as exc:
            return False, f"open({key}) 失败: {exc}"
        return True, ""

    def _remove_block(self, key: str, confirm: bool = True,
                      unload_module: bool = True) -> bool:
        """卸载设备块（设计 §3.3）：确认 → 实验守卫 → detach → UI 拆除 → 块表移除 → 模块清理 → 重排。

        unload_module=False：替换路径（同文件替换时新模块与旧模块同名，模块
        清理交给 _install_loaded 在装新后处理）。
        返回 True=已卸载；False=被拒绝（实验运行中/用户取消）。
        """
        entry = self._registry.get(key)
        if entry is None:
            return False

        # ① 实验运行中拒绝删除（P2a 护栏，设计 §2.4 规则 3 / §3.5）
        if self._experiment_running():
            self._show_error("实验运行中，禁止删除设备（请先停止实验）")
            return False

        # ② 确认对话框（仅可视 GUI 环境；offscreen/脚本模式 confirm=True 视为拒绝）
        if confirm:
            if not self.isVisible():
                return False
            ret = QtWidgets.QMessageBox.question(
                self, "删除设备",
                f"确定删除设备「{key}」？（将卸载其 UI 代码）",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            )
            if ret != QtWidgets.QMessageBox.Yes:
                return False

        # ③ bridge 卸载（若已装配；P3 提供 detach_adapter，此处容错）
        bridge = self._bridge
        detach = getattr(bridge, "detach_adapter", None)
        if detach is not None:
            try:
                detach(key)
            except Exception as exc:
                print(f"[DevicePage] detach_adapter({key}) 失败: {exc}")

        # ④ UI 两阶段拆除（热更新协议）
        body = entry.body
        for method in ("disconnect_signals", "shutdown"):
            fn = getattr(body, method, None)
            if callable(fn):
                try:
                    fn()
                except Exception as exc:
                    print(f"[DevicePage] {key}.{method}() 失败: {exc}")
        entry.block.deleteLater()

        # ⑤ 块表移除 + 模块清理（sys.modules 无残留）
        self._registry.remove(key)
        if unload_module and entry.module_name:
            DynamicModuleLoader.unload(entry.module_name)

        self.relayout()
        self._update_count()
        self.limbRemoved.emit(key)
        return True

    # ------------------------------------------------------------------
    # 状态轮询（2s，只读 status 缓存；折叠块也更新灯色——P1-1/§4.2）
    # ------------------------------------------------------------------
    def _start_timer(self) -> None:
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.refresh_once)
        self._timer.start(self._refresh_ms)

    def refresh_once(self) -> None:
        try:
            states = self._bridge.status()
        except Exception as exc:
            print(f"[DevicePage] status() 失败: {exc}")
            states = {}

        for key, entry in self._registry.items():
            block = entry.block
            # P3b：用户主动断连的设备覆盖灯态为 disconnected（bridge 对 removed 返回 failed 语义）
            if key in self._disconnected:
                block.set_device_state("disconnected")
                continue
            st = states.get(key)
            if st is None:
                block.set_device_state("unknown")
                continue
            if getattr(st, "connected", False):
                block.set_device_state("connected")
            elif getattr(st, "last_error", ""):
                block.set_device_state("failed", last_error=st.last_error)
            else:
                block.set_device_state("disconnected")

        # t89 S3：independent 型设备状态探测（只读：TCP 端口/未配置占位）
        from devices.independent import status_probe, status_text
        for name, block in self._independent_blocks:
            state = status_probe(name)
            block.set_device_state(
                "connected" if state == "running"
                else ("disconnected" if state == "stopped" else "unknown"))
            body = self._independent_body(name)
            if body is not None:
                body.set_status_text(status_text(name, state))

        self._update_count()

    def _independent_body(self, name: str) -> Optional[Any]:
        for n, block in self._independent_blocks:
            if n == name:
                return getattr(block, "content_widget", None).layout() is not None and next(
                    (c for c in block.content_widget.findChildren(IndependentUI)), None)
        return None

    def _on_open_independent_program(self, name: str) -> None:
        """「打开程序」：sim 下不真启动（记日志）；真机 subprocess 启动外部程序。"""
        from devices.independent import launch_command
        cmd = launch_command(name)
        if os.environ.get("SIM_MODE", "1") == "1":
            print(f"[DevicePage][S3] sim：不真启动外部程序 {name}（cmd={cmd}）")
            return
        if not cmd:
            print(f"[DevicePage][S3] {name} 未配置启动命令")
            return
        try:
            import subprocess
            subprocess.Popen(cmd)
            print(f"[DevicePage][S3] 已启动 {name}: {' '.join(cmd)}")
        except Exception as exc:
            self._show_error(f"启动 {name} 失败: {exc}")

    # ------------------------------------------------------------------
    # 网格重排（动态列数，数据驱动，不硬编码位置）
    # ------------------------------------------------------------------
    def _grid_order(self) -> List[Tuple[str, BlockWidget]]:
        """网格显示顺序：自定义序（t71）或 registry 默认序。

        自定义序中未提及的新设备（热加载/新增）追加尾部（保持 registry 序）。
        """
        reg_order = self._ordered
        if not self._display_order:
            return reg_order
        by_key = dict(reg_order)
        ordered = [(k, by_key[k]) for k in self._display_order if k in by_key]
        seen = {k for k, _ in ordered}
        ordered += [(k, b) for k, b in reg_order if k not in seen]
        return ordered

    def _grid_names(self) -> List[str]:
        return [k for k, _ in self._grid_order()]

    def relayout(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)

        width = self.scroll.viewport().width() or 900
        cols = max(1, width // (BLOCK_MIN_WIDTH + self._grid.spacing()))
        # P4b 布局打磨：列数上限封顶（防块过窄；宽屏 >6 列时列宽加宽而非缩块）
        cols = min(cols, MAX_GRID_COLS)
        self._cols = cols
        # t89 S3：independent 入口块追加在 registry 设备之后（不参与拖拽显示序）
        ordered = list(self._grid_order()) + list(self._independent_blocks)
        for idx, item in enumerate(ordered):
            block = item[1]
            row, col = divmod(idx, cols)
            self._grid.addWidget(block, row, col)
        for c in range(cols):
            self._grid.setColumnStretch(c, 1)

    # ------------------------------------------------------------------
    # t71 拖拽重排 + 位置记忆（显示序，QSettings 持久化）
    # ------------------------------------------------------------------
    _DISPLAY_ORDER_KEY = "display_order"
    _BLOCK_MIME = "application/x-controller-block"

    def _load_display_order(self) -> None:
        """从 QSettings 恢复自定义显示序（仅保留现存设备；新设备尾部追加）。"""
        try:
            settings = _SETTINGS_FACTORY()
            raw = settings.value(self._DISPLAY_ORDER_KEY, None)
            if not raw:
                return
            names = json.loads(raw) if isinstance(raw, str) else list(raw)
            valid = [n for n in names if n in self._registry]
            self._display_order = valid if valid else None
            if self._display_order:
                self.relayout()
        except Exception as exc:
            print(f"[DevicePage] 恢复显示顺序失败: {exc}")
            self._display_order = None

    def _save_display_order(self) -> None:
        settings = _SETTINGS_FACTORY()
        settings.setValue(self._DISPLAY_ORDER_KEY,
                          json.dumps(self._display_order or []))

    def set_custom_order(self, ordered_names: List[str]) -> bool:
        """设置自定义显示顺序（拖拽落位/程序调用）；持久化 + 重排。

        只改显示排列，不改设备身份/registry 逻辑顺序（红线 3）。
        """
        known = list(self._registry.keys())
        valid = [n for n in ordered_names if n in known]
        seen = set(valid)
        valid += [n for n in known if n not in seen]  # 未提及设备追加尾部
        self._display_order = valid
        self._save_display_order()
        self.relayout()
        self._update_count()
        return True

    def move_block(self, key: str, target_index: int) -> bool:
        """拖拽落位：把块移动到显示序的 target_index 处（0=最前）。"""
        names = self._grid_names()
        if key not in names:
            return False
        names.remove(key)
        target_index = max(0, min(int(target_index), len(names)))
        names.insert(target_index, key)
        return self.set_custom_order(names)

    def restore_default_order(self) -> None:
        """恢复默认顺序（registry 序）；清除 QSettings 记录。"""
        self._display_order = None
        try:
            settings = _SETTINGS_FACTORY()
            settings.remove(self._DISPLAY_ORDER_KEY)
        except Exception:
            pass
        self.relayout()
        self._update_count()

    # ── 拖拽交互（QDrag 视觉反馈；offscreen 不可真拖——冒烟直接调 API）──

    def _start_block_drag(self, name: str) -> None:
        """块 header 拖动发起 QDrag（MIME 携带设备名）。"""
        drag = QtGui.QDrag(self)
        mime = QtCore.QMimeData()
        mime.setData(self._BLOCK_MIME, name.encode("utf-8"))
        drag.setMimeData(mime)
        pm = QtGui.QPixmap(120, 40)
        pm.fill(QtCore.Qt.transparent)
        drag.setPixmap(pm)
        drag.setHotSpot(QtCore.QPoint(60, 20))
        drag.exec_(QtCore.Qt.MoveAction)

    def _drop_key(self, event) -> Optional[str]:
        mime = event.mimeData()
        if mime is None or not mime.hasFormat(self._BLOCK_MIME):
            return None
        try:
            return bytes(mime.data(self._BLOCK_MIME)).decode("utf-8")
        except Exception:
            return None

    def _find_block_at(self, pos: QtCore.QPoint) -> Optional[str]:
        """按容器坐标找命中的块（几何命中）。"""
        for name, block in self._grid_order():
            if block.geometry().contains(pos):
                return name
        return None

    def _set_drop_highlight(self, name: Optional[str]) -> None:
        for n, block in self._grid_order():
            block._header.setStyleSheet(
                "background: rgba(33,150,243,0.28);"
                if n == name else "")
        # 高亮后补 hover 基础样式（避免覆盖 _apply_enabled 语义）
        for n, block in self._grid_order():
            if n != name and block._header.styleSheet() == "":
                block._header.setStyleSheet("")

    def _on_container_drag_enter(self, event) -> None:
        if self._drop_key(event) is not None:
            event.acceptProposedAction()

    def _on_container_drag_move(self, event) -> None:
        key = self._drop_key(event)
        if key is None:
            return
        target = self._find_block_at(event.pos())
        self._set_drop_highlight(target if target != key else None)
        event.acceptProposedAction()

    def _on_container_drag_leave(self, event) -> None:
        self._set_drop_highlight(None)

    def _on_container_drop(self, event) -> None:
        key = self._drop_key(event)
        if key is None:
            return
        target = self._find_block_at(event.pos())
        self._set_drop_highlight(None)
        if target is None or target == key:
            event.acceptProposedAction()
            return
        names = self._grid_names()
        target_index = names.index(target)
        if names.index(key) < target_index:
            target_index -= 1  # 移除源后目标索引前移
        self.move_block(key, target_index)
        event.acceptProposedAction()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_grid"):
            self.relayout()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if hasattr(self, "_grid"):
            self.relayout()

    # ------------------------------------------------------------------
    # 批量操作 / 计数
    # ------------------------------------------------------------------
    def collapse_all(self) -> None:
        for _name, block in self._ordered:
            block.set_expanded(False)

    def expand_all(self) -> None:
        for _name, block in self._ordered:
            block.set_expanded(True)

    def _update_count(self) -> None:
        counter = {"connected": 0, "failed": 0, "disconnected": 0,
                   "unknown": 0, "connecting": 0}
        for _name, block in self._ordered:
            state = block.indicator.state()
            counter[state] = counter.get(state, 0) + 1
        self.lbl_count.setText(
            f"{len(self._registry)} 台 · "
            f"🟢{counter['connected']} 🔴{counter['failed']} "
            f"⏻{counter['disconnected']} ⚪{counter['unknown']}"
        )

    def _show_error(self, message: str) -> None:
        """错误提示（GUI 可视环境弹框；offscreen/脚本模式仅打印，避免模态阻塞）。"""
        print(f"[DevicePage] {message}")
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return
        if not self.isVisible():
            return
        try:
            QtWidgets.QMessageBox.warning(self, "设备页", message)
        except Exception:
            pass  # 无显示环境不弹框

    # ------------------------------------------------------------------
    # t86 S1：设备参数快照 保存/载入（页面级入口）
    # ------------------------------------------------------------------
    def save_parameters(self, path: Any = None) -> Path:
        """保存全部设备参数快照（各 body save_snapshot 聚合 → JSON v2）。"""
        from gui.param_persistence import save_snapshot, default_snapshot_dir
        devices: Dict[str, Dict[str, Any]] = {}
        for name in self._registry.keys():
            body = self.body(name)
            snap = getattr(body, "save_snapshot", None)
            if not callable(snap):
                continue
            try:
                dev_snap = snap()
            except Exception as exc:
                print(f"[DevicePage] save_snapshot({name}) 失败: {exc}")
                continue
            for dev, params in (dev_snap or {}).items():
                devices.setdefault(dev, {}).update(params)
        path = path or (default_snapshot_dir() / "device_page_snapshots.json")
        return save_snapshot(devices, path)

    def load_parameters(self, path: Any) -> List[str]:
        """从快照文件载入设备参数（各 body load_snapshot，display 通道不触发 set）。"""
        from gui.param_persistence import load_snapshot
        devices, _unused = load_snapshot(path)
        unrecognized: List[str] = []
        for name in self._registry.keys():
            body = self.body(name)
            load = getattr(body, "load_snapshot", None)
            if not callable(load):
                continue
            try:
                unrecognized.extend(load(devices))
            except Exception as exc:
                print(f"[DevicePage] load_snapshot({name}) 失败: {exc}")
        self._update_count()
        return unrecognized

    def _on_save_params_clicked(self) -> None:
        from gui.param_persistence import default_snapshot_dir
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self.save_parameters()   # 脚本模式：默认路径直接存
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "保存设备配置", str(default_snapshot_dir()), "JSON (*.json)")
        if path:
            self.save_parameters(path)

    def _on_load_params_clicked(self) -> None:
        from gui.param_persistence import default_snapshot_dir
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self._show_error("载入配置需指定文件（offscreen 下请用 load_parameters(path)）")
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "载入设备配置", str(default_snapshot_dir()), "JSON (*.json);;所有文件 (*)")
        if path:
            unrecognized = self.load_parameters(path)
            if unrecognized:
                self._show_error(f"未识别参数（已跳过）: {unrecognized[:5]}{'…' if len(unrecognized) > 5 else ''}")

    def closeEvent(self, event):  # noqa: N802
        if hasattr(self, "_timer"):
            self._timer.stop()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# 独立自测（offscreen；完整 sim 验证由 tools/gui_block_grid_smoke.py 驱动）
# ---------------------------------------------------------------------------

def _self_test() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("SIM_MODE", "1")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    try:
        from sim import sim_bootstrap
        sim_bootstrap.enable_wiring_all(force=True)
    except Exception as exc:
        print(f"[self-test] sim_bootstrap 启用失败: {exc}")

    from bridge.core import get_bridge
    bridge = get_bridge(sim_mode=True)
    try:
        bridge.open()
    except Exception:
        pass

    page = DevicePage(bridge=bridge)
    n = len(page._registry)
    print(f"设备块数量: {n}")
    assert n == 32, f"应为 32 块，实际 {n}"
    assert all(b.is_collapsed() for _k, b in page._ordered), "首次装配应全部折叠（N1）"
    print("=== DevicePage offscreen 自测通过 ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(_self_test())
