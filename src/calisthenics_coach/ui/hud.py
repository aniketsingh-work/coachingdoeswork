"""OpenCV + Pillow 16:9 Live Biomechanics HUD (70% Video Feed / 30% Telemetry Console)."""

from __future__ import annotations

from typing import Any, Sequence

import cv2  # type: ignore
import numpy as np
from PIL import Image, ImageDraw, ImageFont  # type: ignore

from calisthenics_coach.core.analytics import compute_fatigue_drift
from calisthenics_coach.core.geometry import (
    LEFT_ANKLE,
    LEFT_ELBOW,
    LEFT_HIP,
    LEFT_KNEE,
    LEFT_SHOULDER,
    LEFT_WRIST,
    RIGHT_ANKLE,
    RIGHT_ELBOW,
    RIGHT_HIP,
    RIGHT_KNEE,
    RIGHT_SHOULDER,
    RIGHT_WRIST,
    Landmark,
)
from calisthenics_coach.exercises.base import ExerciseMode, FrameEvaluation, RepEvent, SetPhase
from calisthenics_coach.ui.theme import COLORS, hex_to_bgr, hex_to_rgb

SKELETON_EDGES = (
    (LEFT_SHOULDER, RIGHT_SHOULDER),
    (LEFT_SHOULDER, LEFT_ELBOW),
    (LEFT_ELBOW, LEFT_WRIST),
    (RIGHT_SHOULDER, RIGHT_ELBOW),
    (RIGHT_ELBOW, RIGHT_WRIST),
    (LEFT_SHOULDER, LEFT_HIP),
    (RIGHT_SHOULDER, RIGHT_HIP),
    (LEFT_HIP, RIGHT_HIP),
    (LEFT_HIP, LEFT_KNEE),
    (LEFT_KNEE, LEFT_ANKLE),
    (RIGHT_HIP, RIGHT_KNEE),
    (RIGHT_KNEE, RIGHT_ANKLE),
)

KEY_JOINTS = (
    LEFT_SHOULDER,
    RIGHT_SHOULDER,
    LEFT_ELBOW,
    RIGHT_ELBOW,
    LEFT_WRIST,
    RIGHT_WRIST,
    LEFT_HIP,
    RIGHT_HIP,
    LEFT_KNEE,
    RIGHT_KNEE,
    LEFT_ANKLE,
    RIGHT_ANKLE,
)


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/consolab.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


