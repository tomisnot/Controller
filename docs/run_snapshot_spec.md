# 快照与运行记录

当前快照是唯一设备配置，保存在 `data/runtime/current_snapshot.json`：设备参数、时序、波形、环境、期望和编译状态。扫描计划独立保存在 `data/runtime/plan.json`。

## 提交

点运行，界面把当前快照交给服务：

```python
receipt = client.call("experiment.submit", spec=spec, request_id="dc-run-001", reason="偏置电源设置")
```

服务**不做校验、不编译**，只写一条运行记录：`run_id`、`snapshot_id`（提交内容的哈希）、`request_id`、时间、提交者、原因、状态（固定 `queued`）。相同请求 ID 与相同内容返回原回执；相同请求 ID 配不同内容会被拒绝。

接口只有 `experiment.submit`。

## 编排运行

1. 有 `plan` 时建立 `data/runtime/sequences/<时间>/`：
   - `plan.json`：运行编号、点数、plan 原文；
   - `point-0001.json`：第一个点的快照；
   - `results/`：以后放实验结果。
2. 按 plan 逐点把值写回当前快照和设备组件，每秒一步。
3. 没有真实设备，单点执行省略；执行器接入后替换那 1 秒。
4. 结束后恢复运行前的快照。

没有 `plan` 时，运行成功后把快照备份到 `data/runtime/snapshots/`。

## 波形任务

波形通道在快照里存任务脚本和参数值（可带 `resolved` 配方，但不强制）。波形任务参数的轴只改参数值，不重新生成配方；执行端以后跑任务生成波形。

## 扫描计划

`plan.axes` 在 `data/runtime/plan.json` 里可以带界面字段（`mode/start/step/count/direction/expression`）用于重开编辑器；提交时只发送 `path`、`values`。多个轴按笛卡尔积展开成点。
