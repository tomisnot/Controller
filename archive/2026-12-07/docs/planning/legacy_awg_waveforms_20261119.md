# 旧 AWG 页波形取证

2026-11-19。以最早提交备份 `02_最早提交_1a35ff8` 核对 AWG 页的控件和生成路径，以实验室屏幕照片核对当前参数名和显示值。照片中的红光脚本来自接手前完整备份。

## 页面如何生成参数表单

主窗口的 AWG 标签页装配 `WindowAWG_with_Siglent_Cheng.AWG_window`。这个容器把同一台 Siglent 的通道 1 和通道 2 分别交给两个 `newAWG_control_Rydberg_Cheng.OneAWG`，对应上排蓝光 420 nm 和下排红光 1013 nm。最早提交的红光默认模块是 `gaussian_plus_deexc_v10`。

| 照片区域 | 代码行为 |
| --- | --- |
| Info AWG | 查询仪器身份，显示返回的型号、序列号和固件。 |
| Steady State、Amp (Vpp)、Freq (MHz) | 按钮用左侧两个输入设置连续正弦。照片中蓝光为 0.4 Vpp、100 MHz，红光为 0.34 Vpp、105 MHz。 |
| Load Waveform | 取所选文件的模块名并导入 Python 模块，按 `parameter_list` 的顺序建立中栏输入框，以 `parameter_initial` 初始化。 |
| Save values / Load values | 参数文件保存两项稳态值、模块名和任意波形参数。读取时用文件里的模块名切换表单，再按行顺序填值。最早提交的示例实验目录有 `waveform1.txt` 和 `waveform2.txt`。 |
| Loop、Lock from Dummy、Stop | 下拉框使用同一份参数列表。旧线程约每 100 ms 读取 Dummy 文件，值变化时写入所选字段并重算上传。这里的 Stop 结束该联动。 |
| Update values 与右侧图 | 读取全部中栏输入为浮点数，生成样本、上传并画波形。横轴为 µs，纵轴为有符号的 DAC 码值。 |

