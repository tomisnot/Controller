"""
sim — DAQ-sim-phase1 模拟基础设施

Phase 1 (t2):
  - sim_mode 开关: SIM_MODE=1

Phase 2 (t4) + t118 S3/S4:
  - scpi_engine: 通用 SCPI 模拟引擎（命令表来自适配器说明书 device_tables）
  - device_tables: 说明书 → 引擎命令表的机械构建器（替代旧 scpi_devices.py）
  - wiring: SCPI 引擎接入层（路由/注册从 load_specs 说明书派生）
  - pulse_streamer_stub: PulseStreamer JSON-RPC 模拟
"""
