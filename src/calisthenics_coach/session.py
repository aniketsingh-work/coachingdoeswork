"""Live CV coaching session runner shared by CLI and Launchpad."""

from __future__ import annotations

import time
from typing import Any

import cv2  # type: ignore

from calisthenics_coach.audio.coach import AudioCoach
from calisthenics_coach.core.geometry import Landmark
from calisthenics_coach.core.pose import PoseEstimator
from calisthenics_coach.exercises.base import ExerciseMode, SetPhase
from calisthenics_coach.exercises.pullup import PullUpEvaluator
from calisthenics_coach.exercises.pushup import PushUpEvaluator
from calisthenics_coach.storage.db import CoachDB
from calisthenics_coach.ui.hud import LiveHUDRenderer


def run_live_session(
    exercise: str = "pushup",
    mode: str = "strict",
    video_source: str | int = 0,
    db: CoachDB | None = None,
    target_reps: int = 20,
    audio_enabled: bool = True,
    model_tier: str = "full",
    instant: bool = True,
    debug: bool = False,
) -> int | None:
    """Run real-time camera/video coaching session and persist telemetry to SQLite."""
    ex_mode = ExerciseMode(mode.lower())
    cd = 0.0 if instant else 2.0
    evaluator = (
        PushUpEvaluator(mode=ex_mode, countdown_sec=cd)
        if exercise == "pushup"
        else PullUpEvaluator(mode=ex_mode, countdown_sec=cd)
    )
    pose = PoseEstimator(target_fps=24.0, model_tier=model_tier)
    coach = AudioCoach(enabled=audio_enabled)
    hud = LiveHUDRenderer(target_reps=target_reps)

    cap = cv2.VideoCapture(video_source)
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open video source: {video_source}")

    coach.start()
    pose.start()
    skeleton_keyframes: list[dict[str, Any]] = []
    prev_phase = evaluator.phase
    last_tick_sec = -1
    paused = False
    show_skeleton = True
    start_ts = time.monotonic()
    prev_frame_ts = start_ts
    live_fps = 24.0
    landmarks = None
    ev = evaluator.evaluate(None, t=start_ts)
    last_dbg_ts = 0.0

    win = "CalisthenicsCoach - Live Console"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(win, 1280, 720)
    stop_requested = False

    def _on_mouse(event: int, x: int, y: int, _flags: int, _param: Any) -> None:
        nonlocal stop_requested
        # Clickable STOP & SAVE button in bottom-right of HUD (x: 914..1262, y: 676..708)
        if event == cv2.EVENT_LBUTTONDOWN and x >= 914 and y >= 676:
            stop_requested = True

    cv2.setMouseCallback(win, _on_mouse)

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break

            now = time.monotonic()
            elapsed = now - start_ts
            dt_frame = max(now - prev_frame_ts, 1e-4)
            prev_frame_ts = now
            live_fps = 0.85 * live_fps + 0.15 * min(60.0, 1.0 / dt_frame)

            if not paused:
                landmarks = pose.process_frame(frame, timestamp=now)
                h_f, w_f = frame.shape[:2]
                aspect = (w_f / h_f) if h_f > 0 else 1.0
                ev = evaluator.evaluate(landmarks, t=now, aspect_ratio=aspect)

                # Hands-free phase audio transitions
                if ev.phase != prev_phase:
                    if ev.phase == SetPhase.HOLD_CONFIRM:
                        coach.play_chime("lock")
                    elif ev.phase == SetPhase.ACTIVE:
                        coach.speak("Begin", elapsed_sec=elapsed)
                    prev_phase = ev.phase

                if ev.phase == SetPhase.COUNTDOWN and ev.countdown_remaining > 0:
                    tick = int(ev.countdown_remaining) + 1
                    if tick != last_tick_sec:
                        last_tick_sec = tick
                        coach.play_chime("tick")

                if ev.completed_rep is not None:
                    if ev.completed_rep.is_valid:
                        coach.play_chime("valid")
                        coach.speak(str(ev.valid_reps), elapsed_sec=elapsed)
                    else:
                        coach.play_chime("reject")
                        if ev.completed_rep.form_flags:
                            coach.warn_flag(ev.completed_rep.form_flags[0], now=now)
                elif ev.active_flags and ev.phase == SetPhase.ACTIVE:
                    coach.warn_flag(ev.active_flags[0], now=now)

                if landmarks and ev.phase == SetPhase.ACTIVE:
                    skeleton_keyframes.append(
                        {
                            "t": round(elapsed, 2),
                            "rep_index": len(evaluator.reps) + 1,
                            "flags": ev.active_flags,
                            "landmarks": {str(k): [round(v.x, 4), round(v.y, 4)] for k, v in landmarks.items()},
                        }
                    )
                if debug and (now - last_dbg_ts) >= 0.5:
                    last_dbg_ts = now
                    print(
                        f"[{elapsed:5.1f}s] {ev.phase.value:12s} | {ev.rep_stage.value:11s} | "
                        f"view={ev.camera_view:8s} | elbow={ev.primary_angle:5.1f}° | "
                        f"hip={ev.hip_alignment_angle:5.1f}° | valid={ev.valid_reps} rej={ev.rejected_reps} | "
                        f"flags={ev.active_flags}"
                    )
            else:
                ev.framing_hint = "PAUSED — Press [SPACE] to resume"

            rendered = hud.render(
                frame,
                landmarks,
                ev,
                exercise=exercise,
                mode=evaluator.mode,
                reps_history=evaluator.reps,
                fps=live_fps,
                show_skeleton=show_skeleton,
            )
            cv2.imshow(win, rendered)

            key = cv2.waitKey(1) & 0xFF
            if stop_requested or key in (ord("q"), 27):
                break
            try:
                if cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                    break
            except cv2.error:
                break
            if key == ord("f"):
                evaluator.force_start()
                coach.speak("Begin", elapsed_sec=elapsed)
            elif key == ord("m"):
                new_mode = evaluator.toggle_mode()
                coach.speak(f"{new_mode.value} mode", elapsed_sec=elapsed)
            elif key == ord("r"):
                evaluator.adjust_reps(1)
            elif key == ord(" "):
                paused = not paused
            elif key == ord("s"):
                show_skeleton = not show_skeleton
    finally:
        cap.release()
        cv2.destroyAllWindows()
        pose.close()
        coach.stop()

    if db is not None and (evaluator.reps or evaluator.valid_reps > 0):
        wid = db.create_workout()
        transcript = [{"timestamp_sec": e.timestamp_sec, "text": e.text} for e in coach.transcript_log]
        return db.save_set(
            workout_id=wid,
            exercise=exercise,
            mode=evaluator.mode.value,
            reps=evaluator.reps,
            skeleton_keyframes=skeleton_keyframes[::2],  # downsample ~12 FPS for compact replay
            transcript=transcript,
        )
    return None
