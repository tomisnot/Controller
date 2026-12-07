"""What a run looks like to the panel: moment, lock, stop button, per-device outcome.

Everything here is fed by the execution layer. Nothing decides hardware behaviour.
Unconfirmed outcomes stay unconfirmed, and an unknown moment stays unknown, because
the panel is not allowed to invent facts.

Three things are separate and must stay separate:

* the **moment** is decided by the run (preparing / playing / between);
* the **intent** is chosen by the operator (keep output / release output);
* the **outcome** is reported per device afterwards.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .contracts import (
    CanvasError, MOMENT_BETWEEN, MOMENT_IDLE, MOMENT_PLAYING, MOMENT_PREPARING,
    OUTCOME_KINDS, OUTCOME_TEXT, OUTCOME_UNCONFIRMED, STOP_DISABLED, STOP_DONE,
    STOP_KEEP, STOP_POLICIES, STOP_READY, STOP_REQUESTED,
)

_PHASE_IDLE = "idle"
_PHASE_RUNNING = "running"
_PHASE_FINISHED = "finished"


@dataclass
class Outcome:
    """One device's reported result after a stop. Unconfirmed by default."""

    device: str
    result: str = OUTCOME_UNCONFIRMED
    at: str = ""
    evidence: str = ""

    @property
    def confirmed(self):
        return self.result != OUTCOME_UNCONFIRMED

    @property
    def text(self):
        return OUTCOME_TEXT.get(self.result, self.result)


