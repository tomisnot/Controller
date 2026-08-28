# -*- coding: utf-8 -*-
"""
devices/adapters/_conn_retry.py — socket 后端「连接失效→自动重连+单次重试」
（t82 R2，10053 根治；方案=队长对 docs/pending_fixes.md 挂起项的拍板）

背景（t72 生产路径复现坐实）：
    适配器按持久连接设计，而对端可能中途断开——Windows 侧表现为
    ConnectionAbortedError(10053)/ConnectionResetError(10054)/10057(已 shutdown)，
    或后端 _readline 在 EOF 时抛的 ConnectionError("... peer closed")。
    下一次 write/query 打在死 socket 上直接抛错，GUI 呈红态；真机
    SDG/EOM/VSG 亦会自断空闲连接。

策略（严格按任务拍板）：
    检出连接失效 → close 旧连接 → 100ms 退避 → open() 重开
    （rf/rf_extra 系问候在 open() 内 → 重连后问候/ack 状态自然复位）
    → 重试该次命令一次。上限 1 次重试；重试仍失败 → 抛**原始错误**
    （保持 param_registry 红态既有错误语义，同时打印二次错误辅助诊断）。

分类边界（宁缺勿滥）：
    ✅ 重试：ConnectionAbortedError / ConnectionResetError / BrokenPipeError /
             OSError.winerr|errno ∈ {10053,10054,10057,10058, EPIPE, ECONNRESET,
             ECONNABORTED} / 后端自抛 ConnectionError 含 "peer closed"
    ❌ 不重试：socket.timeout/TimeoutError（写命令超时重发可能重复副作用，
               且超时≠连接死亡）；"...not open"（编程路径错误不应被
               重连掩盖）；其他一切异常原样上抛。

线程语义：调用方（后端 write/query）须已持后端 RLock——close/open 为同
线程重入（RLock 安全），与既有锁模型一致。
"""

from __future__ import annotations

import time
from typing import Any

#: 重连退避（秒）——拍板值 100ms
RECONNECT_BACKOFF_S = 0.1

#: Windows WinError/errno 中判定为"连接已死"的集合：
#: 10053 WSAECONNABORTED / 10054 WSAECONNRESET /
#: 10057 WSAENOTCONN（未连接）/ 10058 WSAESHUTDOWN（shutdown 后再收发——
#: 集成冒烟实测：本地 shutdown(SHUT_RDWR) 后 sendall 抛 BrokenPipeError，
#: 值挂在 **errno**（winerr=None），两码皆"连接方向已关闭"语义）。
#: Linux 对位码：32 EPIPE / 104 ECONNRESET / 103 ECONNABORTED。
_CONN_ERRNOS = {10053, 10054, 10057, 10058, 32, 104, 103}


def is_connection_failure(exc: BaseException) -> bool:
    """是否属于"连接失效"类异常（触发重连重试的白名单，见模块头）。"""
    if isinstance(exc, (ConnectionAbortedError, ConnectionResetError,
                        BrokenPipeError)):
        return True
    if getattr(exc, "winerr", None) in _CONN_ERRNOS:
        return True
    if getattr(exc, "errno", None) in _CONN_ERRNOS:
        return True
    if isinstance(exc, ConnectionError) and "peer closed" in str(exc).lower():
        return True
    return False


def run_with_reconnect(backend: Any, fn: Any, *args: Any,
                       log_tag: str = "",
                       backoff: float = RECONNECT_BACKOFF_S,
                       **kwargs: Any) -> Any:
    """执行 fn(*args, **kwargs)；连接失效 → 重连一次并重试 fn 一次。

    Args:
        backend: 具备 close()/open() 的后端实例（open 幂等重建连接）
        fn:      后端自身的"单次尝试"方法（如 self._write_once）
        log_tag: 诊断日志前缀（设备/地址）
    Raises:
        原始连接异常（重试仍失败/重开失败时语义不变）；
        非连接类异常首次即原样上抛（不重试）。
    """
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        if not is_connection_failure(exc):
            raise
        first = exc
        print(f"[conn_retry{log_tag}] 连接失效({type(exc).__name__}: {exc})"
              f" → 重连并重试一次")
        try:
            backend.close()
        except Exception:
            pass
        if backoff > 0:
            time.sleep(backoff)
        try:
            backend.open()          # 重开失败（如设备彻底离线）→ 该错误亦属连接语义
        except Exception as exc2:
            print(f"[conn_retry{log_tag}] 重连失败: {exc2}；上抛原始错误")
            raise first
        try:
            return fn(*args, **kwargs)
        except Exception as exc3:
            print(f"[conn_retry{log_tag}] 重试仍失败: {exc3}；上抛原始错误")
            raise first
