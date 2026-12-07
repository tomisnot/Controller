"""Choreography canvas: one document, one canvas, one compile.

The GUI is a projection of :mod:`ctrl.workspace.document`. Importing this package
creates no QApplication and touches no hardware; the window is built on demand.
"""

from .contracts import (
    CELL_MODES, CanvasError, DEVICE_KINDS, EDGES, END_KINDS, GRID, STOP_POLICIES,
    STOP_POLICY_TEXT, SCHEMA_VERSION, TIMELINE_KINDS, TIMING,
)
from .document import Block, CanvasDocument, Channel, Parameter
from .evidence import display_state
from .compile import compile_document
from .plan import Axis, Plan, parse_path, resolve_plan
from .runstate import Outcome, RunState

__all__ = [
    "Block", "CanvasDocument", "CanvasError", "Channel", "Parameter",
    "CELL_MODES", "DEVICE_KINDS", "EDGES", "END_KINDS", "GRID", "TIMING",
    "STOP_POLICIES", "STOP_POLICY_TEXT", "SCHEMA_VERSION", "TIMELINE_KINDS",
    "Axis", "Outcome", "Plan", "RunState", "compile_document", "display_state",
    "parse_path", "resolve_plan",
]


def open_window(document=None, parent=None):
    """Build the main window. The caller owns the QApplication."""
    from .gui.window import CanvasWindow
    return CanvasWindow(document, parent=parent)
