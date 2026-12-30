"""Tests for fatigue drift and Launchpad KPI calculations."""

from datetime import datetime, timedelta, timezone

from calisthenics_coach.core.analytics import compute_fatigue_drift, compute_kpis


def test_compute_fatigue_drift() -> None:
    assert compute_fatigue_drift([85.0, 86.0]) == 0.0
    drift = compute_fatigue_drift([80.0, 80.0, 85.0, 96.0, 96.0])
    assert drift == 20.0


def test_compute_kpis_volume_score_and_streak() -> None:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    rows = [
        {"started_at": now.isoformat(), "valid_reps": 55, "rejected_reps": 5},
        {"started_at": (now - timedelta(days=1)).isoformat(), "valid_reps": 60, "rejected_reps": 0},
        {"started_at": (now - timedelta(days=8)).isoformat(), "valid_reps": 50, "rejected_reps": 0},
    ]
    kpis = compute_kpis(rows, now=now, daily_goal=50)
    assert kpis["weekly_volume"] == 115
    assert kpis["weekly_delta_pct"] == 130.0
    assert kpis["current_streak_days"] == 2
    assert kpis["avg_strict_score"] > 95.0
