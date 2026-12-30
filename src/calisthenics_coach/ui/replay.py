"""Stick-Figure Replay Inspector (70% coordinate grid + skeleton / 30% telemetry + sparkline)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2  # type: ignore
import numpy as np
from PIL import Image, ImageDraw  # type: ignore

from calisthenics_coach.storage.db import CoachDB
from calisthenics_coach.ui.hud import SKELETON_EDGES, _load_font
from calisthenics_coach.ui.theme import COLORS, hex_to_bgr, hex_to_rgb


class ReplayInspector:
    """Interactive OpenCV + Pillow stick-figure replay viewer for a saved set."""

    def __init__(self, set_data: dict[str, Any], width: int = 1280, height: int = 720) -> None:
        self.set_data = set_data
        self.keyframes: list[dict[str, Any]] = set_data.get("skeleton_keyframes", [])
        self.reps: list[dict[str, Any]] = set_data.get("reps", [])
        self.transcript: list[dict[str, Any]] = set_data.get("transcript", [])
        self.width = width
        self.height = height
        self.left_w = int(width * 0.70)
        self.right_w = width - self.left_w

        self._font_hdr = _load_font(20, bold=True)
        self._font_body = _load_font(14, bold=False)
        self._font_mono = _load_font(13, bold=False)

    def render_frame(self, frame_idx: int, speed: float = 1.0, loop_rep: bool = False) -> np.ndarray:
        canvas = np.full((self.height, self.width, 3), hex_to_bgr(COLORS["canvas_bg"]), dtype=np.uint8)
        canvas_h = self.height - 96

        # Draw technical dark coordinate grid on left 70%
        grid_col = hex_to_bgr(COLORS["border_subtle"])
        for x in range(0, self.left_w, 48):
            cv2.line(canvas, (x, 0), (x, canvas_h), grid_col, 1)
        for y in range(0, canvas_h, 48):
            cv2.line(canvas, (0, y), (self.left_w, y), grid_col, 1)
        cv2.line(canvas, (self.left_w, 0), (self.left_w, self.height), grid_col, 1)
        cv2.line(canvas, (0, canvas_h), (self.left_w, canvas_h), grid_col, 1)

        kf = self.keyframes[frame_idx] if self.keyframes else None
        if kf:
            self._draw_stick_figure(canvas, kf, canvas_h)

        pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img, "RGBA")
        self._draw_annotations(draw, kf, frame_idx)
        self._draw_right_panel(draw, kf)
        self._draw_bottom_controls(draw, kf, speed, loop_rep, canvas_h)
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    def _draw_stick_figure(self, canvas: np.ndarray, kf: dict[str, Any], canvas_h: int) -> None:
        pts: dict[int, tuple[float, float]] = {int(k): (v[0], v[1]) for k, v in kf.get("landmarks", {}).items()}
        flags: list[str] = kf.get("flags", [])
        col = hex_to_bgr(COLORS["warning_flag"] if flags else COLORS["success_valid"])

        for a_i, b_i in SKELETON_EDGES:
            if a_i in pts and b_i in pts:
                ax, ay = int(pts[a_i][0] * self.left_w), int(pts[a_i][1] * canvas_h)
                bx, by = int(pts[b_i][0] * self.left_w), int(pts[b_i][1] * canvas_h)
                cv2.line(canvas, (ax, ay), (bx, by), col, 3, cv2.LINE_AA)

        for j_i, (jx, jy) in pts.items():
            px, py = int(jx * self.left_w), int(jy * canvas_h)
            cv2.circle(canvas, (px, py), 6, hex_to_bgr(COLORS["text_primary"]), 2, cv2.LINE_AA)

    def _draw_annotations(self, draw: ImageDraw.ImageDraw, kf: dict[str, Any] | None, frame_idx: int) -> None:
        total = max(1, len(self.keyframes))
        rep_num = kf.get("rep_index", 1) if kf else 1
        t_sec = kf.get("t", 0.0) if kf else 0.0
        draw.rounded_rectangle([16, 16, 330, 44], radius=6, fill=(23, 26, 29, 220), outline=hex_to_rgb(COLORS["border_subtle"]))
        draw.text((26, 23), f"REP #{rep_num} • TIME: {t_sec:.1f}s • FRAME {frame_idx+1}/{total}", font=self._font_mono, fill=hex_to_rgb(COLORS["text_primary"]))

        if kf and kf.get("flags"):
            flag_str = ", ".join(kf["flags"])
            draw.rounded_rectangle([350, 16, self.left_w - 20, 44], radius=6, fill=hex_to_rgb(COLORS["warning_flag"]))
            draw.text((364, 23), f"FORM FLAG: {flag_str}", font=self._font_mono, fill=(17, 19, 21))

    def _draw_right_panel(self, draw: ImageDraw.ImageDraw, kf: dict[str, Any] | None) -> None:
        x0 = self.left_w + 18
        w = self.right_w - 36
        rep_idx = kf.get("rep_index", 1) if kf else 1
        rep_info = next((r for r in self.reps if r["rep_index"] == rep_idx), self.reps[0] if self.reps else None)

        draw.text((x0, 20), f"REP #{rep_idx} OF {len(self.reps)}", font=self._font_hdr, fill=hex_to_rgb(COLORS["text_primary"]))
        if rep_info:
            flags = rep_info.get("form_flags", [])
            badge_col = hex_to_rgb(COLORS["success_valid"] if rep_info["is_valid"] else COLORS["warning_flag"])
            badge_txt = "VALID REP" if rep_info["is_valid"] else f"FLAGGED: {','.join(flags)}"
            draw.rounded_rectangle([x0, 52, x0 + w, 80], radius=6, fill=badge_col)
            draw.text((x0 + 14, 59), badge_txt, font=self._font_mono, fill=(17, 19, 21))

            rows = [
                ("ROM PEAK", f"{rep_info['rom_peak_angle']:.1f}°"),
                ("HIP ALIGN", f"{rep_info['hip_alignment_angle']:.1f}°"),
                ("TEMPO", f"{rep_info['eccentric_ms']/1000:.1f}s/{rep_info['pause_ms']/1000:.1f}s/{rep_info['concentric_ms']/1000:.1f}s"),
                ("SET DRIFT", f"{self.set_data.get('fatigue_drift_pct', 0.0):+.1f}%"),
            ]
            y = 104
            for k, v in rows:
                draw.text((x0, y), k, font=self._font_mono, fill=hex_to_rgb(COLORS["text_secondary"]))
                draw.text((x0 + 120, y), v, font=self._font_mono, fill=hex_to_rgb(COLORS["text_mono"]))
                y += 30

        # Audio transcript box
        draw.rounded_rectangle([x0, 250, x0 + w, 430], radius=8, fill=hex_to_rgb(COLORS["surface_card"]), outline=hex_to_rgb(COLORS["border_subtle"]))
        draw.text((x0 + 12, 262), "AUDIO COACH TRANSCRIPT", font=self._font_mono, fill=hex_to_rgb(COLORS["text_secondary"]))
        ty = 290
        for entry in self.transcript[:5]:
            draw.text((x0 + 12, ty), f"[{entry['timestamp_sec']:.1f}s] {entry['text'][:34]}", font=self._font_mono, fill=hex_to_rgb(COLORS["text_primary"]))
            ty += 24

        draw.text((x0, self.height - 60), "[SPACE] PLAY/PAUSE • [S] 0.5x • [L] LOOP", font=self._font_mono, fill=hex_to_rgb(COLORS["text_secondary"]))
        draw.text((x0, self.height - 34), "[E] EXPORT CSV/JSON • [Q] CLOSE", font=self._font_mono, fill=hex_to_rgb(COLORS["primary_accent"]))

    def _draw_bottom_controls(
        self,
        draw: ImageDraw.ImageDraw,
        kf: dict[str, Any] | None,
        speed: float,
        loop_rep: bool,
        canvas_h: int,
    ) -> None:
        y0 = canvas_h + 10
        draw.text((16, y0), f"SPEED: {speed:.1f}x • LOOP: {'ON' if loop_rep else 'OFF'}", font=self._font_mono, fill=hex_to_rgb(COLORS["text_mono"]))
        bx = 16
        for rep in self.reps[:18]:
            col = hex_to_rgb(COLORS["success_valid"] if rep["is_valid"] else COLORS["warning_flag"])
            draw.rounded_rectangle([bx, y0 + 26, bx + 28, y0 + 50], radius=4, fill=col)
            draw.text((bx + 8, y0 + 31), str(rep["rep_index"]), font=self._font_mono, fill=(17, 19, 21))
            bx += 34

        # Hip alignment sparkline on bottom right of left pane
        if len(self.reps) >= 2:
            sx0, sy0, sw, sh = self.left_w - 220, y0 + 18, 200, 56
            draw.rectangle([sx0, sy0, sx0 + sw, sy0 + sh], outline=hex_to_rgb(COLORS["border_subtle"]))
            pts = []
            for i, r in enumerate(self.reps):
                px = sx0 + int((i / max(1, len(self.reps) - 1)) * (sw - 8)) + 4
                ang = max(140.0, min(185.0, float(r.get("hip_alignment_angle", 180.0))))
                py = sy0 + sh - 4 - int(((ang - 140.0) / 45.0) * (sh - 8))
                pts.append((px, py))
            draw.line(pts, fill=hex_to_rgb(COLORS["text_mono"]), width=2)

    def run_window(self, db: CoachDB | None = None) -> None:
        if not self.keyframes:
            print("No skeleton keyframes recorded for this set.")
            return
        idx = 0
        playing = True
        speed = 1.0
        loop_rep = False
        win = "CalisthenicsCoach - Stick-Figure Replay Inspector"
        cv2.namedWindow(win, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(win, self.width, self.height)

        while True:
            img = self.render_frame(idx, speed=speed, loop_rep=loop_rep)
            cv2.imshow(win, img)
            delay = int(42 / speed) if playing else 50
            key = cv2.waitKey(delay) & 0xFF
            if key in (ord("q"), 27):
                break
            try:
                if cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                    break
            except cv2.error:
                break
            if key == ord(" "):
                playing = not playing
            elif key == ord("s"):
                speed = 0.5 if speed == 1.0 else 1.0
            elif key == ord("l"):
                loop_rep = not loop_rep
            elif key == ord("e") and db is not None:
                sid = self.set_data["id"]
                db.export_csv(sid, Path(f"set_{sid}_telemetry.csv"))
                db.export_json(sid, Path(f"set_{sid}_replay.json"))
            elif playing:
                if loop_rep:
                    cur_rep = self.keyframes[idx].get("rep_index", 1)
                    rep_indices = [i for i, k in enumerate(self.keyframes) if k.get("rep_index") == cur_rep]
                    if rep_indices:
                        pos = rep_indices.index(idx)
                        idx = rep_indices[(pos + 1) % len(rep_indices)]
                    else:
                        idx = (idx + 1) % len(self.keyframes)
                else:
                    idx = (idx + 1) % len(self.keyframes)
        cv2.destroyWindow(win)
