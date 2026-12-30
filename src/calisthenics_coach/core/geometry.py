"""2D/3D pose geometry helpers, camera-view detection, and subject locking."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Sequence


@dataclass(frozen=True)
class Landmark:
    """Normalized pose landmark in [0, 1] image coordinates plus optional 3D world meters."""

    x: float
    y: float
    visibility: float = 1.0
    z: float = 0.0
    wx: float | None = None
    wy: float | None = None
    wz: float | None = None


# MediaPipe Pose landmark indices used by Push-up and Pull-up evaluators
NOSE = 0
LEFT_SHOULDER = 11
RIGHT_SHOULDER = 12
LEFT_ELBOW = 13
RIGHT_ELBOW = 14
LEFT_WRIST = 15
RIGHT_WRIST = 16
LEFT_HIP = 23
RIGHT_HIP = 24
LEFT_KNEE = 25
RIGHT_KNEE = 26
LEFT_ANKLE = 27
RIGHT_ANKLE = 28


def compute_angle(a: Landmark, b: Landmark, c: Landmark, aspect_ratio: float = 1.0) -> float:
    """Return interior angle at vertex `b` in degrees [0, 180].

    Prefers MediaPipe 3D world coordinates (meters) when present to avoid 2D aspect/perspective skew.
    """
    if (
        a.wx is not None and a.wy is not None and a.wz is not None
        and b.wx is not None and b.wy is not None and b.wz is not None
        and c.wx is not None and c.wy is not None and c.wz is not None
    ):
        bax, bay, baz = a.wx - b.wx, a.wy - b.wy, a.wz - b.wz
        bcx, bcy, bcz = c.wx - b.wx, c.wy - b.wy, c.wz - b.wz
        mag_ba = math.sqrt(bax * bax + bay * bay + baz * baz)
        mag_bc = math.sqrt(bcx * bcx + bcy * bcy + bcz * bcz)
        if mag_ba >= 1e-6 and mag_bc >= 1e-6:
            cos_val = (bax * bcx + bay * bcy + baz * bcz) / (mag_ba * mag_bc)
            cos_val = max(-1.0, min(1.0, cos_val))
            return math.degrees(math.acos(cos_val))

    ba_x, ba_y = (a.x - b.x) * aspect_ratio, a.y - b.y
    bc_x, bc_y = (c.x - b.x) * aspect_ratio, c.y - b.y
    mag_ba = math.hypot(ba_x, ba_y)
    mag_bc = math.hypot(bc_x, bc_y)
    if mag_ba < 1e-6 or mag_bc < 1e-6:
        return 0.0
    cos_val = (ba_x * bc_x + ba_y * bc_y) / (mag_ba * mag_bc)
    cos_val = max(-1.0, min(1.0, cos_val))
    return math.degrees(math.acos(cos_val))


def distance_2d(a: Landmark, b: Landmark) -> float:
    """Euclidean distance between two normalized landmarks."""
    return math.hypot(a.x - b.x, a.y - b.y)


def torso_length(shoulder: Landmark, hip: Landmark) -> float:
    """Reference torso scale so thresholds remain camera-distance independent."""
    return max(distance_2d(shoulder, hip), 1e-4)


def detect_camera_view(landmarks: dict[int, Landmark]) -> Literal["side", "front_45"]:
    """Infer whether the user is viewed from the side or front/45-degree angle."""
    ls = landmarks.get(LEFT_SHOULDER)
    rs = landmarks.get(RIGHT_SHOULDER)
    lh = landmarks.get(LEFT_HIP)
    rh = landmarks.get(RIGHT_HIP)
    if not (ls and rs and lh and rh):
        return "side"

    shoulder_span = abs(ls.x - rs.x)
    mid_shoulder = Landmark((ls.x + rs.x) * 0.5, (ls.y + rs.y) * 0.5)
    mid_hip = Landmark((lh.x + rh.x) * 0.5, (lh.y + rh.y) * 0.5)
    t_len = torso_length(mid_shoulder, mid_hip)
    # In a side profile shoulders stack horizontally; in front/45° they spread wide
    return "front_45" if (shoulder_span / t_len) >= 0.35 else "side"


def pick_visible_side(landmarks: dict[int, Landmark]) -> Literal["left", "right"]:
    """Choose the body side with higher average landmark visibility."""
    left_ids = (LEFT_SHOULDER, LEFT_ELBOW, LEFT_WRIST, LEFT_HIP)
    right_ids = (RIGHT_SHOULDER, RIGHT_ELBOW, RIGHT_WRIST, RIGHT_HIP)
    left_vis = sum(landmarks[i].visibility for i in left_ids if i in landmarks)
    right_vis = sum(landmarks[i].visibility for i in right_ids if i in landmarks)
    return "left" if left_vis >= right_vis else "right"


def select_primary_subject(
    detections: Sequence[dict[int, Landmark]],
) -> dict[int, Landmark] | None:
    """Pick the largest, most-centered person in frame to ignore background passersby."""
    if not detections:
        return None
    if len(detections) == 1:
        return detections[0]

    best_score = -1.0
    best_det = detections[0]
    for det in detections:
        pts = list(det.values())
        if not pts:
            continue
        xs = [p.x for p in pts]
        ys = [p.y for p in pts]
        area = max(max(xs) - min(xs), 0.01) * max(max(ys) - min(ys), 0.01)
        cx = sum(xs) / len(xs)
        cy = sum(ys) / len(ys)
        center_dist = math.hypot(cx - 0.5, cy - 0.5)
        score = area / (1.0 + center_dist)
        if score > best_score:
            best_score = score
            best_det = det
    return best_det