@dataclass
class RunState:
    """The run as the panel sees it. Fed, never invented."""

    phase: str = _PHASE_IDLE
    moment: str = MOMENT_IDLE
    plan_name: str = ""
    run_id: str = ""
    point_index: int = None            # 1-based, None when not started
    point_total: int = None            # None when the policy decides points
    iteration_index: int = None
    iterations: int = 1
    waiting: tuple = ()                # device names blocking the gate
    waiting_since: str = ""
    stop_requested: bool = False
    stop_intent: str = STOP_KEEP
    outcomes: list = field(default_factory=list)
    frozen_revision: int = 0
    elapsed_ns: float = None            # where playback has reached, reported by the run

    # ------------------------------------------------------------------ state
    @property
    def locked(self):
        """The panel is read-only while a run is live."""
        return self.phase == _PHASE_RUNNING

    @property
    def running(self):
        return self.locked

    def submit(self, *, plan_name, revision, stop_policy=STOP_KEEP,
               point_total=None, iterations=1, run_id=""):
        """Freeze a revision and start a run. The panel locks from here."""
        if self.locked:
            raise CanvasError("已经在运行；先停止再提交新的运行", "run")
        if stop_policy not in STOP_POLICIES:
            raise CanvasError(f"未知的停止意图 {stop_policy}", "stop_policy")
        self.phase = _PHASE_RUNNING
        self.moment = MOMENT_PREPARING
        self.plan_name = plan_name
        self.run_id = run_id
        self.point_index = 1
        self.point_total = point_total
        self.iteration_index = 1
        self.iterations = max(1, int(iterations))
        self.waiting = ()
        self.waiting_since = ""
        self.stop_requested = False
        self.stop_intent = stop_policy
        self.outcomes = []
        self.frozen_revision = int(revision)
        self.elapsed_ns = 0.0
        return self

    def arrive(self, moment, *, point_index=None, iteration_index=None, waiting=None):
        """Take a moment reported by the run."""
        if not self.locked:
            raise CanvasError("没有运行中的实验", "run")
        if moment not in (MOMENT_PREPARING, MOMENT_PLAYING, MOMENT_BETWEEN):
            raise CanvasError(f"未知的运行时机 {moment}", "run")
        self.moment = moment
        if point_index is not None:
            self.point_index = int(point_index)
        if iteration_index is not None:
            self.iteration_index = int(iteration_index)
        if waiting is not None:
            self.waiting = tuple(waiting)
            if not self.waiting:
                self.waiting_since = ""

    def wait_on(self, devices, at=""):
        """Report what the gate is waiting for. Not a decision, just a fact."""
        self.waiting = tuple(devices)
        if devices:
            self.waiting_since = at or self.waiting_since or "刚刚"
        else:
            self.waiting_since = ""

    # ------------------------------------------------------------------- stop
    def request_stop(self, intent=None):
        """Ask the run to stop. How it is phrased is ``stop_hint``'s job."""
        if not self.locked:
            raise CanvasError("没有运行中的实验可以停止", "run")
        if intent is not None:
            if intent not in STOP_POLICIES:
                raise CanvasError(f"未知的停止意图 {intent}", "stop_policy")
            self.stop_intent = intent
        self.stop_requested = True
        return STOP_REQUESTED

    def mount_outcome(self, device, result, at="", evidence=""):
        """Record what the run reported for one device. Stays unconfirmed until then."""
        if result not in OUTCOME_KINDS:
            raise CanvasError(f"未知的停止结局 {result}", "outcome")
        for item in self.outcomes:
            if item.device == device:
                item.result, item.at, item.evidence = result, at, evidence
                return item
        item = Outcome(device=device, result=result, at=at, evidence=evidence)
        self.outcomes.append(item)
        return item

    def expect_stop(self, devices):
        """Create the outcome rows up front so every device is accounted for."""
        known = {item.device for item in self.outcomes}
        for device in devices:
            if device not in known:
                self.outcomes.append(Outcome(device=device))

    def note_stopped(self):
        """The run reported that it is over. Outcomes may still arrive."""
        if not self.locked:
            return self
        self.phase = _PHASE_FINISHED
        self.moment = MOMENT_IDLE
        self.stop_requested = False
        self.waiting = ()
        return self

    def reset(self):
        """Back to idle so the panel can be edited again."""
        self.phase = _PHASE_IDLE
        self.moment = MOMENT_IDLE
        self.point_index = None
        self.point_total = None
        self.iteration_index = None
        self.waiting = ()
        self.waiting_since = ""
        self.stop_requested = False
        self.outcomes = []
        self.plan_name = ""
        self.run_id = ""
        self.elapsed_ns = None
        return self

    # ------------------------------------------------------------------ texts
    def stop_button_state(self):
        if self.phase == _PHASE_IDLE:
            return STOP_DISABLED
        if self.phase == _PHASE_FINISHED:
            return STOP_DONE
        return STOP_REQUESTED if self.stop_requested else STOP_READY

    def moment_label(self):
        if self.phase == _PHASE_IDLE:
            return "未运行"
        if self.phase == _PHASE_FINISHED:
            return "已停"
        text = {
            MOMENT_PREPARING: "准备中",
            MOMENT_PLAYING: "播放中",
            MOMENT_BETWEEN: "点间",
        }.get(self.moment, "运行中")
        if self.point_index is not None and self.moment != MOMENT_BETWEEN:
            text += f" · 第 {self.point_index} 点"
        elif self.point_index is not None:
            text += f" · 第 {self.point_index} 点已完成"
        if self.moment == MOMENT_PREPARING and self.waiting:
            text += f" · 等 {len(self.waiting)} 台"
        return text

    def progress_label(self):
        if self.phase == _PHASE_IDLE:
            return ""
        total = "不定" if self.point_total is None else str(self.point_total)
        text = f"第 {self.point_index or 0} / {total} 点"
        if self.iterations > 1:
            text += f" · 第 {self.iteration_index or 0} / {self.iterations} 次"
        return text

    def stop_hint(self):
        """What the panel must say when a stop is requested but cannot land yet."""
        if not self.stop_requested:
            return ""
        if self.moment == MOMENT_PREPARING:
            return "已请求停止；门控不检查停止标志，要等设备就绪后才生效"
        return "已请求停止；会在下一个检查点生效"

    def lock_reason(self):
        if not self.locked:
            return ""
        return (f"运行中已锁定（{self.moment_label()}）；停止后才能改配置。"
                f"本次运行用的是 r{self.frozen_revision}")
