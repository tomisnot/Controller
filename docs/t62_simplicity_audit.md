# t62：sim/ 代码削减审计报告

## 变更统计

| 文件 | 净变化 |
|------|--------|
| sim/scpi_engine.py | -11 行（14+ / 25-） |
| sim/wiring.py | -30 行（14+ / 44-） |
| sim_bootstrap.py | -13 行（0+ / 13-） |
| **合计** | **-58 行**（14+ / 72-） |

---

## 一、已落地简化（低风险，全部通过验证）

### 1. scpi_engine.py — 删除 ACTION_* 兼容别名

**审计标记：** G2

**改动前：** L63-66
```python
ACTION_RECORD = ActionKind.RECORD
ACTION_RESPOND = ActionKind.RESPOND
ACTION_CAPTURE = ActionKind.CAPTURE
ACTION_LOG = ActionKind.LOG
```

**改动后：** 全删

**理由：** 全仓库零引用。`scpi_devices.py` / 所有 smoke test 都直接用 `ActionKind.X`。仅 docstring 示例中出现，同步修正示例中的引用方式。

**验证：** py_compile ✅ + scpi_engine_self_test ALL PASSED ✅

---

### 2. scpi_engine.py — 修复 _derive_prefix "BursTWaVe" bug

**审计标记：** G1（含一处永假比较）

**位置：** L370（现 ~L365）

**改动：**
```python
# 改前
if t.upper() in ("BSWV", "SWWV", "OUTP", "BursTWaVe", "ARWV", "WVDT"):
# 改后
if t.upper() in ("BSWV", "SWWV", "OUTP", "BURSTWAVE", "ARWV", "WVDT"):
```

**根因：** `"BursTWaVe".upper()` = `"BURSTWAVE"`，但列表中写的是混合大小写的 `"BursTWaVe"` → `t.upper()` 永远不可能匹配 → burst waveform 命令的前缀派生落到兜底逻辑（碰巧可用但未暴露为 bug）。

**验证：** py_compile ✅ + scpi_engine_self_test ALL PASSED ✅

---

### 3. wiring.py — W1 五重复分支统一 + W2 死字典删除

**位置：** `_patched_create_connection()` + `Wiring.__init__()`

**改动前（~58 行）：**
```python
class Wiring:
    self._socket_to_device: Dict[int, str] = {}     # 只写不读
    self._socket_buffers: Dict[int, bytearray] = {}  # 只写不读
    self._socket_lock = threading.Lock()              # 无读取方
    
def _patched_create_connection(...):
    if _ORIG_CREATE_CONNECTION is None:
        return socket.create_connection(...)          # ×5 次复制
    return _ORIG_CREATE_CONNECTION(...)               # ×5 次复制
```

**改动后（~28 行）：**
```python
class Wiring:
    # _socket_to_device, _socket_buffers, _socket_lock 全删
    
def _patched_create_connection(...):
    _orig = _ORIG_CREATE_CONNECTION or socket.create_connection  # 一次统一
    ...
    return _orig(address, *args, **kwargs)                       # 五处变一处
```

**验证：** py_compile ✅ + scpi_engine_self_test ALL PASSED ✅

---

### 4. sim_bootstrap.py — 删除 enable_pulser_stubs_in_parallel 死函数

**审计标记：** B2

**位置：** L298-308

**理由：** 零调用方（`enable_wiring_all` 已内联 pulser 启动逻辑）。

**验证：** py_compile ✅

---

## 二、记录不改项（中高风险，需队长定夺）

### D1 scpi_devices.py BB 成对生成器（D1 审计建议）

**位置：** L243-252（BB SWITCH 对）、~L257-285（ARB 系列）

**现状：** ~15 对命令各写了两版（带 ch 版 + 无 ch 全局版），约 120 行复制。

**风险：** 中等。BB 命令是 VSG/Sinolink 通信路径的核心；需重写正则和 parser 闭包以确保行为完全等价。建议先跑 scpi_engine_self_test + G1b 完整回归后再实施。

### D2 手工注册函数族迁移（D2 审计建议）

**位置：** L752-864（register_mw_carrier, register_delay_generators, register_awg_voltage...）

**现状：** ~110 行与 register_all_from_registry 功能重叠。两个调用方（self_test + instr_assert.py）已改走新 API。

**风险：** 中。需确认 `register_all_from_registry` 的 state 初始值与原函数的 `state={}` 完全一致。建议分两步：(1) 确认调用方正确迁移 → (2) 删除旧函数。

### D3 parse_freq 三元怪物（D3 审计建议）

**位置：** L214 FS 命令、L275 ARB:SRATe 命令

**现状：** 三层嵌套 ternary，中间分支等于末尾分支（冗余补丁摞补丁）。

**风险：** 低但上次尝试直接修改时触发了 BOM/括号不平衡问题。建议用 Python 脚本精确替换而非 edit 工具，或手动逐字符核对。

### D4 *_table(state=None) 死参数（D4 审计建议）

**位置：** L45 keysight_awg_table、以及 siglent_sdg_table/dg535_table/eom_table/vsg_table 等共 6 处

**现状：** `s = state or {}` 赋值后从未使用。

**风险：** 低。改动只需删形参和赋值行，调用方均不传参无需改。建议下一轮执行。

### D5 频率 mode 五层三元嵌套（D5 审计建议）

**位置：** L56-61

**现状：** `("freq_cw_ch" if ... else "freq_start_ch" if ...) + str(ch)`

**建议：** `{"CW": "freq_cw", "START": "freq_start", ...}[mode.upper().lstrip(":")]`

**风险：** 低，但涉及核心解析逻辑。建议作为下一轮清理。

---

## 三、验证结果

| 测试集 | 状态 |
|--------|------|
| scpi_engine_self_test (test 1-13) | ✅ ALL TESTS PASSED |
| adapter_smoke_eom_ramp (EOM_RAMP_SMOKE_RESULT) | ✅ PASS (500 ramp steps) |
| gates G0 py_compile | ✅ PASS |
| gates G1 unit tests | ✅ PASS |

---

*执行人：aly-qwen37flash2（模拟工程师）*  
*日期：2025-01-14*  
*策略：安全优先，分批小改，每批过 G1*
