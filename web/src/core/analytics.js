/**
 * Biomechanical KPIs and fatigue-drift analytics.
 */
export function computeFatigueDrift(values) {
  if (!values || values.length < 4) return 0.0;
  const baseline = (values[0] + values[1]) / 2.0;
  const tail = (values[values.length - 2] + values[values.length - 1]) / 2.0;
  if (Math.abs(baseline) < 1e-6) return 0.0;
  return Math.round(((tail - baseline) / Math.abs(baseline)) * 10000) / 100;
}

export function computeKPIs(setsRows, now = new Date(), dailyGoal = 50) {
  const weekMs = 7 * 86400 * 1000;
  const weekStart = now.getTime() - weekMs;
  const prevWeekStart = now.getTime() - 2 * weekMs;

  let weeklyVolume = 0;
  let prevWeeklyVolume = 0;
  let totalValid = 0;
  let totalRejected = 0;
  const dailyTotals = new Map();

  for (const row of setsRows) {
    if (!row.started_at) continue;
    const dt = new Date(row.started_at);
    const ts = dt.getTime();
    if (Number.isNaN(ts)) continue;

    const valid = Number(row.valid_reps || 0);
    const rejected = Number(row.rejected_reps || 0);
    totalValid += valid;
    totalRejected += rejected;

    const dayKey = dt.toISOString().slice(0, 10);
    dailyTotals.set(dayKey, (dailyTotals.get(dayKey) || 0) + valid);

    if (ts >= weekStart) weeklyVolume += valid;
    else if (ts >= prevWeekStart) prevWeeklyVolume += valid;
  }

  let weeklyDeltaPct = 0.0;
  if (prevWeeklyVolume > 0) {
    weeklyDeltaPct = Math.round(((weeklyVolume - prevWeeklyVolume) / prevWeeklyVolume) * 1000) / 10;
  } else if (weeklyVolume > 0) {
    weeklyDeltaPct = 100.0;
  }

  const totalAttempts = totalValid + totalRejected;
  const avgStrictScore = totalAttempts > 0 ? Math.round((totalValid / totalAttempts) * 1000) / 10 : 100.0;

  let streak = 0;
  const cursor = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  if ((dailyTotals.get(cursor.toISOString().slice(0, 10)) || 0) < dailyGoal) {
    cursor.setUTCDate(cursor.getUTCDate() - 1);
  }
  while ((dailyTotals.get(cursor.toISOString().slice(0, 10)) || 0) >= dailyGoal) {
    streak += 1;
    cursor.setUTCDate(cursor.getUTCDate() - 1);
  }

  return {
    weekly_volume: weeklyVolume,
    weekly_delta_pct: weeklyDeltaPct,
    avg_strict_score: avgStrictScore,
    total_valid_reps: totalValid,
    total_flagged_reps: totalRejected,
    current_streak_days: streak,
    daily_goal: dailyGoal,
  };
}
