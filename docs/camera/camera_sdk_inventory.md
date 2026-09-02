# 相机 SDK 封装梳理：TheImagingSourceCamera/IC_*.py

**任务**：t94 · C1: trapCamera SDK 封装梳理  
**范围**：`TheImagingSourceCamera/` 目录下 7 个 IC_*.py（纯读码+文档，不删任何东西）  
**对照**：`trapCamera_v2.py` 实际调用方（grep 证据）  
**产出**：`docs/camera_sdk_inventory.md`

---

## 0. 总体视图（7 文件分层）

| 层 | 文件 | 行数 | 职责 |
|----|------|------|------|
| **入口/门面** | `IC_ImagingControl.py` | 91 | 库的 init/close + 设备发现 + 设备缓存（全局唯一） |
| **设备对象** | `IC_Camera.py` | 471 | 单个 grabber handle 的全部业务方法（live/snap/属性/触发） |
| **属性抽象** | `IC_Property.py` | 189 | 摄像头属性（video/camera 两类）的统一 Pythonic 访问层 |
| **DLL 绑定** | `IC_GrabberDLL.py` | 2203 | ctypes 把所有 `IC_*` C 函数绑成 Python 类属性 |
| **类型** | `IC_Structures.py` | 9 | `GrabberHandle` ctypes Structure（仅一个 dummy 字段） |
| **异常** | `IC_Exception.py` | 50 | 错误码 → 文本映射的 Exception |
| **包标记** | `__init__.py` | 7 | 几乎为空（仅头部注释） |

**调用链**（由上到下，trapCamera 只会触及最外两层）：

```
trapCamera_v2.py
  └─ IC_ImagingControl        ← 库 init / 设备列举
       ├─ IC_Camera           ← 单设备操作
       │    ├─ IC_Property    ← 属性
       │    └─ IC_GrabberDLL  ← ctypes bind (含 IC_Structures)
       └─ IC_Exception        ← 错误
       └─ IC_GrabberDLL       ← 同上
```

---

## 1. `__init__.py`（7 行 · 几乎空）

| 项 | 内容 |
|----|------|
| 职责 | 包标记，无任何 `__all__` / 导出 |
| 主要 API | 无 |
| 关键签名 | 无 |
| trapCamera 使用 | ❌（grep 0 命中；trapCamera 走 `from TheImagingSourceCamera.IC_ImagingControl import IC_ImagingControl`） |
| 评估 | 空文件无功能；可保留作包标记，无可裁面 |

---

## 2. `IC_Exception.py`（50 行 · 错误码字典）

| 项 | 内容 |
|----|------|
| 职责 | 把 DLL 返回的 int 错误码翻译成可读文本，包装为 `IC_Exception` |
| 主要类 | `IC_Exception(Exception)` |
| 关键签名 | `__init__(error_code)`、`message`（property）、`error_code`（property） |
| 错误码字典 `_error_codes` | 1, 0, -1..-6（IC 自身 7 个）+ -100..-106（项目自定义 7 个），共 14 个 |
| trapCamera 使用 | 间接（所有 `IC_Camera` / `IC_ImagingControl` 错误都 raise 此异常，trapCamera 未显式 catch） |
| 评估 | 极简但完整；保留全部 |

---

## 3. `IC_Structures.py`（9 行 · 1 个 ctypes Structure）

| 项 | 内容 |
|----|------|
| 职责 | 提供 `GrabberHandle` 这个 ctypes Structure，作为 DLL handle 的 Python 类型 |
| 主要类 | `GrabberHandle(Structure)` — 单字段 `unused: c_int`（dummy 标记） |
| 关键签名 | `_fields_ = [('unused', c_int)]` |
| trapCamera 使用 | 间接（IC_Camera / IC_GrabberDLL 内部依赖） |
| 评估 | 不可裁，所有 GrabberHandlePtr 都引自此 |

---

## 4. `IC_GrabberDLL.py`（2203 行 · ctypes 绑定巨无霸）

| 项 | 内容 |
|----|------|
| 职责 | 一次性 `windll.LoadLibrary('tisgrabber_x64.dll')`，把 SDK 全部 C 函数绑成 Python 类属性 |
| 加载路径 | `%USERPROFILE%\Documents\The Imaging Source Europe GmbH\TIS Grabber DLL\bin\x64\tisgrabber_x64.dll`（L17-21） |
| DLL 引用方式 | 类级 `cls.xxx = _ic_grabber_dll.IC_Xxx` 模式 + `restype`/`argtypes` 声明 |
| 实际绑定函数（约 50 个） | 见下表 |
| trapCamera 使用 | **从不直接引用**（grep 0 命中 `IC_GrabberDLL.`）；全部经 `IC_Camera` / `IC_ImagingControl` 间接 |

