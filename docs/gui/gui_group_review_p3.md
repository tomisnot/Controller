# 群体评审 — P3 旧版用户习惯视角

> 评审视角：旧版 GUI 盘点（`gui_legacy_inventory.md`，t2）作者  
> 被评文档：`gui_proposal_A.md`（主力创新视角）+ `gui_proposal_B.md`（保守渐进视角）  
> 评审原则：**站在"老用户"立场，语气务实；指出任何"还原不到位"之处**  
> 状态：只读评审，未修改任何源代码

---

## 0. 先说结论：哪个方案更符合 P3？

**B 稿在 P3 还原度上整体优于 A 稿**，原因如下：

- B 稿明确承诺**"9-tab 顺序不变，增强优于重组"**（B 稿 §1.1），A 稿将 Devices 提至第一位、拆分 Instruments → 仪器+电极、合并 Schlag → 时序
- B 稿的 Layer 1/2/3 渐进策略对旧版 UI 的侵入最小，可逆性最强
- A 稿的创新幅度合理（pyqtgraph、状态卡网格）但部分**组织结构调整**（§1.2 tab 重映射）超越了"增强"边界

**但 B 稿也有自己的 P3 漏洞**（见 §3）。

---

## 1. 逐 Tab 核对：A/B 稿还原度评分

### 1.1 旧版 9-tab 顺序（t2 §1，ControlExp_v20.py L1250–1268）

```
旧顺序（sim 实开 2 个 + sim 专 1 个）：
  Tab0 DAO Control    ← 核心
  Tab1 Delay Generator ← 核心
  Tab2 Instruments    ← sim 注释
  Tab3 Loops          ← sim 注释
  Tab4 AWG           ← sim 注释（独立窗口）
  Tab5 VSG           ← sim 注释（独立窗口）
  Tab6 Schlag Box    ← sim 注释（独立窗口）
  Tab7 Calibrations  ← sim 注释
  Tab8 Devices       ← 仅 sim 模式（末位）
```

### 1.2 A/B 稿逐 Tab 对照

| 旧 Tab | 旧内容（t2） | A 稿（§1.2） | B 稿（§2.1） | P3 还原度 |
|--------|------------|-------------|-------------|---------|
| DAO Control | 24×21 DO + 8×21 AO 表格 | → **时序**页（DAO表保留） + Schlag并入 + TTL图 | DAO Control（不变，仅+matplotlib预览） | A: 🟡（并入Schlag改变了肌肉记忆位置）B: ✅ |
| Delay Generator | 8ch×6字段 + mpl脉冲图 | → **延时**页（基本保留） | Delay Generator（不变） | A: ✅ B: ✅ |
| Instruments | 59种仪器类型动态增删，paramInstru | → **仪器**页（19面板，EOM/MW/RF/AOM） | Instruments（sim启用+行内编辑） | A: 🟡（拆分出电极到新tab）B: ✅ |
| — | — | **新增 电极**页（Vx/Vy/Vz+8×V*offset=11参数） | — | **A: ⚠️ 新tab是新增不是旧版，无还原问题，但参数去向需确认** |
| Loops | 45种SL参数，9字段/loop+Dummy栏 | → **Loops**页（原样） | Loops（sim启用） | A: ✅ B: ✅ |
| AWG | 独立窗口8个子窗口 | → **AWG** tab（内嵌+独立窗口按钮） | AWG（独立窗口，sim启用） | A: 🟡（内嵌是创新但保留旧窗）B: ✅ |
| VSG | 独立窗口 | → **VSG** tab（内嵌+独立窗口按钮） | VSG（独立窗口，sim启用） | A: 🟡 B: ✅ |
| Schlag Box | PulseStreamer dockarea，analog×2+digital | → **时序**页（与DAO合并） | Schlag Box（独立窗口，Layer3保留） | A: 🟡（合并破坏位置）B: ✅ |
| Calibrations | 校准文件夹管理 | → **Calibrations**页（原样） | Calibrations（sim启用） | A: ✅ B: ✅ |
| Devices | sim专用总览，32台 | → **总览**页（首位置，32卡网格） | Devices Tab（改造为网格视图） | A: ⚠️（位置从末位→首位）B: ✅ |

