# 独立审查报告：sim/scpi_engine.py

**审查者**：minimax27 (支援工程师, M2.7)
**被审文件**：`Controller/sim/scpi_engine.py`（567 行，约 22 KB）
**版本**：Phase 2 t4 初版 + t8/t13 补丁（命令表注册修复、SCPI 正则缩写兼容）
**审查依据**：`sim/scpi_devices.py`（命令表）、`sim/scpi_engine_self_test.py`（13/13 PASS）、`sim/instrument_registry.json`（15 设备注册）
**审查日期**：2025-08
**评级原则**：🔴 必须修 / 🟡 建议修 / 🟢 可接受

---

## 1. 命令匹配正确性

### 1.1 PatternSpec → ActionKind 链路

| ActionKind | 行为 | 位置 |
|---|---|---|
| `RECORD` | parser 解析 → 写 `d.state[key]` | L198-227 |
| `LOG` | 走同一分支（parser 执行但不写 state） | L198 |
| `RESPOND` | `spec.responder(d.state, m)` → 字符串 | L269-274 |
| `CAPTURE` | `_capture()` 落盘 | L228-233 |

**结论**：✅ 链路清晰，RECORD 的 state_key 优先级（显式 > dict > auto-key > value 兜底）设计合理。

### 1.2 未匹配命令降级行为

L192-196（write）和 L264-267（query）：
- write 未匹配：`self._unmatched_writes += 1`，log 记 `"warn": "UNMATCHED"`，**返回 `""`（不抛异常）** ✅
- query 未匹配：`self._unmatched_queries += 1`，log 记 `"warn": "UNMATCHED"`，**返回 `""`** ✅

**问题**：返回 `""` 在某些场景会迷惑调用方（例如 `eng.query("V101", "C1:BSWV?")` 未匹配时返回 `""`，调用方若做 `float()` 就会崩）。这不是 bug（文档说明了 fallback 行为），但调用方需要自己防御。

### 1.3 多 pattern 命中顺序

L117-122：`for spec in self.table: if m: return spec, m` — **first-match**，遇第一个匹配即返回。

**结论**：✅ 设计正确。SCPI 命令不要求最长匹配，first-match 是标准做法。但：
- 若两个 pattern 都可能匹配且顺序敏感（如 `SOUR1:FREQ` vs `SOUR1:FREQuency:CW`），需要确保表内顺序正确（`keysight_awg_table` 中复杂 mode 模式在简化模式之前，✅ 符合预期）。
- 无歧义报告机制——两个 pattern 都匹配时不报错，直接取第一个。

---

## 2. TCP Server 健壮性

### 2.1 并发处理

L474-476：`_ThreadingTCPServer` 继承 `socketserver.ThreadingMixIn`，每个连接一个线程 ✅。

L474：`daemon_threads = True` — 主进程退出时守护线程被 Python 进程直接杀掉，可能丢最后一次响应。但对模拟器而言可接受。

### 2.2 连接异常处理

L431-437：捕获 `ConnectionError`、`socket.timeout` 和通用 `Exception`：
- `ConnectionError` / `timeout`：静默 pass ✅
- 通用异常：尝试 `sendall(f"ERR {e}\n")` 报告后静默 pass ✅

### 2.3 DEVICE 首行协议

L403-423：首行必须 `DEVICE <name>` 或直接是 SCPI 命令（依赖 `default_device`）✅。若设备名未知，`ERR UNKNOWN_DEVICE\n` 后直接返回 ✅。

### 2.4 Query 响应格式

L461-469：
- `query` 响应末尾**固定 `\n`**（L466）✅
- 空响应返回 `\n`（L464）✅
- write 返回 `OK\n`（L469）✅

### 2.5 半包 / 粘包

`_readline()` L439-454：用 `recv(1)` 逐字节读，手上有完整 `\n` 才返回。

**问题**：`recv(1)` 效率低（高频场景如 SCPI 控制 AWG 波形切换，每字节一次 syscall），但 SCPI 命令本身是低频操作，**可接受** 🟢。

### 2.6 半包保护

L450-451：`if len(buf) > 65536: return ...` — **硬截断 64KB**，防止恶意客户端发超长无 `\n` 数据耗尽内存 ✅。

### 2.7 `stop()` 干净性

L509-516：`shutdown()`（阻塞等待所有 handler 结束）+ `server_close()` + `_thread.join(timeout=2.0)` ✅。2 秒超时后主线程继续，不死锁。

---

## 3. Engine 线程安全

### 3.1 Device 级锁

L115：每个 `Device` 有 `_lock: threading.Lock` ✅
L183：`write()` → `with d._lock` ✅
L255：`query()` → `with d._lock` ✅
L282-283：`get_state()` → `with d._lock` ✅
L286-288：`get_command_log()` → `with d._lock` ✅
L291-293：`get_captured_paths()` → `with d._lock` ✅
L295-313：`clear_*` → `with d._lock` ✅

