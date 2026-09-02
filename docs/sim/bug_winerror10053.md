# sim GUI 提交 WinError 10053 根因诊断（t64）

> 任务：t64（b1）——深挖"重启 run.py 后提交 RF/EOM 参数仍报 WinError 10053"真因
> 诊断人：chenlab-flash2-v2（设备参数分析师）
> 状态：只读诊断（复现 + 证据 + 修复建议），**未改任何代码**
> 复现脚本：`sim/t64_diag_10053.py`（保留，可重复运行）

---

## 0. 结论速览（TL;DR）

1. **当前代码（t62 后）下 10053 已不复现**——按主程序实际启动路径（`path_setup` → `enable_all(force=True)` → `get_bridge()` → `open()` → `set`），用户报错的 **9 台 socket 设备全部 `ok=True`**，无 WinError 10053。
2. **根因 = t62 之前的代码状态**：`enable_all` 只启 fake+visa_stub+serial_stub（**不含 wiring**）→ socket 设备（BlueEOM/RamanEOM/RB2/...，走 `socket.create_connection`）连接真实 `192.168.1.x:5025` → 目标不可达 → Windows 抛 **WinError 10053（连接被中止）**。t62 已把 `enable_all` 合并为 `enable_wiring_all`（含 wiring），patch 生效后 socket 连接重定向本地 ScpiTCPServer。
3. **用户侧仍报 10053 的最可能原因**：运行的是 **t62 之前的代码**（未拉取更新 / 旧进程未完全重启 / `.pyc` 缓存），或**解释器/路径差异**导致 wiring 未装。
4. **附带发现 2 个真实次要 bug（非 10053）**：① RB2/RB3 同 IP:port 路由冲突（socket_routes 被 RB3 覆盖，RB2 命令语义错位）；② RB1 模板回读 `fsk_hop` 报"不支持的参数"（声明与别名解析不一致）。

---

## 1. 复现过程（三个独立路径全部通过）

### 1.1 路径 A：直接启动段复现（sim/t64_diag_10053.py）

严格模拟 `main/ControlExp_v20.py` L50-53：
```
enable_all(force=True)  →  {'pydaqmx': True, 'pyvisa': True, 'serial': True, 'wiring': True, 'pulser': True}
wiring.get_wiring()     →  INSTALLED
_PATCH_DONE             →  True
socket.create_connection 已 patch → True
socket_routes 条数       →  17
```
9 台用户报错设备 set（`raise_on_error=False`）**全部 ok=True**：
BlueEOM / RamanEOM / RB2 / CoolmotAOM / CoolpushAOM / OpticalPumpingRF / Repump / RamanRepump / AddressingXY。

### 1.2 路径 B：run.py 风格（path_setup + DevicePage + param_registry 提交）

- `path_setup` → `enable_all` → `DevicePage`（device_page 模板两阶段提交）→ BlueEOM frequency 编辑回车提交：**成功，`last_error_map` 空**。
- 9 设备 bridge.set 重复提交：**全部 ok=True**。

### 1.3 路径 C：主程序启动段精确复现（等价 runpy 的顶部段）

`path_setup` → `enable_all` → 9 设备 set：**全部 ok=True，FAILS=空**。

---

## 2. 根因定位（证据链）

| 环节 | 证据 | 位置 |
|---|---|---|
| **t62 前 enable_all 不含 wiring** | `enable_all` 旧实现仅 {pydaqmx, pyvisa, serial} 三键 | sim/sim_bootstrap.py（t62 已改） |
| **socket 设备走 create_connection** | eom.py `_EOMSocketBackend.open`: `socket.create_connection((ip, port))`——正是 wiring patch 挂点 | devices/adapters/eom.py L220-223 |
| **wiring patch 重定向** | `_patched_create_connection`: 目标命中 socket_routes → 改连 127.0.0.1:实际端口 | sim/wiring.py L168-194 |
| **路由覆盖报错设备** | socket_routes 17 条，含全部 9 台（BlueEOM 19:5025、RamanEOM 16:2000、RB2 24:5025、Coolmot/Coolpush 11:5025、OP 31:5025、Repump/RamanRepump 2:5025、AddressingXY 7:5025） | sim/wiring.py L86-110（_build_socket_routes） |
| **10053 语义** | WinError 10053 = 连接被中止（对端主动断开/不可达）；真机 IP 在 sim 无 listener → 必然触发 | — |

