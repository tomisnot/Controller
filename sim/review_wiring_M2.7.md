# sim/wiring.py 代码审查报告
**审查人**: minimax27（支援工程师，M2.7）
**审查对象**: `sim/wiring.py`（共 309 行）
**审查时间**: Phase 2 收尾阶段
**审查范围**: socket patch 安全性、visa 路由、生命周期、命令表注册
**只读审查，不修改任何文件**（verifier 正在使用）

---

## 1. socket monkey-patch 安全性

### 1.1 拦截条件（最小侵入）

**结论：✓ 基本合格，但有边界缺陷**

Patch 位置在 `install()` L279-282，拦截 `socket.create_connection` 全局替换。拦截判定由 `socket_routes` 字典驱动（L189-194），只有 registry 中声明了 `ip+port` 的设备才被命中。未命中 → 透传给 `_ORIG_CREATE_CONNECTION`（L190-194）。

**优点**：
- 不硬编码 192.168.1.X，路由完全由 registry 驱动
- `SIM_MODE` 之外 patch 不会被安装（`enable_wiring` 有 SIM_MODE 检查，bootstrap L222-226）

**缺陷**：
- `len(address) == 2` 的判断无法处理 `getaddrinfo` 返回的完整列表（L181-187），目前直接透传。这意味着某些通过域名解析再连接的设备不会被正确识别。
- `RamanModAWG` 的 ip 为 "TBD"（字符串），`str("TBD")` = `"TBD"`，会被错误地加入路由表（见 Bug 3）。

### 1.2 disable_wiring() 能否完全恢复

**结论：✓ 可以，但有多次调用风险**

`uninstall()` L288-304：先停 server（L291-297），清 `_wiring = None`（L299），然后恢复 patch（L300-304）。逻辑对称。

**潜在问题**：
- `sim_bootstrap.disable_wiring()` L240-248 先调 `wiring.uninstall()` 再设 `_WIRING_DONE = False`，顺序正确。但若直接调用两次 `uninstall()`，第二次 `_PATCH_DONE` 已是 False，跳过恢复（幂等但无害）。

### 1.3 线程安全

**结论：△ 有竞态，危险程度低**

`_socket_to_device` / `_socket_buffers` 的写入受 `_socket_lock` 保护（L211-213），但：
- **fileno 重用竞态**：socket 关闭后 fileno 会被 OS 回收并可能复用。`_socket_to_device` 在 socket 关闭时没有清理逻辑，导致旧 fileno 条目可能错误地指向新 socket。当前测试场景（短生命周期连接）触发概率低，但在长测试循环中可能污染 `_socket_buffers`。
- **`_socket_lock` 粒度**：只在 `fileno()` 注册时加锁，而 socket 后续的读写操作（发命令/收响应）完全无锁，并发往同一个 device 发命令理论上安全（`Engine.get()` 的 device 各自持锁，见 scpi_engine.py L182），但 socket 层面的并发写本身不在保护范围内。

### 1.4 特别说明：`install` 不幂等

`wiring.install()` 本身没有检查是否已安装（不同于 bootstrap 的 `_WIRING_DONE`）。如果直接连续调用两次 `install()`，第二次会新建 Engine 和 TCP servers 但 patch 已存在，`_wiring` 被覆盖，旧 servers 泄漏。

---

## 2. visa 路由

### 2.1 StubInstrument 如何查 registry 映射

**结论：✓ 机制正确**

`stubs_pyvisa.py` L52：`_try_route_to_engine(address)` → `w.name_from_visa_address(address)` → 查 `visa_routes` 字典。`visa_routes` 由 `_build_address_routes()` 构建（L64-81），扫描 registry 中每个 instrument 的 `address/visa_address/gpib/addr` 字段。

### 2.2 未命中时保持 t1 no-op 行为

**结论：✓ 正确**

未路由时，`write()` 只记日志（L61-67），`query()` 走环境变量 fallback（L84-89）。完全兼容 t1 行为。

### 2.3 encoding= 参数兼容性

**结论：✓ 正确**

`write()` 在 stubs_pyvisa.py L58 定义为 `def write(self, command: str, *args, **kwargs)`，`stubs_pyvisa.py` L60 也接收 `**kwargs`，`query()` 同理。t1 原始签名兼容。

---

## 3. 生命周期

### 3.1 enable/disable 对称性

**结论：基本对称，有两处不对称**

