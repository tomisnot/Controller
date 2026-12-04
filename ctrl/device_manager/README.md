# 独立设备管理内核

2026-11-12 收口补充：本包是后续应复用的设备执行后端。新定稿的卡片页面已包装为 [`ctrl/device_panel.DevicePanel`](../device_panel/README.md)，其正式服务适配器尚待实现；本包 `gui.py` 保留为已接通内核的开发诊断客户端。不要以新页面的 `demo_backend.py` 替换本内核。完整接续边界见 [设备管理交接说明](../../docs/device_management_handoff.md)。

2026-11-12 首版。内核、存储、传输和虚拟驱动只使用 Python 3.10+ 标准库，不依赖 Qt、旧 Controller 主窗、旧 bridge 或 mecha。GUI 是独立客户端，波形窗口复用已有组件。

当前安装的驱动只有虚拟设备；不会连接真实仪器，不读取旧 instrument_registry，也不改原始驱动。设备管理已可独立使用，实验时序执行器、完整 Run 快照与 mecha 插件接线仍是后续工作。

## 启动

双击 `ctrl/device_manager/launch.cmd`。它启动隐藏的设备服务，再打开紧凑 GUI；已有服务时直接连接。默认数据在 `Controller/data/device_manager/`，已加入 Git 忽略。

也可以直接执行：

```powershell
D:/python310/python.exe Controller/ctrl/device_manager/launch.py
# 只启动服务
D:/python310/python.exe Controller/ctrl/device_manager/launch.py --service-only
# 请求服务停止输出、收尾并退出
D:/python310/python.exe Controller/ctrl/device_manager/launch.py --stop-service
```

GUI 需要 PyQt5；波形窗口另外需要 NumPy、pyqtgraph。内核及 HTTP 服务没有这些依赖。

独立控制台服务入口：

```powershell
python -m ctrl.device_manager --demo --data ./data/device_manager
```

首次空库会登记四个虚拟设备：双通道直流源、微波源、AWG、采集卡。后续启动不会覆盖定义、自动连接或恢复输出。删除全部设备后，带 `--demo` 再启动会重新填充示例；不需要此行为时不用该参数。

关闭 GUI 窗口时服务继续运行。需要退出服务时用窗口右上角“关闭服务”或上面的命令；这会尝试停止输出并保存收尾状态。服务日志为数据目录的 `service.log`。不要通过删除运行中的数据库重置服务。

## 已实现的能力

| 范围 | 行为 |
|---|---|
| 设备目录 | 稳定 ID、显示名称、连接地址、驱动、能力版本、逻辑通道、参数与专有动作 |
| 生命周期 | 登记、离线修改、移除、连接、断开、停止及故障核对 |
| 参数 | 类型、单位、量程、选项、可读写声明；整批预校验后逐项写入 |
| 真值与证据 | 目标值、已发送值、设备确认值、读回值分开，带来源、时间和过期标记 |
| 资源 | 多设备原子占用、不可猜测的令牌、调用通道归属、停止确认后释放 |
| 人机协作 | human / ai / shared / locked；控制代次；人工停止与接管独立于普通写权限 |
| 并发 | 同设备串行 I/O，不同设备可并行；读与写也互斥，避免协议交错 |
| 持久化 | SQLite 中设备定义、最近状态、请求回执与领域事件；状态与领域事件同事务 |
| 断线与崩溃 | 请求去重、未知结果可查询；重启后不重放硬件命令、不恢复旧输出 |
| 接口 | 可信进程内 API、带身份令牌的 localhost HTTP、标准库客户端 |
| GUI | 设备总览、参数表、占用/故障、动作、事件、属性；未提交输入与服务状态分离 |
| 虚拟动作 | AWG 波形装载、确定性短时采集、设备识别；数据明确标记 synthetic |

一切量值按能力声明中的单位传入，不猜 MHz 与 Hz，不静默改单位或截断超量程值。设备静态参数的单位可以是 V、Hz、dBm 等；还没有通用单位表达式转换器。

## 面板使用

常规过程：选择设备 → 连接 → 回读 → 占用 → 编辑值 → 应用修改 → 回读核对。需要释放设备时先停止输出，再释放、断开。编辑列中的布尔值输入 `true` / `false`。

