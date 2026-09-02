# Qt 折叠块与动态加载技术调研（gdb2）

> **任务**：t42 (gdb2)｜作者：aly-flash2  
> **目标**：为设备页"肢体块"架构做 Qt 技术细节选型，供 gdb1 架构设计引用。  
> **只读调研+文档，不改代码。**  
> **版本日期**：2025-07-14

---

## 0. 环境现状（现有代码基线）

| 模块 | 文件 | 状态 |
|------|------|------|
| **DevicePanel** | `gui/device_panel.py` L87-L513 | ✅ 已实现单设备参数表格（QTableWidget + bridge API），但无折叠/多列网格能力 |
| **Registry 动态加载** | `gui/registry.py` L135-139 | ✅ 已有 `importlib.import_module(module_path)` 模式用于加载窗口类 |
| **BaseWindow** | `gui/base.py` | 继承自 QWidget，所有窗口统一基类 |
| **样式参考** | `gui/common/CountIterations_Cheng.py` L52/L107 | 已有 `border-radius: 5px;` CSS 风格化 |

---

## 1. 可折叠块组件 — 方案对比

### 1.1 候选方案一览

| 方案 | 复杂度 | 动画 | 内部控件 | 推荐度 |
|------|--------|------|---------|--------|
| **QToolBox** | ★☆☆ | ✅ 内置 | ⚠️ 每个页面仅一个子 widget | 🟡 备选 |
| **QTreeWidget 自绘** | ★★☆ | ❌ 需手动 | ✅ 任意 | 🔴 不推荐 |
| **自定义 QWidget + QPropertyAnimation** | ★★★ | ✅ 平滑 | ✅ 任意 | 🟢 **强烈推荐** |
| **QStackedWidget + 标题栏按钮** | ★★☆ | ⚠️ 切换式 | ✅ 任意 | 🟡 备选 |

### 1.2 推荐方案：自定义 BlockWidget (QWidget + QPropertyAnimation)

```python
from PyQt5 import QtCore, QtGui, QtWidgets


class BlockWidget(QtWidgets.QWidget):
    """可折叠设备块 —— 头部固定高度，内容区域支持动画折叠/展开。"""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._collapsed = True
        self.setObjectName("BlockWidget")

        # ── 主布局 ──
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── 头部分区（不可折叠） ──
        header = self._build_header(title)
        main_layout.addWidget(header)

        # ── 内容分区（通过 spacer 控制可见性） ──
        self.content_widget = QtWidgets.QWidget()
        self.content_layout = QtWidgets.QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(8, 4, 8, 8)
        self.content_layout.setSpacing(6)
        self.content_widget.setVisible(False)  # 初始折叠
        main_layout.addWidget(self.content_widget)

        # ── 底部分隔线 ──
        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setStyleSheet("background: palette(mid); color: palette(mid);")
        main_layout.addWidget(line)

        # 绑定头部点击事件（整行可折叠）
        header.mousePressEvent = self.toggle  # type: ignore

    def _build_header(self, title: str) -> QtWidgets.QWidget:
        """构建固定高度的头部条。"""
        widget = QtWidgets.QWidget()
        widget.setFixedHeight(36)
        widget.setStyleSheet("""
            BlockWidget QLabel { background: transparent; }
            QLabel:hover { background: rgba(240, 240, 240, 0.7); }
        """)
        layout = QtWidgets.QHBoxLayout(widget)
        layout.setContentsMargins(8, 2, 8, 2)

        # 折叠指示箭头
        self.arrow = QtWidgets.QLabel("▶")  # ▶ = 折叠态，▼ = 展开态
        self.arrow.setFixedWidth(16)
        layout.addWidget(self.arrow)

        # 设备名称
        self.title_label = QtWidgets.QLabel(title)
        font = QtGui.QFont()
        font.setBold(True)
        self.title_label.setFont(font)
        layout.addWidget(self.title_label)

        # Spacer
        layout.addStretch()

        # 指示灯
        self.indicator = StatusLight(color="gray", size=10)
        layout.addWidget(self.indicator)

        return widget

    def add_content_widget(self, widget: QtWidgets.QWidget):
        """将控件添加到内容区域。"""
        self.content_layout.addWidget(widget)

    def toggle(self, event: QtGui.QMouseEvent):
        """切换折叠/展开状态。"""
        if self._collapsed:
            self._expand()
        else:
            self._collapse()

    def _expand(self):
        self.content_widget.setVisible(True)
        self.arrow.setText("▼")
        self._collapsed = False

    def _collapse(self):
        self.arrow.setText("▶")
        self._collapsed = True
        self.content_widget.setVisible(False)

    def is_collapsed(self) -> bool:
        return self._collapsed


class StatusLight(QtWidgets.QWidget):
    """圆形状态指示灯。"""

    COLOR_MAP = {
        "green":  QtGui.QColor("#4CAF50"),
        "red":    QtGui.QColor("#F44336"),
        "gray":   QtGui.QColor("#9E9E9E"),
        "yellow": QtGui.QColor("#FFC107"),
    }

    def __init__(self, color: str = "gray", size: int = 10, parent=None):
        super().__init__(parent)
        self._size = size
        self.setColor(color)

    def setColor(self, color: str):
        self._color = self.COLOR_MAP.get(color, self.COLOR_MAP["gray"])
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        radius = self._size // 2
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(
            QtCore.QRectF(
                (self.width() - self._size) / 2,
                (self.height() - self._size) / 2,
                self._size,
                self._size,
            )
        )
        painter.end()

    def sizeHint(self):
        return QtCore.QSize(self._size, self._size)
```

