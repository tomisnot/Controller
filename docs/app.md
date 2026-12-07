# 实验室控制台

正式入口是项目根目录的 `Controller.py`，源码位于 `ctrl/app/`。

## 三页结构

| 页 | 内容 |
|---|---|
| 设备配置 | 8×6 网格上的设备块，可拖动、翻页，布局保存在 `data/app/layout.json` |
| 实验编排 | 当前为占位页；DAQ / DG / PulseStreamer 编辑器作为设备块放在“设备配置”中 |
| 设备管理 | 类别树、设备卡片、注册信息侧栏 |

## 波形设备块

AWG/VSG 是复杂设备，块内由设备自己决定。当前块保留旧版简洁外观：

- 一个任务按钮；
- 下方是按任务声明自动生成的参数行；
- 点击任务按钮打开完整波形编辑器弹窗，保留代码编辑、任务载入/保存、生成、预览、采用和展开功能；
- 两处共用同一个 `TaskSession`。

## 数据

- `data/app/registry.json`：控制台认可的 44 台设备预设；
- `data/app/base_snapshot.json`：基础时序快照；
- `data/app/layout.json`：本地布局；
- `data/app/waveforms/`：波形采用记录；
- `data/app/runs/`：本地快照历史。

重新生成基础配置：

```powershell
D:\python310\python.exe tools/make_base.py
```

## 启动

```powershell
D:\python310\python.exe Controller.py
```
