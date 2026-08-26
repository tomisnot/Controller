# Detector 深清·相机 SDK 子目录（AndorCamera / AndorCameraZyla）

> 任务：t37（dcl1）｜作者：chenlab-flash-v2（det2 作者）｜性质：**只读排查，未改 Detector 任何文件**
> 目标目录：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\AndorCamera` + `AndorCameraZyla`
> git 基线：`69a78da`（原始存档）→ `0b687b7`（首轮清理：删废弃+归档 legacy/）→ `6fe9275`（移出文档副本）；工作树干净，本稿命令可安全执行（git 可回滚）
> 排查方法：目录文件清单 + 全仓库 grep import/引用 + git ls-files 跟踪确认；**删除/归档前均已 grep 引用确认**

---

## 0. 结论速览（TL;DR）

| 目录 | 判定 | 动作 | 理由 |
|---|---|---|---|
| `AndorCamera/` | 2 保留 + 1 固件 + 2 删 + 6 归档 | 详见 §1 | 当前主程序只 import `Andor_iXon_Ultra_Cheng`；Pipe 占位 0 字节无引用；TIS v10 DLL 与根 v11 重复；test_framegrabber* 孤立测试；SDK_Handbuch.pdf 文档归位 |
| `AndorCameraZyla/` | **整体孤立（无任何 import 引用）** | **整体归档 legacy/AndorCameraZyla_old/**（77MB） | grep 全仓库 `*.py` 对 `AndorCameraZyla/testZyla/AndorZyla` 外部引用 **0 命中**；是独立备选 sCMOS 相机 SDK，归档可回滚 |
| 关联（root） | PyCam3_100-105 共 12 个 iDus 用户仍在根目录 | 可选：归档 legacy/PyCam3_old/ | t29 首轮只归档了 78-97；100-105 是 iDus 最后用户，归档后 `Andor_iDus_XP4.py` 才可归档 |

**一句话**：AndorCamera 干净化（删 2 + 归档 6），AndorCameraZyla 整体归档（77MB），保留 2 个包装器 + 1 个活固件；**Andor_iDus_XP4.py 建议保留**（37KB，仍被 24 个 legacy + 12 个 root 旧版 PyCam3 引用）。

---

## 1. AndorCamera/ 逐文件排查

### 1.1 文件清单与分级

| 文件 | 大小 | 用途判定 | 引用证据 | 分级 |
|---|---|---|---|---|
| `Andor_iXon_Ultra_Cheng.py` | 37.6KB | **当前相机包装器**（iXon Ultra EMCCD，加载 `D:\Program Files\Andor SDK\atmcd64d.dll`，L65） | `PyCam3_112_KJ_Le.py` L24 `from AndorCamera import Andor_iXon_Ultra_Cheng` + L2221 实例化；PyCam3_105_Cheng/105_Cheng_Tab/106-111 同用 | ✅ **保留** |
| `Andor_iDus_XP4.py` | 37.3KB | **旧相机包装器**（iDus XP4，加载 `C:\Program Files\Andor Driver Pack 2\atmcd64d.dll`，L63） | 仅被 PyCam3_78-104 + 105_BG/105_qm_beta（**含 legacy/PyCam3_old/ 24 个**）引用；当前版 112 不用 | 🟡 **建议保留**（37KB 小；归档需先清 36 个旧版 PyCam3）；若用户确认旧版 PyCam3 全弃 → 可随旧版一起归档 |
| `grad_MOT_control/grad_MOT_control.ino` | 596B | **MOT 梯度 Arduino 固件（活的）**：`case 118`（='v'）→ `analogWrite(9, command)` | PyCam3 `sendInfoArduino_MOT`（L1748）发 `'v'+value` 到 MOT_PORT=COM9（L793）；ino 是它的对端固件 | ✅ **保留**（固件无 .py 引用是正常的，走串口协议） |
| `Pipe_inOut` | 0B | 空占位（命名管道残留） | grep 无引用 | ❌ **删** |
| `Pipe_inOutFifo` | 0B | 同上 | grep 无引用 | ❌ **删** |
| `SDK_Handbuch.pdf` | 2.7MB | Andor SDK 手册（文档非代码） | — | 🟡 **归档** `Documentation/` |
| `test_framegrabber.c` | 4.3KB | Andor 帧抓取独立测试（C） | grep 无被引用 | 🟡 **归档** `legacy/AndorCamera_old/` |
| `test_framegrabber_py.py` | 10.4KB | 帧抓取独立测试（Py） | 同上 | 🟡 **归档** |
| `test_framegrabber_py_v2.py` | 4.0KB | 同上 v2 | 同上 | 🟡 **归档** |
| `TIS_DShowLib10_x64.dll` | 1.4MB | **TIS（The Imaging Source）DLL，误置于 AndorCamera**；根目录已有 `TIS_UDSHL11_x64.dll`（v11 更新）；IC_GrabberDLL 实际加载 `tisgrabber_x64.dll`（L21/L28） | Andor 两包装器只加载 atmcd64d.dll，不加载 TIS DLL | 🟡 **归档**（v10 旧版重复件） |
| `TIS_UDSHL10_x64.dll` | 1.3MB | 同上（v10 vs 根 v11） | 同上 | 🟡 **归档** |
| `__init__.py` | 94B | 包标记（空壳） | `from AndorCamera import ...` 需要 | ✅ **保留** |
| `__pycache__/` | — | 已 gitignore（.gitignore L1 `__pycache__/`） | — | 无需处理 |

### 1.2 import 关系图（PyCam3 ↔ AndorCamera）

```
PyCam3_78..99（legacy/PyCam3_old/，已归档）──► Andor_iDus_XP4  ──► C:\...\Andor Driver Pack 2\atmcd64d.dll（旧路径）
PyCam3_100..104 + 105_BG + 105_qm_beta（root，iDus 用户）──► Andor_iDus_XP4   ← 关联清理目标（§4）
PyCam3_105_Cheng..112_KJ_Le（root，含当前版）──► Andor_iXon_Ultra_Cheng ──► D:\Program Files\Andor SDK\atmcd64d.dll（当前路径）
```

---

## 2. AndorCameraZyla/ 排查（整体孤立）

### 2.1 文件构成（33 个 git 跟踪文件，合计 ≈77MB）

| 类别 | 文件 | 说明 |
|---|---|---|
| Python 包装（4） | `AndorZyla.py`（9.5KB，`AndorBase` 类）、`SDK3.py`（9.4KB，ctypes 绑定）、`SDK3Cam.py`（4.9KB，相机属性封装）、`__init__.py`（767B，GPL 头，David Baddeley 2012） | 自包含：AndorZyla → SDK3Cam → SDK3（相对 import，L39-41） |
| 测试（1） | `testZyla.py`（1.3KB，`import AndorZyla` L28） | 自测脚本 |
| SDK DLL（27） | `atmcd64d.dll`/`atmcd64d_legacy.dll`/`atmcd64d_sdk3.dll`/`atcore.dll`/`andrbldr*.dll`/`atmath.dll`（13MB）/`shmcntrl.dll`（8.3MB）/`simple.dll`（4.3MB）/`ismicrox.dll`（4.8MB）/`fits.dll`（4MB）等 | Andor SDK3（Zyla sCMOS）运行时依赖 |
| 依赖（1） | `requirements.txt`（`six\nnumpy`） | — |

### 2.2 引用证据（决定整体归档的关键）

- grep 全仓库 `*.py`：`AndorCameraZyla` / `testZyla` / `AndorZyla` **外部引用 0 命中**（仅目录内自引用：testZyla→AndorZyla→SDK3Cam→SDK3）。
- 当前主程序 PyCam3_112 只用 `AndorCamera.Andor_iXon_Ultra_Cheng`（L24）——**不 import Zyla**。
- Zyla（sCMOS）与 iXon Ultra（EMCCD）是**不同相机型号**的 SDK——属于"备选相机支持"，非版本重复。

### 2.3 判定

- 🟡 **整体归档 `legacy/AndorCameraZyla_old/`**（git mv，可回滚）：释放 ~77MB；若实验室未来启用 Zyla 相机，`git mv` 回来即可。
- ⚠️ **决策依赖用户**：如果实验室**当前或近期**有 Zyla sCMOS 相机在用，则保留（目录自包含、不影响主流程，只是占空间）。归档前请确认。

---

## 3. 可执行命令（队长用 danger-full-access 在 Detector 目录执行）

```powershell
# 前置：确认在 Detector git 仓库根
$D = "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector"
git -C $D status --short   # 应干净（基线 6fe9275）