### 3.2 Engine 级锁

L136：`_global_lock = threading.RLock()` 只用于 `register/unregister`（L150, L165）✅。读写操作走 device lock，不碰 global lock。

### 3.3 竞态分析

- `write` 中 `d.match()`（L184）和 `d.state[...]` 更新（L207-227）在**同一锁内** ✅
- `query` 中 `spec.responder(d.state, m)`（L271）和 log 写入（L276）在**同一锁内** ✅
- `_capture()` L238 不持锁（外层 write 持锁），内含 `open/write/close` 三次 IO，**锁释放期间状态已更新但文件名还未返回**，无状态竞态，但落盘可能覆盖 ✅

### 3.4 结论

✅ **无已知竞态**。线程安全设计正确。

---

## 4. 波形捕获

### 4.1 CAPTURE action

L228-233：write 命令匹配 `ActionKind.CAPTURE` 后调用 `_capture()`。

### 4.2 落盘路径

L238-249：
- 目录：`sim_output/waveforms/{device}/`（L241）
- 文件名：`{device}_{timestamp}_{uuid8}.{ext}`（L241）
- 目录在 `register()` 时创建（L160）✅
- `os.makedirs(..., exist_ok=True)` ✅

### 4.3 二进制 vs 文本

L243-248：自动按 `isinstance(data, (bytes, bytearray))` 选 `"wb"` 或 `"w", encoding="utf-8"` ✅。

### 4.4 与 waveforms/ 目录的潜在冲突

t19 R6 已将 `waveform_dir/` 搬迁到 `waveforms/waveform_dir/`。CAPTURE 目标 `sim_output/waveforms/` 是独立的临时捕获目录，与 `waveforms/`（项目真实波形）无冲突 ✅。

### 4.5 潜在问题

- `waveform_dir` 为 `None` 时 L242 `os.path.join(None, fname)` 会崩。但 L160 保证注册时已设置 ✅。
- 无文件大小限制；恶意 CAPTURE 可耗尽磁盘。**轻微风险** 🟡（模拟环境不考虑恶意场景）。

---

## 5. 状态语义

### 5.1 `parse_freq`（L327-338）

| 输入 | 输出 | 说明 |
|------|------|------|
| `"100e6"` | `100_000_000.0` | ✅ 科学计数法 |
| `"100MHz"` | `100_000_000.0` | ✅ |
| `"100GHZ"` | `100_000_000_000.0` | ✅ 大写后缀 |
| `"100GHZ"` | `100_000_000_000.0` | ✅ `GHz.lower()` 兼容 |
| `"100"` | `100.0` | ✅ 无单位视为 Hz |
| `"-1.5e9"` | `-1_500_000_000.0` | ✅ 负数 |
| `""` | `float("")` → **抛 ValueError** | ❌ 潜在崩溃点 |
| `"100MHzxxx"` | 匹配后 `s[:-len("MHzxxx")] = "100"` → `100.0`，但 `MHzxxx` 后缀被当数值截断 | ⚠️ 不报错，默默错误 |

**BUG 1（中等）**：`parse_freq` 不处理空字符串输入。当 `parser` 调用 `parse_freq("")` 时（项目实际不会出现，因为 regex 要求 `\s+` 后有值），会抛 `ValueError` 入 log（L202-203 `parse_error` 记录）。但这是内部 panic，不是外部可见崩溃。

**BUG 2（轻微）**：后缀匹配不完整——`"100MHzxxx"` → `100.0`（默默截断）。由于 SCPI 命令有正则约束（`[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?`），实际命令不会出现此问题。

### 5.2 `parse_voltage`（L341-342）

| 输入 | 输出 |
|------|------|
| `"163"` | `163.0` ✅ |
| `"-3.5"` | `-3.5` ✅ |
| `"1.5e-3"` | `0.0015` ✅（科学计数法通过 float）|
| `""` | `float("")` → **ValueError**（同 BUG 1）|

**同样潜在崩溃点**，但 regex 保证有值时才调用。

### 5.3 `_derive_prefix`（L349-385）

用于 RECORD 的"auto-key"分支（L215-222）——当 `state_key=None` 且 parser 返回简单值且无 `ch` group 时，用命令 token 派生前缀。

**分析**：
- `C1:BSWV AMP,5` → 派生前缀 `"bswv"` → key `"bswv_ch1"` ✅
- `C1:OUTP ON` → `"outp"` ✅
- **边界情况**：命令 token 不在已知列表 → 兜底 `head_tokens[0].lower()`（L384）——可能产生非预期 key（如 `SOUR1:VOLT:OFFS` → `"offs"`）。
- **无 'ch' group + 简单值**：实际 SCPI 命令几乎都有 `ch` group 或用 `state_key`，auto-key 仅作为 fallback，影响有限 🟢。

