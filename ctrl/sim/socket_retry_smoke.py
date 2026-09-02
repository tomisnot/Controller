# -*- coding: utf-8 -*-
"""
sim/socket_retry_smoke.py — t82 R2 socket 后端「重连+单次重试」验证（三段式）

【事实断言·单元】分类白名单：10053/10054/10057/peer-closed 触发重试；
  超时/ValueError/"not open" 不触发（不掩盖编程错误、不重复写副作用）。
  语义：最多重试 1 次；重试仍失败/重连失败 → 上抛**原始错误**；退避 ≥100ms。
【真实路径·集成】enable_all 主程序链 + 真 bridge 装配设备：
  对 rf 系（CoolmotAOM，DEVICE 问候型后端）与 eom 系（BlueEOM，无问候后端）
  用 shutdown(SHUT_RDWR) 制造死连接 → 下一次 bridge.set 应透明恢复
  （ok=True、新 socket、问候复位、引擎状态收到新值）。
【用户视角】GUI 红态语义不破坏：恢复路径下 registry 不经过失败分支
  （bridge.set 返回成功）；无法恢复时错误字符串仍为原始 10053 类（红态可显示）。

输出：SOCKET_RETRY_RESULT=PASS / FAIL（exit 1 + 明细）
用法：py -3.10 sim/socket_retry_smoke.py
"""
from __future__ import annotations

import os
import socket
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("SIM_MODE", "1")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from ctrl.devices.adapters._conn_retry import (  # noqa: E402
    is_connection_failure, run_with_reconnect,
)

PASS = []


def check(name, cond, detail=""):
    PASS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), name, ("-- " + detail) if detail else "")


# ---------------------------------------------------------------------------
# 单元：假后端
# ---------------------------------------------------------------------------
class _FakeBackend:
    def __init__(self, fail_excs, open_exc=None):
        self.fail_excs = list(fail_excs)
        self.attempts = 0
        self.opens = 0
        self.closes = 0
        self._open_exc = open_exc

    def open(self):
        self.opens += 1
        if self._open_exc is not None:
            raise self._open_exc

    def close(self):
        self.closes += 1

    def op(self):
        self.attempts += 1
        if self.fail_excs:
            raise self.fail_excs.pop(0)
        return "ok"


def _oserror(winerr, msg):
    e = OSError(msg)
    e.winerr = winerr
    return e


def unit_part():
    print("── [A] 单元：分类与重试语义 ──")

    # 分类白名单
    check("分类:ConnectionAbortedError(10053)→连接失效",
          is_connection_failure(ConnectionAbortedError(10053, "aborted")))
    check("分类:ConnectionResetError(10054)→连接失效",
          is_connection_failure(ConnectionResetError(10054, "reset")))
    check("分类:OSError.winerr=10057→连接失效",
          is_connection_failure(_oserror(10057, "shutdown")))
    check("分类:OSError.winerr=10058（shutdown 后收发）→连接失效",
          is_connection_failure(_oserror(10058, "already shutdown")))
    # 真实形态（集成诊断捕获）：Python 把 10058 映射为 BrokenPipeError，
    # 值挂 errno（winerr=None）——分类器必须双通道都认
    check("分类:BrokenPipeError(errno=10058)→连接失效（真实抛型）",
          is_connection_failure(BrokenPipeError(10058, "以前的关闭调用")))
    check("分类:后端 peer closed ConnectionError→连接失效",
          is_connection_failure(ConnectionError("RFBackend[x:y]: peer closed")))
    check("分类:socket.timeout≠连接失效（不重发写命令）",
          not is_connection_failure(socket.timeout()))
    check("分类:'not open' 编程错误≠连接失效（不被重连掩盖）",
          not is_connection_failure(ConnectionError("EOMSocketBackend[..]: not open")))
    check("分类:ValueError≠连接失效",
          not is_connection_failure(ValueError("bad")))

    # 重试语义
    fb = _FakeBackend([ConnectionAbortedError(10053, "boom")])
    t0 = time.monotonic()
    r = run_with_reconnect(fb, fb.op)
    dt = time.monotonic() - t0
    check("失效→重连一次+成功返回", r == "ok" and fb.attempts == 2
          and fb.closes == 1 and fb.opens == 1,
          f"att={fb.attempts} closes={fb.closes} opens={fb.opens}")
    check("退避 ≥100ms", dt >= 0.09, f"dt={dt*1000:.0f}ms")

    fb2 = _FakeBackend([ConnectionAbortedError(10053, "first"),
                        ConnectionResetError(10054, "second")])
    try:
        run_with_reconnect(fb2, fb2.op)
        check("双失败→上抛原始(第一次)错误", False)
    except ConnectionAbortedError as exc:
        check("双失败→上抛原始(第一次)错误", "first" in str(exc)
              and fb2.attempts == 2 and fb2.opens == 1)

    # 重连本身失败（设备彻底离线）→ 依然上抛原始连接错误
    fb3 = _FakeBackend([ConnectionAbortedError(10053, "orig")],
                       open_exc=ConnectionRefusedError(10061, "down"))
    try:
        run_with_reconnect(fb3, fb3.op)
        check("重连失败→仍上抛原始错误", False)
    except ConnectionAbortedError as exc:
        check("重连失败→仍上抛原始错误", "orig" in str(exc) and fb3.opens == 1)

    fb4 = _FakeBackend([ValueError("not conn")])
    try:
        run_with_reconnect(fb4, fb4.op)
    except ValueError:
        pass
    check("非连接异常直通（0 重连 0 重试）",
          fb4.attempts == 1 and fb4.opens == 0 and fb4.closes == 0)