**关键发现：**

**A 稿 §1.2 有一个未被明确说明的参数去向问题：**

旧版 Instruments tab 的 SL combo 包含 Vx/Vy/Vz + V1offset(V001)...V8offset(V111)，共 11 个电极参数（t2 §4 §13）。A 稿将这 11 参数拆分：
- Vx/Vy/Vz → 留在"仪器"页（作为 S1 单参设备）
- V1offset...V8offset → "电极"页（8参数矩阵）

**但 SL combo 的参数顺序是旧 Instruments tab 内嵌的列表，不是 configInstru 的顺序。** SL combo 的原始顺序是：

```
Duration Step → State DO → Value AO → Blue Frequency → Delay Generator →
MW Generator 1 → MW Generator 2 → Dummy → Freq AWG → Red Frequency →
MW Carrier → Raman frequency → Vx → Vy → Vz → V1offset...V8offset → ...
```

Vx/Vy/Vz 在 SL combo 中排在 Blue Frequency 之后（位置 13-15），而 configInstru 的 EOM 参数之前。**A 稿"仪器"页把 Vx/Vy/Vz 放在了 EOM 之后（configInstru 顺序），但 SL combo 原来的位置在 Blue Frequency 之后。**

这是 A 稿的一个**潜在的肌肉记忆断裂点**：用户习惯从 SL combo 里按旧顺序找 Vx/Vy/Vz（在一堆 RF 参数之间），现在它们被移到了"仪器"页顶部的 EOM 区域，与旧 Instruments tab 的位置认知不一致。

---

## 2. 顶部操作区：逐控件核对

### 2.1 旧版顶部操作区完整清单（t2 §1，对照 main/ControlExp_v20.py L1179–1241）

```
第1组（subsublayout2，水平）：
  writeButton → "Write"
  startButton → "Start"
  stopButton → "Stop"

第2组（subsublayout2bis，垂直）：
  OKrestartButton → "OK loops and Instru \n + \n Stop \n + \n Write all \n + \n Start"

第3组（subsublayout3，垂直）：
  isreadylabel → 红色"not ready :("/绿色"ready!"

第4组（subsublayout4，水平）：
  time_resolution_label → "Time resolution (us)"
  time_resolution_LE → QLineEdit，当前值

第5组（controlIterations，widget）：
  IterationsControl widget（durationSeqLabel + nbIterationLineEdit + progressBarIterations + calibrationLabel）
```

### 2.2 A 稿还原度

**A 稿 §1.1 原文：** "全部原样保留（t2 §1 清单），**一个控件都不动**"

✅ **逐项核对：**

| 控件 | A 稿描述 | 核对结果 |
|------|---------|---------|
| writeButton | ✅ 在顶部操作区原样 | ✅ |
| startButton | ✅ 在顶部操作区原样 | ✅ |
| stopButton | ✅ 在顶部操作区原样 | ✅ |
| OKrestartButton | ✅ "OK loops+Stop+Write+Start" | ✅ |
| isreadylabel | ✅ 顶部操作区 | ⚠️ 见下 |
| time_resolution | ✅ 顶部操作区 | ✅ |
| controlIterations | ✅ 顶部操作区 | ✅ |

**⚠️ isreadylabel 位置细节：**  
A 稿 §1.1 图示将 isreadylabel 放在"Write/Start/Stop... isreadylabel Time res(us)"同一行，但这不是旧版实际布局。旧版 isreadylabel 在 `subsublayout3`（独立垂直布局，紧贴在 OKrestartButton 之后），与其他按钮组之间有 `addStretch()` 分隔。**实现时必须保持 isreadylabel 与 OKrestartButton 的相邻关系**，不能将其混入按钮行。

