"""Tests for PushUpEvaluator state machine, hands-free start, and form rules."""

import math

from calisthenics_coach.core.geometry import (
    LEFT_ANKLE,
    LEFT_ELBOW,
    LEFT_HIP,
    LEFT_SHOULDER,
    LEFT_WRIST,
    RIGHT_ANKLE,
    RIGHT_ELBOW,
    RIGHT_HIP,
    RIGHT_SHOULDER,
    RIGHT_WRIST,
    Landmark,
)
from calisthenics_coach.exercises.base import ExerciseMode, SetPhase
from calisthenics_coach.exercises.pushup import PushUpEvaluator


def _make_pushup_landmarks(elbow_deg: float, hip_deg: float = 180.0) -> dict[int, Landmark]:
    """Synthesize a side-view push-up skeleton with exact elbow and hip angles."""
    shoulder = Landmark(0.5, 0.4)
    elbow = Landmark(0.5, 0.55)
    rad = math.radians(elbow_deg)
    # Vector from elbow to shoulder is (0, -0.15); rotate by elbow_deg to place wrist
    wx = elbow.x + 0.15 * math.sin(rad)
    wy = elbow.y - 0.15 * math.cos(rad)
    wrist = Landmark(wx, wy)

    hip = Landmark(0.7, 0.4)
    hip_rad = math.radians(180.0 - hip_deg)
    ankle = Landmark(hip.x + 0.2 * math.cos(hip_rad), hip.y + 0.2 * math.sin(hip_rad))

    return {
        LEFT_SHOULDER: shoulder,
        LEFT_ELBOW: elbow,
        LEFT_WRIST: wrist,
        LEFT_HIP: hip,
        LEFT_ANKLE: ankle,
        RIGHT_SHOULDER: Landmark(shoulder.x, shoulder.y, visibility=0.2),
        RIGHT_ELBOW: Landmark(elbow.x, elbow.y, visibility=0.2),
        RIGHT_WRIST: Landmark(wrist.x, wrist.y, visibility=0.2),
        RIGHT_HIP: Landmark(hip.x, hip.y, visibility=0.2),
        RIGHT_ANKLE: Landmark(ankle.x, ankle.y, visibility=0.2),
    }


def _activate(ev: PushUpEvaluator) -> float:
    t = 0.0
    for _ in range(100):
        ev.evaluate(_make_pushup_landmarks(175.0, 180.0), t)
        if ev.phase == SetPhase.ACTIVE:
            return t
        t += 0.1
    raise AssertionError("Evaluator never reached ACTIVE phase")


def test_pushup_strict_valid_and_hip_sag_rejection() -> None:
    ev = PushUpEvaluator(mode=ExerciseMode.STRICT, hold_confirm_sec=0.5, countdown_sec=1.0)
    t = _activate(ev)

    # Rep 1: clean 175 -> 80 -> 175
    for ang in (170, 130, 85, 80, 120, 165):
        t += 0.15
        ev.evaluate(_make_pushup_landmarks(ang, 180.0), t)
    assert ev.valid_reps == 1
    assert ev.rejected_reps == 0

    # Rep 2: hip sag (145 deg) in STRICT mode -> rejected
    for ang in (170, 130, 85, 80, 120, 165):
        t += 0.15
        ev.evaluate(_make_pushup_landmarks(ang, 145.0), t)
    assert ev.valid_reps == 1
    assert ev.rejected_reps == 1
    assert "HIP_SAG" in ev.reps[-1].form_flags


def test_pushup_variation_counts_hip_sag_with_flag() -> None:
    ev = PushUpEvaluator(mode=ExerciseMode.VARIATION, hold_confirm_sec=0.5, countdown_sec=1.0)
    t = _activate(ev)
    for ang in (170, 130, 95, 130, 165):
        t += 0.15
        ev.evaluate(_make_pushup_landmarks(ang, 145.0), t)
    assert ev.valid_reps == 1
    assert "HIP_SAG" in ev.reps[-1].form_flags


def test_pushup_shallow_rep_rejected() -> None:
    ev = PushUpEvaluator(mode=ExerciseMode.STRICT, hold_confirm_sec=0.5, countdown_sec=1.0)
    t = _activate(ev)
    for ang in (170, 130, 115, 140, 165):
        t += 0.15
        ev.evaluate(_make_pushup_landmarks(ang, 180.0), t)
    assert ev.valid_reps == 0
    assert ev.rejected_reps == 1
    assert "SHALLOW_DEPTH" in ev.reps[-1].form_flags


def test_pushup_front_view_counts_via_vertical_drop() -> None:
    """Front-facing push-ups foreshorten elbow angle, so shoulder vertical drop must count the rep."""
    ev = PushUpEvaluator(mode=ExerciseMode.STRICT, hold_confirm_sec=0.3, countdown_sec=0.0)

    def _front(sy: float, elbow_deg: float) -> dict[int, Landmark]:
        lms = _make_pushup_landmarks(elbow_deg, 180.0)
        # Spread shoulders wide so detect_camera_view classifies as front_45
        lms[LEFT_SHOULDER] = Landmark(0.35, sy, visibility=0.9)
        lms[RIGHT_SHOULDER] = Landmark(0.65, sy, visibility=0.9)
        lms[LEFT_ELBOW] = Landmark(0.32, sy + 0.14, visibility=0.9)
        lms[RIGHT_ELBOW] = Landmark(0.68, sy + 0.14, visibility=0.9)
        lms[LEFT_WRIST] = Landmark(0.30, 0.70, visibility=0.9)
        lms[RIGHT_WRIST] = Landmark(0.70, 0.70, visibility=0.9)
        lms[LEFT_HIP] = Landmark(0.42, sy + 0.25, visibility=0.9)
        lms[RIGHT_HIP] = Landmark(0.58, sy + 0.25, visibility=0.9)
        return lms

    t = 0.0
    for _ in range(8):
        ev.evaluate(_front(0.35, 165.0), t)
        t += 0.1
    assert ev.phase == SetPhase.ACTIVE

    # Drop shoulder strongly (0.35 -> 0.50 -> 0.35) even with moderate elbow bend
    for sy in (0.38, 0.44, 0.50, 0.42, 0.35):
        ev.evaluate(_front(sy, 125.0), t)
        t += 0.15
    assert ev.valid_reps == 1
