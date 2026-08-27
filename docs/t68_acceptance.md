# t68 验收标准·复杂族 AWG/VSG 迁移单表（P0b-3）

> **依赖**：t65（P0a 说明书单表落地公共层）完成后开工  
> **作者**：aly-flash2（t21 AWG/VSG 旧版研读作者 + t4/t12/t21/t42/t46/t57/t63 设备相关经验）  
> **规范**：全员强制 v0.1，交付验收三段式

---

## 一、事实断言

### 1.1 迁移目标适配器清单

| 文件 | 类名 | 旧声明 → 新声明 | kind 值 |
|------|------|----------------|---------|
| `devices/adapters/awg.py` | `SiglentSDGAdapter`（+子类 BlueAWGAdapter/BlueAWGAdapter_CH2/AddressingAWGAdapter/SPMWAWGAdapter/PDMWAWGAdapter） | `_SUPPORTED_PARAMS = ("frequency","voltage","offset","phase","output_state","waveform_type")` → `_PARAMS` | `"complex"` |
| `devices/adapters/vsg.py` | `VSGAdapter` | `_SUPPORTED_PARAMS = ("frequency","power","arb_state","iq_state","output_state")` → `_PARAMS` | `"complex"` |
| `devices/adapters/vsg.py` | `SM100AAdapter(VSGAdapter)` | 覆写 `_SUPPORTED_PARAMS = ("frequency","power","arb_state","output_state")` → 覆写 `_PARAMS`（无 iq_state） | `"complex"` |

### 1.2 _PARAMS 单表内容

**SiglentSDGAdapter（AWG）**：
```python
_PARAMS = {
    "frequency":       dict(aliases=("freq",),        type="float", unit="Hz",     timing=True),
    "voltage":         dict(aliases=("volt",,"amp"),  type="float", unit="Vpp",   timing=False),
    "offset":          dict(aliases=("ofst",),        type="float", unit="V",     timing=False),
    "phase":           dict(aliases=("phse",),        type="float", unit="deg",   timing=False),
    "output_state":    dict(aliases=("outp",),        type="enum",  options=("ON","OFF")),
    "waveform_type":   dict(aliases=("wvtp",),        type="enum",  options=("SINE","DC","RAMP","PULSE","ARB")),
}
COMMAND_PATTERNS = ...   # 复杂模式（见 §1.3）
```

**VSGAdapter**：
```python
_PARAMS = {
    "frequency":     dict(aliases=("freq",),      type="float", unit="Hz",     timing=True),
    "power":         dict(aliases=("pow",),       type="float", unit="dBm",    timing=False),
    "arb_state":     dict(aliases=("arb",),       type="enum",  options=("ON","OFF")),
    "iq_state":      dict(aliases=("iq",),        type="enum",  options=("ON","OFF")),
    "output_state":  dict(aliases=("outp",),      type="enum",  options=("ON","OFF")),
}
COMMAND_PATTERNS = ...   # 复杂模式（IQ/ARB/WSEGment 序列）
```

**SM100AAdapter**：继承基类 + 删除 iq_state。

### 1.3 命令知识声明（COMMAND_PATTERNS）

AWG/VSG 为复杂设备（波形上传需多步序列），不用简单模板，使用 Python set + 命令模式：

```python
# siglent_sdg_command_patterns.py 风格的常量或直接在适配器内定义
COMMAND_PATTERNS = {
    "waveform_upload": ["C{ch}:OUTP OFF", "C{ch}:BSWV WVTP,ARB", 
                         "C{ch}:WVDT WAVENAME,<name>,FREQ,<f>,AMPL,<a>,OFST,<o>,PHASE,<p>,WAVEDATA,<data>",
                         "C{ch}:OUTP ON"],
    "set_frequency":   ["C{ch}:BSWV FRQ,{value}Hz"],
    "set_power":       ["C{ch}:BSWV AMP,{value}Vpp"],
    # ... etc.
}
# 或简化为：暴露一组命令元组作为命令知识（与 bridge.ports.COMMAND_PATTERNS 约定一致）
```

### 1.4 兼容性保证

- 旧代码引用 `_SUPPORTED_PARAMS` 的属性访问应通过兼容层继续工作（bridge/ports._declared_param_names() 已实现：有 _PARAMS → 按 dict 键序；否则 fallback 到旧属性）
- `bridge.ports.DevicePort._resolve_param()` 对 _PARAMS 适配器的别名解析必须正确
- `bridge.ports.DevicePort._timing_params()` 返回正确的可时序参数列表

