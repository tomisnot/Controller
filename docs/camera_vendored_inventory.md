# 相机 vendored 驱动盘点：TheImagingSourceCamera TIS Grabber DLL

**任务**：t96 · 纯盘点+文档，不删任何东西  
**产出**：`docs/camera_vendored_inventory.md`

---

## 一、目录结构与文件清单

```
TheImagingSourceCamera/
└── The Imaging Source Europe GmbH/
    └── TIS Grabber DLL/
        ├── removeIC.ico                     11.2 KB   🗑 安装器残留
        ├── unins000.dat                     5.6 KB    🗑 安装器残留
        ├── unins000.exe                   710.2 KB    🗑 安装器残留（卸载程序）
        ├── Ansi/
        │   └── AnsiC.c                      43.2 KB   🟡 示例代码（32位ANSI C，非必需）
        ├── bin/
        │   ├── win32/   ── 32位运行时
        │   │   ├── tisgrabber.dll         202.0 KB    ✅ 运行时必需（win32）
        │   │   ├── tisgrabber.lib          35.2 KB    🟡 导入库（编译时用，运行时不需要）
        │   │   ├── TIS_DShowLib10.dll    1236.0 KB   ✅ 运行时必需（win32 DirectShow）
        │   │   └── TIS_UDSHL10.dll       1221.5 KB   ✅ 运行时必需（win32）
        │   └── x64/      ── 64位运行时（实际使用）
        │       ├── tisgrabber_x64.dll     245.5 KB    ✅✅ 运行时必需（加载路径见§二）
        │       ├── tisgrabber_x64.lib      33.6 KB    🟡 导入库（编译时用，运行时不需要）
        │       ├── TIS_DShowLib10_x64.dll 1383.5 KB   ✅ 运行时必需（x64 DirectShow）
        │       └── TIS_UDSHL10_x64.dll   1313.5 KB   ✅ 运行时必需（x64）
        ├── doc/
        │   └── index.chm                  208.7 KB   🟡 文档（chm 帮助文件，可清理）
        └── include/    ── C 头文件
            ├── borlandgrabber.def            0.0 KB   🟡 编译定义文件（可清理）
            ├── tisgrabber.h                87.1 KB   🟡 头文件（开发用，运行时不需要）
            └── TISGrabberGlobalDefs.h       1.2 KB   🟡 头文件（开发用，运行时不需要）
```

**总大小**：约 **6.7 MB**（6690 KB）

---

## 二、运行时加载路径（grep 证据）

**加载文件**：`TheImagingSourceCamera/IC_GrabberDLL.py`  
**加载路径**（L17-21）：
```python
dll_path = os.path.join(os.path.expanduser('~'),
    'Documents\\The Imaging Source Europe GmbH\\TIS Grabber DLL\\bin\\x64\\tisgrabber_x64.dll')
```
→ 实际加载：`%USERPROFILE%\Documents\The Imaging Source Europe GmbH\TIS Grabber DLL\bin\x64\tisgrabber_x64.dll`

**调用链**：
- `IC_GrabberDLL._ic_grabber_dll = windll.LoadLibrary(dll_name)` — L28
- `IC_ImagingControl` → `IC_Camera` → `IC_GrabberDLL` → `tisgrabber_x64.dll`
- 被 `trapCamera_v2.py` 引入（`from TheImagingSourceCamera.IC_ImagingControl import IC_ImagingControl`）

**实际运行时依赖**（仅 x64 bin）：
| 文件 | 大小 | 用途 |
|------|------|------|
| `tisgrabber_x64.dll` | 245.5 KB | 主 DLL，ctypes 加载 |
| `TIS_DShowLib10_x64.dll` | 1383.5 KB | DirectShow 媒体框架依赖 |
| `TIS_UDSHL10_x64.dll` | 1313.5 KB | 通用 UDSHL 支持库 |

---

## 三、分类汇总

| 分类 | 文件 | 保留理由 / 清理理由 | 大小合计 |
|------|------|---------------------|----------|
| **运行时必需（x64）** | `bin/x64/*.dll` × 3 | `IC_GrabberDLL` 加载路径，ctypes windll | 2942.5 KB |
| **可清理·安装器残留** | `removeIC.ico`, `unins000.dat`, `unins000.exe` | 卸载程序及图标，安装完毕后无功能价值 | 727 KB |
| **可清理·示例代码** | `Ansi/AnsiC.c` | 32位 ANSI C 示例代码，与64位 Python 运行时无关 | 43.2 KB |
| **可清理·文档** | `doc/index.chm` | 帮助文件，非运行时必需 | 208.7 KB |
| **可清理·编译文件** | `bin/*/tisgrabber*.lib`, `include/*.def/*.h` | 导入库 + C 头文件，编译/开发用，运行时不需要 | 157.1 KB |
| **可保留·win32 DLL** | `bin/win32/*.dll` | 如未来需要 32 位 Python（当前用 64 位）；非关键 | 2694.7 KB |

---

## 四、清理候选汇总

### 🔴 绝对安全（安装器残留，零功能价值）
- `removeIC.ico`（11.2 KB）
- `unins000.dat`（5.6 KB）
- `unins000.exe`（710.2 KB）  
  → 合计 **727 KB**，理由：Windows 安装器标准卸载文件集，安装完成后无用

### 🟡 低风险（开发/文档文件，运行时不需要）
- `Ansi/AnsiC.c`（43.2 KB）— 32位 C 示例，无 Python 依赖
- `doc/index.chm`（208.7 KB）— chm 帮助文件
- `include/tisgrabber.h`（87.1 KB）— C 头文件
- `include/TISGrabberGlobalDefs.h`（1.2 KB）— C 头文件
- `include/borlandgrabber.def`（0 KB）— 编译定义文件
- `bin/win32/*.lib`（35.2 KB）— 32位导入库
- `bin/x64/*.lib`（33.6 KB）— 64位导入库
  → 合计 **409 KB**

### 🟠 需确认（win32 DLL）
- `bin/win32/*.dll`（2694.7 KB）— 如未来无需 32 位可删
  → 理由：当前 Python 310 是 64 位，不需要 win32 DLL

---

## 五、大小统计

| 分类 | 合计 |
|------|------|
| 运行时必需（x64 DLL） | **2942.5 KB** |
| 安装器残留（可删） | 727.0 KB |
| 开发/文档文件（可删） | 409.0 KB |
| win32 DLL（需确认） | 2694.7 KB |
| **总计** | **6773.2 KB ≈ 6.62 MB** |
| **可安全清理**（安装器+开发文档） | **1136 KB ≈ 1.11 MB** |

---

## 六、验收断言

- [x] 目录全覆盖：vendored 目录 16 个文件全部列入
- [x] 加载路径 grep 证据：`IC_GrabberDLL.py` L17-21 明确指向 `%USERPROFILE%\Documents\...\bin\x64\tisgrabber_x64.dll`
- [x] 清理候选有理由：三类分别标注（安装器残留/开发文档/32位兼容）
- [x] 零代码删除：本任务纯盘点，未触碰任何文件
