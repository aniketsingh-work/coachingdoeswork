"""Tests for OneEuroFilter and LandmarkSmoother."""

import math
import random

from calisthenics_coach.core.one_euro_filter import LandmarkSmoother, OneEuroFilter


def test_one_euro_reduces_jitter() -> None:
    rng = random.Random(42)
    f = OneEuroFilter(min_cutoff=1.5, beta=0.5)
    raw_errors = []
    filt_errors = []
    for i in range(60):
        t = i * (1.0 / 24.0)
        clean = 0.5 + 0.05 * math.sin(2.0 * math.pi * 0.25 * t)
        noisy = clean + rng.gauss(0.0, 0.025)
        smoothed = f.filter(noisy, t)
        if i > 5:
            raw_errors.append(abs(noisy - clean))
            filt_errors.append(abs(smoothed - clean))
    assert sum(filt_errors) < sum(raw_errors)


def test_landmark_smoother_resets_cleanly() -> None:
    sm = LandmarkSmoother()
    x1, y1 = sm.smooth(11, 0.2, 0.3, 0.0)
    assert (x1, y1) == (0.2, 0.3)
    wx, wy, wz = sm.smooth_3d(11, 0.1, -0.2, 0.3, 0.0)
    assert (wx, wy, wz) == (0.1, -0.2, 0.3)
    sm.reset()
    x2, y2 = sm.smooth(11, 0.8, 0.9, 1.0)
    assert (x2, y2) == (0.8, 0.9)