# ── ① 必删：0 字节占位（无引用，git rm 直接删） ──
git -C $D rm AndorCamera/Pipe_inOut AndorCamera/Pipe_inOutFifo

# ── ② 归档：AndorCamera 内文档/测试/重复 DLL（先建目录再 git mv） ──
New-Item -ItemType Directory -Force "$D\Documentation" | Out-Null
New-Item -ItemType Directory -Force "$D\legacy\AndorCamera_old" | Out-Null
git -C $D mv AndorCamera/SDK_Handbuch.pdf        Documentation/Andor_SDK_Handbuch.pdf
git -C $D mv AndorCamera/test_framegrabber.c     legacy/AndorCamera_old/
git -C $D mv AndorCamera/test_framegrabber_py.py legacy/AndorCamera_old/
git -C $D mv AndorCamera/test_framegrabber_py_v2.py legacy/AndorCamera_old/
git -C $D mv AndorCamera/TIS_DShowLib10_x64.dll  legacy/AndorCamera_old/
git -C $D mv AndorCamera/TIS_UDSHL10_x64.dll     legacy/AndorCamera_old/

# ── ③ 整体归档 AndorCameraZyla（77MB；若用户确认 Zyla 相机仍可能使用则跳过） ──
git -C $D mv AndorCameraZyla legacy/AndorCameraZyla_old

