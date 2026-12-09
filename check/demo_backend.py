"""Review fixtures only. Production device execution lives in ctrl.device_manager."""
import math
from PyQt5 import QtCore
from check.registry_fixture import RegistryDocument


def seed_registry():
    categories = ["射频源", "AWG", "VSG", "相机", "SLM", "直流源"]
    devices = []

    def add(uid, name, category, driver, kind, parameters):
        devices.append(dict(id=uid, name=name, category=category, driver=driver,
                            address=f"demo://{uid}", kind=kind,
                            parameters=parameters))

    def p(key, label, value, unit, lo, hi):
        return dict(key=key, label=label, initial=value, unit=unit, minimum=lo, maximum=hi)

    rf_driver = "ctrl/devices/adapters/eom.py"
    for uid, name, freq, power in [("blue", "Blue EOM", 80, -12), ("red", "Red EOM", 110, -9),
                                   ("raman", "Raman EOM", 230, -15)]:
        add(uid, name, "射频源", rf_driver, "simple",
            [p("frequency", "频率", freq, "MHz", 0, 6000), p("power", "功率", power, "dBm", -120, 20)])
    add("trap", "Trap RF", "射频源", "ctrl/devices/adapters/rf.py", "simple",
        [p("frequency", "频率", 85, "MHz", 0, 6000), p("power", "功率", -8, "dBm", -120, 20)])
    add("awg", "Raman AWG", "AWG", "ctrl/devices/adapters/awg.py", "complex",
        [p("rate", "采样率", 250, "MSa/s", 1, 1000), p("amplitude", "幅度", .8, "Vpp", 0, 10)])
    add("vsg", "Rydberg VSG", "VSG", "ctrl/devices/adapters/vsg.py", "complex",
        [p("frequency", "载频", 6.834, "GHz", .001, 40), p("power", "功率", -20, "dBm", -120, 20)])
    add("camera", "原子成像相机", "相机", "demo/camera.py（展示占位）", "independent",
        [p("exposure", "曝光", 12, "ms", .01, 10000), p("gain", "增益", 1, "×", 1, 32)])
    add("slm", "光阱 SLM", "SLM", "demo/slm.py（展示占位）", "independent",
        [p("phase", "相位深度", 6.283, "rad", 0, 6.284), p("spots", "光阱数量", 25, "", 1, 100)])
    add("dc", "偏置电源", "直流源", "ctrl/device_manager/sim.py", "simple",
        [p("voltage", "电压", 1.2, "V", -10, 10), p("limit", "限流", 50, "mA", 0, 200)])
    return dict(version=1, categories=categories, devices=devices)


