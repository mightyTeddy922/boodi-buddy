"""노트북 카메라를 Jetson에서 쓰기 위한 작은 서버 (노트북에서 실행).

Jetson에 웹캠이 없을 때, 노트북 카메라 사진을 Tailscale로 Jetson에 보내 YOLO를 시험한다.
실제 시연은 Jetson에 웹캠을 꽂아서 한다. 이 방식은 네트워크 시간이 섞이므로 속도 측정에는 쓰지 않는다.

1) 노트북에 설치:  pip install opencv-python
2) 실행:           python tools/laptop_cam_server.py --bind <노트북 Tailscale IP> (카메라가 여러 개면 --camera 1)
3) 노트북 브라우저에서 http://<노트북 Tailscale IP>:8090 → 카메라 화면이 보이면 성공
4) Jetson에서:     python3 jetson/yolo/vision.py --source http://<노트북 Tailscale IP>:8090/frame.jpg
   (노트북 Tailscale IP는 Tailscale 앱 또는 `tailscale ip -4`로 확인, 100.x.x.x 형태)
"""
import argparse
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2

latest = {"frame": None}  # (capture_id, jpeg bytes, monotonic timestamp)


def capture(cam_index):
    cap = cv2.VideoCapture(cam_index)
    if not cap.isOpened():
        raise SystemExit(f"카메라 {cam_index}번을 열 수 없음 (다른 앱이 쓰고 있거나 권한이 없음)")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    capture_id = 0
    while True:
        ok, frame = cap.read()
        if ok:
            encoded, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if encoded:
                capture_id += 1
                latest["frame"] = (capture_id, jpg.tobytes(), time.monotonic())
        else:
            time.sleep(0.05)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/frame.jpg"):
            frame = latest["frame"]
            if frame is None or time.monotonic() - frame[2] > 1.0:
                self.send_response(503); self.end_headers(); return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-ID", str(frame[0]))
            self.end_headers()
            self.wfile.write(frame[1])
        else:
            html = b"""<html><body style='background:#111;color:#eee;font-family:sans-serif'>
<p>laptop camera &rarr; /frame.jpg</p><img id=v width=640>
<script>setInterval(()=>{document.getElementById('v').src='/frame.jpg?'+Date.now()},150)</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--bind", default="127.0.0.1", help="Jetson 연결 시 노트북 Tailscale IP 지정")
    a = ap.parse_args()
    threading.Thread(target=capture, args=(a.camera,), daemon=True).start()
    print(f"카메라 서버 실행 중: http://{a.bind}:{a.port}/frame.jpg (Jetson 연결 시 --bind로 노트북 Tailscale IP 지정)")
    ThreadingHTTPServer((a.bind, a.port), Handler).serve_forever()
