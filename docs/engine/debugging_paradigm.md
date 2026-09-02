# 调试范式：模拟优先 + 验证门禁（Simulation-first + Verification Gates）

> 适用：本项目（实验室时序控制程序）的深度重建过程。
> 原则：**每次大更改都必须结束于"可调试状态"**——不追求一次改完就能上真机，
> 而是保证任何时候都能在本机跑起来、看得到、验证得了，用模拟器贴近真实使用场景测试。

## 1. 四层验证门禁（更改的 Definition of Done）

| 门禁 | 内容 | 命令（项目根） | 贴近真实度 |
|---|---|---|---|
| G0 | 语法门：全仓库 py_compile | `python -m py_compile`（门禁脚本内） | — |
| G1 | 单元门：模拟引擎 + 假 NI 卡自测 | `python -m sim.scpi_engine_self_test`、`python PyDAQmx_fake_self_test.py` | 模块级 |
| G1b | 设备层回归门（含设备层冒烟）：适配器/桥/等价性冒烟脚本全集——C4a-C4e2 各设备族适配器、DeviceBridge 核心、VisaBackend 兼容、configInstru 迁移与引擎拆分等价性、反馈闭环、PulseStreamer JSON-RPC、registry 结构校验，共 18 项；逐脚本 exit 0 + stdout 成功标记双重判据，任一失败即停 | `python tools/gates.py --gate G1b`（t55 收编） | 组件级 |
| G2 | 时序门：真实参数端到端 + 时间线断言 | `python -m verifier.run_verification ./params/1expParams_test --tag gate` | 数据级 |
| G3 | GUI 冒烟：py310 起主窗口，调用易崩方法/关键操作链零异常 | `D:\python310\python.exe sim/gui_smoke.py`（t30 产出） | 使用场景级 |

**一次更改只有在 G0-G3 全绿 + git 检查点提交后，才算"结束于可调试状态"。**

## 2. 贴近真实使用的三个手段
1. **真实参数**：verifier 用 `params/1expParams_test`（39 步 / 400632 样本的真实实验参数）。
2. **真 GUI 操作链**：py310 真跑主窗口（模拟模式），脚本化点击/调用关键按钮路径
   （Write → Start → Stop → restart 等），零异常才算过。
3. **可观测产物**：每次验证留下 `verifier/sim_output/` 的时间线 PNG/CSV、
   SCPI 命令日志、report JSON——随时可查可对比。

## 3. 对旧架构的姿态
- **止血不重建**：旧代码只修"挡住调试"的问题（如窗口属性缺失 → 空对象加固），不做深度重构。
- **新开发进新框架**：模拟器（`sim/`）、验证装置（`verifier/`）、新分类目录里长；
  旧版本进 `legacy/` 归档，不维护。
- **重建以"可调试"为验收**：每个重建模块必须能通过 G0-G3。

## 4. 可调试状态硬定义（每次更改结束清单）
```powershell
D:\python310\python.exe run.py                                    # GUI 模拟模式能起、能点
python -m sim.scpi_engine_self_test                               # 15/15 PASS
python -m verifier.run_verification ./params/1expParams_test      # A1-A11 PASS
# 且 verifier/sim_output/ 存在本轮时间线 PNG/CSV
```

## 5. 一键门禁
```powershell
python tools/gates.py              # 按 G0→G1→G1b→G2→G3 顺序执行，任一失败即停并报告
python tools/gates.py --gate G1b   # 单跑设备层回归门（18 项设备冒烟，py310 执行）
```
退出码：0 = 全绿；非 0 = 首个失败门禁编号（1=G0, 2=G1/G1b, 3=G2, 4=G3）。
G1b 与 G1 同属单元门族：G1b 失败也返回退出码 2。

## 6. 版本历史
- v0.2（2026-08-25）：t55 收编设备层回归为 G1b 门禁——18 项设备冒烟脚本
  （适配器 ×12、桥/等价性 ×4、registry 校验、设备 GUI）纳入 `tools/gates.py`，
  双判据（exit 0 + stdout 成功标记）、fail-fast、py310 + SIM_MODE 注入执行。
- v0.1（2026-08-25）：范式确立；t30（GUI 空对象加固）作为 G3 门禁的首次落地。
