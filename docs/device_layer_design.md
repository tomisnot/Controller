# 设备控制层架构设计（桥接式 / Port & Adapter）

> 版本：v0.2（修正版——采纳"黑盒驱动 + 薄适配器桥接"方向）
> 状态：设计基线，实施前需队长 + 用户确认

---

## 0. 设计原则（用户拍板的三条）

1. **驱动代码独立、不受框架约束**：直接与设备通信的代码（SCPI 命令拼接、
   SDK 调用、串口字节、DAQmx API）保持原样，不纳入框架协议。
   即使同一种通信方式，不同设备型号命令也不同，更别提 SDK 型设备。
2. **薄协议做桥梁**：控制设备的代码"遵守一个轻协议"，成为设备与时序之间的桥。
3. **驱动是黑盒，小心修改**：模拟器验证不了物理行为；驱动代码改动需最小化、
   谨慎，只在发现真 bug 时动，并标记 `[HW-ONLY]`（仅在真机验证过）。

## 1. 定位

设备层是深度重建的核心。目标：
- 时序线程和 GUI 只说**参数语义**（`set('raman_freq', 2e9)`），不碰设备语法；
- 新增设备 = 登记 + 写一个薄适配器，不动框架、不动其他设备；
- 全设备可观测（每个 set/get 进命令日志）；
- 真机/模拟透明切换（按设备级 mode）。

## 2. 分层架构

```
┌─ 应用层        GUI（设备总览/通用参数面板/复杂编辑器） + 时序线程（调度/执行）
│                只认识参数语义：set('raman_freq', 2e9)、get('schlag_digital_0')
├─ 桥接层        DeviceBridge：统一协议 set/get/upload/trigger/status
│                （参数名映射、设备路由、状态、命令日志、按设备 mode 路由真/模拟）
├─ 适配器层      每设备一个薄包装（20-50 行，纯新增文件）：
│                "统一参数名 ↔ 现有驱动的方法/命令" 映射表；不写设备逻辑
├─ 驱动层 ★黑盒★  现有直接通信代码，保持原样：
│                devices/awg/newAWG_control_*、devices/vsg/*、
│                gui/dao/DAOControl_1、devices/pulse/*、串口 Arduino、
│                NI DAQmx（PyDAQmx）、PulseStreamer SDK …
└─ 物理/模拟层   真机 或 模拟器（SCPI 引擎传输层拦截、stubs、Fake DAQ）
```

## 3. 桥协议接口（草案）

按**能力**定义薄接口（Port），适配器实现其一或多个：

```python
class DevicePort(ABC):
    name: str
    def open(self) -> None: ...
    def close(self) -> None: ...
    def status(self) -> dict: ...          # {connected, last_error, ...}

class SetpointPort(DevicePort):            # 参数设定型：激光/EOM/微波/延时/电极
    def set(self, param: str, value: float, unit: str = "") -> None: ...
    def get(self, param: str) -> float: ...

class WaveformPort(DevicePort):            # 波形发生器：AWG/VSG
    def upload_waveform(self, waveform: "Waveform") -> None: ...
    def trigger(self) -> None: ...

class DigitalIOPort(DevicePort):           # 数字线
    def write_lines(self, values) -> None: ...

class AnalogOutputPort(DevicePort):        # 模拟输出
    def write_voltages(self, values) -> None: ...

class PulseSequencePort(DevicePort):       # 脉冲序列：PulseStreamer
    def upload_sequence(self, seq) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...

class SerialPort(DevicePort):              # 串口设备：Arduino/快门
    def send(self, cmd: str) -> None: ...
    def query(self, cmd: str) -> str: ...
```

> 注：能力接口**不约束驱动内部实现**——适配器内部可以调用任何现有驱动方法。

## 4. 核心数据结构

| 对象 | 内容 | 来源 |
|---|---|---|
| `DeviceSpec` | 静态元数据：型号、接口、地址、命令表、通道、单位、mode(real/fake) | `instrument_registry.json`（扩充）+ 配置系统 |
| `DeviceState` | 运行时：各参数当前值、连接状态、错误 | 适配器维护，桥接层汇总 |
| `NormalizedCommand` | `{device, port, param, value, unit, ts, matched}` | 桥接层记录，进命令日志 |
| `Waveform` | `{name, time_axis, arrays, params}` → 设备格式转换（bin/wv/csv） | 波形目录 + 转换器 |

统一参数名由框架定义（`freq/power/phase/voltage/delay/state/...`），
适配器负责映射到驱动内部命名/命令。

## 5. GUI 设计

```
GUI
├── 设备总览窗口：所有设备状态一览（连接/模拟/故障 + 实时参数）
├── 通用参数面板：读 DeviceSpec 自动生成参数表格（参数/值/单位/设置按钮）
│     ← 激光/EOM/微波/延时/电极 共用一个面板
├── 复杂设备编辑器（保留定制）：AWG 波形编辑器、NI 时序表、PulseStreamer
└── 状态栏：设备连接状态灯
```

新增设备 = registry 登记 + 适配器 → GUI 自动出现参数面板（规格驱动）。

## 6. 与模拟器/验证体系衔接

- **驱动命令生成 = 模拟器可验**：桥接层 → 适配器 → 真实驱动函数 → 真实命令输出
  → 被 SCPI 引擎/串口 stub/Fake DAQ 拦截 → 记录 + 断言（verifier B 系列已有先例）。
- **物理行为 = 仅真机可验**：适配器 + 命令生成之外的部分，用"真机全设备 set/get
  冒烟脚本"验收（将来在实验室跑）。
- 四门禁 gates 作为每次改动验收；G3 冒烟保证 GUI 行为不变。

## 7. 实施路线（方向 C）

| 步 | 内容 | 交付 |
|---|---|---|
| C1 | **设备盘点**：全仓库遍历，产出"设备 × 驱动方法 × 通信方式 × 调用点"表 | 盘点表（只读） |
| C2 | DeviceSpec 完备化：把 registry 从 15 台扩到全部设备 | registry v2 |
| C3 | 定义桥协议接口（上节草案定稿） | bridge/ports.py |
| C4 | 每设备薄适配器（先 Setpoint/Waveform/Serial 三类，纯新增） | devices/adapters/* |
| C5 | DeviceBridge（路由/状态/日志）+ 时序线程接入 | bridge/core.py |
| C6 | GUI 总览 + 通用参数面板 | gui/device_panels |

每步：gates + 模拟器冒烟；C1-C4 可并行/串行按资源调度。

## 8. 实施纪律（黑盒保护）

1. **只加不改**：适配器/桥接全是新文件；驱动代码默认零修改。
2. 驱动改动需满足：发现真 bug（有证据）+ 标注 `[HW-ONLY]` + 单独提交 + 真机验证计划。
3. 每个适配器完成后：模拟器跑 set/get + 命令日志断言 → 记入"已桥接"清单。
4. 删除/重命名驱动代码：禁止（除非用户明确批准）。

---

*设计基线 v0.2。待确认点：桥协议方法签名、统一参数名清单、C 的实施顺序。*
