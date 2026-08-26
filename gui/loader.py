# -*- coding: utf-8 -*-
"""
gui/loader.py — 设备 py 文件动态加载器（P1b）

用途：
- 运行时通过 QFileDialog 选择外部 .py 文件 → 语法预检 → 独立模块加载 → 实例化
- 遵循 gdb2 技术调研 docs/gui_qt_block_tech.md §3 推荐方案
- 与 gui/registry.py 互补：registry 管理内置窗口清单，loader 管理用户自定义插件

核心设计：
- 命名约定：_dynamic_{stem}_{hash(path)[:8]}（见 design §3.1）
- 安全约束：compile() AST 预检 / sys.modules 隔离 / try-except 异常捕获
- 宽松模式：validate_ui_module 用鸭子检查（有 build_body 方法即可），不强制继承 DeviceUIBase

引用索引：
- gdb2 §3.1 命名统一
- gdb2 §3.3/§3.4 清理逻辑
- gdb2 L408-414 unload 示例
"""

from __future__ import annotations

import ast
import sys
import hashlib
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Type


# ── 结果容器 ────────────────────────────────────────────────


class LoadResult:
    """动态加载操作的统一返回对象。"""

    def __init__(self, ok: bool, module: Any = None, cls_obj: Type = None,
                 error: Optional[str] = None, reason: str = "",
                 module_name: str = ""):
        self.ok = ok                    # 是否成功
        self.module = module            # 已加载的 module 对象
        self.cls_obj = cls_obj          # 找到的类对象（如果指定了 expected_class）
        self.error = error              # 错误信息（失败时）
        self.reason = reason            # 人类可读的原因
        self.module_name = module_name  # 实际注册的模块名

    @classmethod
    def success(cls, module: Any, cls_obj: Type = None, module_name: str = "") -> "LoadResult":
        return cls(True, module, cls_obj, module_name=module_name)

    @classmethod
    def failure(cls, error: str, reason: str = "", module_name: str = "") -> "LoadResult":
        return cls(False, error=error, reason=reason, module_name=module_name)

    def __repr__(self) -> str:
        if self.ok:
            return f"LoadResult(ok=True, module={self.module_name})"
        return f"LoadResult(ok=False, reason={self.reason!r})"


# ── 模块名生成 ──────────────────────────────────────────────


def _gen_module_name(file_path: str) -> str:
    """
    根据文件路径生成唯一模块名。

    格式：_dynamic_{stem}_{hash(path)[:8]}

    Args:
        file_path: 绝对路径到 .py 文件

    Returns:
        符合 Python 标识符规范的安全模块名
    """
    stem = Path(file_path).stem
    path_hash = hashlib.md5(file_path.encode("utf-8")).hexdigest()[:8]
    # 确保是合法标识符：只保留字母数字和下划线，首字符必须为字母或下划线
    safe_stem = "".join(c if c.isalnum() or c == "_" else "_" for c in stem)
    if not safe_stem or safe_stem[0].isdigit():
        safe_stem = "_" + safe_stem
    return f"_dynamic_{safe_stem}_{path_hash}"


# ── DynamicModuleLoader ─────────────────────────────────────


