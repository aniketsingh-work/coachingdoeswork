"""Shared state machine, types, and hands-free start logic for exercises."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

from calisthenics_coach.core.geometry import Landmark


class ExerciseMode(str, Enum):
    STRICT = "strict"
    VARIATION = "variation"


class SetPhase(str, Enum):
    FRAMING = "FRAMING"
    HOLD_CONFIRM = "HOLD_CONFIRM"
    COUNTDOWN = "COUNTDOWN"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"


class RepStage(str, Enum):
    TOP_READY = "TOP_READY"
    DESCENDING = "DESCENDING"
    BOTTOM_HOLD = "BOTTOM_HOLD"
    ASCENDING = "ASCENDING"


@dataclass
class RepEvent:
    """Telemetry emitted when a repetition completes."""

    rep_index: int
    is_valid: bool
    rom_peak_angle: float
    eccentric_ms: int
    pause_ms: int
    concentric_ms: int
    form_flags: list[str] = field(default_factory=list)
    hip_alignment_angle: float = 180.0
    lr_elbow_delta: float = 0.0
    timestamp: float = 0.0


@dataclass
class FrameEvaluation:
    """Per-frame snapshot returned by an exercise evaluator for HUD & audio."""

    phase: SetPhase
    rep_stage: RepStage
    valid_reps: int
    rejected_reps: int
    camera_view: Literal["side", "front_45"]
    countdown_remaining: float
    primary_angle: float
    hip_alignment_angle: float
    lr_elbow_delta: float
    active_flags: list[str] = field(default_factory=list)
    framing_hint: str = ""
    completed_rep: RepEvent | None = None


class BaseExerciseEvaluator:
    """Base class providing hands-free start (posture lock -> 3-2-1 countdown) and rep tracking."""

    def __init__(
        self,
        mode: ExerciseMode = ExerciseMode.STRICT,
        hold_confirm_sec: float = 0.4,
        countdown_sec: float = 1.5,
    ) -> None:
        self.mode = mode
        self.hold_confirm_sec = hold_confirm_sec
        self.countdown_sec = countdown_sec

        self.phase: SetPhase = SetPhase.FRAMING
        self.rep_stage: RepStage = RepStage.TOP_READY
        self.valid_reps: int = 0
        self.rejected_reps: int = 0
        self.reps: list[RepEvent] = []

        self._hold_start_ts: float | None = None
        self._countdown_start_ts: float | None = None
        self._missing_frames: int = 0

    def force_start(self) -> None:
        self.phase = SetPhase.ACTIVE
        self.rep_stage = RepStage.TOP_READY
        self._hold_start_ts = None
        self._countdown_start_ts = None
        self._missing_frames = 0

    def toggle_mode(self) -> ExerciseMode:
        self.mode = ExerciseMode.VARIATION if self.mode == ExerciseMode.STRICT else ExerciseMode.STRICT
        return self.mode

    def adjust_reps(self, delta: int) -> None:
        self.valid_reps = max(0, self.valid_reps + delta)

    def _update_hands_free_start(self, is_framed: bool, in_start_posture: bool, t: float) -> float:
        """Advance FRAMING -> HOLD_CONFIRM -> COUNTDOWN -> ACTIVE; returns countdown seconds left."""
        if self.phase in (SetPhase.ACTIVE, SetPhase.PAUSED):
            return 0.0

        if not is_framed:
            self._missing_frames += 1
            if self._missing_frames > 10:
                self.phase = SetPhase.FRAMING
                self._hold_start_ts = None
                self._countdown_start_ts = None
            return 0.0
        self._missing_frames = 0

        if self.phase == SetPhase.FRAMING:
            if in_start_posture:
                self.phase = SetPhase.HOLD_CONFIRM
                self._hold_start_ts = t
            return 0.0

        if self.phase == SetPhase.HOLD_CONFIRM:
            if not in_start_posture:
                self.phase = SetPhase.FRAMING
                self._hold_start_ts = None
                return 0.0
            if self._hold_start_ts is not None and (t - self._hold_start_ts) >= self.hold_confirm_sec:
                self.phase = SetPhase.COUNTDOWN
                self._countdown_start_ts = t
                return self.countdown_sec
            return 0.0

        if self.phase == SetPhase.COUNTDOWN:
            assert self._countdown_start_ts is not None
            elapsed = t - self._countdown_start_ts
            remaining = max(0.0, self.countdown_sec - elapsed)
            if remaining <= 0.0:
                self.phase = SetPhase.ACTIVE
                self.rep_stage = RepStage.TOP_READY
                return 0.0
            return remaining

        return 0.0

    def evaluate(self, landmarks: dict[int, Landmark] | None, t: float) -> FrameEvaluation:
        raise NotImplementedError
