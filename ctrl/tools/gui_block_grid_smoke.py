# -*- coding: utf-8 -*-
"""
tools/gui_block_grid_smoke.py — 设备页组装 sim 集成验证（t48）

在 sim 模式（stub wiring + get_bridge）下渲染设备页，断言（块数动态对比
registry，不硬编码——新增设备无需改这里）：
  1. 全部块生成（registry 顺序）
  2. 首次装配全部折叠（N1 批量例外），折叠后 header 高度一致（行内对齐基础）
  3. 指示灯状态由 bridge.status() 缓存驱动（无异常；connected/failed/unknown 均在合法集合）
  4. 展开渲染参数表不崩（connected 块可展开，body 参数行 > 0）
  5. 加号按钮存在且 addRequested 信号可触发
  6. 2s 轮询 tick 一次不崩；重新折叠/重排不崩

输出：BLOCK_GRID_SMOKE_RESULT=PASS（失败 exit 1 + FAIL 明细）

用法：py -3.10 tools/gui_block_grid_smoke.py
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SIM_MODE", "1")

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# 必须在 import PyQt5 / bridge 之前启用 sim wiring（与 verifier/driver.py 同款）
from ctrl.sim import sim_bootstrap  # noqa: E402
sim_bootstrap.enable_wiring_all(force=True)

from PyQt5 import QtWidgets  # noqa: E402

from ctrl.bridge.core import get_bridge  # noqa: E402
from ctrl.bridge.spec import load_specs  # noqa: E402
from ctrl.gui.device_page import DevicePage  # noqa: E402

PASS = []


def check(name: str, cond: bool):
    PASS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), name)


# t49 热加载冒烟用临时设备 UI 模块源码（写入临时目录后动态加载）
TEMP_UI_SRC = '''# -*- coding: utf-8 -*-
"""t49 冒烟临时设备 UI 模块（热加载用例）。"""
from PyQt5 import QtWidgets
from ctrl.gui.base_device_ui import DeviceUIBase


class DemoDeviceUI(DeviceUIBase):
    """热加载演示 UI：自定义 body（build_custom 覆写点）。"""

    device_key = "DemoDevice"

    def build_custom(self):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.addWidget(QtWidgets.QLabel("热加载演示 UI"))
        return w
'''


def main() -> int:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    bridge = get_bridge(sim_mode=True)
    try:
        bridge.open()
    except Exception:
        pass  # sim 下部分设备 open 失败可接受（stub 兜底）

    specs = load_specs()
    check("registry 设备数 > 0", len(specs) > 0)

    page = DevicePage(bridge=bridge, specs=specs, refresh_ms=2000)

    # ── 1. 全部块生成（registry 顺序，块数动态对比不硬编码） ──
    n_blocks = len(page._blocks)
    check("设备块生成 == registry 设备数", n_blocks == len(specs))
    order_ok = list(page._blocks.keys()) == list(specs.keys())
    check("块顺序 = registry 顺序", order_ok)

    # ── 2. 首次装配全部折叠（N1）+ header 高度一致 ──
    check("首次装配全部折叠（N1）", all(b.is_collapsed() for _k, b in page._ordered))
    header_heights = {b._header.height() for _k, b in page._ordered}
    check("header 高度一致（全部块同高）", len(header_heights) == 1 and header_heights.pop() >= 28)

    # ── 3. 指示灯状态合法（bridge.status() 缓存驱动，无异常） ──
    states = bridge.status()
    valid = {"connected", "failed", "disconnected", "unknown", "connecting"}
    all_states_ok = all(b.indicator.state() in valid for _k, b in page._ordered)
    check("指示灯状态均在合法集合", all_states_ok)
    connected = sum(1 for _k, b in page._ordered if b.indicator.state() == "connected")
    print(f"    分布: connected={connected}  failed={sum(1 for _k,b in page._ordered if b.indicator.state()=='failed')}  unknown={sum(1 for _k,b in page._ordered if b.indicator.state()=='unknown')}")
    check("存在 connected 块（sim stub 装配成功）", connected > 0)

    # ── 4. 展开渲染参数表不崩 ──
    expanded = 0
    for _k, block in page._ordered:
        if block.set_expanded(True):
            expanded += 1
    check("connected 块可展开", expanded > 0)
    # 展开块 body 渲染不崩（P4b 起 launcher 块 = LauncherUI 无 _body_widget，
    # 属合法形态；模板块须有 _body_widget）
    bodies_ok = True
    rows_gt0 = 0
    for name, block in page._ordered:
        if block.is_collapsed():
            continue
        body = page.body(name)
        if body is None:
            bodies_ok = False
            break
        from ctrl.gui.widgets.launcher_ui import LauncherUI
        if isinstance(body, LauncherUI):
            continue  # launcher 块：合法 body（打开窗口按钮+快捷参数行）
        if getattr(body, "_body_widget", None) is None:
            bodies_ok = False
            break
        rows = len(getattr(body, "_param_rows", []) or [])
        if rows > 0:
            rows_gt0 += 1
    check("展开块 body 渲染不崩（模板有 body widget / launcher 合法）", bodies_ok)
    # t59：参数行数 = 适配器声明数（零兜底）——有声明设备行>0，无声明设备空表+占位
    from ctrl.gui.base_device_ui import DeviceUIBase as _DUIBase
    declared_ok = 0
    for _n in page._registry.keys():
        _b = page.body(_n)
        if isinstance(_b, _DUIBase) and _b._probe_adapter_params():
            declared_ok += 1
    check(f"参数行 > 0 的块数 = 有声明设备数（{declared_ok}）", rows_gt0 == declared_ok)
    # t59 事实基线：18 台有声明；10 台无声明（NI_DAQ/DG535×2/PulseStreamer/电极矩阵=特殊自定义
    # UI 域；RamanModAWG IP TBD、AWG_Vx/y/z VISA、synchroArduino=适配器未装配）→ 空表+占位，不猜
    check(f"有声明设备数 ≥ 15（实际 {declared_ok}）", declared_ok >= 15)

    # ── 5. 加号按钮 + 接线（t49：点击会弹 QFileDialog，offscreen 不可交互；
    #        改为断言 addRequested 已连接到热加载入口，对话框路径由 GUI 承担）──
    check("加号按钮存在", page.context_button is not None)
    receivers = page.context_button.receivers(page.context_button.addRequested)
    check("加号 addRequested 已接线（热加载入口）", receivers > 0)

    # ── 6. 轮询 tick + 折叠/重排不崩 ──
    page.refresh_once()
    page.collapse_all()
    page.relayout()
    grid_count = page._grid.count()
    check("网格重排后块数 == registry+independent", grid_count == len(specs) + len(page._independent_blocks))
    check("折叠后 body 隐藏", all(not b.content_widget.isVisible() for _k, b in page._ordered))

    # ── 7. 热加载全流程（P2a）：载入 → 建块 → 替换 → 删除卸载 ──
    import shutil as _shutil
    tmpdir = os.path.join(_ROOT, "_t49_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    demo_py = os.path.join(tmpdir, "DemoDevice_ui.py")
    with open(demo_py, "w", encoding="utf-8") as f:
        f.write(TEMP_UI_SRC)

    # 7a. 载入 → 建块 → 插网格（网格总数 = registry + independent）
    _ind_n = len(page._independent_blocks)
    ok_install = page.install_ui_file(demo_py, "DemoDeviceUI")
    check("热加载安装成功", ok_install)
    check("热加载块已注册", "DemoDevice" in page._registry)
    check("热加载块网格插入（registry+1+independent 块）",
          page._grid.count() == len(specs) + 1 + _ind_n)
    body0 = page.body("DemoDevice")
    check("热加载 body 为自定义 UI 类",
          body0 is not None and body0.__class__.__name__ == "DemoDeviceUI")
    mod_name0 = page._registry.get("DemoDevice").module_name
    check("热加载模块已入 sys.modules", mod_name0 in sys.modules)

    # 7b. 替换（同 py 再加载 → 先卸载旧块再装新）
    ok_again = page.install_ui_file(demo_py, "DemoDeviceUI")
    check("替换安装成功", ok_again)
    check("替换后仅 1 个 DemoDevice 块",
          len([k for k in page._registry.keys() if k == "DemoDevice"]) == 1)
    check("替换后网格仍 registry+1+independent 块",
          page._grid.count() == len(specs) + 1 + _ind_n)
    body1 = page.body("DemoDevice")
    check("替换后 body 为新实例", body1 is not body0)
    check("替换后新模块仍在 sys.modules", mod_name0 in sys.modules)

    # 7c. 实验运行中删除被拒（护栏）
    page._experiment_running = lambda: True
    check("实验运行中删除被拒", page._remove_block("DemoDevice", confirm=False) is False)
    page._experiment_running = lambda: False

    # 7d. 删除 → 卸载 → sys.modules 无残留
    check("删除卸载成功", page._remove_block("DemoDevice", confirm=False) is True)
    check("删除后块表移除", "DemoDevice" not in page._registry)
    check("删除后网格回 registry+independent 块",
          page._grid.count() == len(specs) + _ind_n)
    check("删除后 sys.modules 无残留", mod_name0 not in sys.modules)

    # 清理临时目录
    _shutil.rmtree(tmpdir, ignore_errors=True)

    # ── 8. P3b 指示灯操作接线：断连 → 折叠禁用 → 重连 → 展开可编辑 ──
    # 目标选"工厂可重建"的 connected 设备（NI_DAQ 等特殊设备 engine 无适配器类，不可重建）
    from ctrl.bridge.core import _AdapterFactory as _AF
    conn_names = [
        k for k, b in page._ordered
        if b.indicator.state() == "connected"
        and _AF._REGISTRY.get(page._specs[k].engine_name) is not None
    ]
    check("存在工厂可重建的 connected 设备用于 P3 用例", len(conn_names) > 0)
    target = conn_names[0]

    # 8a. 断连（detach_adapter + 本地 disconnected 标记）
    ok_disc = page._do_disconnect(target)
    check("断连成功（detach_adapter）", ok_disc)
    check("断连后块灯态 disconnected", page.block(target).indicator.state() == "disconnected")
    check("断连后块折叠且禁用",
          page.block(target).is_collapsed() and not page.block(target).content_widget.isEnabled())
    st_det = bridge.status().get(target)
    check("bridge 侧设备已卸载（connected=False）",
          st_det is not None and not st_det.connected)

    # 8b. 重连（removed → 工厂重建 + attach + open）
    ok_rec = page._do_reconnect(target)
    check("重连成功（重装配路径）", ok_rec)
    check("重连后块灯态 connected", page.block(target).indicator.state() == "connected")
    check("重连后单块自动展开（§2.4/N1）", not page.block(target).is_collapsed())
    check("重连后 body 可编辑", page.block(target).content_widget.isEnabled())

    # 8c. 实验守卫：菜单置灰 + 断连/重连/删除被拒
    page.set_experiment_running(True)
    check("守卫下指示灯菜单置灰", page.block(target).indicator.actions_locked())
    check("守卫下断连被拒", page._do_disconnect(target) is False)
    check("守卫下重连被拒", page._do_reconnect(target) is False)
    check("守卫下删除被拒", page._remove_block(target, confirm=False) is False)
    page.set_experiment_running(False)
    check("解除守卫后菜单恢复", not page.block(target).indicator.actions_locked())
    check("恢复后设备仍 connected", page.block(target).indicator.state() == "connected")

    # ── 9. P4b AWG/VSG 特殊启动器块（设计 §6，蓝图 #7 例外） ──
    from ctrl.gui.device_page import is_launcher_device
    from ctrl.gui.widgets.launcher_ui import LauncherUI

    launcher_names = [k for k in specs.keys() if is_launcher_device(k, specs[k])]
    # t116：统一路由按 kind=complex——VSG_KSWVSG02 未登记（legacy）→ simple→模板，
    # 不再 launcher；launcher = 10 AWG 中在 registry 的 + 2 VSG 中在 registry 的 = 7
    check("launcher 设备判定（统一路由 complex=7）", len(launcher_names) == 7)
    check("launcher 集合正确",
          set(launcher_names) == {"VSG_SinolinkSLVS44A", "VSG_RohdeSchwarz_SMM100A",
                                  "AWGGenerator",
                                  "AWG_Vx", "AWG_Vy", "AWG_Vz", "RamanModAWG"})

    # launcher 块 body 为 LauncherUI（非模板参数表）
    launcher_ok = all(
        isinstance(page.body(n), LauncherUI) for n in launcher_names
    )
    check("launcher 块 body 均为 LauncherUI", launcher_ok)

    # 非 launcher 设备（如 BlueEOM / AWG_electrodes 电极矩阵 / DemoSource）仍为模板参数表
    non_launcher = [k for k in specs.keys() if not is_launcher_device(k, specs[k])]
    check("非 launcher 设备存在（模板表主体）", len(non_launcher) == 26)
    templ_ok = all(
        page.body(n) is not None and not isinstance(page.body(n), LauncherUI)
        for n in non_launcher
    )
    check("非 launcher 块 body 非 LauncherUI（模板/自定义）", templ_ok)

    # t90 U-FIX：「前往独立页」按钮存在（launcher 主动作——导向 AWG/VSG tab）
    win_btn_ok = all(
        hasattr(page.body(n), "btn_open_tab")
        and page.body(n).btn_open_tab is not None
        for n in launcher_names
    )
    check("launcher 块含「前往独立页」按钮", win_btn_ok)

    # W3（t75）：launcher 块参数行数 = 0（纯入口按钮，不暴露任何参数）
    zero_param_ok = all(
        len(getattr(page.body(n), "_quick_rows", [])) == 0
        for n in launcher_names
    )
    check("launcher 参数行数 = 0（零参数纯入口）", zero_param_ok)

    # t90 U-FIX：点「前往独立页」→ 页面发 tabSwitchRequested（主程序切 tab，sim 真实生效）
    _tab_reqs = []
    page.tabSwitchRequested.connect(lambda d: _tab_reqs.append(d))
    page._on_launcher_tab_requested("VSG_SinolinkSLVS44A")
    page._on_launcher_tab_requested("AWGGenerator")
    check("launcher 导向 → tabSwitchRequested 携带正确设备",
          _tab_reqs == ["VSG_SinolinkSLVS44A", "AWGGenerator"])

    # 展开 launcher 块不崩（body 渲染）
    for n in launcher_names:
        page.block(n).set_expanded(True)
    check("launcher 块展开渲染不崩", all(
        not page.block(n).is_collapsed() for n in launcher_names
    ))

    # ── 10. P4b 布局打磨：列数上限封顶（宽屏 >MAX_GRID_COLS 时封顶） + t63 收紧凑终值 ──
    # t63 终值：BLOCK_MIN_WIDTH=80 / MAX_GRID_COLS=9（用户指定紧凑网格）。以下断言读常量不硬编码。
    from ctrl.gui.device_page import BLOCK_MIN_WIDTH as _BMW, MAX_GRID_COLS as _MGC
    page.scroll.resize(900, 600)
    page.relayout()
    narrow_cols = page._cols
    check("窄屏列数恢复（≥1）", narrow_cols >= 1)
    page.scroll.resize(4000, 800)
    page.relayout()
    wide_cols = page._cols
    check(f"极宽屏列数封顶 ≤ MAX_GRID_COLS={_MGC}", wide_cols <= _MGC)
    check("极宽屏列数 ≥ 1", wide_cols >= 1)
    check(f"宽屏列数 ≥ 窄屏（{wide_cols} ≥ {narrow_cols}）", wide_cols >= narrow_cols)

    # ── 11. t56 参数超量修复 + 两阶段提交（删"状态/设置/回读"列） ──
    # 11a. 参数行数（对照 device_parameter_scale 事实标准）
    blue = page.body("BlueEOM")
    blue_rows = {p for p, *_ in getattr(blue, "_param_rows", [])}
    check("BlueEOM 参数 =2（frequency/power）",
          len(blue_rows) == 2 and "frequency" in blue_rows and "power" in blue_rows)
    mw = page.body("MWGenerator_1")
    mw_rows = {p for p, *_ in getattr(mw, "_param_rows", [])}
    check("MWGenerator_1 参数 =1（frequency，别名 freq 去重）",
          len(mw_rows) == 1 and "frequency" in mw_rows and "freq" not in mw_rows)
    # t59：无声明设备 → 空表 + 占位（不猜参数）
    no_decl = [n for n in ("AWG_electrodes", "NI_DAQ", "synchroArduino")
               if n in page._registry]
    no_decl_rows_ok = all(len(getattr(page.body(n), "_param_rows", [])) == 0
                          for n in no_decl)
    check("无声明设备参数行 = 0（AWG_electrodes/NI_DAQ/synchroArduino）", no_decl_rows_ok)
    no_decl_placeholder_ok = all(
        page.body(n) is not None and getattr(page.body(n), "_body_widget", None) is not None
        and "未声明参数能力" in "".join(
            w.text() for w in page.body(n)._body_widget.findChildren(QtWidgets.QLabel))
        for n in no_decl
    )
    check("无声明设备显示占位（适配器未声明参数能力）", no_decl_placeholder_ok)
    # 11b. 无"设置/回读"按钮（模板行 = 参数名/值/单位 三要素）
    check("模板无「设置/回读」按钮", len(blue.findChildren(QtWidgets.QPushButton)) == 0)
    # 11c. 两阶段提交：触摸→黄 → 提交→绿（mock set 成功，确定性不依赖 sim stub I/O）
    freq_row = next(r for r in blue._param_rows if r[0] == "frequency")
    freq_widget, freq_container = freq_row[1], freq_row[3]
    reg = blue._registry
    _set_calls = []
    _orig_set = blue._bridge_set
    blue._bridge_set = lambda p, v: _set_calls.append((p, v))   # 成功 no-op（记录调用）
    freq_widget.setText("429.0")
    check("触摸→行黄（未提交）", "fff3cd" in (freq_container.styleSheet() or ""))
    freq_widget.returnPressed.emit()
    check("回车提交→行绿", "d4edda" in (freq_container.styleSheet() or ""))
    check("提交值经 bridge.set（frequency=429.0）",
          ("frequency", 429.0) in _set_calls)
    # 11d. mock 提交失败 → 红 + last_error
    def _boom(_p, _v):
        raise RuntimeError("mock 提交失败")
    blue._bridge_set = _boom
    freq_widget.setText("430.0")
    check("失败前触摸→黄", "fff3cd" in (freq_container.styleSheet() or ""))
    freq_widget.returnPressed.emit()
    check("提交失败→行红", "f8d7da" in (freq_container.styleSheet() or ""))
    check("红态 last_error 记录", bool(reg.last_error("BlueEOM.frequency")))
    # 11e. 恢复成功后 → 绿 + last_error 清除
    blue._bridge_set = lambda p, v: _set_calls.append((p, v))
    freq_widget.setText("431.0")
    freq_widget.returnPressed.emit()
    check("恢复后提交→绿", "d4edda" in (freq_container.styleSheet() or ""))
    check("成功提交清除 last_error", reg.last_error("BlueEOM.frequency") == "")
    blue._bridge_set = _orig_set   # 恢复真实 bridge set（后续刷新用）

    # 11f. t61：自动回读机制已删干净——展开/轮询 tick 仅刷灯色，参数控件值不被自动改写
    check("回读方法已删（body 无 refresh_values/_bridge_get，registry 无 load_readback）",
          not hasattr(blue, "refresh_values")
          and not hasattr(blue, "_bridge_get")
          and not hasattr(blue._registry, "load_readback"))
    _rb_get_calls = []
    _text_before = freq_widget.text()

    def _spy_get(dev, param, *a, **kw):
        _rb_get_calls.append((dev, param))
        return 999.0

    bridge.get = _spy_get   # 实例属性遮蔽单例方法：拦截一切潜在回读路径
    try:
        page.block("BlueEOM").set_expanded(True)
        page.refresh_once()  # 轮询 tick：只应刷灯色/计数
    finally:
        del bridge.get       # 撤除遮蔽，恢复类方法
    check("展开+轮询 tick 零参数回读（bridge.get 拦截器未触发）",
          len(_rb_get_calls) == 0)
    check("参数控件值不被轮询自动改写", freq_widget.text() == _text_before)
    check("轮询 tick 灯态仍合法刷新（P1-1 status 缓存只读）",
          page.block("BlueEOM").indicator.state() in
          {"connected", "failed", "disconnected", "unknown", "connecting"})
    blue._bridge_set = _orig_set   # 确保后续用例用真实 set

    # ── 12. t62：enable_all=全量后 sim 下 socket 设备走 stub 不抛 WinError ──
    # RamanEOM / TrapRF / Repump 为 socket 设备；enable_all（含 wiring）后
    # socket.create_connection 重定向本地 stub → bridge.set 应成功不抛
    # （修复 WinError 10053 根因：主程序 enable_all 现在自动含 wiring）。
    for _sock_dev in ("RamanEOM", "TrapRF", "Repump"):
        _ok_sock, _msg_sock = bridge.set(
            _sock_dev, "frequency", 6.8e9, raise_on_error=False,
        )
        check(f"sim 下 {_sock_dev} bridge.set 走 stub 不抛（{_msg_sock}）",
              _ok_sock is True)

    # ── 13. t71 拖拽重排 + 位置记忆（显示序，QSettings 持久化） ──
    import json as _json
    import tempfile as _tempfile
    from PyQt5 import QtCore as _QtCore, QtGui as _QtGui
    import ctrl.gui.device_page as _dp_mod
    _reg_names = list(page._registry.keys())
    check("默认显示序 = registry 序（首位一致）", page._grid_names()[0] == _reg_names[0])

    # 持久化验证：注入临时 ini 路径（本环境原生注册表写入不可用）
    _ini_path = os.path.join(_tempfile.mkdtemp(prefix="dp_order_"), "settings.ini")
    _orig_factory = _dp_mod._SETTINGS_FACTORY
    _dp_mod._SETTINGS_FACTORY = lambda: _QtCore.QSettings(
        _ini_path, _QtCore.QSettings.IniFormat)

    # 13a. 前 3 台逆序（真差异）→ 显示序与记录一致
    _first3 = _reg_names[:3]
    _swapped = list(reversed(_first3)) + _reg_names[3:]
    check("set_custom_order 生效", page.set_custom_order(_swapped) is True)
    check("网格显示序 == 记录（前 3 逆序）",
          page._grid_names()[:3] == list(reversed(_first3)))
    check("registry 逻辑序不变（身份序红线）",
          [k for k, _ in page._ordered][:3] == _first3)

    # 13b. move_block（拖拽落位 API）：把首位移到第 2 位
    _k0 = page._grid_names()[0]
    check("move_block 移到第 2 位",
          page.move_block(_k0, 1) is True and page._grid_names()[1] == _k0)

    # 13c. QSettings 持久化：新页面实例恢复自定义序（真实断言：自定义 ≠ registry 序）
    _saved = page._grid_names()
    check("自定义序确实不同于 registry 序", _saved != _reg_names)
    _page2 = DevicePage(bridge=bridge, specs=specs)
    check("新页面实例恢复自定义显示序（临时 ini 持久化）",
          _page2._grid_names()[:len(_saved)] == _saved)

    # 13d. 恢复默认顺序 → registry 序 + 设置清除
    _page2.restore_default_order()
    check("恢复默认顺序 = registry 序",
          _page2._grid_names() == list(_page2._registry.keys()))
    _page3 = DevicePage(bridge=bridge, specs=specs)
    check("恢复后新实例不再有自定义序",
          _page3._grid_names() == list(_page3._registry.keys()))
    _page2.close()
    _page3.close()

    # 13e. header 点击仍折叠 / 拖动不折叠（t71 交互语义）
    _b = page.block(_reg_names[0])
    _b.set_expanded(True)
    _b._on_header_press(_QtGui.QMouseEvent(
        _QtCore.QEvent.MouseButtonPress, _QtCore.QPoint(5, 5),
        _QtCore.Qt.LeftButton, _QtCore.Qt.LeftButton, _QtCore.Qt.NoModifier))
    _b._on_header_release(_QtGui.QMouseEvent(
        _QtCore.QEvent.MouseButtonRelease, _QtCore.QPoint(5, 5),
        _QtCore.Qt.LeftButton, _QtCore.Qt.LeftButton, _QtCore.Qt.NoModifier))
    check("header 点击（无拖动）仍折叠", _b.is_collapsed())
    _b2 = page.block(_reg_names[1])
    _b2.set_expanded(True)
    _b2._on_header_press(_QtGui.QMouseEvent(
        _QtCore.QEvent.MouseButtonPress, _QtCore.QPoint(5, 5),
        _QtCore.Qt.LeftButton, _QtCore.Qt.LeftButton, _QtCore.Qt.NoModifier))
    _b2._on_header_move(_QtGui.QMouseEvent(
        _QtCore.QEvent.MouseMove, _QtCore.QPoint(60, 5),
        _QtCore.Qt.NoButton, _QtCore.Qt.LeftButton, _QtCore.Qt.NoModifier))
    _b2._on_header_release(_QtGui.QMouseEvent(
        _QtCore.QEvent.MouseButtonRelease, _QtCore.QPoint(60, 5),
        _QtCore.Qt.LeftButton, _QtCore.Qt.LeftButton, _QtCore.Qt.NoModifier))
    check("header 拖动（超阈值）不触发折叠", not _b2.is_collapsed())
    _dp_mod._SETTINGS_FACTORY = _orig_factory  # 恢复生产工厂

    # ── 14. t86 S1 参数快照 保存/加载（说明书驱动 + 旧格式兼容） ──
    import json as _json2
    import tempfile as _tmp2
    from ctrl.gui.param_persistence import (convert_legacy_rows, save_snapshot,
                                       load_snapshot)
    # 14a. 保存→载入往返（设备级 + 页面级）
    _blue = page.body("BlueEOM")
    _snap = _blue.save_snapshot()
    check("14a save_snapshot 含 BlueEOM.frequency",
          "BlueEOM" in _snap and "frequency" in _snap["BlueEOM"])
    _blue.load_snapshot(_snap)
    _tmp2_dir = _tmp2.mkdtemp(prefix="dp_snap_")
    _snap_path = os.path.join(_tmp2_dir, "snap.json")
    page.save_parameters(_snap_path)
    check("14b save_parameters 文件存在", os.path.exists(_snap_path))
    check("14b load_parameters 无未识别", len(page.load_parameters(_snap_path)) == 0)
    _raw = _json2.load(open(_snap_path, encoding="utf-8"))
    check("14c schema_version=2", _raw.get("schema_version") == 2)
    # 14d. 旧 paramInstru 行 → v2（MHz→Hz / dBm 转换）
    _dev, _unrec = convert_legacy_rows(
        [("Blue Frequency", 100.0), ("Blue amplitude", -3.0), ("MW Generator 1", 300.0)])
    check("14d 旧格式转换 BlueEOM.frequency=1e8",
          _dev.get("BlueEOM", {}).get("frequency") == 1e8)
    check("14d 旧格式转换 BlueEOM.power=-3.0",
          _dev.get("BlueEOM", {}).get("power") == -3.0)
    check("14d 旧格式转换无未识别", len(_unrec) == 0)
    # 14e. 自定义页钩子可覆写（save_snapshot/load_snapshot）
    from ctrl.gui.base_device_ui import DeviceUIBase as _DUI2
    class _CustomSnap(_DUI2):
        skip_footer = True
        def save_snapshot(self):
            return {"CustomDev": {"custom_param": 42}}
        def load_snapshot(self, snap):
            return ["custom_param"] if snap.get("CustomDev", {}).get("custom_param") == 42 else []
    _cs = _CustomSnap("CustomDev", spec=specs.get("BlueEOM"), bridge=bridge)
    check("14e 自定义页 save_snapshot 覆写生效",
          _cs.save_snapshot().get("CustomDev", {}).get("custom_param") == 42)
    check("14e 自定义页 load_snapshot 覆写生效",
          _cs.load_snapshot(_cs.save_snapshot()) == ["custom_param"])
    # 14f. 工具条入口
    check("14f 保存配置按钮存在",
          page.btn_save_params is not None and "保存" in page.btn_save_params.text())
    check("14f 载入配置按钮存在",
          page.btn_load_params is not None and "载入" in page.btn_load_params.text())
    # 14g. 载入后两阶段提交正常
    _fw = _blue._param_rows[0][1]
    _fc = _blue._param_rows[0][3]
    _fw.setText("1.5e9")
    check("14g 载入后触摸→黄", "fff3cd" in (_fc.styleSheet() or ""))
    _fw.returnPressed.emit()
    check("14g 载入后提交→绿", "d4edda" in (_fc.styleSheet() or ""))

    # ── 15. t89 S3 independent 型设备入口块（Detector/trapCamera/SLM） ──
    from ctrl.devices.independent import INDEPENDENT_DEVICES as _IND, status_probe
    from ctrl.gui.widgets.independent_ui import IndependentUI as _IndUI
    _ind_names = [n for n, _ in page._independent_blocks]
    check("15a independent 块 3 个（Detector/trapCamera/SLM）",
          set(_ind_names) == {"Detector", "trapCamera", "SLM"})
    check("15b 不进 registry/bridge（非 socket 装配）",
          not any(n in page._registry for n in _ind_names))
    def _ind_body(n):
        _b = dict(page._independent_blocks)[n]
        return next((c for c in _b.content_widget.findChildren(_IndUI)), None)
    check("15c body 为 IndependentUI（状态文本+打开按钮）",
          all(isinstance(_ind_body(n), _IndUI)
              and _ind_body(n).btn_open_program is not None for n in _ind_names))
    check("15d kind=independent 声明生效",
          all(_IND[n].get("kind") == "independent" for n in _ind_names))
    check("15e Detector TCP 探测合法（running/stopped）",
          status_probe("Detector") in ("running", "stopped"))
    check("15e SLM 未配置状态源 → 灰占位",
          status_probe("SLM") == "unconfigured")
    page.refresh_once()
    check("15f SLM 状态文本=未配置状态源",
          "未配置" in _ind_body("SLM").lbl_status.text())
    check("15f SLM 灯态 unknown（灰）",
          dict(page._independent_blocks)["SLM"].indicator.state() == "unknown")
    import io as _io15, contextlib as _cl15
    _buf15 = _io15.StringIO()
    with _cl15.redirect_stdout(_buf15):
        page._on_open_independent_program("Detector")
    check("15g sim 打开程序只记日志不真启动", "不真启动" in _buf15.getvalue())
    _hits15 = []
    page.actionRequested.connect(lambda k, a: _hits15.append((k, a)))
    page._on_block_action("Detector", "disconnect")
    check("15h independent 断连护栏 no-op", len(_hits15) == 0)

    # ── 汇总 ──
    fails = [n for n, ok in PASS if not ok]
    print(f"\n=== {len(PASS) - len(fails)}/{len(PASS)} PASS ===")
    if fails:
        print("FAILED:", fails)
        print("BLOCK_GRID_SMOKE_RESULT=FAIL")
        return 1
    print("BLOCK_GRID_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
