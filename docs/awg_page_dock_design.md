# AWG 独立页卡片坞设计（t108 v2）

> 依据：用户对 t107 不满（①卡片化要突出边框 ②不要"独立窗口"按钮，用 Qt 原生
> 双击弹出 ③布局不合理（页面极宽），把旧版独立窗口布局搬回 + 卡片横向排列；
> 下一步用户再细化升级旧窗口）
> 实现：`gui/widgets/awg_dock_card.py` + AWGPageUI（QMainWindow 卡片坞）
> 状态：v2（t108 落地）

---

## 一、方案（QDockWidget 卡片坞）

| 用户要求 | 实现 |
|---|---|
| ① 卡片化突出（边框） | QDockWidget 自带标题栏+边框 + QSS 描边（2px #90a4ae + 圆角 + 标题底色） |
| ② 双击弹出（Qt 原生） | `FloatableDock`（QDockWidget 子类）：自定义标题栏 `_DockTitleBar`，**双击标题 → setFloating 切换**（可拖回停靠）；删除 t107 的「⧉ 独立窗口」按钮 |
| ③ 布局合理（旧布局搬回 + 横排） | 卡片内容 = 旧版 OneAWG 布局（w1 稳态 Freq MHz/Amp Vpp 两阶段提交 + w2 波形下拉 + w3 动态参数 + 波形图 pyqtgraph）；卡片经 `splitDockWidget` **横向排列**（不再单行参数撑满全宽） |
| 保留：多卡片每台 AWG | registry AWG 系自动列卡（awg_card_devices，6 台） |
| 保留：波形 py 驱动 | waveform_register 扫描 waveforms/awg_waveforms/ + 热更新 + 换 py reload（sys.modules 清理） |
| 保留：bridge 三方法 | upload_waveform / preview_waveform / trigger（+稳态 set） |

## 二、模块

1. **gui/widgets/awg_dock_card.py**：
   - `FloatableDock(QDockWidget)`：`_DockTitleBar`（双击 → toggleFloating）
   - `AWGDockContent(QWidget)`：w1 稳态（Freq MHz→Hz / Amp Vpp，ParamRegistry 两阶段提交）+ w2 波形下拉/重新扫描 + w3 动态参数 QLineEdit（随 py parameter_list）+ pyqtgraph 波形图 + 上传/预览/触发；默认 sine 兜底
2. **AWGPageUI(QMainWindow)**：中央占位 + 每台 AWG 一个 FloatableDock 横排（splitDockWidget Horizontal）+ 边框 QSS + 工具栏「重新扫描波形」（热更新全部 dock）
3. **main**：tab_AWG 装配不变（AWGPageUI 挂进布局）；t107 的 cardDetached/独立窗口接线删除（Qt 原生浮动替代）

## 三、红线

- bridge 波形三方法复用（上传/预览/触发经 bridge）
- 黑-box：无 socket/pyvisa 直连 import
- 默认 sine 兜底（无 py 时）

## 四、门禁

- tools/gui_awg_page_smoke.py（D1-D9：QDockWidget+边框 QSS/无独立窗口按钮/双击浮动/
  横排/参数表随 py 动态/换 py reload+重新扫描/bridge 记录/黑-box/稳态两阶段提交）
- G1b（含本 smoke）+ G0-G3 + block smoke 全绿
