"""Tests for PullUpEvaluator state machine and kipping/clearance rules."""

import math

from calisthenics_coach.core.geometry import (
    LEFT_ELBOW,
    LEFT_HIP,
    LEFT_SHOULDER,
    LEFT_WRIST,
    RIGHT_ELBOW,
    RIGHT_HIP,
    RIGHT_SHOULDER,
    RIGHT_WRIST,
    Landmark,
)
from calisthenics_coach.exercises.base import ExerciseMode, SetPhase
from calisthenics_coach.exercises.pullup import PullUpEvaluator


def _make_pullup_landmarks(elbow_deg: float, cleared: bool, hip_x: float = 0.5) -> dict[int, Landmark]:
    wrist = Landmark(0.5, 0.2)
    shoulder = Landmark(0.5, 0.22 if cleared else 0.45)
    elbow = Landmark(0.45, 0.32)
    # Place wrist relative to elbow & shoulder to yield desired elbow_deg
    rad = math.radians(elbow_deg)
    sx, sy = shoulder.x - elbow.x, shoulder.y - elbow.y
    # Rotate (sx, sy) by elbow_deg to position wrist vector from elbow
    cos_r, sin_r = math.cos(rad), math.sin(rad)
    wx = elbow.x + (sx * cos_r - sy * sin_r)
    wy = elbow.y + (sx * sin_r + sy * cos_r)
    if cleared:
        # Keep shoulder near wrist_y for bar clearance check
        shoulder = Landmark(0.5, wy + 0.02)
    wrist = Landmark(wx, wy)
    hip = Landmark(hip_x, shoulder.y + 0.25)

    return {
        LEFT_SHOULDER: shoulder,
        LEFT_ELBOW: elbow,
        LEFT_WRIST: wrist,
        LEFT_HIP: hip,
        RIGHT_SHOULDER: Landmark(shoulder.x, shoulder.y, visibility=0.2),
        RIGHT_ELBOW: Landmark(elbow.x, elbow.y, visibility=0.2),
        RIGHT_WRIST: Landmark(wrist.x, wrist.y, visibility=0.2),
        RIGHT_HIP: Landmark(hip.x, hip.y, visibility=0.2),
    }


def _activate(ev: PullUpEvaluator) -> float:
    t = 0.0
    for _ in range(50):
        ev.evaluate(_make_pullup_landmarks(170.0, False), t)
        if ev.phase == SetPhase.ACTIVE:
            return t
        t += 0.1
    raise AssertionError("PullUpEvaluator never reached ACTIVE")


def test_pullup_strict_valid_rep() -> None:
    ev = PullUpEvaluator(mode=ExerciseMode.STRICT, hold_confirm_sec=0.5, countdown_sec=1.0)
    t = _activate(ev)

    seq = [(170, False), (130, False), (65, True), (110, False), (165, False)]
    for ang, clr in seq:
        t += 0.2
        ev.evaluate(_make_pullup_landmarks(ang, clr), t)
    assert ev.valid_reps == 1
    assert ev.rejected_reps == 0


def test_pullup_kipping_sway_rejected_in_strict() -> None:
    ev = PullUpEvaluator(mode=ExerciseMode.STRICT, hold_confirm_sec=0.5, countdown_sec=1.0)
    t = _activate(ev)

    seq = [(170, False, 0.50), (130, False, 0.65), (65, True, 0.50), (110, False, 0.50), (165, False, 0.50)]
    for ang, clr, hx in seq:
        t += 0.2
        ev.evaluate(_make_pullup_landmarks(ang, clr, hip_x=hx), t)
    assert ev.valid_reps == 0
    assert ev.rejected_reps == 1
    assert "KIPPING_SWAY" in ev.reps[-1].form_flags
