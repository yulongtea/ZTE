from __future__ import annotations

import os
import threading
import time

import cv2

# 抑制 obsensor 模块在普通 USB 摄像头上的 "Camera index out of range" 噪音日志
if hasattr(cv2, "LOG_LEVEL_WARNING"):
    cv2.setLogLevel(cv2.LOG_LEVEL_WARNING)

_camera_lock = threading.Lock()


def parse_camera_source(camera: str):
    if camera.isdigit():
        return int(camera)
    return camera


def _camera_index_candidates(primary: int) -> list[int]:
    configured = os.getenv("CAMERA_INDEX_CANDIDATES", "0,1,2,3").strip()
    items: list[int] = []
    if configured:
        for raw in configured.split(","):
            raw = raw.strip()
            if raw.isdigit():
                items.append(int(raw))
    if primary not in items:
        items.insert(0, primary)
    # keep order and de-duplicate
    deduped: list[int] = []
    seen: set[int] = set()
    for idx in items:
        if idx in seen:
            continue
        seen.add(idx)
        deduped.append(idx)
    return deduped


def open_camera_capture(source, retries: int = 3, retry_delay: float = 1.0):
    source_candidates = [source]
    if isinstance(source, int):
        source_candidates = _camera_index_candidates(source)

    last_error: Exception | None = None
    with _camera_lock:
        for candidate in source_candidates:
            for attempt in range(retries):
                if isinstance(candidate, int):
                    cap = cv2.VideoCapture(candidate, cv2.CAP_V4L2)
                    if cap.isOpened():
                        # Some virtualized UVC webcams only stream reliably with MJPG over V4L2.
                        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                        cap.set(cv2.CAP_PROP_FPS, 30)
                        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                        if _wait_for_first_frame(cap, timeout=3.0):
                            return cap
                    cap.release()

                cap = cv2.VideoCapture(candidate)
                if cap.isOpened():
                    if _wait_for_first_frame(cap, timeout=3.0):
                        return cap
                    cap.release()

                if attempt < retries - 1:
                    time.sleep(retry_delay)

            last_error = RuntimeError(f"candidate failed: {candidate}")

    tried = ",".join(str(item) for item in source_candidates)
    raise RuntimeError(f"cannot open camera source: {source}; tried={tried}; last={last_error}")


def _wait_for_first_frame(cap, timeout: float = 3.0, interval: float = 0.5):
    """Try cap.read() repeatedly until success or *timeout* elapses."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        ok, _ = cap.read()
        if ok:
            return True
        time.sleep(interval)
    return False
