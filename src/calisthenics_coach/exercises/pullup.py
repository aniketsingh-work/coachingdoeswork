"""Pull-up state machine using dual-signal 3D elbow angle + vertical shoulder rise."""

from __future__ import annotations

from calisthenics_coach.core.geometry import (
    LEFT_ELBOW,
    LEFT_HIP,
    LEFT_SHOULDER,
    LEFT_WRIST,
    RIGHT_ELBOW,
    RIGHT_HIP,
    RIGHT_SHOULDER,
    RIGHT_WRIST,
    Landmark,
    compute_angle,
    detect_camera_view,
    distance_2d,
    pick_visible_side,
    torso_length,
)
from calisthenics_coach.exercises.base import (
    BaseExerciseEvaluator,
    ExerciseMode,
    FrameEvaluation,
    RepEvent,
    RepStage,
    SetPhase,
)


class PullUpEvaluator(BaseExerciseEvaluator):
    """Evaluates pull-up dead-hang lockout, bar clearance, vertical rise, and kipping sway."""

    MIN_VIS = 0.25
    DEAD_HANG_ANGLE = 150.0
    PULL_START_ANGLE = 140.0
    TOP_ELBOW_STRICT = 95.0
    TOP_ELBOW_VARIATION = 110.0
    RISE_START_RATIO = 0.14
    RISE_TOP_RATIO = 0.30
    RISE_HANG_RATIO = 0.08
    KIPPING_SWAY_VEL = 0.85  # torso-lengths per second

    def __init__(
        self,
        mode: ExerciseMode = ExerciseMode.STRICT,
        hold_confirm_sec: float = 0.3,
        countdown_sec: float = 0.0,
    ) -> None:
        super().__init__(mode=mode, hold_confirm_sec=hold_confirm_sec, countdown_sec=countdown_sec)
        self._con_start_ts: float | None = None
        self._peak_start_ts: float | None = None
        self._ecc_start_ts: float | None = None
        self._con_ms: int = 0
        self._pause_ms: int = 0
        self._min_elbow_angle: float = 180.0
        self._hang_shoulder_y: float | None = None
        self._prev_hip_x: float | None = None
        self._prev_t: float | None = None
        self._rep_flags: set[str] = set()
        self.last_rise_ratio: float = 0.0

    def _side_indices(self, side: str) -> tuple[int, int, int, int]:
        if side == "left":
            return LEFT_SHOULDER, LEFT_ELBOW, LEFT_WRIST, LEFT_HIP
        return RIGHT_SHOULDER, RIGHT_ELBOW, RIGHT_WRIST, RIGHT_HIP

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
                camera_view="front_45",
                countdown_remaining=countdown,
                primary_angle=180.0,
                hip_alignment_angle=180.0,
                lr_elbow_delta=0.0,
                framing_hint="Step into camera view",
            )

        view = detect_camera_view(landmarks)
        side = pick_visible_side(landmarks)
        s_i, e_i, w_i, h_i = self._side_indices(side)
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
                framing_hint="Tilt camera up to see shoulders, elbows, and wrists",
            )

        shoulder, elbow, wrist = landmarks[s_i], landmarks[e_i], landmarks[w_i]
        hip = landmarks.get(h_i)
        has_hip = hip is not None and hip.visibility >= self.MIN_VIS

        elbow_angle = compute_angle(shoulder, elbow, wrist, aspect_ratio)
        opp_side = "right" if side == "left" else "left"
        os_i, oe_i, ow_i, _ = self._side_indices(opp_side)
        opp_ok = all(i in landmarks and landmarks[i].visibility >= self.MIN_VIS for i in (os_i, oe_i, ow_i))
        if view == "front_45" and opp_ok:
            opp_angle = compute_angle(landmarks[os_i], landmarks[oe_i], landmarks[ow_i], aspect_ratio)
            elbow_angle = (elbow_angle + opp_angle) * 0.5

        t_len = torso_length(shoulder, hip) if (has_hip and hip is not None) else 0.25
        arm_scale = max(distance_2d(shoulder, elbow) + distance_2d(elbow, wrist), 0.15)
        if self._hang_shoulder_y is None:
            self._hang_shoulder_y = shoulder.y
        elif self.rep_stage == RepStage.TOP_READY and elbow_angle >= self.DEAD_HANG_ANGLE:
            self._hang_shoulder_y = max(self._hang_shoulder_y, shoulder.y)

        rise_ratio = max(0.0, (self._hang_shoulder_y - shoulder.y) / arm_scale)
        self.last_rise_ratio = round(rise_ratio, 3)
        bar_cleared = ((shoulder.y - wrist.y) <= (0.28 * t_len)) or (elbow_angle <= 90.0) or (rise_ratio >= self.RISE_TOP_RATIO)

        sway_vel = 0.0
        if has_hip and hip is not None and self._prev_hip_x is not None and self._prev_t is not None:
            dt = max(t - self._prev_t, 1e-4)
            sway_vel = abs(hip.x - self._prev_hip_x) / (t_len * dt)
        if has_hip and hip is not None:
            self._prev_hip_x = hip.x
            self._prev_t = t

        in_start_posture = elbow_angle >= self.DEAD_HANG_ANGLE
        countdown = self._update_hands_free_start(True, in_start_posture, t)

        active_flags: list[str] = []
        if has_hip and sway_vel > self.KIPPING_SWAY_VEL:
            active_flags.append("KIPPING_SWAY")

        completed_rep: RepEvent | None = None
        if self.phase == SetPhase.ACTIVE:
            completed_rep = self._step_state_machine(elbow_angle, rise_ratio, bar_cleared, active_flags, t)

        hint = ""
        if self.phase == SetPhase.FRAMING:
            hint = f"Elbow {elbow_angle:.0f}° | Rise {rise_ratio:.2f} — hang (>={self.DEAD_HANG_ANGLE:.0f}°) or press [F]"
        elif self.phase == SetPhase.HOLD_CONFIRM:
            hint = f"Locking dead-hang... ({elbow_angle:.0f}°)"

        return FrameEvaluation(
            phase=self.phase,
            rep_stage=self.rep_stage,
            valid_reps=self.valid_reps,
            rejected_reps=self.rejected_reps,
            camera_view=view,
            countdown_remaining=countdown,
            primary_angle=round(elbow_angle, 1),
            hip_alignment_angle=180.0,
            lr_elbow_delta=0.0,
            active_flags=active_flags,
            framing_hint=hint,
            completed_rep=completed_rep,
        )

    def _step_state_machine(
        self,
        elbow_angle: float,
        rise_ratio: float,
        bar_cleared: bool,
        active_flags: list[str],
        t: float,
    ) -> RepEvent | None:
        top_elbow = self.TOP_ELBOW_STRICT if self.mode == ExerciseMode.STRICT else self.TOP_ELBOW_VARIATION
        is_pulling = (elbow_angle < self.PULL_START_ANGLE) or (rise_ratio >= self.RISE_START_RATIO)
        is_top = ((elbow_angle <= top_elbow) and bar_cleared) or (rise_ratio >= self.RISE_TOP_RATIO)
        is_hang = (elbow_angle >= self.DEAD_HANG_ANGLE) or (
            self.rep_stage in (RepStage.BOTTOM_HOLD, RepStage.DESCENDING) and rise_ratio <= self.RISE_HANG_RATIO
        )

        if self.rep_stage == RepStage.TOP_READY:
            if is_pulling:
                self.rep_stage = RepStage.ASCENDING
                self._con_start_ts = t
                self._min_elbow_angle = elbow_angle
                self._rep_flags = set(active_flags)
            return None

        self._min_elbow_angle = min(self._min_elbow_angle, elbow_angle)
        self._rep_flags.update(active_flags)

        if self.rep_stage == RepStage.ASCENDING:
            if is_top:
                self.rep_stage = RepStage.BOTTOM_HOLD
                self._peak_start_ts = t
                self._con_ms = int((t - (self._con_start_ts or t)) * 1000)
            elif elbow_angle >= self.DEAD_HANG_ANGLE and rise_ratio < self.RISE_HANG_RATIO:
                self._rep_flags.add("INCOMPLETE_PULL")
                return self._finalize_rep(t)
            return None

        if self.rep_stage == RepStage.BOTTOM_HOLD:
            if (elbow_angle > top_elbow + 10.0) or (rise_ratio < self.RISE_TOP_RATIO - 0.06):
                self.rep_stage = RepStage.DESCENDING
                self._ecc_start_ts = t
                self._pause_ms = int((t - (self._peak_start_ts or t)) * 1000)
            return None

        if self.rep_stage == RepStage.DESCENDING:
            if is_hang:
                return self._finalize_rep(t)
            return None

        return None

    def _finalize_rep(self, t: float) -> RepEvent:
        ecc_ms = int((t - (self._ecc_start_ts or t)) * 1000) if self._ecc_start_ts else 0
        flags = sorted(self._rep_flags)
        has_error = len(flags) > 0
        is_valid = (not has_error) if self.mode == ExerciseMode.STRICT else ("INCOMPLETE_PULL" not in flags)

        if is_valid:
            self.valid_reps += 1
        else:
            self.rejected_reps += 1

        event = RepEvent(
            rep_index=len(self.reps) + 1,
            is_valid=is_valid,
            rom_peak_angle=round(self._min_elbow_angle, 1),
            eccentric_ms=max(0, ecc_ms),
            pause_ms=max(0, self._pause_ms),
            concentric_ms=max(0, self._con_ms),
            form_flags=flags,
            timestamp=t,
        )
        self.reps.append(event)
        self.rep_stage = RepStage.TOP_READY
        self._con_start_ts = None
        self._peak_start_ts = None
        self._ecc_start_ts = None
        self._con_ms = 0
        self._pause_ms = 0
        self._rep_flags.clear()
        return event