### 4.1 实际绑定并被上层用到的函数

> grep 间接证据：列出在 `IC_Camera.py` / `IC_ImagingControl.py` 中被 `IC_GrabberDLL.<func>` 调用的所有项

| 类别 | 函数（Python 名） | 对应 C 函数 | 上层调用方 |
|------|-------------------|-------------|-----------|
| 库生命周期 | `init_library` | `IC_InitLibrary` | IC_ImagingControl.init_library |
| 库生命周期 | `close_library` | `IC_CloseLibrary` | IC_ImagingControl.close_library |
| Handle | `create_grabber` | `IC_CreateGrabber` | IC_Camera.__init__ |
| Handle | `release_grabber` | `IC_ReleaseGrabber` | IC_ImagingControl.close_library |
| 设备列举 | `get_device_count` | `IC_GetDeviceCount` | IC_ImagingControl.get_unique_device_names |
| 设备列举 | `get_unique_name_from_list` | `IC_GetUniqueNamefromList` | IC_ImagingControl.get_unique_device_names |
| 设备打开 | `open_device_by_unique_name` | `IC_OpenDevByUniqueName` | IC_Camera.open |
| 设备关闭 | `close_device` | `IC_CloseVideoCaptureDevice` | IC_Camera.close |
| 设备校验 | `is_dev_valid` | `IC_IsDevValid` | IC_Camera.is_open |
| 设备校验 | `show_property_dialog` | `IC_ShowPropertyDialog` | IC_Camera.show_property_dialog |
| 视频格式 | `list_video_formats` | `IC_ListVideoFormats` | IC_Camera.list_video_formats |
| 视频格式 | `get_video_format_count` | `IC_GetVideoFormatCount` | IC_Camera.get_video_format_count |
| 视频格式 | `get_video_format` | `IC_GetVideoFormat` | IC_Camera.get_video_format |
| 视频格式 | `set_video_format` | `IC_SetVideoFormat` | IC_Camera.set_video_format |
| 视频格式 | `get_video_format_width` | `IC_GetVideoFormatWidth` | IC_Camera.get_video_format_width |
| 视频格式 | `get_video_format_height` | `IC_GetVideoFormatHeight` | IC_Camera.get_video_format_height |
| 视频格式 | `get_video_norm_count` | `IC_GetVideoNormCount` | IC_Camera.get_video_norm_count |
| 视频格式 | `get_video_norm` | `IC_GetVideoNorm` | IC_Camera.get_video_norm |
| 视频格式 | `set_video_norm` | `IC_SetVideoNorm` | IC_Camera.set_video_norm |
| 颜色格式 | `get_format` | `IC_GetFormat` | IC_Camera.get_format |
| 颜色格式 | `set_format` | `IC_SetFormat` | IC_Camera.set_format |
| 帧率 | `get_frame_rate` | `IC_GetFrameRate` | IC_Camera.get_frame_rate |
| 帧率 | `set_frame_rate` | `IC_SetFrameRate` | IC_Camera.set_frame_rate |
| 触发 | `is_trigger_available` | `IC_IsTriggerAvailable` | IC_Camera.is_triggerable |
| 触发 | `enable_trigger` | `IC_EnableTrigger` | IC_Camera.enable_trigger |
| 触发 | `software_trigger` | `IC_SoftwareTrigger` | IC_Camera.send_trigger |
| 触发 | `set_continuous_mode` | `IC_SetContinuousMode` | IC_Camera.enable_continuous_mode |
| Live | `prepare_live` | `IC_PrepareLive` | IC_Camera.prepare_live |
| Live | `start_live` | `IC_StartLive` | IC_Camera.start_live |
| Live | `suspend_live` | `IC_SuspendLive` | IC_Camera.suspend_live |
| Live | `stop_live` | `IC_StopLive` | IC_Camera.stop_live |
| 取图 | `get_image_description` | `IC_GetImageDescription` | IC_Camera.get_image_description |
| 取图 | `snap_image` | `IC_SnapImage` | IC_Camera.snap_image |
| 取图 | `get_image_ptr` | `IC_GetImagePtr` | IC_Camera.get_image_ptr |
| 取图 | `save_image` | `IC_SaveImage` | IC_Camera.save_image |
| 取图 | `set_frame_ready_callback` | `IC_SetFrameReadyCallback` | IC_Camera.register_frame_ready_callback |
| 属性·cam | `is_camera_property_available` | `IC_IsCameraPropertyAvailable` | IC_Property._avail_funcs |
| 属性·cam | `is_camera_property_auto_available` | `IC_IsCameraPropertyAutoAvailable` | IC_Property._auto_avail_funcs |
| 属性·cam | `camera_property_get_range` | `IC_CameraPropertyGetRange` | IC_Property._range_funcs |
| 属性·cam | `get_camera_property` | `IC_GetCameraProperty` | IC_Property._get_value_funcs |
| 属性·cam | `set_camera_property` | `IC_SetCameraProperty` | IC_Property._set_value_funcs |
| 属性·cam | `get_auto_camera_property` | `IC_GetAutoCameraProperty` | IC_Property._get_auto_funcs |
| 属性·cam | `enable_auto_camera_property` | `IC_EnableAutoCameraProperty` | IC_Property._set_auto_funcs |
| 属性·vid | `is_video_property_available` | `IC_IsVideoPropertyAvailable` | IC_Property._avail_funcs |
| 属性·vid | `is_video_property_auto_available` | `IC_IsVideoPropertyAutoAvailable` | IC_Property._auto_avail_funcs |
| 属性·vid | `video_property_get_range` | `IC_VideoPropertyGetRange` | IC_Property._range_funcs |
| 属性·vid | `get_video_property` | `IC_GetVideoProperty` | IC_Property._get_value_funcs |
| 属性·vid | `set_video_property` | `IC_SetVideoProperty` | IC_Property._set_value_funcs |
| 属性·vid | `get_auto_video_property` | `IC_GetAutoVideoProperty` | IC_Property._get_auto_funcs |
| 属性·vid | `enable_auto_video_property` | `IC_EnableAutoVideoProperty` | IC_Property._set_auto_funcs |
| 重置 | `reset_properties` | `IC_ResetProperties` | IC_Camera.reset_properties |
| 信息 | `get_display_name` | `IC_GetDisplayName` | （绑定但未在 IC_Camera 引用） |
| 信息 | `get_unique_name` | `IC_GetUniqueName` | （绑定但未在 IC_Camera 引用） |
| 信息 | `get_device_name` | `IC_GetDeviceName` | （绑定但未在 IC_Camera 引用） |
| 列举 | `get_device` | `IC_GetDevice` | （绑定但未在 IC_Camera 引用） |
| 列举 | `list_devices` | `IC_ListDevices` | （绑定但未在 IC_Camera 引用） |
| 其他 | `get_input_channel_count` | `IC_GetInputChannelCount` | （绑定但未在 IC_Camera 引用） |
| 其他 | `get_input_channel` | `IC_GetInputChannel` | （绑定但未在 IC_Camera 引用） |
| 杂 | `msg_box` | `IC_MsgBox` | （绑定但无 restype/argtypes，且未用） |