class DemoDeviceState(QtCore.QObject):
    """Mock backend snapshots, drafts and submission evidence kept outside Qt controls."""
    is_simulation = True
    changed = QtCore.pyqtSignal(str)

    def __init__(self, registry):
        super().__init__()
        self.registry = registry
        self._closed = False
        self.values, self.drafts, self.pending, self.errors, self.commands = {}, {}, {}, {}, {}
        self.connections, self.connection_errors, self.connection_jobs = {}, {}, {}
        self.actions_locked = False
        self._initializing = True
        self.confirmed = set()
        self.reconcile()
        self._initializing = False
        registry.changed.connect(self.reconcile)

    def reconcile(self):
        ids = {d["id"] for d in self.registry.data["devices"]}
        for mapping in (self.values, self.drafts, self.pending, self.errors, self.commands,
                        self.connections, self.connection_errors, self.connection_jobs):
            for uid in set(mapping) - ids:
                del mapping[uid]
        for d in self.registry.data["devices"]:
            uid = d["id"]
            if self.is_independent(uid):
                self.connections[uid] = "unknown"
                self.connection_jobs.pop(uid, None)
            else:
                self.connections.setdefault(uid, "connected" if self._initializing and uid != "trap" else "disconnected")
            previous = self.values.get(uid, {})
            self.values[uid] = {p["key"]: previous.get(p["key"], p.get("initial", 0.0)) for p in d["parameters"]}
            self.drafts[uid] = {k: v for k, v in self.drafts.get(uid, {}).items() if k in self.values[uid]}
            self.commands.setdefault(uid, "—（外部程序，无本地连接指令）" if self.is_independent(uid)
                                     else "READ → 示例快照" if uid not in self.offline else "READ → 模拟超时")

    @property
    def offline(self):
        return {uid for uid, state in self.connections.items() if state != "connected"}

    def is_independent(self, uid):
        return self.registry.device(uid)["kind"] == "independent"

    def set_actions_locked(self, locked):
        """Host-injected operation lock, independent of menu enablement."""
        self.actions_locked = bool(locked)
        for uid in self.connections:
            self.changed.emit(uid)

    def connection_action(self, uid, action):
        if self.is_independent(uid):
            raise ValueError("独立程序没有本地设备连接，不能执行断连或重连")
        if self.actions_locked:
            raise ValueError("设备操作已锁定")
        if uid in self.pending or uid in self.connection_jobs:
            raise ValueError("设备有操作在途，请等待完成")
        current = self.connections[uid]
        allowed = {"connected": {"disconnect"}, "disconnected": {"reconnect"},
                   "failed": {"reconnect"}, "unknown": {"retry"}}
        if action not in allowed.get(current, set()):
            raise ValueError("连接状态已改变，此操作当前不可用")
        self.confirmed.discard(uid)
        if action == "disconnect":
            self.connections[uid] = "disconnected"
            self.connection_errors.pop(uid, None)
            self.commands[uid] = "DISCONNECT → 模拟连接已关闭"
            self.changed.emit(uid)
            return
        token = object()
        self.connection_jobs[uid] = token
        self.connections[uid] = "connecting"
        self.connection_errors.pop(uid, None)
        self.commands[uid] = "CONNECT → 等待模拟连接结果"
        self.changed.emit(uid)
        QtCore.QTimer.singleShot(650, lambda: self.finish_connection(uid, token))

    def finish_connection(self, uid, token):
        if self.connection_jobs.get(uid) is not token:
            return
        del self.connection_jobs[uid]
        # Never resolve a driver or open a transport in this design prototype.
        if not self.registry.device(uid)["address"].startswith("demo://"):
            self.connections[uid] = "failed"
            self.connection_errors[uid] = "示例只支持 demo:// 地址，未尝试连接真实设备"
            self.commands[uid] = "CONNECT → 失败：非模拟地址"
        else:
            self.connections[uid] = "connected"
            self.errors.pop(uid, None)
            self.commands[uid] = "CONNECT → 模拟连接成功（未提交参数草稿）"
        self.changed.emit(uid)

    def stage(self, uid, key, text):
        self.drafts[uid][key] = text
        try:
            if float(text) == self.values[uid][key]:
                del self.drafts[uid][key]
        except ValueError:
            pass
        self.errors.pop(uid, None)
        self.confirmed.discard(uid)
        self.changed.emit(uid)

    def discard(self, uid):
        self.drafts[uid].clear()
        self.errors.pop(uid, None)
        self.changed.emit(uid)

    def submit(self, uid, key=None):
        if uid in self.pending or not self.drafts[uid]:
            return
        if self.actions_locked or uid in self.connection_jobs:
            self.errors[uid] = "设备操作已锁定或正在连接，草稿保留"
            self.changed.emit(uid)
            return
        if uid in self.offline:
            self.errors[uid] = "设备离线，草稿保留"
            self.changed.emit(uid)
            return
        try:
            params = {p["key"]: p for p in self.registry.device(uid)["parameters"]}
            values = {k: float(v) for k, v in self.drafts[uid].items() if key is None or k == key}
            if not values:
                return
            for k, v in values.items():
                p = params[k]
                if not math.isfinite(v) or not p["minimum"] <= v <= p["maximum"]:
                    raise ValueError(f"{p['label']} 范围：{p['minimum']}–{p['maximum']} {p['unit']}")
        except ValueError as exc:
            self.errors[uid] = str(exc)
            self.changed.emit(uid)
            return
        self.pending[uid] = values
        self.changed.emit(uid)
        QtCore.QTimer.singleShot(650, lambda: self.finish(uid, values))

    def finish(self, uid, values):
        if uid not in self.values or self.pending.get(uid) is not values:
            return
        self.values[uid].update(values)
        for key, value in values.items():
            try:
                if float(self.drafts[uid].get(key, "")) == value:
                    del self.drafts[uid][key]
            except ValueError:
                pass
        del self.pending[uid]
        self.confirmed.add(uid)
        self.commands[uid] = "SET " + ", ".join(f"{k}={v:g}" for k, v in values.items()) + " → 模拟回读一致"
        self.changed.emit(uid)

    def simulate_update(self):
        # Demonstrates external state updates while keeping human drafts intact.
        for uid, values in self.values.items():
            if uid not in self.offline and uid not in self.pending and values:
                p = self.registry.device(uid)["parameters"][0]
                values[p["key"]] = min(p["maximum"], values[p["key"]] + .01)
                self.commands[uid] = "外部更新 → 模拟快照 +1"
                self.confirmed.discard(uid)
                self.changed.emit(uid)

    def status(self, uid):
        connection = self.connections[uid]
        if connection == "connecting":
            return "pending", "连接中 · 等待模拟结果"
        if connection == "failed":
            return "error", self.connection_errors.get(uid, "连接失败")
        if uid in self.errors:
            return "error", self.errors[uid]
        if uid in self.pending:
            return "pending", "提交中 · 等待模拟回读"
        if self.drafts[uid]:
            return "draft", f"{len(self.drafts[uid])} 项待提交"
        if uid in self.offline:
            return "offline", "离线 · 显示旧快照"
        if uid in self.confirmed:
            return "confirmed", "模拟回读一致"
        return "normal", "就绪 · 模拟快照"

    def shutdown(self):
        """Host owns this simulator; detach observers and invalidate delayed results."""
        if self._closed:
            return
        self._closed = True
        self.registry.changed.disconnect(self.reconcile)
        self.pending.clear()
        self.connection_jobs.clear()


def create_demo_backend(path):
    registry = RegistryDocument(path, initial=seed_registry())
    return registry, DemoDeviceState(registry)
