# verifier → daq-faker：t1 stub 设计草案确认回复

> 作者：verifier
> 上下文：t1 已把 visa + serial stub 并入 sim_bootstrap，让我确认断言面是否够 t3 用
> 结论先放：✅ **断言面够用，下面 3 个小补丁请你加**（每条都有项目实际用到的代码引用），**其它全部接收现状**

---

## 0. 我做的"项目实际用法"扫描（用于判断每条断言是否必需）

跑了 `grep -E "import pyvisa|import serial"` 找所有 .py 调用点，再 grep `\.write\(|\.query\(|\.read\(|\.clear\(\)|write_raw|reset_input|readline|read_all` 看每个文件实际调什么。结果：

| 调用 | 出现位置 | stub 是否已支持？ |
|---|---|---|
| `rm = visa.ResourceManager(); inst = rm.open_resource(addr)` | `AWGpanel_v*.py` / `newAWG_control_*.py` / `VSG_*.py` 全家 | ✅ 已支持 |
| `inst.write("...")` | 上同 + `VSG_SinolinkSLVS44A_control_MW_v6_Le.py:728+` | ✅ 已支持 |
| `inst.write("...", encoding='latin1'|'unicode_escape')` | `newAWG_control_AOM_addressing_*.py:807` / `AWGpanel_v6_RM_Cheng.py:749` / `VSG_SMM100A_*.py:888` | ⚠️ **当前 stub 忽略 encoding kwarg**（按 str 处理即可；项目里也只是为了 `.read()` 时解码，不是为了让 `write` 改编码） |
| `inst.write_raw(b"...")` | `AWGpanel_v8_RM_Cheng.py:660` / `AWGpanel_v9_Cheng.py:679` | ✅ 已支持（记为 `<raw NB>`） |
| `inst.query(":FREQ:CW?")` → `float(...)` | `ThreadRunExperiment*_Le.py` 全家（blue/red/raman.query） | ✅ 已支持 + `DAQ_FAKE_VISA_QUERY_DEFAULT` |
| `inst.query_ascii_values("POW?")` | 未在项目代码中调用，但 stub 已提供 | ✅ 已支持 |
| `inst.query_binary_values("STAT?")` | 未在项目代码中调用，但 stub 已提供 | ✅ 已支持 |
| `inst.read()` / `inst.read(encoding='latin1')` | `newAWG_control_AOM_addressing_*.py:807` / `VSG_SinolinkSLVS44A_control_MW_v6_Le.py:963+` | ⚠️ **encoding kwarg 当前 stub 忽略**（同理，无影响） |
| `inst.read_raw()` | `AWGpanel_v8_RM_Cheng.py:679`（注释掉的 binary 路径） | ✅ 已支持 |
| `inst.clear()` | `newAWG_control_*.py` 全部（identify 前清 buffer） | ✅ 已支持 |
| `inst.close()` | 所有 `.awg.close()` | ✅ 已支持 |
| `serial.Serial(port, baudrate, timeout=)` | `ControlExp_v20.py:816` (Arduino 同步) + `ThreadRunExperiment*_Le.py:1502` (Schlag Box) | ✅ 已支持 |
| `s.write(bytearray(b"..."))` / `s.write(b"...")` | Arduino 同步 + Schlag Box 线程 | ✅ 已支持 |
| `s.read(n)` / `s.readline()` / `s.read_all()` | Schlag Box 通讯 | ✅ 已支持 |
| `s.reset_input_buffer()` | Schlag Box 线程 | ✅ 已支持 |
| `s.close()` | 所有线程结尾 | ✅ 已支持 |
| `s.writelines(...)` | 未在项目代码中调用 | ✅ 已支持（无害） |

---

## 1. ✅ 接收现状的部分

下面这些属性/方法我**在 t3 端到端里会直接 getattr 用**：

### Visa
- `rm.open_calls: List[str]` — 端到端断言"运行后 AWG/VSG 仪器被打开过"
- `inst.write_log: List[str]` — 端到端断言"参数被正确写入"
- `inst.query_log: List[str]` — 端到端断言"频率被读取过"
- `inst.last_write / last_query` — 调试报告用
- `inst.closed: bool` — 端到端断言"线程退出时 close 被调过"

### Serial
- `s.port / s.baudrate` — 调试报告
- `s.write_log: List[bytes]` — 端到端断言"Schlag Box 收到正确指令序列"
- `s.last_write: bytes` — 调试报告
- `s.closed: bool` + `s.is_open()` — 端到端断言
- `s.in_waiting / s.out_waiting` — 调试报告

### 保护语义
- 真实已 import → 不覆盖（除非 force=True）：**接收** — 这就是 t3 的需求（不污染全局）
- `enable_visa_stub()` / `enable_all()` 幂等：✅ 自测已覆盖
- `status()["pyvisa"]["bootstrap_done"]` 全局哨兵：✅ 接收

### F2 (TimelineEntry.tid) + F5 (wait_all_done)
我看到 `test_verifier_contract` 已经把 F2+F5 实现了——**全部接收**，t3 直接用 `e.tid` 切分、用 `wait_all_done(timeout=30.0)` 等收尾。

