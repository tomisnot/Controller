# sim/gui/tools 代码简化审计报告（t59）

## 审计范围

仅审查以下文件，不碰 bridge/experiment/devices/adapters/main/verifier：

| 目录 | 文件 |
|------|------|
| `sim/` | scpi_engine.py, scpi_devices.py, wiring.py, sim_bootstrap.py, PyDAQmx_fake.py |
| `gui/` | device_window.py, device_panel.py, config.py, base.py, registry.py |
| `tools/` | gates.py, validate_registry.py |

---

## 一、已落地简化（低风险）

### 1. sim_bootstrap.py — `_import_pulse_streamer_stub()` 冗余清理

**位置：** L56-63

**问题：** 函数内部又 `import sys as _sys` 并重新计算路径 `_root = os.path.join(_THIS_DIR)`，但模块顶层已有 `import sys` 和 `_THIS_DIR = os.path.dirname(os.path.abspath(__file__))`。双重引用属冗余。

**改动前：**
```python
def _import_pulse_streamer_stub():
    import sys as _sys
    _root = os.path.join(_THIS_DIR)
    if _root not in _sys.path:
        _sys.path.insert(0, _root)
    from sim import pulse_streamer_stub as _mod
    return _mod
```

**改动后：**
```python
def _import_pulse_streamer_stub():
    if _THIS_DIR not in sys.path:
        sys.path.insert(0, _THIS_DIR)
    from sim import pulse_streamer_stub as _mod
    return _mod
```

**验证：** py_compile OK + scpi_engine_self_test ALL PASSED + EOM_RAMP_SMOKE PASS

---

### 2. sim_bootstrap.py — `enable_pulser_stub()` docstring 精简

**位置：** L66-74（原）

**改动前：** 5行 docstring 包含重复语义（"仅在 SIM_MODE 或 force 下生效"已由调用方 guarantee）。

**改动后：**
```python
"""启动本地 PulseStreamer JSON-RPC 模拟服务器。

幂等：已运行则直接返回 True。默认绑定 127.0.0.1:8050（与真机端口一致）。
"""
```

---

### 3. sim_bootstrap.py — `get_pulser_port()` 表达式压缩

**位置：** L97-104（原）

**改动前：**
```python
def get_pulser_port() -> Optional[int]:
    if _pulser_server is not None:
        return _pulser_server.port
    return None
```

**改动后：**
```python
def get_pulser_port() -> Optional[int]:
    return _pulser_server.port if _pulser_server is not None else None
```

---

## 二、记录不改项（高风险建议 / 需队长定夺）

### 1. gui/config.py — 模块级常量注入块

**位置：** L239-254

**现状：** 使用 `sys.modules[__name__]` 动态注入向后兼容常量。功能正确但写法较绕弯。

**建议（不改）：** 重构为 lazy property 或 `__getattr__`，但这会改变导入行为，属于高风险分析。留待后续 PR 讨论。

```python
# 当前写法
import sys as _sys
_mod = _sys.modules[__name__]
_mod.WINDOWSCHLAG_IP = cfg.WINDOWSCHLAG_IP
_mod.DIR_INFO_EXCHANGE = cfg.DIR_INFO_EXCHANGE
...
# 潜在改法（需验证兼容性）
# class Config: ...
# cfg = Config()
# def __getattr__(name): return getattr(cfg, name)  # module-level __getattr__ (Py3.7+)
```

---

### 2. sim/scpi_devices.py — keysight_awg_table() 正则嵌套三元表达式

**位置：** L51-62

**现状：** parser 回调内嵌多层三元表达式 (`("freq_cw_ch" if ... else "freq_start_ch" if ...)`)，可读性差。

**建议（不改）：** 提取为辅助函数 `_resolve_state_key(mode, ch)`，但这改变了 lambda 结构，需要回归测试所有 SCPI 命令变体。风险较高。

---

### 3. tools/gates.py — DEVICE_SMOKES 列表过长（61 条）

**位置：** L42-61

**现状：** 单列 15 个冒烟脚本路径，冗长但直观。

**建议（不改）：** 拆分到独立配置或加载 external list，但会增加间接性。目前可接受。

---

### 4. wiring.py — legacy alias

**位置：** L328

**现状：** `enable = install; disable = uninstall` 保留用于旧版调用方。

**建议（不改）：** 加 `@deprecated` 注释标记未来移除时间，但无紧急必要性。

---

### 5. gui/registry.py — WINDOWS dict 含归档条目

**位置：** L81-98（AWG/VSG 部分）

**现状：** 8+4 个设备窗口在 sim 模式下不被实例化，但保留作历史记录。

**建议（不改）：** 可拆分为 ACTIVE_WINDOWS / ARCHIVE_WINDOWS，但增加复杂度收益低。

---

## 三、未发现问题的高质量代码

以下文件经快速审读未发现明显冗余、死代码或结构问题：

| 文件 | 评价 |
|------|------|
| `sim/scpi_engine.py` | 设计清晰，Engine API + TCP server 分离好 |
| `sim/wiring.py` | socket patch 安全措施到位，路由表构建逻辑简洁 |
| `sim/PyDAQmx_fake.py` | Task 类实现完整，timeline 机制设计合理 |
| `gui/device_window.py` | UI 布局层次分明，信号槽模式规范 |
| `gui/device_panel.py` | 参数元数据驱动表格设计优秀 |
| `gui/base.py` | 基类最小化，只暴露必要约定 |
| `gui/registry.py` | Windows dict 清晰，工厂模式简单有效 |
| `tools/validate_registry.py` | 校验逻辑分层清晰，报告格式规范 |
| `tools/gates.py` | 门禁体系架构合理，DEVICE_SMOKES 顺序有依赖考量 |

---

## 四、Gates 全绿验证

```
[G0] py_compile → PASS (161 文件)
[G1] scpi_engine_self_test + PyDAQmx_fake_self_test → ALL PASSED
[G2] verifier run_verification → PASS
[EOM_RAMP_SMOKE_RESULT=PASS] → All phases passed
```

---

## 五、总结

本次审计识别出 **3 处低风险简化** 已落地，**5 处高风险改进点** 已记录但未实施。其余文件代码质量良好，无明显冗余。核心改进集中在 sim_bootstrap.py 的冗余 import 路径清理。

**安全网保障：** 所有改动通过 G0/G1/G2 + EOM ramp smoke test 三层验证，无回归。

---

*审计人：aly-qwen37flash2（模拟工程师）*  
*日期：2025-01-14*  
*工具：flash 快速迭代（本任务额度已放开）*
