"""CLI entrypoint for CalisthenicsCoach."""

from __future__ import annotations

import argparse
from pathlib import Path

from calisthenics_coach.session import run_live_session
from calisthenics_coach.storage.db import CoachDB
from calisthenics_coach.ui.launchpad import launch_dashboard
from calisthenics_coach.ui.replay import ReplayInspector


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="calisthenics-coach", description="Local calisthenics form & rep coach")
    parser.add_argument("--db", type=Path, default=None, help="Path to SQLite database")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("ui", help="Open the Precision Athletic Biomechanics Launchpad")

    p_run = sub.add_parser("run", help="Start a live webcam or video-file coaching session")
    p_run.add_argument("--exercise", choices=["pushup", "pullup"], required=True)
    p_run.add_argument("--mode", choices=["strict", "variation"], default="strict")
    p_run.add_argument("--video", type=str, default=None, help="Optional video file path (defaults to webcam 0)")
    p_run.add_argument("--target", type=int, default=20)
    p_run.add_argument("--model-tier", choices=["lite", "full", "heavy"], default="full")
    p_run.add_argument("--countdown", action="store_true", help="Enable 2s countdown after posture lock")
    p_run.add_argument("--debug", action="store_true", help="Print live angle/stage diagnostics to terminal")
    p_run.add_argument("--no-audio", action="store_true")

    sub.add_parser("selftest", help="Verify 3D BlazePose backend and dual-signal rep counting")

    sub.add_parser("history", help="List saved sets from local SQLite DB")

    p_rep = sub.add_parser("replay", help="Open stick-figure replay inspector for a saved set")
    p_rep.add_argument("--set-id", type=int, required=True)

    p_exp = sub.add_parser("export", help="Export a saved set to CSV or JSON")
    p_exp.add_argument("--set-id", type=int, required=True)
    p_exp.add_argument("--format", choices=["csv", "json"], default="csv")
    p_exp.add_argument("--output", type=Path, required=True)

    args = parser.parse_args(argv)
    db = CoachDB(args.db)

    try:
        if args.command == "ui":
            launch_dashboard(db)
        elif args.command == "run":
            src: str | int = args.video if args.video else 0
            set_id = run_live_session(
                exercise=args.exercise,
                mode=args.mode,
                video_source=src,
                db=db,
                target_reps=args.target,
                audio_enabled=not args.no_audio,
                model_tier=args.model_tier,
                instant=not args.countdown,
                debug=args.debug,
            )
            if set_id is not None:
                print(f"Saved set #{set_id} to {db.db_path}")
        elif args.command == "selftest":
            from calisthenics_coach.core.pose import PoseEstimator
            import numpy as np

            est = PoseEstimator(model_tier="full")
            est.start()
            est.process_frame(np.zeros((480, 640, 3), dtype=np.uint8), 1.0)
            print(f"Backend OK: {est._backend} | model_tier={est.model_tier} | file={est._model_path}")
            est.close()
        elif args.command == "history":
            for s in db.list_sets():
                print(
                    f"#{s['id']} | {s['started_at']} | {s['exercise'].upper()} ({s['mode']}) | "
                    f"valid={s['valid_reps']} rejected={s['rejected_reps']} drift={s['fatigue_drift_pct']:+.1f}%"
                )
        elif args.command == "replay":
            data = db.get_set(args.set_id)
            if not data:
                print(f"Set #{args.set_id} not found.")
                return 1
            ReplayInspector(data).run_window(db=db)
        elif args.command == "export":
            if args.format == "csv":
                db.export_csv(args.set_id, args.output)
            else:
                db.export_json(args.set_id, args.output)
            print(f"Exported set #{args.set_id} to {args.output}")
    finally:
        db.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
