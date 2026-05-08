from __future__ import annotations

import math
import os
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from app.runtime.bootstrap import get_ort_providers

try:
    import onnxruntime as ort
except Exception:
    ort = None


COCO_KEYPOINT_EDGES: Tuple[Tuple[int, int], ...] = (
    (0, 1),
    (0, 2),
    (1, 3),
    (2, 4),
    (5, 6),
    (5, 7),
    (7, 9),
    (6, 8),
    (8, 10),
    (5, 11),
    (6, 12),
    (11, 12),
    (11, 13),
    (13, 15),
    (12, 14),
    (14, 16),
)


@dataclass
class PersonPose:
    bbox_xyxy: Tuple[float, float, float, float]
    keypoints_xy: np.ndarray
    keypoints_conf: np.ndarray
    confidence: float


@dataclass
class FrameAnalysis:
    timestamp: float
    fall_score: float
    is_fall: bool
    people: List[PersonPose]
    latency_ms: float


class _OnnxPoseBackend:
    backend_name = "onnxruntime"

    def __init__(self, model_path: str) -> None:
        if ort is None:
            raise RuntimeError("onnxruntime is not installed, cannot initialize ONNX pose detector")

        self.model_path = model_path
        self.providers_requested = _preferred_onnx_providers()
        self.session = ort.InferenceSession(model_path, providers=self.providers_requested)
        self.providers_active = self.session.get_providers()
        self.runtime = ",".join(self.providers_active)
        self.input_name = self.session.get_inputs()[0].name
        input_shape = self.session.get_inputs()[0].shape
        self.input_height = int(input_shape[2] or 640)
        self.input_width = int(input_shape[3] or 640)

    def infer(self, frame: np.ndarray, conf_thres: float, iou_thres: float) -> List[PersonPose]:
        image, scale, pad = self._preprocess(frame)
        pred = self.session.run(None, {self.input_name: image})[0]
        return self._decode_people(pred[0], frame.shape[:2], scale=scale, pad=pad, conf_thres=conf_thres, iou_thres=iou_thres)

    def _preprocess(self, frame: np.ndarray) -> Tuple[np.ndarray, float, Tuple[float, float]]:
        image, scale, pad = _letterbox(frame, new_shape=(self.input_height, self.input_width))
        image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        image = image.transpose(2, 0, 1)[None]
        image = np.ascontiguousarray(image, dtype=np.float32) / 255.0
        return image, scale, pad

    def _decode_people(
        self,
        predictions: np.ndarray,
        original_shape: Tuple[int, int],
        scale: float,
        pad: Tuple[float, float],
        conf_thres: float,
        iou_thres: float,
    ) -> List[PersonPose]:
        candidates = predictions.transpose(1, 0)
        if candidates.size == 0:
            return []
        scores = candidates[:, 4]
        keep = scores >= conf_thres
        candidates = candidates[keep]
        scores = scores[keep]
        if candidates.size == 0:
            return []

        boxes_xyxy = _xywh_to_xyxy(candidates[:, :4])
        keep_indices = _numpy_nms(boxes_xyxy, scores, iou_thres=iou_thres)
        if keep_indices.size == 0:
            return []

        det = candidates[keep_indices]
        boxes = boxes_xyxy[keep_indices].copy()
        boxes[:, [0, 2]] = (boxes[:, [0, 2]] - pad[0]) / scale
        boxes[:, [1, 3]] = (boxes[:, [1, 3]] - pad[1]) / scale
        boxes[:, [0, 2]] = np.clip(boxes[:, [0, 2]], 0.0, float(original_shape[1]))
        boxes[:, [1, 3]] = np.clip(boxes[:, [1, 3]], 0.0, float(original_shape[0]))

        keypoints = det[:, 5:].reshape(-1, 17, 3).copy()
        keypoints[..., 0] = (keypoints[..., 0] - pad[0]) / scale
        keypoints[..., 1] = (keypoints[..., 1] - pad[1]) / scale
        keypoints[..., 0] = np.clip(keypoints[..., 0], 0.0, float(original_shape[1]))
        keypoints[..., 1] = np.clip(keypoints[..., 1], 0.0, float(original_shape[0]))

        people: List[PersonPose] = []
        for idx in range(len(det)):
            people.append(
                PersonPose(
                    bbox_xyxy=tuple(float(v) for v in boxes[idx]),
                    keypoints_xy=keypoints[idx, :, :2].astype(np.float32),
                    keypoints_conf=keypoints[idx, :, 2].astype(np.float32),
                    confidence=float(scores[keep_indices[idx]]),
                )
            )
        return people


