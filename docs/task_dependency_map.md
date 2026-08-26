# AgentTeams 任务依赖地图（Controller 重构）

> 目的：把团队任务从"口头编排"恢复为"结构化依赖图"。
> 说明：t7 之后部分任务创建时未填 dependencies 元数据（靠 assignee + 队长编排保证串行），
> 本文件记录**逻辑依赖**（谁必须先完成谁才能开始）；新任务一律在创建时挂 dependencies。

## 一、已完成阶段

```
基础设施（t1-t6，有依赖链）
  t1 Fake DAQ+stubs ──► t2 sim 集成 ──► t3 验证装置
  t4 SCPI 引擎 ──► t5 接线层 ──► t6 验证扩展

质量闭环（t7-t13）：t7 审查wiring ──► t8 修B8；t10 审查fake ──► t11 修R1/R6；
                    t9 修B2/B3；t12 补VOLTage；t13 正则审计（队长）

重构 R1-R8（t14-t21）：t14 骨架 ──► R2-R7 并行搬迁（t15-t20）──► t21 总验收

待办+GUI（t22-t24）：t22 V电极注册；t23 BB补表；t24 GUI止血P1
巡回（t25-t28）：文档/工具/审查（独立）
修复（t29）：parse 守卫

GUI 加固（t30）：Null Object ──► t31 GUI 整合（删旧+基类/注册表）
```

## 二、设备层桥接（方向 B+C，已完成）

```
B 配置系统（t33）          ──► C2 DeviceSpec（t35）需要 config 的 mode 概念（逻辑前置）
C1 盘点（t32）             ──► C2（t35）原料
C3 桥协议（t34）           ──► C4 适配器（t36-t39, t41-t42）实现它
C4 适配器全批 ──► C5a DeviceBridge 核心（t40）
C5a ──► C5b 线程迁移（t43，等价性验证）
C5a ──► C6 设备 GUI（t44）
```

## 三、当前进行中（有依赖）

```
t45 DeviceWindow 接入主界面（minimax27）     [独立，无前置]
t46 D1 时序引擎拆分设计+骨架（minimax27-g1） [依赖: t43 C5b 已完成]
```

## 四、待办管线（已建依赖，自动门控）

```
t47 D2 线程接线（scheduler/executor 接入，线程变薄）  [依赖: t46]
t48 D3 反馈接通（photoDiode）                        [依赖: t47]

（后续候选，按需建）
- EOM despacito 进适配器            [依赖: C4 适配器（已完成）]
- RB1 FSK 迁移                      [依赖: t43]
- PulseStreamer JSON-RPC sim 服务器  [依赖: t38]
- VisaBackend StubInstrument 兼容   [依赖: t34]
- 设备窗口真机模式接入              [依赖: t45]
```

## 五、纪律（向前看）

1. 创建任务**必须**填 `dependencies`（本文件为权威逻辑图）。
2. 并行任务须证明零文件冲突（如 t45 改 main/，t46 新增 experiment/ 模块）。
3. 每阶段完成即更新本文件（新增任务节点 + 状态）。
