from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np

from app.vision.fall_detection import FallDetector, analyze_video_file
from app.vision.medication_detection import MedicationActionDetector


class VisionModule:
    """视觉模块（保留原跌倒/用药检测逻辑，仅做统一封装）。"""

    def __init__(
        self,
        pose_model_path: str = "models/yolov8n-pose.pt",
        enable_medication_detection: bool = True,
    ) -> None:
        self._fall_detector = FallDetector(model_path=pose_model_path)
        self._medication_detector: Optional[MedicationActionDetector] = (
            MedicationActionDetector() if enable_medication_detection else None
        )

    def analyze_video(self, video_path: str | Path, max_frames: int = 1200) -> Dict[str, Any]:
        return analyze_video_file(self._fall_detector, str(video_path), max_frames=max_frames)

    def analyze_frame(self, frame_bgr: np.ndarray) -> Dict[str, Any]:
        fall = self._fall_detector.analyze_frame(frame_bgr)
        output: Dict[str, Any] = {
            "timestamp": fall.timestamp,
            "fall_score": float(fall.fall_score),
            "is_fall": bool(fall.is_fall),
            "people_count": len(fall.people),
            "fall_latency_ms": float(fall.latency_ms),
        }
        if self._medication_detector is not None:
            med = self._medication_detector.analyze_frame(frame_bgr, fall)
            output.update(
                {
                    "medicine_score": float(med.medicine_score),
                    "is_taking_medicine": bool(med.is_taking_medicine),
                    "medication_triggered": bool(med.triggered_event),
                    "medication_latency_ms": float(med.latency_ms),
                }
            )
        return output

    def analyze_image_file(self, image_path: str | Path) -> Dict[str, Any]:
        frame = cv2.imread(str(image_path))
        if frame is None:
            raise RuntimeError(f"无法读取图片: {image_path}")
        return self.analyze_frame(frame)
