# 设备参数快照 保存/加载协议（S1 · t86）

> 依据：用户拍板"怎么创建 UI 就怎么保存；旧文件兼容过渡"
> 实现：`gui/param_persistence.py` + `DeviceUIBase.save_snapshot/load_snapshot`
> 状态：v0.1（t86 落地，序列集成后续）

---

## 一、保存协议（schema_version=2 JSON）

```json
{
  "schema_version": 2,
  "devices": {
    "BlueEOM": {"frequency": 100000000.0, "power": -3.0},
    "MWGenerator_1": {"frequency": 300000000.0}
  }
}
```

- 每设备 `{param: value}`，参数名来自 `_PARAMS` 声明（规范名；值 = 声明单位，如
  frequency Hz / power dBm / amplitude Vpp）
- 文件位置：`params/device_snapshots/`（与旧 `params/` 独立子目录，不冲突）；
  页面级默认 `device_page_snapshots.json`，设备级默认 `<device>.json`

## 二、保存/加载机制

### 2.1 模板 UI（DeviceUIBase 默认实现）

| 方法 | 行为 |
|---|---|
| `save_snapshot()` | `registry.collect()`（读控件当前值）→ `{device: {param: value}}`——**只读控件，不触发 bridge.set** |
| `load_snapshot(snap)` | `snap[device][param]` → `registry.load()`（**display 通道**，不触发 set）→ 更新 `_last_committed`（与基准种子/两阶段提交兼容：载入后编辑 diff 以载入值为基准）→ 返回未识别参数列表（不丢） |
| `save_parameters(path)` / `load_parameters(path)` | 文件级便捷封装 |

### 2.2 自定义 UI（build_entire_widget）

- 协议：默认 = 说明书记录驱动（继承基类 save_snapshot/load_snapshot）；
  **覆写 = 自己存**（覆写两钩子即可）
- 与 t81 基准种子、两阶段提交黄绿红状态互不干扰（load 走 display_fn）

### 2.3 页面级入口

- 设备页工具条「保存配置 / 载入配置」按钮 → QFileDialog（offscreen 下走程序化
  `page.save_parameters(path)` / `page.load_parameters(path)`）
- `page.save_parameters()` 聚合全部 body 的 save_snapshot → 单文件
- `page.load_parameters(path)` 逐 body load_snapshot，未识别参数汇总提示

## 三、旧文件兼容过渡

加载器 `load_snapshot(path)` 自动识别：
1. **v2 JSON**（schema_version=2）→ 直接载入
2. **无版本 JSON**（devices dict / 单设备 {param:value}）→ 直接收编
3. **旧格式文本**：
   - paramInstru 2D 数组（savefile2D 输出 `[name, value]` 行 / JSON 行）
   - save_dict tab 文件（`name<TAB>value` 行，旧 AWG/VSG parameters.dat）
   → 经 `bridge/_migrate._PARAM_MAP` → `(device, param, unit_hint)` → `_convert`
   到声明单位（如 Blue Frequency 100 MHz → 1e8 Hz）→ v2
4. **转不了的旧名**（复合/未迁移 stub）→ "未识别"列表返回，**不丢**

- 保存一律写 v2
- 一次性迁移工具：`save_legacy_paraminstru_to_v2(rows)` / `convert_legacy_rows(rows)`

## 四、与 saveSequenceAuto 的关系

- 本任务 = 设备级独立保存（先做）；实验序列保存（saveSequenceAuto）后续可含
  设备快照引用（序列 JSON + snapshot 文件路径）
- 旧 saveSequenceAuto（ControlExp_v20.py L1618-1691）继续可用（不动）；其
  paramInstru 段可由本协议加载器读取（兼容过渡）

## 五、门禁/冒烟

- tools/gui_block_grid_smoke.py 第 14 节（14a-14g）：保存→载入往返、页面级
  文件、schema_version=2、旧格式转换（MHz→Hz/dBm）、自定义页钩子覆写、
  工具条入口、载入后两阶段提交正常
- G1b 21/21 + G0-G3 + block smoke 全绿