### 1.5 不改动旧功能清单

| 功能 | 保证不变 |
|------|---------|
| set/get 命令发送逻辑 | 仅改声明，不改 set()/get() 实现 |
| sim mode 路由 | wiring.py 探测不动 |
| socket 后端连接复用 | ConnectionManager 不动 |
| waveform upload 二进制传输 | latin-1 编码逻辑不动 |
| Channel 1/2 区分 | DEFAULT_CHANNEL 不动 |

---

## 二、真实路径验证

### 2.1 冒烟测试覆盖

```bash
# 走主程序启动链（enable_all，非 enable_wiring_all）
SIM_MODE=1 py -3.10 sim/p3a_api_smoke.py  # 现有 P3a smoke 应继续绿
SIM_MODE=1 py -3.10 tools/gui_block_grid_smoke.py  # 设备页自测应继续绿
```

### 2.2 等价性验证

- `SiglentSDGAdapter._declared_param_names()` == 原 `("frequency","voltage","offset","phase","output_state","waveform_type")` 顺序一致
- `VSGAdapter._declared_param_names()` == 原 `("frequency","power","arb_state","iq_state","output_state")` 顺序一致
- `SM100AAdapter._declared_param_names()` == 原 `("frequency","power","arb_state","output_state")` 顺序一致（无 iq_state）
- 所有 alias 解析能命中规范名：
  - `"freq" → "frequency"` ✅
  - `"pow" → "power"` ✅
  - `"volt"/"amp" → "voltage"` ✅
  - `"mod" → ???`（AWG 无 modulation，RF才有）✅
  - `"outp" → "output_state"` ✅

### 2.3 Bridge 集成测试

- `bridge.get_adapter(name)` 对所有 AWG/VSG 设备名返回正确类型实例
- `bridge.set(device_name, param, value)` 对所有声明参数执行不抛异常（sim mode stub）
- `bridge.get(device_name, param)` 回读不抛异常（sim mode）

### 2.4 GUI 集成测试

- `DevicePage` 渲染时 `_probe_adapter_params()` 读取新 `_PARAMS` 正确生成参数行
- launcher 块快捷参数选取逻辑（QUICK_PARAMS ∩ adapter supported params）仍正确
- 折叠块 header 去状态文字后不影响指示灯/菜单功能（t63 收尾已验证）

---

## 三、用户视角走查记录

### 3.1 操作路径模拟

1. **打开 DeviceOverview tab → 查看设备块网格**
   - 期望：32 台设备正常显示，AWG/VSG 启动器块正常
   - 观察点：参数行数量是否与声明一致（AWG 6 行/VSG 5 行/SM100A 4 行）

2. **展开一个普通设备块（如 BlueEOM）→ 检查参数行**
   - 期望：参数名、单位显示正确
   - 观察点：单位符号（Hz/dBm/Vpp/deg）、类型标识

3. **点击 AWG/VSG 启动器块的"打开独立窗口"**
   - 期望：旧版独立窗口正常弹出（P3 保留习惯）
   - 观察点：波形编辑器、频率/幅度设置区域完整

4. **轮询灯色变化（2s tick）**
   - 期望：绿灯↔红灯切换正常，颜色语义不变
   - 观察点：header 36px 高度不变、箭头+名称+灯色布局不乱

5. **点击加号热加载新 UI 模块**
   - 期望：loader.load_py_file 校验（build_body 鸭子）仍通过
   - 观察点：新块加入网格、列数自适应

6. **实验运行中操作**
   - 期望：delete/disconnect/重连动作被防呆拒绝
   - 观察点：指示灯菜单项置灰而非消失

### 3.2 已知风险

| 风险 | 影响 | 缓解 |
|------|------|------|
| _declared_param_names() 排序与 t58 声明不同 | GUI 参数行顺序可能变化 | 确保 dict key 序与旧 tuple 一致 |
| SM100AAdapter 的 _SUPPORTED_PARAMS 是 Tuple[str,...] 不是 list | 如果兼容层假设了 list | 已在 _declared_param_names 处理 tuple/list/generic iterable |
| 复杂设备 COMMAND_PATTERNS 未完全实现 | P4 时序自动接入暂缺 | P0 阶段只加占位符，不影响 P1-P3 |

---

*本文档为 t68 验收标准草案，待 t65 完成后可开始实施。*