| 步骤 | enable（install） | disable（uninstall） |
|------|-------------------|----------------------|
| Engine 创建 | ✓ | — |
| TCP servers 启动 | ✓ | ✓ stop() |
| socket patch | ✓（仅首次） | ✓ 恢复 |
| `_wiring` 全局变量 | ✓ 设置 | ✓ 清 None |

**不对称**：`install` 只 patch 一次（`_PATCH_DONE` 守卫），但如果第二次调用 `install`（不先 `uninstall`），patch 已是新函数，Engine 和 servers 新建但旧对象泄漏。

### 3.2 幂等性

- `install`：**不幂等**（多次调用资源泄漏）
- `uninstall`：幂等（第二次调用安全跳过）

### 3.3 异常路径处理

**结论：✗ 存在未处理漏洞（中等严重）**

`install()` 中的异常场景：

```
L247: engine = Engine(...)
L248: register_all_from_registry(engine, registry)  ← 可能抛
L258-261: srv.start()  ← 每个 server 可能抛
L279-282: socket patch ← 可能部分成功
```

若 `register_all_from_registry` 在 L248 抛异常：
- Engine 已创建
- 部分 TCP servers 可能已启动（循环 L257-267 中发生位置）
- `socket.create_connection` 已被 patch 成 `_patched_create_connection`（若异常发生在 patch 之后）
- `uninstall()` 无法清理，因为 `_wiring` 尚未被赋值

**修复建议**：在 `install()` 入口用 try/except 包装整个初始化过程，确保 patch 和 `_wiring` 同时成功或同时回滚。

---

## 4. 命令表注册

### 4.1 `register_all_from_registry` 按 `scpi_family` 选表

**结论：✗ 有 bug（严重）**

`scpi_devices.py` L352-367：

```python
if family in ("KEYSIGHT",):
    table = keysight_eom_table()      # ← 错！EOM 表，不是 AWG 表
elif family in ("SDG2042X",):
    table = siglent_sdg_table()
elif "VSG" in name.upper() or "SLVS44A" in family:
    table = vsg_slvs44a_table()       # ← 调用 keysight_awg_table() ✓
else:
    table = keysight_eom_table()
```

**问题**：registry 中 `MWGenerator_1/2`、`MWCarrier`、`AWG_Vx/Vy/Vz`、`AWGGenerator` 的 `scpi_family` 都是 `"KEYSIGHT"`，但它们的实际命令面是 AWG 协议（SOURce*/FUNC/SWEep/OUTPut*），而非 EOM 协议（只有 FREQ/POW/OUTP）。

这导致这些设备的 AWG 特有命令（如 `SOURce1:FUNC SIN`、`SOURce1:SWEep:STATe ON`）不会被任何规则匹配，全部落入 UNMATCHED fallback。

**验证**：
- EOM 设备（BlueEOM/RedEOM/RamanEOM）：`scpi_family = "KEYSIGHT"` + 使用 keysight_eom_table → **正确**
- MWGenerator/AWG 设备：`scpi_family = "KEYSIGHT"` + 需要 keysight_awg_table → **错误**

**修复**：区分 EOM 和 AWG 两个 KEYIGHT 子类，或在 registry 中增加 `device_type: "AWG" | "EOM"` 字段。

---

## 5. 风险清单（按严重级）

### 🔴 严重

| # | 位置 | 问题描述 | 修复建议 |
|---|------|----------|----------|
| B1 | `scpi_devices.py` L352 | `"KEYSIGHT"` 族混用 `keysight_eom_table`（仅 FREQ/POW），MWGenerator/AWG_Vx/AWG_Vy/AWG_Vz/AWGGenerator 的 AWG 特有命令全部 UNMATCHED | 将 registry 中 MWGenerator/AWG 设备的 `scpi_family` 改为 `"KEYSIGHT_AWG"`，新增条件 `if family == "KEYSIGHT_AWG": table = keysight_awg_table()`；EOM 保留 `scpi_family = "KEYSIGHT"` |

### 🟡 中等

