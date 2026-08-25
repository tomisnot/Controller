# R6 GUI 架构重构评估报告

> **评估人**: aly-qwen37max  
> **日期**: 2025-08-25  
> **范围**: `gui/` 目录全部 17 个 Python 模块（~6,700 行）  
> **目的**: 为队长提供完整的 GUI 架构现状、问题分级、重构策略与建议

---

## 1. 架构现状总览

### 1.1 文件清单与规模

| 目录 | 文件 | 行数 | 职责 |
|------|------|------|------|
| `gui/windows/` | 7 | 3,732 | 顶层窗口（仪器配置、循环、标定、延迟发生器、PulseStreamer） |
| `gui/dao/` | 6 | 1,950 | DO/AO 控制面板（数字/模拟输出时序表） |
| `gui/dao/legacy/` | 2 | 569 | 旧版 DAO/DOPanel 归档 |
| `gui/common/` | 2 | 258 | 迭代计数、实验名对话框 |
| **合计** | **17** | **~6,709** | — |

### 1.2 技术栈

- **UI 框架**: PyQt5（唯一）
- **导入机制**: `path_setup.py` 把 `gui/windows`、`gui/dao`、`gui/common` 等子目录全部加入 `sys.path`，所有模块用**裸名 import**（如 `import DAOControl_1`）
- **无 `__init__.py`**: gui/ 子目录没有包标记，完全依赖 sys.path 操纵
- **无抽象基类**: 所有窗口类直接继承 `QtWidgets.QWidget`，靠约定 `(parent, tab)` 构造签名

### 1.3 依赖关系图

```
ControlExp_v20.py (3093行, 主窗口 ExpControl)
├── 活跃导入（4个）:
│   ├── DAOControl_1 → DOPanel_1 + AOPanel_1
│   ├── WindowDelayGenerator_v2_Cheng
│   ├── CountIterations_Cheng
│   └── DialogExpName_Cheng
│
├── 注释掉的导入（5个，但 initTab_* 仍引用！）:
│   ├── WindowAddLoops11_Le_withelectrode → AddLoopsWindow
│   ├── WindowAddInstruments8_kj1_withelectrode → AddInstrumentsWindow
│   ├── WindowCalibrations_v2_Cheng → CalibrationWindow
│   ├── WindowAWG_with_Siglent_Cheng → AWG_window (在 devices/awg/)
│   └── WindowSchlag_Cheng → Schlag_window
│
└── 内部依赖:
    ├── WindowSchlag_Cheng → Analog_pulese_Cheng + Digital_pulese_v3_Cheng (非gui/)
    └── WindowCalibrations_v2_Cheng → generalFunc (lib/)
```

---

## 2. 问题分级

### 🔴 P1 — Critical（必须立即修）

| ID | 问题 | 位置 | 影响 |
|----|------|------|------|
| P1.1 | **注释掉的 import + 活跃使用 = NameError 崩溃** | `ControlExp_v20.py:64-69,92` 注释掉，但 L1154/1165/1181/1261 仍调用 | 如果 `initTab_Instruments`/`initTab_Calibrations`/`initTab_Loops`/`initTab_Schlag` 被触发，运行时崩溃 |
| P1.2 | **硬编码 IP** | `WindowSchlag_Cheng.py:35` — `192.168.1.5` | 换网络环境即崩溃，无 fallback |
| P1.3 | **WindowSchlag 跨域依赖** | 导入 `Analog_pulese_Cheng`、`Digital_pulese_v3_Cheng`（在根目录，非 gui/） | 搬迁后裸名 import 依赖 path_setup.py 正确执行 |

### 🟡 P2 — Architecture（中优先级）

| ID | 问题 | 详情 |
|----|------|------|
| P2.1 | **重复类名跨版本** | `AddInstrumentsWindow` 存在于 Qianjiao_Le 和 kj1_withelectrode 两个文件；`AddLoopsWindow` 存在于 kj 和 11_Le；`ControlDAO` 存在于 DAOControl_1 和 DAOControl_Cheng。靠 `import X as Y` 别名区分，极易搞混 |
| P2.2 | **DAO 内部紧耦合** | `DAOControl_1` 硬编码导入 `DOPanel_1` + `AOPanel_1`（裸名）；`DAOControl_Cheng` 导入 `DOPanel_Cheng` + `AOPanel_Cheng`。切换版本需同时改 3 个文件 |
| P2.3 | **无基类/协议** | 所有窗口直接继承 `QWidget`，`(parent, tab)` 签名靠约定无约束，无法统一做生命周期管理 |
| P2.4 | **path_setup.py 脆弱** | 依赖 `sys.path` 操纵实现裸名 import；如果路径顺序变化或同名文件出现在其他目录，会导致静默加载错误版本 |