源码入口：[主窗口装配](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/ControlExp_v20.py#L1175)、[双通道容器](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/WindowAWG_with_Siglent_Cheng.py#L31)、[脚本加载和表单](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/newAWG_control_Rydberg_Cheng.py#L372)、[更新入口](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/newAWG_control_Rydberg_Cheng.py#L933)。

## 蓝光 CH1 · gaussian_v2

最早提交与接手前完整备份的同名源码，统一换行后文本一致。令 `u = (t - t_center) / sigma`。脚本预先定义高斯幅度 `exp(-u²/2)`，再平方得到 `power_sweep = exp(-u²)`。旧 AWG 将平方后的值直接乘 RF 正弦，因此右图的电压包络是 `exp(-u²)`。

| 中栏参数 | 照片值 | 实际作用 |
| --- | ---: | --- |
| `light_shift` | 0.0 | 表单保留项。这份脚本的函数及最早 AWG 的有效生成路径均未使用。 |
| `P0` | 2.0 | 表单保留项。这份脚本与上传路径均未使用。 |
| `t_max` | 3.0 µs | 完整波形窗口与 AWG 波形周期。 |
| `amplitude` | 0.21 V | 任意波形幅度标度。旧驱动按两倍参数值设置满刻度，即 0.42 Vpp。 |
| `f0` | 100 MHz | 恒定 RF 载频。 |
| `sigma` | 0.30 µs | 平方前高斯的宽度参数，决定波包宽度。 |
| `t_center` | 1.65 µs | 波包中心。 |

[最早提交的蓝光脚本](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/waveform_420_optimal_control/gaussian_v2.py) · [测试实验的蓝光参数文件](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/1expParams_test/waveform1.txt)

## 红光 CH2 · 高斯激发与去激发

最早提交的 `gaussian_plus_deexc_v10.py` 已包含截断高斯、去激发平台、可选上升段和分段载频。照片实际加载的 `gaussian_plus_deexc_timelock_tmaxfollow_unit_t_ns_20260518.py` 位于接手前完整备份，参数名称及排列与照片对应。新版脚本把旧 `t_delay` 拆成 `t_delay0` 加 `t_gap(ns)/1000`，去激发平台时间改以 ns 输入，并额外声明自动时长字段。

| 中栏参数 | 照片值 | 实际作用 |
| --- | ---: | --- |
| `t_max_pulse_num` | 2.0 | 供 `update_t_range()` 选择由哪段脉冲推导窗口。旧 AWG 生成路径未调用这个函数。 |
| `t_max` | 11.0 µs | 旧 AWG 实际读取的完整生成窗口。 |
| `amplitude` | 0.8 V | 任意波形幅度标度。旧驱动满刻度设 1.6 Vpp。 |
| `f0` | 80 MHz | 高斯窗口内载频。 |
| `f_cut` | 90 MHz | 去激发起点之前、高斯窗口外的载频。即使幅度为零，旧算法仍积分这段载频。 |
| `f_deexc` | 80 MHz | 去激发起点之后的载频，延续至波形窗口结束。 |
| `sigma` | 0.25 µs | 平方前高斯的宽度参数。 |
| `t_center` | 1.26 µs | 高斯中心，也是去激发起点公式的基准之一。 |
| `t_adjust` | 0.6 µs | 去激发起点附加偏移。 |
| `t_delay0` | 51.16 µs | 去激发基准延时，源码按 µs 参与运算。 |
| `t_gap(ns)` | 110 ns | 额外间隔，源码除以 1000 后与基准延时相加。 |
| `t_deexcitation(ns)` | 1800 ns | 去激发平顶时长，源码换算为 1.8 µs。 |
| `t_cut` | 0.5 µs | 高斯截断半宽，正常情况下只保留中心 ± 半宽。 |
| `ratio_deexc` | 1.0 | 去激发段叠加在平方前的相对幅度。 |
| `t_ramp_deexc` | 0.0 µs | 去激发上升时长。非零时平方前按平方根上升，照片设置直接起平台。 |

去激发窗口内，脚本先将去激发项加到高斯项上，再把两者之和平方。窗口之外，对高斯项进行截断。红光载频按 `f_cut → f0 → f_cut → f_deexc` 的条件切换。

按照片读值和所存源码离线计算，红光高斯在 **0.76–1.76 µs**，去激发窗口在 **53.13–54.93 µs**。旧 AWG 用 **11 µs** 生成波形，所以第二段落在窗口外。这与照片显示第一段高斯、随后归零一致。现场当时加载的执行代码和完整配置没有通过照片独立确认。

`update_t_range()` 的两段分支读取 `t_gap` 与 `t_deexcitation`，但表单生成的键分别带 `(ns)`。直接向它传表单参数会在 `t_gap` 处报错。该函数写回 `t_max(us)`，而最早提交和接手前备份中的这条 AWG 生成与上传路径均读取 `t_max`。两处差异解释了为何不能只按字段名认定自动时长已经生效。

[最早提交的红光脚本](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/waveform_1013_optimal_control/gaussian_plus_deexc_v10.py) · [照片同名脚本](../../参考备份/Controller_重构前_20261101_162447/01_接手前完整版本/waveforms/waveform_dir/gaussian_plus_deexc_timelock_tmaxfollow_unit_t_ns_20260518.py)

## 脚本输出怎样变成右侧波形

旧 AWG 以 2400 MSa/s 为名义采样率估算样本数，至少 192 点并对齐到 16 的倍数。代码在包含两个端点的 `linspace(0, t_max, N)` 上调用包络函数，相位积分每步使用名义采样间隔 `1/2400 µs`。因此，精确复算时应区分包络取样网格与相位积分步长。

每点的归一化电压为 `power_sweep(t) × sin(2π × phase_cycles)`。相位周期数来自 `freq_sweep` 的积分。两份照片对应脚本的 `power_sweep_eff` 与 `power_sweep` 同形，旧 AWG 直接使用 `power_sweep` 生成 RF。随后码值经舍入和限幅，编码成 16 位小端二进制。上传另设整段周期 `t_max`、幅度 `2 × amplitude` Vpp、外部触发的 burst。改变中栏幅度会改变上传的电压标度，右图仍画全量程 DAC 码值。

用照片参数离线代入源码的纯数学函数，蓝光得到 7200 个样本，红光得到 26400 个样本。离线核对没有执行旧 GUI 或驱动。 [样本生成](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/newAWG_control_Rydberg_Cheng.py#L634) · [右图](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/newAWG_control_Rydberg_Cheng.py#L790) · [上传](../../参考备份/Controller_重构前_20261101_162447/02_最早提交_1a35ff8/newAWG_control_Rydberg_Cheng.py#L880)
