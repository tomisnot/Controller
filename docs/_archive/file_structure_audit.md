# 文件结构审计报告

> 审计时间：2025 年 | 范围：Controller 项目全树 | 性质：只读分析，不移动/删除任何文件

---

## 一、项目全貌

| 指标 | 数值 |
|------|------|
| 总文件数 | ~3125 |
| .py 源文件 | 751 |
| .md 文档 | 26 |
| .json 配置 | 31 |
| .txt 文本 | 487 |
| .pyc 编译缓存 | 1502 |
| 数据文件 (npy/npz/bin/wv/dat) | 182 |
| 顶层目录 | 24 个（含隐藏目录） |

### 顶层目录总览

```
Controller/
├── .agent-teams/          # AgentTeams 运行时（团队状态）
├── .vscode/               # IDE 配置 (settings.json)
├── __pycache__/           # ⚠️ 根级缓存 (47 .pyc)
├── barbutils/             # vendored 库 (8 files)
├── bridge/                # 设备桥接层 (18 files + 1 subdir)
├── devices/               # 设备驱动 (145 files + 15 subdirs)
├── docs/                  # 文档 (14 files)
├── experiment/            # 实验线程 (37 files + 3 subdirs)
├── gui/                   # GUI (71 files + 9 subdirs)
├── legacy/                # 旧代码归档 (28 files + 3 subdirs)
├── lib/                   # 本地库 (6 files + 1 subdir)
├── main/                  # 主程序 (4 files + 1 subdir)
├── params/                # 参数文件 (552 files + 39 subdirs)
├── pulsestreamer/         # vendored 库 (28 files + 5 subdirs)
├── PyDAQmx/               # vendored 库 (38 files + 5 subdirs)
├── serial/                # vendored 库 (90 files + 11 subdirs)
├── sim/                   # 模拟器 (85 files + 1 subdir)
├── sim_output/            # 运行时输出（模拟产物）
├── TheImagingSourceCamera/ # vendored 库 (38 files + 9 subdirs)
├── tools/                 # 工具脚本 (23 files + 1 subdir)
├── verifier/              # 验证装置 (120 files + 4 subdirs)
├── waveforms/             # 波形文件 (1701 files + 8 subdirs)
│
│  # ── 根目录 .py 基础设施（7 个，合理）──
├── path_setup.py
├── run.py
├── sim_bootstrap.py
├── PyDAQmx_fake.py
├── PyDAQmx_fake_self_test.py
├── stubs_pyvisa.py
├── stubs_pyserial.py
│
│  # ── 根目录散落文件（⚠️ 需要归位/清理）──
├── diff_uncommitted.txt
├── fake_timeline_dump.csv
├── integration_design_t2.md
├── integration_design_t2_diff_preview.md
├── waveform_read_call_chain.md
│
├── config.json            # 全局配置
├── README.md              # 项目说明
└── .gitignore             # git 忽略规则
```

---

## 二、各子目录结构审计

### 2.1 main/ （主程序入口）

| 项目 | 详情 |
|------|------|
| 文件 | `ControlExp_v20.py`（主 GUI 入口）|
| 子目录 | `__pycache__/` (2 .pyc) |
| 评价 | ✅ 结构清晰，单文件入口，职责明确 |

### 2.2 experiment/ （实验线程）

| 项目 | 详情 |
|------|------|
| 活动文件 | `ThreadRunExperiment16_Le_withelectrode.py`, `executor.py`, `feedback.py`, `scheduler.py` |
| 子目录 | `archive/` (25 files), `__pycache__/` (8 .pyc) |
| 评价 | ✅ archive/ 归档旧版线程，活动文件保持在顶层，结构合理 |

### 2.3 gui/ （图形界面）

| 项目 | 详情 |
|------|------|
| 顶层文件 | `base.py`, `config.py`, `device_panel.py`, `device_window.py`, `registry.py`, `__init__.py` |
| windows/ | 7 个 Window*.py + `.gitkeep` + `__init__.py` = 共 21 files |
| dao/ | `AOPanel_1.py`, `DAOControl_1.py`, `DOPanel_1.py` + 其他 = 共 22 files |
| common/ | `CountIterations_Cheng.py`, `DialogExpName_Cheng.py`, `__init__.py`, `.gitkeep` = 仅 4 files |
| __pycache__/ | 12 .pyc |
| 评价 | ⚠️ common/ 过于稀疏（仅 2 个实际模块），考虑合并至 gui/ 顶层或 dao/ |