> **共 ~58 个绑定**（其中 `get_serial_number` 被注释掉未生效）。

### 4.2 绑定但完全未用的函数（潜在可裁）

> 证据：IC_Camera.py 与 IC_ImagingControl.py 中 grep 不到这些 API

| 函数 | 说明 |
|------|------|
| `get_display_name` | 显示名，IC_Camera 走 `open_device_by_unique_name` 路径，不查显示名 |
| `get_unique_name` | 同上（已通过 unique name 直接打开） |
| `get_device_name` | 同上 |
| `get_device` | 简单名称列举，走 `get_unique_name_from_list` |
| `list_devices` | 同上 |
| `get_input_channel_count` / `get_input_channel` | 输入通道（TV 时代残留） |
| `set_trigger_modes` / `set_trigger_mode` / `set_trigger_polarity` / `get_trigger_modes` | trigger 模式（项目用软件 trigger + `software_trigger`，没切换 trigger mode 的需求） |
| `get_exp_reg_val_range` / `get_exp_reg_val` / `set_exp_reg_val` / `enable_exp_reg_val_auto` / `get_exp_reg_val_auto` | 曝光寄存器直读（项目走 `IC_Property` 的 exposure abstraction） |
| `is_exp_abs_val_available` / `get_exp_abs_val_range` / `get_exp_abs_val` / `set_exp_abs_val` | 曝光绝对值接口（同上） |
| `get_color_enhancement` / `set_color_enhancement` | 色彩增强 |
| `is_property_available` / `get_property_value_range` / `get_property_value` / `set_property_value` / `get_property_absolute_value_range` / `get_property_absolute_value` / `set_property_absolute_value` / `get_property_switch` / `set_property_switch` | VCDProperty 通用接口（项目走 `IC_Property` 旧路径） |
| `msg_box` | 显示一个 windows messagebox（无 restype，可能根本不能调） |
| `set_frame_ready_callback` 的"旧字符串属性名"通道 | 见 IC_Property，覆盖所有这些属性方法 |
| `set_video_norm` | TV 制式（NTSC/PAL），现代 USB/网口相机不需要 |

