"""Jetson 호스트의 YOLO → game-runtime HTTP 연결 (POST /detect).

TensorRT/PyTorch가 설치된 기존 Jetson 환경에서 실행한다. Docker 게임 컨테이너에
GPU 라이브러리를 재설치하지 않는다. 신뢰된 로컬 Docker 네트워크에서만 사용한다.
"""
import argparse
import base64
import json
import logging
import math
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from jetson.vision_result import MAX_PHOTO_BYTES, VisionResult

LOG = logging.getLogger(__name__)


class Detector:
    def __init__(self, model, source, timeout, source_factory):
        self.model, self.source, self.timeout = model, source, timeout
        self.source_factory = source_factory

    def detect(self, *, include_photo=False):
        source = self.source_factory(self.source)
        try:
            data = self.model.wait_for_food(source, timeout=self.timeout, include_photo=include_photo)
            if not isinstance(data, dict):
                raise ValueError("invalid detector result")
            data = dict(data)
            if data.get("latency_ms") is None:
                # 유효한 프레임을 하나도 분석하지 못한 경우를 음식 없음과 구분한다.
                LOG.warning("no analyzed frame within %.2fs", self.timeout)
                raise ValueError("no analyzed frame")
            result = VisionResult.parse(data, detection=True)
            if result is None:
                raise ValueError("invalid detector result")
            payload = result.detection_payload()
            jpeg = data.get("photo")
            if include_photo and isinstance(jpeg, bytes) and len(jpeg) <= MAX_PHOTO_BYTES:
                payload["photo"] = base64.b64encode(jpeg).decode("ascii")
            return payload
        finally:
            # Event별 카메라를 다시 열어 오래된 버퍼/이전 인식 결과를 재사용하지 않는다.
            release = getattr(source, "release", None)
            if release:
                release()
            session = getattr(source, "s", None)
            if session is not None:
                session.close()


class VisionHTTPServer(HTTPServer):
    # 한 모델/한 카메라: 추론을 직렬 처리해 TensorRT context를 동시에 쓰지 않는다.
    def __init__(self, address, detector):
        self.detector = detector
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def respond(self, status, payload):
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass  # 클라이언트 제한 시간 경과; 다음 요청을 위해 서버 유지

    def do_GET(self):
        if self.path == "/health":
            self.respond(200, {"status": "ok"})
        else:
            self.respond(404, {"error": "not_found"})

    def do_POST(self):
        if self.path != "/detect":
            self.respond(404, {"error": "not_found"})
            return
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length", "0") != "0":
            self.respond(400, {"error": "empty_body_required"})
            return
        try:
            result = self.server.detector.detect(include_photo=self.headers.get("X-Food-Photo") == "1")
        except Exception as exc:
            LOG.warning("vision detection failed: %s", type(exc).__name__)
            self.respond(503, {"error": "vision_unavailable"})
            return
        self.respond(200, result)


def main():
    from jetson.yolo.common import game_engine
    from jetson.yolo.vision import FoodVision, open_source
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1", help="Docker 호스트 게이트웨이 IP 권장")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--engine", default=game_engine())
    parser.add_argument("--source", default="0")
    parser.add_argument("--timeout", type=float, default=3.0)
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("timeout must be positive")
    if not Path(args.engine).is_file():
        parser.error("engine/weights not found; export or copy model first")
    logging.basicConfig(level=logging.INFO)
    detector = Detector(FoodVision(args.engine), args.source, args.timeout, open_source)
    with VisionHTTPServer((args.bind, args.port), detector) as server:
        LOG.info("Vision ready on %s:%s", args.bind, args.port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
