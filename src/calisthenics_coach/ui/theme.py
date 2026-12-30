"""Shared Precision Athletic Biomechanics Console design tokens."""

from __future__ import annotations

COLORS = {
    "canvas_bg": "#111315",
    "surface_card": "#171A1D",
    "border_subtle": "#24282D",
    "primary_accent": "#FF5C00",
    "success_valid": "#22C55E",
    "warning_flag": "#F59E0B",
    "alert_reject": "#EF4444",
    "text_primary": "#FFFFFF",
    "text_secondary": "#8E98A2",
    "text_mono": "#38BDF8",
    "text_mono_muted": "#A3AED0",
}


def hex_to_bgr(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b, g, r)


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