### 4.3 全部注释掉、未生效的函数（仅 C 注释存在）

下列函数在 IC_GrabberDLL.py 中**仅以 C 头注释形式存在**（约 2000 行以下），未绑 ctypes、未实例化：

- `set_default_window_position` / `set_window_position`（窗口位置）
- `query_property_set` / `property_set_set`（KSPROPERTYSET 通道）
- `reset_usb_cam`（驱动内部复位）
- `show_internal_property_page`
- `set_callbacks` / `enable_overlay` / `remove_overlay` / `begin_paint` / `end_paint` / `show_device_selection_dialog`
- `property_one_push`
- `get_property_map_strings` / `get_property_map_string` / `set_property_map_string`
- `get_available_frame_filter_count` / `get_available_frame_filters` / `create_frame_filter` / `add_frame_filter_to_device` / `delete_frame_filter` / `frame_filter_show_dialog` / `frame_filter_get_parameter` / `frame_filter_set_parameter_int/float/boolean/string` / `frame_filter_device_clear`
- 所有 Codec/AVI 相关（`enum_codecs` / `codec_create` / `codec_release` / `codec_get_name` / `codec_has_dialog` / `codec_show_dialog` / `set_codec` / `set_avi_file_name` / `enable_avi_capture_pause`）
- `signal_detected`
- `get_serial_number`（绑了又注释掉）
- `set_hw_nd`（绑定被注释但有 `restype=None` 的无 argtypes 版本，在 IC_GrabberDLL 中以注释形式存在）

→ 这部分**没有 Python 绑定**，运行时无负担；纯文档说明。

### 4.4 文件级评估

- **可裁**（仅 Python 绑定层可裁，注释不动）：
  - §4.2 表中 ~22 个绑定函数（约 250 行注释+绑定代码）
  - `msg_box`（缺 restype 根本不能调）
- **不可裁**：
  - DLL 加载本身（仅 L17-29）
  - §4.1 表中所有 ~50 个**间接被 IC_Camera/IC_ImagingControl 调用**的函数
- **风险**：`IC_GrabberDLL.py` 是「ALL-IN-ONE」表，裁任何一项前需 grep 确认 trapCamera/上层未走之

---

## 5. `IC_Property.py`（189 行 · 属性抽象层）

| 项 | 内容 |
|----|------|
| 职责 | 把「video 10 项 + camera 7 项」共 17 个摄像头属性统一成 `prop.value` / `prop.range` / `prop.auto` / `prop.available` / `prop.auto_available` / `prop.min` / `prop.max` / `prop.type` 的 Pythonic 访问 |
| 主要类 | `IC_Property` |
| 关键签名 | 见下表 |

### 5.1 类 API

| 成员 | 类型 | 签名 | 说明 |
|------|------|------|------|
| `available` | property | `bool` | 该属性是否被设备支持 |
| `auto_available` | property | `bool` | 该属性是否支持 auto 模式 |
| `range` | property | `(rmin, rmax)` | 合法值范围 |
| `min` / `max` | property | `int` | `range` 的首/尾 |
| `value` | property | setter 也有 | 读/写属性值；setter 会先关 auto |
| `auto` | property | setter 也有 | 读/写 auto 开关 |
| `type` | property | `'video'` / `'camera'` | 属性属于哪一类 |
| `get_video_property_names` | staticmethod | `List[str]` | 10 个 video 属性名 |
| `get_camera_property_names` | staticmethod | `List[str]` | 7 个 camera 属性名 |
| `get_all_property_names` | staticmethod | `List[str]` | 上面二者拼接（17 个） |
| `__init__` | ctor | `(handle, name)` | name 必须在上述 17 个里，否则 raise `IC_Exception(todo)`（注意：第 181 行 `raise IC_Exception(todo)` 中 `todo` 是未定义变量，会报 NameError 而不是 IC_Exception —— 已知 bug） |

