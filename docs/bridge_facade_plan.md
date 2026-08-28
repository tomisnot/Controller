# Bridge 承载面预案：B/C 档还原的接口设计

> 状态：**预案**（不实施）。供用户拍板后逐项落地。
> 范围：docs/ui_restore_control_inventory.md **表四** B/C 档合计 10 项还原所需的 bridge 承载面。
> 关联：表四 A 类 6 项已在 t76 / t88 / t90 经 `_PARAMS` / `set` / `get` 走通，本文档不再展开。
> 原则（继承 docs/bridge_param_names.md §1）：
> 1. 统一参数名优先（语义非关键字）。
> 2. 行为可在适配器实现就下沉到适配器；UI/主程序只走 bridge 面。
> 3. 既存 API（`set` / `get` / `upload_waveform` / `list_waveforms` / `preview_waveform` /
>    `trigger` / `status` / `attach_adapter` / `detach_adapter` / `reconnect` / `open` /
>    `close`）不变；新增面以方法形式追加到 `DeviceBridge`（bridge/core.py），
>    鸭子分发到适配器可选方法（参考 `list_waveforms` 模式）。
> 4. 不在桥层做"业务循环/线程生命周期"——线程归属 UI 或独立子模块，
>    bridge 只承载"启停/状态查询"的薄壳。

---

## 0. 摘要

| 面 | 触发项（表四） | 性质 | 成本 | 落地优先级 |
|---|---|---|---|---|
| `waveform_module_params(name)` | B-1（V6+V20 参数表） | 只读查询 | 低 | R-B-1 |
| `waveform_module_compute(name, params)` | B-2（V8+V20 闭环） | 计算→上传 | **中**（沙盒/协议） | R-B-2 |
| `waveform_module_load(name)` | B-3（V6 加载） | 副作用（UI 状态） | 低 | R-B-1 |
| `params_file_save / load(name, path)` | A 类（V9/V10/V24） | 纯文件 | 低 | R-A |
| `idn(name)` | A 类（V2） | 字符串 | 低 | R-A |
| `connect / disconnect(name)` | A 类（V16-V18） | 薄壳 | 低 | R-A |
| `lock_status(name)` | C-1（V12/V13 + V11 + V23） | 只读查询 | 低 | R-C-1 |
| `lock_start(name, param, source)` | C-1（V12 + V14） | 启线程 | **高**（线程归 UI） | R-C-2 |
| `lock_stop(name)` | C-1（V13） | 停线程 | 低 | R-C-2 |
| `lock_set_loop_param(name, param)` | C-1（V11） | 配锁参数 | 低 | R-C-1 |
| `compute_previously_*` | C-2（V14/V15） | 启停+状态 | 高 | R-C-2 |
| `tcp_calculator_attach / status / detach` | C-3（V22 9999） | 端口开关 | 中 | R-C-2 |
| `is_ready(name)` | C-4（V23） | 拼 12 项门禁 | 低 | R-C-1 |

> **B/C 计数自检**：B 类 3 项（V6/V8/V20）→ 3 个承载面；C 类 7 项（V11/V12/V13/V14/V15/V22/V23）
> → 7 个承载面（含 C-4 is_ready 是 C-1 附属面）。合计 10 个承载面 = B 3 + C 7，
> 与表四 §缺失规模"❌15 的 A/B/C 分层"完全对齐（不含 A 类 6 项 + V19 ⏸）。

---

## 1. 现有 bridge API 一览（复用基线）

继承 t61 / t68 / t74 / t90 已交付的"统一协议"（bridge/core.py），下列方法**直接复用**，
B/C 档不需重新设计：

| 方法 | 行 | 用途 | B/C 引用 |
|---|---|---|---|
| `set(name, param, value, unit)` | 584 | 稳态参数 | A 类已在用 |
| `get(name, param, unit)` | 640 | 参数读 | A 类已在用 |
| `upload_waveform(name, waveform)` | 687 | 波形上传 | B-2 末端（适配器） |
| `list_waveforms(name)` | 732 | 已上传列表 | C 无关 |
| `preview_waveform(name, wf_name)` | 747 | 预览 | C 无关 |
| `trigger(name)` | 777 | *TRG | C 无关 |
| `status(name)` | 802 | 设备状态 | C-4 is_ready 拼装 |
| `attach_adapter / detach_adapter / reconnect` | 461-535 | 装配 | 与 V16-V18 配套 |

