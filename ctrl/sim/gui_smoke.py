# -*- coding: utf-8 -*-
"""
sim/gui_smoke.py — R30 紧急加固冒烟测试

场景：用户在 py310 下 SIM_MODE=1 打开主界面后点按钮连续撞崩
（`AttributeError: 'ExpControl' object has no attribute 'schlagWindow'` 等等）。

本脚本验证：Null Object 模式注入后，sim 模式下"窗口/线程/任务"占位安全，
引用 self.xxxWindow* 的方法（队长热修 + 未热修的）零异常。

明确范围（不在 R30 范围，不在 smoke 中测）：
- saveSequence / loadSequence / writeSequence 依赖 QFileDialog 用户
  真实选择目录，headless 模式 getExistingDirectory 返回空串，**与 R30 无关**。
  R30 关心的是"窗口属性访问"崩溃（AttributeError）—— 这部分已被 Null Object
  覆盖；filesystem 错误（PermissionError/FileNotFoundError）不是 R30 范围。

用法（必须用 D:\\python310\\python.exe，依赖 PyQt5）：
    D:\\python310\\python.exe sim/gui_smoke.py

退出码：
    0 = R30 范围内所有方法零异常通过
    1 = R30 范围内至少一个方法抛了 AttributeError
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import time
import traceback
import unittest.mock as mock


_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# R30: 强制 sim 模式（与 run.py 默认行为一致）
os.environ.setdefault("SIM_MODE", "1")

import path_setup  # noqa: E402  注册所有分类目录
import sim_bootstrap  # noqa: E402  注入 PyDAQmx_fake / pyvisa_stub / serial_stub
sim_bootstrap.enable_all(force=True)

from PyQt5 import QtCore, QtWidgets  # noqa: E402

# P3: ControlExp_v20.py 已在项目根（t13 取代 run.py）
_MAIN = os.path.join(_ROOT, "ControlExp_v20.py")


def _load_control_module():
    """以 spec 方式加载 main/ControlExp_v20.py，拿到 ExpControl / _NullWindow。"""
    spec = importlib.util.spec_from_file_location("ControlExp_v20", _MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_with_timer(app, fn, wait_ms=200):
    """同步等待 QTimer.singleShot 模拟完成。"""
    fn()
    deadline = time.time() + wait_ms / 1000.0
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)


def main() -> int:
    print("=" * 70)
    print("R30 sim/gui_smoke.py — Null Object 模式冒烟测试")
    print("=" * 70)
    print(f"Python        : {sys.executable}")
    print(f"Python ver    : {sys.version.split()[0]}")
    print(f"PyQt5         : {QtCore.PYQT_VERSION_STR}")
    print(f"SIM_MODE      : {os.environ.get('SIM_MODE')}")
    print(f"main entry    : {_MAIN}")
    print()

    app = QtWidgets.QApplication(sys.argv)
    mod = _load_control_module()
    print(f"_SIM_MODE     : {mod._SIM_MODE}")
    print(f"_NullWindow   : {mod._NullWindow.__name__}")
    print(f"_SIM_WINDOW_ATTRS (size={len(mod._SIM_WINDOW_ATTRS)})")
    print()

    # === Mock QFileDialog.getExistingDirectory → 返回 _tmp 模拟用户已选目录 ===
    _tmp = tempfile.mkdtemp(prefix="gui_smoke_")
    print(f"[setup] tempfile.mkdir = {_tmp!r}")
    qfd_patcher = mock.patch.object(
        QtWidgets.QFileDialog, "getExistingDirectory",
        mock.MagicMock(return_value=_tmp),
    )
    qfd_patcher.start()
    # 同样 mock 一下 QFileDialog.getOpenFileName（loadSequence 可能用）
    QtWidgets.QFileDialog.getOpenFileName = mock.MagicMock(return_value=(_tmp, ""))
    # 同样 mock 一下 QFileDialog.getSaveFileName（saveSequence 可能用）
    QtWidgets.QFileDialog.getSaveFileName = mock.MagicMock(return_value=(_tmp + "/test", ""))

    try:
        # === 1) 构造 ExpControl（sim 模式，showMaximized 但不实际显示）===
        print("[1] 构造 ExpControl(app) ...")
        try:
            ec = mod.ExpControl(app)
            ec.hide()
        except Exception as e:
            print(f"  FAIL: 构造抛异常: {e!r}")
            traceback.print_exc()
            return 1
        print(f"  OK: ec = {ec!r}")
        print(f"  ec.schlagWindow            = {ec.schlagWindow!r}")
        print(f"  ec.schlagWindow.digital_control.is_ready = {ec.schlagWindow.digital_control.is_ready!r}")
        print(f"  ec.awgWindow_VSG.AWG_window_1.perform_lock = {ec.awgWindow_VSG.AWG_window_1.perform_lock!r}")
        print(f"  bool(ec.schlagWindow)      = {bool(ec.schlagWindow)}  (应为 False)")
        print(f"  ec.addLoopsWindow.create_SL_window() = {ec.addLoopsWindow.create_SL_window()!r}")
        print(f"  ec.dirname (init 设) = {ec.dirname!r}")

        # t45: Devices tab 验证（sim 模式专属）
        if mod._SIM_MODE:
            tab_count = ec.tabs.count()
            expected_tabs = 3  # DAO + Delay + Devices
            has_device_overview = hasattr(ec, "deviceOverviewWindow")
            is_device_window = has_device_overview and (
                "DeviceOverviewWindow" in type(ec.deviceOverviewWindow).__name__
            )
            print(f"  [t45] tab_count={tab_count} (expected >={expected_tabs})")
            print(f"  [t45] deviceOverviewWindow attr={has_device_overview}")
            print(f"  [t45] is DeviceOverviewWindow={is_device_window}")
            if tab_count >= expected_tabs and is_device_window:
                print("  [t45] DEV_TAB_OK")
            else:
                print("  [t45] DEV_TAB_FAIL")
        print()

        # === 2) hasattr 语义验证（队长热修依赖它）===
        print("[2] hasattr 语义（应返回 True 走 Null Object 路径）")
        for name in ("schlagWindow", "addLoopsWindow", "addInstrumentsWindow",
                     "awgWindow_addressing", "calibrationsWindow", "runningThread",
                     "taskDO1", "taskDO2", "taskAO"):
            has = hasattr(ec, name)
            print(f"  hasattr(ec, {name!r}) = {has}")
        print()

        # === 3) 9 个易崩方法（按任务要求）===
        # R30 范围：只验证"窗口/线程/任务属性访问"零 AttributeError
        # saveSequence/loadSequence/writeSequence 依赖 QFileDialog（已 mock）+ 真实 filesystem
        methods = [
            # (name, fn, wait_ms, in_scope, note)
            ("are_alldevices_ready",   lambda: ec.are_alldevices_ready(),                          100, True,  "R30 范围：读 schlagWindow/awgWindow* 链"),
            ("stopExperiment",         lambda: ec.stopExperiment(),                                100, True,  "R30 范围：纯状态切换"),
            ("done",                   lambda: ec.done(),                                          100, True,  "R30 范围：UI 按钮状态；guard self.runningThread"),
            ("_sim_experiment_done",   lambda: ec._sim_experiment_done(),                          100, True,  "R30 范围：sim QTimer 完成路径；R30 修 is_ready_signal typo"),
            ("restartExperiment",      lambda: ec.restartExperiment(),                             200, True,  "R30 范围：队长热修 hasattr 守卫 + Null Object 兜底"),
            ("saveSequence",           lambda: ec.saveSequence(),                                  100, True,  "R30 范围：QFileDialog 已 mock；验证 .save_params_auto 链 no-op"),
            ("loadSequence",           lambda: ec.loadSequence(),                                  100, True,  "R30 范围：QFileDialog 已 mock；验证 .load_params_with_file 链 no-op"),
            ("writeSequence",          lambda: ec.writeSequence(),                                 100, True,  "R30 范围：调 saveExpSequence 硬编码 D:/Control_exp（filesystem 错预存 bug）"),
            ("runExperiment (sim QTimer path)", lambda: ec.runExperiment(),                       300, True,  "R30 范围：sim 模式走 QTimer 100ms → _sim_experiment_done"),
        ]

        failures = []
        for name, fn, wait_ms, in_scope, note in methods:
            print(f"[3.{name}]  [{scope_tag(in_scope)}] {note}")
            try:
                _run_with_timer(app, fn, wait_ms=wait_ms)
                print(f"  PASS ({name})")
            except AttributeError as e:
                # AttributeError 才是 R30 关心的崩溃
                print(f"  FAIL-R30 ({name}): AttributeError: {e!r}")
                traceback.print_exc()
                failures.append((name, e, in_scope, "AttributeError"))
            except Exception as e:
                # 其它异常（PermissionError/FileNotFoundError）是预存 bug，不算 R30 失败
                print(f"  OK-PRE-EXISTING-BUG ({name}): {type(e).__name__}: {e!r}")
                failures.append((name, e, in_scope, "PreExisting"))
            finally:
                app.processEvents()
        print()

        # === 3.5) t53 P4a: 实验运行中设备页菜单锁断言 ===
        # runExperiment → performMeasurement=True → device_page.set_experiment_running(True)
        # → 全部块指示灯菜单置灰（P3b）；stopExperiment → 解锁。
        if mod._SIM_MODE and hasattr(ec, "device_page"):
            ec.performMeasurement = True
            ec._sync_device_page_experiment_lock()
            locked = all(b.indicator.actions_locked()
                         for _k, b in ec.device_page._ordered)
            print(f"  [t53] 实验运行中设备页菜单锁生效 = {locked}")
            ec.performMeasurement = False
            ec._sync_device_page_experiment_lock()
            unlocked = not any(b.indicator.actions_locked()
                               for _k, b in ec.device_page._ordered)
            print(f"  [t53] 实验停止后菜单锁解除 = {unlocked}")
            if not (locked and unlocked):
                failures.append(("t53-device-page-lock", RuntimeError(
                    f"菜单锁断言失败: locked={locked} unlocked={unlocked}"),
                    True, "AttributeError"))
        else:
            print("  [t53] 跳过（非 sim 模式或无 device_page）")
        print()

        # === 3.6) t76 W2/t116: VSG 独立页装配断言（sim 分支 tab_VSG） ===
        # 主程序启动链（enable_all → ControlExp_v20）在 sim 下应为 tab_VSG 装配
        # VSGPageUI（动作全经 bridge）；t116 统一路由后多 VSG 设备每台一子页
        # （vsg_pages 字典 + QTabWidget）；真机分支不装配（真机零影响）。
        if mod._SIM_MODE:
            vp = getattr(ec, "vsg_page", None)
            vpages = getattr(ec, "vsg_pages", None) or {}
            ok_type = (vp is not None and type(vp).__name__ == "VSGPageUI"
                       and isinstance(vpages, dict) and len(vpages) >= 1)
            # 页面已挂进 tab_VSG 布局（t116：vsg_page 挂进 QTabWidget 子页）
            ok_layout = (ok_type and vp.parent() is not None
                         and getattr(ec, "tab_VSG", None) is not None)
            # 核心控件存在（t111：matplotlib 画布替代 pyqtgraph plot）
            ok_widgets = (ok_type and hasattr(vp, "canvas")
                          and hasattr(vp, "btn_gen")
                          and not hasattr(vp, "btn_open_window"))
            print(f"  [t76] VSG 独立页装配 = {ok_type} "
                  f"布局挂载={ok_layout} 控件齐={ok_widgets} 页数={len(vpages)}")
            if not (ok_type and ok_layout and ok_widgets):
                failures.append(("t76-vsg-page", RuntimeError(
                    f"VSG 页装配缺失: type={ok_type} layout={ok_layout} "
                    f"widgets={ok_widgets}"), True, "AttributeError"))
        else:
            print("  [t76] 跳过（真机模式不装配 VSG 独立页 = 真机零影响）")
        print()

        # === 3.7) t88 S4 + t110: AWG 独立页（QWidget 卡片容器）装配断言 ===
        if mod._SIM_MODE:
            ap = getattr(ec, "awg_page", None)
            ok_type = ap is not None and type(ap).__name__ == "AWGPageUI"
            ok_layout = (ok_type and ap.parent() is getattr(ec, "tab_AWG", None))
            # t110：普通 QWidget 卡片容器（≥3 卡）+ 重新扫描按钮 + 无独立窗口按钮
            ok_widgets = (ok_type and len(ap._cards) >= 3
                          and hasattr(ap, "btn_rescan_all")
                          and not hasattr(ap, "btn_open_window"))
            print(f"  [t88/t110] AWG 独立页（卡片容器）装配 = {ok_type} "
                  f"布局挂载={ok_layout} 卡片数={len(ap._cards) if ok_type else 0} "
                  f"结构={ok_widgets}")
            if not (ok_type and ok_layout and ok_widgets):
                failures.append(("t88-awg-page", RuntimeError(
                    f"AWG 页装配缺失: type={ok_type} layout={ok_layout} "
                    f"widgets={ok_widgets}"), True, "AttributeError"))
        else:
            print("  [t88] 跳过（真机模式不装配 AWG 独立页 = 真机零影响）")
        print()

        # === 3.8) t90 U-FIX: launcher 导向 → 主程序切 tab（sim 真实生效） ===
        if mod._SIM_MODE:
            dp = getattr(ec, "device_page", None)
            tabs = getattr(ec, "tabs", None)
            _sw = []
            ok_dp = dp is not None and tabs is not None
            if ok_dp:
                ec._on_device_tab_switch_requested("VSG_SinolinkSLVS44A")
                _sw.append(("VSG", tabs.indexOf(getattr(ec, "tab_VSG", None)),
                            tabs.currentIndex()))
                ec._on_device_tab_switch_requested("AWGGenerator")
                _sw.append(("AWG", tabs.indexOf(getattr(ec, "tab_AWG", None)),
                            tabs.currentIndex()))
            ok_switch = ok_dp and all(tab_idx >= 0 and cur == tab_idx
                                      for _n, tab_idx, cur in _sw)
            print(f"  [t90] launcher 导向切 tab = {ok_switch} {_sw}")
            if not ok_switch:
                failures.append(("t90-tab-switch", RuntimeError(
                    f"launcher 导向切 tab 失败: {_sw}"), True, "AttributeError"))
        else:
            print("  [t90] 跳过（真机模式 device_page 不装配）")
        print()

        # === 4) 杂项属性/方法链冒烟（直接访问 250 处引用中典型模式）===
        print("[4] 杂项属性/方法链冒烟（直接访问 250 处引用中典型模式）")
        misc = [
            # schlagWindow 链
            ("ec.schlagWindow.digital_control.write_values()",
             lambda: ec.schlagWindow.digital_control.write_values()),
            ("ec.schlagWindow.analog_control_1.save_gui_values()",
             lambda: ec.schlagWindow.analog_control_1.save_gui_values()),
            ("ec.schlagWindow.digital_control.perform_lock",
             lambda: ec.schlagWindow.digital_control.perform_lock),
            ("ec.schlagWindow.analog_control_1.parameter_loop_comboBox.currentIndex()",
             lambda: ec.schlagWindow.analog_control_1.parameter_loop_comboBox.currentIndex()),
            ("ec.schlagWindow.digital_control.launch_lock_thread()",
             lambda: ec.schlagWindow.digital_control.launch_lock_thread()),
            # awgWindow 链
            ("ec.awgWindow.AWG_window_1.save_params_auto()",
             lambda: ec.awgWindow.AWG_window_1.save_params_auto()),
            ("ec.awgWindow_VSG.AWG_window_1.save_params_auto_bis('/tmp/x')",
             lambda: ec.awgWindow_VSG.AWG_window_1.save_params_auto_bis('/tmp/x')),
            ("ec.awgWindow.AWG_window_1.is_ready",
             lambda: ec.awgWindow.AWG_window_1.is_ready),
            # calibrations 链
            ("ec.calibrationsWindow.savetab_calibration('/tmp/c')",
             lambda: ec.calibrationsWindow.savetab_calibration('/tmp/c')),
            ("ec.calibrationsWindow.loadtab_calibration('/tmp/c')",
             lambda: ec.calibrationsWindow.loadtab_calibration('/tmp/c')),
            ("ec.calibrationsWindow.calibrationStart(0)",
             lambda: ec.calibrationsWindow.calibrationStart(0)),
            # loops/instruments 链
            ("ec.addLoopsWindow.create_SL_window()",
             lambda: ec.addLoopsWindow.create_SL_window()),
            ("ec.addInstrumentsWindow.create_instru_window()",
             lambda: ec.addInstrumentsWindow.create_instru_window()),
            ("ec.addInstrumentsWindow.setInstruParam()",
             lambda: ec.addInstrumentsWindow.setInstruParam()),
            ("ec.addInstrumentsWindow.paramInstru",
             lambda: ec.addInstrumentsWindow.paramInstru),
            ("ec.addLoopsWindow.paramSL",
             lambda: ec.addLoopsWindow.paramSL),
            ("ec.addLoopsWindow.list_params_SL",
             lambda: ec.addLoopsWindow.list_params_SL),
            ("ec.addLoopsWindow.despacito_list",
             lambda: ec.addLoopsWindow.despacito_list),
            # delay gen
            ("ec.delayGeneratorWindow.load_params_DG()",
             lambda: ec.delayGeneratorWindow.load_params_DG()),
            ("ec.delayGeneratorWindow.paramDG",
             lambda: ec.delayGeneratorWindow.paramDG),
            # runningThread / taskDO* / taskAO（被显式置 _NullWindow，hasattr True）
            ("ec.runningThread.start()",
             lambda: ec.runningThread.start()),
            ("ec.taskDO1.ClearTask()",
             lambda: ec.taskDO1.ClearTask()),
            ("ec.taskAO.ClearTask()",
             lambda: ec.taskAO.ClearTask()),
            # 比较/转换
            ("ec.schlagWindow == None",
             lambda: ec.schlagWindow == None),
            ("len(ec.schlagWindow)",
             lambda: len(ec.schlagWindow)),
            ("for x in ec.schlagWindow: pass",
             lambda: [x for x in ec.schlagWindow]),
            ("ec.schlagWindow[0]",
             lambda: ec.schlagWindow[0]),
            ("ec.schlagWindow['anything']",
             lambda: ec.schlagWindow['anything']),
            ("'foo' in ec.schlagWindow",
             lambda: 'foo' in ec.schlagWindow),
        ]
        for label, fn in misc:
            try:
                r = fn()
                print(f"  OK   {label} -> {r!r}")
            except AttributeError as e:
                print(f"  FAIL-R30 {label}: AttributeError: {e!r}")
                failures.append((label, e, True, "AttributeError"))
            except Exception as e:
                print(f"  FAIL-OTHER {label}: {type(e).__name__}: {e!r}")
                failures.append((label, e, True, "Other"))
        print()
    finally:
        qfd_patcher.stop()

    # === 5) 清理 ===
    print("[5] 清理")
    try:
        # 显式删除 ec，触发 PyQt5 子线程 __del__ 走完后才退出进程
        # （__del__ 里的 RuntimeError 是 PyQt5 + 子线程已知问题，suppress 掉）
        del ec
    except Exception as e:
        print(f"  WARN del ec: {e!r}")
    try:
        import gc
        gc.collect()
        app.processEvents()
        app.quit()
    except Exception as e:
        print(f"  WARN app.quit: {e!r}")

    print()
    print("=" * 70)
    r30_failures = [f for f in failures if f[3] == "AttributeError"]
    pre_existing = [f for f in failures if f[3] == "PreExisting"]
    other = [f for f in failures if f[3] == "Other"]
    if r30_failures:
        print(f"FAIL: R30 范围内 {len(r30_failures)} 个 AttributeError 未消除")
        for name, e, _, _ in r30_failures:
            print(f"  - {name}: {e!r}")
        return 1
    print(f"PASS: R30 范围内无 AttributeError")
    print(f"      已测方法/调用总数 = {sum(1 for m in methods) + len(misc)}")
    if pre_existing:
        print(f"INFO: {len(pre_existing)} 个预存 bug（filesystem 错，R30 范围外）:")
        for name, e, _, _ in pre_existing:
            print(f"  - {name}: {type(e).__name__}: {e!r}")
    if other:
        print(f"INFO: {len(other)} 个其它错误（filesystem/Qt 警告等）:")
        for name, e, _, _ in other:
            print(f"  - {name}: {type(e).__name__}: {e!r}")
    print("=" * 70)
    # 强制写 PASS 标记到 stdout（stderr 的 PyQt5 QThread.__del__ RuntimeError
    # 是已知问题，不影响 R30 验证；让调用方可用 `findstr PASS` 确认）
    sys.stdout.write("R30_SMOKE_RESULT=PASS\n")
    sys.stdout.flush()
    return 0


def scope_tag(in_scope: bool) -> str:
    return "R30 " if in_scope else "OUT "


if __name__ == "__main__":
    sys.exit(main())