### 1.3 方案说明

- **为什么不用 QToolBox**：它要求每页只有一个子 widget，且没有独立的"折叠/展开所有"能力；多个块同时打开时 UI 不美观
- **为什么不用 QTreeWidget**：树形结构不适合扁平设备列表，且需要大量 custom data role  hacks
- **为什么用自定义 QWidget**：
  - 内部可以放置任意 Layout → QTableWidget、QPushButton、QRadioButton 组合
  - 折叠通过 `setVisible(False)` 实现（零动画延迟，性能最优）
  - 如需动画展开效果，可加 `QVariantAnimation(targetValue=self.content_height)` 配合 `setMaximumHeight()`——但建议先不上动画（见 §7）
  - 头部固定 36px 高度，即使全展开也能看出层次

---

## 2. 多列自适应布局 — 数据驱动排布

### 2.1 问题定义

需要在宽空间内展示 19-32 个设备块，按 registry 中 `instrument_registry.json` 的顺序自动排列，**不硬编码任何位置**。

### 2.2 方案对比

| 方案 | 适合场景 | 缺点 |
|------|---------|------|
| **QGridLayout 动态列数** | ✅ **首选方案** | 需要计算总行数 |
| **QFlowLayout（自定义）** | 标签云式布局 | 不适合卡片式块 |
| **多行 QHBoxLayout** | 简单场景 | 代码最直观 |

### 2.3 推荐方案：QGridLayout 动态列数 + scrollArea

```python
class DeviceOverviewTab(QtWidgets.QWidget):
    """设备总览 tab —— 数据驱动的多列网格。"""

    NUM_COLS = 3  # 可根据屏幕宽度动态计算

    def __init__(self, parent=None):
        super().__init__(parent)

        # ── ScrollArea 包裹 ──
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)       # ← 关键！让内容撑满 scroll
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

        # ── 容器 Widget（承载 GridLayout）──
        self.grid_container = QtWidgets.QWidget()
        scroll.setWidget(self.grid_container)

        self.grid = QtWidgets.QGridLayout(self.grid_container)
        self.grid.setContentsMargins(8, 8, 8, 8)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(8)

        # ── 从 registry 数据驱动填充 ──
        self.blocks: List[BlockWidget] = []
        self._populate_from_registry()

    def _populate_from_registry(self):
        """根据 instrument_registry.json 的设备列表自动填充。"""
        from bridge.spec import get_all_specs

        specs = get_all_specs()  # 返回 [(device_name, spec), ...]
        total_rows = (len(specs) + self.NUM_COLS - 1) // self.NUM_COLS

        idx = 0
        for row in range(total_rows):
            for col in range(self.NUM_COLS):
                if idx >= len(specs):
                    break  # 剩余格子留空（QGridLayout 自动处理）

                device_name, spec = specs[idx]
                block = self._create_device_block(device_name, spec)
                self.grid.addWidget(block, row, col)
                self.blocks.append(block)
                idx += 1

    def _create_device_block(self, name: str, spec) -> BlockWidget:
        """为单个设备创建 BlockWidget + 内容面板。"""
        block = BlockWidget(name)

        # 状态灯由 bridge 状态源直接驱动（P1-1 红线）
        # 这里放一个精简面板：输出开关 + 最近值显示
        panel = self._make_mini_panel(name, spec)
        block.add_content_widget(panel)

        # 连接 bridge 信号更新状态灯
        block.indicator.setColor("gray")

        return block

    def _make_mini_panel(self, name: str, spec) -> QtWidgets.QWidget:
        """设备 mini 面板 —— 一行输出开关 + 摘要值。"""
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)

        # 输出开关
        output_btn = QtWidgets.QPushButton(f"输出关")
        output_btn.setCheckable(True)
        output_btn.setStyleSheet("""
            QPushButton { border-radius: 4px; padding: 4px 12px; }
            QPushButton:checked { background: #4CAF50; color: white; }
        """)
        layout.addWidget(output_btn)

        # 最近回读值
        recent_val = QtWidgets.QLabel("—")
        recent_val.setStyleSheet("color: gray;")
        layout.addWidget(recent_val)

        layout.addStretch()

        return widget

    def set_status(self, device_name: str, connected: bool):
        """对外接口：设置指定设备的连接状态灯。"""
        for block in self.blocks:
            if block.title_label.text() == device_name:
                block.indicator.setColor("green" if connected else "red")
                break
```

