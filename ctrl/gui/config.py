# -*- coding: utf-8 -*-
"""
gui.config — GUI 模块统一配置（方向 B / t33 重构）

原则：
- 配置优先级：环境变量 > config.json > 代码默认值。
- 提供 Config 单例（JSON 加载 + ENV 覆盖 + 默认值兜底）。
- 保留模块级常量（向后兼容）+ 新增查询 API。
- 设备级 mode（real/fake）支持。

典型用法（向后兼容）：
    from ctrl.gui.config import WINDOWSCHLAG_IP, DIR_INFO_EXCHANGE, NETWORK_STORAGE_ROOT
    # 仍然工作（指向 Config 单例属性）

典型用法（推荐，t33 新增）：
    from ctrl.gui.config import cfg
    cfg.path('dir_info_exchange')       # -> str
    cfg.device_mode('BlueEOM')          # -> 'fake'
    # device_address() 保留但仅作参考（地址已移至 registry，详见 docs/config_single_source.md）
    # cfg.device_address('V101')       # real 模式参考，fake 模式不使用

config.json 路径：项目根/config.json（与 Controller/ 同级）。
"""

from __future__ import annotations

import json
import os
import os.path as op

# ---------------------------------------------------------------------------
# Config 单例
# ---------------------------------------------------------------------------
class Config:
    """
    全局配置单例。读 config.json + ENV 覆盖 + 代码默认值。

    优先级（高 → 低）：
        1. 环境变量（如 ARDUINO_PORT, WINDOWSCHLAG_IP, GUI_DIR_INFO_EXCHANGE …）
        2. config.json 字段值
        3. 代码默认值
    """

    _instance: "Config | None" = None

    def __new__(cls) -> "Config":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._loaded = False
        return cls._instance

    # ------------------------------------------------------------------
    # 加载
    # ------------------------------------------------------------------
    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True

        # 找 config.json：从 gui/config.py 向上 2 级到达 Controller/ 根
        # gui/config.py -> gui/ -> Controller/
        ab = op.dirname(op.abspath(__file__))  # gui/
        root = op.dirname(op.dirname(ab))          # Controller/
        cfg_path = op.join(root, "config.json")

        if op.isfile(cfg_path):
            with open(cfg_path, encoding="utf-8") as f:
                self._data = json.load(f)
        else:
            self._data = {}

        # SIM_MODE 全局开关：优先读环境变量
        self._sim_mode = os.environ.get("SIM_MODE", "").lower()
        if self._sim_mode not in ("real", "fake"):
            self._sim_mode = self._data.get("sim", {}).get("default_mode", "fake")

    # ------------------------------------------------------------------
    # ENV helper
    # ------------------------------------------------------------------
    def _env(self, key: str, default):
        """读环境变量，强转 default 的类型。"""
        v = os.environ.get(key)
        if v is None:
            return default
        if isinstance(default, bool):
            return v.lower() in ("1", "true", "yes", "on")
        if isinstance(default, int):
            try:
                return int(v)
            except (ValueError, TypeError):
                return default
        if isinstance(default, float):
            try:
                return float(v)
            except (ValueError, TypeError):
                return default
        return v  # str

    # ------------------------------------------------------------------
    # 路径查询
    # ------------------------------------------------------------------
    def path(self, name: str) -> str:
        """
        查路径字段。
        name: 'dir_info_exchange' | 'dir_calibrations' | 'dir_sequences' |
              'dir_data_root' | 'dir_controller_share' | 'dir_params'
        """
        self._load()
        p = self._data.get("paths", {}).get(name, {})
        env_key = p.get("env") if isinstance(p, dict) else None
        default = p.get("default") if isinstance(p, dict) else p
        if env_key:
            return self._env(env_key, default)
        return default

    # ------------------------------------------------------------------
    # 串口配置
    # ------------------------------------------------------------------
    def serial(self, name: str):
        """查串口字段：'arduino_port' | 'arduino_baud_rate' | 'freezing_pulse_port'"""
        self._load()
        s = self._data.get("serial", {})
        if not isinstance(s, dict):
            return None
        entry = s.get(name)
        if isinstance(entry, dict):
            env_key = entry.get("env")
            default = entry.get("default")
            return self._env(env_key, default) if env_key else default
        return entry  # fallback for non-dict entries

    # ------------------------------------------------------------------
    # 网络配置
    # ------------------------------------------------------------------
    def network(self, name: str) -> str:
        """查网络字段：'pulsestreamer_ip' | 'contexp_receiver_host' | 'contexp_sender_host'"""
        self._load()
        n = self._data.get("network", {}).get(name, {})
        if isinstance(n, dict):
            env_key = n.get("env")
            default = n.get("default")
            return self._env(env_key, default) if env_key else default
        return n

    # ------------------------------------------------------------------
    # 设备级 mode
    # ------------------------------------------------------------------
    def device_mode(self, name: str) -> str:
        """
        查设备 mode（real/fake）。
        - SIM_MODE 环境变量优先全局覆盖。
        - config.json 中 device 字段次之。
        - 默认 fake。
        """
        self._load()
        # 全局 SIM_MODE 优先
        if self._sim_mode in ("real", "fake"):
            return self._sim_mode
        devs = self._data.get("devices", {})
        if name in devs:
            return devs[name].get("mode", "fake")
        return "fake"

    def device_address(self, name: str) -> str:
        """查设备地址（供 real 模式参考，fake 模式不用）。"""
        self._load()
        devs = self._data.get("devices", {})
        if name in devs:
            return devs[name].get("address", "")
        return ""

    def list_devices(self) -> list[str]:
        """返回所有登记设备名。"""
        self._load()
        return list(self._data.get("devices", {}).keys())

    # ------------------------------------------------------------------
    # SIM 模式
    # ------------------------------------------------------------------
    def sim_mode(self) -> str:
        """返回当前生效的 sim mode（real/fake）。"""
        self._load()
        return self._sim_mode

    def sim_output_dir(self) -> str:
        self._load()
        return self._data.get("sim", {}).get("sim_output_dir", "sim_output")

    def waveform_root(self) -> str:
        self._load()
        return self._data.get("sim", {}).get("waveform_root", "sim_output/waveforms")

    # ------------------------------------------------------------------
    # 便利属性（向后兼容模块常量）
    # ------------------------------------------------------------------
    @property
    def WINDOWSCHLAG_IP(self) -> str:
        self._load()
        return self.network("pulsestreamer_ip")

    @property
    def DIR_INFO_EXCHANGE(self) -> str:
        self._load()
        return self.path("dir_info_exchange")

    @property
    def DIR_CALIBRATIONS(self) -> str:
        self._load()
        return self.path("dir_calibrations")

    @property
    def NETWORK_STORAGE_ROOT(self) -> str:
        self._load()
        return self.path("dir_data_root")

    @property
    def ARDUINO_PORT(self) -> str:
        self._load()
        return str(self.serial("arduino_port"))

    @property
    def ARDUINO_BAUD_RATE(self) -> int:
        self._load()
        v = self.serial("arduino_baud_rate")
        if v is None:
            return 115200
        try:
            return int(v)
        except (ValueError, TypeError):
            return 115200


# 单例实例（推荐导入方式）
cfg = Config()

# ---------------------------------------------------------------------------
# 向后兼容：模块级常量（直接赋 cfg 属性值）
# 旧代码 `from gui.config import DIR_INFO_EXCHANGE` 继续工作。
# ---------------------------------------------------------------------------
import sys as _sys
_mod = _sys.modules[__name__]
_mod.WINDOWSCHLAG_IP = cfg.WINDOWSCHLAG_IP
_mod.DIR_INFO_EXCHANGE = cfg.DIR_INFO_EXCHANGE
_mod.DIR_CALIBRATIONS = cfg.DIR_CALIBRATIONS
_mod.NETWORK_STORAGE_ROOT = cfg.NETWORK_STORAGE_ROOT
_mod.ARDUINO_PORT = cfg.ARDUINO_PORT
_mod.ARDUINO_BAUD_RATE = cfg.ARDUINO_BAUD_RATE

# 类型注解（供 IDE/linter；实际值在 cfg 中）
WINDOWSCHLAG_IP: str
DIR_INFO_EXCHANGE: str
DIR_CALIBRATIONS: str
NETWORK_STORAGE_ROOT: str
ARDUINO_PORT: str
ARDUINO_BAUD_RATE: int
