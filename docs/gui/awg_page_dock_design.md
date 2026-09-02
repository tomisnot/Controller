# AWG 独立页卡片设计（t108 → t110 修正）

> 依据：用户对 t107 不满（①卡片化要突出边框 ②不要"独立窗口"按钮，用 Qt 原生
> 双击弹出 ③布局不合理（页面极宽），把旧版独立窗口布局搬回 + 卡片横向排列）
> 实现：`gui/widgets/awg_dock_card.py` + AWGPageUI（普通 QWidget 卡片容器）
> 状态：v2（t108）→ **v3（t110 修正：QMainWindow dock 嵌入 tab 不可见）**

---

## 〇、t110 修正（关键）

**问题**：t108 的 AWGPageUI 是 QMainWindow + QDockWidget——**嵌入 tab_AWG
（QTabWidget 的 tab + QVBoxLayout）后所有 dock 不可见（geometry 100x30）**：
QMainWindow 不能作为子部件嵌进 layout，dock 在嵌入场景渲染失效。

**修正**：AWGPageUI 改回普通 QWidget——QScrollArea（水平滚动）+ QHBoxLayout 横排
卡片；每台 AWG = **AWGCard（QFrame 边框 QSS + 自定义标题栏）**；**双击标题 →
自管理 detach/attach**（setParent(None)+Window flag+show() ↔ 回插容器，双击来回
切换，可回嵌）。用户要求全部保持（边框/双击弹出/旧布局/横排），不依赖
QMainWindow dock。AWGDockContent（w1/w2/w3 + 波形图）复用不变。

## 一、方案（普通 QWidget 卡片容器）

| 用户要求 | 实现 |
|---|---|
| ① 卡片化突出（边框） | QFrame 卡片（AWGCard：2px #90a4ae 描边 + 圆角 + 标题栏底色） |
| ② 双击弹出（Qt 原生） | 卡片标题双击 → detach（独立顶层窗口）/ 再双击 attach（回嵌）——自管理，无按钮 |
| ③ 布局合理（旧布局搬回 + 横排） | 卡片内容 = 旧版 OneAWG 布局（w1 稳态 Freq MHz/Amp Vpp 两阶段提交 + w2 波形下拉 + w3 动态参数 + 波形图 pyqtgraph）；QScrollArea 水平滚动横排 |
| 保留：多卡片每台 AWG | registry AWG 系自动列卡（awg_card_devices，6 台；t109 幂等 prepopulate） |
| 保留：波形 py 驱动 | waveform_register 扫描 waveforms/awg_waveforms/ + 热更新 + 换 py reload |
| 保留：bridge 三方法 | upload_waveform / preview_waveform / trigger（+稳态 set） |

## 二、模块

1. **gui/widgets/awg_dock_card.py**：
   - `AWGCard(QFrame)`：边框 QSS + `_CardTitleBar`（双击 → toggle_detach 自管理
     弹出/回嵌）；`AWGDockContent` 复用不变（w1/w2/w3 + 波形图 + 上传/预览/触发）
2. **AWGPageUI(QWidget)**：工具栏「重新扫描波形」+ QScrollArea 水平滚动 +
   QHBoxLayout 横排卡片（stretch 尾缀左对齐）；main 装配不变（普通 QWidget 塞 tab）

## 三、红线

- bridge 波形三方法复用（上传/预览/触发经 bridge）
- 黑-box：无 socket/pyvisa 直连 import
- 默认 sine 兜底（无 py 时）

## 四、门禁

- tools/gui_awg_page_smoke.py（T1/T2 装配顺序 + D1-D9 + **D-EMBED 真实嵌入 tab
  可见性（geo 宽>300）**）→ 17+ PASS
- G1b（含本 smoke）+ G0-G3 + block smoke 全绿