### 🟠 P3 — Hardcoded Config（低优先级但影响可移植性）

| ID | 问题 | 位置 | 值 |
|----|------|------|------|
| P3.1 | 标定目录硬编码 | `WindowCalibrations_v2_Cheng.py:17-18` | `D:/Controller_Share/InfoExchange`、`D:/Controller/Calibrations` |
| P3.2 | 网络存储路径 | `DialogExpName_Cheng.py:61,118` | `S:\\YYYY\\MM\\DD` |
| P3.3 | PulseStreamer IP | `WindowSchlag_Cheng.py:35` | `192.168.1.5` |
| P3.4 | dummy_lock 路径 | `WindowAddLoops11:186` | 从 `parent.dirnameforDummyLock` 获取，耦合父窗口状态 |

### 🔵 P4 — Code Duplication（技术债）

| 文件对 | 相似度 | 差异 |
|--------|--------|------|
| `WindowAddLoops9_kj` (1111行) vs `WindowAddLoops11_Le_withelectrode` (1085行) | ~90% | v11 增加 dummy_lock 支持 + 滚动区域 |
| `WindowAddInstruments8_Qianjiao_Le` (259行) vs `_kj1_withelectrode` (335行) | ~85% | v_kj1 增加 electrode 配置 |
| `DAOControl_1` (308行) vs `DAOControl_Cheng` (344行) | ~80% | v1 布局优化（紧凑间距） |
| `AOPanel_1` (383行) vs `AOPanel_Cheng` (111行) | ~30% | v1 完全重写（QTableView+Delegate 代替 QLineEdit 网格） |
| `DOPanel_1` (526行) vs `DOPanel_Cheng` (278行) | ~60% | v1 增加拖拽批量编辑、统一委托绘制 |

### ⚪ P5 — Missing Abstractions

- **无 MVC 分离**: 窗口类混合 UI 布局、业务逻辑、数据存储（如 `timeInstructionDO` 直接存在窗口中）
- **无配置系统**: 硬编码值分散在各文件
- **无测试**: GUI 模块零测试覆盖
- **无统一信号协议**: 各窗口自定义 pyqtSignal，命名不统一

---

## 3. 重构策略建议

### Phase 1 — 止血（1-2天，低风险）

**目标**: 消除崩溃风险 + 提取配置

| 步骤 | 改动 | 风险 |
|------|------|------|
| 1.1 | 修复 P1.1：要么取消注释那些 import，要么删除/注释掉对应的 `initTab_*` 调用 | 极低 |
| 1.2 | 创建 `gui/config.py`，把 P3 的 4 个硬编码值提取为模块级常量 | 极低 |
| 1.3 | 在 `gui/`、`gui/windows/`、`gui/dao/`、`gui/common/` 添加空 `__init__.py` | 极低 |
| 1.4 | WindowSchlag 的 IP 从 config.py 读取，加 `try/except` 连接失败处理 | 低 |

### Phase 2 — 整合（3-5天，中等风险）

**目标**: 消除版本混乱 + 建立注册表

| 步骤 | 改动 | 风险 |
|------|------|------|
| 2.1 | 创建 `gui/base.py`，定义 `BaseWindow(QtWidgets.QWidget)` 基类，标准化 `(parent, tab)` 构造签名 + `creationInterface()` 抽象方法 | 低 |
| 2.2 | 创建 `gui/registry.py`，用字典注册活跃版本：`{'DAOControl': gui.dao.DAOControl_1.ControlDAO, ...}`。ControlExp_v20.py 从 registry 取类而非 import | 中 |
| 2.3 | 把注释掉的旧版本（Qianjiao_Le、AddLoops9_kj、DAOControl_Cheng 等）移入 `gui/legacy/` 归档 | 低 |
| 2.4 | DAOControl 改为接受 `DOPanel_cls` 和 `AOPanel_cls` 参数（依赖注入），解除硬编码 import | 中 |

