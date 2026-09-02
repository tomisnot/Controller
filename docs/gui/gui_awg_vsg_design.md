# 谋划·AWG/VSG UI 方案（t57 / f2）

> **任务**：t57 (f2)｜作者：aly-flash2（t21 legacy_page_awg_vsg 作者 + 设备参数分类作者）  
> **目标**：为 AWG/VSG 设计新版 GUI 形态——不是简单"启动器块"，而是完整的用户体验。  
> **只读谋划，不写代码。**  
> **版本日期**：2025-07-14

---

## 0. 一页结论

| 维度 | 核心事实 | 对新版 UI 的直接影响 |
|------|---------|---------------------|
| **用户操作习惯** | 8 个独立浮动窗口并发编辑（同时开 SP MW 与 PD MW 并排对比波形） | ❌ 不能合并到一个面板流内替代独立窗口；独立窗口是 P3-5 红线 |
| **运行时参数消费** | configInstru() **不调用**子窗口 updateAWG()！直接 TCP 写稳态频率/幅度 | 波形上传只在**实验前准备阶段**；运行中只需回读当前值 |
| **Lock-from-Dummy** | LockThread(QThread) 0.1s 轮询 dummy.txt → 参数更新 → upload 波形 | 后台服务族**不可删除**，是 SuperLoop 扫描波形的物理通路 |
| **is_ready 门禁** | are_alldevices_ready = Schlag×3 + 8×AWG + VSG | 总览页状态灯必须覆盖这 12 项就绪位 |
| **VSG 三型号** | Sinolink SLVS44A(主) + SMM100A(kj) + KS(guo_kj)，各不同 SCPI/协议 | UI 需按型号差异化显示，legacy(hidden) 策略同 t8 决策 |
| **波形文件体系** | Python 模块 waveforms/*.py → 编译 .bin/.wv → 参数存档 params/*.txt | 新版的 `upload_waveform` bridge 需要暴露此能力 |
| **Amplitude Feedback** | Addressing AWG 独有的闭环自动调幅系数 | 必须在 UI 上可见（coeff/bool/时间戳） |

**推荐终案（基于 C6 折中共识）**：Tab 内放**快捷入口面板**（各子窗口"打开"按钮 + 状态指示灯 + 只读波形/IQ 预览缩略图），完整编辑仍在独立窗口进行。预览满足 P2-5 红线，入口保住多窗口习惯——零习惯损失。

---

## 1. AWG 现状盘点

### 1.1 活跃子窗口一览

| 子窗口 | 寄存器名 | IP | 通道 | 控制设备 | 关键波形 | 特有功能 |
|--------|---------|-----|------|---------|---------|---------|
| **AWG_blue_red** | AWGGenerator | 192.168.1.22 | 2ch | Siglent SDG6022X | gaussian_v2 / gaussian_plus_deexc_v10 | Blue(420nm)+Red(1013nm)双Rydberg激光 |
| **AWG_addressing** | AWG_AOM_Address ing | 192.168.1.24 | 1ch | AOM寻址 | microwave_four_pulses_v2 | ⚡ Amplitude Feedback 自动调幅 |
| **AWG_singleAddressing** | TBD | — | 1ch | 单点寻址 | — | — |
| **AWG_250MHz** | TBD | — | 1ch | 高速寻址(250MHz采样) | — | 更高采样率 |
| **AWG_SP_MW** | AWG_SP_MW | — | 1ch | MW SP激发 | — | — |
| **AWG_SP_MW_DC** | AWG_SP_MW_DC | — | 1ch | MW SP DC模式 | — | — |
| **AWG_PD_MW** | AWG_PD_MW | — | 1ch | MW PD激发 | — | — |
| *(AWG_ionization)* | *(废弃)* | — | — | — | — | ❌ registry无登记 |

### 1.2 OneAWG 核心类功能清单（所有子窗口共用 ~900 行模板）

| 编号 | 功能 | 类型 | 实时性 |
|------|------|------|--------|
| B-F1 | 稳态(Sine)设置 | 配置 | 一次性 |
| B-F2 | 任意波形加载(.py模块) | 配置 | 一次性 |
| B-F3 | 波形参数编辑(N×QLineEdit) | 编辑 | 交互式 |
| B-F4 | 计算+上传(waveform→SCPI→verify) | **核心** | 交互式 |
| B-F5/B-F6 | 手动保存/加载参数文件(\t分隔) | 持久化 | 按需 |
| B-F7 | 实验流程自动保存(params/*.txt) | 自动 | 实验结束触发 |
| B-F8 | Amplitude Feedback 自动调幅 | **运行中** | 实时更新 |
| B-F9 | Lock from Dummy 后台跟踪 | **运行中** | 0.1s轮询 |
| B-F10 | 波形可视化预览(matplotlib) | 显示 | 随update刷新 |
| B-F11 | 设备ID探测(*IDN?) | 诊断 | 初始化时 |
| B-F12 | is_ready旗标 | 状态 | 每次upload后 |
| B-F13 | change_waveform组合操作 | 内部方法 | upload级 |
| B-F14 | Reset AWG硬件复位 | 维护 | 手动 |

### 1.3 隐藏功能分析（最易遗漏的关键点）

| # | 功能 | 位置 | 风险 |
|---|------|------|------|
| H1 | 8个子窗口独立并发（QMainWindow浮动） | ControlExp L1365-1396 | ⚠️ **极高**：合并到面板流会破坏"并排看波形"习惯 |
| H2 | 参数批量自动保存 | saveParams_auto_bis | ⚠️ 高：新版本的同步机制必须兼容 |
| H3 | configInstru 不触发 updateAWG | ThreadRunExperiment...L676-875 | 🔴 **致命**：运行时更新稳态值不走子窗口界面！波形上传只在实验前 |
| H4 | LockThread QThread 后台轮询 | each sub-window | ⚠️ 高：SuperLoop扫描的物理通路，不可删 |
| H5 | is_ready 12项门禁 | are_alldevices_ready L1437-1456 | ⚠️ 中：总览状态灯数据来源 |
| H6 | waveform命名约定 | waveforms/waveform_dir/\*.py | 低：文档化即可 |

### 1.4 关键发现：configInstru 的消费真相

```
experiment运行时(configInstru L676-875):
├─ "Addressing amp" → 直连TCP写 C1:BSWV AMP,<val> ← 不走子窗口界面
├─ "RB1 fre"        → bridge → Siglent设频
└─ ❌ configRydbergBluefre1() 已被注释 → 不在运行时使用
```

这意味着：
- **波形编辑（B-F2~B-F4）只在实验前准备阶段使用**
- **运行时的"改参数"是通过 configInstru → 直接TCP写稳态值**
- 子窗口界面的核心价值 = **一次上传完整波形序列**

---

## 2. 可选 UI 形态（3种）

### 2.1 方案 A：tab内嵌快捷入口 + 只读预览（推荐·终案 C6 采纳）

**布局**（每个 tab 内）：
```
┌──────────────────────────────────────────────┐
│ Tab "AWG"                                    │
├──────────────────────────────────────────────┤
│ ┌──────┐  ┌──────┐  ┌──────┐  ┌──────┐      │
│ │🪟SP  │  │🪟PD  │  │🪟Addr│  │🪟Blue│  ← 8个入口卡片
│ │[▶][■]│  │[▶][■]│  │[▶][■]│  │[▶][■]│     │   [▶]=已连接 [■]=断开
│ │Freq:│  │Power:│  │Coeff:│  │Ch2:│    │   ← 最近回读值
│ │100Hz│  │-10dBm│  │1.0x │  │420nm│    │   ← 快捷回读(1行)
│ └──────┘  └──────┘  └──────┘  └──────┘      │
│                                              │
│ ── 波形预览区（可切换多个子窗口的波形缩略） ──  │
│ ┃ ┃ ┃ ┃ ┃ Waveform preview: SP_MW           │
│ ┃ ┃ ┃ ┃ ┃ pyqtgraph plot                     │
│                                              │
│ ── 折叠块详情（展开某卡片） ──                  │
│ ▶ SP_MW                                      │
│   ├── 波形选择: [微波脉冲_v3 ▼]                │
│   ├── 采样率: 1200 MHz                        │
│   ├── Upload 波形预览: [pyqtgraph缩略图]      │
│   └─ 🪟 打开独立完整窗口（完整编辑器）          │
└──────────────────────────────────────────────┘
```

**包含内容**：
- 每个 AWG 一个入口卡片（Button + StatusLight + 最近值）
- 波形预览缩略图区（pyqtgraph，点击卡片切换显示哪个波形）
- 折叠展开块：基本信息 + "打开独立窗口"按钮
- 波形预览第一数据源 = 编辑器本地数组（P2-5 红线修正后的原则）

**代价**：
- 需要 bridge.upload_waveform 接口暴露波形预览数据（已有 scpi_engine WVDT 捕获）
- 需要为 7 个独立窗口建立连接状态追踪

**与旧习惯契合度**：⭐⭐⭐⭐⭐（完全保留，入口只是"一键打开现有窗口"）

**P3 符合度**：⭐⭐⭐⭐⭐（零改变，旧习惯完全保留）

---

### 2.2 方案 B：块内嵌完整编辑（激进改造）

**布局**（在 BlockWidget body 内完成全部编辑）：
```
┌──────────────────────────────────────────────┐
│ ▶ SP_MW                                        │
│  波形选择: [微波脉冲_v3 ▼]                      │
│  参数表:                                         │
│  ┌────────┬──────────┬────────┬────────┐       │
│  │ 参数    │ 当前值   │ 目标值  │ 状态   │       │
│  │ pulse_width │ 10ns │ 10ns │ ✅OK  │       │
│  │ delay     │ 0ns  │ 0ns  │ ✅OK  │       │
│  └────────┴──────────┴────────┴────────┘       │
│  Upload: [▶ 上传]  Save: [💾] Load: [📂]        │
│  ── 波形预览: ──                                │
│  ┃ ┃ ┃ ┃ ┃ pyqtgraph plot                       │
│  ── Lock from Dummy: [🔒启用] ──                 │
│  ── is_ready: [🟢] ──                            │
└──────────────────────────────────────────────┘
```

**包含内容**：
- 完整的波形选择器、参数表（含编辑）、Upload/Save/Load 按钮
- 波形预览（pyqtgraph）直接嵌入块体内
- Lock from Dummy 控制 + is_ready 状态灯
- **无需独立窗口即可完成全部操作**

**代价**：
- 🔴 **破坏并发编辑习惯**（H1 最高风险）：无法同时查看 2+ 个波形
- 开发量极大：OneAWG 约 900 行逻辑全部移植进 BlockWidget
- bridge.upload_waveform 需要深度改造以支持从 BlockWidget 内部调用
- sim 模式下验证困难（波形上传走 VISA TCPIP，sim stub 需大量工作）

**与旧习惯契合度**：⭐⭐（同时查看 2+ 波形的需求无法满足）

**P3 符合度**：⭐（主动偏离旧习惯）

**建议**：**不采用**。如果未来做简化 UI，可作为第二阶段考虑。

---

### 2.3 方案 C：独立窗口增强 + 块只做状态入口

**布局**（块体仅作为"发现入口"，完整编辑在增强版独立窗口）：
```
┌──────────────────────────────────────────────┐
│ 块体（状态卡片）                                │
│ ┌───────────────────────────────────────────┐ │
│ │ 🪟 SP_MW  192.168.1.xx  [▶]               │ │
│ │ Freq: 100MHz  Power: -10dBm              │ │
│ │ ── ── ──                                  │ │
│ │ [打开完整窗口]                              │ │
│ │ [波形预览▼]                                 │ │
│ │   ┃ ┃ ┃ ┃ 缩略图                          │ │
│ └───────────────────────────────────────────┘ │
└──────────────────────────────────────────────┘

独立窗口增强版（替换旧 QMainWindow 子窗口）：
┌──────────────────────────────────────────────┐
│ WindowSP_MW.py                               │
│ ════════════════════════════════════════════ │
│  [Steady State]  [Arb Mode]  [Lock from D]  │
│ ──────────────────────────────────────────── │
│ Waveform: [microwave_four_pulses_v3 ▼]      │
│ Params table (full editor)                   │
│ Upload buttons                               │
│ ──────────────────────────────────────────── │
│ matplotlib figure (power/freq/phase/amplitude subplots)
│ ──────────────────────────────────────────── │
│ Lock status indicator + amplitutde feedback  │
│ is_ready flag                                │
└──────────────────────────────────────────────┘
```

**包含内容**：
- 块体极简：只显示名称+IP+连接状态+快速回读
- 独立窗口重新包装 OneAWG 逻辑但保持 MVP 不变
- 波形预览仍由独立窗口提供

**代价**：
- 🟡 块体信息量少，不如 A 方案的波形预览有价值
- 独立窗口需要逐步升级（渐进式重构工作量不小）
- 波形预览只能看到缩略图，看不到全貌（需要在独立窗口看）

**与旧习惯契合度**：⭐⭐⭐⭐⭐（独立窗口完全保留）

**P3 符合度**：⭐⭐⭐⭐⭐

---

### 2.4 三种方案对比总结

| 维度 | A 方案（推荐） | B 方案 | C 方案 |
|------|-------------|--------|--------|
| **并发编辑** | ✅ 通过独立窗口实现 | ❌ 被阻断 | ✅ 通过独立窗口实现 |
| **波形预览** | ✅ pyqtgraph 内嵌预览 | ✅ 完整内嵌 | ⚠️ 仅缩略图 |
| **开发量** | 🟡 中等 | 🔴 巨大 | 🟡 中等 |
| **P3 符合** | ⭐⭐⭐⭐⭐ | ⭐⭐ | ⭐⭐⭐⭐⭐ |
| **P2-5 红线** | ✅ 达到 | ✅ 达到 | ⚠️ 部分 |
| **is_ready 门禁** | ✅ 可从卡片面获取 | ✅ 直接在块内 | ⚠️ 需在窗口内看 |
| **sim 可行性** | ✅ 预览可用fake数据 | ⚠️ 需mock upload | ✅ 仅状态展示 |
| **总体评分** | **9/10** | 5/10 | 7/10 |

---

## 3. 波形能力详述

### 3.1 波形文件体系

```
waveforms/
└── waveform_dir/
    ├── gaussian_v2.py                 ← 波形定义模块（Python）
    ├── gaussian_plus_deexc_v10.py
    ├── microwave_four_pulses_v2.py
    ├── ...                           ← ~20+ 波形定义
    ├── gaussian_v2.bin               ← 编译后二进制（Little-endian unsigned hex）
    ├── microwave_four_pulses_v2.bin  ← 对应 WAVEFORM
    └── *.npy                         ← 中间 numpy 数据（timeGenerator.npy 等）

params/
└── params_dir/
    ├── waveform_addressing.txt       ← \t 分隔参数存档
    ├── waveform_singleAddressing.txt
    ├── waveform_SP.txt
    └── waveform_VSG.txt
```

### 3.2 Bridge upload_waveform 能力缺口

| 功能 | 当前 bridge 是否支持 | 缺口 |
|------|---------------------|------|
| `bridge.set(device, param, value)` | ✅ | — |
| `bridge.get(device, param)` | ✅ | — |
| `bridge.upload_waveform(device, file_path)` | ❌ 不存在 | **新增** |
| `bridge.list_waveforms(device)` | ❌ 不存在 | **新增** |
| `bridge.preview_waveform(device, name)` | ❌ 不存在 | **新增** |

**Bridge 扩展建议**（后续 P2/P3 实施）：
```python
# devices/adapters/awg_adapter.py
class AWGAdapter(BaseAdapter):
    def list_waveforms(self) -> list[str]:
        """列出 waveform_dir/ 下所有可用的 .py 波形模块"""
        
    def load_waveform_module(self, name: str) -> dict:
        """动态加载波形模块 → 返回参数列表和初始值
        
        Returns: {param_list, parameter_initial, freq_sweep_fn, ...}
        """
        
    def upload_waveform(self, name: str, args: dict) -> bool:
        """计算波形 → 生成.bin → 发送 SCPI WVDT → 回读确认"""
        
    def get_current_waveform_status(self) -> dict:
        """返回当前波形名、is_ready、锁状态等"""
```

### 3.4 bridge 波形三方法接口约定（W1 t74 实装，W2 消费）

`bridge/core.py` 已实现三个统一协议方法（getattr 鸭子分发到适配器可选方法，
未实现返回结构化错误态不崩）：

| 方法 | 返回约定 | 说明 |
|---|---|---|
| `bridge.upload_waveform(device, waveform)` | 成功 None；失败抛异常（KeyError=未装配 / NotImplementedError=适配器无 upload） | 现有语义保持（bridge_smoke 依赖）；awg/vsg 适配器已实现 |
| `bridge.list_waveforms(device)` | `(True, [name, ...])` 或 `(False, reason)` | 适配器 `list_waveforms()`；无实现返回 "非波形设备" |
| `bridge.preview_waveform(device, name=None)` | `(True, {name, time_axis, arrays})` 或 `(False, reason)` | 适配器 `preview_waveform(name)`；arrays={channel: list/ndarray} 直接供 pyqtgraph |

**适配器侧（awg.py / vsg.py，t74 已实装）**：
- `list_waveforms()` → 已上传波形名列表（本适配器缓存；设备侧槽位枚举属后续增强）
- `preview_waveform(name=None)` → `{name, time_axis, arrays}`；未上传/未找到 → 空 dict（调用方画空图）
- `upload_waveform(waveform)` 上传后写 `_waveforms[name]` 缓存（list/preview 数据源）

**数据源优先级（§3.3 红线）**：预览图第一绘制来源必须是编辑器本地数组（P1
所见即所得）；`preview_waveform` 缓存是第二数据源（回读/历史）。sim 模式下
命令走 stub 引擎（wiring），真机原样（黑盒纪律）。

**非波形设备（32 台中的 28 台）**：三方法安全返回 `(False, "未实现/非波形设备")`，不崩。

### 3.3 波形预览数据源优先级

根据 t8 最终裁决（§2.1-8 明确纠正）：

| 场景 | 第一数据源 | 第二数据源 |
|------|-----------|-----------|
| **编辑中预览** | 编辑器本地数组（改了立刻重画） | — |
| **真机回读** | 浏览器回读缓存（bridge.get 返回值） | 设备实时查询 |
| **sim 模式** | 编辑器本地模拟数组 | 回读近似零向量 |
| **历史回放** | CSV/npy 文件 | — |

**关键原则**：**预览图的第一个绘制来源必须是本地数组**，这样才是"所见即所得"（P1）。设备回读只驱动状态灯和命令留痕。

---

## 4. VSG 专项

### 4.1 VSG 设备差异

| 型号 | 寄存器名 | 协议 | 用途 | 状态 |
|------|---------|------|------|------|
| **Sinolink SLVS44A** | VSG_SinolinkSLVS44A | HISLIP(TCP) | 主力 IQ/BB 信号发生器 | ✅ active |
| **R&S SMM100A** | VSG_SMM100A | GPIB(VISA) | Legacy 备选 | 🟡 legacy(hidden?) |
| **KSWVSG02** | VSG_KSWVSG02 | 定制SCPI | Legacy 备选 | 🟡 legacy(hidden?) |

### 4.2 VSG 特有功能需求

| 编号 | 功能 | 说明 | 实现复杂度 |
|------|------|------|-----------|
| V-F1 | Steady State（正弦波） | 频率+幅度+offset+相位，同 AWG 基础 | 🟢 低 |
| V-F2 | IQ 波形加载 | import 波形模块，同 AWG B-F2 | 🟢 低 |
| V-F3 | IQ 波形生成 | 利用 IQ 调制（I/Q 双路合成功率谱） | 🟡 中 |
| V-F4 | 波形上传(.wv 格式) | FTP/socket 上传.wv 文件 → SCPI 激活 | 🟡 中 |
| V-F5 | IQ 散点图预览 | matplotlib/scatter(I,Q) + 幅度包络 | 🟢 低 |
| V-F6 | 参数保存/加载 | \t 分隔参数文件 | 🟢 低 |
| V-F7 | Auto IQ State | SOURce{N}:IQ:STATe ON/OFF | 🟢 低 |
| V-F8 | Steady State ARB | SOURce:N:BB:ARBitrary:STATe 0/1 切换 | 🟢 低 |
| V-F9 | BB Offset | SOURce{N}:BB:POFFset 设置 | 🟢 低 |
| V-F10 | Lock from Dummy | 同 AWG B-F9 | 🟢 低 |
| V-F11 | is_ready flag | 同 AWG B-F12 | 🟢 低 |
| V-F12 | *IDN? ID探测 | 识别具体型号 | 🟢 低 |

### 4.3 VSG 三个型号的 UI 差异化

由于三个 VSG 使用的 SCPI 命令不同、文件格式不同（.wv vs .bin vs ???），UI 需要做条件判断：

```python
def build_vsg_panel(spec, adapter):
    if spec.driver == "vsg_sinolink":
        return SinolinkVSGPanel(spec, adapter)
    elif spec.driver == "vsg_smm100a":
        return SMM100AVSGPanel(spec, adapter)
    elif spec.driver == "vsg_ks":
        return KSVSGPanel(spec, adapter)
```

`t8` 裁定 `VSG_KSWVSG02` 应设 `LimbSpec.hidden=True`（但 t8 也提到"若用户不习惯隐藏则去掉 hidden"），建议跟随 t8 决策执行。

---

## 5. 推荐方案 + 分期实施

### 5.1 推荐方案

**采纳 C6 折中终案（t8 群评裁决 + t10 证据共识）**：

> **Tab 内放快捷入口面板（各子窗口"打开"按钮 + 状态指示灯 + 只读波形/IQ 预览缩略图）+ 完整编辑仍在独立窗口进行。入口与预览都是纯增量，零习惯损失。**

核心理由：
1. ✅ 保留用户"多窗口并发操作"习惯（H1 最高风险规避）
2. ✅ 满足 P2-5 红线（Waveform/IQ 预览在内嵌区域）
3. ✅ sim 模式可行（预览用 fake 数组，状态灯 show gray/green/red）
4. ✅ 开发量适中（P4b launcher_ui.py 已做了雏形，在此之上加预览）
5. ✅ 与旧 habit 兼容性最优

### 5.2 分期建议

#### P5a — 速赢层（预估 1 周）

| 项目 | 交付物 | 验收标准 |
|------|--------|---------|
| 入口卡片标准化 | 每个 AWG/VSG 一个卡片（Button + StatusLight + 最近回读） | `is_launcher_device` 判定正确，8+3 卡片排列整齐 |
| 波形缩略预览（静态） | 读取已存在的 `.bin` 文件解析 → 绘制阶梯波缩略图 | 至少能显示 `gaussian_v2.bin` 的前 50 个点 |
| 独立窗口路径打通 | 点击卡片 → `registry.get_window(name)` → 实例化或 focus 已有窗口 | sim 下 skip，hw 下正常工作 |
| `is_ready` 12 项门禁 | 8 AWG + VSG + Schlag 3 项 → 总览页汇总 | `are_alldevices_ready()` 在新版等价物 |

#### P5b — 增强层（预估 2-3 周）

| 项目 | 交付物 | 验收标准 |
|------|--------|---------|
| Bridge upload_waveform | `devices/adapters/awg_adapter.py` 中新增 list/load/upload 方法 | 能调用旧版 OneAWG 的 upload 逻辑 |
| 波形预览（动态） | 编辑器修改参数后立即刷新预览图 | pyqtgraph PlotWidget 绑定本地数组 |
| Sim waveform 生成 | 模拟不同波形类型的假数据 | sine/arbitrary/pulse 各有不同的模拟形状 |
| VSG 三个型号适配 | 条件判断 UI 分支 | Sinolink active, SMM100A/KS 按 hidden 策略 |

#### P5c — 闭环层（预估 1-2 周，可选）

| 项目 | 交付物 | 验收标准 |
|------|--------|---------|
| Lock-from-Dummy 保留 | 后台线程在独立窗口继续工作 | superloop 扫描期间 dummy.txt 变化仍能传播 |
| Amplitude Feedback 面板 | Addressing AWG 的 coeff/bool/时间戳显示 | 闭环调节效果可见 |
| 参数自动保存兼容 | 新版的 save/load 与旧版 batch 模式一致 | 旧版 `waveform*.txt` 能被新版正确读写 |

---

## 附录 A：AWG/VSG 关键文件索引

| 文件 | 行数 | 角色 |
|------|------|------|
| `gui/widgets/launcher_ui.py` | ~195 | 现状：启动器块（打开窗口按钮 + 快捷参数行）|
| `gui/device_panel.py` | ~513 | 通用设备参数表格面板 |
| `gui/device_page.py` | ~200 | DevicePage 组装块，`is_launcher_device` 判定 |
| `gui/device_block_design.md` §6 | ~40 | AWG/VSG 例外设计（启动器块 + VSG hidden 策略）|
| `docs/legacy_page_awg_vsg.md` | 329 | 全部 AWG/VSG 功能点清单 + 隐藏功能 + 文件索引 |
| `main/ControlExp_v20.py` L1365-1396 | ~32 | initTab_AWG/ initTab_VSG：7+1 子窗口实例化 |
| `main/ControlExp_v20.py` L1437-1456 | ~20 | are_alldevices_ready：12 项 ready 位汇总 |
| `main/ControlExp_v20.py` L1596-1713 | ~120 | saveParams/loadParams 批量保存/加载 |
| `devices/awg/WindowAWG_with_Siglent_Cheng.py` | ~400 | 主 AWG 窗口（含 Blue/Red 双通道 OneAWG）|
| `devices/awg/newAWG_control_*` | ×7 | OneAWG 子类（每种 AWG 变体一个）|
| `devices/vsg/legacy/*` | ~3 | VSG legacy 三个型号 |
| `devices/vsg/VSG_SinolinkSLVS44A_Tab_Le_v1.*` | ~2 | VSG 主程序 |
| `waveforms/waveform_dir/*.py` | ~20 | 波形定义模块 |
| `gui/registry.py` L82-94 | ~13 | WINDOWS 字典中 AWG/VSG 注册条目 |

---

*本文档为只读谋划方案，未修改任何源代码。供队长评审后进入 P5 实施规划。*
