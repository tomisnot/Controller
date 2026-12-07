"""Versioned data contracts for the choreography canvas. No Qt, no drivers.

Everything the canvas shows is one of these objects. The GUI reads projections and
issues commands; it never holds hardware truth. Compile output is a pure function of
the document, so the same document always yields the same plan.
"""

SCHEMA_VERSION = 1

# --- device classes ---------------------------------------------------------- #
SOFTWARE = "software"   # configured once per scan point; never stops on its own
WAVEFORM = "waveform"   # needs generation + upload; a clip has a duration
EDGE = "edge"           # edge-triggered playback (DAQ / delay generator / pulse streamer)
EXTERNAL = "external"   # runs in another program; we only observe
TIMING = "timing"       # a timing controller: it is a *scope*, not a peer device

DEVICE_KINDS = (SOFTWARE, WAVEFORM, EDGE, EXTERNAL, TIMING)

# A timing block is drawn as a band: its own time axis covers ``duration_ns`` of the
# parent's axis, at ``resolution_ns``. The devices it times are laid out inside it.
# Widths in pixels are layout only; they never change what is compiled.
BAND_HEADER = 34
BAND_MIN_WIDTH = 460        # an inset band is never squeezed below this
BAND_INSET_HEIGHT = 54      # room reserved above an inset band for its label
BAND_ROW = 18               # one channel row inside a band
BAND_PAD = 10
BAND_MIN_HEIGHT = 96

# --- how a block's right edge is drawn --------------------------------------- #
END_EXPLICIT = "explicit"      # playback length is known: solid right edge
END_OPEN = "open"              # steady output that never stops: open, fading bar
END_BOUND = "bound"            # right edge is decided by another block's event
END_KINDS = (END_EXPLICIT, END_OPEN, END_BOUND)

# --- link kinds -------------------------------------------------------------- #
LINK_REF = "ref"               # edge-table reference: downstream = upstream + delay
LINK_TRIGGER = "trigger"       # hardware edge chain; read-only
LINK_CONFIG = "config"         # written once per scan point; not a time relation
LINK_KINDS = (LINK_REF, LINK_TRIGGER, LINK_CONFIG)

# --- timeline kinds ----------------------------------------------------------- #
# The canvas and the timeline are two editors over one document. A timeline is
# never stored: it is derived from blocks and links, and edits to it are written
# back to the block that owns the value.
GRID = "grid"          # step grid: channel x step, values are levels or voltages
EDGES = "edges"        # edge table: one edge per channel, absolute or referenced
TIMELINE_KINDS = (GRID, EDGES)

# --- grid cell modes ---------------------------------------------------------- #
CELL_HOLD = "hold"     # keep the previous value for the whole step
CELL_STEP = "step"     # jump at the step boundary
CELL_RAMP = "ramp"     # linear ramp across the step
CELL_MODES = (CELL_HOLD, CELL_STEP, CELL_RAMP)

# --- parameter evidence ------------------------------------------------------- #
# A parameter carries four slots. Display state is derived, never stored.
DRAFT = "draft"
DESIRED = "desired"
SENT = "sent"
CONFIRMED = "confirmed"
OBSERVED = "observed"
SLOTS = (DRAFT, DESIRED, SENT, CONFIRMED, OBSERVED)

# Display states, most urgent first. Colour is a projection of these.
ST_CONFLICT = "conflict"
ST_FAILED = "failed"
ST_DRAFT = "draft"
ST_PENDING = "pending"
ST_MISMATCH = "mismatch"
ST_STALE = "stale"
ST_ACCEPTED = "accepted"
ST_CONFIRMED = "confirmed"
ST_NEUTRAL = "neutral"

DISPLAY_STATES = (ST_CONFLICT, ST_FAILED, ST_DRAFT, ST_PENDING, ST_MISMATCH,
                  ST_STALE, ST_ACCEPTED, ST_CONFIRMED, ST_NEUTRAL)

# --- diagnostic severities ---------------------------------------------------- #
SEV_ERROR = "error"       # physically impossible: refuse, name the device that can do it
SEV_WARNING = "warning"   # possible with a cost: allow, record the real value
SEV_INFO = "info"         # external device we do not control: read-only note