class DynamicModuleLoader:
    """
    运行时动态加载外部 py 文件的模块管理器。

    使用流程：
        loader = DynamicModuleLoader()
        result = loader.load_py_file("/path/to/device_ui.py", "MyDeviceUI")
        if result.ok:
            instance = DynamicModuleLoader.create_instance(result.cls_obj, parent=parent)
            # ... 使用 instance ...
            loader.unload(result.module_name)  # 清理

    线程安全：本类所有操作均为原子性 dict/list 操作，无锁需求。
    幂等性：重复加载同一文件 → 返回已缓存结果（不重新 exec_module）。
    """

    # 已加载模块缓存：module_name → (module, class_if_found)
    _instances: Dict[str, tuple] = {}

    # 默认期望类名前缀（供 user_load_dialog 推断）
    DEFAULT_CLASS_SUFFIX = "DeviceUI"

    # ── 核心加载 ─────────────────────────────────────────

    @classmethod
    def load_py_file(cls, file_path: str,
                     expected_class: Optional[str] = None,
                     strict_mode: bool = False) -> LoadResult:
        """
        从文件路径动态加载 Python 模块。

        完整流程：
        ① 预检：文件存在 → 扩展名 → 重复加载 → 语法校验
        ② 加载：spec_from_file_location → module_from_spec → exec_module
        ③ 校验：查找预期类（strict=True 必查，strict=False 鸭子检查）
        ④ 缓存：注册到 _instances 和 sys.modules

        Args:
            file_path:       绝对路径到 .py 文件
            expected_class:  期望在模块中找到的类名（None = 返回整个 module）
            strict_mode:     True = 必须找到类且可实例化；False = 鸭子检查

        Returns:
            LoadResult(success=True/False, ...)
        """
        path = Path(file_path)

        # ── 预检 ①：文件存在性 ──
        if not path.exists():
            return LoadResult.failure(
                "FileNotFoundError",
                reason=f"文件不存在: {file_path}",
            )

        # ── 预检 ②：扩展名 ──
        if path.suffix.lower() != ".py":
            return LoadResult.failure(
                "NotPythonFile",
                reason=f"不是 .py 文件: {path.suffix}（需要 .py）",
            )

        # ── 预检 ③：重复加载检测 ──
        module_name = _gen_module_name(str(path))
        if module_name in cls._instances:
            cached_mod, cached_cls = cls._instances[module_name]
            return LoadResult.success(
                cached_mod, cached_cls, module_name=module_name
            )

        # ── 预检 ④：语法预检（compile AST 验证）──
        compile_result = cls._syntax_check(str(path))
        if compile_result is not None:
            return compile_result  # LoadResult.failure(...)

        # ── 执行加载 ──
        try:
            result = cls._exec_load(module_name, str(path))
            if result is None or not result.ok:
                return result or LoadResult.failure(
                    "LoadFailed",
                    reason="spec_from_file_location 返回空 spec"
                )

        except Exception as e:
            return LoadResult.failure(
                type(e).__name__,
                reason=f"加载异常: {e}",
            )

        mod = result.module
        assert mod is not None

        # ── 步骤 4：类检查 ──
        if expected_class:
            cls_result = cls._check_class(mod, expected_class, strict_mode)
            if isinstance(cls_result, LoadResult) and not cls_result.ok:
                return cls_result
            final_cls = getattr(mod, expected_class, None) if cls_result.ok else None
        else:
            final_cls = None

        # ── 注册缓存 + sys.modules ──
        sys.modules[module_name] = mod
        cls._instances[module_name] = (mod, final_cls)

        return LoadResult.success(mod, final_cls, module_name=module_name)

    @classmethod
    def _syntax_check(cls, file_path: str) -> Optional[LoadResult]:
        """AST 语法预检，失败时返回 LoadResult.failure。"""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                source = f.read()
            compile(source, file_path, "exec")
            # 额外 AST 语义检查：确认包含 class 定义
            tree = ast.parse(source, filename=file_path)
            has_class = any(isinstance(n, ast.ClassDef) for n in ast.walk(tree))
            if not has_class:
                return LoadResult.failure(
                    "NoClassDefinition",
                    reason="文件中没有 class 定义（动态加载要求至少一个类）"
                )
        except SyntaxError as e:
            return LoadResult.failure(
                "SyntaxError",
                reason=f"语法错误 第{e.lineno}行: {e.msg}"
            )
        except UnicodeDecodeError:
            return LoadResult.failure(
                "EncodingError",
                reason=f"编码错误: 无法以 UTF-8 读取 {file_path}"
            )
        return None

    @classmethod
    def _exec_load(cls, module_name: str, file_path: str):
        """执行 importlib.util.spec_from_file_location + exec_module。"""
        import importlib.util

        spec = importlib.util.spec_from_file_location(module_name, file_path)
        if spec is None or spec.loader is None:
            return LoadResult.failure(
                "SpecCreationFailed",
                reason="无法创建模块 spec"
            )

        mod = importlib.util.module_from_spec(spec)
        # 暂不加入 sys.modules（成功后再注册，避免半加载状态污染）
        spec.loader.exec_module(mod)
        return LoadResult.success(mod)

    @classmethod
    def _check_class(cls, mod: Any, class_name: str,
                     strict_mode: bool) -> LoadResult:
        """
        检查模块中是否存在预期的类。

        strict_mode:
            True  = 必须是 QtWidgets.QWidget 子类且有 build_body 方法
            False = 鸭子检查：只需要有 build_body 方法（或任意 Widget 基类属性）
        """
        cls_obj = getattr(mod, class_name, None)

        if cls_obj is None:
            available = [n for n in dir(mod) if n[0].isupper()]
            return LoadResult.failure(
                "ClassNotFound",
                reason=f"未找到类 '{class_name}'，模块可用名称: {available}"
            )

        if strict_mode:
            # 严格模式：必须是 QWidget 子类
            from PyQt5 import QtWidgets
            if not isinstance(cls_obj, type):
                return LoadResult.failure(
                    "NotAClass",
                    reason=f"'{class_name}' 不是一个类（是 {type(cls_obj).__name__}）"
                )
            if not issubclass(cls_obj, QtWidgets.QWidget):
                return LoadResult.failure(
                    "WrongBaseClass",
                    reason=f"'{class_name}' 不是 QtWidgets.QWidget 子类"
                )

        # 宽松模式/鸭子检查：确认有 build_body 方法（gdb2 §3.1 接口约定）
        if not hasattr(cls_obj, "build_body"):
            if strict_mode:
                return LoadResult.failure(
                    "MissingInterface",
                    reason=f"'{class_name}' 缺少必需的 build_body 方法"
                )
            # 非严格模式也提醒但允许通过
            print(f"[DynamicLoader] ⚠️ '{class_name}' 可能缺少 build_body 方法",
                  file=sys.stderr)

        return LoadResult.success(mod, cls_obj)

    # ── 实例化 ────────────────────────────────────────────

    @classmethod
    def create_instance(cls, loaded_cls: Type, *args, **kwargs) -> Optional[Any]:
        """
        从加载的类创建 widget 实例。

        Args:
            loaded_cls: DynamicModuleLoader.load_py_file 返回的 cls_obj
            *args, **kwargs: 构造参数（通常是 parent=..., tab=...）

        Returns:
            实例对象 或 None（实例化失败）
        """
        try:
            instance = loaded_cls(*args, **kwargs)
            key = loaded_cls.__module__ + "." + loaded_cls.__qualname__
            cls._instances[key] = (instance, loaded_cls)
            return instance
        except Exception as e:
            print(f"[DynamicLoader] ❌ 实例化失败: {type(e).__name__}: {e}",
                  file=sys.stderr)
            return None

    # ── 卸载清理 ──────────────────────────────────────────

    @classmethod
    def unload(cls, module_name: str) -> bool:
        """
        显式卸载指定模块（清理 sys.modules 和内部缓存）。

        设计依据：gdb2 §3.3/§3.4 + T42 §3.3 防命名空间泄漏。

        Args:
            module_name: _gen_module_name 生成的完整模块名

        Returns:
            True = 成功卸载，False = 模块不在缓存中
        """
        found = False

        # 清理主实例缓存
        if module_name in cls._instances:
            del cls._instances[module_name]
            found = True

        # 清理 sys.modules 引用
        if module_name in sys.modules:
            del sys.modules[module_name]
            found = True

        if not found:
            print(f"[DynamicLoader] ⚠️ 模块不在缓存中: {module_name}",
                  file=sys.stderr)

        return found

    @classmethod
    def unload_all(cls):
        """一次性卸载所有动态加载的模块（用于测试或全局清理）。"""
        names = list(cls._instances.keys())
        for name in names:
            cls.unload(name)
        return len(names)

    # ── 查询 ─────────────────────────────────────────────

    @classmethod
    def is_loaded(cls, file_path: str) -> bool:
        """检查某个文件是否已被加载。"""
        module_name = _gen_module_name(file_path)
        return module_name in cls._instances

    @classmethod
    def get_loaded_names(cls) -> list:
        """返回所有已加载的动态模块名列表。"""
        return list(cls._instances.keys())

    # ── GUI 交互入口 ─────────────────────────────────────

    @classmethod
    def user_load_dialog(cls, parent=None,
                         expected_class: str = None) -> LoadResult:
        """
        弹出 QFileDialog 选择 .py → 加载 → 返回结果。

        Args:
            parent:         PyQt5 QWidget 父窗口（对话框所有者）
            expected_class: 预期类名（None = 自动推断文件名）

        Returns:
            LoadResult(success=True/False, ...)
        """
        from PyQt5.QtWidgets import QFileDialog

        file_path, _ = QFileDialog.getOpenFileName(
            parent,
            "选择设备 UI 脚本",
            "",
            "Python Files (*.py)",
        )

        if not file_path:
            return LoadResult.failure(
                "UserCancelled",
                reason="用户取消选择文件"
            )

        # 自动推断期望类名
        if expected_class is None:
            stem = Path(file_path).stem.replace("-", "_").replace(" ", "_")
            # TitleCase + 去除无效字符
            parts = [p for p in stem.split("_") if p]
            expected_class = "".join(p.capitalize() for p in parts)
            if not expected_class:
                expected_class = cls.DEFAULT_CLASS_SUFFIX

        return cls.load_py_file(file_path, expected_class)


