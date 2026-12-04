"""Standalone waveform definitions and an embeddable Qt editor.

Import ``WaveformEditor`` from this package when a GUI is needed. The model has no Qt
or hardware dependencies.
"""

from .model import DeviceProfile, WaveformResult, default_definition, generate
from .recipe import preset, block, group
from .waveform import Waveform

__all__ = ["DeviceProfile", "Waveform", "WaveformResult", "default_definition", "generate",
           "WaveformEditor", "SpecializedWaveformEditor", "TaskSession", "TaskDefinition",
           "RegistryTaskBindings", "preset", "block", "group"]


def __getattr__(name):
    if name == "SpecializedWaveformEditor":
        from .specialized import SpecializedWaveformEditor
        return SpecializedWaveformEditor
    if name == "TaskSession":
        from .task_session import TaskSession
        return TaskSession
    if name == "TaskDefinition":
        from .tasks import TaskDefinition
        return TaskDefinition
    if name == "RegistryTaskBindings":
        from .task_bindings import RegistryTaskBindings
        return RegistryTaskBindings
    if name == "WaveformEditor":
        from .workbench import WaveformWorkbench
        return WaveformWorkbench
    raise AttributeError(name)
