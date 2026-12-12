"""The ctrl-side driver for one SLM host: link, remote stages and data port.

This is not the SLM hardware driver (that lives in the SLM application, with
CUDA and the display); it is the communication layer that lets the console
treat "SLM + its control host" as one device. No Qt, no panels: the panels are
`slm.py` and are built from the objects this module returns.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

from ctrl.frontends.slm_link import DEFAULT_HOST, DEFAULT_PORT, read_link

SLM_ROOT = Path(os.environ.get("SLM_ROOT", r"D:\code-nosync\实验室控制代码\SLM"))
GROUP = "主控页"


def slm_import(*names):
    """Import from the SLM repository without touching this project's namespace."""
    for entry in (str(SLM_ROOT), str(SLM_ROOT / "src")):
        if entry not in sys.path:
            sys.path.insert(0, entry)
    return [importlib.import_module(name) for name in names]


class SlmHost:
    """One link to the SLM host, plus the remote stages and data port."""

    def __init__(self, host=None, port=None):
        config = read_link()
        self.host_name = str(host if host is not None else config["host"])
        self.port_number = int(port if port is not None else config["port"])
        self.link = None
        self.stages = None       # RemoteStages: what the panels build from
        self.port = None         # RemotePort: data + run
        self.registry = None     # RemoteRegistry: parameters

    def connect(self):
        link_module, source_module = slm_import("service.stage_link", "service.stage_source")
        self.link = link_module.Link(self.host_name, self.port_number, timeout=30)
        self.stages = source_module.RemoteStages(self.link, GROUP)
        port_module = slm_import("service.slm_port")[0]
        self.port = port_module.RemotePort(self.link)
        self.registry = self.port.registry
        return self

    def close(self):
        if self.link is not None:
            try:
                self.link.close()
            except OSError:
                pass
        self.link = self.stages = self.port = self.registry = None