**新增控件：** A 稿 §4.1 的 `TimingControlBar`（开始/暂停/继续/停止/进度条）出现在"时序" tab 内，而非顶部操作区——这是**正确的补充而非替换**。但 `TimingControlBar` 若包含"开始/停止"按钮，需确保与顶部 `startButton/stopButton` 同步联动（A 稿 §4.1 已说明联动机制，这是合理的）。

### 2.3 B 稿还原度

B 稿 §1.3 "不可动清单"明确列出：
- OKrestartButton 的复合行为 ✅
- controlIterations 组件结构 ✅
- 9 个 tab 顺序 ✅

B 稿未描述顶部操作区具体控件，假设原样保留。✅

---

## 3. 独立窗口习惯：A/B 稿分歧的 P3 判断

### 3.1 旧版实际行为（t2 §5–§6）

旧版 `initTab_AWG()`（L1365–1395）：
- `self.awgWindow` 挂入 tab_AWG tab 页面
- **5 个独立子窗口**：awgWindow_addressing、singleAddressing、singleAddressing_250MHz、SP、SP_DC、PD——**全部 `AWG_window(parentGUI=self)` 以独立窗口弹出**，不在 tab 内
- 用户可以同时打开多个 AWG 子窗口，各自独立

旧版 `initTab_VSG()`：VSG_Tab 以独立窗口弹出（`parent=self, tab=self.tab_VSG`），tab_VSG 只作为占位符。

### 3.2 A/B 稿分歧

| | A 稿（D8） | B 稿（§5.5） |
|--|-----------|-------------|
| AWG tab | 内嵌编辑 + "独立窗口"按钮（退出路径） | 独立窗口不变，sim启用 + 新增预览图 |
| VSG tab | 内嵌编辑 + "独立窗口"按钮（退出路径） | 独立窗口不变，sim启用 |

### 3.3 P3 老用户立场：**倾向 B 稿，理由**

**理由 1：旧版 AWG 是真正的多窗口并发操作**  
旧版用户可以同时打开 SP MW 和 PD MW 两个 AWG 窗口，在屏幕上并排对比波形（如果用户有两块屏幕）。A 稿的"内嵌编辑 + 独立窗口按钮"模式，用户必须先进入 tab，再点按钮才能弹出——这增加了一步操作，破坏了"随时随地并排操作"的多窗口习惯。

**理由 2："内嵌"体验与独立窗口体验不对等**  
A 稿自己也承认"内嵌编辑 + 独立窗口按钮"的退出路径——说明内嵌不是完整方案，只是过渡。如果内嵌功能不完整（如没有完整的 AWG 序列编辑器），用户最终还是得用独立窗口，那不如一开始就明确告知"AWG/VSG 保持独立窗口，仅改善发现性"。

**理由 3：旧版 Schlag Box 也是独立窗口**  
这一点 A/B 稿都没有完整还原：旧版 Schlag Box（Schlag_window）是独立窗口，被 A 稿合并到"时序" tab，被 B 稿保留为独立窗口。**B 稿在 AWG/VSG/Schlag 三个独立窗口上保持一致**，A 稿则混合处理。

**修改建议（执行性）：**
> **明确 AWG/VSG 保持独立窗口模式，但改进发现性：**  
> 1. 在 tab AWG/VSG 内不再放内嵌编辑器，而是放一个**快捷入口面板**（显示已打开窗口的句柄列表、"打开 AWG-AOM-Addressing" / "打开 AWG-SP" 等按钮）  
> 2. 将各 AWG/VSG 窗口入口统一收到一个"AWG/VSG"下拉菜单（菜单栏），替代旧版的 tab 内分散入口  
> 3. 保留 A 稿的"波形预览"作为独立功能（在 Devices 卡片或仪器页），但不以内嵌替代独立窗口

---

## 4. 创新 vs 保守平衡：哪些该砍，哪些可以更激进