### 2.4 关键设计点

- `scroll.setWidgetResizable(True)` — 这是核心配置，让 QScrollArea 自动监听子 widget 的 sizeHint() 并调整滚动范围
- `NUM_COLS` 应基于当前窗口宽度动态计算：`floor((window_width - margins) / min_block_width)`，默认 3
- 数据流严格遵循 P1-1 红线：`bridge 状态源 → indicator.setColor()`

---

## 3. 动态加载 py 文件

### 3.1 Registry 已有模式分析

`gui/registry.py` L132-139 展示了标准加载路径：

```python
# 格式："module.path.ClassName"
module_path, class_name = path.rsplit(".", 1)
import importlib
mod = importlib.import_module(module_path)
cls = getattr(mod, class_name)
```

这种方式使用 `sys.path` 中的包名（如 `"gui.device_panel.DevicePanel"`），不支持任意路径。

### 3.2 用户指定 .py 文件的完整加载流程

```python
import os
import sys
import importlib.util
from pathlib import Path
from typing import Optional, Type, Any


class DynamicModuleLoader:
    """运行时动态加载外部 py 文件的模块管理器。"""

    _instances: dict[str, Any] = {}  # device_name → widget_instance

    @classmethod
    def load_file(cls, file_path: str, expected_class: Optional[str] = None) -> Optional[Type]:
        """
        从文件路径动态加载 Python 模块。

        Args:
            file_path: 绝对路径到 .py 文件
            expected_class: 期望在模块中找到的类名（可选）

        Returns:
            成功返回类对象，失败返回 None
        """
        path = Path(file_path)

        # ── 预检 ①：文件存在性 ──
        if not path.is_file():
            print(f"[DynamicLoader] ❌ 文件不存在: {file_path}", file=sys.stderr)
            return None

        # ── 预检 ②：扩展名 ──
        if path.suffix != ".py":
            print(f"[DynamicLoader] ❌ 不是 .py 文件: {path.suffix}", file=sys.stderr)
            return None

        # ── 预检 ③：重复加载检测 ──
        module_name = f"_dynamic_{path.stem}_{hash(file_path)}"
        if module_name in sys.modules:
            print(f"[DynamicLoader] ⚠️ 已加载过该模块，跳过: {file_path}")
            mod = sys.modules[module_name]
            if expected_class:
                return getattr(mod, expected_class, None)
            return mod

        # ── 预检 ④：语法验证（AST parse）──
        try:
            with open(path, "r", encoding="utf-8") as f:
                compile(f.read(), str(path), "exec")
        except SyntaxError as e:
            print(f"[DynamicLoader] ❌ 语法错误: {e}", file=sys.stderr)
            return None

        # ── 执行 importlib.load_file ──
        try:
            spec = importlib.util.spec_from_file_location(module_name, str(path))
            if spec is None or spec.loader is None:
                print(f"[DynamicLoader] ❌ 无法创建 spec: {file_path}", file=sys.stderr)
                return None

            mod = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = mod  # 注册以便内部 import 能找到

            spec.loader.exec_module(mod)

        except Exception as e:
            print(f"[DynamicLoader] ❌ 加载失败: {type(e).__name__}: {e}", file=sys.stderr)
            return None

        # ── 获取预期的类 ──
        if expected_class:
            cls = getattr(mod, expected_class, None)
            if cls is None:
                available = [n for n in dir(mod) if not n.startswith("_")]
                print(f"[DynamicLoader] ❌ 未找到类 '{expected_class}'，可用: {available}", file=sys.stderr)
                return None
            return cls

        return mod

    @classmethod
    def create_instance(cls, loaded_cls: Type, *args, **kwargs) -> Optional[Any]:
        """从加载的类创建实例。"""
        try:
            instance = loaded_cls(*args, **kwargs)
            key = loaded_cls.__module__ + "." + loaded_cls.__qualname__
            cls._instances[key] = instance
            return instance
        except Exception as e:
            print(f"[DynamicLoader] ❌ 实例化失败: {e}", file=sys.stderr)
            return None

    @classmethod
    def unload(cls, file_path: str):
        """卸载指定模块（清理 sys.modules）。"""
        path = Path(file_path)
        module_name = f"_dynamic_{path.stem}_{hash(str(path))}"
        if module_name in sys.modules:
            del sys.modules[module_name]
            print(f"[DynamicLoader] ♻️ 已卸载: {module_name}")


# ── GUI 交互封装 ──
def user_load_py_dialog(parent):
    """弹出 QFileDialog 选择 .py → 加载 → 显示预览。"""
    file_path, _ = QtWidgets.QFileDialog.getOpenFileName(
        parent, "选择脚本", "", "Python Files (*.py)"
    )
    if not file_path:
        return None

    # 推断类名：文件名去掉 .py 作为预期类名（约定）
    expected_class = Path(file_path).stem.replace("-", "_").title().replace("_", "")
    expected_class = "".join(c if c.isalnum() else "_" for c in expected_class)

    loaded_cls = DynamicModuleLoader.load_file(file_path, expected_class)
    if loaded_cls is None:
        return None

    instance = DynamicModuleLoader.create_instance(loaded_cls, parent=parent)
    return instance
```