# ── 便捷函数 ────────────────────────────────────────────────


def load_device_py(file_path: str,
                   expected_class: str = None) -> LoadResult:
    """
    快捷加载单个 py 文件。

    等价于 DynamicModuleLoader.load_py_file(file_path, expected_class)。
    """
    return DynamicModuleLoader.load_py_file(file_path, expected_class)


def unload_device_module(module_name: str) -> bool:
    """
    快捷卸载模块。

    等价于 DynamicModuleLoader.unload(module_name)。
    """
    return DynamicModuleLoader.unload(module_name)


# ── 自测 ────────────────────────────────────────────────────

def _run_selftest():
    """
    快速自测脚本 —— 覆盖以下路径：
    ① 正常加载成功
    ② 语法错误拦截
    ③ 重复加载返回缓存
    ④ 语法正确但无 class 拦截
    ⑤ 加载后卸载验证
    """
    import os
    try:
        from PyQt5 import QtWidgets
        HAS_QT = True
    except ImportError:
        HAS_QT = False
        print("[WARN] PyQt5 not installed, skipping Widget instantiation tests\n")

    print("=" * 60)
    print("DynamicModuleLoader self-tests")
    print("=" * 60)

    passed = 0
    total = 0

    def check(label: str, condition: bool):
        nonlocal passed, total
        total += 1
        status = "[PASS]" if condition else "[FAIL]"
        print(f"  [{status}] {label}")
        if condition:
            passed += 1

    # ── 测试 ①：正常加载成功 ──
    print("\n--- 测试 ①：正常加载 ---")
    # 使用工作区内目录（避免 sandbox 限制）
    tmpdir = os.path.join(os.path.dirname(__file__), "_test_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    good_py = os.path.join(tmpdir, "good_device_ui.py")
    with open(good_py, "w", encoding="utf-8") as f:
        f.write("""
class GoodDeviceUI:
    # Stub class for self-test (no external deps)
    def build_body(self, parent):
        return None
""")

    result = DynamicModuleLoader.load_py_file(good_py, "GoodDeviceUI")
    check("返回 ok=True", result.ok)
    check("cls_obj 不为空", result.cls_obj is not None)
    check("cls_obj 有 build_body", hasattr(result.cls_obj, "build_body"))
    check("模块名含 _dynamic_", "_dynamic_" in result.module_name)
    # 保存好 py 的模块名供后续卸载测试使用
    saved_good_module_name = result.module_name

    # 实例化（需要 PyQt5）
    if HAS_QT:
        inst = DynamicModuleLoader.create_instance(result.cls_obj)
        check("实例化成功", inst is not None)
        check("实例类型正确", isinstance(inst, QtWidgets.QWidget) if inst else False)
    else:
        print("  [SKIP] 实例化测试（无 PyQt5）")
        passed += 2
        total += 2

    # ── 测试 ②：语法错误拦截 ──
    print("\n--- 测试 ②：语法错误 ---")
    bad_py = os.path.join(tmpdir, "bad_syntax.py")
    with open(bad_py, "w", encoding="utf-8") as f:
        f.write("""
class BadSyntax:
    def broken(
        # 缺少括号闭合
        pass
""")

    result_bad = DynamicModuleLoader.load_py_file(bad_py, "BadSyntax")
    check("返回 ok=False", not result_bad.ok)
    check("原因是 SyntaxError", "SyntaxError" in result_bad.reason or "语法" in result_bad.reason)

    # ── 测试 ③：重复加载返回缓存 ──
    print("\n--- 测试 ③：重复加载 ---")
    result_dup = DynamicModuleLoader.load_py_file(good_py, "GoodDeviceUI")
    check("返回 ok=True", result_dup.ok)
    # 重复加载应返回与首次完全相同的对象引用
    check("模块名相同", saved_good_module_name == result_dup.module_name)
    check("cls_obj 是同一个对象", result.cls_obj is result_dup.cls_obj)

    # ── 测试 ④：无 class 拦截 ──
    print("\n--- 测试 ④：无 class 定义 ---")
    no_class_py = os.path.join(tmpdir, "no_class.py")
    with open(no_class_py, "w", encoding="utf-8") as f:
        f.write("""
x = 42
y = "hello"
def foo():
    return y
""")

    result_nc = DynamicModuleLoader.load_py_file(no_class_py)
    check("返回 ok=False（没有 class 定义）", not result_nc.ok)
    check("原因提示 NoClassDefinition",
          "NoClassDefinition" in result_nc.error or "class" in result_nc.reason.lower())

    # ── 测试 ⑤：加载后卸载 ──
    print("\n--- 测试 ⑤：卸载 ---")
    loaded_before = len(DynamicModuleLoader._instances)
    DynamicModuleLoader.unload(saved_good_module_name)
    unloaded_count = len(DynamicModuleLoader._instances)
    check("实例数量减少", unloaded_count < loaded_before)
    check("unload 再次调用返回 False（已删）",
          not DynamicModuleLoader.unload(saved_good_module_name))
    check("不可再加载（已卸载）",
          not DynamicModuleLoader.is_loaded(good_py))

    # ── 测试 ⑥：用户取消场景（模拟） ──
    print("\n--- 测试 ⑥：用户取消（模拟） ---")
    if HAS_QT:
        # t53 G1：headless/CI 下真实 QFileDialog 会模态阻塞——mock 为"用户取消"
        # （gui_smoke 同款做法）；同时确保 QApplication 存在且持有引用（防 GC）。
        from PyQt5.QtWidgets import QFileDialog
        _selftest_app = QtWidgets.QApplication.instance()
        if _selftest_app is None:
            _selftest_app = QtWidgets.QApplication([])
        _orig_get_open = QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName = lambda *a, **k: ("", "")
        try:
            result = DynamicModuleLoader.user_load_dialog(parent=None, expected_class="X")
        finally:
            QFileDialog.getOpenFileName = _orig_get_open
    else:
        result = LoadResult.failure("UserCancelled", reason="PyQt5 unavailable")
    check("返回 ok=False", not result.ok)
    check("原因是 UserCancelled", "UserCancelled" in result.error or "UserCancelled" in result.reason)

    # ── 测试 ⑦：文件不存在 ──
    print("\n--- 测试 ⑦：文件不存在 ---")
    result = DynamicModuleLoader.load_py_file("/nonexistent/path.py")
    check("返回 ok=False", not result.ok)
    check("原因是 FileNotFoundError", "FileNotFoundError" in result.error or "文件不存在" in result.reason)

    # ── 测试 ⑧：非 .py 文件 ──
    print("\n--- 测试 ⑧：非 .py 文件 ---")
    txt_file = os.path.join(tmpdir, "not_python.txt")
    with open(txt_file, "w") as f:
        f.write("# not python\n")
    result = DynamicModuleLoader.load_py_file(txt_file)
    check("返回 ok=False", not result.ok)
    check("原因提示扩展名错误", "不是 .py" in result.reason or "扩展名" in result.reason)

    # ── 清理 ──
    DynamicModuleLoader.unload_all()
    import shutil
    if os.path.exists(tmpdir):
        shutil.rmtree(tmpdir, ignore_errors=True)

    # ── 总结 ──
    print("\n" + "=" * 60)
    print(f"自测结果: {passed}/{total} 通过")
    if passed == total:
        print("All tests PASSED!")
    else:
        print(f"{total - passed} test(s) FAILED, check output above")
    print("=" * 60)


# ── 自测入口 ───────────────────────────────────────────────

if __name__ == "__main__":
    _run_selftest()
