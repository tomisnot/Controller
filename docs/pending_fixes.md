# 待办修改总清单（暴露问题汇总）

> 按优先级/类别。✅=已完成，🔧=待修，📋=等决策，⏸=挂起。

---

## A. 立即要修（设备页/适配器 bug）

- 🔧 **RB1 别名缺失**：`_SUPPORTED_PARAMS` 声明 fsk_hop/hop_freq/fsk_carrier 但 `_PARAM_ALIASES` 没注册 → GUI 显示却提交"不支持"（自相矛盾）。修：补别名 或 声明别名合并（B 方案）
- ✅ **同 IP 多通道路由冲突**（t70 已修）：wiring 建立 devices_by_address 全枚举（primary=最先注册者，不再覆盖丢失）+ rf_extra `_RFBackend` 补 "DEVICE <name>" 首行问候（rf.py 同款；引擎认识才发，真机零影响）→ RB2 命令进自己引擎设备，孪生零串档（事实断言 45/45）。registry 未登记设备（PushOP/AddressingRF）维持 primary 兜底路由
- ✅ **rf.py 族 channel 双 C 前缀**（t72 已修）：`_RFAdapterBase.__init__` 归一 channel（"C1"形→裸数字，模板自带 C 前缀不变）——生产装配（registry/DEVICE_META 传 "C1" 形；limb_map 传 int 形本就安全）实发从 `CC1:BSWV`（sim 永不匹配；对真机同为非法命令，ground truth=legacy C1:BSWV）恢复单 C。**生产路径断言**已入 adapter_smoke_rf 4b 节（bridge 真实装配 6 台：无 CC 前缀 + 命令形制精确 + 频率进引擎状态），GUI 走查 8 台频率首次落地引擎、同机双通道零串扰
- ✅ **siglent FRQ 带 Hz 后缀 parse 静默丢值**（t72 已修）：`parse_freq` 后缀表补 HZ/UHZ（判定顺序 GHZ>MHZ>KHZ>UHZ>HZ）——旧缺 HZ → float("…Hz") ValueError → matched=True 却 state 空（engine L204 对 dict parser 结果做 state.update，"FRQ pattern 不存状态"系旧误注释，已在 smoke 修正归因）。三形式单测（100MHz/100e6/100000000Hz==1e8）+ 引擎端到端断言入 scpi_engine_self_test（G1）；md 表 HFRQ 同修
- ✅ **socket 后端空闲掉线无自动重连**（t82 已修，10053 根治）：新增 devices/adapters/_conn_retry.py（连接失效白名单分类：10053/10054/10057/10058/BrokenPipeError/peer-closed；超时与"not open"不触发）+ eom/rf/rf_extra/awg/vsg 五族后端 write/query 拆 `_once` 接 run_with_reconnect——失效→close→100ms 退避→open() 重连（问候/ack 状态复位）→重试一次；仍失败上抛**原始错误**（param_registry 红态语义不变）。sim 真机同路径生效；sim 侧 t72 的 600s 空闲超时继续作为第一道缓解。smoke=sim/socket_retry_smoke.py（G1b 常驻，24 断言：分类矩阵/单次上限/退避/双失败原始错误/enable_all 链 Coolmot+BlueEOM 死连接透明恢复换新 socket/引擎落值；GUI 走查杀连接再提交不闪红）。集成冒烟还揪出分类器初版漏判：Python 把 10058 映射为 BrokenPipeError 且值挂 errno（winerr=None）——已双通道识别
- 🔧 **RamanEOM modulation 命令表缺口**：适配器发 `:SOUR:AM:STATe ON` 但 `keysight_eom_table` 无 AM pattern → unmatched（adapter_smoke 已知缺口）
- 🔧 **sim 适配器 get 缓存化**：t51/t35 约定 status/get 只读缓存不触发真机 I/O——GUI 已容错，适配器/引擎侧未完全落地
- ✅ 参数超量 / 两阶段提交删列 / 回读清绿 / 10053 / 重复 UI 名 / 最近命令后台化 / 块尺寸与 header 文字 —— 已修

## B. 架构级重构（设备管理原则待落地）

- 🔧 **设备说明书单表（`_PARAMS`）**：声明+别名+命令知识合并一处（原则二/五），消灭分散登记（registry/命令表/limb_map/_migrate）
- 🔧 **设备目录化 + 扫描自动装配**（原则方案 P0-P1）：driver+adapter+ui 三件事自包含，框架派生装配/路由/GUI
- 🔧 **三级形态落地（P2）**：simple 已基本成形；complex（AWG/VSG 大块）；**independent 未实现**（相机/SLM 入口块）
- 🔧 **设备插件热加载全通（P3）**：现在只热加载 UI 类；driver+adapter+命令表整体 reload 未完成
- 🔧 **时序参数自动接入（P4）**：从 `_PARAMS` 自动生成 configInstru 参数项——新设备连入时序仍手工

## C. 已知缺口待决策

- 📋 **Calibrations 复活 vs 降级文件夹管理器**（t22/t34 提，用户未拍板——还用它做 Detektor 校准吗？）
- 📋 **Vx/Vy/Vz 双身份冲突**（t14 高危：registry 独立设备 vs _migrate 映射电极点；未解决）
- 📋 **at-will-better exec 安全**（Loops 页 Python 代码直执行风险，t19 提）
- 📋 **双机 bug 清单时序侧项**（timing_summary_final B1-B7 中"时序侧可优化"的：校准 value=1 静默忽略、sim 假完成、anacon 1.1-1.6s 延迟、'c' 死代码、暂停超时未定义触发等——在"双机协同逻辑不动"约束下挑能做的）
- 📋 **暂停键双机联动 / 协议扩展**（U-T1~U-T3，用户之前倾向"不改双机逻辑"）

## D. 增强待办

- 🔧 **AWG/VSG 增强**（f2 谋划：方案 A + bridge 补 upload_waveform/list_waveforms/preview_waveform + P5a/b/c）
- 🔧 **两阶段提交推广**到 Loops/Instruments 等旧参数页（现仅设备页）
- 🔧 **gui/registry.py `window_module` 死函数**（t57 提的分隔符 bug，删或修）

## E. 挂起/约束

- ⏸ **Detector 清理待确认 3 项**（AndorCameraZyla 77MB / Optotune SDK 280MB / iDus 旧版——用户说"先不整理了"）
- ⏸ **双机协同逻辑不动**：相机↔时序触发链/TCP/InfoExchange 保持原样，只允许时序侧实现优化
- ⏸ **gmi minimax 仅留小工**；**DS-V4F 同源不并行**；**ox-alpha 已剔除**
