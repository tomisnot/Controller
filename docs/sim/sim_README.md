# sim — 模拟器包完整使用文档

> Phase 0+1：为原子物理实验时序控制程序（Controller）搭建"无硬件单机可跑、可验证、可可视化"调试基础设施。

---

## 目录

- [架构总览](#架构总览)
- [模块详解](#模块详解)
- [设备注册流程](#设备注册流程)
- [时间线记录器 API](#时间线记录器-api)
- [环境变量清单](#环境变量清单)
- [扩展指南](#扩展指南)
- [常见问题](#常见问题)

---

## 架构总览

```
                    ┌─────────────────────────────────────┐
                    │   用户进程入口 (main/ControlExp_v20)│
                    │         SIM_MODE=1                   │
                    └──────────┬──────────────────────────┘
                               │ enable_all(force=True)
              ┌────────────────┼─────────────────────────┐
              ▼                ▼                         ▼
      ┌──────────────┐  ┌──────────────┐       ┌─────────────────┐
      │ PyDAQmx fake │  │ pyvisa stub  │       │ serial stub     │
      │               │  │              │       │                 │
      │ Task class    │  │ StubRM       │       │ DummySerial     │
      │ TimelineRec   │  │ StubInst     │       │ (no-op I/O)    │
      └──────┬───────┘  └──────┬───────┘       └─────────────────┘
             │                  │                              │
             │           enable_wiring()                       │
             │                  │                              │
             ▼                  ▼                              ▼
      ┌──────────────────────────────────────────────┐        │
      │         sim.wiring.install()                  │        │
      │         (SCPI 引擎接线层)                      │        │
      │                                                │        │
      │  ┌──────────┐   ┌──────────────┐  ┌─────────┐ │        │
      │  │Engine    │   │ScpiTCPServer │  │scpi_    │ │        │
      │  │(状态机)  │◄──┤(socket server)│  │devices  │ │        │
      │  │          │   │              │  │(命令表)  │ │        │
      │  └────┬─────┘   └──────────────┘  └─────────┘ │        │
      │       │                                       │        │
      └───────┼───────────────────────────────────────┘        │
              │                                               │
              │ name_from_visa_address / socket_ip:port        │
              ▼                                               ▼
      ┌─────────────────────┐            ┌────────────────────┐
      │ StubInstrument.write│            │ ScpiTCPClient      │
      │ → engine.write(name)│            │ → engine.write()   │
      └─────────────────────┘            └────────────────────┘
```

**数据流概要：**

1. `sim_bootstrap.enable_all(force=True)` 通过 `sys.modules` 注入三个 stub。
2. `sim_bootstrap.enable_wiring()` 启动 SCPI 引擎，注册 instrument_registry.json 中的全部仪器。
3. 真实代码的 `import PyDAQmx` → `PyDAQmx_fake.Task`；`import pyvisa` → `StubResourceManager` / `StubInstrument`；`import serial` → `DummySerial`。
4. `StubInstrument.write/query` 若 wiring 已安装且地址匹配路由，则转发到 `Engine`；否则保持 no-op。
5. Socket 客户端（EOM/VSG 等设备）连上 `ScpiTCPServer`，同样由 Engine 处理。

---

## 模块详解

### 1. `sim_bootstrap.py` — 注入入口

**文件位置**：项目根 `sim_bootstrap.py`

**核心函数签名：**

| 函数 | 返回类型 | 描述 |
|------|---------|------|
| `enable(force=False) -> bool` | `bool` | 注入 PyDAQmx fake。SIM_MODE=1 或 force=True 时生效。 |
| `enable_visa_stub(force=False) -> bool` | `bool` | 注入 pyvisa stub (ResourceManager + StubInstrument)。 |
| `enable_serial_stub(force=False) -> bool` | `bool` | 注入 pyserial stub (DummySerial)。 |
| `enable_all(force=False) -> dict` | `dict[str, bool]` | 一键启用全部 stub。返回 `{"pydaqmx": True/False, "pyvisa": True/False, "serial": True/False}`。 |
| `enable_wiring(force=False, registry_path=None, waveform_root=None) -> bool` | `bool` | 启动 SCPI 引擎接线（见下文 wiring）。 |
| `enable_wiring_all(force=False) -> dict` | `dict[str, bool]` | 一键启用全部 + wiring。返回含 `"wiring"` key 的 dict。 |
| `disable() -> None` | `None` | 撤销 PyDAQmx fake 注入。 |
| `disable_all() -> None` | `None` | 撤销全部注入。 |
| `status() -> dict` | `dict` | 当前注入状态自检报告。 |

**典型用法：**

```python
# GUI 主程序中（main/ControlExp_v20.py L45-L53）：
from sim_bootstrap import enable_all
enable_all(force=True)
# 之后所有 import PyDAQmx / pyvisa / serial 都落到 stub

# 命令行快捷方式：
python sim_bootstrap.py --enable-all  # force=True
python sim_bootstrap.py --disable     # 卸载全部
python sim_bootstrap.py              # 打印 status JSON
```

**幂等性：** 所有 `enable_*` 函数内部有 `_DONE` 标志位守卫，重复调用直接返回 `True`。

### 2. `PyDAQmx_fake.py` — 虚拟 NI-DAQmx

**文件位置**：项目根 `PyDAQmx_fake.py` (~604 行)

**暴露给 `import PyDAQmx` 的符号（见 sim_bootstrap.py L102-114）：**

| 符号 | 类型 | 说明 |
|------|------|------|
| `Task` | class | 软件模拟 NI-DAQmx Task。生命周期：`__init__` → `Create*Chan` → `CfgDigEdgeStartTrig` → `CfgSampClkTiming` → `CfgOutputBuffer` → `WriteDigitalLines`/`WriteAnalogF64` → `StartTask` → (`IsTaskDone` True) → `StopTask` → `ClearTask` |
| `bool32` | ctypes type | `ctypes.c_int32`，兼容 `PyDAQmx.bool32()` 用法 |
| `byref` | function | `ctypes.byref` |
| `DAQmx_Val_*` | int const | Rising=10280, Falling=10171, FiniteSamps=10178, ContSamps=10123, ChanPerLine=10105, ChanForAllLines=10106, Volts=10348, GroupByChannel=10224, GroupByScanNumber=10225, OnDemand=10390, AllowRegen=10097 |
| `DAQmxError` | Exception | 错误类 |
| `get_timeline()` | `List[TimelineEntry]` | 获取全局时间线快照 |
| `dump_timeline_csv(path)` | `None` | CSV dump 到指定路径 |
| `reset_timeline()` | `None` | 清空时间线 |
| `fire_trigger()` | `None` | 触发 PFI 上升沿 |
| `reset_all()` | `None` | 清空 timeline + 触发总线 |
| `module_version()` | `str` | 版本号 `"1.0.0-fake"` |
| `wait_all_done(timeout=30.0)` | `bool` | 等待所有 running Task 完成 |
| `registered_tasks()` | `List[Task]` | 所有已注册 Task 引用 |

**Task 类关键方法：**

```python
class Task:
    def CreateDOChan(self, lines: str, name: str = "", 
                     lineGrouping: int = DAQmx_Val_ChanPerLine) -> None:
        # lines 格式: '/Dev1/port0/line0:7' 自动展开
    
    def CreateAOVoltageChan(self, lines: str, name: str = "",
                            min_val: float = -10.0, max_val: float = 10.0,
                            units: int = DAQmx_Val_Volts,
                            custom_scale_name: Optional[str] = None) -> None:
    
    def CfgDigEdgeStartTrig(self, source: str, 
                           edge: int = DAQmx_Val_Rising) -> None:
    
    def CfgSampClkTiming(self, source: str, rate: float,
                         active_edge: int = DAQmx_Val_Rising,
                         sample_mode: int = DAQmx_Val_FiniteSamps,
                         samps_per_chan: float = 1000.0) -> None:
    
    def CfgOutputBuffer(self, num_samps: int) -> None:
    
    def WriteDigitalLines(self, num_samps_per_chan: int, auto_start: bool,
                          timeout: float, data_layout: int,
                          write_data: Sequence[int], reserved1, reserved2) -> int:
    
    def WriteAnalogF64(self, num_samps_per_chan: int, auto_start: bool,
                       timeout: float, data_layout: int,
                       write_data: Sequence[float], reserved1, reserved2) -> int:
    
    def StartTask(self) -> None:
        # 后台线程启动，按 sample_rate tick
    
    def IsTaskDone(self, done_flag) -> int:
        # done_flag 接受 ctypes.byref(c_int32(0)) 或 list/Array
    
    def StopTask(self) -> None:
    
    def ClearTask(self) -> None:
    
    def wait_until_done(self, timeout: Optional[float] = None) -> bool:
    
    @property
    def tid(self) -> int:
```

**时间线记录器：**

```python
@dataclass
class TimelineEntry:
    tick: int                  # 样本索引
    time_s: float              # 相对 task start 的虚拟时间 (秒)
    kind: str                  # "DO" | "AO"
    channel_values: List[float] # DO: 0/1; AO: 伏特值
    tid: int = 0               # 所属 Task ID

class TimelineRecorder:
    def enabled(self) -> bool
    def set_enabled(self, value: bool) -> None
    def reset(self) -> None
    def record(self, entry: TimelineEntry) -> None
    def get_timeline(self) -> List[TimelineEntry]
    def dump_csv(self, path: str) -> None
        # CSV 列: tick, time_s, kind, ch0..ch23
```

### 3. `stubs_pyvisa.py` — pyvisa stub

**文件位置**：项目根 `stubs_pyvisa.py` (~179 行)

| 符号 | 说明 |
|------|------|
| `StubResourceManager` | 假的 RM，继承自 `resource_manager.ResourceManager`（若可导入）或纯占位 |
| `StubInstrument` | 假 Instrument，支持 `write(query)/write_raw()/read/query/close/is_instr` |

**StubInstrument 关键属性：**
- `address: str` — 原始 GPIB/USB 地址
- `write_log: List[str]` / `query_log: List[str]` — 命令记录
- `_routed()` — 若 wiring 已安装且地址命中路由，转发到 `Engine`
- `DAQ_FAKE_VISA_QUERY_DEFAULT` 环境变量控制 query 默认返回值

### 4. `stubs_pyserial.py` — pyserial stub

**文件位置**：项目根 `stubs_pyserial.py` (~88 行)

| 符号 | 说明 |
|------|------|
| `DummySerial` | 假 Serial，所有 read 返回 `b""`，write 仅记录不发送 |

**属性**：`port`, `baudrate`, `write_log`, `read_log`, `closed`, `in_waiting`, `out_waiting`

### 5. `sim/scpi_engine.py` — SCPI 模拟引擎

**文件位置**：`sim/scpi_engine.py`

**核心类：**

```python
class Engine:
    def register(self, name: str, patterns: List[PatternSpec], 
                 state: Dict = None, meta: Dict = None) -> None:
    def has(self, name: str) -> bool
    def names(self) -> List[str]
    def write(self, name: str, command: str) -> str
        # matched → 执行 action → "" ; unmatched → warn → ""
    def query(self, name: str, command: str) -> str
        # RESPOND pattern → responder(st, m); unmatched → ""
    def get_state(self, name: str) -> Dict
    def get_command_log(self, name: str) -> List[Dict]
        # 每项: {"matched": bool, "cmd": str, "action": str, "warn": ..., ...}
    def get_captured_paths(self, name: str) -> List[str]
        # CAPTURE action 落盘的波形文件路径

class PatternSpec:
    @staticmethod
    def make(pattern: str, action: ActionKind,
             state_key: str = None, parser: Callable = None,
             responder: Callable = None):
        # CAPTURE 模式额外参数: capture_ext: str, capture_field: str

class ActionKind(Enum):
    RECORD   # 解析 state → 写入 state[key]
    LOG      # 记录到 command log 但不写 state
    RESPOND  # query 时返回字符串
    CAPTURE  # 将波形数据捕获到文件

class ScpiTCPServer:
    def __init__(self, engine: Engine, host: str, port: int)
    def start(self) -> int  # 返回监听端口
    def stop(self) -> None

class ScpiTCPClient:
    def __init__(self, host: str, port: int, device_name: str)
    def write(self, cmd: str) -> str
    def query(self, cmd: str) -> str
    def close(self) -> None
```

**辅助函数**：
- `parse_freq(val) -> float` — 解析频率字符串返回 Hz
- `parse_voltage(val) -> float` — 解析电压值
- `parse_int(val) -> int` — 解析整数

### 6. `sim/scpi_devices.py` — 命令表

**文件位置**：`sim/scpi_devices.py`

提供 5 套命令表工厂函数：

| 函数 | 覆盖设备族 | 说明 |
|------|-----------|------|
| `keysight_awg_table(state)` | MWGenerator, MWCarrier, AWG_Vx/y/z, VSG SLVS44A | SOURce*:FREQ/POW/PHAS/VOLT/FUNC/BB:* + query |
| `siglent_sdg_table(state)` | SDG2042X, RamanModAWG | C1/C2 BSWV/SWWV/WVDT/ARWV/OUTP |
| `dg535_table(state)` | DG535 (DelayGenerator) | tsrc / dlay / ext |
| `keysight_eom_table(state)` | BlueEOM, RedEOM, RamanEOM | FREQ/POW/OUTP + query |
| `vsg_slvs44a_table(state)` | VSG SLVS44A | `return keysight_awg_table(state)` |

**内置命令表注册：**

```python
_CMD_TABLE_FACTORIES = {
    "keysight_awg":  (keysight_awg_table, initial_state_fn),
    "keysight_eom":  (keysight_eom_table, initial_state_fn),
    "siglent_sdg":   (siglent_sdg_table, lambda: {}),
    "dg535":         (dg535_table, initial_state_fn),
    "vsg_slvs44a":   (vsg_slvs44a_table, initial_state_fn),
}
```

### 7. `sim/wiring.py` — 接线层

**文件位置**：`sim/wiring.py`

| 函数 | 说明 |
|------|------|
| `install(registry_path=None, waveform_root=None) -> WiringContext` | 启动全部仪器的 SCPI Server；构建 visa route + socket route + monkey-patch |
| `uninstall() -> None` | 撤销 patch、停止 Servers、清 routing table |
| `get_wiring() -> Optional[WiringContext]` | 获取当前 wiring 实例 |
| `get_engine() -> Engine` | 获取 SCPI Engine 实例 |
| `name_from_visa_address(address) -> Optional[str]` | 从 GPIB/USB address 查设备名 |
| `name_from_socket_address(host, port) -> Optional[str]` | 从 IP:port 查设备名 |

**幂等守卫**：重复调用 `install()` 直接返回已有实例，不会创建多个 Server。

### 8. `sim/pulse_streamer_stub.py` — PulseStreamer JSON-RPC

**文件位置**：`sim/pulse_streamer_stub.py`

| 类/函数 | 说明 |
|---------|------|
| `PulseStreamerState` | 状态对象：`isRunning`, `sequence`, `total_time`, `current_step` |
| `PulseStreamerJSONRPCServer` | HTTP-based JSON-RPC server (类似 ScpiTCPServer) |
| 方法 | `setSequence(seq, total_time)`, `start()`, `stop()`, `halt()`, `getStatus()` |

---

## 设备注册流程

### instrument_registry.json 结构

**文件位置**：`sim/instrument_registry.json`

顶层字段：
- `default_mode`: `"fake"` — 默认运行模式
- `instruments`: 每台仪器的详细配置

单台仪器示例（MWGenerator_1）：
```json
{
    "MWGenerator_1": {
        "mode": "fake",
        "driver": "pyvisa",
        "engine_name": "MWGenerator_1",
        "address": "GPIB::23",
        "read_termination": "\\n",
        "cmd_table": "keysight_awg",
        "scpi_family": "KEYSIGHT"
    }
}
```

关键字段说明：
- **`mode`**: `"fake"` 表示走 stub/fake 路径
- **`driver`**: `"pyvisa"` / `"socket"` / `"serial"` — 连接协议
- **`engine_name`**: 在 SCPI Engine 中的设备名
- **`address`**: GPIB/USB 地址（pyvisa driver）
- **`ip` / `port`**: socket 地址（socket driver）
- **`cmd_table`**: 优先匹配的命令表 key（见 `_CMD_TABLE_FACTORIES`）
- **`scpi_family`**: fallback 推断用（如 `"KEYSIGHT"` → keysight_eom_table）

### 注册链路

```
register_all_from_registry(engine, registry_dict)
    ↓
_resolve_table_and_state(name, info)
    ├─ 1) cmd_table 显式 → _CMD_TABLE_FACTORIES[name]
    └─ 2) scpi_family 兜底推断
    ↓
engine.register(device_name, table_patterns(), initial_state())
```

**扩展新设备的步骤：**

1. 在 `sim/instrument_registry.json` 的 `instruments` 中加一台仪器的 JSON 对象。
2. 确保 `cmd_table` 值是 `_CMD_TABLE_FACTORIES` 中的已知 key（如 `"keysight_awg"`），或添加新 factory。
3. 重启程序 → wiring 自动扫描并注册。

若该设备有新 SCPI 命令不在现有表中：
4. 编辑 `sim/scpi_devices.py` 对应表函数（如 `keysight_awg_table`），新增 `PatternSpec.make(...)`。
5. 运行 `python -m sim.scpi_engine_self_test` 验证匹配。

---

## 时间线记录器 API

全局时间线由 `TimelineRecorder` 单例管理，通过 `_TIMELINE` 暴露。

**访问方式（verifier/driver 端常用）：**

```python
import sys
fake_mod = sys.modules['_pydaqmx_fake_impl']
timeline = fake_mod.get_timeline()  # List[TimelineEntry]

# CSV dump
fake_mod.dump_timeline_csv("output.csv")

# 重置
fake_mod.reset_timeline()
fake_mod.reset_all()  # timeline + trigger bus 一起清
```

**TimelineEntry 字段：**

| 字段 | 类型 | 含义 |
|------|------|------|
| `tick` | int | 样本索引 (0, 1, 2, ...) |
| `time_s` | float | 相对该 task start 的虚拟时间（秒） |
| `kind` | str | `"DO"` 或 `"AO"` |
| `channel_values` | List[float] | 各通道采样值；DO 为 0/1，AO 为伏特 |
| `tid` | int | 所属 Task._tid（区分同名 kind 的多 task） |

**CSV dump 格式：** 第一行为标题 `tick,time_s,kind,ch0,...,ch23`，每行一个 tick 的快照。最多支持 24 个通道列。

---

## 环境变量清单

| 变量 | 默认值 | 用途 |
|------|--------|------|
| `SIM_MODE` | `"0"` | `"1"` / `"true"` / `"yes"` / `"on"` 触发 sim 模式注入 |
| `DAQ_FAKE_SPEEDUP` | `"1.0"` | 模拟时钟加速倍率；≤0 跳过 sleep 瞬时测试 |
| `DAQ_FAKE_AUTOTRIG` | `"1"` | `"0"` 禁用 StartTask 自动触发，需手动 `fire_trigger()` |
| `DAQ_FAKE_REALTIME` | `"1"` | `"0"` 关闭 wall-clock sleep（纯功能/性能测试） |
| `DAQ_FAKE_TIMELINE` | `"1"` | `"0"` 关闭 timeline 记录 |
| `DAQ_FAKE_VISA_QUERY_DEFAULT` | `"0.0"` | pyvisa query 未匹配时的默认返回值 |
| `WINDOWSCHLAG_IP` | — | 环境检测信号输出 IP（项目自定义） |

---

## 扩展指南

### 场景 1：加一台新 SCPI 仪器

1. **注册表**：在 `sim/instrument_registry.json` → `instruments` 中添加该设备 JSON。
2. **确定驱动类型**：`driver: "pyvisa"`（GPIB/USB）或 `driver: "socket"`（IP:port）。
3. **选择命令表**：
   - 若命令与现有设备族一致 → 填已有 `cmd_table` key（如 `"keysight_awg"`）。
   - 若有新命令格式 → 编辑对应表函数，新增 `PatternSpec.make()` 正则模式。
4. **验证**：
   ```bash
   python -m sim.scpi_engine_self_test
   ```

### 场景 2：添加全新命令表

1. 在 `sim/scpi_devices.py` 编写新表函数（参考 siglent_sdg_table 风格）。
2. 在 `_CMD_TABLE_FACTORIES` 字典中添加映射：`"my_new_table": (my_new_table, initial_state_fn)`。
3. 仪器注册表 `cmd_table: "my_new_table"`。
4. 自测脚本中添加 test case。

### 场景 3：调整初始 state

每个命令表工厂返回 `(patterns_list, initial_state_fn)`。初始 state 是每条记录的默认值，在 `Engine.register()` 时传入。修改只需改对应的 `lambda:` 或内联 dict。

---

## 常见问题

### Q: 缺 PyQt5 等 GUI 库时怎么办？

- `PythonQtVersion` 检查失败会阻止 GUI 启动，但**不影响命令行验证**。
- 可用 `python -m sim.scpi_engine_self_test` 测试 SCPI 引擎。
- 可用 `python -m verifier.run_verification ./params/1expParams_test` 跑端到端时间线验证。
- 可用 `python -c "from sim_bootstrap import enable_all; print(enable_all(force=True))"` 快速检验注入。

### Q: GUI 无法启动但有 stub 可用吗？

是的。`enable_all()` 独立于 GUI 存在。可在 Python REPL 中直接用 Fake PyDAQmx：

```python
>>> from sim_bootstrap import enable_all
>>> enable_all(force=True)
>>> import PyDAQmx as daq
>>> t = daq.Task()
>>> t.CreateDOChan('/Dev1/port0/line0:7')
>>> t.CfgSampClkTiming('', 1000.0, samps_per_chan=100)
>>> print(f'Task ID: {t.tid}')
```

### Q: 如何查看某台仪器的 SCPI 命令日志？

```python
from sim_bootstrap import enable_all, enable_wiring
engine = enable_wiring(force=True).engine if hasattr(enable_wiring(force=True), 'engine') else None
# 或者通过 wiring 实例：
from sim.wiring import get_wiring
w = get_wiring()
if w:
    log = w.engine.get_command_log("MWCarrier")
    for entry in log[:5]:
        print(entry)
```

### Q: Windows PowerShell 中文编码报错？

PowerShell 默认 GBK 编码可能导致 matplotlib plot CJK 缺失警告（不影响结果）。解决方法：
```powershell
$env:PYTHONIOENCODING='utf-8'
```
或在 `.ps1` 开头设置 `$OutputEncoding = [System.Text.Encoding]::UTF8`。

### Q: scipy/matplotlib 缺失怎么办？

- 缺 scipy → `load_params` 和 `build_expected` 可能报 ImportError，需要安装 `scipy numpy`。
- 缺 matplotlib → `plot.py` 中 PNG 绘图会跳过但 CSV dump 仍会执行。
- 最低依赖：`numpy`, `matplotlib`, `scipy`。可通过 `pip install numpy matplotlib scipy` 安装。
