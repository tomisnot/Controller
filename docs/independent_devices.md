# independent 型设备入口（S3 · t89）

> 依据：docs/device_management_principles.md 原则六（independent 定义：运行在别的
> 程序上的设备——Controller 只做入口块：状态灯 + 打开外部程序，不接管其逻辑）
> 实现：`devices/independent.py` + `gui/widgets/independent_ui.py` + 设备页装配
> 状态：v0.1（t89 落地；三级形态补全：simple 模板网格 / complex VSG·AWG 独立页 /
> independent 入口块）

---

## 一、independent 登记（devices/independent.py）

```python
INDEPENDENT_DEVICES = {
    "Detector": dict(
        kind="independent", program="Detektor",
        launch=["Detektor"],                       # 启动命令（真机路径配置后使用）
        status_source=dict(type="tcp", host="127.0.0.1", port=10013),
        note="原子相机（Andor iXon）独立程序；Controller→Det TCP 10013 探测",
    ),
    "trapCamera": dict(kind="independent", program="trapCamera",
                       launch=["trapCamera_v14_Test"], status_source=None, ...),
    "SLM": dict(kind="independent", program="SLM",
                launch=["SLM1.0"], status_source=None, ...),
}
```

- **不进 bridge socket 装配**（无适配器、无 set/get）——设备页独立列表装配
- `kind=independent` 声明驱动入口块形态（三级形态自动选择）
- `status_source=None`（trapCamera/SLM 暂无状态通道）→ 诚实灰占位

## 二、状态来源（只读探测）

| 设备 | 状态来源 | 探测 | 结果 |
|---|---|---|---|
| Detector | TCP（Controller→Det 10013） | `socket.create_connection` 0.4s 超时 | running / stopped |
| trapCamera | 无 | — | unconfigured（灰） |
| SLM | 无 | — | unconfigured（灰） |

- 灯态映射：running→connected（绿）/ stopped→disconnected（灰红）/ unconfigured→unknown（灰）
- 2s 轮询（refresh_once）只读探测，不启动不写

## 三、入口块 UI（gui/widgets/independent_ui.py）

- body = `IndependentUI`（状态文本 `lbl_status` + 「🪟 打开程序」按钮）
- 信号 `openProgramRequested(str)` → 页面 `_on_open_independent_program`
- **sim 下不真启动**（打印日志）；真机 `subprocess.Popen(launch_command(name))`

## 四、装配（DevicePage）

- `_fill` 追加 independent 块（不进 `_registry`——`_independent_blocks` 独立列表）
- `relayout` 追加在 registry 设备之后（不参与拖拽显示序）
- `refresh_once` 状态探测 → 灯态 + 状态文本
- 指示灯动作护栏：independent 设备断连/重连/删除 no-op（无适配器无意义）

## 五、门禁

- G1b **22 项**（新增 `sim/independent_devices_smoke.py`：
  INDEPENDENT_DEVICES_SMOKE_RESULT=PASS；I1-I7 事实断言）
- tools/gui_block_grid_smoke.py 第 15 节（15a-15h）
- G0-G3 全绿
