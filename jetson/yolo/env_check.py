"""0단계: Jetson 환경 확인. 결과는 work/env.json에 저장 (보고서에 실행 조건으로 적는다).

    python3 jetson/yolo/env_check.py
"""
import json
import os
import platform
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import WORK  # noqa: E402


def run(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception as e:
        return f"(실패: {e})"


def main():
    os.makedirs(WORK, exist_ok=True)
    info = {"python": sys.version.split()[0], "platform": platform.platform()}
    info["jetpack_l4t"] = run("cat /etc/nv_tegra_release | head -1")
    info["power_mode"] = run("nvpmodel -q 2>/dev/null || sudo -n nvpmodel -q 2>/dev/null")
    ok = True
    try:
        import torch
        info["torch"] = torch.__version__
        info["cuda"] = torch.cuda.is_available()
        if info["cuda"]:
            info["gpu"] = torch.cuda.get_device_name(0)
        else:
            ok = False
    except Exception as e:
        info["torch"] = f"없음 ({e})"; ok = False
    for mod in ["ultralytics", "tensorrt", "onnx", "cv2"]:
        try:
            m = __import__(mod)
            info[mod] = getattr(m, "__version__", "있음")
        except Exception as e:
            info[mod] = f"없음 ({e})"
            if mod in ("ultralytics", "tensorrt"):
                ok = False
    json.dump(info, open(os.path.join(WORK, "env.json"), "w"), ensure_ascii=False, indent=1)
    for k, v in info.items():
        print(f"{k:12s} {v}")
    print("\n✅ 준비됨" if ok else "\n⚠️ 위에서 '없음'이거나 cuda가 False인 항목을 먼저 해결 (README_YOLO.md 1단계)")


if __name__ == "__main__":
    main()
