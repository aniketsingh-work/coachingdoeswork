"""Local SQLite storage for workouts, sets, per-rep telemetry, and skeleton replay JSON."""

from __future__ import annotations

import csv
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from calisthenics_coach.core.analytics import compute_fatigue_drift
from calisthenics_coach.exercises.base import RepEvent


DEFAULT_DB_PATH = Path.home() / ".calisthenics_coach" / "workouts.db"


class CoachDB:
    """Offline-first SQLite repository with CSV and JSON export."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS workouts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS sets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workout_id INTEGER NOT NULL REFERENCES workouts(id),
                exercise TEXT NOT NULL,
                mode TEXT NOT NULL,
                valid_reps INTEGER NOT NULL,
                rejected_reps INTEGER NOT NULL,
                fatigue_drift_pct REAL NOT NULL DEFAULT 0.0,
                skeleton_json TEXT NOT NULL DEFAULT '[]',
                transcript_json TEXT NOT NULL DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS reps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                set_id INTEGER NOT NULL REFERENCES sets(id),
                rep_index INTEGER NOT NULL,
                is_valid INTEGER NOT NULL,
                rom_peak_angle REAL NOT NULL,
                eccentric_ms INTEGER NOT NULL,
                pause_ms INTEGER NOT NULL,
                concentric_ms INTEGER NOT NULL,
                hip_alignment_angle REAL NOT NULL DEFAULT 180.0,
                lr_elbow_delta REAL NOT NULL DEFAULT 0.0,
                form_flags TEXT NOT NULL DEFAULT '[]'
            );
            """
        )
        self._conn.commit()

    def create_workout(self, notes: str = "", started_at: str | None = None) -> int:
        ts = started_at or datetime.now(timezone.utc).isoformat()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO workouts (started_at, notes) VALUES (?, ?)",
                (ts, notes),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def save_set(
        self,
        workout_id: int,
        exercise: str,
        mode: str,
        reps: Sequence[RepEvent],
        skeleton_keyframes: Sequence[dict[str, Any]] = (),
        transcript: Sequence[dict[str, Any]] = (),
    ) -> int:
        valid_count = sum(1 for r in reps if r.is_valid)
        rejected_count = len(reps) - valid_count
        drift = compute_fatigue_drift([r.rom_peak_angle for r in reps])

        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO sets (
                    workout_id, exercise, mode, valid_reps, rejected_reps,
                    fatigue_drift_pct, skeleton_json, transcript_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    workout_id,
                    exercise,
                    mode,
                    valid_count,
                    rejected_count,
                    drift,
                    json.dumps(list(skeleton_keyframes)),
                    json.dumps(list(transcript)),
                ),
            )
            set_id = int(cur.lastrowid)

            for r in reps:
                self._conn.execute(
                    """
                    INSERT INTO reps (
                        set_id, rep_index, is_valid, rom_peak_angle,
                        eccentric_ms, pause_ms, concentric_ms,
                        hip_alignment_angle, lr_elbow_delta, form_flags
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        set_id,
                        r.rep_index,
                        1 if r.is_valid else 0,
                        r.rom_peak_angle,
                        r.eccentric_ms,
                        r.pause_ms,
                        r.concentric_ms,
                        r.hip_alignment_angle,
                        r.lr_elbow_delta,
                        json.dumps(r.form_flags),
                    ),
                )
            self._conn.commit()
            return set_id

    def list_sets(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT s.id, s.workout_id, w.started_at, s.exercise, s.mode,
                       s.valid_reps, s.rejected_reps, s.fatigue_drift_pct
                FROM sets s
                JOIN workouts w ON w.id = s.workout_id
                ORDER BY s.id DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_set(self, set_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT s.*, w.started_at
                FROM sets s
                JOIN workouts w ON w.id = s.workout_id
                WHERE s.id = ?
                """,
                (set_id,),
            ).fetchone()
            if row is None:
                return None
            data = dict(row)
            data["skeleton_keyframes"] = json.loads(data.pop("skeleton_json") or "[]")
            data["transcript"] = json.loads(data.pop("transcript_json") or "[]")
        data["reps"] = self.get_reps(set_id)
        return data

    def get_reps(self, set_id: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM reps WHERE set_id = ? ORDER BY rep_index ASC",
                (set_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["is_valid"] = bool(d["is_valid"])
            d["form_flags"] = json.loads(d["form_flags"])
            out.append(d)
        return out

    def export_csv(self, set_id: int, output_path: Path | str) -> Path:
        reps = self.get_reps(set_id)
        out = Path(output_path)
        fieldnames = [
            "rep_index",
            "is_valid",
            "rom_peak_angle",
            "eccentric_ms",
            "pause_ms",
            "concentric_ms",
            "hip_alignment_angle",
            "lr_elbow_delta",
            "form_flags",
        ]
        with out.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in reps:
                row = {k: r[k] for k in fieldnames}
                row["form_flags"] = "|".join(r["form_flags"])
                writer.writerow(row)
        return out

    def export_json(self, set_id: int, output_path: Path | str) -> Path:
        data = self.get_set(set_id)
        out = Path(output_path)
        out.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return out
