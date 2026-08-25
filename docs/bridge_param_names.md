# 桥接层统一参数名规范（bridge_param_names）

> 版本：v0.1（初稿，定稿后随 bridge 包发布）
> 依据：docs/device_layer_design.md §4 + device_inventory.md 附录 A–C
> 用途：bridge/ports.py 的 param 字段标准值；适配器参数映射表原材料

---

## 1. 设计原则

1. **语义优先**：参数名表达物理意义（frequency/power/delay），而非命令关键字（FREQ/POW）。
2. **单位归一**：所有 get/set 使用统一 SI 单位，适配器负责单位换算到设备原生单位。
3. **向后兼容**：适配器内部同时接受统一名和设备原生名；对外只暴露统一名。
4. **可扩展**：未来新增设备参数只需扩充映射表，不改 Port 接口。

---

## 2. 统一参数名注册表（CANONICAL_PARAMS）

按语义分类，同一参数在不同设备上统一命名：

| 统一参数名 | SI 单位 | 说明 | 典型设备 |
|---|---|---|---|
| `frequency` | Hz | 主频率（载波/射频） | EOM/MWGen/AWG |
| `frequency_ramp_start` | Hz | 扫频起始频率 | EOM |
| `frequency_ramp_stop` | Hz | 扫频终止频率 | EOM |
| `frequency_ramp_rate` | Hz/s | 扫频速率 | EOM |
| `power` | dBm | 输出功率 | EOM/MWGen |
| `power_ratio` | dB | 相对功率（attenuation） | MWGen |
| `phase` | rad | 相位偏移 | AWG |
| `offset` | V | 直流偏移 | AWG/电极 |
| `voltage` | V | 电压幅度 | 电极/AWG |
| `voltage_ao` | V | NI AO 电压 | NI AO |
| `digital_line` | — | 数字线值（0/1） | NI DO |
| `digital_mask` | — | 数字线掩码 | NI DO |
| `delay` | s | 通道延迟 | DG535 |
| `delay_reference` | — | 延迟参考通道（T1/T2/A/B） | DG535 |
| `trigger_source` | — | 触发源选择 | DG535 |
| `waveform_type` | — | 波形类型（SINE/DC/RAMP/PULSE/ARB） | AWG/VSG |
| `waveform_name` | — | 波形槽位名称（已上传波形标识） | AWG/VSG |
| `output_state` | — | 输出开关（ON/OFF） | AWG/VSG/EOM |
| `output_impedance` | Ω | 输出阻抗（50/HiZ） | AWG |
| `clock_frequency` | Hz | 采样时钟 | AWG/VSG |
| `modulation_type` | — | 调制类型（FSK/AM/FM/OFF） | MWGen |
| `modulation_frequency` | Hz | 调制频率 | MWGen |
| `modulation_depth` | % | 调制深度 | MWGen |
| `ramp_time` | s | 斜坡时间 | AWG |
| `burst_count` | — | 脉冲串个数 | AWG |
| `pulse_width` | s | 脉冲宽度 | AWG |
| `iq_state` | — | IQ 调制开关（0/1） | VSG |
| `arb_state` | — | 任意波形使能（0/1） | VSG |
| `trap_x` | — | Addressing X 偏置（非 SCPI，`XADJUST`） | Addressing 电脑 |
| `trap_y` | — | Addressing Y 偏置（非 SCPI，`YADJUST`） | Addressing 电脑 |

---

## 3. 设备 × 统一参数映射表

按 device_inventory.md 逐设备列出。所有设备均须实现 `name` → `port_type` 的映射。

> **映射约定**：
> - `Port` 列 = 实现的 Port ABC（`SetpointPort` / `WaveformPort` / `DigitalIOPort` / `AnalogOutputPort` / `PulseSequencePort` / `SerialPort`）
> - `Params` 列 = 该设备在 SetpointPort.set/get 中接受的统一参数名（逗号分隔）
> - `Native` 列 = 设备原生命令/方法（适配器内部使用，不暴露给桥接层）

### 3.1 NI DAQ — 2 张卡

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| NI_DAQ_DO | `DigitalIOPort` | `digital_line`, `digital_mask` | `PyDAQmx_fake.Task.DO.WriteDigitalLines` |
| NI_DAQ_AO | `AnalogOutputPort` | `voltage_ao` | `PyDAQmx_fake.Task.AO.WriteAnalogData` |

