from __future__ import annotations

import enum
import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, Optional, Tuple

import cv2
import numpy as np

from app.vision.fall_detection import FrameAnalysis, PersonPose


@dataclass
class MedicationAnalysis:
    timestamp: float
    medicine_score: float
    raw_score: float
    is_taking_medicine: bool
    triggered_event: bool
    hand_side: str
    object_score: float
    latency_ms: float


class _MedicationState(enum.Enum):
    """State machine states for medication-taking detection."""
    IDLE = "idle"
    HAND_RAISING = "hand_raising"
    NEAR_MOUTH = "near_mouth"
    TAKING_MEDICINE = "taking_medicine"


class MedicationActionDetector:
    """Improved medication-taking action detector with temporal smoothing,
    trajectory tracking, state machine logic, and adaptive thresholds.

    Scoring weights (rebalanced from original):
      - 40%: hand near mouth (increased — primary signal)
      - 20%: raised hand
      - 15%: elbow bending
      - 10%: face side alignment
      - 10%: object in hand (increased — combined color + edge detection)
      -  5%: wrist velocity toward mouth (new — motion trajectory signal)
    """

    # -- scoring weights --
    _W_NEAR_MOUTH: float = 0.40
    _W_RAISED_HAND: float = 0.20
    _W_ELBOW_BEND: float = 0.15
    _W_FACE_SIDE: float = 0.10
    _W_OBJECT: float = 0.10
    _W_VELOCITY: float = 0.05

    def __init__(
        self,
        *,
        score_window: int = 10,
        candidate_threshold: float = 0.34,
        action_threshold: float = 0.46,
        min_consecutive_frames: int = 2,
        cooldown_s: float = 75.0,
        highlight_hold_s: float = 2.5,
        ema_alpha: float = 0.32,
        velocity_window: int = 5,
        state_timeout_s: float = 3.6,
        sustained_mouth_frames: int = 1,
    ) -> None:
        self.candidate_threshold = candidate_threshold
        self.action_threshold = action_threshold
        self.min_consecutive_frames = min_consecutive_frames
        self.cooldown_s = cooldown_s
        self.highlight_hold_s = highlight_hold_s
        self.ema_alpha = ema_alpha

        # Temporal smoothing via exponential moving average
        self._ema_score: float = 0.0
        self._ema_initialized: bool = False

        # Raw score history (kept for diagnostics / logging)
        self.score_history: Deque[float] = deque(maxlen=score_window)

        self.consecutive_candidate_frames = 0
        self._last_event_ts = 0.0
        self._highlight_until = 0.0

        # -- trajectory / velocity tracking per person --
        # Maps person identity (approximated by bbox center proximity) to tracker
        self._person_trackers: Dict[int, _PersonTracker] = {}
        self._velocity_window = velocity_window

        # -- state machine --
        self._state = _MedicationState.IDLE
        self._state_enter_ts: float = time.time()
        self._state_timeout_s = state_timeout_s
        self._sustained_mouth_count = 0
        self._sustained_mouth_required = sustained_mouth_frames

    # --------------------------------------------------------------------- #
    # Public API
    # --------------------------------------------------------------------- #

    def analyze_frame(self, frame: np.ndarray, pose_analysis: FrameAnalysis) -> MedicationAnalysis:
        started = time.time()
        raw_score = 0.0
        hand_side = "unknown"
        object_score = 0.0

        # Clean up stale person trackers
        now = time.time()
        stale_ids = [
            pid for pid, trk in self._person_trackers.items()
            if now - trk.last_seen > 2.0
        ]
        for pid in stale_ids:
            del self._person_trackers[pid]

        for person in pose_analysis.people:
            person_score, person_side, person_object_score = self._score_person(
                frame, person,
            )
            if person_score > raw_score:
                raw_score = person_score
                hand_side = person_side
                object_score = person_object_score

        # -- temporal smoothing: exponential moving average ----------------
        self.score_history.append(raw_score)
        if not self._ema_initialized:
            self._ema_score = raw_score
            self._ema_initialized = True
        else:
            a = self.ema_alpha
            self._ema_score = a * raw_score + (1.0 - a) * self._ema_score
        smoothed = self._ema_score

        # -- consecutive-frame counting ------------------------------------
        if smoothed >= self.candidate_threshold and raw_score >= self.candidate_threshold * 0.74:
            self.consecutive_candidate_frames += 1
        else:
            # Allow a single-frame dropout without full reset
            self.consecutive_candidate_frames = max(0, self.consecutive_candidate_frames - 1)

        # -- state machine transition --------------------------------------
        self._update_state(max(raw_score, smoothed), now)

        # -- event triggering ----------------------------------------------
        triggered_event = False
        if (
            self._state == _MedicationState.TAKING_MEDICINE
            and smoothed >= self.action_threshold
            and self.consecutive_candidate_frames >= self.min_consecutive_frames
            and now - self._last_event_ts >= self.cooldown_s
        ):
            self._last_event_ts = now
            self._highlight_until = now + self.highlight_hold_s
            triggered_event = True
            # Reset state machine after confirmed event
            self._transition(_MedicationState.IDLE, now)

        is_visual_active = bool(
            triggered_event
            or (self._state in {_MedicationState.NEAR_MOUTH, _MedicationState.TAKING_MEDICINE} and smoothed >= self.candidate_threshold * 0.88)
            or (now < self._highlight_until and smoothed >= self.candidate_threshold * 0.80)
        )

        return MedicationAnalysis(
            timestamp=now,
            medicine_score=smoothed,
            raw_score=raw_score,
            is_taking_medicine=is_visual_active,
            triggered_event=triggered_event,
            hand_side=hand_side,
            object_score=object_score,
            latency_ms=(time.time() - started) * 1000.0,
        )

    # --------------------------------------------------------------------- #
    # State machine
    # --------------------------------------------------------------------- #

    def _transition(self, new_state: _MedicationState, now: float) -> None:
        self._state = new_state
        self._state_enter_ts = now
        if new_state == _MedicationState.NEAR_MOUTH:
            self._sustained_mouth_count = 0

    def _update_state(self, raw_score: float, now: float) -> None:
        elapsed = now - self._state_enter_ts

        # Auto-timeout from any non-IDLE state back to IDLE
        if self._state != _MedicationState.IDLE and elapsed > self._state_timeout_s:
            self._transition(_MedicationState.IDLE, now)
            return

        if self._state == _MedicationState.IDLE:
            if raw_score >= self.candidate_threshold * 0.92:
                self._transition(_MedicationState.HAND_RAISING, now)

        elif self._state == _MedicationState.HAND_RAISING:
            if raw_score < self.candidate_threshold * 0.52:
                self._transition(_MedicationState.IDLE, now)
            elif raw_score >= self.candidate_threshold * 1.04:
                self._transition(_MedicationState.NEAR_MOUTH, now)

        elif self._state == _MedicationState.NEAR_MOUTH:
            if raw_score < self.candidate_threshold * 0.48:
                self._transition(_MedicationState.IDLE, now)
            else:
                self._sustained_mouth_count += 1
                if self._sustained_mouth_count >= self._sustained_mouth_required:
                    self._transition(_MedicationState.TAKING_MEDICINE, now)

        # TAKING_MEDICINE is handled externally (triggers event then resets)
        elif self._state == _MedicationState.TAKING_MEDICINE:
            if raw_score < self.candidate_threshold * 0.5:
                self._transition(_MedicationState.IDLE, now)

    # --------------------------------------------------------------------- #
    # Per-person scoring
    # --------------------------------------------------------------------- #

    def _score_person(
        self, frame: np.ndarray, person: PersonPose,
    ) -> Tuple[float, str, float]:
        x1, y1, x2, y2 = person.bbox_xyxy
        width = max(1.0, x2 - x1)
        height = max(1.0, y2 - y1)
        torso_len = height  # approximate torso normalization

        mouth = self._mouth_center(person)
        if mouth is None:
            return 0.0, "unknown", 0.0

        shoulder_center = self._center_of_pair(person, 5, 6)

        best_score = 0.0
        best_side = "unknown"
        best_object_score = 0.0

        # Get or create person tracker
        person_id = self._identify_person(person)
        tracker = self._get_tracker(person_id, person)

        for side, wrist_idx, elbow_idx, shoulder_idx in (
            ("left", 9, 7, 5),
            ("right", 10, 8, 6),
        ):
            wrist = self._point(person, wrist_idx)
            shoulder = self._point(person, shoulder_idx)
            if wrist is None or shoulder is None:
                continue

            # -- adaptive thresholds based on person bbox size -------------
            size_scale = max(0.72, min(1.45, torso_len / 300.0))

            mouth_dist = self._distance(wrist, mouth)
            near_mouth_thresh = max(34.0, width * 0.40) * size_scale
            near_mouth_score = float(
                np.clip(1.0 - mouth_dist / near_mouth_thresh, 0.0, 1.0)
            )

            raised_thresh_height = max(18.0, height * 0.22) * size_scale
            raised_hand_score = float(
                np.clip(
                    (shoulder[1] + height * 0.08 - wrist[1]) / raised_thresh_height,
                    0.0, 1.0,
                )
            )

            elbow = self._point(person, elbow_idx)
            elbow_bend_score = self._elbow_bend_score(shoulder, elbow, wrist)

            face_side_score = 0.0
            if shoulder_center is not None:
                face_side_thresh = max(24.0, width * 0.24) * size_scale
                face_side_score = float(
                    np.clip(
                        1.0 - abs(wrist[0] - mouth[0]) / face_side_thresh,
                        0.0, 1.0,
                    )
                )

            object_score = self._handheld_object_score(frame, wrist, width, height)

            # -- wrist velocity toward mouth --------------------------------
            tracker.update_wrist(side, wrist, now := time.time())
            velocity_score = tracker.velocity_toward_mouth(side, mouth)

            score = (
                self._W_NEAR_MOUTH * near_mouth_score
                + self._W_RAISED_HAND * raised_hand_score
                + self._W_ELBOW_BEND * elbow_bend_score
                + self._W_FACE_SIDE * face_side_score
                + self._W_OBJECT * object_score
                + self._W_VELOCITY * velocity_score
            )

            # Recall-first boost: if the hand truly reaches the mouth region,
            # let moderate object / motion evidence lift the score instead of
            # forcing a single sharp trigger.
            if near_mouth_score >= 0.58:
                score += 0.06
            if near_mouth_score >= 0.72 and (object_score >= 0.12 or velocity_score >= 0.12):
                score += 0.08
            if raised_hand_score >= 0.35 and near_mouth_score >= 0.65:
                score += 0.05

            if score > best_score:
                best_score = score
                best_side = side
                best_object_score = object_score

        # -- adaptive aspect-ratio penalty ---------------------------------
        # Instead of a hard cutoff at 1.28, use a smooth ramp that considers
        # whether the person's head is low (sitting posture).
        aspect = width / height
        if aspect > 1.35:
            # Strong penalty only for very wide bboxes (likely lying down)
            best_score *= 0.65
        elif aspect > 1.15:
            # Gradual penalty for intermediate aspect ratios
            t = (aspect - 1.15) / 0.20  # 0..1
            best_score *= (1.0 - 0.35 * t)  # 1.0 down to 0.65

        return (
            float(np.clip(best_score, 0.0, 1.0)),
            best_side,
            float(np.clip(best_object_score, 0.0, 1.0)),
        )

    # --------------------------------------------------------------------- #
    # Person identity (simple bbox-center proximity)
    # --------------------------------------------------------------------- #

    @staticmethod
    def _person_center(person: PersonPose) -> Tuple[float, float]:
        x1, y1, x2, y2 = person.bbox_xyxy
        return (x1 + x2) * 0.5, (y1 + y2) * 0.5

    def _identify_person(self, person: PersonPose) -> int:
        cx, cy = self._person_center(person)
        best_id = -1
        best_dist = 80.0  # max association distance in pixels
        for pid, trk in self._person_trackers.items():
            d = math.hypot(cx - trk.last_cx, cy - trk.last_cy)
            if d < best_dist:
                best_dist = d
                best_id = pid
        if best_id < 0:
            best_id = len(self._person_trackers) + 1
        return best_id

    def _get_tracker(self, person_id: int, person: PersonPose) -> _PersonTracker:
        if person_id not in self._person_trackers:
            self._person_trackers[person_id] = _PersonTracker(
                window=self._velocity_window,
            )
        trk = self._person_trackers[person_id]
        trk.last_seen = time.time()
        cx, cy = self._person_center(person)
        trk.last_cx = cx
        trk.last_cy = cy
        return trk

    # --------------------------------------------------------------------- #
    # Keypoint helpers
    # --------------------------------------------------------------------- #

    def _mouth_center(self, person: PersonPose) -> Optional[Tuple[float, float]]:
        candidates = []
        for idx in (0, 1, 2, 3, 4):
            point = self._point(person, idx, min_conf=0.18)
            if point is not None:
                candidates.append(point)
        if not candidates:
            return None
        xs = [p[0] for p in candidates]
        ys = [p[1] for p in candidates]
        return float(sum(xs) / len(xs)), float(sum(ys) / len(ys) + 6.0)

    def _point(
        self, person: PersonPose, idx: int, min_conf: float = 0.22,
    ) -> Optional[Tuple[float, float]]:
        if float(person.keypoints_conf[idx]) < min_conf:
            return None
        x, y = person.keypoints_xy[idx]
        return float(x), float(y)

    def _center_of_pair(
        self,
        person: PersonPose,
        a: int,
        b: int,
        min_conf: float = 0.18,
    ) -> Optional[Tuple[float, float]]:
        pa = self._point(person, a, min_conf=min_conf)
        pb = self._point(person, b, min_conf=min_conf)
        if pa is None and pb is None:
            return None
        if pa is None:
            return pb
        if pb is None:
            return pa
        return float((pa[0] + pb[0]) / 2.0), float((pa[1] + pb[1]) / 2.0)

    def _elbow_bend_score(
        self,
        shoulder: Tuple[float, float],
        elbow: Optional[Tuple[float, float]],
        wrist: Tuple[float, float],
    ) -> float:
        if elbow is None:
            return 0.0
        upper = np.array(
            [shoulder[0] - elbow[0], shoulder[1] - elbow[1]], dtype=np.float32,
        )
        lower = np.array(
            [wrist[0] - elbow[0], wrist[1] - elbow[1]], dtype=np.float32,
        )
        upper_norm = float(np.linalg.norm(upper) + 1e-6)
        lower_norm = float(np.linalg.norm(lower) + 1e-6)
        cosine = float(np.dot(upper / upper_norm, lower / lower_norm))
        angle = math.degrees(math.acos(max(-1.0, min(1.0, cosine))))
        return float(np.clip((130.0 - angle) / 70.0, 0.0, 1.0))

    # --------------------------------------------------------------------- #
    # Improved handheld object detection (color variance + edge density)
    # --------------------------------------------------------------------- #

    def _handheld_object_score(
        self,
        frame: np.ndarray,
        wrist: Tuple[float, float],
        width: float,
        height: float,
    ) -> float:
        radius = int(max(14.0, min(width, height) * 0.06))
        cx, cy = int(wrist[0]), int(wrist[1])
        x1 = max(0, cx - radius)
        y1 = max(0, cy - radius)
        x2 = min(frame.shape[1], cx + radius)
        y2 = min(frame.shape[0], cy + radius)
        patch = frame[y1:y2, x1:x2]
        if patch.size == 0:
            return 0.0

        # -- edge density --------------------------------------------------
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 50, 130)
        edge_density = float(np.count_nonzero(edges)) / float(edges.size + 1e-6)

        # -- color variance across channels --------------------------------
        # A hand holding a pill bottle or blister pack tends to have higher
        # per-channel variance than bare skin.
        chans = cv2.split(patch)
        color_var = sum(float(np.var(c)) for c in chans) / (3.0 * 255.0 * 255.0)

        # -- saturation check (skin is low-saturation; objects are higher) --
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        sat_mean = float(np.mean(hsv[:, :, 1])) / 255.0

        # Combined: edge density contributes most, color var and saturation
        # add discriminative power for distinguishing objects from bare hand.
        raw = (
            0.40 * min(edge_density * 5.0, 1.0)
            + 0.30 * min(color_var * 3.0, 1.0)
            + 0.30 * sat_mean
        )
        return float(np.clip(raw, 0.0, 1.0))

    # --------------------------------------------------------------------- #
    # Utilities
    # --------------------------------------------------------------------- #

    @staticmethod
    def _distance(a: Tuple[float, float], b: Tuple[float, float]) -> float:
        return float(math.hypot(a[0] - b[0], a[1] - b[1]))


