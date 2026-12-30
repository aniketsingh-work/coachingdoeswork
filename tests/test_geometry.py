"""Tests for 2D geometry, camera-view detection, and subject locking."""

from calisthenics_coach.core.geometry import (
    LEFT_HIP,
    LEFT_SHOULDER,
    RIGHT_HIP,
    RIGHT_SHOULDER,
    Landmark,
    compute_angle,
    detect_camera_view,
    select_primary_subject,
)


def test_compute_angle_right_and_straight() -> None:
    a = Landmark(0.0, 1.0)
    b = Landmark(0.0, 0.0)
    c = Landmark(1.0, 0.0)
    assert round(compute_angle(a, b, c), 1) == 90.0

    d = Landmark(-1.0, 0.0)
    assert round(compute_angle(d, b, c), 1) == 180.0

    # 3D world coordinates override 2D aspect skew
    a3 = Landmark(0.0, 1.0, wx=0.0, wy=0.0, wz=1.0)
    b3 = Landmark(0.0, 0.0, wx=0.0, wy=0.0, wz=0.0)
    c3 = Landmark(0.5, 0.5, wx=1.0, wy=0.0, wz=0.0)
    assert round(compute_angle(a3, b3, c3), 1) == 90.0


def test_detect_camera_view_side_vs_front() -> None:
    side_lms = {
        LEFT_SHOULDER: Landmark(0.50, 0.30),
        RIGHT_SHOULDER: Landmark(0.52, 0.30),
        LEFT_HIP: Landmark(0.50, 0.60),
        RIGHT_HIP: Landmark(0.52, 0.60),
    }
    assert detect_camera_view(side_lms) == "side"

    front_lms = {
        LEFT_SHOULDER: Landmark(0.40, 0.30),
        RIGHT_SHOULDER: Landmark(0.60, 0.30),
        LEFT_HIP: Landmark(0.44, 0.60),
        RIGHT_HIP: Landmark(0.56, 0.60),
    }
    assert detect_camera_view(front_lms) == "front_45"


def test_select_primary_subject_picks_largest_centered() -> None:
    small_bg = {0: Landmark(0.05, 0.05), 11: Landmark(0.08, 0.12)}
    main_user = {0: Landmark(0.4, 0.2), 11: Landmark(0.6, 0.7)}
    chosen = select_primary_subject([small_bg, main_user])
    assert chosen is main_user