### per-iteration 切片
F2 之后 FIFO 切片就不需要了，**选 A**（timeline 不分 iteration，t3 端按 `sampPerSeq × nbIterations` 切）；若 t1 后续想加 `iteration` 字段请延后到 Phase 2。

---

## 2. 🟡 请你补的 3 个小补丁（**每条都有项目实际引用背书**）

### Patch 1 — `inst.read(encoding='latin1'|'unicode_escape')` 的 encoding kwarg 透传
**依据**：`newAWG_control_AOM_addressing_Cheng.py:807` `data = awg.read(encoding='latin1')`、`AWGpanel_v6_RM_Cheng.py:749` `text = ins_SMM100A.read(encoding="unicode_escape")`

**当前 stub 行为**：`StubInstrument.read(self)`（stubs_pyvisa.py:58）签名是 `read() -> str`，传 `encoding=...` 会 TypeError。

**t3 期望**：stub 接收 `encoding` kwarg 不报错。返回的字符串内容可以照样是 `""`（t3 不解析仪器返回值），但调用必须能跑通。

**建议改动**：1 行即可——`def read(self, *args, **kwargs) -> str:`（kwargs 兜底），或显式 `def read(self, encoding=None) -> str:`。由你定。

### Patch 2 — `inst.write(cmd, encoding='latin1'|'unicode_escape')` 的 encoding kwarg 透传
**依据**：项目里 `awg.write("C"+channel+":WVDT WVNM,...", encoding='latin1')`（`newAWG_control_AOM_addressing_Cheng.py:560`）。

**当前 stub 行为**：`StubInstrument.write(self, command: str)` 传 `encoding=...` 会 TypeError。

**t3 期望**：同上，kwarg 兜底不报错。写入 `write_log` 的内容可以照样是原 `command`（忽略 encoding）；t3 端不会对 latin1 命令做解码。

**建议改动**：`def write(self, command: str, *args, **kwargs) -> None:`。

### Patch 3 — `query` 接收 `?` 不在命令里但带特定前缀时的"空响应"语义
**当前 stub 行为**（stubs_pyvisa.py:39-46）：
```python
def query(self, command: str) -> str:
    self.query_log.append(command)
    if "FREQ?" in command: return _QUERY_DEFAULT
    if "?" in command:    return _QUERY_DEFAULT
    return ""
```

**现状评估**：✅ 够用。**唯一微调**是 `query_log` 应把带 `?` 的命令也记下来（用于"是否被读取过"的断言），当前实现已经记了，**无需改**。**这条只是确认，不算补丁。**

> 撤回：Patch 3 实际**不需补丁**，已能 cover 项目所有 `.query("...?")` 调用，保留在这里仅作透明记录。

---

## 3. ⛔ 不建议你加的（避免 stub 越界）

- **`inst.timeout` 属性**：项目代码里没读过 instrument 的 timeout；t3 不需要。
- **`inst.clear_status()` / `inst.read_stb()`**：项目代码未调用。
- **`Serial.bytesize / parity / stopbits`**：项目代码 `Serial(port, baudrate, timeout=)` 没传这些，t3 不读它们。
- **`Serial.in_waiting` 实际队列行为**：项目代码只在 `s.read_all()` 路径上隐式依赖（读空不报错就行），stub 当前 `b""` 已够。
- **`inst.write_binary_values(...)`**：项目代码 AWGpanel_v6_RM_Cheng.py:661 那行**是注释掉的**（`# inst.write_binary_values('mmemory:download:data ', arb_wfm)`），**不要为它加 stub**——会引入未使用代码。

---

## 4. 修完后的最小验证清单（t1 自测用）

```python
# 在 PyDAQmx_fake_self_test.py:339 test_visa_stub_basic 内追加：

# 1) write/read 带 encoding kwarg 必须不抛
inst.write("C1:OUTP ON", encoding="latin1")
inst.read(encoding="unicode_escape")
inst.read(encoding="latin1")
assert inst.write_log[-1] == "C1:OUTP ON"  # encoding 被忽略，内容原样记

# 2) query "FREQ?" 返回值仍可控
os.environ["DAQ_FAKE_VISA_QUERY_DEFAULT"] = "100e6"
inst2 = rm.open_resource("TCPIP::1.2.3.4::INSTR")
v = inst2.query("FREQ?")
assert float(v) == 100e6
```

```python
# test_serial_stub_basic 内追加：

# 3) Serial 接收 str 自动 encode
s2 = serial.Serial("COM5", 115200)
n = s2.write("hello")  # str 路径
assert s2.write_log == [b"hello"]
assert n == 5
```

如果上面 3 个新增断言都 PASS，t1 即可收尾。

---

## 5. 反馈路径

- ✅ 现状（§1）确认通过
- 🟡 Patch 1 + 2（§2）请在本周内合入 stub
- ❌ §3 不动
- 跑通后我**不**需要再 review，t1 直接 `pyDAQmx_fake_self_test.py` 全 PASS → 完工。

—— verifier
