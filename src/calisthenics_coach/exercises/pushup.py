"""Push-up state machine using dual-signal 3D elbow angle + shoulder displacement."""

from __future__ import annotations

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
    compute_angle,
    detect_camera_view,
    distance_2d,
    pick_visible_side,
)
from calisthenics_coach.exercises.base import (
    BaseExerciseEvaluator,
    ExerciseMode,
    FrameEvaluation,
    RepEvent,
    RepStage,
    SetPhase,
)


class PushUpEvaluator(BaseExerciseEvaluator):
    """Evaluates push-ups from side, 45°, OR front views using 3D angle + vertical drop."""

    MIN_VIS = 0.25
    LOCKOUT_ANGLE = 150.0
    DESCEND_START_ANGLE = 140.0
    STRICT_BOTTOM_ANGLE = 98.0
    VARIATION_BOTTOM_ANGLE = 112.0
    HIP_MIN_ANGLE = 155.0
    # Normalized vertical shoulder drop (fraction of upper-body scale) for front-facing push-ups
    DROP_START_RATIO = 0.12
    DROP_BOTTOM_RATIO = 0.24
    DROP_UP_RATIO = 0.08

    def __init__(
        self,
        mode: ExerciseMode = ExerciseMode.STRICT,
        hold_confirm_sec: float = 0.3,
        countdown_sec: float = 0.0,
    ) -> None:
        super().__init__(mode=mode, hold_confirm_sec=hold_confirm_sec, countdown_sec=countdown_sec)
        self._ecc_start_ts: float | None = None
        self._bottom_start_ts: float | None = None
        self._con_start_ts: float | None = None
        self._ecc_ms: int = 0
        self._pause_ms: int = 0
        self._min_elbow_angle: float = 180.0
        self._min_hip_angle: float = 180.0
        self._top_shoulder_y: float | None = None
        self._rep_flags: set[str] = set()
        self.last_drop_ratio: float = 0.0

    def _side_indices(self, side: str) -> tuple[int, int, int, int, int]:
        if side == "left":
            return LEFT_SHOULDER, LEFT_ELBOW, LEFT_WRIST, LEFT_HIP, LEFT_ANKLE
        return RIGHT_SHOULDER, RIGHT_ELBOW, RIGHT_WRIST, RIGHT_HIP, RIGHT_ANKLE

    def _compute_arm_angle(
        self, landmarks: dict[int, Landmark], side: str, view: str, aspect_ratio: float
    ) -> tuple[float, float]:
        """Return (effective_elbow_angle, lr_delta). Averages both arms in front_45 when visible."""
        s_i, e_i, w_i, _, _ = self._side_indices(side)
        primary = compute_angle(landmarks[s_i], landmarks[e_i], landmarks[w_i], aspect_ratio)

        opp_side = "right" if side == "left" else "left"
        os_i, oe_i, ow_i, _, _ = self._side_indices(opp_side)
        opp_ok = all(i in landmarks and landmarks[i].visibility >= self.MIN_VIS for i in (os_i, oe_i, ow_i))
        if view == "front_45" and opp_ok:
            opp_angle = compute_angle(landmarks[os_i], landmarks[oe_i], landmarks[ow_i], aspect_ratio)
            return (primary + opp_angle) * 0.5, abs(primary - opp_angle)
        return primary, 0.0

    def evaluate(
        self,
        landmarks: dict[int, Landmark] | None,
        t: float,
        aspect_ratio: float = 1.0,
    ) -> FrameEvaluation:
        if not landmarks:
            countdown = self._update_hands_free_start(False, False, t)
            return FrameEvaluation(
                phase=self.phase,
                rep_stage=self.rep_stage,
                valid_reps=self.valid_reps,
                rejected_reps=self.rejected_reps,
                camera_view="side",
                countdown_remaining=countdown,
                primary_angle=180.0,
                hip_alignment_angle=180.0,
                lr_elbow_delta=0.0,
                framing_hint="Step into camera view",
            )

        view = detect_camera_view(landmarks)
        side = pick_visible_side(landmarks)
        s_i, e_i, w_i, h_i, a_i = self._side_indices(side)
        arm_framed = all(i in landmarks and landmarks[i].visibility >= self.MIN_VIS for i in (s_i, e_i, w_i))

        if not arm_framed:
            countdown = self._update_hands_free_start(False, False, t)
            return FrameEvaluation(
                phase=self.phase,
                rep_stage=self.rep_stage,
                valid_reps=self.valid_reps,
                rejected_reps=self.rejected_reps,
                camera_view=view,
                countdown_remaining=countdown,
                primary_angle=180.0,
                hip_alignment_angle=180.0,
                lr_elbow_delta=0.0,
                framing_hint="Keep shoulder, elbow, and wrist visible",
            )

        elbow_angle, lr_delta = self._compute_arm_angle(landmarks, side, view, aspect_ratio)
        has_hip_ankle = (
            h_i in landmarks
            and a_i in landmarks
            and landmarks[h_i].visibility >= self.MIN_VIS
            and landmarks[a_i].visibility >= self.MIN_VIS
        )
        hip_angle = (
            compute_angle(landmarks[s_i], landmarks[h_i], landmarks[a_i], aspect_ratio)
            if has_hip_ankle
            else 180.0
        )

        # Secondary signal: vertical shoulder drop relative to top plank (robust for front-facing push-ups)
        shoulder = landmarks[s_i]
        elbow = landmarks[e_i]
        wrist = landmarks[w_i]
        arm_scale = max(distance_2d(shoulder, elbow) + distance_2d(elbow, wrist), 0.15)
        if self._top_shoulder_y is None or elbow_angle >= self.LOCKOUT_ANGLE:
            if self._top_shoulder_y is None:
                self._top_shoulder_y = shoulder.y
            else:
                # Slowly track highest shoulder baseline
                self._top_shoulder_y = min(self._top_shoulder_y, shoulder.y) if self.rep_stage == RepStage.TOP_READY else self._top_shoulder_y
        drop_ratio = max(0.0, (shoulder.y - self._top_shoulder_y) / arm_scale)
        self.last_drop_ratio = round(drop_ratio, 3)

        in_start_posture = elbow_angle >= self.LOCKOUT_ANGLE
        countdown = self._update_hands_free_start(True, in_start_posture, t)

        active_flags: list[str] = []
        # Hip-sag angle is only geometrically valid in side profile (foreshortened in front_45)
        if view == "side" and has_hip_ankle and hip_angle < self.HIP_MIN_ANGLE:
            active_flags.append("HIP_SAG")
        if view == "front_45" and lr_delta > 18.0:
            active_flags.append("ASYMMETRY")

        completed_rep: RepEvent | None = None
        if self.phase == SetPhase.ACTIVE:
            completed_rep = self._step_state_machine(elbow_angle, drop_ratio, hip_angle, lr_delta, active_flags, t)

        hint = ""
        if self.phase == SetPhase.FRAMING:
            hint = f"Elbow {elbow_angle:.0f}° | Drop {drop_ratio:.2f} — lock out (>={self.LOCKOUT_ANGLE:.0f}°) or press [F]"
        elif self.phase == SetPhase.HOLD_CONFIRM:
            hint = f"Locking start posture... ({elbow_angle:.0f}°)"
        elif not has_hip_ankle:
            hint = f"Active ({view}) • Elbow {elbow_angle:.0f}° • Drop {drop_ratio:.2f}"

        return FrameEvaluation(
            phase=self.phase,
            rep_stage=self.rep_stage,
            valid_reps=self.valid_reps,
            rejected_reps=self.rejected_reps,
            camera_view=view,
            countdown_remaining=countdown,
            primary_angle=round(elbow_angle, 1),
            hip_alignment_angle=round(hip_angle, 1),
            lr_elbow_delta=round(lr_delta, 1),
            active_flags=active_flags,
            framing_hint=hint,
            completed_rep=completed_rep,
        )

    def _step_state_machine(
        self,
        elbow_angle: float,
        drop_ratio: float,
        hip_angle: float,
        lr_delta: float,
        active_flags: list[str],
        t: float,
    ) -> RepEvent | None:
        bottom_thresh = (
            self.STRICT_BOTTOM_ANGLE if self.mode == ExerciseMode.STRICT else self.VARIATION_BOTTOM_ANGLE
        )
        is_descending = (elbow_angle < self.DESCEND_START_ANGLE) or (drop_ratio >= self.DROP_START_RATIO)
        is_bottom = (elbow_angle <= bottom_thresh) or (drop_ratio >= self.DROP_BOTTOM_RATIO)
        is_up = (elbow_angle >= self.LOCKOUT_ANGLE) or (
            self.rep_stage in (RepStage.BOTTOM_HOLD, RepStage.ASCENDING) and drop_ratio <= self.DROP_UP_RATIO
        )

        if self.rep_stage == RepStage.TOP_READY:
            if is_descending:
                self.rep_stage = RepStage.DESCENDING
                self._ecc_start_ts = t
                self._min_elbow_angle = elbow_angle
                self._min_hip_angle = hip_angle
                self._rep_flags = set(active_flags)
            return None

        self._min_elbow_angle = min(self._min_elbow_angle, elbow_angle)
        self._min_hip_angle = min(self._min_hip_angle, hip_angle)
        self._rep_flags.update(active_flags)

        if self.rep_stage == RepStage.DESCENDING:
            if is_bottom:
                self.rep_stage = RepStage.BOTTOM_HOLD
                self._bottom_start_ts = t
                self._ecc_ms = int((t - (self._ecc_start_ts or t)) * 1000)
            elif elbow_angle >= self.LOCKOUT_ANGLE and drop_ratio < self.DROP_UP_RATIO:
                self._rep_flags.add("SHALLOW_DEPTH")
                return self._finalize_rep(t, lr_delta)
            return None

        if self.rep_stage == RepStage.BOTTOM_HOLD:
            if (elbow_angle > bottom_thresh + 8.0) or (drop_ratio < self.DROP_BOTTOM_RATIO - 0.05):
                self.rep_stage = RepStage.ASCENDING
                self._con_start_ts = t
                self._pause_ms = int((t - (self._bottom_start_ts or t)) * 1000)
            return None

        if self.rep_stage == RepStage.ASCENDING:
            if is_up:
                return self._finalize_rep(t, lr_delta)
            return None

        return None

    def _finalize_rep(self, t: float, lr_delta: float) -> RepEvent:
        con_ms = int((t - (self._con_start_ts or t)) * 1000) if self._con_start_ts else 0
        flags = sorted(self._rep_flags)
        has_error = len(flags) > 0
        is_valid = (not has_error) if self.mode == ExerciseMode.STRICT else ("SHALLOW_DEPTH" not in flags)

        if is_valid:
            self.valid_reps += 1
        else:
            self.rejected_reps += 1

        event = RepEvent(
            rep_index=len(self.reps) + 1,
            is_valid=is_valid,
            rom_peak_angle=round(self._min_elbow_angle, 1),
            eccentric_ms=max(0, self._ecc_ms),
            pause_ms=max(0, self._pause_ms),
            concentric_ms=max(0, con_ms),
            form_flags=flags,
            hip_alignment_angle=round(self._min_hip_angle, 1),
            lr_elbow_delta=round(lr_delta, 1),
            timestamp=t,
        )
        self.reps.append(event)
        self.rep_stage = RepStage.TOP_READY
        self._ecc_start_ts = None
        self._bottom_start_ts = None
        self._con_start_ts = None
        self._ecc_ms = 0
        self._pause_ms = 0
        self._rep_flags.clear()
        return event
