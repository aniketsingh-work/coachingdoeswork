"""One Euro Filter for low-latency 2D and 3D landmark smoothing."""

from __future__ import annotations

import math
from dataclasses import dataclass


class OneEuroFilter:
    """Adaptive low-pass filter that suppresses jitter at low speeds while keeping fast motion responsive."""

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.05, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x_prev: float | None = None
        self._dx_prev: float = 0.0
        self._t_prev: float | None = None

    @staticmethod
    def _alpha(dt: float, cutoff: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    @staticmethod
    def _exp_smooth(x: float, x_prev: float, alpha: float) -> float:
        return alpha * x + (1.0 - alpha) * x_prev

    def reset(self) -> None:
        self._x_prev = None
        self._dx_prev = 0.0
        self._t_prev = None

    def filter(self, x: float, t: float) -> float:
        if self._t_prev is None or self._x_prev is None:
            self._x_prev = x
            self._t_prev = t
            return x

        dt = max(t - self._t_prev, 1e-4)
        dx = (x - self._x_prev) / dt
        edx = self._exp_smooth(dx, self._dx_prev, self._alpha(dt, self.d_cutoff))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        x_hat = self._exp_smooth(x, self._x_prev, self._alpha(dt, cutoff))
        self._x_prev = x_hat
        self._dx_prev = edx
        self._t_prev = t
        return x_hat


@dataclass
class _AxisPair:
    x: OneEuroFilter
    y: OneEuroFilter


@dataclass
class _AxisTriple:
    x: OneEuroFilter
    y: OneEuroFilter
    z: OneEuroFilter


class LandmarkSmoother:
    """Maintains per-landmark 2D (x, y) and 3D world (wx, wy, wz) One Euro Filters."""

    def __init__(self, min_cutoff: float = 1.2, beta: float = 0.12, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._filters: dict[int, _AxisPair] = {}
        self._filters_3d: dict[int, _AxisTriple] = {}

    def reset(self) -> None:
        self._filters.clear()
        self._filters_3d.clear()

    def smooth(self, idx: int, x: float, y: float, t: float) -> tuple[float, float]:
        pair = self._filters.get(idx)
        if pair is None:
            pair = _AxisPair(
                x=OneEuroFilter(self.min_cutoff, self.beta, self.d_cutoff),
                y=OneEuroFilter(self.min_cutoff, self.beta, self.d_cutoff),
            )
            self._filters[idx] = pair
        return pair.x.filter(x, t), pair.y.filter(y, t)

    def smooth_3d(self, idx: int, x: float, y: float, z: float, t: float) -> tuple[float, float, float]:
        triple = self._filters_3d.get(idx)
        if triple is None:
            triple = _AxisTriple(
                x=OneEuroFilter(self.min_cutoff, self.beta, self.d_cutoff),
                y=OneEuroFilter(self.min_cutoff, self.beta, self.d_cutoff),
                z=OneEuroFilter(self.min_cutoff, self.beta, self.d_cutoff),
            )
            self._filters_3d[idx] = triple
        return triple.x.filter(x, t), triple.y.filter(y, t), triple.z.filter(z, t)
