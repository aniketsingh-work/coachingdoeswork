import test from "node:test";
import assert from "node:assert/strict";

import { computeFatigueDrift, computeKPIs } from "../src/core/analytics.js";
import { LM, computeAngle, detectCameraView } from "../src/core/geometry.js";
import { OneEuroFilter } from "../src/core/one_euro_filter.js";
import { ExerciseMode, SetPhase } from "../src/exercises/base.js";
import { PushUpEvaluator } from "../src/exercises/pushup.js";
import { PullUpEvaluator } from "../src/exercises/pullup.js";
import { LocalCoachStore } from "../src/storage/db.js";

function makePushup(elbowDeg, hipDeg = 180) {
  const s = { x: 0.5, y: 0.4, visibility: 1 };
  const e = { x: 0.5, y: 0.55, visibility: 1 };
  const rad = (elbowDeg * Math.PI) / 180;
  const w = { x: e.x + 0.15 * Math.sin(rad), y: e.y - 0.15 * Math.cos(rad), visibility: 1 };
  const h = { x: 0.7, y: 0.4, visibility: 1 };
  const hRad = ((180 - hipDeg) * Math.PI) / 180;
  const a = { x: h.x + 0.2 * Math.cos(hRad), y: h.y + 0.2 * Math.sin(hRad), visibility: 1 };
  return {
    [LM.LEFT_SHOULDER]: s,
    [LM.LEFT_ELBOW]: e,
    [LM.LEFT_WRIST]: w,
    [LM.LEFT_HIP]: h,
    [LM.LEFT_ANKLE]: a,
  };
}

test("computeAngle and detectCameraView", () => {
  assert.equal(Math.round(computeAngle({ x: 0, y: 1 }, { x: 0, y: 0 }, { x: 1, y: 0 })), 90);
  const side = {
    [LM.LEFT_SHOULDER]: { x: 0.5, y: 0.3 },
    [LM.RIGHT_SHOULDER]: { x: 0.51, y: 0.3 },
    [LM.LEFT_HIP]: { x: 0.5, y: 0.6 },
    [LM.RIGHT_HIP]: { x: 0.51, y: 0.6 },
  };
  assert.equal(detectCameraView(side), "side");
});

test("OneEuroFilter smooths jitter", () => {
  const f = new OneEuroFilter(1.5, 0.5);
  const out = f.filter(0.5, 0.0);
  assert.equal(out, 0.5);
  const next = f.filter(0.54, 0.04);
  assert.ok(next > 0.5 && next < 0.54);
});

test("PushUpEvaluator counts valid rep and rejects hip sag in strict mode", () => {
  const ev = new PushUpEvaluator(ExerciseMode.STRICT, 0.5, 1.0);
  let t = 0;
  while (ev.phase !== SetPhase.ACTIVE) {
    ev.evaluate(makePushup(175, 180), t);
    t += 0.1;
  }
  for (const ang of [170, 130, 85, 80, 120, 165]) {
    t += 0.15;
    ev.evaluate(makePushup(ang, 180), t);
  }
  assert.equal(ev.validReps, 1);

  for (const ang of [170, 130, 85, 80, 120, 165]) {
    t += 0.15;
    ev.evaluate(makePushup(ang, 145), t);
  }
  assert.equal(ev.validReps, 1);
  assert.equal(ev.rejectedReps, 1);
  assert.ok(ev.reps[1].form_flags.includes("HIP_SAG"));
});

test("computeAngle prefers 3D world coordinates and corrects aspect ratio", () => {
  const a = { x: 0, y: 1, wx: 0, wy: 0, wz: 1 };
  const b = { x: 0, y: 0, wx: 0, wy: 0, wz: 0 };
  const c = { x: 0.4, y: 0.6, wx: 1, wy: 0, wz: 0 };
  assert.equal(Math.round(computeAngle(a, b, c, 16 / 9)), 90);
});

test("LocalCoachStore saves sets, exports CSV, and computes KPIs", () => {
  const store = new LocalCoachStore();
  const id = store.saveSet({
    exercise: "pushup",
    mode: "strict",
    reps: [
      { rep_index: 1, is_valid: true, rom_peak_angle: 85, eccentric_ms: 1200, pause_ms: 200, concentric_ms: 800, hip_alignment_angle: 178, lr_elbow_delta: 2, form_flags: [] },
    ],
  });
  const csv = store.toCSV(id);
  assert.ok(csv.includes("85"));
  const kpis = computeKPIs(store.listSets());
  assert.equal(kpis.weekly_volume, 1);
  assert.equal(computeFatigueDrift([80, 80, 96, 96]), 20);
});