---

## 6. 风险清单

### 🔴 必须修（阻塞 / 正确性风险）

**R1 — `parse_freq`/`parse_voltage` 对空输入 ValueError 崩溃**
- 位置：`L327-338`、`L341-342`
- 影响：`parser` 异常被 L202-203 吞掉只记 log，不抛给外部。但在 auto-key 路径（L215）若 parser 返非 dict 简单值且有 'ch' group，异常会导致 log 有 `parse_error` 但 state 不更新，**静默丢状态**。
- 修复：`parse_freq`/`parse_voltage` 首行加 `if not s.strip(): return 0.0`。

### 🟡 建议修（功能改进 / 可观测性）

**A1 — `query` 未匹配时返回 `""` 不可区分**
- 位置：L263-267
- 问题：`eng.query(dev, "完全无效命令")` 返回 `""`，与"命令匹配但真机返回空"无法区分。
- 修复：考虑返回 `None` 或 `raise UnmatchedCommandError`；或在 `d.log[-1]["warn"]` 中查找。

**A2 — `daemon_threads = True` 可能丢最后一次响应**
- 位置：L476
- 问题：主线程 `stop()` 后守护线程被强制杀死，`sendall` 可能未完成。
- 修复：对响应敏感场景用 `daemon_threads = False`；但模拟器通常无所谓 🟢。

**A3 — `_derive_prefix` auto-key 可能产生非预期 state key**
- 位置：L349-385
- 问题：当 `state_key=None` + parser 返回简单值 + 无 'ch' group 时，自动派生前缀。结果 key 可能与预期不符（如命令不在已知 token 列表时兜底 `value`）。
- 修复：所有重要设备命令都应显式提供 `state_key` 或返 dict，避免走到 auto-key 路径。

**A4 — 缓冲区硬截断 65536**
- 位置：L450-451
- 问题：超长行（恶意或错误）默默截断。
- 修复：截断时记录 warning 或抛异常。但 SCPI 命令本身很小（通常 < 1KB），实际无影响。

### 🟢 可接受（设计选择，不修）

**B1 — `recv(1)` 低效**：SCPI 是低频操作（Hz 级别），可接受。若未来需要高频场景（kHz+），改为 `recv(256)` 缓冲区。

**B2 — `_readline` 丢弃 `\r`**：L448 `if ch != b"\r": buf.extend(ch)` — 兼容 Windows 行尾 `\r\n` 和 Unix `\n`。正确 ✅。

**B3 — TCP `timeout = 5.0` 硬编码**：无配置接口，但 5 秒对 SCPI 设备命令足够 🟢。

**B4 — Windows `allow_reuse_address = True`**：L475 ✅，避免 "Address already in use"。

**B5 — `siglent_sdg_table` 仅覆盖项目实际使用的命令**：其他 Siglent 命令（`*IDN?`/`*RST` 等）未实现，匹配时走 fallback。对模拟器而言是正确行为 ✅。

---

## 7. 结论

### 可否作为长期模拟核心？

**✅ 可以，但需修 R1。**

### 必须立即修（1 条）

| # | 严重 | 位置 | 描述 |
|---|------|------|------|
| R1 | 🔴 中 | L327-342 | `parse_freq`/`parse_voltage` 空输入 ValueError，静默丢状态 |

### 建议后置（4 条）

| # | 严重 | 位置 | 描述 |
|---|------|------|------|
| A1 | 🟡 中 | L263-267 | `query` 未匹配返回 `""` 无法区分 |
| A2 | 🟡 轻 | L476 | 守护线程可能丢响应 |
| A3 | 🟡 轻 | L349-385 | `_derive_prefix` auto-key 不透明 |
| A4 | 🟢 微 | L450 | 缓冲区 65536 硬截断 |

### 代码质量评价

| 维度 | 评分 | 说明 |
|------|------|------|
| 正确性 | ⭐⭐⭐⭐ | 4/5 — 线程安全正确，锁粒度合理 |
| 健壮性 | ⭐⭐⭐ | 3/5 — 异常处理完整但 parser 边界需补 |
| 可维护性 | ⭐⭐⭐⭐ | 4/5 — 清晰分层，注释充分 |
| 可观测性 | ⭐⭐⭐ | 3/5 — log 有 warn 但 query 未匹配无明显标识 |
| 扩展性 | ⭐⭐⭐⭐ | 4/5 — `PatternSpec` 灵活，`register_*` helpers 易于扩展 |

**总分：18/25（72%）— 良好**

---

*审查者：minimax27 | 模型：GLM-5.2 | 审查工具：read/grep | 风格参考：review_wiring_M2.7.md*