### 4.1 A 稿中会破坏旧习惯的创新

**❌ 应砍/降级：Electrode tab 的参数拆分暗示**  
A 稿 §1.2 将 Vx/Vy/Vz 与 V1offset...V8offset 分属"仪器"页和"电极"页，但 SL combo 原来的电极参数组（Vx → Vy → Vz → V1offset...V8offset）是连续排列的。如果新版 SL combo 将其拆成两组，会破坏旧版用户在 SL combo 中找电极参数的肌肉记忆。

**修改建议：** SL combo 的电极参数分组**保持连续**，无论 UI 上怎么拆分 tab。具体：Vx → Vy → Vz → V1offset...V8offset **必须**作为一个连续参数组出现在 SL combo 列表中，不允许在中间插入其他类型参数。

**⚠️ 需谨慎推进的创新：Devices → 总览（末位→首位）**  
旧版 Devices 在 tab 末位（A 稿 D0 表格也承认这点）。提到首位在 P2-4"一眼扫全"上有价值，但用户第一次用新版时的 tab 顺序认知需要重新建立。

**建议：** 作为 A/B 稿共识，可将"总览/_devices" tab 默认为**折叠展开状态**：开机只显示"设备总览(32)"一行摘要，用户点击展开看到全貌——这是 A 稿 D1"升级为 32 卡网格"的正确实现方式，不一定需要改 tab 位置。

### 4.2 A/B 稿都保守过头的地方

**✅ 可以更激进的保守点 1：DAO Control 的 TTL 实时预览**  
B 稿 §5.1 选择"Layer 1 matplotlib 嵌入"是正确的保守起步，但 A 稿 §5 选择的 pyqtgraph 路径在性能上更有长期价值。**建议：A/B 稿都接受 pyqtgraph 作为 DAO Control tab 内嵌预览的技术选型（U2 决策点明确倾向于 A），因为 mpl 在 40 万点下的卡顿是已知的**——这是 P2 的技术问题，不应以 P3 为借口回避。

**✅ 可以更激进的保守点 2：Schlag Box 独立窗口**  
B 稿保持 Schlag 独立窗口是对的，但 A 稿并入"时序" tab 的理由（"共享同一 timeline 图与运行控制条"）在技术上是合理的，在习惯上是冒险的。**建议：Schlag 保持独立窗口不变，但在"时序" tab 的辅助显示区显示 PulseStreamer 状态的只读摘要（如"连接状态/序列长度"）**，而不是把整个面板并入——这样两方都满意。

**✅ 可以更激进的保守点：Instruments sim 启用**  
B 稿 §5.3 提到"启用 sim 模式（取消 main/ControlExp_v20.py L1273 注释）"作为 Layer 1。但从 P1/P3 综合角度，**Instruments tab 的 sim 启用应该优先于设备卡网格的构建**，因为 Instruments 是用户最常用的参数编辑界面，sim 不通则整个 GUI 无法端到端测试。

---

## 5. B 稿的 P3 漏洞（§3 未覆盖的问题）

B 稿整体 P3 意识更强，但有几处被 B 稿自己忽略的旧版细节：

### 5.1 Loops 页的 Dummy Lock 信息栏（t2 §5 §14）

旧版 AddLoopsWindow 右侧有固定 280px 的 Dummy Lock 信息栏（显示 `dirnameforDummyLock` 文件内容 + 刷新按钮），是实验流程中的重要参考信息。**B 稿 §5.4 完全未提及此栏**。若新版 Loops 页遗漏 Dummy Lock 栏，老用户会感到"功能缺失"。

**修改建议（执行性）：** 在 Loops tab 右侧或顶部保留 Dummy Lock 摘要区：显示当前锁定文件的路径（前 40 字符截断）+ "刷新"按钮 + 状态标签（如"已加载"/"未找到"）。数据来源 `parent.dirnameforDummyLock` 保持不变。