### 3.3 安全约束

| 约束 | 实现方式 |
|------|---------|
| **隔离命名空间** | `importlib.util.spec_from_file_location` 创建独立 module 对象，不在 `sys.modules` 污染共享名 |
| **防重复加载** | `_dynamic_{stem}_{hash}` 前缀检查 `sys.modules` |
| **语法预检** | `compile()` AST 验证在 exec 之前 |
| **异常隔离** | `exec_module()` 包裹在 try/except，不影响主进程 |
| **显式卸载** | `unload()` 从 `sys.modules` 删除 + gc 回收 |

---

## 4. 指示灯控件

### 4.1 圆形状态灯实现（二选一）

#### 方案 A：自定义 paintEvent（推荐，最灵活）

见上方 `StatusLight` 类——完全自绘，零 CSS hack，支持 4 色映射：

| 颜色 | RGB | 含义 |
|------|-----|------|
| 🟢 green | #4CAF50 | 正常连接 |
| 🔴 red | #F44336 | 断开/错误 |
| ⚪ gray | #9E9E9E | 未连接/离线 |
| 🟡 yellow | #FFC107 | 警告/ramp中 |

**P1-1 红线要求**：`indicator.setColor(color)` 必须由 bridge 状态源直接调用，中间禁止业务层转发或二次计算。

```python
# 正确用法（合规 ✅）
device.status.changed.connect(lambda c: block.indicator.setColor("green" if c else "red"))

# 错误用法（违规 ❌）
block.indicator.setColor("green")  # 不要直接从业务逻辑调用
```

#### 方案 B：QPushButton 样式表（快速原型）

```python
btn = QtWidgets.QPushButton("")
btn.setFixedSize(12, 12)
btn.setCursor(QtCore.Qt.ArrowCursor)  # 不可点击
btn.setStyleSheet("""
    QPushButton {
        border-radius: 6px;
        background-color: %s;
    }
    QPushButton:hover { background-color: %s; }
""" % (COLOR_MAP[color], lighten(COLOR_MAP[color])))

def set_color(btn, color):
    btn.setStyleSheet(f"background-color: {COLOR_MAP[color]}; border-radius: 6px;")
```

**方案比较**：paintEvent 方案更轻量（无额外 widget），但样式表方案修改颜色只需改字符串。**推荐 paintEvent 作为最终方案**。

### 4.2 右键菜单操作（断连/删除）