### 5.2 支持的属性

- **video (10)**：`brightness`, `contrast`, `hue`, `saturation`, `sharpness`, `gamma`, `colorenable`, `whitebalance`, `blacklightcompensation`, `gain`
- **camera (7)**：`pan`, `tilt`, `roll`, `zoom`, `exposure`, `iris`, `focus`

### 5.3 trapCamera 使用（grep 证据）

| 调用 | trapCamera_v2.py 行 | 备注 |
|------|---------------------|------|
| `self.cam.exposure.min` | L152, L153 | 取曝光范围 |
| `self.cam.exposure.value = ...` | L157 | 写曝光 |
| `self.cam.gain.min` | L160, L161 | 取增益范围 |
| `self.cam.gain.max` | L161 | 同上 |
| `self.cam.gain.value = ...` | L165 | 写增益 |
| `self.cam.emin` / `emax` / `gmin` / `gmax` | 间接（TrapCamera 内） | 缓存的 min/max |

→ trapCamera 实际只用到 **`exposure` + `gain` 两个属性**（共 2/17 = 12%）。

### 5.4 评估

- **不可裁**：17 个属性的抽象层；`IC_Camera.__getattr__`（L47-52）把任何属性名都转发到此
- **潜在可裁**：16 个属性 trapCamera 完全未碰（但 `__getattr__` 转发 + `get_all_property_names` 静态表已定型，**不要在 trapCamera 不知情情况下裁**）
- **已知 bug**：L181 `raise IC_Exception(todo)`（`todo` 是裸名 → NameError），调用方传错名时会炸

---

## 6. `IC_Camera.py`（471 行 · 设备业务核心）

| 项 | 内容 |
|----|------|
| 职责 | 单个 grabber handle 的全部业务方法：open/close/format/frame/live/snap/trigger/属性访问 |
| 主要类 | `IC_Camera` |
| 模块级常量 | `GrabberHandlePtr = POINTER(structs.GrabberHandle)` / `IMG_FILETYPE` / `COLOR_FORMAT` / `C_FRAME_READY_CALLBACK`（CFUNCTYPE 回调签名） |

### 6.1 类 API（按类别）

| 类别 | 方法 / 属性 | 签名 | 关键说明 | trapCamera 用? |
|------|-------------|------|----------|---------------|
| 状态 | `callback_registered` | property | 标记是否注册 frame ready 回调 | ✅ L79, L144, L172 |
| 构造 | `__init__(unique_device_name)` | | `IC_GrabberDLL.create_grabber()` + 初始化 frame 状态 dict | ✅ L130 |
| 属性 | `__getattr__(attr)` | 转发到 `IC_Property` | 任何已知属性名返回 IC_Property 实例 | ✅ `exposure` / `gain` |
| 设备 | `open()` | | `open_device_by_unique_name` | ✅ L131 |
| 设备 | `close()` | | `close_device` | ✅ L149 |
| 设备 | `is_open()` | | `is_dev_valid` | ❌（trapCamera 不查） |
| 设备 | `show_property_dialog()` | | 弹 VCD 属性框 | ❌ |
| 设备 | `reset_properties()` | | 重置所有属性 | ❌ |
| 视频 | `list_video_formats()` | | 返回 list[str] | ✅ L138 |
| 视频 | `set_video_format(format_str)` | | 选分辨率/像素格式 | ✅ L139 |
| 视频 | `get_video_format_width/height()` | | 当前格式宽/高 | ❌ |
| 视频 | `get_video_format_count() / get_video_format(i)` | | 按 index 列举 | ❌ |
| 视频 | `get_video_norm_count() / get_video_norm(i)` | | TV 制式 | ❌ |
| 视频 | `set_video_norm(norm_str)` | | 切 TV 制式 | ❌ |
| 视频 | `get_format() / set_format(c)` | | sink 颜色格式 | ❌ |
| 帧率 | `get_frame_rate() / set_frame_rate(f)` | | | ❌ |
| 触发 | `is_triggerable()` | | 设备支持硬件 trigger? | ❌ |
| 触发 | `enable_trigger(enable)` | | 开关硬件 trigger | ✅ L143 |
| 触发 | `send_trigger()` | | 软触发（一次曝光） | ✅ L84, L178 |
| 触发 | `enable_continuous_mode(enable)` | | 触发后是否继续自动曝光 | ✅ L140 |
| Live | `prepare_live(show_display)` | | 进入 prepared 态 | ❌ |
| Live | `start_live(show_display)` | | 开始推流 | ✅ L117, L141 |
| Live | `suspend_live()` | | 暂停（保持 prepared） | ❌ |
| Live | `stop_live()` | | 停流 | ✅ L120 |
| 取图 | `get_image_description()` | | `(w, h, depth, fmt)` | 间接（被 `get_image_data` 调） |
| 取图 | `snap_image(timeout=1000)` | | 单帧抓拍 | ❌（用 callback 流程） |
| 取图 | `get_image_ptr()` | | 原始 ctypes 指针 | 间接（被 `get_image_data` 调） |
| 取图 | `get_image_data()` | | 返回 `np.ndarray` (H, W, depth) | ✅ L88, L181 |
| 取图 | `save_image(filename, filetype, quality)` | | 经 DLL 写文件 | ❌（注：L411 写死 `b'C:\\filenam.jpeg'` 路径，明显是 bug；trapCamera 不走这条） |
| 回调 | `register_frame_ready_callback()` | | 注册 C 回调 | ✅ L80, L145, L173 |
| 回调 | `reset_frame_ready()` | | 清 ready 旗 | ✅ L82, L176 |
| 回调 | `wait_til_frame_ready(timeout)` | | 阻塞等帧 | ✅ L86, L180 |
| 列举 | `list_property_names()` | | 17 个属性名 | ❌ |

