from __future__ import annotations

import argparse
import json
import time
from typing import Optional

import cv2

from app.integration.event_bridge import JavaBridgeConfig, JavaToolBridge
from app.runtime.events import build_video_event
from app.vision.camera_source import open_camera_capture, parse_camera_source
from app.vision.fall_detection import FallDetector


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="YOLO pose based fall detection from camera")
    parser.add_argument("--camera", default="0", help="camera index or stream url, default=0")
    parser.add_argument("--model", default="yolov8n-pose.pt", help="YOLO pose model path or name")
    parser.add_argument("--event-cooldown", type=float, default=8.0, help="seconds between repeated fall alerts")
    parser.add_argument("--show-window", action="store_true", help="show cv2 window with skeleton overlay")
    parser.add_argument("--send-java", action="store_true", help="send fall events to Java /api/agent/tools/execute")
    parser.add_argument("--java-base-url", default="http://localhost:8080", help="Java service base URL")
    parser.add_argument("--java-user-id", type=int, default=1, help="user id for risk event writing")
    parser.add_argument("--java-session-id", type=int, default=0, help="optional session id; 0 means null")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    source = parse_camera_source(args.camera)
    detector = FallDetector(model_path=args.model)
    cap = open_camera_capture(source)
    print(
        json.dumps(
            {
                "detector_backend": detector.backend_name,
                "runtime": detector.runtime,
                "model_path": detector.model_path,
            },
            ensure_ascii=False,
        )
    )

    bridge: Optional[JavaToolBridge] = None
    if args.send_java:
        bridge = JavaToolBridge(
            JavaBridgeConfig(
                base_url=args.java_base_url,
                user_id=args.java_user_id,
                session_id=None if args.java_session_id == 0 else args.java_session_id,
            )
        )

    print("camera fall detection started, press q to quit")
    last_event_time = 0.0
    frame_index = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            print("camera stream ended")
            break
        analysis = detector.analyze_frame(frame)
        frame_index += 1
        now = time.time()

        if analysis.is_fall and (now - last_event_time >= args.event_cooldown):
            event_id = f"fall_{int(now)}_{frame_index}"
            event_payload = build_video_event(
                action="fall_detected",
                priority="high",
                confidence=analysis.fall_score,
                meta={"source": str(args.camera), "frame_index": frame_index},
            )
            print(json.dumps(event_payload, ensure_ascii=False))
            if bridge is not None:
                try:
                    resp = bridge.send_fall_event(
                        score=analysis.fall_score,
                        event_id=event_id,
                        payload=event_payload,
                    )
                    print(json.dumps({"java_bridge": "ok", "response": resp}, ensure_ascii=False))
                except Exception as e:
                    print(json.dumps({"java_bridge": "error", "error": str(e)}, ensure_ascii=False))
            last_event_time = now

        if args.show_window:
            view = detector.draw_overlay(frame, analysis)
            cv2.imshow("Fall Detection", view)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    cap.release()
    if args.show_window:
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
