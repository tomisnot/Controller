"""Address resolution for SLM parameters: {device}/params/<full_name>."""

from __future__ import annotations

PREFIX = "params/"


def apply(devices, path, value):
    uid, _, key = str(path).partition("/")
    config = devices.get(uid)
    if not isinstance(config, dict):
        raise ValueError(f"设备不存在：{uid}")
    if not key.startswith(PREFIX):
        raise ValueError(f"不是 SLM 参数地址：{path}")
    name = key[len(PREFIX):]
    if not name:
        raise ValueError(f"SLM 参数地址缺少参数名：{path}")
    params = config.get("params")
    if not params:
        # 还没有提交过：允许先建立这个子结构；运行前仍会被 dirty_keys 拦住。
        config["params"] = {name: value}
        return uid
    if not isinstance(params, dict):
        raise ValueError(f"SLM 参数结构无效：{path}")
    if name not in params:
        raise ValueError(f"SLM 参数不存在或未提交：{name}")
    params[name] = value
    return uid