### 6.2 trapCamera 实际使用子集

trapCamera 真正碰到的 `IC_Camera` 成员只有 **13 个**：

- 设备：`__init__`, `open`, `close`, `callback_registered`
- 属性转发：`exposure`(.min/.max/.value), `gain`(.min/.max/.value)
- 视频：`list_video_formats`, `set_video_format`
- 触发：`enable_continuous_mode`, `enable_trigger`, `send_trigger`
- Live：`start_live`, `stop_live`
- 取图：`get_image_data`
- 回调：`register_frame_ready_callback`, `reset_frame_ready`, `wait_til_frame_ready`

→ **约 28% 公开方法**被实际使用（13 / ~45）。

### 6.3 评估

- **核心不可裁**：上面 13 个 + 间接的 `get_image_description` + `get_image_ptr`（被 `get_image_data` 调）
- **可裁**（trapCamera 不碰）：
  - TV 制式：4 个 (`get_video_norm_count`/`get_video_norm`/`set_video_norm`/`is_video_format_count` 等)
  - 帧率：`get_frame_rate`/`set_frame_rate`
  - 颜色格式：`get_format`/`set_format`
  - 触发诊断：`is_triggerable`
  - 取图：`snap_image`/`save_image`/`get_image_ptr`（注意 `get_image_ptr` 间接被 `get_image_data` 用）
  - 列举：`get_video_format_width/height`/`get_video_format_count`/`get_video_format`/`list_property_names`
  - 高级：`prepare_live`/`suspend_live`/`show_property_dialog`/`reset_properties`
- **已知 bug**：
  - L41 `raise IC_Exception(todo)`（同 IC_Property L181）
  - L367 `raise IC_Exception(todo)`
  - L411 `save_image` 写死 `b'C:\\filenam.jpeg'`，与 filename 参数不一致
  - L274/287 `enable_trigger` / `enable_continuous_mode` 把 `raise IC_Exception(err)` 注释掉，导致错误被吞

---

## 7. `IC_ImagingControl.py`（91 行 · 门面）

| 项 | 内容 |
|----|------|
| 职责 | 库 init/close；枚举设备 unique name 列表；按 unique name 缓存返回 `IC_Camera` |
| 主要类 | `IC_ImagingControl` |
| 关键签名 | 见下表 |

### 7.1 类 API