# --- stop policies ------------------------------------------------------------ #
# Both variants are prepared; which one is right is a later decision, not a UI one.
STOP_KEEP = "keep"        # stop the loop only; devices keep their last output
STOP_RELEASE = "release"  # stop each device by its capability and report per device
STOP_POLICIES = (STOP_KEEP, STOP_RELEASE)

STOP_POLICY_TEXT = {
    STOP_KEEP: "只停循环：设备保持最后一次输出（旧版行为）",
    STOP_RELEASE: "逐台停止：按设备能力确认停止并报告结果",
}
STOP_POLICY_SHORT = {STOP_KEEP: "只停循环", STOP_RELEASE: "逐台停止"}

# --- run orchestration -------------------------------------------------------- #
# A plan is what an orchestration policy produces: a scan, a calibration, an
# optimiser. The panel reads it, resolves it against one document revision and
# shows it. The panel never generates points and never decides them.
PREEMPT_PAUSE = "pause"         # hold the run; the operator decides what next
PREEMPT_DISCARD = "discard"     # drop the interrupted point
PREEMPT_RERUN = "rerun"         # run that point again after the interruption
PREEMPT_POLICIES = (PREEMPT_PAUSE, PREEMPT_DISCARD, PREEMPT_RERUN)
PREEMPT_TEXT = {
    PREEMPT_PAUSE: "被打断时暂停，等人决定",
    PREEMPT_DISCARD: "被打断时放弃当前点",
    PREEMPT_RERUN: "被打断的点事后重跑",
}

# What we can know about a follower's readiness before the run starts.
GATE_REPORTS = "reports"        # has a status source: readiness can be known
GATE_SILENT = "silent"          # no status source: readiness stays unknown
GATE_UNKNOWN = "unknown"        # the execution layer has not said which it is

# --- run moments: what the operator sees, decided by the run ------------------ #
MOMENT_IDLE = "idle"
MOMENT_PREPARING = "preparing"
MOMENT_PLAYING = "playing"
MOMENT_BETWEEN = "between"
MOMENTS = (MOMENT_IDLE, MOMENT_PREPARING, MOMENT_PLAYING, MOMENT_BETWEEN)

# --- stop button states ------------------------------------------------------- #
STOP_DISABLED = "disabled"
STOP_READY = "ready"
STOP_REQUESTED = "requested"
STOP_DONE = "done"

# --- per-device outcome after a stop ------------------------------------------ #
OUTCOME_UNCONFIRMED = "unconfirmed"   # nothing reported yet: never show as stopped
OUTCOME_SELF = "self"                 # stopped by itself (finite burst played out)
OUTCOME_FINAL = "final"               # returned to its declared final state
OUTCOME_HOLDING = "holding"           # keeps its last output
OUTCOME_NOT_OURS = "not_ours"         # runs in another program; we cannot stop it
OUTCOME_KINDS = (OUTCOME_UNCONFIRMED, OUTCOME_SELF, OUTCOME_FINAL,
                 OUTCOME_HOLDING, OUTCOME_NOT_OURS)
OUTCOME_TEXT = {
    OUTCOME_UNCONFIRMED: "未确认",
    OUTCOME_SELF: "已自停",
    OUTCOME_FINAL: "已回末态",
    OUTCOME_HOLDING: "保持输出",
    OUTCOME_NOT_OURS: "不归本软件管",
}

# --- canvas geometry ---------------------------------------------------------- #
# Blocks are placed freely. ``x`` is the start time on the background axis; ``y`` is
# a free position the user chooses. Neither is a lane and neither is compiled.
GRID_SNAP = 12          # px; free placement snaps to this so blocks line up by hand
DEFAULT_BLOCK_WIDTH = 360
MIN_BLOCK_WIDTH = 240
BLOCK_HEADER = 30
PARAM_ROW = 22
PARAM_COLUMNS = 2       # a block lays its parameters out in this many columns
NESTED_AXIS_HEIGHT = 34


class CanvasError(ValueError):
    """A rejected edit. The document is never left half-updated."""

    def __init__(self, message, path=""):
        super().__init__(message)
        self.path = path
