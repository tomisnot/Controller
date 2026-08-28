# 设备整包热加载（t87 S2 · 原则七"热加载必须"）

> 目标：改一个设备插件（adapter 代码 + 说明书）→ **不重启生效**。
> 此前边界：gui/loader.py 只热加载 UI 类；adapter/_PARAMS 改动需重启。
> 本能力覆盖三层：装载校验 → 桥内热替换 → UI 即时重建。

---

## 一、架构与文件

```
devices/adapters/<stem>.py  (设备包源)
        │ ①AST 预检 + ②真名装载 + ③类约束
        ▼
bridge/device_hotload.py     reload_adapter_package(file_path|module_name, bridge)
        │ ④device_discovery 从新代说明书重新派生登记
        │ ⑤逐设备 detach 旧实例 → attach 新类（工厂登记同步）→ 尽力 open
        │ ⑥任一失败 → 三层回滚（sys.modules / 工厂登记 / 活设备 attach 回旧类）
        ▼
bridge/core.py  (P3a attach/detach/set_locked 复用)
        ▼
gui/device_page.py  hot_reload_package(file_path)
        │ UI 实验锁守卫（双保险）→ manager → refresh_block_body(name)…
        ▼
受影响块 body 重建（参数行/类型/单位按新代 _PARAMS 即时更新；
块容器/指示灯/拖拽/菜单接线保持不变）
```

| 文件 | 角色 |
|---|---|
| `bridge/device_hotload.py` | 核心管理器（零 Qt；`ReloadResult` 结构化返回；`scan_changed_packages()` mtime/大小快照变更检测） |
| `gui/device_page.py` | `hot_reload_package()` 入口 + `refresh_block_body()` body 重建 + `packageReloaded(list)` 信号 |
| `gui/widgets/context_button.py` | 加号扩展为双入口菜单：①加载设备 UI…（原行为）②重新加载设备包…（文件选择→发 `packageReloadRequested`） |
| `gui/widgets/block_widget.py` | 新增 `remove_content_widget()`（重建时摘旧 body，footer 不动） |
| `tools/hotload_cli.py` | CLI 入口（自身进程内演示全链；开发自检用） |

## 二、使用

**GUI**：设备页底部"＋ 添加设备"→ 菜单"↻ 重新加载设备包…"→ 选
`devices/adapters/<family>.py` → 受影响设备块参数行即时刷新。
**API**：`from bridge.device_hotload import reload_adapter_package;
res = reload_adapter_package(path, bridge=get_bridge())`。
**CLI**：`py -3.10 tools/hotload_cli.py devices/adapters/eom.py`
（`--list-changed` 按快照列出变更包——自动发现更新的轻量实现）。

## 三、安全模型

1. **AST 预检**：语法错误在触 sys.modules 前拒绝（零副作用）。
2. **真名装载**：以 `devices.adapters.<stem>` 装载新代（自引用/dataclass 需真名占
   位）；模块体异常即时恢复 sys.modules 旧对象——旧代全程无感。
3. **类约束**：新模块须至少含 1 个"有声明名（DEVICE_NAME(S)/DEVICE_META.name/
   device_name）的 DevicePort 子类"——拒绝把 UI 文件/空文件当设备包重载。
4. **提交期回滚**：入口快照（旧模块对象 + 工厂登记 + live 名单）；attach 失败 →
   模块/登记/活设备三层回旧类（旧类重新构造=行为等价旧代；不复用已 detach 实例）。
5. **实验锁**：UI 层 `_experiment_running` + bridge `is_locked()`（P3a）双保险拒绝。
6. **open 尽力**：attach 成功后 open 失败不回滚（status 呈 failed，与 P3b 重连
   语义一致，可在块菜单重连）。

## 四、v1 边界（诚实清单）

| 项 | 行为 |
|---|---|
| 新代**删除**某设备声明 | 该名 detach 不回挂；UI 块保留呈断连态（参数区显示未声明占位）|
| 新代**新增**设备 | 适配器层可 set/get；设备页建块仍走加号 UI 流程（不自动出现）|
| connection 地址变更 | **不**重导 sim 路由（路由在 wiring.install 按 registry 构建；改 ip/port 属路由任务域）|
| 跨进程 CLI | 热替换是**同进程**动作；CLI 在自身进程演示/自检，运行中 GUI 用菜单 |
| 正在进行的实验 I/O | 由实验锁整体拒绝，不做单命令级抢占 |
| 持久连接 | 新实例重连 CM（同 name 幂等登记）；旧 socket 随旧实例 GC/shutdown |

## 五、验证（t87 三段式）

- **改树型冒烟**（不注册 G1b——会临时改 eom.py，并行竞写风险；手动串行）：
  - `python -X utf8 C:\...\Temp\t87_core_smoke.py`（bridge 层 20 断言：AST/执行异常/
    错包三种拒绝零副作用、正常重载新代生效、set 达新代、锁拒绝、复原、mtime 检测、
    git diff 自证）
  - `py -3.10 tools/gui_device_hotload_smoke.py`（GUI 层 12 断言：菜单接线、
    参数行 2→3→2 即时更新、新代提交、实验锁拒绝、回滚呈现、树还原自证）
- **回归**：block smoke（ContextButton 改造兼容）、G1b 21 项、G0-G3 全量串行。