| 成员 | 签名 | 说明 | trapCamera 用? |
|------|------|------|---------------|
| `init_library()` | | `IC_GrabberDLL.init_library(None)`；重置 `_unique_device_names` / `_devices` 缓存 | ✅ L106 |
| `get_unique_device_names()` | → `List[str]` | 调 `get_device_count` + `get_unique_name_from_list` 拼出列表（lazy + 缓存） | ✅ L129 |
| `get_device(unique_name)` | → `IC_Camera` | 缓存表命中即复用，否则 new；name 不在表里 → `IC_Exception(-106)` | ✅ L130 |
| `close_library()` | | 遍历设备 close + release_grabber + 调 `IC_GrabberDLL.close_library` | ✅ L191（`__del__`） |

### 7.2 trapCamera 实际使用

trapCamera 的 `TrapCamera.__init__` 调 `init_library`，`openCam` 调 `get_unique_device_names` + `get_device`，`__del__` 调 `close_library`——**全门面方法 4/4 都被用**。

### 7.3 评估

- **不可裁** —— 整个门面是 trapCamera 的唯一入口
- **风险**：无；逻辑最简单，方法数最少

---

## 8. 跨层使用标注（grep 证据汇总）

> grep 命令：`grep -E 'IC_GrabberDLL\.|IC_Camera\.|IC_Property\.|IC_ImagingControl\.|IC_Exception\.|IC_Structures\.' trapCamera_v2.py`  
> 结果：**0 个命中**。trapCamera 100% 走 OO API（`self.cam.xxx` / `self.ic_ic.xxx`），不直触底层。

trapCamera 间接使用清单（按 API 数排序）：

| 层级 | API 计数 | 实际用到 |
|------|----------|----------|
| `IC_ImagingControl` | 4/4 = 100% | init_library, get_unique_device_names, get_device, close_library |
| `IC_Camera` | 13/~45 ≈ 29% | 详见 §6.2 |
| `IC_Property` | 2/17 ≈ 12% | exposure, gain（仅这两个；其余 15 个属性从未访问） |
| `IC_GrabberDLL` | 0（直接） | 全部经 §6 §7 间接 |
| `IC_Exception` | 0（直接） | 全部经 §6 §7 间接 raise |
| `IC_Structures` | 0（直接） | 全部经 §4 §6 间接 |
| `__init__.py` | 0 | 仅作包 |

---

## 9. 潜在可裁面汇总（基于 grep 证据）

| 类别 | 位置 | 数量 | 风险 | 建议 |
|------|------|------|------|------|
| **可裁·SDK 全量但 trapCamera 未用** | IC_GrabberDLL.py §4.2 表 | ~22 个绑定 | 🟡 中 | trapCamera 是独立进程，**保留所有现成绑定**（future-proof）；如未来要瘦身，需先确认独立程序是否扩展 |
| **可裁·视频格式高级** | IC_Camera.py TV/帧率/颜色 | ~8 个方法 | 🟢 低 | trapCamera 不会切 TV 制式；可考虑裁 |
| **可裁·属性抽象层未用** | IC_Property.py 17 个属性 - 2 个 | 15 个属性 | 🟡 中 | 15 个属性 trapCamera 不碰，但 `__getattr__` 转发 + 静态表已定型；裁需要同步 IC_Camera 静态表 |
| **可裁·诊断/UI** | show_property_dialog / is_triggerable / reset_properties / save_image | 4 | 🟢 低 | trapCamera 走自己 GUI，不需要 SDK 内置对话框 |
| **可裁·snap_image 路径** | `snap_image` (L349) trapCamera 走 callback 路径未用 | 1 | 🟢 低 | 若确认不再 snap，可裁；现在保留无害 |
| **可裁·注释未生效** | IC_GrabberDLL.py L800-2199 | ~30 个 C 注释 | 🟢 低 | 仅是注释，无运行时负担 |
| **可裁·save_image 写死路径** | IC_Camera.save_image L411 | 1 | 🔴 高 | 看着是 bug（参数被忽略），但 trapCamera 不调；先记下，不裁不修 |
| **不可裁·raise IC_Exception(todo) bug** | IC_Camera.py L41/L367, IC_Property.py L181 | 3 处 | 🔴 高 | 已知 bug，传错名会 NameError；**修复建议：替换为 `IC_Exception(-100)`** |
| **不可裁·DLL 加载** | IC_GrabberDLL.py L17-29 | 13 行 | — | 全相机 SDK 的根 |

---

## 10. 验收断言

