# waveforms/ 库存盘点（t7 P1 调查证据）

> **目的**：记录 t7 P1 任务（草稿/数据归 data/waveforms/，活目录不动）前的
> 全仓引用调查，作为后续 git mv 的事实基础。
>
> **生成方式**：手工 + grep + git ls-files，2026-09 静态快照。

## 1. 现状盘点（baseline）

`waveforms/` 共 670 个文件，分布如下：

| 类型     | 数  | 路径                        | .gitignore | git tracked |
|----------|-----|-----------------------------|------------|-------------|
| .py      | 504 | 全部子目录 + 顶层 0          | —          | 见下        |
| .bin     | 127 | 全部在 waveform_dir/         | 否         | 否          |
| .npy     | 19  | 顶层 5 + waveform_dir/ 9 + waveform_data/ 4 + waveform_1013/1 | 否 | 仅顶层 + optimal_control 周边 |
| .txt     | 13  | 顶层 1 + waveform_dir/ 10 + optimal_control/ 2 | 否 | 仅顶层 + optimal_control 2 |
| .wv      | 4   | 顶层 4                       | 否 | 仅顶层 4 |
| .npz     | 1   | 顶层 1                      | 否 | 仅顶层 1 |
| .pyc     | 1   | awg_waveforms/__pycache__    | 否 | 否 |
| .gitkeep | 1   | 顶层                        | 否 | 顶层 1 |

`.gitignore` 当前包含（节选）：

```
waveform_dir/   ← 本地运行态波形（501 .py + 全部 .bin 缓存等）
waveform_data/  ← 本地运行态波形数据
*.pyc
```

→ **`waveform_dir/` 与 `waveform_data/` 整目录不在 git 中**，运行时由本地
用户/脚本生成。git 可管控的只剩：

| 类别 | 路径 | 数量 |
|------|------|------|
| 神圣（GUI 加载） | `waveforms/awg_waveforms/example_gaussian.py` | 1 |
| 活目录零文件 | `waveforms/awg_waveforms/` 其余 | 0 |
| 数据文件（顶层） | `waveforms/{*.npy,*.wv,*.txt,*.npz}` | 9 |
| 草稿-数据子目录 | `waveforms/waveform_1013_optimal_control/` | 2 文件 |
| 草稿-数据子目录 | `waveforms/waveform_420_optimal_control/`  | 2 文件 |
| 占位 | `waveforms/.gitkeep` | 1 |

## 2. 引用证据表

### 2.1 `waveforms/awg_waveforms/` （**神圣，不动**）

| 文件 | 引用方式 | 引用源 |
|------|---------|--------|
| `example_gaussian.py` | `Path(__file__).resolve().parent.parent / "waveforms" / "awg_waveforms"`（`WAVEFORM_DIR` 硬编码）| `gui/waveform_register.py` L28 |
| 同上 | `_ROOT / "waveforms" / "awg_waveforms" / "example_gaussian.py"` | `tools/gui_awg_page_smoke.py` L143/L168/L177 |
| 同上 | `waveform_dir() → d.glob("*.py")` | `gui/waveform_register.py` L41（动态扫描） |

→ **结论**：铁律，绝不移动，绝不重命名。

### 2.2 `waveforms/waveform_dir/*.py` （**保留：旧 driver 动态加载入口**）

| 文件 | 引用方式 | 引用源 |
|------|---------|--------|
| 全部501 .py | `os.chdir(DIR_WAVEFORM)` + `importlib.import_module(self.waveform_name)`（runtime，由用户经 QFileDialog 选） | `devices/awg/newAWG_control_*.py`（×7）+ `devices/vsg/VSG_*.py`（×3） |

→ **结论**：**全部视为引用**——`OneAWG.load_waveform()` 在
`ControlExp_v20.py` L1419-1434 实例化窗口时被调用，运行时用户可在
QFileDialog 中选 `waveforms/waveform_dir/` 任意 .py。**任何 .py 都可能被
运行时引用**，故全部留在原位。

### 2.3 `waveforms/waveform_1013_optimal_control/gaussian_plus_deexc_v10.py`（**保留：dynamic load 备选副本**）

- 默认波形：`devices/awg/newAWG_control_Rydberg_Cheng.py` L154
  `self.waveform_name = 'gaussian_plus_deexc_v10'`
- 加载：`OneAWG.load_waveform()` → `os.chdir(DIR_WAVEFORM='waveforms/waveform_dir'); importlib.import_module('gaussian_plus_deexc_v10')`
- ⚠ 关键：动态加载器从 `waveforms/waveform_dir/` 取文件，而非本子目录

**但**：本子目录的 `gaussian_plus_deexc_v10.py` 是 `waveform_dir/` 副本的**历史遗留备份**——已存在
完全相同的拷贝在 `waveforms/waveform_dir/gaussian_plus_deexc_v10.py`
（diff 后内容相同），运行时动态加载走 `waveform_dir/` 的副本，本子目录的
副本**没有任何路径字符串引用**。