**机制**：t62 前主程序 `enable_all` 不装 wiring → `socket.create_connection("192.168.1.19", 5025)` 走真实网络 → 无 listener → 10053 → `param_registry.commit_pending` L282 捕获打印 `[param_registry] 提交 X 失败: WinError 10053`。t62 后 wiring 生效 → 重定向本地 stub → 成功。

---

## 3. 附带发现（真实 bug，非 10053，建议后续修）

### 3.1 🔴 RB2/RB3 路由冲突（同 IP:port）

- registry：RB2 与 RB3 均为 `192.168.1.24:5025`（RB2 C2 / RB3 C1，同物理设备不同通道）。
- `_build_socket_routes` 用 `(ip, port)` 作 dict key → **RB3 覆盖 RB2**：`route ('192.168.1.24', 5025) -> 'RB3'`（复现输出确认）。
- 影响：sim 下 RB2 的连接被 patch 到 RB3 的 ScpiTCPServer（default_device='RB3'）→ **RB2 命令语义错位**（进 RB3 引擎）。不抛 10053，但 sim 验证 RB2 参数会"假成功/错位"。
- 建议：socket_routes 支持 `(ip, port, channel)` 三元 key，或为同 IP:port 设备建立独立 server 并让 adapter 在协议首行携带 device_name（ScpiTCPServer 已有 default_device + 首行 DEVICE 协议，可扩展）。

### 3.2 🟡 RB1 模板回读 fsk_hop 报"不支持的参数"

- 复现输出：`[DeviceUI RB1] SET/GET fsk_hop=None [ERR:RB1: 不支持的参数 'fsk_hop'；支持：['frequency','power','modulation','hop_freq','fsk_carrier','fsk_hop']]`。
- 现象：`_SUPPORTED_PARAMS` 声明含 fsk_hop（t58），但 adapter.get('fsk_hop') 走 `_resolve_param` 时别名解析 `fsk_hop`→ 未命中 `_PARAM_ALIASES` 或解析后不在 `_supported_params()`。
- 建议：核对 rf_extra.py `_PARAM_ALIASES` 是否含 fsk_hop/fsk_carrier/hop_freq 的别名条目（t58 只加了声明没动别名表）。

---

## 4. 修复建议（**先建议，队长确认后改**）

### 4.1 必做（用户侧确认，非代码）

1. **确认用户运行的是 t62 后代码**：`git log -1 -- sim/sim_bootstrap.py` 应含 t62 提交；`sim/sim_bootstrap.py` 的 `enable_all` 应委托 `enable_wiring_all`。
2. **完全重启进程**（结束所有 python 进程，清 `__pycache__` 后再 `python run.py`）——旧进程/旧 .pyc 会继续 10053。
3. 若仍复现：让用户跑 `python sim/t64_diag_10053.py` 看 wiring 状态与 9 设备结果，把输出贴回。

### 4.2 代码加固（可选，降低复发面）

4. **enable_all 返回值/状态自检**：主程序启动后打印一行 `wiring installed: True/False`（或 status() 汇总），sim 下 socket 设备提交前可断言 wiring 在位（fail-fast 而非静默 10053）。
5. **RB2/RB3 路由三元 key**（§3.1）——sim 语义正确性，非 10053 阻塞项。
6. **RB1 别名表补齐**（§3.2）——模板回读正确性，非 10053 阻塞项。

---

## 5. 证据索引

| 证据 | 位置 |
|---|---|
| enable_all 旧三键实现（t62 已改） | sim/sim_bootstrap.py（历史） |
| enable_all → enable_wiring_all 委托 | sim/sim_bootstrap.py enable_all（t62） |
| wiring patch 挂点 create_connection | sim/wiring.py L168-194、devices/adapters/eom.py L220-223 |
| socket_routes 构建（ip+port，labels 展开） | sim/wiring.py L86-110 |
| 提交失败打印点 | gui/param_registry.py L291 |
| 主程序 enable_all 调用 | main/ControlExp_v20.py L50-53 |
| 复现脚本 | sim/t64_diag_10053.py（可重复运行） |

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2-v2 | 初稿 v0.1（t64 10053 根因诊断） |