class LiveHUDRenderer:
    """Renders the 16:9 Matte Dark Charcoal (#111315) live coaching console."""

    def __init__(self, width: int = 1280, height: int = 720, target_reps: int = 20) -> None:
        self.width = width
        self.height = height
        self.left_w = int(width * 0.70)
        self.right_w = width - self.left_w
        self.target_reps = target_reps

        self._font_rep = _load_font(96, bold=True)
        self._font_hdr = _load_font(18, bold=True)
        self._font_body = _load_font(14, bold=False)
        self._font_mono = _load_font(13, bold=False)

    def render(
        self,
        bgr_frame: np.ndarray,
        landmarks: dict[int, Landmark] | None,
        ev: FrameEvaluation,
        exercise: str,
        mode: ExerciseMode,
        reps_history: Sequence[RepEvent],
        fps: float = 24.0,
        set_number: int = 1,
        show_skeleton: bool = True,
    ) -> np.ndarray:
        canvas = np.full((self.height, self.width, 3), hex_to_bgr(COLORS["canvas_bg"]), dtype=np.uint8)

        # Left 70%: Video feed fitted to viewport
        video_pane = cv2.resize(bgr_frame, (self.left_w, self.height))
        if show_skeleton and landmarks:
            self._draw_skeleton(video_pane, landmarks, ev)

        canvas[:, : self.left_w] = video_pane
        cv2.line(canvas, (self.left_w, 0), (self.left_w, self.height), hex_to_bgr(COLORS["border_subtle"]), 1)

        # Overlay HUD elements via Pillow for crisp typography
        pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img, "RGBA")

        self._draw_video_overlays(draw, ev, mode, fps)
        self._draw_right_panel(draw, ev, exercise, mode, reps_history, set_number)

        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    def _draw_skeleton(
        self,
        frame: np.ndarray,
        landmarks: dict[int, Landmark],
        ev: FrameEvaluation,
    ) -> None:
        h, w = frame.shape[:2]
        overlay = frame.copy()
        valid_color = hex_to_bgr(COLORS["success_valid"])
        warn_color = hex_to_bgr(COLORS["warning_flag"])

        for a_idx, b_idx in SKELETON_EDGES:
            a, b = landmarks.get(a_idx), landmarks.get(b_idx)
            if a and b and a.visibility >= 0.4 and b.visibility >= 0.4:
                cv2.line(
                    overlay,
                    (int(a.x * w), int(a.y * h)),
                    (int(b.x * w), int(b.y * h)),
                    valid_color,
                    2,
                    cv2.LINE_AA,
                )
        cv2.addWeighted(overlay, 0.7, frame, 0.3, 0, frame)

        hip_warn = any(f in ("HIP_SAG", "HIP_PIKE", "KIPPING_SWAY") for f in ev.active_flags)
        for j_idx in KEY_JOINTS:
            lm = landmarks.get(j_idx)
            if lm and lm.visibility >= 0.4:
                pt = (int(lm.x * w), int(lm.y * h))
                is_hip = j_idx in (LEFT_HIP, RIGHT_HIP)
                col = warn_color if (hip_warn and is_hip) else valid_color
                cv2.circle(frame, pt, 5, col, 2, cv2.LINE_AA)

    def _draw_video_overlays(
        self,
        draw: ImageDraw.ImageDraw,
        ev: FrameEvaluation,
        mode: ExerciseMode,
        fps: float,
    ) -> None:
        # Top-left status pills
        draw.rounded_rectangle([16, 16, 260, 44], radius=6, fill=(17, 19, 21, 210), outline=hex_to_rgb(COLORS["border_subtle"]))
        draw.text((26, 23), f"PHASE: {ev.phase.value}", font=self._font_mono, fill=hex_to_rgb(COLORS["text_primary"]))

        mode_col = hex_to_rgb(COLORS["primary_accent"] if mode == ExerciseMode.STRICT else COLORS["warning_flag"])
        draw.rounded_rectangle([270, 16, 395, 44], radius=6, fill=mode_col)
        draw.text((280, 23), f"{mode.value.upper()} MODE", font=self._font_mono, fill=(255, 255, 255))

        draw.text((18, 52), f"LIVE FEED • {fps:.0f} FPS • VIEW: {ev.camera_view.upper()}", font=self._font_mono, fill=hex_to_rgb(COLORS["text_mono"]))

        # Framing hint banner
        if ev.framing_hint:
            draw.rounded_rectangle([16, self.height - 56, self.left_w - 16, self.height - 16], radius=6, fill=(23, 26, 29, 220), outline=hex_to_rgb(COLORS["warning_flag"]))
            draw.text((30, self.height - 44), ev.framing_hint, font=self._font_body, fill=hex_to_rgb(COLORS["warning_flag"]))

        # Radial 3-2-1 countdown on hands-free lock
        if ev.phase == SetPhase.COUNTDOWN and ev.countdown_remaining > 0:
            cx, cy = self.left_w // 2, self.height // 2
            r = 68
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(17, 19, 21, 200), outline=hex_to_rgb(COLORS["primary_accent"]), width=4)
            sec_txt = str(int(ev.countdown_remaining) + 1)
            draw.text((cx - 22, cy - 48), sec_txt, font=self._font_rep, fill=hex_to_rgb(COLORS["primary_accent"]))

    def _draw_right_panel(
        self,
        draw: ImageDraw.ImageDraw,
        ev: FrameEvaluation,
        exercise: str,
        mode: ExerciseMode,
        reps_history: Sequence[RepEvent],
        set_number: int,
    ) -> None:
        x0 = self.left_w + 18
        w = self.right_w - 36

        # Header
        draw.text((x0, 18), f"CalisthenicsCoach • {exercise.upper()}", font=self._font_hdr, fill=hex_to_rgb(COLORS["text_primary"]))
        draw.line([x0, 48, x0 + w, 48], fill=hex_to_rgb(COLORS["border_subtle"]), width=1)

        # Massive Rep Counter
        draw.text((x0 + w // 2 - 45, 58), f"{ev.valid_reps:02d}", font=self._font_rep, fill=hex_to_rgb(COLORS["text_primary"]))
        badge_col = hex_to_rgb(COLORS["warning_flag"] if ev.active_flags else COLORS["success_valid"])
        badge_txt = f"FLAG: {ev.active_flags[0]}" if ev.active_flags else "VALID FORM"
        draw.rounded_rectangle([x0 + 40, 170, x0 + w - 40, 198], radius=6, fill=badge_col)
        draw.text((x0 + 75, 177), badge_txt, font=self._font_mono, fill=(17, 19, 21))
        draw.text((x0 + 55, 208), f"TARGET: {self.target_reps} • SET #{set_number} • REJ: {ev.rejected_reps}", font=self._font_mono, fill=hex_to_rgb(COLORS["text_secondary"]))

        # Phase Pill
        draw.rounded_rectangle([x0, 238, x0 + w, 268], radius=6, fill=hex_to_rgb(COLORS["surface_card"]), outline=hex_to_rgb(COLORS["border_subtle"]))
        draw.text((x0 + 12, 246), f"STAGE: {ev.rep_stage.value}", font=self._font_mono, fill=hex_to_rgb(COLORS["text_mono"]))

        # Biomechanical Metrics Card
        draw.rounded_rectangle([x0, 282, x0 + w, 468], radius=8, fill=hex_to_rgb(COLORS["surface_card"]), outline=hex_to_rgb(COLORS["border_subtle"]))
        last_rep = reps_history[-1] if reps_history else None
        tempo_str = f"{last_rep.eccentric_ms/1000:.1f}s ECC • {last_rep.pause_ms/1000:.1f}s • {last_rep.concentric_ms/1000:.1f}s CON" if last_rep else "-- ECC • -- • -- CON"
        drift = compute_fatigue_drift([r.rom_peak_angle for r in reps_history])

        metrics = [
            ("ELBOW ROM", f"{ev.primary_angle:.0f}°", COLORS["text_mono"]),
            ("HIP ALIGN", f"{ev.hip_alignment_angle:.0f}° ({'PASS' if ev.hip_alignment_angle >= 165 else 'SAG'})", COLORS["success_valid"] if ev.hip_alignment_angle >= 165 else COLORS["warning_flag"]),
            ("L/R DELTA", f"{ev.lr_elbow_delta:.1f}°", COLORS["text_primary"]),
            ("TEMPO", tempo_str, COLORS["text_mono_muted"]),
            ("FATIGUE DRIFT", f"{drift:+.1f}%", COLORS["text_primary"]),
        ]
        y = 296
        for label, val, col in metrics:
            draw.text((x0 + 14, y), label, font=self._font_mono, fill=hex_to_rgb(COLORS["text_secondary"]))
            draw.text((x0 + 125, y), val, font=self._font_mono, fill=hex_to_rgb(col))
            y += 32

        # Rep Timeline Ribbon
        draw.text((x0, 482), "REP TIMELINE", font=self._font_mono, fill=hex_to_rgb(COLORS["text_secondary"]))
        bx, by = x0, 504
        for rep in reps_history[-14:]:
            col = hex_to_rgb(COLORS["success_valid"] if rep.is_valid else (COLORS["warning_flag"] if mode == ExerciseMode.VARIATION else COLORS["alert_reject"]))
            draw.rounded_rectangle([bx, by, bx + 22, by + 24], radius=4, fill=col)
            draw.text((bx + 4, by + 5), str(rep.rep_index), font=self._font_mono, fill=(17, 19, 21))
            bx += 26
            if bx + 22 > x0 + w:
                bx = x0
                by += 30

        # Hotkeys & Status Footer + Clickable Stop Button
        draw.line([x0, self.height - 76, x0 + w, self.height - 76], fill=hex_to_rgb(COLORS["border_subtle"]), width=1)
        draw.text((x0, self.height - 66), "[M] MODE • [R] +1 REP • [SPACE] PAUSE • [Q] SAVE", font=self._font_mono, fill=hex_to_rgb(COLORS["text_secondary"]))
        draw.text((x0, self.height - 36), "TTS: ACTIVE • DB: SQLITE", font=self._font_mono, fill=hex_to_rgb(COLORS["success_valid"]))
        draw.rounded_rectangle([self.width - 140, self.height - 44, self.width - 18, self.height - 12], radius=6, fill=hex_to_rgb(COLORS["alert_reject"]))
        draw.text((self.width - 124, self.height - 35), "STOP & SAVE", font=self._font_mono, fill=(255, 255, 255))