→ **结论**：可移动（本子目录副本为冗余）。同时 `default_parameters.txt`
零引用。

### 2.4 `waveforms/waveform_420_optimal_control/gaussian_v2.py`（**保留：dynamic load 备选副本**）

- 同上模式：默认波形 `devices/awg/newAWG_control_Rydberg_Cheng.py` L149 `gaussian_v2`
- 实际加载走 `waveforms/waveform_dir/gaussian_v2.py`（完全相同的副本）
- 本子目录文件**零路径引用**

→ **结论**：可移动。

### 2.5 顶层数据文件（**全部可移动**）

| 文件 | 引用方式 | 状态 |
|------|---------|------|
| `FrequencyGenerator.npy` | `np.save('FrequencyGenerator.npy', freq)`（**只写**，依赖 cwd）| 引用方 `devices/awg/newAWG_control_*_Cheng.py` 等十余处，**写入到 `USUAL_DIR=os.getcwd()`**，与 git 仓库根无关。git 仓里的文件是历史产物。 |
| `PowerGenerator.npy` | 同上模式 | 同上 |
| `timeGenerator.npy` | 同上模式 + `VSG_*_control_*` 注释示例 | 同上 |
| `WaveGenerator.npy` | 同上模式 | 同上 |
| `multisegment_reference.wv` | 硬编码绝对路径 `'D:/Controller/multisegment_reference.wv'`（与本仓文件**不同**）| 引用源：`devices/vsg/VSG_SinolinkSLVS44A_control_MW_v6_Le.py` 等。仓内文件为参考副本，无路径引用 |
| `table_AWG_test.txt` | 仅 1 处引用：`devices/awg/newAWG_control_Rydberg_Cheng.py` L919（**注释掉的字符串**）| 零有效引用 |
| `test_Cheng.wv` | 硬编码绝对路径 `'D:/Controller/test_Cheng.wv'` / `'D:/waveform/test_Cheng.wv'`（与本仓文件**不同**）| 仓内文件无引用 |
| `test_square_fc3000_fcst800_0dBm_tmax1_20ns.wv` | 零引用 | 可移动 |
| `waveform_data.npz` | `'D:/Controller/waveform_data.npz'`（与本仓**不同**）| 仓内文件无引用 |

→ **结论**：全部为运行时 cwd / 实验室机器绝对路径产物的仓内备份，无代码路径层面
引用。可安全 `git mv` 到 `data/waveforms/`。

## 3. 移动计划（实际执行）

```
waveforms/FrequencyGenerator.npy                                          -> data/waveforms/FrequencyGenerator.npy
waveforms/PowerGenerator.npy                                            -> data/waveforms/PowerGenerator.npy
waveforms/WaveGenerator.npy                                             -> data/waveforms/WaveGenerator.npy
waveforms/timeGenerator.npy                                             -> data/waveforms/timeGenerator.npy
waveforms/multisegment_reference.wv                                     -> data/waveforms/multisegment_reference.wv
waveforms/table_AWG_test.txt                                            -> data/waveforms/table_AWG_test.txt
waveforms/test_Cheng.wv                                                 -> data/waveforms/test_Cheng.wv
waveforms/test_square_fc3000_fcst800_0dBm_tmax1_20ns.wv                  -> data/waveforms/test_square_fc3000_fcst800_0dBm_tmax1_20ns.wv
waveforms/waveform_data.npz                                             -> data/waveforms/waveform_data.npz
waveforms/waveform_1013_optimal_control/default_parameters.txt          -> data/waveforms/waveform_1013_optimal_control/default_parameters.txt
waveforms/waveform_1013_optimal_control/gaussian_plus_deexc_v10.py       -> data/waveforms/waveform_1013_optimal_control/gaussian_plus_deexc_v10.py
waveforms/waveform_420_optimal_control/default_parameters.txt           -> data/waveforms/waveform_420_optimal_control/default_parameters.txt
waveforms/waveform_420_optimal_control/gaussian_v2.py                   -> data/waveforms/waveform_420_optimal_control/gaussian_v2.py
```

合计13 个 tracked 文件移动；保留 `waveforms/awg_waveforms/`、
`waveforms/.gitkeep` 与（gitignore）`waveforms/waveform_dir/`、`waveforms/waveform_data/`。

## 4. 风险与守卫

- **G0 语法门**：gates.py L86 `skip_dirs` 含 `"waveforms"`（basename 匹配），
  `data/waveforms/` 子树同样 basename 匹配，**自动被跳过**，无回归风险。
- **G1b AWG smoke**：仅读 `waveforms/awg_waveforms/example_gaussian.py`，
  该路径不变。
- **path_setup.py**："waveforms" 条目不动（满足任务铁律）。
- **.gitignore**：保持现状（`waveform_dir/` / `waveform_data/` / `*.pyc`），
  新增的 `data/waveforms/` 不需入 ignore（数据目录本就 .gitignore 风格，
  且本任务要求 git mv 即跟踪）。