# ── ④ 关联清理（可选，需用户确认"旧版 PyCam3 不再运行"后执行）：
#   归档 root 的 iDus 用户 12 个 + Andor_iDus_XP4.py（届时 iDus 零引用）
# New-Item -ItemType Directory -Force "$D\legacy\PyCam3_old" | Out-Null
# git -C $D mv PyCam3_100.py PyCam3_101.py PyCam3_101_test_MOT_optimization_GB.py `
#        PyCam3_102.py PyCam3_102_chew.py PyCam3_102_debug.py PyCam3_102_debuging.py `
#        PyCam3_103.py PyCam3_104_BG.py PyCam3_104_qm.py PyCam3_105_BG.py PyCam3_105_qm_beta.py `
#        legacy/PyCam3_old/
# git -C $D mv AndorCamera/Andor_iDus_XP4.py legacy/AndorCamera_old/

# ── ⑤ 提交 ──
git -C $D add -A
git -C $D commit -m "清理：AndorCamera 删占位/归档测试与重复TIS DLL；AndorCameraZyla 整体归档 legacy（77MB，无引用）；保留 iXon/iDus 包装器与 MOT 固件"
```

**预期保留（不动）**：`AndorCamera/Andor_iXon_Ultra_Cheng.py`、`AndorCamera/Andor_iDus_XP4.py`（推荐）、`AndorCamera/__init__.py`、`AndorCamera/grad_MOT_control/grad_MOT_control.ino`（活固件）。

---

## 4. 风险与回滚

| 风险 | 缓解 |
|---|---|
| AndorCameraZyla 归档后若需 Zyla 相机 | `git -C $D mv legacy/AndorCameraZyla_old AndorCameraZyla` 一键回滚（git 历史完整） |
| Andor_iDus_XP4 若被归档而 legacy PyCam3 仍引用 | **本稿建议保留 iDus**；④ 步前置条件 = 用户确认旧版 PyCam3 全弃；归档后 legacy 版若运行会 import 失败（但 legacy 本就不应运行） |
| grad_MOT_control.ino 被误删 | 本稿明确**保留**（活固件，PyCam3 'v' 协议对端）；若未来清理 Arduino 固件需单独确认 |
| TIS v10 DLL 归档后 tisgrabber 依赖解析 | IC_GrabberDLL 加载名 = `tisgrabber_x64.dll`（L21/L28），v10 UDSHL 非加载名；根目录保留 v11（`TIS_UDSHL11_x64.dll`）；若运行时仍缺依赖可回滚 |
| 清理命令在沙箱外执行 | 队长以 danger-full-access 执行；git 可回滚（commit 前可 `git reset --hard HEAD`） |

---

## 5. 关联发现（给后续清理轮的输入）

1. **root 仍有 12 个 iDus 用户 PyCam3**（100-105，§1.2 图）——t29 首轮只归档 78-97；建议下一轮归档（§3 步 ④），届时 Andor_iDus_XP4.py 可一并归档。
2. **TIS 目录存在双份**：`TheImagingSourceCamera/`（Python 2 原版）与 `TheImagingSourceCamera_273/`（Python 3 移植，trapCamera_v14 用）——属 trapCamera 清理轮（非本任务范围，det5 已标注）。
3. **`AndorCameraZyla/atmcd64d*.dll` 与 AndorCamera 包装器加载的 atmcd64d.dll 同名不同源**——归档 Zyla 后无冲突；保留时也不冲突（路径不同）。

---

## 6. 引用索引

| 事实 | 证据 |
|---|---|
| 当前主程序 import iXon 包装器 | `Detector/PyCam3_112_KJ_Le.py` L24, L2221 |
| iDus 包装器加载旧驱动路径 | `AndorCamera/Andor_iDus_XP4.py` L63 |
| iXon 包装器加载当前 SDK 路径 | `AndorCamera/Andor_iXon_Ultra_Cheng.py` L65 |
| iDus 用户（root 12 + legacy 24） | grep `from AndorCamera import Andor_iDus_XP4`（本稿 §1.2 图） |
| Zyla 自包含（无外部引用） | grep `AndorCameraZyla|testZyla|AndorZyla` 全仓库 `*.py` 0 命中（仅目录内自引用） |
| MOT 固件协议对端 | `PyCam3_112_KJ_Le.py` L1716-1750（sendInfoArduino_MOT 'v'+value）+ `grad_MOT_control.ino` case 118 |
| TIS 加载名 | `TheImagingSourceCamera*/IC_GrabberDLL.py` L21/L28（`tisgrabber_x64.dll`） |
| git 基线 | `git -C Detector log --oneline -5`：69a78da → 0b687b7 → 6fe9275 |
| 跟踪状态 | `git ls-files AndorCamera/`（12 文件）/ `AndorCameraZyla/`（33 文件） |
| 首轮清理范围 | `docs/detector_cleanup_commands.md`（t29） |

*本稿为只读排查，未修改 Detector 任何文件；命令由队长执行。*
