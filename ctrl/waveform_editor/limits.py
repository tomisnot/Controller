"""What the editor refuses to build, independent of any instrument.

The instrument's real limits belong to its driver: a waveform the editor accepts
may still be rejected when the driver compiles it. These numbers only keep the
interactive editor from building a buffer nobody asked for.
"""

MAX_SAMPLE_RATE = 1e9     # Sa/s
MAX_SAMPLES = 200_000
AMPLITUDE_LIMIT = 1.0     # peak, in the output unit