### 5.2 Calibrations 的 DIR_INFO_EXCHANGE / DIR_CALIBRATIONS 硬编码（t2 §9）

旧版 CalibrationWindow 直接引用 `DIR_INFO_EXCHANGE = "D:/Controller_Share/InfoExchange"` 和 `DIR_CALIBRATIONS = "D:/Controller/Calibrations"`（gui/windows/WindowCalibrations_v2_Cheng.py L14–25）。**B 稿 §5.7 未提及路径配置的处理方式**。

若新版 GUI 保持这两个硬编码路径（作为 fallback），P3 用户不会感受到任何变化；若新版改用 `gui.config` 的统一路径管理，则需要在 UI 上明确显示当前路径（让用户知道配置存在）。

### 5.3 isreadylabel 的字体和颜色细节（t2 §14.4）

旧版 `isreadylabel` 的样式是：
```python
.setFont(QtGui.QFont("Times font", 12))
.setStyleSheet('QLabel {color: red; font: bold}')  # not ready 时
```
**A/B 稿都没有明确说明是否还原此样式**。新版的样式实现可能默认用系统字体。**修改建议：** isreadylabel 的字体（Times 12pt）和粗体在 P3 中不重要（属于视觉微调），但红色/绿色状态切换的 **即时性** 很重要——必须保持"状态变化 → 立即变色"的响应性，不接受延迟。

---

## 6. 具体可执行修改建议

### 建议 1（高优先级）：明确 SL combo 参数顺序不随 tab 重组变化

**问题：** A 稿 §1.2 拆分 Instruments → 仪器+电极，但 SL combo 中的电极参数原来是在蓝色频率之后的一组参数，若拆分后 SL combo 也随之调整，会破坏用户按旧顺序找参数的肌肉记忆。

**执行方式：** 在 SL combo 实现时，**强制保持 SL combo 参数顺序与旧版 `ComboParameter.list_parameter` 完全一致**（45项顺序不变）。新版 tab 拆分不影响 SL combo 的参数列表顺序——SL combo 是独立的参数选择器，与 UI tab 布局解耦。

```
# 代码实现要点（伪代码）
class NewComboParameter:
    # 顺序必须与 WindowAddLoops11_Le_withelectrode.py L468-515 完全一致
    list_parameter = [
        "Duration Step", "State DO", "Value AO", "Blue Frequency",
        "Delay Generator", "MW Generator 1", ...  # ← 旧顺序一字不改
        "Vx", "Vy", "Vz",
        "V1offset(V001)", "V2offset(V011)", ..., "V8offset(V111)",  # ← 连续排列，中间不插入其他参数
        ...
    ]
```

### 建议 2（中优先级）：AWG/VSG/Schlag 保持独立窗口模式，改进发现性

**问题：** A 稿将 AWG/VSG 内嵌会破坏旧版多窗口并发的操作习惯。

**执行方式：**
1. tab AWG/VSG 内改为**快捷入口面板**（不是编辑器）：显示已注册 AWG/VSG 窗口列表，每个窗口一个"打开"按钮
2. 菜单栏增加 **"Window → AWG 子窗口"** 下拉菜单，统一收纳所有 AWG/VSG 子窗口入口
3. 独立窗口打开后样式与旧版一致（`parentGUI=self` 传入主窗口引用）

```
# tab AWG 快捷入口面板示意
AWG 控制台
├── AWG_with_Siglent [打开] [已打开: ●]
├── AWG_AOM_Addressing [打开] [已打开: ○]
├── AWG_SP_MW [打开] [已打开: ○]
└── AWG_PD_MW [打开] [已打开: ○]
```

### 建议 3（中优先级）：Loops tab 保留 Dummy Lock 信息栏

**问题：** B 稿 §5.4 未提及，旧版 AddLoopsWindow 右侧的 Dummy Lock 栏对老用户是重要参考。

