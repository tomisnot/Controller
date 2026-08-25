# Waveform file loading call chain

## 1. 目标文件
- `waveform_dir/microwave_N_four_pulses_variable_ini_read_pulses_v6.py`

这个文件本身不直接被硬编码引用；它是作为 `waveform_name` 动态加载的 Python 波形模块。

## 2. 关键加载模块
- `newAWG_control_AOM_addressing_Cheng.py`

这是当前项目内负责把 `waveform_dir` 中 Python 波形定义载入并生成 AWG 数据的核心控制模块。

## 3. 入口实例化层
在项目中，下列文件会实例化 `newAWG_control_AOM_addressing_Cheng.OneAWG`：
- `AWG_AOM_Addressing_Cheng.py`
- `AWG_AOM_Addressing_Cheng_1.py`

其中最典型的调用方式是：
```python
self.AWG_window_1 = AWG_control.OneAWG(self, self.AWG_name_1, '1')
```

## 4. 主体调用栈
### 4.1 `OneAWG.__init__`
- 初始化 GUI 及波形相关参数
- 设定 `self.waveform_name = 'microwave_four_pulses_v2'`
- 调用 `self.initUI()`

### 4.2 `OneAWG.initUI()`
- 初始化 `self.args`, `self.tableAWG`, `self.P_normed` 等
- 调用 `self.createDocks()`

### 4.3 `OneAWG.createDocks()`
- 创建 GUI 界面布局
- 调用 `self.load_waveform()` 来载入当前默认/所选波形模块

### 4.4 `OneAWG.load_waveform()`
- 将标签更新为当前 `self.waveform_name`
- `os.chdir(DIR_WAVEFORM)` 进入 `waveform_dir`
- `self.module = importlib.import_module(self.waveform_name)`
  - 这里动态加载 `waveform_dir/<waveform_name>.py`
  - 对于用户选中的文件名，如 `microwave_N_four_pulses_variable_ini_read_pulses_v6`，会加载对应模块
- 返回工作目录到 `USUAL_DIR`
- 调用 `self.create_interface_for_waveform()`

### 4.5 `OneAWG.create_interface_for_waveform()`
- 读取波形模块的参数定义：
  - `self.module.parameter_list`
  - `self.module.parameter_initial`
- 为每个参数创建 GUI 文本框
- 形成波形参数面板

### 4.6 `OneAWG.get_name_waveform_to_load()`
- 通过 `QFileDialog` 选择 `waveform_dir` 下的文件
- 更新 `self.waveform_name`
- 再次调用 `self.load_waveform()`

### 4.7 `OneAWG.updateAWG()`
- 触发按钮：`Update values`
- 调用 `self.get_parameters()`
- 调用 `self.change_waveform(self.args)`

### 4.8 `OneAWG.get_parameters()`
- 从 GUI 文本框读取每个参数值
- 填充 `self.args` 字典

### 4.9 `OneAWG.change_waveform(args)`
- 生成波形：`self.create_singlet_waveform(args)`
- 绘图：`self.plot_waveform(...)`
- 写 `.bin` 文件并发送给设备：`self.send_singlet_waveform()`
- 读取回波形数据：`self.get_singlet_waveform()`

### 4.10 `OneAWG.create_singlet_waveform(args)`
- 计算 `t_max = args['t_max']`
- 设定采样点数 `n_samples`
- 生成 `time_list`
- 依次计算：
  - `P_normed = [self.module.power_sweep(t, args) for t in time_list]`
  - `P_normed_eff = [self.module.power_sweep_eff(t, args) for t in time_list]`
  - `freq = [self.get_freq(t, args) for t in time_list]`
  - `phase = self.get_phase(args, time_list)`
- 组合波形：
  - `table_AWG_normed = P_normed * sin(2*pi*phase)`
- 量化、裁剪、转为 `uint16`
- 写 `waveform_dir/<waveform_name>.bin`