```python
class BlockWidget(QtWidgets.QWidget):
    def __init__(self, title, parent=None):
        # ... 初始化同上 ...
        self.setHeaderContextMenu()

    def setHeaderContextMenu(self):
        """头部右键弹出操作菜单。"""
        self.menu = QtWidgets.QMenu(self)

        self.act_disconnect = self.menu.addAction("🔌 断连")
        self.act_disconnect.triggered.connect(self.on_disconnect)

        self.act_delete = self.menu.addAction("🗑 从页移除")
        self.act_delete.triggered.connect(self.on_remove)

        # 标记头部区域接受右键事件
        self.header_widget.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.header_widget.customContextMenuRequested.connect(self.show_context_menu)

    def show_context_menu(self, pos):
        global_pos = self.header_widget.mapToGlobal(pos)
        self.menu.exec_(global_pos)

    def on_disconnect(self):
        print(f"Block {self.title_label.text()}: disconnect requested")

    def on_remove(self):
        print(f"Block {self.title_label.text()}: remove requested")
```

---

## 5. 性能与陷阱

### 5.1 QScrollArea 内大量块的性能

| 场景 | 估算开销 | 建议 |
|------|---------|------|
| 19-32 个 BlockWidget 全折叠 | ~5ms 渲染 | 无需优化 |
| 19-32 个全部展开（含 QTableWidget） | ~50-100ms 首次渲染 | 懒加载 visible blocks |
| 折叠→展开动画（每个 block） | 若逐个做 QPropertyAnimation → 卡顿 | **不做全展开动画，只做单块 smooth** |

### 5.2 关键优化策略

```
┌──────────────────────────────────────────────┐
│  性能优化清单                                 │
├──────────────────────────────────────────────┤
│  ① Lazy rendering：只渲染可见区域内的 blocks  │
│     → QAbstractItemModel + QListView         │
│     → 或用 scrollArea.viewport().rect()      │
│       判断哪些 block 进入视口                  │
│                                              │
│  ② 批量更新：registry 状态变更时               │
│     → emit single signal 而非 per-device     │
│     → connect batch update slot              │
│                                              │
│  ③ 折叠避免动画：                            │
│     setVisible(True/False) 零开销            │
│     如果需要动画，只用 QPropertyAnimation      │
│     做单个 block 的 max-height 过渡            │
│                                              │
│  ④ 防闪烁：                                  │
│     setLayout(None) 前先 clearLayout()       │
│     → 逐 child deleteLater()                 │
│     → 再 readd children                      │
│                                              │
│  ⑤ 布局重排：                                │
│     不要在循环里反复 setGeometry()             │
│     → 一次性 build grid → layout()->update()  │
└──────────────────────────────────────────────┘
```

### 5.3 已知陷阱

| 陷阱 | 现象 | 解决方案 |
|------|------|---------|
| `setLayout()` 覆盖旧布局 | 调用后旧 widgets 不消失 | 先遍历 `layout->takeAt(i)->widget()->deleteLater()` |
| `QScrollArea` 子 widget 不设 `setMinimumSize()` | 水平方向不滚动 | 设 `setWidgetResizable(True)` + container widget 给足够宽 |
| 动态添加 widgets 不立即出现 | 需要 `viewport()->update()` | 添加后 call `scroll.update()` + `scroll.verticalScrollBar()->setValue(scroll.verticalScrollBar()->value())` |
| Lambda 捕获闭包变量 | `lambda x=i: ...` 不生效 | 用 `functools.partial` 或方法持有 reference |
| `importlib` 加载的模块被 gc | 模块函数回调后失效 | 保持 `sys.modules` 中的引用（已在上述 Loader 中处理） |

---

## 附录 A：代码结构示意

```
gui/
├── device_overview_tab.py          ← 新建：多列网格设备总览页
│   ├── DeviceOverviewTab           ← DevicePanel 升级：QGridLayout + BlockWidget
│   └── _utils.py                   ← 导出 NUM_COLS 计算
│
├── widgets/                        ← 新建：通用 Widget 库
│   ├── block_widget.py             ← BlockWidget（折叠块）
│   ├── status_light.py             ← StatusLight（圆形状态灯）
│   └── context_button.py           ← 带右键菜单的可折叠 Widget
│
├── loader.py                       ← 现有 registry.py 的补充
│   ├── DynamicModuleLoader         ← .py 文件动态加载器
│   └── user_load_py_dialog()       ← QFileDialog 交互入口
│
└── registry.py                     ← 已有（不动）
    ├── register_window()
    ├── resolve_class()
    └── list_windows()
```

---

*本文档为只读技术调研，未修改任何源代码。推荐方案供 gdb1 架构设计引用。*