### 2.4 devices/ （设备驱动）

| 子目录 | 文件数 | 职责 | 评价 |
|--------|--------|------|------|
| awg/ | 69 | AWG 控制模块（含 legacy/ 12 files + __pycache__ 38 .pyc） | ✅ 结构合理 |
| vsg/ | 31 | VSG 控制模块（含 legacy/ 24 files + __pycache__ 4 .pyc） | ✅ 结构合理 |
| pulse/ | 4 | 脉冲控制 | ✅ 合理 |
| analog/ | 4 | 模拟控制 | ⚠️ 文件名含拼写错误（见第三节） |
| adapters/ | 10 | Setpoint/Waveform 适配器（C4 系列产物） | ✅ 结构清晰 |
| legacy/ | 1 | `.gitkeep` 空目录 | ⚠️ 空目录（见第四节） |

### 2.5 bridge/ （设备桥接层）

| 文件 | 职责 |
|------|------|
| `__init__.py` | 包导出 |
| `ports.py` | 6 个 ABC 接口 + 3 个数据结构 |
| `connection.py` | ConnectionManager 连接复用骨架 |
| `spec.py` | DeviceSpec/State dataclass |
| `core.py` | DeviceBridge 核心 |
| `_migrate.py` | 时序线程迁移辅助 |
| `__pycache__/` | 12 .pyc |
| 评价 | ✅ 结构紧凑，职责清晰 |

### 2.6 sim/ （模拟器包）

| 类别 | 文件 | 数量 |
|------|------|------|
| 核心模块 | `scpi_engine.py`, `scpi_devices.py`, `wiring.py`, `__init__.py`, `instrument_registry.json`, `pulse_streamer_stub.py` | 6 |
| 冒烟测试 | `adapter_smoke_*.py` (×11), `bridge_smoke.py`, `bridge_visa_smoke.py`, `gui_smoke.py`, `gui_device_smoke.py`, `feedback_smoke.py`, `thread_wiring_final_smoke.py` | 16 |
| 验证/测试 | `verify_b8_fix.py`, `test_pydaqmx_fake_r1_r6.py`, `test_wiring_fix.py`, `engine_split_equivalence.py`, `config_bridge_equivalence.py`, `scpi_engine_self_test.py` | 6 |
| 审查报告 | `review_pydaqmx_fake_kimi-k3.md`, `review_scpi_engine_GLM53.md`, `review_wiring_M2.7.md` | 3 |
| __pycache__/ | 53 .pyc |

**评价**：⚠️ sim/ 职责混合——核心模块、测试、审查报告共存。建议：
- 审查报告 → `docs/` 或 `sim/reviews/`
- 冒烟测试 → `sim/smoke/`
- 单元测试 → `sim/tests/`

### 2.7 tools/ （工具脚本）

| 文件 | 职责 |
|------|------|
| `timeline_analyzer.py` | 时间线 CSV 分析工具 |
| `validate_registry.py` | 注册表验证 |
| `gates.py` | 门控工具 |
| `long_waveform_calculator.py` | 长波形计算器 |
| `long_waveform_calculator_gui_1.py` | 长波形计算器 GUI |
| `raman_fre.py` | Raman 频率工具 |
| `Siglent_AWG_TEST.py` | Siglent AWG 测试 |
| `Sinolink-MMEM_2.py` | Sinolink MMEM 工具 |
| `__pycache__/` | 15 .pyc |
| 评价 | ⚠️ 缺少 `__init__.py` 和 README；文件名大小写风格不一（部分大写开头，部分小写） |

### 2.8 lib/ （本地库）

| 文件 | 详情 |
|------|------|
| `barbutils.py` | ⚠️ 与 `barbutils/barbutils.py` 重复（见第三节） |
| `generalFunc.py` | 通用函数 |
| `__pycache__/` | 4 .pyc |
| 评价 | ⚠️ barbutils 重复 |

### 2.9 legacy/ （旧代码归档）

| 内容 | 详情 |
|------|------|
| `old_pyfiles/` | 24 个旧版 Python 文件 |
| `untitled0.py` | ⚠️ 未命名文件 |
| `.gitkeep` | 目录占位 |
| `__pycache__/` | 2 .pyc |
| 评价 | ✅ 归档结构合理 |

### 2.10 verifier/ （验证装置）

