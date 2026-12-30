/**
 * Browser-local persistence (localStorage / memory fallback for Node tests) + CSV/JSON export.
 */
import { computeFatigueDrift } from "../core/analytics.js";

const STORAGE_KEY = "calisthenics_coach_sets_v1";

export class LocalCoachStore {
  constructor(storage = null) {
    this._storage = storage || (typeof globalThis !== "undefined" && globalThis.localStorage ? globalThis.localStorage : null);
    this._memory = [];
  }

  _readAll() {
    if (!this._storage) return this._memory;
    try {
      return JSON.parse(this._storage.getItem(STORAGE_KEY) || "[]");
    } catch {
      return [];
    }
  }

  _writeAll(rows) {
    if (!this._storage) {
      this._memory = rows;
      return;
    }
    this._storage.setItem(STORAGE_KEY, JSON.stringify(rows));
  }

  saveSet({ exercise, mode, reps, skeletonKeyframes = [], transcript = [], startedAt = null }) {
    const rows = this._readAll();
    const nextId = rows.length ? Math.max(...rows.map((r) => r.id)) + 1 : 1;
    const validReps = reps.filter((r) => r.is_valid).length;
    const rejectedReps = reps.length - validReps;
    const drift = computeFatigueDrift(reps.map((r) => r.rom_peak_angle));

    const record = {
      id: nextId,
      started_at: startedAt || new Date().toISOString(),
      exercise,
      mode,
      valid_reps: validReps,
      rejected_reps: rejectedReps,
      fatigue_drift_pct: drift,
      reps,
      skeleton_keyframes: skeletonKeyframes,
      transcript,
    };
    rows.unshift(record);
    this._writeAll(rows);
    return nextId;
  }

  listSets() {
    return this._readAll();
  }

  getSet(setId) {
    return this._readAll().find((s) => s.id === Number(setId)) || null;
  }

  toCSV(setId) {
    const s = this.getSet(setId);
    if (!s) return "";
    const header = "rep_index,is_valid,rom_peak_angle,eccentric_ms,pause_ms,concentric_ms,hip_alignment_angle,lr_elbow_delta,form_flags";
    const lines = s.reps.map((r) =>
      [
        r.rep_index,
        r.is_valid,
        r.rom_peak_angle,
        r.eccentric_ms,
        r.pause_ms,
        r.concentric_ms,
        r.hip_alignment_angle,
        r.lr_elbow_delta,
        (r.form_flags || []).join("|"),
      ].join(",")
    );
    return [header, ...lines].join("\n");
  }
}