### 3.2 微波/射频发生器

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| MWGenerator_1 | `SetpointPort` | `frequency` | `visa.write('FREQ {val}e6')` |
| MWGenerator_2 | `SetpointPort` | `frequency` | `visa.write('FREQ {val}e6')` |
| MWCarrier | `SetpointPort` | `frequency` | `visa.write('FREQ {val} MHz')` |
| AWGGenerator (Keysight) | `SetpointPort` + `WaveformPort` | `frequency`, `power`, `phase`, `waveform_type`, `output_state` | `visa.write('SOUR1:FUNC DC')`, `SOUR1:VOLT:OFFSet` |
| AWG_Vx | `SetpointPort` | `offset`（mV） | `visa.write('SOUR1:VOLTage:OFFSet {val} mV')` |
| AWG_Vy | `SetpointPort` | `offset`（mV） | `visa.write('SOUR1:VOLTage:OFFSet {val} mV')` |
| AWG_Vz | `SetpointPort` | `offset`（mV） | `visa.write('SOUR2:VOLTage:OFFSet {val} mV')` |

### 3.3 EOM（电光调制器）

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| BlueEOM | `SetpointPort` | `frequency`（MHz）, `power`（dBm） | socket: `SOUR:FREQ {val} MHz`, `SOUR:POW {val} DBM` |
| RedEOM | `SetpointPort` | `frequency`（MHz）, `power`（dBm） | socket: 同上，IP 192.168.1.45 |
| RamanEOM | `SetpointPort` | `frequency`（MHz）, `power`（dBm） | socket: 同上，IP 192.168.1.16:2000 |

### 3.4 AOM / RF 辅助设备（socket 5025 SCPI）

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| 840 Trap AOM | `SetpointPort` | `frequency`, `power` | socket 192.168.1.18: `C2:BSWV FRQ,{val}Hz`, `C2:BSWV AMP,{val}Vpp` |
| OP Push AOM | `SetpointPort` | `frequency`, `power` | socket 192.168.1.31: 同上 |
| Coolmot AOM | `SetpointPort` | `frequency`, `power` | socket 192.168.1.11: 同上 |
| Coolpush AOM | `SetpointPort` | `frequency`, `power` | socket 192.168.1.11: 同上 |
| Repump | `SetpointPort` | `frequency`, `power` | socket 192.168.1.2: 同上 |
| Raman Repump | `SetpointPort` | `frequency`, `power` | socket 192.168.1.2: 同上 |
| RB1/2/3 | `SetpointPort` | `frequency`, `power`, `modulation_type` | socket 192.168.1.23/24: 同上 |
| Addressing fre/amp | `SetpointPort` | `frequency`, `power` | socket 192.168.1.24: 同上 |
| RamanModAWG | `SetpointPort` | `frequency`, `power` | socket: TBD |

### 3.5 3D 电极（SDG2042X × 8）

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| V000–V111（共 8 台） | `SetpointPort` | `voltage`（DC，V） | socket: `C{1|2}:BSWV WVTP,DC,OFST,{volt}` |
| > 备注 | — | 适配器负责按 channel 路由到对应 SDG2042X（8 台共享 IP 对） | 192.168.1.32/33/34/35 |

### 3.6 延时发生器

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| DelayGenerator_1 | `SetpointPort` | `delay`, `delay_reference`, `trigger_source` | VISA GPIB::2: `dlay {ch},{ref},{delay}e-9`, `tsrc 1` |
| DelayGenerator_2 | `SetpointPort` | `delay`, `delay_reference`, `trigger_source` | VISA GPIB::5: 同上 |

### 3.7 矢量信号发生器（VSG）

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| Sinolink SLVS44A | `SetpointPort` + `WaveformPort` | `frequency`, `power`, `iq_state`, `arb_state`, `waveform_name` | VISA+HISLIP + socket 5025: `SOURce{N}:BB:ARBitrary:STATe`, `SOUR{N}:FREQuency`, `C{N}:WVDT` |
| R&S SMM100A | `SetpointPort` + `WaveformPort` | `frequency`, `power`, `arb_state`, `waveform_name` | USB TMC: `SOURce{N}:BB:ARBitrary:STATe` |
| KSWVSG02（legacy） | `SetpointPort` + `WaveformPort` | `frequency`, `power`, `waveform_name` | VISA TCPIP: 同 Sinolink |