| 内容 | 详情 |
|------|------|
| 核心模块 | `assert_timeline.py`, `build_expected.py`, `driver.py`, `instr_assert.py`, `instr_driver.py`, `load_params.py`, `multi_iter.py`, `plot.py`, `run_verification.py`, `t6_verify.py`, `test_unit.py` |
| 样例参数 | `expParams_mini/` (5 files), `expParams_t6_mini/` (6 files) |
| 产物 | `sim_output/` (72 files) |
| 文档 | `README.md` |
| `__pycache__/` | 24 .pyc |
| 评价 | ⚠️ `verifier/sim_output/` 与 `sim_output/` 命名冲突（见第三节） |

### 2.11 docs/ （文档）

14 个文件，全为 `.md`：
- `sim_README.md`, `sim_quickstart.md`, `verification_design.md`, `verifier_README.md`
- `device_inventory.md`, `device_inventory_baseline.md`, `device_layer_design.md`
- `engine_refactor_d1.md`, `engine_feedback_d1.md`, `bridge_param_names.md`
- `refactor_r6_gui_eval.md`, `review_build_expected_qwen37max.md`
- `task_dependency_map.md`, `debugging_paradigm.md`

**评价**：✅ 结构合理，命名清晰

### 2.12 params/ （参数文件）

| 子目录 | 文件数 | 说明 |
|--------|--------|------|
| `1expParams_test/` | 26 | 主测试样例 |
| `expParams_test/` | 24 | 备用测试样例 |
| `expParams/` | 11 | 通用参数 |
| `AWG_params/` | 49 | AWG 参数（含 `exemple/`, `keysight_wfm/`, `waveforms/`, `__pycache__/`） |
| `Calibrations/` | 396 | 校准数据（20 个子目录） |
| `Dummy/` | 4 | 测试 dummy 文件 |
| `InfoExchange/` | 1 | ⚠️ 运行时产物 |
| `intensity/` | 11 | 强度参数 |
| `params_dir/` | 17 | 参数目录 |
| `Raman_sweep_tests/` | 12 | Raman 扫描测试 |

**评价**：⚠️ `InfoExchange/` 为运行时产物，应入 .gitignore；`AWG_params/exemple/` 拼写错误（应为 example）

### 2.13 waveforms/ （波形文件）

| 子目录 | 文件数 | 说明 |
|--------|--------|------|
| `waveform_dir/` | 1681 | 主波形目录（.bin/.npy/.py） |
| `waveform_data/` | 4 | 波形数据 |
| `waveform_1013_optimal_control/` | 3 | 最优控制波形 |
| `waveform_420_optimal_control/` | 3 | 最优控制波形 |
| 根级文件 | 9 | `.npy`/`.wv`/`.txt` 散文件 |

**评价**：✅ 子目录划分合理；根级 9 个文件量少，可保留

### 2.14 sim_output/ （运行时产物）

| 内容 | 详情 |
|------|------|
| `waveforms/` | 46 个子目录，14 个文件 |
| 其中空目录 | ~46 个（AddressingXY, Arduino, AWG, ... 等） |
| 评价 | ⚠️ 大量空目录；`sim_output/` 整体应入 .gitignore |

### 2.15 vendored 目录

| 目录 | 文件数 | 说明 | 评价 |
|------|--------|------|------|
| `barbutils/` | 8 | BARB 格式工具库 | ⚠️ 与 lib/barbutils.py 重复 |
| `pulsestreamer/` | 28 | Pulse Streamer 驱动 | ⚠️ 根级 vendored |
| `PyDAQmx/` | 38 | 官方 PyDAQmx 绑定 | ⚠️ 根级 vendored |
| `serial/` | 90 | pyserial 完整包 | ⚠️ 根级 vendored |
| `TheImagingSourceCamera/` | 38 | 相机驱动 | ⚠️ 根级 vendored |

**评价**：5 个 vendored 目录散置根级，增加目录噪音。建议集中至 `lib/vendored/`，但路径改动会影响导入——需谨慎评估。

---

## 三、关键问题清单

### 3.1 根目录散落文件（5 个）

