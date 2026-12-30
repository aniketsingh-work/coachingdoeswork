"""On-device MediaPipe Pose wrapper (Tasks API 3D BlazePose & legacy Solutions API)."""

from __future__ import annotations

import time
import urllib.request
from pathlib import Path
from typing import Any

from calisthenics_coach.core.geometry import Landmark, select_primary_subject
from calisthenics_coach.core.one_euro_filter import LandmarkSmoother

MODEL_URLS: dict[str, str] = {
    "lite": (
        "https://storage.googleapis.com/mediapipe-models/"
        "pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
    ),
    "full": (
        "https://storage.googleapis.com/mediapipe-models/"
        "pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task"
    ),
    "heavy": (
        "https://storage.googleapis.com/mediapipe-models/"
        "pose_landmarker/pose_landmarker_heavy/float16/latest/pose_landmarker_heavy.task"
    ),
}
MODELS_DIR = Path.home() / ".calisthenics_coach" / "models"


class PoseEstimator:
    """Extracts and 2D/3D-smooths 33 BlazePose landmarks from BGR frames in RAM."""

    def __init__(
        self,
        target_fps: float = 24.0,
        min_detection_confidence: float = 0.4,
        min_tracking_confidence: float = 0.4,
        min_presence_confidence: float = 0.4,
        model_tier: str = "full",
        model_path: Path | str | None = None,
    ) -> None:
        self.target_fps = max(1.0, target_fps)
        self.model_tier = model_tier if model_tier in MODEL_URLS else "full"
        self._min_interval = 1.0 / self.target_fps
        self._last_infer_ts: float = 0.0
        self._last_ts_ms: int = 0
        self._last_landmarks: dict[int, Landmark] | None = None
        self._smoother = LandmarkSmoother()

        self._backend: str = ""
        self._pose: Any = None
        self._min_det = min_detection_confidence
        self._min_trk = min_tracking_confidence
        self._min_pres = min_presence_confidence
        self._model_path = (
            Path(model_path) if model_path else MODELS_DIR / f"pose_landmarker_{self.model_tier}.task"
        )

    def _ensure_model(self) -> Path:
        if self._model_path.exists():
            return self._model_path
        self._model_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            urllib.request.urlretrieve(MODEL_URLS[self.model_tier], str(self._model_path))
            return self._model_path
        except Exception:
            # Offline fallback: reuse any already-cached pose_landmarker_*.task model
            for tier in ("full", "lite", "heavy"):
                candidate = MODELS_DIR / f"pose_landmarker_{tier}.task"
                if candidate.exists():
                    self.model_tier = tier
                    self._model_path = candidate
                    return candidate
            raise

    def start(self) -> None:
        """Initialize MediaPipe Pose lazily so unit tests don't require camera hardware."""
        if self._pose is not None:
            return
        import mediapipe as mp  # type: ignore

        if hasattr(mp, "solutions"):
            self._backend = "solutions"
            complexity = {"lite": 0, "full": 1, "heavy": 2}.get(self.model_tier, 1)
            self._pose = mp.solutions.pose.Pose(
                static_image_mode=False,
                model_complexity=complexity,
                smooth_landmarks=False,
                min_detection_confidence=self._min_det,
                min_tracking_confidence=self._min_trk,
            )
            return

        from mediapipe.tasks import python as mp_python  # type: ignore
        from mediapipe.tasks.python import vision  # type: ignore

        model_file = self._ensure_model()
        base_options = mp_python.BaseOptions(model_asset_path=str(model_file))
        options = vision.PoseLandmarkerOptions(
            base_options=base_options,
            running_mode=vision.RunningMode.VIDEO,
            num_poses=2,
            min_pose_detection_confidence=self._min_det,
            min_pose_presence_confidence=self._min_pres,
            min_tracking_confidence=self._min_trk,
        )
        self._backend = "tasks"
        self._pose = vision.PoseLandmarker.create_from_options(options)

    def close(self) -> None:
        if self._pose is not None:
            self._pose.close()
            self._pose = None
        self._smoother.reset()
        self._last_landmarks = None

    def process_frame(self, bgr_frame: Any, timestamp: float | None = None) -> dict[int, Landmark] | None:
        """Run pose inference (throttled to target_fps) and return 2D+3D smoothed landmarks."""
        if self._pose is None:
            self.start()

        now = timestamp if timestamp is not None else time.monotonic()
        if self._last_infer_ts > 0.0 and (now - self._last_infer_ts) < self._min_interval:
            return self._last_landmarks

        import cv2  # type: ignore

        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        self._last_infer_ts = now

        if self._backend == "solutions":
            rgb.flags.writeable = False
            result = self._pose.process(rgb)
            if not result.pose_landmarks:
                self._last_landmarks = None
                return None
            candidates = [result.pose_landmarks.landmark]
            world_candidates = [result.pose_world_landmarks.landmark] if result.pose_world_landmarks else [None]
        else:
            import mediapipe as mp  # type: ignore

            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts_ms = max(self._last_ts_ms + 1, int(now * 1000))
            self._last_ts_ms = ts_ms
            result = self._pose.detect_for_video(mp_image, ts_ms)
            if not result.pose_landmarks:
                self._last_landmarks = None
                return None
            candidates = result.pose_landmarks
            world_candidates = list(getattr(result, "pose_world_landmarks", []) or [])

        raw_detections: list[dict[int, Landmark]] = []
        for p_idx, lm_list in enumerate(candidates):
            w_list = world_candidates[p_idx] if p_idx < len(world_candidates) else None
            det: dict[int, Landmark] = {}
            for idx, lm in enumerate(lm_list):
                sx, sy = self._smoother.smooth(idx, float(lm.x), float(lm.y), now)
                wlm = w_list[idx] if w_list is not None and idx < len(w_list) else None
                if wlm is not None:
                    wx, wy, wz = self._smoother.smooth_3d(idx, float(wlm.x), float(wlm.y), float(wlm.z), now)
                else:
                    wx, wy, wz = None, None, None
                det[idx] = Landmark(
                    x=sx,
                    y=sy,
                    visibility=float(getattr(lm, "visibility", 1.0)),
                    z=float(getattr(lm, "z", 0.0)),
                    wx=wx,
                    wy=wy,
                    wz=wz,
                )
            raw_detections.append(det)

        self._last_landmarks = select_primary_subject(raw_detections)
        return self._last_landmarks