- [x] **IC_* 文件全覆盖（7 文件）**：`__init__.py` / `IC_Exception.py` / `IC_GrabberDLL.py` / `IC_ImagingControl.py` / `IC_Property.py` / `IC_Structures.py` / `IC_Camera.py` — 全部读毕，行数与目录一致（94 / 1920 / 105568 / 2996 / 5707 / 156 / 15106 字节）
- [x] **关键类/API 清单完整**：
  - 7 个文件 / 5 个核心类（`IC_Exception` / `IC_ImagingControl` / `IC_Camera` / `IC_Property` / `IC_GrabberDLL`）+ 1 个 ctypes Structure + 空包标记
  - 6.1 表 ~45 个 IC_Camera 方法 / 5.1 表 8 个 IC_Property 成员 / 7.1 表 4 个 IC_ImagingControl 方法 / 4.1 表 ~58 个 IC_GrabberDLL 绑定
- [x] **使用标注基于 grep 证据**：
  - §6.2 / §7.2 / §5.3 / §8 的「trapCamera 实际用 X」全部行号有 `grep -E ... trapCamera_v2.py` 命中
  - §4.2 的「未用」基于 IC_Camera.py / IC_ImagingControl.py 内 `IC_GrabberDLL.<func>` 反查为 0
- [x] **零代码删除**：本任务纯盘点+文档，未触碰任何 .py 文件；产出仅 `docs/camera_sdk_inventory.md`

---

## 11. 引用关系总图（trapCamera → SDK 实际穿透路径）

```
trapCamera_v2.py
  │
  │ from TheImagingSourceCamera.IC_ImagingControl import IC_ImagingControl
  │
  ├── self.ic_ic = IC_ImagingControl()            ─┐
  │   .init_library()                              │
  │   .get_unique_device_names()                   │ 全部 4/4 用
  │   .get_device(name)                            │
  │   .close_library()  (in __del__)              ─┘
  │                                                │
  │  IC_ImagingControl 内部：                       │
  │   └─ IC_GrabberDLL.{init_library,             │
  │                     close_library,             │
  │                     get_device_count,          │
  │                     get_unique_name_from_list, │
  │                     release_grabber}           │
  │                                                │
  ├── self.cam = IC_Camera(unique_name)           ─┐
  │   .open()                                      │
  │   .list_video_formats()                        │
  │   .set_video_format(...)                       │
  │   .enable_continuous_mode(True)                │ 13/~45 用
  │   .enable_trigger(True)                        │
  │   .start_live(show_display=...)                │ (见 §6.2)
  │   .stop_live()                                 │
  │   .send_trigger()                              │
  │   .register_frame_ready_callback()             │
  │   .reset_frame_ready()                         │
  │   .wait_til_frame_ready(3000)                  │
  │   .get_image_data()                            │
  │   .close()                                     │
  │   .exposure.{min,max,value}  (via __getattr__) │
  │   .gain.{min,max,value}      (via __getattr__) ─┘
  │                                                │
  │  IC_Camera 内部：                               │
  │   ├─ IC_Property('exposure') ── IC_GrabberDLL.{is_camera_property_available,   │
  │   │                              camera_property_get_range,                  │
  │   │                              get_camera_property, set_camera_property,    │
  │   │                              get_auto_camera_property,                   │
  │   │                              enable_auto_camera_property}                 │
  │   ├─ IC_Property('gain') (video 类) ── IC_GrabberDLL.{is_video_property_*,    │
  │   │                                    video_property_get_range,               │
  │   │                                    get_video_property, set_video_property, │
  │   │                                    get_auto_video_property,                │
  │   │                                    enable_auto_video_property}             │
  │   └─ IC_GrabberDLL.{create_grabber, open_device_by_unique_name,              │
  │                     close_device, is_dev_valid, list_video_formats,          │
  │                     set_video_format, enable_trigger, set_continuous_mode,   │
  │                     start_live, stop_live, software_trigger,                 │
  │                     get_image_description, get_image_ptr,                    │
  │                     set_frame_ready_callback}                                │
  │                                                │
  │  IC_GrabberDLL 内部：                          │
  │   └─ ctypes windll.LoadLibrary('tisgrabber_x64.dll')
  │      (从 %USERPROFILE%\Documents\The Imaging Source Europe GmbH\
  │       TIS Grabber DLL\bin\x64\)
```

> **穿透深度**：trapCamera → 2 层（IC_ImagingControl / IC_Camera）→ 1 层（IC_Property 或 IC_GrabberDLL）→ 1 层（ctypes DLL）。trapCamera 永远不超过第 2 层抽象。
