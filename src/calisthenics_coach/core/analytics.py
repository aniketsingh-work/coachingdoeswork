"""Biomechanical KPIs and fatigue-drift analytics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence


def compute_fatigue_drift(values: Sequence[float]) -> float:
    """Return percentage drift between the first 2 reps and last 2 reps (positive = degradation)."""
    if len(values) < 4:
        return 0.0
    baseline = sum(values[:2]) / 2.0
    tail = sum(values[-2:]) / 2.0
    if abs(baseline) < 1e-6:
        return 0.0
    return round(((tail - baseline) / abs(baseline)) * 100.0, 2)


def compute_kpis(
    sets_rows: Sequence[Mapping[str, Any]],
    now: datetime | None = None,
    daily_goal: int = 50,
) -> dict[str, Any]:
    """Compute Launchpad KPI cards from stored workout/set records."""
    ref = now or datetime.now(timezone.utc)
    week_start = ref - timedelta(days=7)
    prev_week_start = ref - timedelta(days=14)

    weekly_volume = 0
    prev_weekly_volume = 0
    total_valid = 0
    total_rejected = 0
    daily_totals: dict[str, int] = {}

    for row in sets_rows:
        started_raw = row.get("started_at")
        if not started_raw:
            continue
        dt = datetime.fromisoformat(started_raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        valid = int(row.get("valid_reps", 0))
        rejected = int(row.get("rejected_reps", 0))
        reps_sum = valid + rejected

        total_valid += valid
        total_rejected += rejected

        day_key = dt.date().isoformat()
        daily_totals[day_key] = daily_totals.get(day_key, 0) + valid

        if dt >= week_start:
            weekly_volume += valid
        elif dt >= prev_week_start:
            prev_weekly_volume += valid

    if prev_weekly_volume > 0:
        weekly_delta_pct = round(((weekly_volume - prev_weekly_volume) / prev_weekly_volume) * 100.0, 1)
    else:
        weekly_delta_pct = 100.0 if weekly_volume > 0 else 0.0

    total_attempts = total_valid + total_rejected
    avg_strict_score = round((total_valid / total_attempts) * 100.0, 1) if total_attempts > 0 else 100.0

    # Streak: consecutive days ending today (or yesterday if today not logged yet) >= daily_goal
    streak = 0
    cursor = ref.date()
    if daily_totals.get(cursor.isoformat(), 0) < daily_goal:
        cursor = cursor - timedelta(days=1)
    while daily_totals.get(cursor.isoformat(), 0) >= daily_goal:
        streak += 1
        cursor = cursor - timedelta(days=1)

    return {
        "weekly_volume": weekly_volume,
        "weekly_delta_pct": weekly_delta_pct,
        "avg_strict_score": avg_strict_score,
        "total_valid_reps": total_valid,
        "total_flagged_reps": total_rejected,
        "current_streak_days": streak,
        "daily_goal": daily_goal,
    }