def _preferred_onnx_providers() -> List[str]:
    if ort is None:
        return []
    configured = os.getenv("FALL_ONNX_PROVIDERS", "").strip()
    if configured:
        available = set(ort.get_available_providers())
        requested = [item.strip() for item in configured.split(",") if item.strip()]
        providers = [provider for provider in requested if provider in available]
        if providers:
            if "CPUExecutionProvider" not in providers:
                providers.append("CPUExecutionProvider")
            return providers
    return get_ort_providers(ort)


def _resolve_pose_runtime_path(model_path: str) -> str:
    root, ext = os.path.splitext(model_path)
    if ext.lower() == ".onnx":
        return model_path
    onnx_candidate = root + ".onnx"
    if os.path.exists(onnx_candidate):
        return onnx_candidate
    raise RuntimeError(
        f"ONNX pose model not found: {onnx_candidate}. "
        f"Please export it from {model_path} before running fall detection."
    )


def _letterbox(
    frame: np.ndarray,
    new_shape: Tuple[int, int] = (640, 640),
    color: Tuple[int, int, int] = (114, 114, 114),
) -> Tuple[np.ndarray, float, Tuple[float, float]]:
    shape = frame.shape[:2]  # (h, w)
    scale = min(new_shape[0] / shape[0], new_shape[1] / shape[1])
    resized_shape = (int(round(shape[1] * scale)), int(round(shape[0] * scale)))
    dw = new_shape[1] - resized_shape[0]
    dh = new_shape[0] - resized_shape[1]
    dw /= 2.0
    dh /= 2.0

    if shape[::-1] != resized_shape:
        frame = cv2.resize(frame, resized_shape, interpolation=cv2.INTER_LINEAR)

    top = int(round(dh - 0.1))
    bottom = int(round(dh + 0.1))
    left = int(round(dw - 0.1))
    right = int(round(dw + 0.1))
    frame = cv2.copyMakeBorder(frame, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
    return frame, scale, (dw, dh)


def _xywh_to_xyxy(boxes_xywh: np.ndarray) -> np.ndarray:
    boxes = boxes_xywh.astype(np.float32).copy()
    boxes[:, 0] = boxes_xywh[:, 0] - boxes_xywh[:, 2] / 2.0
    boxes[:, 1] = boxes_xywh[:, 1] - boxes_xywh[:, 3] / 2.0
    boxes[:, 2] = boxes_xywh[:, 0] + boxes_xywh[:, 2] / 2.0
    boxes[:, 3] = boxes_xywh[:, 1] + boxes_xywh[:, 3] / 2.0
    return boxes


def _numpy_nms(
    boxes_xyxy: np.ndarray,
    scores: np.ndarray,
    iou_thres: float,
    max_det: int = 300,
) -> np.ndarray:
    if len(boxes_xyxy) == 0:
        return np.empty((0,), dtype=np.int32)

    x1 = boxes_xyxy[:, 0]
    y1 = boxes_xyxy[:, 1]
    x2 = boxes_xyxy[:, 2]
    y2 = boxes_xyxy[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = scores.argsort()[::-1]
    keep: List[int] = []

    while order.size > 0 and len(keep) < max_det:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break

        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        inter_w = np.maximum(0.0, xx2 - xx1)
        inter_h = np.maximum(0.0, yy2 - yy1)
        inter = inter_w * inter_h
        union = areas[i] + areas[order[1:]] - inter + 1e-6
        iou = inter / union
        order = order[1:][iou <= iou_thres]

    return np.asarray(keep, dtype=np.int32)


class FallDetector:
    def __init__(
        self,
        model_path: str = "yolov8n-pose.pt",
        conf_thres: float = 0.3,
        iou_thres: float = 0.45,
        score_window: int = 6,
        fall_threshold: float = 0.60,
        min_consecutive_fall_frames: int = 4,
        immediate_fall_threshold: float = 0.84,
    ) -> None:
        self.requested_model_path = model_path
        self.model_path = _resolve_pose_runtime_path(model_path)
        self.conf_thres = conf_thres
        self.iou_thres = iou_thres
        self.fall_threshold = fall_threshold
        self.min_consecutive_fall_frames = min_consecutive_fall_frames
        self.immediate_fall_threshold = immediate_fall_threshold
        self.score_history: Deque[float] = deque(maxlen=score_window)
        self.consecutive_fall_frames = 0
        self.backend = self._build_backend(self.model_path)
        self.backend_name = self.backend.backend_name
        self.runtime = self.backend.runtime

    def analyze_frame(self, frame: np.ndarray) -> FrameAnalysis:
        start = time.time()
        people = self.backend.infer(frame, conf_thres=self.conf_thres, iou_thres=self.iou_thres)
        raw_score = max((self._pose_fall_score(p) for p in people), default=0.0)
        self.score_history.append(raw_score)
        smoothed = float(sum(self.score_history) / len(self.score_history))
        if smoothed >= self.fall_threshold or raw_score >= self.immediate_fall_threshold:
            self.consecutive_fall_frames += 1
        else:
            self.consecutive_fall_frames = 0
        is_fall = (
            self.consecutive_fall_frames >= self.min_consecutive_fall_frames
            or (raw_score >= self.immediate_fall_threshold and smoothed >= self.fall_threshold * 0.9)
        )
        return FrameAnalysis(
            timestamp=time.time(),
            fall_score=smoothed,
            is_fall=is_fall,
            people=people,
            latency_ms=(time.time() - start) * 1000.0,
        )

    def _build_backend(self, model_path: str):
        return _OnnxPoseBackend(model_path)

    def draw_overlay(self, frame: np.ndarray, analysis: FrameAnalysis) -> np.ndarray:
        return self.draw_overlay_with_state(frame, analysis)

    def draw_overlay_with_state(
        self,
        frame: np.ndarray,
        analysis: FrameAnalysis,
        *,
        highlight: str = "normal",
        label_override: Optional[str] = None,
        score_override: Optional[float] = None,
    ) -> np.ndarray:
        out = frame.copy()
        fall_color = (0, 0, 255)
        normal_color = (255, 180, 0)
        medicine_color = (0, 215, 255)
        if highlight == "fall" or analysis.is_fall:
            state = "FALL DETECTED"
            color = fall_color
        elif highlight == "medication":
            state = "MEDICATION"
            color = medicine_color
        else:
            state = "Monitoring"
            color = normal_color

        for person in analysis.people:
            x1, y1, x2, y2 = person.bbox_xyxy
            cv2.rectangle(out, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
            self._draw_skeleton(out, person, color=color)
        cv2.putText(
            out,
            f"{label_override or state} | score={(score_override if score_override is not None else analysis.fall_score):.2f}",
            (20, 32),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.9,
            color,
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            out,
            f"latency={analysis.latency_ms:.1f}ms",
            (20, 60),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (240, 240, 240),
            2,
            cv2.LINE_AA,
        )
        return out

    def _pose_fall_score(self, person: PersonPose) -> float:
        x1, y1, x2, y2 = person.bbox_xyxy
        width = max(1.0, x2 - x1)
        height = max(1.0, y2 - y1)
        aspect_ratio = width / height
        shoulder = self._center_of_pair(person, 5, 6)
        hip = self._center_of_pair(person, 11, 12)
        knee = self._center_of_pair(person, 13, 14)
        ankle = self._center_of_pair(person, 15, 16)
        head = self._center_of_pair(person, 0, 1, kp_conf_thres=0.12) or self._center_of_pair(person, 0, 2, kp_conf_thres=0.12)
        ratio_score = float(np.clip((aspect_ratio - 0.55) / 0.65, 0.0, 1.0))

        if shoulder is None or hip is None:
            return float(min(ratio_score, 0.55))

        sx, sy = shoulder
        hx, hy = hip
        torso_vec = np.array([sx - hx, sy - hy], dtype=np.float32)
        torso_len = float(np.linalg.norm(torso_vec) + 1e-6)
        vertical = np.array([0.0, -1.0], dtype=np.float32)
        cos_theta = float(np.dot(torso_vec / torso_len, vertical))
        angle_to_vertical = math.degrees(math.acos(max(-1.0, min(1.0, cos_theta))))

        if ankle is not None:
            _, ay = ankle
            upright_body_span = ay - sy
            clearly_upright = (
                sy < hy < ay
                and upright_body_span >= height * 0.50
                and angle_to_vertical <= 30.0
                and aspect_ratio < 1.15
            )
            if clearly_upright:
                return float(min(ratio_score * 0.25, 0.18))

        if knee is not None and ankle is not None:
            _, ky = knee
            _, ay = ankle
            seated_like = (
                sy < hy < ky <= ay + height * 0.10
                and angle_to_vertical <= 36.0
                and aspect_ratio < 1.28
            )
            if seated_like:
                return float(min(0.18 + ratio_score * 0.22, 0.26))

        angle_score = float(np.clip((angle_to_vertical - 25.0) / 50.0, 0.0, 1.0))
        torso_vertical_span = abs(sy - hy)
        compact_score = float(1.0 - np.clip(torso_vertical_span / max(1.0, height * 0.45), 0.0, 1.0))
        torso_center_y = (sy + hy) / 2.0
        low_center_score = float(
            np.clip((torso_center_y - (y1 + height * 0.35)) / max(1.0, height * 0.35), 0.0, 1.0)
        )
        low_head_score = 0.0
        if head is not None:
            _, head_y = head
            low_head_score = float(
                np.clip((head_y - (y1 + height * 0.16)) / max(1.0, height * 0.34), 0.0, 1.0)
            )

        leg_collapse_score = 0.0
        if knee is not None and ankle is not None:
            _, ky = knee
            _, ay = ankle
            leg_span = max(0.0, ay - hy)
            leg_collapse_score = float(1.0 - np.clip(leg_span / max(1.0, height * 0.34), 0.0, 1.0))

        return float(
            0.30 * ratio_score
            + 0.28 * angle_score
            + 0.16 * compact_score
            + 0.10 * low_center_score
            + 0.10 * low_head_score
            + 0.06 * leg_collapse_score
        )

    @staticmethod
    def _center_of_pair(person: PersonPose, a: int, b: int, kp_conf_thres: float = 0.2) -> Optional[Tuple[float, float]]:
        ca = float(person.keypoints_conf[a])
        cb = float(person.keypoints_conf[b])
        if ca < kp_conf_thres and cb < kp_conf_thres:
            return None
        xa, ya = person.keypoints_xy[a]
        xb, yb = person.keypoints_xy[b]
        return float((xa + xb) / 2.0), float((ya + yb) / 2.0)

    @staticmethod
    def _draw_skeleton(frame: np.ndarray, person: PersonPose, color: Tuple[int, int, int]) -> None:
        for i, (x, y) in enumerate(person.keypoints_xy):
            if float(person.keypoints_conf[i]) < 0.2:
                continue
            cv2.circle(frame, (int(x), int(y)), 3, color, -1)
        for a, b in COCO_KEYPOINT_EDGES:
            if float(person.keypoints_conf[a]) < 0.2 or float(person.keypoints_conf[b]) < 0.2:
                continue
            xa, ya = person.keypoints_xy[a]
            xb, yb = person.keypoints_xy[b]
            cv2.line(frame, (int(xa), int(ya)), (int(xb), int(yb)), color, 2)


def analyze_video_file(
    detector: FallDetector,
    file_path: str,
    max_frames: int = 1200,
    event_cooldown_s: float = 5.0,
) -> Dict[str, object]:
    cap = cv2.VideoCapture(file_path)
    if not cap.isOpened():
        raise RuntimeError(f"cannot open video: {file_path}")

    events: List[Dict[str, object]] = []
    last_event_ts = 0.0
    frame_index = 0
    start = time.time()
    while frame_index < max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        analysis = detector.analyze_frame(frame)
        if analysis.is_fall and (analysis.timestamp - last_event_ts >= event_cooldown_s):
            events.append(
                {
                    "type": "fall_detected",
                    "ts": int(analysis.timestamp),
                    "score": round(analysis.fall_score, 4),
                    "frame_index": frame_index,
                }
            )
            last_event_ts = analysis.timestamp
        frame_index += 1
    cap.release()
    return {"events": events, "latency_ms": int((time.time() - start) * 1000.0), "frames": frame_index}
