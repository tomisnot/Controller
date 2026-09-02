# AWG 独立页多卡片设计（t107）

> 依据：用户设计需求（多卡片 + 波形 py 驱动 + 热更新 + 双击独立窗口）
> 实现：`gui/waveform_register.py` + `gui/widgets/awg_waveform_card.py` +
> AWGPageUI 重构（卡片容器）+ `waveforms/awg_waveforms/`（波形 py 文件夹）

---

## 一、总览

| 用户需求 | 实现 |
|---|---|
| ① AWG 参数多 → 单独一页 | 保持独立页（tab_AWG） |
| ② 保留自定义波形和参数设计 | 旧波形 py 机制（parameter_list/parameter_initial/计算函数）经 waveform_register 承载 |
| ③ 多卡片，每卡一台 AWG | AWGPageUI = 卡片容器；registry AWG 系自动列卡（awg_card_devices） |
| ④ 双击卡片 → 独立窗口 | 卡片标题双击 → openWindowRequested → cardDetached → 主程序弹 QDialog（并发多开） |
| ⑤ 波形 py 放指定文件夹自动读取 | waveforms/awg_waveforms/ 开机扫描（scan_waveforms） |
| ⑥ 中途更换热更新 | 卡片「重新扫描」/页面「重新扫描波形」（sys.modules 清理 reload） |
| ⑦ 每卡绑定一个 py 支持更换 | 下拉切换 → 卸载旧模块 reload 新模块 → 重建参数表 |

## 二、波形 py 契约（沿用旧约定）

```python
parameter_list = ["t_max", "amplitude", "sigma", "t_center"]
parameter_initial = [2e-6, 0.5, 0.25e-6, 1.0e-6]
def power_sweep(t, args): ...   # t=时间标量, args=参数 dict, 返回标量
def freq_sweep(t, args): ...
# 或 compute(t, args)
```

## 三、模块

1. **gui/waveform_register.py**：scan_waveforms（扫描文件夹→{名:路径}）/
   load_waveform_module（importlib + sys.modules 清理 reload）/ module_params /
   module_initial / compute_waveform（逐点调 power_sweep→freq_sweep→compute）
2. **gui/widgets/awg_waveform_card.py**：AWGWaveformCard（设备名 + 波形下拉 +
   动态参数 QLineEdit + 上传/预览/触发 + 双击标题信号；默认 sine 兜底）
3. **AWGPageUI**（重构）：卡片容器（QScrollArea + VBox of cards）；rescan_all
   热更新；cardDetached 信号 → open_detached_window（QDialog 包新卡，并发多开）
4. **main**：`awg_page.cardDetached → _on_awg_card_detached → open_detached_window`

## 四、红线

- bridge 波形三方法复用（upload_waveform/preview_waveform/trigger）——卡片动作全走 bridge
- 两份键盘并存清晰：简单默认 sine（无 py 时）+ 旧波形 py 自定义（选中时）
- 黑-box：无 socket/pyvisa 直连 import

## 五、门禁

- tools/gui_awg_page_smoke.py（C1-C9：列卡/卡片结构/参数表动态/换 py 重载/
  重新扫描/双击信号/bridge 记录/黑-box/无旧按钮）
- G1b（含本 smoke）+ G0-G3 + block smoke 全绿
