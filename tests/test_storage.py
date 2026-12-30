"""Tests for local SQLite CoachDB persistence and CSV/JSON export."""

import json
from pathlib import Path

from calisthenics_coach.exercises.base import RepEvent
from calisthenics_coach.storage.db import CoachDB


def test_sqlite_save_query_and_export(tmp_path: Path) -> None:
    db = CoachDB(tmp_path / "test.db")
    try:
        wid = db.create_workout(notes="Morning session")
        reps = [
            RepEvent(1, True, 85.0, 1200, 200, 800, [], 178.0, 2.0),
            RepEvent(2, False, 96.0, 1400, 100, 900, ["HIP_SAG"], 162.0, 3.0),
        ]
        sid = db.save_set(
            wid,
            exercise="pushup",
            mode="strict",
            reps=reps,
            skeleton_keyframes=[{"t": 1.0, "rep_index": 1, "flags": [], "landmarks": {"11": [0.5, 0.4]}}],
            transcript=[{"timestamp_sec": 1.5, "text": "Keep your core tight"}],
        )

        loaded = db.get_set(sid)
        assert loaded is not None
        assert loaded["valid_reps"] == 1
        assert loaded["rejected_reps"] == 1
        assert len(loaded["reps"]) == 2
        assert loaded["reps"][1]["form_flags"] == ["HIP_SAG"]

        csv_path = db.export_csv(sid, tmp_path / "out.csv")
        assert "HIP_SAG" in csv_path.read_text(encoding="utf-8")

        json_path = db.export_json(sid, tmp_path / "out.json")
        parsed = json.loads(json_path.read_text(encoding="utf-8"))
        assert parsed["exercise"] == "pushup"
    finally:
        db.close()
