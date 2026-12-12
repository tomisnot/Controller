"""IQ vector signal generator capability profile (virtual backend)."""
from .sim import VirtualBackend, DRIVER_VERSION  # noqa: F401

WAVEFORM_PROFILE = {
    "kind": "VSG",
    "channels": ("I", "Q"),
}


def create_backend(spec):
    return VirtualBackend(spec)
