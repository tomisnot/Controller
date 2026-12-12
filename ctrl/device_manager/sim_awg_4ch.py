"""Four-channel AWG capability profile (virtual backend)."""
from .sim import VirtualBackend, DRIVER_VERSION  # noqa: F401

WAVEFORM_PROFILE = {
    "kind": "AWG",
    "channels": ("1", "2", "3", "4"),
}


def create_backend(spec):
    return VirtualBackend(spec)