| 文件 | 大小 | 性质 | 建议 |
|------|------|------|------|
| `diff_uncommitted.txt` | 8.8 KB | git diff 临时产物 | **删除** |
| `fake_timeline_dump.csv` | 40.3 KB | 模拟器运行时 dump | **删除** 或移至 `sim_output/` |
| `integration_design_t2.md` | 41.0 KB | 设计文档 | **→ docs/** |
| `integration_design_t2_diff_preview.md` | 17.6 KB | 设计文档 diff 预览 | **→ docs/** 或删除 |
| `waveform_read_call_chain.md` | 6.3 KB | 分析文档 | **→ docs/** |

### 3.2 Git 冲突残留文件

| 文件 | 位置 | 建议 |
|------|------|------|
| `AWG_params_v2_qm (Lab Account's conflicted copy 2024-12-19).py` | `params/AWG_params/` | **删除** |
| `dummy (Lab Account's conflicted copy 2023-09-22).txt` | `params/Dummy/` | **删除** |
| `waveform_dir/... (conflicted copy)` (×5) | `waveforms/waveform_dir/` | **删除**（已在 .gitignore 中，但应清理） |

### 3.3 手动复制品（"Copy" 文件）

| 文件 | 位置 | 建议 |
|------|------|------|
| `waveform_VSG - Copy.txt` | `params/1expParams_test/` | **删除** 或合并 |
| `dummy - Copy.txt` | `params/Dummy/` | **删除** |
| `addressing_pulse_expo_pulse - Copy.py` | `waveforms/waveform_dir/` | **删除** |

### 3.4 lib/barbutils.py vs barbutils/ 重复

- `lib/barbutils.py` 与 `barbutils/barbutils.py` 内容**完全相同**
- `lib/barbutils.py` 是 R1 重构时放置的，`barbutils/` 是 vendored 目录
- **建议**：保留 `barbutils/` 作为 vendored 目录；`lib/barbutils.py` 改为 `import barbutils.barbutils as barbutils` 的兼容包装，或直接删除

### 3.5 __pycache__ 散落（14 个目录，1502 个 .pyc）

| 位置 | 文件数 |
|------|--------|
| 根 `__pycache__/` | 47 |
| `bridge/__pycache__/` | 12 |
| `experiment/__pycache__/` | 8 |
| `gui/__pycache__/` | 12 |
| `legacy/__pycache__/` | 2 |
| `lib/__pycache__/` | 4 |
| `main/__pycache__/` | 2 |
| `pulsestreamer/__pycache__/` | 8 |
| `PyDAQmx/__pycache__/` | 9 |
| `serial/__pycache__/` | 26 |
| `sim/__pycache__/` | 53 |
| `TheImagingSourceCamera/__pycache__/` | 14 |
| `tools/__pycache__/` | 15 |
| `verifier/__pycache__/` | 24 |
| `params/AWG_params/__pycache__/` | 20 |
| `params/AWG_params/exemple/__pycache__/` | 8 |
| `params/AWG_params/Raman_sweep_tests/__pycache__/` | 8 |
| 其他 params subdirs | ~274 |

**.gitignore 已含 `*.pyc`**，但根级及 params 子目录的 `__pycache__/` 目录本身未被忽略。

**建议**：`.gitignore` 追加 `__pycache__/`

### 3.6 运行时产物

| 产物 | 位置 | .gitignore 状态 | 建议 |
|------|------|-----------------|------|
| `sim_output/` | 根目录 | ❌ 未忽略 | **追加至 .gitignore** |
| `params/InfoExchange/` | params 子目录 | ❌ 未忽略 | **追加至 .gitignore**（运行时写入） |
| `verifier/sim_output/` | verifier 子目录 | ❌ 未忽略 | **追加至 .gitignore** |

### 3.7 空目录

| 目录 | 说明 |
|------|------|
| `devices/legacy/` | 仅 `.gitkeep` |
| `sim_output/waveforms/{AddressingXY, Arduino, AWG, ...}` | ~46 个空目录（按设备名创建，但无产物） |

**建议**：`devices/legacy/` 保留（有 `.gitkeep` 是有意为之）；`sim_output/` 整体入 .gitignore 后空目录问题自动消失

### 3.8 未命名/低质量文件

| 文件 | 位置 | 建议 |
|------|------|------|
| `untitled0.py` | `legacy/` | 归档了，保留或删 |

### 3.9 拼写不一致

| 位置 | 问题 | 建议 |
|------|------|------|
| `devices/analog/Analog_pulese.py` | "pulese" → "pulse" | ⚠️ 旧代码命名，不建议改名（影响引用链） |
| `devices/analog/Analog_pulese_Cheng.py` | 同上 | 同上 |
| `devices/analog/Digital_pulese_v3_Cheng.py` | 同上 | 同上 |
| `params/AWG_params/exemple/` | "exemple"（法文）→ "example" | ⚠️ 保留（改名影响导入路径） |

### 3.10 命名风格不一致（tools/）

- 小写下划线：`timeline_analyzer.py`, `validate_registry.py`
- 大驼峰：`Siglent_AWG_TEST.py`, `Sinolink-MMEM_2.py`
- **建议**：新工具统一小写下划线风格；已有的不改（避免破坏引用）

---

## 四、path_setup.py 与实际目录对照

### path_setup.py 注册的目录

```python
_CATEGORY_DIRS = [
    "main", "experiment", "experiment/archive",
    "gui/windows", "gui/dao", "gui/common",
    "devices/awg", "devices/vsg", "devices/pulse", "devices/analog", "devices/legacy",
    "waveforms", "params", "lib", "tools", "legacy",
]
```

### 对照结果

| 注册路径 | 实际存在 | 评价 |
|----------|----------|------|
| `main` | ✅ | |
| `experiment` | ✅ | |
| `experiment/archive` | ✅ | |
| `gui/windows` | ✅ | |
| `gui/dao` | ✅ | |
| `gui/common` | ✅ | 目录存在但只有 4 个文件 |
| `devices/awg` | ✅ | |
| `devices/vsg` | ✅ | |
| `devices/pulse` | ✅ | |
| `devices/analog` | ✅ | |
| `devices/legacy` | ✅ | 空目录（仅 .gitkeep） |
| `waveforms` | ✅ | |
| `params` | ✅ | |
| `lib` | ✅ | |
| `tools` | ✅ | |
| `legacy` | ✅ | |

### 未注册但可能有模块的目录

| 目录 | 说明 | 是否需要注册 |
|------|------|-------------|
| `bridge` | bridge 包（有 `__init__.py`） | ⚠️ 若通过包路径导入则无需注册 |
| `sim` | sim 包（有 `__init__.py`） | ⚠️ 同上 |
| `verifier` | verifier 包（有 `__init__.py`） | ⚠️ 同上 |
| `devices/adapters` | 适配器子包（有 `__init__.py`） | ⚠️ 通过 `devices.adapters` 导入 |

**结论**：`path_setup.py` 注册的是裸名 import 路径（搬迁后兼容），bridge/sim/verifier 通过包路径导入，无需额外注册。✅

---

## 五、清理建议清单（分级）

### P0 — 立即清理

| # | 操作 | 现位置 | 目标 | 理由 | 影响评估 |
|---|------|--------|------|------|----------|
| 1 | 删除 | `diff_uncommitted.txt` | — | git diff 临时产物，无保留价值 | 无引用 |
| 2 | 删除 | `fake_timeline_dump.csv` | — | 模拟运行时 dump，已在 sim_output 中有等效产物 | grep 确认无代码引用 |
| 3 | 删除 | `params/AWG_params/AWG_params_v2_qm (Lab Account's conflicted copy 2024-12-19).py` | — | Git 冲突残留 | 有正名文件 `AWG_params_v2_qm.py` |
| 4 | 删除 | `params/Dummy/dummy (Lab Account's conflicted copy 2023-09-22).txt` | — | Git 冲突残留 | 有正名 `dummy.txt` |
| 5 | 删除 | `waveforms/waveform_dir/... (conflicted copy)` ×5 | — | Git 冲突残留 | 已入 .gitignore，但仍占磁盘 |
| 6 | 删除 | `params/1expParams_test/waveform_VSG - Copy.txt` | — | 手动复制品 | 有正名 `waveform_VSG.txt` |
| 7 | 删除 | `params/Dummy/dummy - Copy.txt` | — | 手动复制品 | 有正名 `dummy.txt` |
| 8 | 删除 | `waveforms/waveform_dir/addressing_pulse_expo_pulse - Copy.py` | — | 手动复制品 | |

### P1 — 建议归位

| # | 操作 | 现位置 | 目标位置 | 理由 | 影响评估 |
|---|------|--------|----------|------|----------|
| 9 | 移动 | `integration_design_t2.md` | `docs/integration_design_t2.md` | 设计文档归 docs/ | 无代码引用 |
| 10 | 移动 | `integration_design_t2_diff_preview.md` | `docs/integration_design_t2_diff_preview.md` | 设计文档归 docs/ | 无代码引用 |
| 11 | 移动 | `waveform_read_call_chain.md` | `docs/waveform_read_call_chain.md` | 分析文档归 docs/ | 无代码引用 |
| 12 | 移动 | `sim/review_*.md` (3 个) | `docs/review_sim_*.md` 或 `sim/reviews/` | 审查报告归文档目录 | 无代码引用 |

### P2 — .gitignore 补全

| # | 操作 | 内容 | 理由 |
|---|------|------|------|
| 13 | 追加 | `__pycache__/` | 14 个散落 __pycache__ 目录，1502 个 .pyc |
| 14 | 追加 | `sim_output/` | 模拟运行时产物（含 ~46 空目录） |
| 15 | 追加 | `params/InfoExchange/` | 运行时写入的 InfoCounter1.dat |
| 16 | 追加 | `verifier/sim_output/` | 验证运行产物 |

### P3 — 可保留/观察

| # | 项目 | 状态 | 说明 |
|---|------|------|------|
| 17 | `lib/barbutils.py` | 重复 | 与 `barbutils/barbutils.py` 相同；保留作兼容包装或删除 |
| 18 | `devices/legacy/` 空目录 | 有意占位 | `.gitkeep` 说明是有意为之，保留 |
| 19 | `gui/common/` 稀疏 | 可接受 | 2 个模块 + 包文件，可保留待扩展 |
| 20 | vendored 目录根级 | 可接受 | 集中至 `lib/vendored/` 改动大、风险高；路径依赖复杂，暂不迁移 |
| 21 | `untitled0.py` | 已归档 | 在 legacy/ 中，无影响 |
| 22 | `devices/analog/` "pulese" 拼写 | 不改 | 旧代码命名，改名影响引用链 |

---

## 六、目录层级合理性评估

### 6.1 命名逻辑

| 评价 | 说明 |
|------|------|
| ✅ 主要目录命名清晰 | main/experiment/gui/devices/bridge/sim/tools/lib/legacy/verifier/docs/params/waveforms |
| ✅ 子目录按功能分组 | devices/{awg, vsg, pulse, analog, adapters, legacy} |
| ⚠️ _Cheng/_Le/_kj 后缀残留 | 主要集中在 legacy/ 和 gui/windows/ 中，活动模块已清理 |
| ⚠️ tools/ 文件名大小写不一致 | 建议新文件统一小写 |

### 6.2 层级深度

| 目录 | 最大深度 | 评价 |
|------|----------|------|
| `main/` | 1 | ✅ 扁平 |
| `experiment/` | 2 | ✅ 合理 |
| `gui/` | 2 | ✅ 合理 |
| `devices/` | 2 | ✅ 合理 |
| `bridge/` | 1 | ✅ 扁平 |
| `sim/` | 1 | ✅ 扁平 |
| `tools/` | 1 | ✅ 扁平 |
| `params/` | 3 | ✅ 合理（日期→子目录→文件） |
| `waveforms/` | 2 | ✅ 合理 |
| `legacy/` | 2 | ✅ 合理 |

**结论**：目录深度普遍 1-3 层，结构扁平合理。

### 6.3 重复/冗余

| 问题 | 影响 |
|------|------|
| `lib/barbutils.py` vs `barbutils/barbutils.py` | 内容相同，维护两份 |
| `sim_output/` vs `verifier/sim_output/` | 两套输出目录，命名冲突 |
| `params/1expParams_test/` vs `params/expParams_test/` | 两套测试参数，可能有冗余 |

---

## 七、总结

### 整体评价

项目文件结构经 R1-R8 重构后**整体合理**：
- ✅ 主目录按职责划分清晰（main/experiment/gui/devices/bridge/sim/verifier）
- ✅ 旧代码有归档路径（legacy/、experiment/archive/、devices/*/legacy/）
- ✅ 文档有独立目录（docs/，14 篇文档）
- ✅ vendored 库与自有代码分离
- ✅ path_setup.py 与实际目录一致
- ✅ 目录深度 1-3 层，扁平易导航

### 主要改进空间

1. **根目录散落 5 个文件**（3 个设计文档 + 2 个临时产物）→ 归位/删除
2. **Git 冲突残留 ×5 + 手动复制品 ×3** → 清理
3. **__pycache__ ×14 目录 + sim_output/ + InfoExchange/** → .gitignore 补全
4. **lib/barbutils.py 重复** → 保留 vendored 目录，删除 lib/ 副本
5. **sim/ 职责混合** → 测试/审查报告考虑分目录
6. **vendored 目录根级散落** → 长期可考虑集中，但短期不改

### 建议执行顺序

```
P0 立即清理（8 项删除）→ 0 风险，立刻生效
  ↓
P1 归位（4 项移动） → git mv，安全
  ↓
P2 .gitignore 补全（4 项追加） → 一行文本，安全
  ↓
P3 观察项（6 项） → 按需处理
```