参数表中的“目标”“确认”“读回”均来自服务；“编辑值”是本地缓冲。“~”表示旧证据已过期。鼠标悬停可看来源和时间。外部状态变化时，未提交输入保留；旧版本的提交会被内核拒绝，界面可用“丢弃输入 / 重载”重读后再编辑。

AWG 取得占用后，点“波形编辑”，生成并“采用此波形”会把实际样本装载到虚拟后端。装载本身不开始播放；当前设备内核没有精密时序播放实现。波形窗口的“已采用”表示交给宿主，设备是否装载成功看主面板回执。

采集卡取得占用后，执行“短时采集”，输入样本数和采样率。结果窗口展示确定性合成信号，不将其称为物理测量。

人工模式切换会阻止后续 AI 写入；已进入驱动的一次调用可能仍在返回中，回执显示在途设备。它不暂停 dsh 模型生成，也不等于停止输出。占用不会随写权自动转移：人工先停止，确认后可“回收占用”，再取得新的占用。窗口重开时不自动继承旧令牌，也使用这一流程。

## 直接调用内核

```python
from pathlib import Path
from ctrl.device_manager import DeviceManager
from ctrl.device_manager.sim import virtual_drivers, seed_demo

with DeviceManager(Path("data/example-devices.sqlite3"), virtual_drivers()) as manager:
    seed_demo(manager)
    connected = manager.execute("connect", {"device": "dc"})
    assert connected["status"] == "completed", connected
    lease = manager.execute("acquire", {"devices": ["dc"], "owner": "manual-check"})
    assert lease["status"] == "completed", lease
    token = lease["result"]["token"]
    state = manager.snapshot("dc")
    receipt = manager.execute("configure", {
        "device": "dc", "token": token,
        "expected_revision": state["revision"],
        "values": {"ch1.voltage": 1.5},
    }, request_id="example-set-1")
    assert receipt["status"] == "completed", receipt
    manager.execute("read", {"device": "dc"})
    print(manager.snapshot("dc")["values"]["ch1.voltage"])
```

实例是进程内的可信调用边界。`actor` 由宿主装配，不用于对付同一 Python 进程中的恶意代码。传输层不接受业务 JSON 自报 human 身份，而是通过服务端签发的令牌选择通道。

`execute()` 回执状态：

- `pending`：同一请求正在处理，按原 ID 查询。
- `completed`：本条命令完成；不意味着实验或物理效果完成。
- `failed`：校验、版本或权限等明确失败，或者只读调用失败。
- `unknown`：驱动写入可能已发生、服务中断或发生内部异常，需要核对事实。

结构、身份等边界错误也可能直接抛 `DeviceError`；调用者应处理异常与失败回执。`request_id` 相同且命令/参数/通道相同会返回已有回执，不会重新执行。相同 ID 携带不同内容报 `request_conflict`。未知结果也不会因重试而重放。

参数 `expected_revision` 当前采用整个设备状态修订号，包括读回更新，所以并发变化时会保守冲突。后续可拆分配置和观测版本，但不能绕过校验强行覆盖。

## 从 GUI、AI 或未来 mecha 适配器调用

```python
import json
from pathlib import Path
from ctrl.device_manager.client import DeviceClient

config = json.loads(Path("data/device_manager/endpoint.json").read_text(encoding="utf-8"))
client = DeviceClient(config["url"], config["tokens"]["ai"])
workspace = client.snapshot()
result = client.execute("read", {"device": "dc"})
# AI 写入要求人已切到 ai/shared，并携带当前 workspace['control_epoch']。
```

`snapshot()` 返回服务流身份与一致事件游标；`changes(after=..., stream_id=...)` 从其后分页读取。服务重启会换 stream_id，旧订阅收到 reset_required，应重新读取快照。设备列表与能力不包含占用令牌；令牌仅在相应操作回执返回。

HTTP 接口只有 `POST /rpc`，支持 snapshot、changes、operation、execute，以及人工 shutdown。只绑定 127.0.0.1，无浏览器跨域许可；服务端依据 Bearer token 决定通道。客户端超时返回原 request_id，不能解读为执行失败。查询例子：

```python
receipt = client.call("operation", request_id="原请求ID")
```

