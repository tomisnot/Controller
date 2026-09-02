"""
sim/adapter_smoke_demo_source.py — t117 DemoSource 新设备从零接入冒烟验证（SIM_MODE）

验证目标（devices/adapters/demo_source.py，docs/device_onboarding.md 配套）：
  1. sim 接线链：enable_all(force=True) 后，适配器经 socket.create_connection →
     wiring 重定向到本机 ScpiTCPServer，命令进入 sim.scpi_engine.Engine；
  2. 统一登记链：device_discovery 扫描即登记（DemoSource ∈ 工厂/registry）；
     device_kind == "simple"、device_page == "instruments"（统一路由正确）；
  3. 说明书驱动：_PARAMS 声明数 == 2、timing 参数 == ["frequency", "power"]、
     _param_meta 单表元信息正确（GUI 模板表数据源）；
  4. set/get 链路：set('frequency')/set('power') → 命令进引擎日志 matched=True、
     引擎状态 freq_hz/pow_dbm 正确、无 parse_error；get() 回读本地缓存；
  5. 生产路径：get_bridge(sim_mode=True).adapter('DemoSource') 真实装配
     → set 经 bridge 到引擎状态（非类默认构造直测）；
  6. 时序接入：experiment/timing_config.resolve_timing_entry("DemoSource:frequency")
     返回声明驱动元组（免 _PARAM_MAP / if-elif 手写）；
  7. 两阶段提交闭环：gui.param_registry.ParamRegistry（零 Qt 依赖）绑定
     write_fn → bridge.set → 引擎状态，触摸黄→提交绿 状态机完整；
  8. GUI 模板参数表（PyQt5 可用时）：DeviceUIBase 模板面板为 DemoSource
     生成 2 行参数表（与声明数一致）——py310 下真实渲染验证。

跑法（项目根）：
    python sim/adapter_smoke_demo_source.py
    （或 D:\\python310\\python.exe sim/adapter_smoke_demo_source.py）

成功输出末行：DEMO_SOURCE_SMOKE_RESULT=PASS
"""

from __future__ import annotations

import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# sim 模式
os.environ.setdefault("SIM_MODE", "1")
# GUI 段需要 offscreen（无显示器环境）
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
_FAILURES = []
_INFOS = []


def check(cond: bool, label: str, detail: str = "") -> None:
    mark = "PASS" if cond else "FAIL"
    line = f"[{mark}] {label}"
    if detail:
        line += f"  -- {detail}"
    print(line)
    if not cond:
        _FAILURES.append(label)


def info(label: str, detail: str = "") -> None:
    line = f"[info] {label}"
    if detail:
        line += f"  -- {detail}"
    print(line)
    _INFOS.append(label)


def close_enough(a: float, b: float, tol: float = 1e-6) -> bool:
    return math.isfinite(float(a)) and abs(float(a) - float(b)) <= tol


