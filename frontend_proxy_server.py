from __future__ import annotations

import functools
import http.server
import json
import os
import sys
import socketserver
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path


sys.dont_write_bytecode = True
PROJECT_ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = Path(os.getenv("FRONTEND_DIR", str(PROJECT_ROOT / "frontend"))).resolve()
MODEL_SERVICE_BASE = os.getenv("MODEL_SERVICE_BASE", "http://127.0.0.1:8000")
JAVA_SERVICE_BASE = os.getenv("JAVA_SERVICE_BASE", "http://127.0.0.1:8081")


class FrontendProxyHandler(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND_DIR), **kwargs)

    def end_headers(self) -> None:
        parsed = urllib.parse.urlparse(getattr(self, "path", "") or "")
        if not (parsed.path.startswith("/proxy/") or parsed.path == "/actuator/health"):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        super().end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/actuator/health":
            self._proxy_once(f"{JAVA_SERVICE_BASE}/actuator/health")
            return
        if parsed.path in {"/proxy/model-health", "/api/model-health"}:
            self._proxy_once(f"{MODEL_SERVICE_BASE}/health")
            return
        if parsed.path.startswith("/api/"):
            query = f"?{parsed.query}" if parsed.query else ""
            self._proxy_once(f"{JAVA_SERVICE_BASE}{parsed.path}{query}")
            return
        if parsed.path == "/proxy/voice-status":
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/voice-stack/status")
            return
        if parsed.path == "/proxy/runtime-status":
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/runtime/status")
            return
        if parsed.path == "/proxy/runtime/reminders":
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/runtime/reminders")
            return
        if parsed.path.startswith("/proxy/runtime/reminders/"):
            suffix = parsed.path[len("/proxy/runtime/reminders/") :]
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/runtime/reminders/{suffix}")
            return
        if parsed.path == "/proxy/family/overview":
            query = f"?{parsed.query}" if parsed.query else ""
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/family/overview{query}")
            return
        if parsed.path == "/proxy/family/highlights":
            query = f"?{parsed.query}" if parsed.query else ""
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/family/highlights{query}")
            return
        if parsed.path == "/proxy/runtime/events/poll":
            query = f"?{parsed.query}" if parsed.query else ""
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/runtime/events/poll{query}")
            return
        if parsed.path == "/proxy/runtime/events/stream":
            self._proxy_stream(
                f"{MODEL_SERVICE_BASE}/v1/runtime/events/stream",
                default_content_type="text/event-stream",
                timeout=3600,
            )
            return
        if parsed.path == "/proxy/models":
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/models")
            return
        if parsed.path == "/proxy/fall-runtime":
            query = f"?{parsed.query}" if parsed.query else ""
            self._proxy_once(f"{MODEL_SERVICE_BASE}/v1/fall-detect/runtime{query}")
            return
        if parsed.path == "/proxy/dashboard":
            self._proxy_once(f"{JAVA_SERVICE_BASE}/api/dashboard")
            return
        if parsed.path == "/proxy/camera-stream":
            query = f"?{parsed.query}" if parsed.query else ""
            self._proxy_stream(
                f"{MODEL_SERVICE_BASE}/v1/fall-detect/camera/stream{query}",
                default_content_type="multipart/x-mixed-replace; boundary=frame",
                timeout=86400,
            )
            return
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._proxy_passthrough(f"{JAVA_SERVICE_BASE}{parsed.path}")
            return
        if parsed.path == "/proxy/asr-transcribe-upload":
            self._proxy_passthrough(f"{MODEL_SERVICE_BASE}/v1/asr/transcribe-upload")
            return
        if parsed.path == "/proxy/fall-analyze-frame-upload":
            self._proxy_passthrough(f"{MODEL_SERVICE_BASE}/v1/fall-detect/analyze-frame-upload")
            return
        if parsed.path == "/proxy/runtime/wake-text":
            self._proxy_passthrough(f"{MODEL_SERVICE_BASE}/v1/runtime/wake-text")
            return
        if parsed.path == "/proxy/runtime/simulate-fall":
            self._proxy_passthrough(f"{MODEL_SERVICE_BASE}/v1/runtime/simulate-fall")
            return
        if parsed.path == "/proxy/agent/knowledge/import":
            self._proxy_passthrough(f"{MODEL_SERVICE_BASE}/v1/agent/knowledge/import")
            return
        if parsed.path == "/proxy/agent/knowledge/import-upload":
            self._proxy_passthrough(f"{MODEL_SERVICE_BASE}/v1/agent/knowledge/import-upload")
            return
        if parsed.path == "/proxy/family/chat":
            self._proxy_passthrough(f"{MODEL_SERVICE_BASE}/v1/family/chat")
            return
        if parsed.path == "/proxy/family/actions/broadcast":
            self._proxy_passthrough(f"{MODEL_SERVICE_BASE}/v1/family/actions/broadcast")
            return
        if parsed.path == "/proxy/smart-home/control":
            self._proxy_smart_home_control()
            return
        self.send_error(404, explain="unknown proxy endpoint")

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._proxy_passthrough_method(f"{JAVA_SERVICE_BASE}{parsed.path}", "PUT")
            return
        self.send_error(404, explain="unknown proxy endpoint")

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self._proxy_delete(f"{JAVA_SERVICE_BASE}{parsed.path}")
            return
        if parsed.path.startswith("/proxy/runtime/reminders/"):
            suffix = parsed.path[len("/proxy/runtime/reminders/") :]
            self._proxy_delete(f"{MODEL_SERVICE_BASE}/v1/runtime/reminders/{suffix}")
            return
        self.send_error(404, explain="unknown proxy endpoint")

    def _proxy_once(self, target_url: str) -> None:
        try:
            with urllib.request.urlopen(target_url, timeout=10) as resp:
                body = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
        except BrokenPipeError:
            return
        except urllib.error.HTTPError as exc:
            try:
                self.send_error(exc.code, explain=str(exc))
            except BrokenPipeError:
                return
        except Exception as exc:
            try:
                self.send_error(502, explain=f"proxy upstream unavailable: {exc}")
            except BrokenPipeError:
                return

    def _proxy_stream(self, target_url: str, *, default_content_type: str, timeout: int) -> None:
        try:
            with urllib.request.urlopen(target_url, timeout=timeout) as resp:
                content_type = resp.headers.get("Content-Type", default_content_type)
                self.send_response(resp.status)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                if "text/event-stream" in content_type:
                    while True:
                        line = resp.readline()
                        if not line:
                            break
                        self.wfile.write(line)
                        self.wfile.flush()
                    return

                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except BrokenPipeError:
            return
        except urllib.error.HTTPError as exc:
            try:
                self.send_error(exc.code, explain=str(exc))
            except BrokenPipeError:
                return
        except Exception as exc:
            try:
                self.send_error(502, explain=f"stream proxy upstream unavailable: {exc}")
            except BrokenPipeError:
                return

    def _proxy_passthrough(self, target_url: str) -> None:
        self._proxy_passthrough_method(target_url, "POST")

    def _proxy_passthrough_method(self, target_url: str, method: str) -> None:
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(content_length) if content_length > 0 else b""
            req = urllib.request.Request(
                url=target_url,
                data=body,
                method=method,
                headers={
                    "Content-Type": self.headers.get("Content-Type", "application/octet-stream"),
                    "Accept": self.headers.get("Accept", "application/json"),
                },
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                payload = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(payload)
        except BrokenPipeError:
            return
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
                self.send_response(exc.code)
                self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except BrokenPipeError:
                return
        except Exception as exc:
            try:
                self.send_error(502, explain=f"proxy upstream unavailable: {exc}")
            except BrokenPipeError:
                return

    def _proxy_delete(self, target_url: str) -> None:
        try:
            req = urllib.request.Request(
                url=target_url,
                method="DELETE",
                headers={
                    "Accept": self.headers.get("Accept", "application/json"),
                },
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(payload)
        except BrokenPipeError:
            return
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
                self.send_response(exc.code)
                self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except BrokenPipeError:
                return
        except Exception as exc:
            try:
                self.send_error(502, explain=f"proxy upstream unavailable: {exc}")
            except BrokenPipeError:
                return

    def _proxy_json_once(self, target_url: str, payload: dict) -> None:
        try:
            body = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                url=target_url,
                data=body,
                method="POST",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                response_body = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(response_body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(response_body)
        except BrokenPipeError:
            return
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
                self.send_response(exc.code)
                self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except BrokenPipeError:
                return
        except Exception as exc:
            try:
                self.send_error(502, explain=f"proxy upstream unavailable: {exc}")
            except BrokenPipeError:
                return

    def _proxy_smart_home_control(self) -> None:
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(content_length) if content_length > 0 else b"{}"
            data = json.loads(body.decode("utf-8") or "{}")
        except Exception:
            self.send_error(400, explain="invalid json body")
            return

        device = str(data.get("device") or "").strip()
        action = str(data.get("action") or "打开").strip()
        location = str(data.get("location") or "客厅").strip()
        tool_args = self._map_smart_home_args(device=device, action=action, location=location, payload=data)

        if tool_args is None:
            self.send_error(400, explain="unsupported device")
            return

        request_body = {
            "requestId": f"frontend_{uuid.uuid4().hex}",
            "sessionId": None,
            "userId": 1,
            "source": "frontend_smart_home",
            "trigger": {
                "type": "manual",
                "timestamp": int(time.time()),
                "eventId": f"manual_{uuid.uuid4().hex[:12]}",
                "priority": "normal",
                "action": f"{device}_{action}",
                "payload": data,
            },
            "tool": {
                "name": "ha_device_action",
                "args": tool_args,
            },
            "context": {
                "page": "smart-home",
                "device": device,
                "location": location,
                "action": action,
            },
        }
        self._proxy_json_once(f"{JAVA_SERVICE_BASE}/api/agent/tools/execute", request_body)

    def _map_smart_home_args(self, *, device: str, action: str, location: str, payload: dict) -> dict | None:
        normalized_location = {
            "客厅": "living_room",
            "卧室": "bedroom",
            "厨房": "kitchen",
            "卫生间": "bathroom",
            "阳台": "balcony",
            "书房": "study",
        }.get(location, "living_room")

        if device == "light":
            return {
                "domain": "light",
                "service": "turn_on" if action != "关闭" else "turn_off",
                "targetEntityId": f"light.{normalized_location}",
            }
        if device == "curtain":
            return {
                "domain": "cover",
                "service": "open_cover" if action != "关闭" else "close_cover",
                "targetEntityId": f"cover.{normalized_location}_curtain",
            }
        if device == "ac":
            if action == "关闭":
                return {
                    "domain": "climate",
                    "service": "turn_off",
                    "targetEntityId": "climate.living_room_ac",
                }
            mode = str(payload.get("mode") or "cool")
            return {
                "domain": "climate",
                "service": "set_temperature",
                "targetEntityId": "climate.living_room_ac",
                "serviceData": {
                    "temperature": int(payload.get("temperature") or 26),
                    "hvac_mode": mode,
                },
            }
        if device == "tv":
            return {
                "domain": "media_player",
                "service": "turn_on" if action != "关闭" else "turn_off",
                "targetEntityId": "media_player.living_room_tv",
            }
        if device == "music":
            if action == "关闭":
                return {
                    "domain": "media_player",
                    "service": "media_stop",
                    "targetEntityId": "media_player.living_room_speaker",
                }
            return {
                "domain": "media_player",
                "service": "play_media",
                "targetEntityId": "media_player.living_room_speaker",
                "serviceData": {
                    "media_content_type": "music",
                    "media_content_id": str(payload.get("genre") or "轻音乐"),
                },
            }
        return None


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def _generate_self_signed_cert(cert_path: str, key_path: str) -> None:
    import datetime
    import ipaddress
    import socket

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    # Collect all possible addresses for SAN
    san_names = [x509.DNSName("localhost")]
    try:
        hostname = socket.gethostname()
        san_names.append(x509.DNSName(hostname))
    except Exception:
        pass
    seen_ips = {"127.0.0.1", "::1"}
    san_names.append(x509.IPAddress(ipaddress.ip_address("127.0.0.1")))
    try:
        local_ip = socket.gethostbyname(hostname)
        if local_ip not in seen_ips:
            san_names.append(x509.IPAddress(ipaddress.ip_address(local_ip)))
            seen_ips.add(local_ip)
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(hostname, None):
            addr = info[4][0]
            if addr not in seen_ips:
                san_names.append(x509.IPAddress(ipaddress.ip_address(addr)))
                seen_ips.add(addr)
    except Exception:
        pass

    subject = x509.Name([
        x509.NameAttribute(x509.NameOID.COMMON_NAME, "ElderlyCare Dev Server"),
    ])
    now = datetime.datetime.utcnow()
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_names), critical=False)
        .sign(key, hashes.SHA256())
    )

    with open(cert_path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(key_path, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))

    print(f"frontend-proxy: generated self-signed cert -> {cert_path}")


def run(host: str | None = None, port: int | None = None, use_ssl: bool | None = None) -> None:
    host = host or os.getenv("FRONTEND_PROXY_HOST", "0.0.0.0")
    port = port or int(os.getenv("FRONTEND_PROXY_PORT", "8080"))
    use_ssl = use_ssl if use_ssl is not None else os.getenv("FRONTEND_PROXY_SSL", "0").lower() in ("1", "true", "yes")

    server_cls = functools.partial(ThreadingHTTPServer, (host, port), FrontendProxyHandler)
    with server_cls() as httpd:
        if use_ssl:
            cert_dir = Path(os.getenv("DATA_DIR", "var/lib/elderly-care"))
            cert_dir.mkdir(parents=True, exist_ok=True)
            cert_path = str(cert_dir / "dev-server.crt")
            key_path = str(cert_dir / "dev-server.key")
            if not Path(cert_path).exists() or not Path(key_path).exists():
                _generate_self_signed_cert(cert_path, key_path)
            import ssl
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert_path, key_path)
            httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
            print(f"frontend-proxy: https://{host}:{port} (SSL enabled)")
        else:
            print(f"frontend-proxy: http://{host}:{port}")
        httpd.serve_forever()


if __name__ == "__main__":
    run()