### 3.8 AWG（Siglent SDG 系列）

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| AWG Blue AOM（192.168.1.22 CH1/CH2） | `WaveformPort` + `SetpointPort` | `waveform_name`, `output_state`, `frequency`, `voltage` | VISA TCPIP: `C1:C2:OUTP ON`, `WVDT`, `BSWV FRQ/AMP` |
| AWG Addressing（192.168.1.24 CH2） | `WaveformPort` | `waveform_name`, `output_state` | 同上 |
| AWG SP_MW / SP_MW_DC（192.168.1.22） | `WaveformPort` + `SetpointPort` | `waveform_name`, `frequency`, `voltage` | 同上 |
| AWG PD_MW（192.168.1.22） | `WaveformPort` + `SetpointPort` | `waveform_name`, `frequency`, `voltage` | 同上 |

### 3.9 PulseStreamer

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| PulseStreamer（192.168.1.5:8050） | `PulseSequencePort` | `n_runs`, `final`（通过 PulseSequence 参数传递） | JSON-RPC: `stream(seq, n_runs, final)`, `startNow()`, `stop()`, `isRunning()` |

### 3.10 串口设备

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| Arduino（COM3, 115200） | `SerialPort` | 无参数（固定协议） | `serial.write(b'r')`（同步触发） |
| Freezing Pulse（COM5, TBD） | `SerialPort` | `frequency`, `power` | `serial.write(f'FREQ,{val}\\n')`（KDT259420 协议） |

### 3.11 Addressing 电脑（特殊）

| 设备 | Port | Params | Native 驱动 |
|---|---|---|---|
| Addressing 电脑（192.168.1.7:5025） | `SerialPort` | `trap_x`, `trap_y` | **非 SCPI**：`XADJUST,{val}`, `YADJUST,{val}` |

---

## 4. 命令前缀速查表

下表汇总各设备族的核心 SCPI 命令前缀，供适配器内部映射使用（来自 device_inventory.md 附录 B）：

| 族 | 命令前缀 | 适用设备 |
|---|---|---|
| Keysight EOM | `SOUR:FREQ`, `SOUR:POW` | BlueEOM, RedEOM, RamanEOM |
| Keysight AWG | `FREQ`, `SOUR1:FUNC`, `SOUR1:VOLTage:OFFSet` | MWGenerator_1/2, MWCarrier, AWG_Vx/Vy/Vz, AWGGenerator |
| Siglent SDG | `C{1\|2}:OUTP`, `C{1\|2}:BSWV WVTP/FRQ/AMP/OFST`, `C{1\|2}:WVDT`, `C{1\|2}:ARWV` | 所有 SDG2042X/AWG |
| R&S SMM100A | `SOURce{N}:BB:ARBitrary:STATe`, `SOURce{N}:IQ:STATe`, `SOURce{N}:FREQuency`, `SOURce{N}:POWer` | Sinolink SLVS44A, SMM100A, KSWVSG02 |
| DG535 | `tsrc`, `dlay` | DelayGenerator_1/2 |
| VSG .wv 格式 | `{TYPE:SMU-WV,0}`, `{CLOCK:...}`, `{SAMPLES:...}` | Sinolink SLVS44A |

---

## 5. 适配器参数映射示例

适配器内部维护一张 `{统一参数名: 设备方法/命令}` 映射表：

```python
# 示例：BlueEOM 适配器内部映射（伪代码）
class BlueEOMAdapter(SetpointPort):
    _PARAM_MAP = {
        "frequency":       ("SOUR:FREQ", "MHz",  lambda v, u: f"{v} {u}"),
        "power":           ("SOUR:POW",  "DBM",  lambda v, u: f"{v} {u}"),
    }

    def set(self, param, value, unit=""):
        cmd_template, default_unit, fmt = self._PARAM_MAP[param]
        actual_unit = unit or default_unit
        cmd = fmt(value, actual_unit)
        self._socket.send(f"{cmd_template} {cmd}")
```

---

## 6. sim-mode 路由

`sim/instrument_registry.json` 中的 `driver` 字段决定 sim-mode 路由：

| driver | sim 行为 | 对应 Port |
|---|---|---|
| `PyDAQmx_fake` | `PyDAQmx_fake.Task` → timeline CSV | `DigitalIOPort` / `AnalogOutputPort` |
| `DummySerial` | `stubs_pyserial.DummySerial` no-op | `SerialPort` |
| `pyvisa` | `stubs_pyvisa.StubInstrument` → SCPI Engine | `SetpointPort` / `WaveformPort` |
| `socket` | `socket.create_connection` → ScpiTCPServer → Engine | `SetpointPort` |

> ConnectionManager 在 sim-mode 下应透明传递，Port 实现无需感知模拟/真实。