> 既有 `_PARAMS` / `COMMAND_PATTERNS` / `_COMPOSITE_OPS` 三大"单表"声明
> （devices/adapters/awg.py L249, L258；devices/adapters/eom.py L712）作为参数路由的
> 数据源沿用，承载面只在它之上叠"业务流程"。

---

## 2. B 类（3 项）承载面设计

### 2.1 `waveform_module_params(name)` —— B-1：参数表只读查询

**目标**：替代 V6 文件选择 + V20 动态参数表"先 importlib，再读 `module.parameter_list /
parameter_initial`"两步老路。

**签名**：
```python
def waveform_module_params(self, module_name: str) -> Tuple[bool, Any]:
    """
    列出指定波形模块的参数元数据（与老 V6+V20 的"读 parameter_list/initial"等价）。

    Returns:
        (True, {
            "module": "gaussian_v2",
            "parameter_list": ["light_shift", "P0", "t_max", ...],
            "parameter_initial": [0.0, 2.0, 8.0, ...],
            "extra": {...},            # 模块可附 I_values/Q_values 签名
        }) | (False, reason)
    """
```

**实现位置**：
- `bridge/core.py` 新增方法；鸭子分发到 `adapter.compute_waveform_params(module_name)`。
- 默认 `_NullAdapter` 实现：返回 (False, "non-waveform device")。
- **不在适配器**：`SiglentSDGAdapter` / `VSGAdapter` 都不直接持有"模块参数"概念——这是
  "波形文件/计算模块"层的元数据，**不归设备**。
- 真正数据源是 `waveforms/waveform_dir/*.py` 的 `parameter_list` / `parameter_initial` 全局。
  推荐落点：`bridge/waveform_modules.py`（新增），做"模块名 → 元数据"的纯查询器；
  适配器不参与。

**复用现有面**：无；这是新面。

**主程序改向点**：
- `gui/widgets/awg_page_ui.py` 与 `gui/widgets/vsg_page_ui.py` 的"加载波形"按钮：
  原 `QFileDialog → os.path.basename → module_name` → 改为"模块名下拉（来自
  `bridge.waveform_module_params(name)` 枚举的 `*_para.txt` 反查 + `DIR_WAVEFORM` 扫 `.py`）"。
- 老 VSG V6 文件选择（VSG_SinolinkSLVS44A_control_MW_v6_Le.py L314/L436）暂不动；
  该面板当前是死代码（launcher 不再导向旧窗口，t90 U-FIX 已删入口）。

**与既有一致性**：返回 `(True, dict) | (False, reason)` 与 `list_waveforms` / `preview_waveform`
同型（core.py L728-746 风格）。

**成本**：**低**（不涉设备 I/O，~30 行）。

---

### 2.2 `waveform_module_compute(name, params)` —— B-2：参数→计算→上传闭环

**目标**：替代 V8 的"老 `updateAWG`/`create_VSG_waveform`"三步流水（参数收→计算→编码→上传）。

**签名**：
```python
def waveform_module_compute(
    self,
    device: str,
    module_name: str,
    params: Dict[str, float],       # 来自 UI 参数表 textBox 字典
    *,
    target: str = "current",        # "current" | "next"（V14 "compute previously" 区分）
    waveform_name: Optional[str] = None,
) -> Tuple[bool, Any]:
    """
    一步闭环：参数表 → 模块 compute → 适配器 upload_waveform。

    内部三步：
      1. 加载模块（waveform_module_load 副作用或自带）
      2. 调用 module.I_values(t, args) / module.Q_values(t, args) 生成 I/Q；
         由 SiglentSDGAdapter.upload_waveform 编码 + 上传
         （VSG 走 create_VSG_waveform 的 .wv 二进制 + WVDT 流）
      3. 返回 (True, {"waveform_name": ..., "compute_ok": bool, "upload_ok": bool})
         | (False, reason)

    Args:
        device:        bridge 注册的设备名（如 "AWGGenerator" / "VSG_SinolinkSLVS44A"）
        module_name:   waveform_dir/*.py 模块名（无 .py 后缀）
        params:        参数字典，键∈parameter_list
        target:        "current"=上传当前波形；"next"=预计算下一波形（V14 双缓冲）
        waveform_name: 设备内槽位名（None=用 module_name）
    """
```

**沙盒安全评估**（预案必填）：
- 老 `importlib.import_module(name)` 在 `os.chdir(DIR_WAVEFORM)` 之后执行——**任意 .py 都跑**，
  这是历史漏洞。新接口必须把"模块加载"封进白名单：
  1. `DIR_WAVEFORM`（`waveforms/waveform_dir/*.py`）白名单扫描。
  2. `waveform_module_params(name)` 之前已扫过 → 复用缓存。
  3. `importlib.util.spec_from_file_location` 替代裸 `import_module`，加载路径限定 `DIR_WAVEFORM`。
- 替代完成后可建议下游把 `waveforms/waveform_dir/*.py` 改为"数据驱动 JSON"（每参数 `name/type/unit/default`），
  但**本期不动**——保留 .py 计算体是预案的"行为兼容"前提。

**适配器侧方法映射**：
- `SiglentSDGAdapter.compute_waveform_module(module_name, params) -> (i_data, q_data, ts)`：
  调 `module.I_values / Q_values`（`VSG_SinolinkSLVS44A_control_MW_v6_Le.py` L667-668）→
  内部走 `change_waveform`/`create_VSG_waveform` 编码段；产 `(np.ndarray, np.ndarray, np.ndarray)`。
- `VSGAdapter.compute_waveform_module` 同上，但产 I/Q 之后**走 .wv 编码**（L685-720），
  再 `upload_waveform` 经 `_send` 流到 WVDT + WSEGment。
- 不新增面：编码/上传段全部走既有的 `upload_waveform`（bridge/core.py L687）+ 适配器实现。
- `_NullAdapter.compute_waveform_module` 返回 (False, "non-waveform device")。

**复用现有面**：
- `upload_waveform`（L687）—— 上传末端。
- `_PARAMS` / `COMMAND_PATTERNS`—— 不直接复用，但说明"波形流的命令模式已在 COMMAND_PATTERNS
  声明"（awg.py L258 / vsg.py L238），新面不需在 COMMAND_PATTERNS 再加行。

**主程序改向点**：
- `gui/widgets/awg_page_ui.py` 的"② Upload 上传"按钮（V8 等价）：
  现已 `bridge.upload_waveform(name, wf)` 走通（awg_page_ui.py L314）—— **本档只需把"生成 IQ 数组"
  也搬过来**，由 `bridge.waveform_module_compute` 替代 `make_demo_*` + 手算 IQ。
- `main/ControlExp_v20.py` L2247-2287 的 11 处 `updateAWG` 调用：
  ```
  (self.awgWindow.AWG_window_1.load_params_with_file, [...], "waveform1 load failed"),
  (self.awgWindow.AWG_window_1.updateAWG, [], "waveform1 update failed"),
  ```
  → 改为：
  ```
  (lambda: bridge.waveform_module_compute(
      device, "waveform1", params1, waveform_name="waveform1"),
   "waveform1 compute failed"),
  ```
  这 9+1=10 处直调一一改向。**这是 B 档最大改动面**。

**与既有一致性**：与 `upload_waveform` 同风格——鸭子分发到 `adapter.compute_waveform_module`；
未实现时返回结构化错误态，不抛异常给 UI。

**成本**：**中**（沙盒封堵 + 11 处主程序改向 + 2 个适配器各 ~80 行）。

---

### 2.3 `waveform_module_load(name)` —— B-3：UI 状态副作用

**目标**：替代 V6"Load Waveform"老按钮的"选择文件 → importlib → 清旧 w3 → 建新 w3 + 填 comboBox"序列。
注意：与 §2.1 不同，§2.1 是只读查询；本面是"切换模块"副作用（含 UI 重建），由 UI 触发。

**签名**：
```python
def waveform_module_load(self, name: str, module_name: str) -> Tuple[bool, Any]:
    """
    通知"设备名=name"切换到模块 module_name（清理旧参数表、建新参数表、清 lock 状态）。
    行为约定：
      - 若设备未注册 lock → 内部仅做缓存失效 + 占位 set() 一遍默认值
      - 实际 UI 重建由调用方负责（bridge 返回 (True, params_dict) 让 UI 自绘）
    """
```

**适配器侧方法映射**：**无需新适配器方法**——这是"上层 module 系统"的副作用，适配器不感知
"模块切换"概念。`waveform_module_load` 是 bridge 内部逻辑：调 `waveform_module_params` 拿元数据，
更新 bridge 内部缓存 `{device: {module_name: {param_list, param_initial, lock_param: None}}}`。

**主程序改向点**：
- `gui/widgets/{vsg,awg}_page_ui.py` 的"加载波形"按钮 → 调 `bridge.waveform_module_load`，
  返回的 params 字典由 UI 动态建 N×(QLabel+QLineEdit) 行（等效 V20 动态参数表的 Qt 端渲染）。
- 旧窗口 `load_waveform`（L444-453）+ `create_interface_for_waveform`（L456-479）:
  保留为"老窗口专属"，**不删**，因为主程序实验前 `load_params_with_file` 走的还是这套。

**成本**：**低**（bridge 内部 ~20 行缓存逻辑；UI 端 ~50 行 QFormLayout 动态渲染）。
注：UI 端"动态参数表"独立于本承载面，可由 UI 团队自己定（如每个模块参数一行 QSpinBox/QDoubleSpinBox
或 QLineEdit + validator），预案不约束具体控件选择。

---

## 3. C 类（7 项）承载面设计

> C 类全部围绕"实验期扫描不重启即可视化"——老 LockThread / Lock_nextThread / 9999
> 计算器 / is_ready 门禁四件套。新承载面**只做"启停+状态"薄壳**，线程生命周期归 UI 或独立子模块
> （如 `gui/widgets/lock_runner.py`），bridge 不持线程。

### 3.1 `lock_status(name)` —— C-1-a：锁状态只读

**签名**：
```python
def lock_status(self, name: str) -> Tuple[bool, Any]:
    """
    返回设备名=name 的当前锁状态。
    Returns:
        (True, {
            "running": bool,             # LockThread 是否在跑
            "loop_param": str | None,    # 当前选定的扫描参数（V11 comboBox currentText）
            "source_file": str,          # 监听哪个文件（默认 dummy.txt）
            "last_value": Any,           # 最近一次写入参数表的扫描值
            "is_ready": bool,            # 锁运行期间门禁位（V23 局部）
        }) | (False, reason)
    """
```

**适配器侧方法映射**：
- **不强制适配器实现**。bridge 内部维护 `_lock_state: Dict[str, dict] = {}`（`{device: {...}}`），
  由 §3.2 / §3.3 / §3.4 的"启停/参数"面更新；UI 自行调 `lock_status` 读。
- 这样 §3.1 是"纯 bridge 状态"，无鸭子分发（与 `list_waveforms` 不同——它需要适配器查硬件）。

**主程序改向点**：
- `main/ControlExp_v20.py` L1895-1981 的 11 个窗口的 `perform_lock` / `parameter_loop_comboBox.currentIndex()`
  读取 → 改为：
  ```python
  ok, st = bridge.lock_status("AWGGenerator")
  if ok and st["running"]:
      index_lock = st["loop_param_index"]  # 由 §3.4 写入
  ```

**成本**：**低**（bridge 状态字典 + ~15 行）。

---

### 3.2 `lock_start(name, *, source_file=None, callback=None)` —— C-1-b：启动锁线程

**签名**：
```python
def lock_start(
    self,
    name: str,
    *,
    source_file: Optional[str] = None,    # 默认 <DIR_PARAMS>/Dummy/dummy.txt
    callback: Optional[Callable[[str, float], None]] = None,  # (device, new_value)
) -> Tuple[bool, str]:
    """
    启动一个 0.1s 轮询线程，监听 source_file（默认 dummy.txt）首列变化；
    变化值通过 callback 推给调用方（UI / Lock 编排器）。

    线程归属：bridge 把线程对象存进 _lock_threads[name]，生命周期归 bridge 维护。
    bridge 不调 adapter.set()，不下发硬件——它只把"新值"告诉 callback；由 callback
    决定写哪个参数表 + 触发 compute（V12 老 new_value_loop 行为）。
    """
```

**适配器侧方法映射**：**无**。这是 bridge 自身的后台线程，适配器不感知。

**主程序改向点**：
- `main/ControlExp_v20.py` L2036-2082 的 11 个窗口 `launch_lock_thread` 直调 → 改为：
  ```python
  bridge.lock_start("AWGGenerator", callback=lambda dev, v: awg_page.on_lock_value(dev, v))
  ```
  回调里 `awg_page` 找到对应参数表 textBox + 触发 `waveform_module_compute("AWGGenerator", ...)`。

**与既有一致性**：与 `attach_adapter` / `detach_adapter`（L461-535）的"重命名 adapter 集合"语义不同——
本面是"启后台 worker"；这是新形态，需在 `bridge/core.py` 新增 `_lock_threads: Dict[str, threading.Thread]`。

**成本**：**高**（线程生命周期 + 回调契约 + 跨设备共享 `dummy.txt` 时的串行化讨论）。
**注**：本期预案给出"线程归 bridge"路线；如评估发现更适合"线程归 UI 子模块"，
可改设计为 `bridge.lock_subscribe(name, callback)` 由 UI 自管 QThread，bridge 只回查 status。

---

### 3.3 `lock_stop(name)` —— C-1-c：停锁线程

**签名**：
```python
def lock_stop(self, name: str) -> Tuple[bool, str]:
    """
    停掉 §3.2 启动的锁线程；幂等。
    Returns: (True, "") | (False, reason)
    """
```

**主程序改向点**：
- `main/ControlExp_v20.py` L1994-2006 的 11 个窗口 `stop_lock` 直调 → 改为：
  ```python
  for dev in LOCK_DEVICES:
      bridge.lock_stop(dev)
  ```

**成本**：**低**（~10 行；与 §3.2 配套）。

---

### 3.4 `lock_set_loop_param(name, param, *, index=None)` —— C-1-d：选扫描参数

**签名**：
```python
def lock_set_loop_param(
    self,
    name: str,
    param: Optional[str] = None,    # 选定的 waveform 参数名（V11 comboBox currentText）
    *,
    index: Optional[int] = None,    # 也可用索引
) -> Tuple[bool, str]:
    """
    设定"锁运行期间变化的参数"。由 UI 在 lock_start 之前或期间调。
    持久化到 _lock_state[name]["loop_param"]。
    """
```

**主程序改向点**：
- `main/ControlExp_v20.py` L2036-2082 的 11 个窗口 `parameter_loop_comboBox.setCurrentIndex(index_lock)` → 改为：
  ```python
  bridge.lock_set_loop_param("AWGGenerator", index=index_lock)
  ```

**成本**：**低**（~10 行；纯 bridge 状态写）。

---

### 3.5 `compute_previously_start/stop/status` —— C-2：预计算三方法

**目标**：替代 V14 `lock_compute_previously_button`（"compute previously"） + V15 `status_label`。

**签名**：
```python
def compute_previously_start(
    self,
    name: str,
    *,
    target_module: str,             # 计算 next 波形所用的模块名（一般同 current）
    initial_params: Dict[str, float],  # next 起始参数
    tcp_port: int = 9999,           # 默认监听 9999（V22 双路径）
    on_done: Optional[Callable[[str, float], None]] = None,
) -> Tuple[bool, str]:
    """
    启动"预计算下一波形"线程：当 dummy_next.txt 变化时触发 compute，把结果写 .npz；
    通过 tcp_port 推送给外部计算器（V22 on_tcp_received 行为），结果回写到 _next_waveforms[name]。

    线程归属：bridge 持 _compute_threads[name]；TCP server 也由 bridge 持 _compute_tcp_servers[name]。
    """

def compute_previously_stop(self, name: str) -> Tuple[bool, str]:
    """
    停 §3.5-a 启动的预计算线程 + 关 TCP server。
    """

def compute_previously_status(self, name: str) -> Tuple[bool, Any]:
    """
    返回 (True, {
        "running": bool,
        "compute_done": bool,         # 替代 V15 "compute done with value x"
        "last_value": float,
        "tcp_connected": bool,        # 外部计算器是否连上
    }) | (False, reason)
    """
```

**适配器侧方法映射**：**不调适配器**——这是"模块 + TCP server"纯上层逻辑，桥不感知硬件。
若未来要把 .npz 写盘换成"硬件预热"再走适配器，§3.5 的 `target_module` 可扩展为
"模块名 OR 设备名"；本期只走模块计算。

**主程序改向点**：
- `main/ControlExp_v20.py` 无直调（实验前不挂 compute previously）—— 触发点是 UI 按钮，**主程序改向点=0**。
- `gui/widgets/vsg_page_ui.py` 加"compute previously"按钮 → 调 §3.5 三方法。

**成本**：**高**（TCP server 生命周期 + 跨线程回写 + 与 §3.2 lock 互斥）。
**前置**：用户需先回答"9999 协议是否还在用"（C-1 子问）——若已废，§3.5 砍 TCP server 部分，
只保留"模块预计算 + 缓存"。

---

### 3.6 `tcp_calculator_attach/status/detach` —— C-3：9999 双路径薄壳

**目标**：把 V22 的 QTcpServer 行为封装成可插拔的"外部计算器通道"。

**签名**：
```python
def tcp_calculator_attach(
    self,
    name: str,                      # 设备名（用于回调定位参数表）
    *,
    host: str = "127.0.0.1",
    port: int = 9999,
    on_message: Optional[Callable[[str, dict], None]] = None,  # (device, parsed_json)
) -> Tuple[bool, str]:
    """
    启动本地 TCP server，监听 host:port；外部计算器连上后收到的 JSON
    （{status, I/Q/S/t npz 文件, dummy_next_value, ...}）通过 on_message 转交 UI。
    协议：与老 VSG_V6 on_tcp_received（L413-434）100% 兼容——不改动外部计算器。
    """

def tcp_calculator_status(self, name: str) -> Tuple[bool, Any]:
    """
    返回 (True, {
        "listening": bool,
        "connected": bool,           # 外部计算器是否连上
        "last_payload": dict | None,
    }) | (False, reason)
    """

def tcp_calculator_detach(self, name: str) -> Tuple[bool, str]:
    """
    关 TCP server，断开连接。
    """
```

**适配器侧方法映射**：**无**。TCP 是上层通道，与设备无关。
**注**：本面可与 §3.5 的"compute previously"合并（同一 TCP server），
**或独立**（让"compute previously"纯走 bridge 内部，TCP 是可选旁路）。
预案倾向"独立"——TCP 可不依赖 compute previously（如外部脚本直接喂值）。

**主程序改向点**：0（触发点=UI 按钮 + 外部脚本）。

**成本**：**中**（socket server + JSON 解析 + 跨线程消息；~80 行）。

---

### 3.7 `is_ready(name)` —— C-4：12 项门禁拼装

**目标**：替代 V23 `awgWindow_VSG.AWG_window_1.is_ready` 这种"逐窗口单属性"被主程序直接读。

**签名**：
```python
def is_ready(self, name: Optional[str] = None) -> Dict[str, bool]:
    """
    拼装总览门禁 12 项（或单设备查询）。

    Args:
        name: None=返回全部 12 项；str=返回该设备的就绪位（True/False）。

    Returns:
        name=None: {"AWGGenerator": True, "AWG_BlueAOM": True, ..., "VSG_SinolinkSLVS44A": False, ...}
        name="X":   {"X": True/False}

    门禁来源（与 main/ControlExp_v20.py L1520-1532 一致）：
      - schlag 3 项（digital_control/analog_control_1/analog_control_2.is_ready）
      - AWG 8 窗 + VSG 1 = 9 项（每窗 AWG_window_1.is_ready）
      - 共 12 项；具体 12 项名字与 main L1520-1532 字面对齐

    每个设备 is_ready 的判定：
      1. bridge.status(name).connected    # 装配且 open
      2. 不在 lock 运行中                # lock_status(name).running == False
      3. 没有 pending compute previously  # compute_previously_status 不 done 也不失败
      4. 适配器无未确认错误               # bridge.status(name).last_error == ""
      5. waveform 已上传                  # list_waveforms 非空
    """
```

**适配器侧方法映射**：**不调适配器**——是 bridge 自身的"汇总"逻辑，所有 4 个数据源都已在 §3.1/3.5/3.6
和既有的 `status` / `list_waveforms` 里。

**主程序改向点**：
- `main/ControlExp_v20.py` L1520-1532 的 12 项 `is_X_ready = self.X.is_ready` 直读 → 改为：
  ```python
  ready_map = bridge.is_ready()    # 12 项 dict
  is_blueAWG_ready = ready_map["AWG_BlueAOM"]
  is_VSGAWG_ready = ready_map["VSG_SinolinkSLVS44A"]
  ...
  ```
- 12 项设备名清单由 bridge 维护一份 `READY_GATE_DEVICES` 常量（与 main 对齐），
  减少主程序 12 个 hardcode 属性。

**成本**：**低**（~30 行；纯汇总函数）。

---

## 4. 主程序改向点全表（main/ControlExp_v20.py）

| 行 | 老直调 | 改向目标 | 关联承载面 |
|---|---|---|---|
| 1102-1108 | `awgWindow_*.AWG_window_1.updateAmplitudeAWG()` | 视 A3 Feedback 挂起项状态决定 | （Detektor 链⏸） |
| 1520-1532 | 12 项 `is_*_ready = self.X.is_ready` | `bridge.is_ready()` 12 项 dict | §3.7 |
| 1676-1872 | 11 个 `save_params_auto[_bis]` 串 | `bridge.params_file_save(name, path)` | A 类（V24，R-A 实施时给签名） |
| 1895-1981 | 11 个 `perform_lock` + `parameter_loop_comboBox.currentIndex()` 读 | `bridge.lock_status(name).running/.loop_param_index` | §3.1 |
| 1994-2006 | 11 个 `stop_lock()` | `for dev in LOCK_DEVICES: bridge.lock_stop(dev)` | §3.3 |
| 2036-2082 | 11 个 `parameter_loop_comboBox.setCurrentIndex + launch_lock_thread` | `bridge.lock_set_loop_param + bridge.lock_start` | §3.2 + §3.4 |
| 2244-2287 | 11 个 `load_params_with_file + updateAWG` 串 | `bridge.waveform_module_load + bridge.waveform_module_compute` | §2.3 + §2.2 |

**统计**：
- **直调点 11 × 6 类 = 66 处**（L1895-2082 块共 11 窗 × 6 段 = 66；存档 3 段 × 11 = 33；load/update 11×2 = 22）
  → 实际合并去重后**约 22 处主程序行改向**（每窗 2 行被替换为 1 行 `bridge.X` 调用）。
- B/C 承载面共 10 个；主程序 22 处改向 → 平均每面 2-3 处改向点。

---

## 5. 成本与一致性矩阵

| 承载面 | 成本 | 与既有架构一致性 | 备注 |
|---|---|---|---|
| §2.1 waveform_module_params | 低 | ★★★★★ 复用 `list_waveforms` 返回风格 | 纯查询，0 设备 I/O |
| §2.2 waveform_module_compute | **中** | ★★★★ 复用 `upload_waveform`；新增 `adapter.compute_waveform_module` 鸭子 | 沙盒封堵为本期最重 |
| §2.3 waveform_module_load | 低 | ★★★★★ 纯 bridge 状态 | UI 端 QFormLayout 动态渲染独立 |
| §3.1 lock_status | 低 | ★★★★★ 纯 bridge 状态字典 | 不调适配器 |
| §3.2 lock_start | **高** | ★★★ 新增 `_lock_threads` 桥层线程 | 评估"线程归 UI"备选 |
| §3.3 lock_stop | 低 | ★★★★★ 与 §3.2 配套 | 幂等 |
| §3.4 lock_set_loop_param | 低 | ★★★★★ 纯状态写 | — |
| §3.5 compute_previously_* | **高** | ★★★ TCP server + 线程双管齐下 | 9999 是否在用待定（C-1 子问） |
| §3.6 tcp_calculator_* | 中 | ★★★★ 协议不动的旁路通道 | 与 §3.5 解耦 |
| §3.7 is_ready | 低 | ★★★★★ 纯汇总函数 | 复用 status/lock_status/compute_status |

**单表原则**核对（docs/config_single_source.md §1）：所有新面的"设备元数据"继续走 registry；
"参数→命令"映射继续走 `_PARAMS` / `COMMAND_PATTERNS`；"复合操作"继续走 `_COMPOSITE_OPS`。
本预案**未引入新的声明表**，符合单表原则。

---

## 6. 实施顺序建议

> 用户在表四拍板后，按下列顺序逐项落地；每项独立可测。

### 6.1 R-B-1（先做 B 类只读面，沙盒安全）
1. §2.1 `waveform_module_params(name)` 落地
2. §2.3 `waveform_module_load(name)` 落地（依赖 §2.1 缓存）
3. UI 端"动态参数表"渲染在 `gui/widgets/{awg,vsg}_page_ui.py` 加上
4. **不动**主程序 11 处 updateAWG（先做 UI 改造，验证波形编辑体感 OK 后再 B-2）

### 6.2 R-A（A 类 6 项一次做完，低风险）
- `idn(name)` / `connect(name)` / `disconnect(name)` / `params_file_save(name, path)` /
  `params_file_load(name, path)` —— 五个薄壳面，~50 行合计

### 6.3 R-B-2（B-2 闭环）
1. 适配器 `SiglentSDGAdapter.compute_waveform_module` 实现（~80 行，封装 `module.I_values` 流）
2. 适配器 `VSGAdapter.compute_waveform_module` 实现（~80 行，封装 `create_VSG_waveform` 流）
3. §2.2 `waveform_module_compute(device, module_name, params)` bridge 面落地
4. 沙盒：白名单 `DIR_WAVEFORM` 内的 `importlib.util.spec_from_file_location` 加载
5. 主程序 `main/ControlExp_v20.py` L2244-2287 改向（11 处 load_params+updateAWG → 1 处 compute）

### 6.4 R-C-1（先做 C 类只读面 + is_ready）
- §3.1 / §3.4 / §3.7 落地（全部纯 bridge 状态，无线程/TCP）
- 主程序 L1895-1981 读路径改向（11 处 perform_lock+combo 读 → 1 处 lock_status）
- 主程序 L1520-1532 12 项 is_ready 改向（12 个直读 → 1 个 is_ready() dict）

### 6.5 R-C-2（C 类启停面 + 9999 评估）
- 需先回答"C-1 子问 a: 9999 是否还在用"
  - 是：§3.2 / §3.3 / §3.5 / §3.6 全部落地（线程 + TCP server，~250 行）
  - 否：§3.5 砍 TCP 部分（仅保留"模块预计算 + 缓存"），§3.6 删；§3.2 / §3.3 落地（仅 lock 线程）

### 6.6 主程序 11 窗直调最后统一改向
- L1994-2006 stop_lock → bridge.lock_stop 11 处
- L2036-2082 launch_lock_thread + comboBox.setCurrentIndex → bridge.lock_start + lock_set_loop_param 11 处

---

## 7. 自检断言（覆盖清单全部项）

对照 docs/ui_restore_control_inventory.md **表四**（B/C 档合计 10 项）：

| 表四项 | 承载面 | 章节 |
|---|---|---|
| V6 Load Waveform | §2.3 `waveform_module_load` + §2.1 `waveform_module_params` | 2.1, 2.3 |
| V8 Update values | §2.2 `waveform_module_compute` | 2.2 |
| V20 动态参数表 | §2.1 `waveform_module_params`（UI 端渲染依赖） | 2.1 |
| V11 loop comboBox | §3.4 `lock_set_loop_param` | 3.4 |
| V12 Lock from Dummy | §3.2 `lock_start` | 3.2 |
| V13 Stop Lock | §3.3 `lock_stop` | 3.3 |
| V14 compute previously | §3.5 `compute_previously_*` | 3.5 |
| V15 status_label | §3.5 `compute_previously_status` | 3.5 |
| V22 QTcpServer:9999 | §3.6 `tcp_calculator_*` | 3.6 |
| V23 is_ready 门禁 | §3.7 `is_ready`（C-1 附属） | 3.7 |

> **自检结果**：表四 B 类 3 项（V6/V8/V20）+ C 类 7 项（V11/V12/V13/V14/V15/V22/V23）= **10 项 100% 覆盖**。
> 签名与既有 `list_waveforms` / `preview_waveform` / `upload_waveform` 风格保持一致
> （鸭子分发 + 结构化 `(True, data) | (False, reason)` 返回；bridge 状态面用 `(True, "")` 哑返回）。
> 不在桥层做线程/TCP server 业务循环（明确归 UI / 独立子模块或 bridge 持但薄壳），
> 与原则 4"bridge 只承载启停/状态薄壳"对齐。

---

## 8. 附：与既有关联任务的边界

| 任务 | 边界 |
|---|---|
| t76 / t88 / t90 U-FIX（V16-V18 Connect / 已落地的 UI 组件） | A 类 6 项已在 t76/t88/t90 走 `_PARAMS` / `set` / `get`；本预案不重复。 |
| R-A（用户表四问题 3 "A 类默认全还"） | 5 项 + V24 共 6 项；本预案给"承载面"清单（`idn` / `connect` / `disconnect` / `params_file_save` / `params_file_load`），实施时单独立 R-A 任务。 |
| 表二 F-1（U-FIX 删旧窗口入口） | 与本预案无关；本预案不复活旧窗口，只在主程序改向时一并把 11 窗 → bridge 面。 |
| 表二 F-2（桥层 6 设备 vs 7 窗口缺口） | W5/W6/W7 的"是否补装配"在表二问 5 处理；本预案假设"用户答'在用'即补桥层"作为前置，**与本预案正交**。 |
| 表二 A0（Blue+Red 双通道壳） | 装配层问题（awg_page_ui 当前单实例）—— 涉及 tab_AWG 多实例扩展，**不属 bridge 承载面**，应单独立 W1 双通道任务。 |
| A3 Feedback（光二反馈自动调幅） | 行为级问题，不属 UI 控件还原；与 Detektor 反馈链现状⏸一并裁决。 |

---

> **用户拍板位**：B-1（§2.1 + §2.3 一起做 vs 分拆）、B-2 沙盒策略（白名单 vs JSON 数据驱动替换）、
> C-1 子问 a（9999 是否还在用）、C-1 子问 b（是否接受"新页暴露同构属性 + 主程序 11 处直调改向"）。
> 拍板后按 §6 顺序逐项落地；本预案本身不实施。