### 4.11 `OneAWG.get_freq(t, args)`
- `return self.module.freq_sweep(t, args)`

### 4.12 `OneAWG.get_phase(args, time_list)`
- 累积积分频率：`quad(self.get_freq, t, t+1/self.sampling_rate, args)`
- 如果波形模块有 `offset_phase`：
  - 计算 `offset_phase = [self.module.offset_phase(t, args) for t in time_list]`
  - 加到主相位上

### 4.13 `OneAWG.send_singlet_waveform()`
- 读取 `waveform_dir/<waveform_name>.bin`
- 发送 AWG SCPI 指令，写入仪器

## 5. `waveform_dir` 文件里核心函数
在 `microwave_N_four_pulses_variable_ini_read_pulses_v6.py` 中，主要定义：
- `parameter_list`
- `parameter_initial`
- `power_sweep(t, args)`
- `power_sweep_eff(t, args)`
- `freq_sweep(t, args)`
- `offset_phase(t, args)`

这些函数被上述 AWG 控制类直接调用来生成微波波形。

## 6. 备注
- `self.waveform_name` 的默认值本来是 `'microwave_four_pulses_v2'`，但用户可以在 GUI 中通过文件选择加载其他 `waveform_dir` 下的模块。
- 这个加载过程是“动态 import”，因此模块文件名就是运行时参数，不是固定代码引用。
- 该机制在多个 AWG 控制脚本中复用，但本次调查聚焦于 `newAWG_control_AOM_addressing_Cheng.py` 这一实现。

## 7. AWG 4（Addressing AWG）设备与 UI 调用链

### 7.1 设备入口
- `AWG_AOM_Addressing_Cheng.py`
  - 创建 AWG 4 控制窗口：`self.AWG_window_1 = AWG_control.OneAWG(self, self.AWG_name_1, '1')`
  - 设备 VISA 地址：`self.AWG_name_1 = 'TCPIP0::192.168.1.24::inst0::INSTR'`
  - 窗口标题：`Control AWG 4 (AOM addressing)`

### 7.2 AWG 4 控制类
- `newAWG_control_AOM_addressing_Cheng.py`
  - `OneAWG` 初始化时识别 `TCPIP0::192.168.1.24::inst0::INSTR` 且 `index_channel == '1'`
  - 设置 `self.awg_label = "--AWG 4 (addressing)--"`
  - 采样率：`self.sampling_rate = 1200`
  - 编码精度：`self.nb_encoding_bits = 16`

### 7.3 UI 触发点
- `AWG_AOM_Addressing_Cheng.py` 将 `OneAWG` 的 dock 添加到窗口：
  - `self.d1 = self.AWG_window_1.d1`
  - `self.area.addDock(self.d1,'left')`
- `newAWG_control_AOM_addressing_Cheng.py` 中关键按钮：
  - `Load Waveform:` 按钮：`self.load_waveform_button.clicked.connect(self.get_name_waveform_to_load)`
  - `Update values` 按钮：`self.update_AWG_btn.clicked.connect(self.updateAWG)`

### 7.4 与主程序的关联
- `ControlExp_v20.py` 中 `initTab_AWG()` 创建 Addressing AWG 窗口：
  - `self.awgWindow_addressing = AWG_AOM_Addressing.AWG_window(parentGUI = self)`
- 主程序可以直接调用 AWG 4 逻辑：
  - `self.awgWindow_addressing.AWG_window_1.updateAWG()`
  - `self.awgWindow_addressing.AWG_window_1.updateAmplitudeAWG()`
  - `self.awgWindow_addressing.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)`

### 7.5 触发 `send_singlet_waveform()` 的路径
- `Update values` -> `updateAWG()` -> `change_waveform(self.args)` -> `send_singlet_waveform()`
- 这意味着：AWG 4 的 `.bin` 发送操作是通过 UI 上的 `Update values` 触发的。 

---

> 文档状态：`AWG 4` 设备路径已追加，含设备地址、UI 按钮和主程序调用点。