# ------------------------------------------------------------------------- #
# Per-person wrist trajectory tracker
# ------------------------------------------------------------------------- #

class _PersonTracker:
    """Tracks wrist positions over time to compute velocity toward the mouth."""

    __slots__ = (
        "last_cx", "last_cy", "last_seen",
        "_wrist_history",
    )

    def __init__(self, window: int = 5) -> None:
        self.last_cx: float = 0.0
        self.last_cy: float = 0.0
        self.last_seen: float = 0.0
        # Deque of (timestamp, (x, y)) per side
        self._wrist_history: Dict[str, Deque[Tuple[float, Tuple[float, float]]]] = {
            "left": deque(maxlen=window),
            "right": deque(maxlen=window),
        }

    def update_wrist(
        self, side: str, pos: Tuple[float, float], ts: float,
    ) -> None:
        self._wrist_history[side].append((ts, pos))

    def velocity_toward_mouth(
        self, side: str, mouth: Tuple[float, float],
    ) -> float:
        """Return a 0..1 score indicating how fast the wrist is moving toward
        the mouth.  A value near 1 means rapid approach; near 0 means no
        relevant motion."""
        hist = self._wrist_history[side]
        if len(hist) < 2:
            return 0.0

        # Use the oldest and newest samples for a stable velocity estimate.
        t_old, pos_old = hist[0]
        t_new, pos_new = hist[-1]
        dt = t_new - t_old
        if dt < 0.01:
            return 0.0

        # Vector from old position to mouth
        dx_to_mouth = mouth[0] - pos_old[0]
        dy_to_mouth = mouth[1] - pos_old[1]
        dist_old = math.hypot(dx_to_mouth, dy_to_mouth) + 1e-6

        # Actual displacement
        dx = pos_new[0] - pos_old[0]
        dy = pos_new[1] - pos_old[1]
        speed = math.hypot(dx, dy) / dt  # pixels / second

        # Project displacement onto direction toward mouth
        dot = dx * dx_to_mouth + dy * dy_to_mouth
        approach_ratio = dot / (dist_old * dist_old)  # 1.0 = directly toward mouth

        # Also check that the wrist is getting closer
        dist_new = math.hypot(mouth[0] - pos_new[0], mouth[1] - pos_new[1])
        getting_closer = dist_new < dist_old

        if not getting_closer:
            return 0.0

        # Scale speed: ~150 px/s is a typical hand-to-mouth speed; cap at 300
        speed_score = min(speed / 200.0, 1.0)
        direction_score = max(0.0, approach_ratio)

        return float(np.clip(speed_score * 0.5 + direction_score * 0.5, 0.0, 1.0))