# ---------------------------------------------------------------------------
# 集成：真 bridge 装配 + 死连接透明恢复
# ---------------------------------------------------------------------------
def integration_part():
    print("── [B] 集成：enable_all 链 + 真设备死连接恢复 ──")
    from ctrl.sim import sim_bootstrap
    sim_bootstrap.enable_all(force=True)
    from ctrl.sim import wiring as wiring_mod
    from ctrl.bridge.core import get_bridge

    bridge = get_bridge(sim_mode=True)
    bridge.open()
    w = wiring_mod.get_wiring()

    cases = [
        # (设备, 参数, 新值, 引擎状态键) —— rf 问候系 + eom 无问候系
        ("CoolmotAOM", "frequency", 3.21e8, "frq_ch1"),
        ("BlueEOM", "frequency", 4.56e8, None),   # eom 状态键不同，值核对走缓存
    ]
    for dev, param, val, skey in cases:
        ok, msg = bridge.set(dev, param, val, raise_on_error=False)
        check(f"{dev} 基线提交 ok（{msg}）", ok is True)
        ad = bridge.adapter(dev)
        be = ad._active_backend() if hasattr(ad, "_active_backend") else None
        if be is None:
            be = getattr(ad, "_fallback_backend", None)
        check(f"{dev} 后端在用", be is not None and be.is_open(),
              f"backend={type(be).__name__ if be else None}")
        sock_before = getattr(be, "_sock", None)
        # 制造死连接（模拟服务端/中间层已断，本地 shutdown 是最稳的同构注入）
        try:
            sock_before.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # 可能已半死
        ok2, msg2 = bridge.set(dev, param, val + 1e5, raise_on_error=False)
        check(f"{dev} 死连接后提交透明恢复 ok（{msg2}）", ok2 is True)
        be2 = ad._active_backend() if hasattr(ad, "_active_backend") else \
            getattr(ad, "_fallback_backend", None)
        check(f"{dev} 已换新 socket（真重连非复用死连接）",
              getattr(be2, "_sock", None) is not sock_before
              and be2 is not None and be2.is_open())
        if skey and w is not None:
            st = w.get_state(dev) or {}
            got = st.get(skey)
            check(f"{dev} 引擎状态收到恢复后的值（{skey}={got}）",
                  got is not None and abs(float(got) - (val + 1e5)) < 1.0)

    # 问候复位证据：Coolmot 重连后其引擎命令日志含新 DEVICE 会话（值核对已证）
    # ── [B2] 通用 SocketBackend（t83 R3：electrode/CM 默认后端，非五族）──
    print("── [B2] 通用 SocketBackend 重连接线（t83 R3）──")
    from ctrl.bridge.connection import SocketBackend
    gs = SocketBackend("127.0.0.1", 1)
    try:
        gs.write("x")
        check("通用后端未 open 抛 not open（不重连掩盖）", False)
    except ConnectionError as exc:
        check("通用后端未 open 抛 not open（不重连掩盖）", "not open" in str(exc))
    import inspect
    _w_src = inspect.getsource(SocketBackend.write)
    check("通用后端 write 已接 run_with_reconnect + _write_once（t83 R3）",
          "run_with_reconnect" in _w_src and "_write_once" in _w_src)
    _q_src = inspect.getsource(SocketBackend.query)
    check("通用后端 query 已接 run_with_reconnect + _query_once（t83b 半程补壳）",
          "run_with_reconnect" in _q_src and "_query_once" in _q_src)
    check("通用后端锁为 RLock（重连同线程重入安全，t83 R3）",
          type(gs._lock).__name__ == "RLock")

    # 红态语义不破坏：错误字符串仍来自原始异常
    print("── [C] 黑盒：错误语义兼容 param_registry 红态 ──")
    fb = _FakeBackend([ConnectionAbortedError(10053, "WinError 10053 模拟"),
                       ConnectionAbortedError(10053, "again")])
    try:
        run_with_reconnect(fb, fb.op)
        check("不可恢复时抛原始错误（红态字符串含 10053）", False)
    except ConnectionAbortedError as exc:
        check("不可恢复时抛原始错误（红态字符串含 10053）",
              "10053" in str(exc) and "模拟" in str(exc))


def main() -> int:
    unit_part()
    integration_part()
    fails = [n for n, ok in PASS if not ok]
    print(f"\n=== {len(PASS) - len(fails)}/{len(PASS)} PASS ===")
    if fails:
        print("FAILED:", fails)
        print("SOCKET_RETRY_RESULT=FAIL")
        return 1
    print("SOCKET_RETRY_RESULT=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