### Phase 3 — 重构（1-2周，高风险）

**目标**: MVC 分离 + 可测试

| 步骤 | 改动 | 风险 |
|------|------|------|
| 3.1 | 合并 `WindowAddLoops9_kj` 和 `WindowAddLoops11_Le` 为单一类，用配置参数控制差异行为 | 高 |
| 3.2 | 提取 DAO 数据模型：`DAOModel` 管理 `timeInstructionDO`/`timeInstructionAO`，Panel 只做视图 | 高 |
| 3.3 | 引入 QSettings 或 JSON 配置替代模块级常量 | 中 |
| 3.4 | 为关键模块添加 pytest + pytest-qt 测试 | 中 |

---

## 4. 关键决策点

### 4.1 活跃版本确认

需队长确认当前**生产使用**的版本（影响 Phase 2.3 归档决策）：

| 模块 | 活跃候选 | ControlExp_v20.py 实际使用 |
|------|----------|---------------------------|
| DAOControl | `_1` vs `_Cheng` | **`_1`** (L62: `import DAOControl_1 as DAOControl`) |
| WindowAddLoops | `9_kj` vs `11_Le_withelectrode` | **都注释掉了**，需确认 |
| WindowAddInstruments | `8_Qianjiao_Le` vs `8_kj1_withelectrode` | **都注释掉了**，需确认 |
| WindowCalibrations | `v2_Cheng` | **注释掉了**，需确认 |

### 4.2 是否保留 PyQt5

当前所有 17 个文件都用 PyQt5。如果未来有迁移 PySide6/Qt6 的需求，Phase 2 的基类抽象应该加一层兼容层。

### 4.3 path_setup.py 的命运

当前 `path_setup.py` 把所有子目录加入 `sys.path` 实现裸名 import。两条路：
- **A 路径（保守）**: 保留 path_setup，但加 `__init__.py` 让它同时支持包 import
- **B 路径（彻底）**: 改为包 import（`from gui.dao.DAOControl_1 import ControlDAO`），移除 path_setup

---

## 5. 风险评估矩阵

| Phase | 工作量 | 风险 | 收益 | 建议 |
|-------|--------|------|------|------|
| Phase 1 | 1-2天 | 🟢 极低 | 消除崩溃 + 配置集中 | **立即执行** |
| Phase 2 | 3-5天 | 🟡 中等 | 消除版本混乱 | **确认活跃版本后执行** |
| Phase 3 | 1-2周 | 🔴 高 | MVC + 可测试 | **仅在有新功能需求时渐进执行** |

---

## 6. 附录：路径引用完整清单

| 文件 | 行号 | 类型 | 值 |
|------|------|------|------|
| `WindowCalibrations_v2_Cheng.py` | L14-15 | 注释旧路径 | `D:/CondeTrol/...` |
| `WindowCalibrations_v2_Cheng.py` | L17 | 活动硬编码 | `D:/Controller_Share/InfoExchange` |
| `WindowCalibrations_v2_Cheng.py` | L18 | 活动硬编码 | `D:/Controller/Calibrations` |
| `WindowCalibrations_v2_Cheng.py` | L316,332,348 | 文件 I/O | `open(param_file)` |
| `DialogExpName_Cheng.py` | L61 | 活动硬编码 | `S:\\YYYY\\MM\\DD` |
| `DialogExpName_Cheng.py` | L118 | 活动硬编码 | `S:\\YYYY\\MM\\DD` |
| `DialogExpName_Cheng.py` | L110,112,121 | 路径检查 | `os.path.exists(...)` |
| `WindowSchlag_Cheng.py` | L34-35 | 硬编码 IP | `192.168.1.5` |
| `WindowAddLoops11_Le_withelectrode.py` | L186 | 父窗口耦合 | `parent.dirnameforDummyLock` |
| `WindowAddLoops11_Le_withelectrode.py` | L191,196 | 文件 I/O | `os.path.exists` + `open` |

---

*报告结束。等待队长决策 Phase 优先级与活跃版本确认。*