def last_write(log, prefix: str):
    hits = [e for e in log if e.get("kind") == "write"
            and str(e.get("cmd", "")).startswith(prefix)]
    return hits[-1] if hits else None


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 72)
    print("t117 DemoSource smoke test (SIM_MODE) — 新设备从零接入实证")
    print("=" * 72)

    # 1) 启用全部 sim 接线（主程序同款 enable_all 链）
    import sim_bootstrap
    result = sim_bootstrap.enable_all(force=True)
    check(all(result.values()), "sim_bootstrap.enable_all(force=True)",
          str(result))

    from ctrl.sim import wiring
    w = wiring.get_wiring()
    check(w is not None, "wiring installed")
    if w is None:
        print("DEMO_SOURCE_SMOKE_RESULT=FAIL")
        return 1
    eng = w.get_engine()

    # 引擎已注册 DemoSource（register_all_from_registry 从 registry 读 cmd_table）
    check(eng.has("DemoSource"), "engine 注册 DemoSource（cmd_table=demo_source）",
          f"names={[n for n in eng.names() if 'Demo' in n]}")

    # 2) 类默认构造（registry 地址兜底）
    from ctrl.devices.adapters.demo_source import DemoSourceAdapter

    check(DemoSourceAdapter.DEVICE_NAME == "DemoSource",
          "DEVICE_NAME == DemoSource")
    check(set(DemoSourceAdapter.DEVICE_NAMES) == {"DemoSource"},
          "DEVICE_NAMES 登记名", str(DemoSourceAdapter.DEVICE_NAMES))
    check(DemoSourceAdapter.DEVICE_META.get("kind") == "simple",
          "DEVICE_META.kind == simple（Instruments 模板表路由）")

    # 说明书单表：声明数 / 别名 / 单位 / timing
    declared = DemoSourceAdapter._declared_param_names()
    check(len(declared) == 2, "_PARAMS 声明数 == 2", f"declared={declared}")
    check(set(declared) == {"frequency", "power"},
          "声明名集合 == {frequency, power}")
    timing = DemoSourceAdapter._timing_params()
    check(set(timing) == {"frequency", "power"},
          "timing=True 参数 == {frequency, power}（时序声明驱动）",
          f"timing={timing}")
    pm_f = DemoSourceAdapter._param_meta("frequency")
    check(pm_f is not None and pm_f.get("unit") == "Hz"
          and pm_f.get("type") == "float" and pm_f.get("timing") is True,
          "_param_meta('frequency') 单表元信息正确", f"meta={pm_f}")

    adapter = DemoSourceAdapter()
    check(adapter._resolve_param("freq") == "frequency"
          and adapter._resolve_param("pow") == "power",
          "别名 freq/pow 解析正确")
    check(adapter.device_name == "DemoSource", "adapter.device_name")
    check(adapter.address == ("192.168.9.99", 5025),
          "adapter.address（registry 兜底）", f"got {adapter.address}")

    # 3) open → connected
    adapter.open()
    check(adapter.status().connected, "open -> connected")

    # 4) set frequency → 引擎状态/命令日志
    test_freq = 100.0e6
    adapter.set("frequency", test_freq)  # Hz
    log = eng.get_command_log("DemoSource")
    ef = last_write(log, "FREQ")
    expect_freq_cmd = f"FREQ {test_freq:.10g}Hz"
    check(ef is not None and ef.get("cmd") == expect_freq_cmd,
          f"set('frequency', {test_freq}) -> '{expect_freq_cmd}'",
          f"cmd={ef.get('cmd') if ef else None!r}")
    check(bool(ef and ef.get("matched") is True),
          "frequency 命令 matched=True",
          f"matched={ef.get('matched') if ef else None}")
    check(ef is not None and not ef.get("parse_error"),
          "frequency 命令无 parse_error",
          f"parse_error={ef.get('parse_error') if ef else None!r}")
    st = eng.get_state("DemoSource")
    check(close_enough(st.get("freq_hz", -1), test_freq),
          "引擎状态 freq_hz == 100MHz", f"state={st.get('freq_hz')!r}")

    # 5) set power → 引擎状态
    test_pow = -10.5
    adapter.set("power", test_pow)  # dBm
    log = eng.get_command_log("DemoSource")
    ep = last_write(log, "POW")
    expect_pow_cmd = f"POW {-10.5:.10g}dBm"
    check(ep is not None and ep.get("cmd") == expect_pow_cmd,
          f"set('power', {test_pow}) -> '{expect_pow_cmd}'",
          f"cmd={ep.get('cmd') if ep else None!r}")
    check(bool(ep and ep.get("matched") is True),
          "power 命令 matched=True",
          f"matched={ep.get('matched') if ep else None}")
    st = eng.get_state("DemoSource")
    check(close_enough(st.get("pow_dbm", -1), test_pow),
          "引擎状态 pow_dbm == -10.5dBm", f"state={st.get('pow_dbm')!r}")

    # 6) get() 回读（本地缓存）
    check(close_enough(adapter.get("frequency"), test_freq),
          "get('frequency') 缓存回读", f"got {adapter.get('frequency')}")
    check(close_enough(adapter.get("power"), test_pow),
          "get('power') 缓存回读", f"got {adapter.get('power')}")

    # 7) 别名
    adapter.set("freq", test_freq * 1.01)
    adapter.set("pow", test_pow * 1.01)
    check(close_enough(adapter.get("freq"), test_freq * 1.01),
          "别名 freq/pow 工作")
    st = eng.get_state("DemoSource")
    check(close_enough(st.get("freq_hz", -1), test_freq * 1.01),
          "别名 freq 也进引擎状态")

    # 8) 统一路由：device_kind / device_page
    from ctrl.bridge.device_discovery import device_kind, device_page, complex_devices
    check(device_kind("DemoSource") == "simple",
          "device_kind('DemoSource') == simple")
    check(device_page("DemoSource") == "instruments",
          "device_page('DemoSource') == instruments（模板参数表页）")
    check("DemoSource" not in complex_devices("awg")
          and "DemoSource" not in complex_devices("vsg"),
          "DemoSource 不进 AWG/VSG 独立页清单")

    # 9) 生产路径：bridge 真实装配（get_bridge → adapter → set → 引擎）
    print("-" * 72)
    print("production path: bridge 真实装配")
    from ctrl.bridge.core import get_bridge as _get_bridge
    from ctrl.bridge.core import _AdapterFactory, _prepopulate_factory
    _prepopulate_factory()
    check("DemoSource" in _AdapterFactory._REGISTRY,
          "工厂 _REGISTRY 含 DemoSource",
          f"cls={_AdapterFactory._REGISTRY.get('DemoSource')}")
    br = _get_bridge(sim_mode=True)
    try:
        br.open()
    except Exception as exc:  # noqa: BLE001
        info("bridge.open() partial failure tolerated", str(exc)[:80])

    ad = br.adapter("DemoSource")
    check(ad is not None, "bridge 装配 DemoSource adapter 存在")
    if ad is not None:
        p_freq = test_freq + 5.0e6
        ad.set("frequency", p_freq)
        log = eng.get_command_log("DemoSource")
        ep2 = last_write(log, "FREQ")
        expect_p = f"FREQ {p_freq:.10g}Hz"
        check(ep2 is not None and ep2.get("cmd") == expect_p,
              "生产路径 FRQ 命令形制 == 声明协议",
              f"got={ep2.get('cmd') if ep2 else None!r}")
        st = eng.get_state("DemoSource")
        check(close_enough(st.get("freq_hz", -1), p_freq),
              "生产路径频率进引擎状态 freq_hz", f"state={st.get('freq_hz')!r}")

    # 10) 时序接入：timing_config 直接名声明驱动识别
    print("-" * 72)
    print("timing 接入（experiment/timing_config.py）")
    from ctrl.experiment.timing_config import resolve_timing_entry
    r = resolve_timing_entry("DemoSource:frequency", br)
    check(r == ("DemoSource", "frequency", "", False),
          "resolve_timing_entry('DemoSource:frequency') 声明驱动",
          f"got={r!r}")
    r2 = resolve_timing_entry("DemoSource:power", br)
    check(r2 == ("DemoSource", "power", "", False),
          "resolve_timing_entry('DemoSource:power') 声明驱动",
          f"got={r2!r}")

    # 11) 两阶段提交闭环（ParamRegistry，零 Qt 依赖）
    print("-" * 72)
    print("两阶段提交闭环（gui/param_registry.ParamRegistry）")
    from ctrl.gui.param_registry import ParamRegistry

    class _FakeRow:
        """假行容器：模拟 QWidget.styleSheet（黄/绿/红断言用）。"""
        def __init__(self):
            self._ss = ""
        def setStyleSheet(self, ss):
            self._ss = ss
        def styleSheet(self):
            return self._ss

    class _FakeLineEdit:
        """假科学计数输入框：text/setText + textChanged/returnPressed 信号。"""
        def __init__(self, text="0.0"):
            self._text = text
            self._text_changed = []
            self._return_pressed = []
        def text(self):
            return self._text
        def setText(self, t):
            self._text = str(t)
            for cb in list(self._text_changed):
                cb()
        # 信号（模拟 Qt connect）
        @property
        def textChanged(self):
            return _FakeSignal(self._text_changed)
        @property
        def returnPressed(self):
            return _FakeSignal(self._return_pressed)

    class _FakeSignal:
        def __init__(self, cbs):
            self._cbs = cbs
        def connect(self, cb):
            self._cbs.append(cb)

    reg = ParamRegistry()
    row = _FakeRow()
    w = _FakeLineEdit("0.0")
    freq_key = "DemoSource.frequency"
    commits = []
    reg.bind_widget(
        freq_key, w, kind="scientific",
        write_fn=lambda v: (commits.append(v),
                            br.set("DemoSource", "frequency", v,
                                   raise_on_error=False)),
        highlight=row,
    )
    # 与 DeviceUIBase._seed_registry_baseline 同款：先播种提交基准（display 通道）
    reg.load(reg.collect(), suppress_after_write=True, tolerant=True)
    # 触摸 → 黄
    w.setText("123.0")
    check("fff3cd" in row.styleSheet(),
          "触摸 → 行黄（未提交）", row.styleSheet())
    # 提交 → 绿 + write_fn 经 bridge 到引擎
    reg.commit_pending()
    st = eng.get_state("DemoSource")
    check(close_enough(st.get("freq_hz", -1), 123.0),
          "两阶段提交 write_fn → bridge.set → 引擎状态 freq_hz==123MHz",
          f"state={st.get('freq_hz')!r}")
    check(close_enough(float(commits[-1]), 123.0),
          "write_fn 收到提交值 123.0", f"commits={commits}")
    check("d4edda" in row.styleSheet(),
          "提交成功 → 行绿", row.styleSheet())
    # 失败 → 红 + last_error
    def _boom(v):
        raise RuntimeError("mock 提交失败")
    reg2 = ParamRegistry()
    row2 = _FakeRow()
    w2 = _FakeLineEdit("0.0")
    reg2.bind_widget(freq_key, w2, kind="scientific",
                     write_fn=_boom, highlight=row2)
    reg2.load(reg2.collect(), suppress_after_write=True, tolerant=True)  # 播种基准
    w2.setText("999.0")
    reg2.commit_pending()
    check("f8d7da" in row2.styleSheet(),
          "提交失败 → 行红", row2.styleSheet())
    check(bool(reg2.last_error(freq_key)),
          "红态 last_error 记录", reg2.last_error(freq_key))

    # 12) GUI 模板参数表（PyQt5 可用时真实渲染；不可用则 SKIP 不判失败）
    print("-" * 72)
    print("GUI 模板参数表（PyQt5 可用时）")
    try:
        from PyQt5 import QtWidgets  # noqa: F401
        from ctrl.gui.base_device_ui import DeviceUIBase
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
        ui = DeviceUIBase("DemoSource", spec=None, bridge=br)
        rows = list(getattr(ui, "_param_rows", []) or [])
        row_names = [p for p, *_ in rows]
        check(len(rows) == 2 and set(row_names) == {"frequency", "power"},
              "DeviceUIBase 模板为 DemoSource 生成 2 行参数表（==声明数）",
              f"rows={row_names}")
        # 模板表单位列来自 _PARAMS 单表
        unit_freq = [u for p, _, u, _, _ in rows if p == "frequency"]
        check(unit_freq and unit_freq[0] == "Hz",
              "模板表 frequency 单位 == Hz（说明书单表）", f"units={unit_freq}")
        info("GUI 模板渲染验证完成")
    except ImportError:
        info("PyQt5 不可用，GUI 模板渲染段 SKIP（不判失败）")
    except Exception as exc:  # noqa: BLE001
        check(False, "GUI 模板参数表渲染", f"{type(exc).__name__}: {exc}")

    # 13) 汇总
    print("-" * 72)
    print(f"checks failed: {len(_FAILURES)} / infos: {len(_INFOS)}")
    es = eng.summary()
    info("engine summary",
         f"unmatched_writes={es.get('unmatched_writes')} "
         f"unmatched_queries={es.get('unmatched_queries')}")

    if _FAILURES:
        print("failed checks:")
        for f in _FAILURES:
            print(f"  - {f}")
        print("DEMO_SOURCE_SMOKE_RESULT=FAIL")
        return 1
    print("DEMO_SOURCE_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