`endpoint.json` 含本地人/AI 两类凭据，应按本地凭据处理，不能上传 Git。这里的通道区分不构成对同一 OS 用户、可任意读取文件或执行 Python 的 AI 的安全沙箱；mecha 适配器应只获得指定通道客户端。当前尚未注册 mecha MCP 工具，后续可把这些领域操作投影到它的命令面，无需重写设备管理。

## 接入真实驱动

实现 `backend.py` 的 Backend 契约，并通过 `DriverRegistry.register(name, factory)` 装配。工厂接收 DeviceSpec，构造阶段只校验描述，不连接或改变硬件；connect 才实际连接。定义由驱动提供或严格校验，不能盲目信任前端描述的可写范围与动作副作用声明。

| 方法 | 责任 |
|---|---|
| connect / disconnect | 建立和关闭连接；不自动恢复旧输出，不把断开连接当作输出已经关闭 |
| read | 返回 Observation，说明来源、时间以及 confirmed 或 measured |
| write | 接受规范单位，返回 sent / confirmed / measured；无回读能力只报告 sent |
| activity | 根据后端依据返回 idle / active / unknown；idle 必须表示可安全释放该设备资源 |
| stop | 真正完成所需停止/结束输出操作；只有确认后才返回 stopped=True |
| invoke | 已声明专有动作；返回 JSON 对象；读动作不得隐式写设备 |
| validate_configuration（可选） | 纯函数式跨参数检查；在任何写入前校验本批请求 |

每台设备的调用串行，但不保证始终在同一 OS 线程。要求线程亲和的驱动应在适配器中使用专用工作线程。驱动必须有有限 I/O 超时；内核不强杀正在操作硬件的 Python 线程，也不声称可以抢占阻塞驱动。

原驱动可以完整保留，只在外部包装单位转换和证据归一。不要用旧主窗、GUI 控件或 bridge 缓存假装真实读回。

同一仪器的通道目前共享整设备占用。尚未实现跨设备时钟/触发资源组；时序层以后可一次申请所有相关设备，再增加共享资源约束。不要把互不重叠的两个通道擅自视为独立硬件。

同一数据库具有 OS 支撑的单实例锁，防止两个服务同时管理该目录；不同数据库或不同程序之间没有全机设备仲裁。真实接入前需保证设备不会被旧 Controller 或另一服务同时打开。

## 持久化与故障语义

SQLite 是设备定义、当前投影、领域事件和操作回执的持久来源。内存状态只在事务提交后发布；领域事件保存相应 before/after。硬件动作之前写入请求及阶段记录，之后写入证据。框架记录与外部硬件没有共同事务，因此不承诺硬件“恰好一次”。

批量参数先全体校验，再依次写硬件；它不是跨参数硬件原子事务。中途失败记录 completed_parameters 和 uncompleted_parameters，保留目标与已有证据，设备进入 quarantined / unknown。随后禁止继续配置或释放。读回可以帮助诊断，但不会自动消除隔离；连接、停止确认和必要的人工核对后才能回收。

重启时所有旧读回都标记过期；曾在线、持有占用或有在途操作的设备需要核对。未完成请求记为 unknown，不能重放。已干净停止并断开的设备仍不会自动恢复输出。AWG 在重连后是否仍有样本由后端决定，本版虚拟实例重建后样本不保留；历史上传参数在原操作记录中。

存储失败后内核阻止新操作；外部效果仍可能已发生，应重启后核对。优雅关闭等待已接受命令返回，再逐设备停止和断开；失败设备保留待确认状态。硬件急停与互锁仍需独立实现。

当前事件与请求保留不做自动裁剪，适合开发与早期单机使用；长期采集大数据与保留策略应由后续实验存储层承接。短采集最多 4096 点，虚拟 AWG 装载最多 200000 点；不是持续数据流接口。

## 验证

```powershell
D:/python310/python.exe -m unittest check.test_device_manager_kernel check.test_device_manager_service check.test_device_manager_gui check.test_device_manager_process -v
D:/python310/python.exe -m compileall -q ctrl/device_manager
```

2026-11-12：28 项测试通过。测试使用临时数据目录，包括真实子进程骤停恢复、事务回滚、并发接管、身份隔离、GUI 编辑缓冲、波形组件实际装载以及独立服务的启动/重连/退出。GUI 测试为 offscreen 行为验证，不进行截图或视觉检查。没有真实硬件验收。