**执行方式：** 在 Loops tab 顶部或右侧添加 Dummy Lock 摘要区：
- 显示当前 `dirnameforDummyLock` 路径（前 40 字符，路径过长截断）
- 状态标签："已加载"（绿色）/ "文件不存在"（红色）/ "未设置"（灰色）
- "刷新" 按钮（点击重新读取文件）
- 数据源 `parent.dirnameforDummyLock` 保持不变

### 建议 4（中优先级）：isreadylabel 样式还原 + 与 TimingControlBar 同步

**问题：** A 稿在时序 tab 引入 TimingControlBar（内有 start/stop），需确保与顶部 `isreadylabel` 和 `startButton/stopButton` 状态一致。

**执行方式：**
1. 确认 isreadylabel 的红色/绿色样式在 A/B 稿实现中保持不变
2. TimingControlBar 的 start/stop 按钮**共享同一个 `performMeasurement` 状态**，通过 Qt signal 同步：
   ```
   top_startButton.clicked → emit startRequested
   timingbar_startButton.clicked → emit startRequested  (同一个 signal)
   → scheduler 同一 handler 处理
   ```
3. 确认 `isreadylabel` 的更新路径：bridge device status → registry → UI 回调，不经过中间代理变量（A 稿 P1-3 红线落实）

### 建议 5（低优先级可延后）：Calibrations 路径透明化

**问题：** 旧版 Calibrations 硬编码 `DIR_CALIBRATIONS = "D:/Controller/Calibrations"`，新版若改用 `gui.config` 统一管理，用户可能不知道路径变了。

**执行方式：** 在 Calibrations tab 顶部的文件夹选择区旁边，增加一个"当前路径："标签（只读 QLabel，显示当前实际路径），点击可弹出路径选择对话框。这不改变旧版行为，只是**将隐式路径透明化**。

---

## 7. 综合评分

| 维度 | A 稿得分 | B 稿得分 | 说明 |
|------|---------|---------|------|
| 顶部操作区还原 | 7/10 | 9/10 | A 稿布局图有微小位置偏差；B 稿未描述但假设原样 |
| Tab 顺序还原 | 5/10 | 10/10 | A 稿将 Devices 提至首、拆分 Instruments；B 稿完全不变 |
| 参数命名还原 | 9/10 | 10/10 | A/B 稿均保持旧参数名；A 稿拆分电极参数组有潜在顺序问题 |
| 控件交互还原 | 8/10 | 9/10 | A 稿合并 Schlag 改变位置；B 稿基本不变 |
| 独立窗口还原 | 5/10 | 10/10 | A 稿内嵌是创新但不符合旧习惯；B 稿保持不变 |
| 辅助信息还原 | 7/10 | 6/10 | A 稿 Dummy Lock 栏不明；B 稿完全未提 Dummy Lock |
| 创新可控性 | 7/10 | 9/10 | A 稿创新幅度大但有四阶段实施路径；B 稿渐进可逆 |

**总评：A 稿 P3 还原度约 68%（6.8/10），B 稿 P3 还原度约 90%（9/10）**

A 稿的创新更有野心，但在 P3 核心关切（"还原参数意义和位置"）上，**tab 重组带来的不确定性**是 A 稿的主要 P3 风险点。B 稿更稳妥，但 B 稿的"Instruments tab sim 启用后如何重构"描述不够具体（只有 Layer 1/2/3 路线图，没有具体 UI 布局细节），这也是风险。

**建议采纳路径：**  
以 B 稿为基础框架（P3 优先），引入 A 稿的**技术选型**（pyqtgraph） + **总览卡片网格** + **黄绿两阶段提交**；但明确 **AWG/VSG/Schlag 保持独立窗口**（不接受内嵌替代），**Loops Dummy Lock 栏必须保留**，**SL combo 参数顺序强制与旧版一致**。

---

*本评审基于 `gui_legacy_inventory.md`（t2产出）、`gui_proposal_A.md`、`gui_proposal_B.md` 的只读分析，未修改任何源代码。*