| # | 位置 | 问题描述 | 修复建议 |
|---|------|----------|----------|
| B2 | `wiring.py` L220-285 | `install()` 不幂等：连续调用两次会泄漏 Engine 和 TCP servers（第二次新对象覆盖 `_wiring`，旧对象无引用但 servers 仍在运行） | 在 `install()` 入口加 `if _wiring is not None: raise RuntimeError("wiring already installed")` 或自动调 `uninstall()` 先清理 |
| B3 | `wiring.py` L247-261 | `install()` 中任何步骤抛异常，patch 可能已生效但 `_wiring` 未赋值，导致 `uninstall()` 无法完整清理 | 用 try/except 包装 patch 设置 `_ORIG_CREATE_CONNECTION` 和 `_wiring = wiring` 两条语句，或在 patch 前保存旧状态以便回滚 |
| B4 | `wiring.py` L181-187 | `len(address) == 2` 判断无法处理 `getaddrinfo` 返回的列表格式，导致某些连接透传而非路由 | 增加 `elif isinstance(address, (list, tuple)) and len(address) > 2: address = address[0][:2]` 以支持元组形式 |

### 🟢 轻微

| # | 位置 | 问题描述 | 修复建议 |
|---|------|----------|----------|
| B5 | `wiring.py` L132-133 | `_socket_to_device` / `_socket_buffers` 在 socket 关闭后无清理，fileno 重用后旧映射残留 | 在 `_ScpiTCPHandler.handle()` 的 `except ConnectionError` 或 `finally` 中清理对应 fileno 条目 |
| B6 | `wiring.py` L211-213 | 写 `_socket_to_device` 时持有锁，但 socket 后续读写无锁；与 Engine 内部锁互不覆盖（可接受） | 当前设计可接受；如需加强，在 `Wiring` 上暴露 `cleanup_socket(sock)` 方法供 ScpiTCPServer 调用 |
| B7 | `instrument_registry.json` L110 | `RamanModAWG.ip = "TBD"` 会生成错误路由 `(("TBD", 5025))`，后续尝试连接 "TBD" 主机名会失败 | 改 `if ip and ip != "TBD"` 再加入路由表；或在 `_build_socket_routes` 中跳过 ip == "TBD" |
| B8 | `wiring.py` L279 | `if not _PATCH_DONE` 守卫只防止重复 patch，不防止 install/uninstall 后再 install | 见 B2 |
| B9 | `scpi_devices.py` L370-376 | `register_mw_carrier()` 注册时不传 `scpi_family`，只传 `keysight_awg_table()`；与 registry 路径一致（不引入新问题） | 保持现状，注意与 registry 路径的差异：直接注册用 AWG 表，但 registry 路径用 EOM 表（由 B1 引起） |

---

## 6. 结论

### 是否可安全用于 verifier 的验证流程？

**条件通过**。在以下前提下可用于 verifier：

1. **B1 是阻塞性问题**：`scpi_family == "KEYSIGHT"` 混淆导致 MWGenerator/AWG 设备的 AWG 特有命令不被模拟。如果 verifier 测试套件不覆盖这些特有命令（例如只测 FREQ/POW/OUTP），B1 在当前测试范围内不会暴露；但这是正确性缺陷，必须修复。
2. **B2–B3 需尽快修复**：多次 install 和异常路径会导致资源泄漏/状态不一致，verifier 长时间运行或中途出错时会触发。
3. **B5–B7 为低风险**：fileno 泄漏和 "TBD" IP 在典型测试场景（短生命周期、单次 install/uninstall）中不会触发。

### 必须现在修 vs. 可后置

| 修复项 | 时机 | 理由 |
|--------|------|------|
| **B1**（命令表混淆） | **必须立即修** | 核心功能缺陷，导致 MW/AWG 设备模拟不完整 |
| **B2**（install 不幂等） | **建议立即修** | verifier 多次运行会积累泄漏 |
| **B3**（异常路径） | **建议立即修** | 测试中途出错时无法干净清理 |
| B4（getaddrinfo 格式） | 可后置 | 当前路径未触发 |
| B5（fileno 清理） | 可后置 | 短测试不易触发 |
| B7（TBD IP 过滤） | 可后置 | RamanModAWG 可能不在测试范围内 |

### 审查摘要

```
sim/wiring.py — 可用但有 1 个阻塞 + 2 个重要缺陷

✓ 最小侵入 patch 策略、SIM_MODE 守卫、visa 路由回退、uninstall 恢复
✗ B1: scpi_family "KEYSIGHT" 混用 EOM/AWG 表 → MW/AWG 设备模拟不完整
✗ B2: install 不幂等 → 多次调用泄漏
✗ B3: install 异常路径 → patch 生效但 _wiring 未赋值，无法干净回滚
△ 线程安全：fileno 重用竞态（低风险）
△ "TBD" IP 路由（低风险）

推荐：verifier 暂停使用，等待 B1+B2+B3 修复后继续。
```
