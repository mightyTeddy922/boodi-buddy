<a id="top"></a>
<p align="center">
  <a href="https://www.youtube.com/watch?v=CbN2s2bzBYE"><img src="docs/assets/boodi-banner.png" width="100%" alt="Boodi Buddy · 한성대 캠퍼스에서 상찌, 상상부기, 한성냥이와 함께하기 — 시연 영상 재생"></a>
</p>

<h1 align="center">부디버디 · Boodi Buddy</h1>

<p align="center">
  <strong>카메라로 밥을 주고, 게임기를 흔들어 놀고, 한성대 캠퍼스를 함께 걷는 AI 다마고치</strong><br>
  한성대학교 · 지능형 IoT 통신시스템 · 2026 기말 프로젝트 · 12조
</p>

<p align="center">
  <img alt="JetPack 6.2" src="https://img.shields.io/badge/JetPack-6.2-54820D?style=flat-square&amp;logo=nvidia&amp;logoColor=white&amp;labelColor=182F56">
  <img alt="Python 3.10" src="https://img.shields.io/badge/Python-3.10-3479AF?style=flat-square&amp;logo=python&amp;logoColor=white&amp;labelColor=182F56">
  <img alt="Qwen3 0.6B exp04 Q8_0" src="https://img.shields.io/badge/Qwen3-0.6B%20%C2%B7%20exp04%20Q8__0-7051CA?style=flat-square&amp;labelColor=182F56">
  <img alt="YOLO26n TensorRT FP16" src="https://img.shields.io/badge/YOLO26n-TensorRT%20FP16-BC506D?style=flat-square&amp;labelColor=182F56">
  <img alt="Arduino Nano 33 BLE Rev2" src="https://img.shields.io/badge/Arduino-Nano%2033%20BLE%20Rev2-007E83?style=flat-square&amp;logo=arduino&amp;logoColor=white&amp;labelColor=182F56">
</p>

<p align="center">
  <a href="#demo"><strong>▶ 시연 영상</strong></a>　·　
  <a href="docs/BoodiBuddy_12조.pdf"><strong>발표 PDF</strong></a>　·　
  <a href="docs/BoodiBuddy_12조.pptx"><strong>발표 PPTX</strong></a>　·　
  <a href="jetson/analysis/README.md"><strong>실험 결과</strong></a>
</p>

<a id="demo"></a>

https://github.com/user-attachments/assets/a33357ae-727b-42ba-8597-ffd86d0f94f6

<p align="center">
  <strong>부디버디 시연 영상</strong>　·　1분 02초　·　<a href="https://www.youtube.com/watch?v=CbN2s2bzBYE">YouTube에서 원본 보기 ↗</a>
</p>

<p align="center">
  <img src="docs/assets/boodi-dashboard.png" width="45%" alt="웹 대시보드에서 확인한 상상부기와 온습도, 세 가지 상태 수치">
  <img src="docs/assets/boodi-feed.png" width="26%" alt="사과를 먹는 상상부기의 TFT 화면">
  <img src="docs/assets/boodi-status.png" width="26%" alt="TFT의 포만감, 행복도, 체력 막대">
  <br><sub>웹 대시보드 실제 화면과 펌웨어로 재현한 TFT 화면 두 장</sub>
</p>

같은 사과를 보여 줘도 포만감과 캐릭터에 따라 반응이 달라집니다. 한성냥이가 사과를 먹으면 포만감이 20 오르고, 배가 부르면 거절합니다. 게임기는 표정과 소리로 반응하고 웹에는 행동의 이유와 바뀐 수치가 남습니다.

| 하고 싶은 일 | 시작 위치 |
| --- | --- |
| 준비된 장비로 시연하기 | [실행 방법](#run) → [시나리오별 확인](#check) |
| 새 Jetson에서 시작하기 | [환경 설치](#install) → [음식 인식 모델](#vision) → [GGUF 배치](#weights) → [실행](#run) |
| 학습 또는 성능 비교 재현하기 | [Colab 노트북](#train) · [장비 없이 결과 확인](#offline) · [Jetson 재측정](#measure) |

## 1. 시스템 구성

<p align="center">
  <a href="docs/assets/boodi-architecture.png"><img src="docs/assets/boodi-architecture.png" width="100%" alt="시스템 아키텍처. Jetson은 YOLO26n과 Qwen3로 판단하고 BLE로 Nano를 제어합니다. Nano는 GPS 좌표를 받고, Raspberry Pi는 MQTT로 웹에 상태를 전달합니다."></a>
  <br><sub>시스템 아키텍처 · 발표 자료 3쪽 · 그림을 누르면 원본을 볼 수 있습니다.</sub>
</p>

**Jetson Orin Nano Super · JetPack 6.2 (L4T 36.4.3)**에서 두 모델을 실행합니다. 외부 인터넷 연결 없이 추론할 수 있으며, 웹 알림은 Raspberry Pi와 연결된 내부망을 사용합니다.

- **딥러닝 전문가 모델 · YOLO26n**은 웹캠 영상에서 음식의 종류와 신뢰도를 구해 게임 런타임에 전달합니다.
- **LLM 오케스트레이터 · Qwen3 0.6B**는 사용자 명령, 음식 인식 결과, 센서값과 캐릭터 상태를 종합해 함수를 선택합니다. 장치의 실행 결과를 받으면 처리 결과와 이유를 설명합니다.

| 단계 | 처리 과정 | 확인할 결과 |
| --- | --- | --- |
| ① 인식 | 밥 주기 요청이 오면 USB 웹캠의 최근 5프레임에서 YOLO26n이 음식 5종을 검출합니다. | 3프레임 이상 같은 음식이 잡히면 종류와 신뢰도 확정 |
| ② 판단 | Qwen3가 검출 결과, 온습도, 캐릭터 성향과 상태를 읽습니다. 게임 엔진이 함수 이름과 인자, 실행 조건을 검사합니다. | 먹기, 거절 또는 호출 생략 |
| ③ 행동 | Jetson이 BLE로 명령을 보내면 Nano가 TFT·LED·부저를 제어합니다. | 실행 확인 응답(ACK)을 받은 뒤 보상을 한 번만 반영 |
| ④ 보고 | 실행 결과를 다시 받은 Qwen3가 성공·실패·응답 미확인을 구분해 설명합니다. | SQLite에 기록하고 MQTT로 웹 갱신. 보고 문장으로 장치를 다시 구동하지 않음 |

**통신 경로**　브라우저 → Flask(`5000`)로 명령을 보내고, Jetson → Pi의 Mosquitto(`1883`) → 브라우저(`9001`, WebSocket)로 상태와 대사를 전합니다. Jetson 내부의 Vision과 llama-server는 각각 `8080`, `8081`을 사용합니다.

### LLM에 제공하는 함수

| 함수 | 역할 | 예시 |
| --- | --- | --- |
| `feed(food)` | 검출한 음식과 일치할 때 먹기 | `feed("apple")` |
| `react(emotion, led, pattern, sound)` | 표정, LED 색과 점멸, 효과음 선택 | `react("refuse", "red", "fast", "refuse")` |
| `set_sleep(on)` | 수면 상태 전환 | `set_sleep(true)` |
| `get_status()` | 현재 캐릭터의 상태 조회 | “기분 어때?” |

일상 대화에서는 함수 호출을 생략할 수 있습니다. 산책 시간 계산과 보상 정산은 게임 엔진과 Nano가 담당합니다. [함수 스키마](llm/llm_tools.json) · [실행 전 검사](llm/guard.py) · [게임 규칙](docs/specifications/game-rules.md)

### 센서·액추에이터와 핀 연결

| 부품 | 연결 위치 | 용도 |
| --- | --- | --- |
| USB 웹캠 | Jetson USB, 기본 `/dev/video0` | 음식 촬영 |
| DHT11 | DATA → D2 | 온도·습도 측정 |
| 내장 IMU | Nano 33 BLE Rev2 내부 | 흔들림 감지 |
| PS2 조이스틱 | VRx → A0, VRy → A1, SW 미사용 | 메뉴 이동 |
| 택트 스위치 | D5 ↔ GND, 내부 풀업 | 선택 확정·산책 종료 |
| GY-NEO6MV2 GPS | TX → Nano RX(D0), RX 미연결, VCC → Uno 5V | UART 9,600 bps로 교내 체류 시간 계산 |
| 1.8″ TFT LCD · ST7735 | SCL → D13, SDA → D11, RST → D8, DC → D9, CS → D10 | 표정·메뉴·상태 표시 |
| RGB LED | R → D6, G → D7, B → A3 | 공통 양극, LOW에서 점등 |
| 피에조 부저 | D3 ↔ GND | 성공·거절 효과음 |

핀 번호는 **Nano 33 BLE Rev2** 기준입니다. Uno는 팀의 GPS 모듈에 전원만 공급합니다. Nano·Uno·GPS의 GND를 공통으로 연결하고 Nano 신호선에는 3.3V 논리 레벨을 사용합니다. [실물 배선과 진단](hardware/ble-diagnostics/README.md) · [발표 회로도 4–5쪽](docs/BoodiBuddy_12조.pdf)

## 2. 디렉터리 구조

| 경로 | 주요 파일과 역할 |
| --- | --- |
| [jetson/](jetson/) | `nano.sh` 실행, `runtime_session.py` 게임 처리, `ai_bridge.py` 센서와 모델 연결 |
| [jetson/yolo/](jetson/yolo/) · [jetson/analysis/](jetson/analysis/) | 음식 검출 서버, 엔진 변환, 성능 측정 코드와 원자료 |
| [llm/](llm/) | `colab/` 학습, `data/`·`data_hint/` 데이터, `runtime.py` 함수 호출, `report.py` 결과 검사 |
| [arduino/nano-game/](arduino/nano-game/) · [hardware/](hardware/) | 게임기 펌웨어와 센서별 진단 도구 |
| [web/](web/) · [raspberry-pi/](raspberry-pi/) | Flask 대시보드와 Mosquitto 설정 |
| [simulator/](simulator/) | 장치 없이 게임·통신 동작 점검 |
| [docs/](docs/) | 발표 자료, [실행 가이드](docs/NANO_AI_RUNBOOK.md), [통신·DB 명세](docs/specifications/) |

<details>
<summary>초기 구현과 개발 문서</summary>

초기 Uno·USB 시리얼 버전은 [edge](edge/), [firmware](firmware/), [dashboard](dashboard/)에 있습니다. 현재 시연에는 Nano용 게임 펌웨어를 사용합니다. [설계 개요](ARCHITECTURE.md) · [개발 지침](AGENTS.md) · [보안 가이드](docs/guidelines/security.md) · [구현 이력](docs/plans/completed/) · [기획안](docs/기획안.md)

</details>

<a id="vision"></a>

## 3. 전문가 모델 준비

새 장비는 [5절의 Jetson 환경](#install)을 먼저 준비합니다. 아래 명령은 저장소 루트에서 가상환경을 활성화한 상태를 기준으로 합니다.

### 음식 인식 서버용 FP16 엔진

[Ultralytics YOLO26n 가중치](https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt)는 COCO에서 학습한 그대로 사용합니다. 인식 대상은 바나나·사과·오렌지·브로콜리·당근입니다. TensorRT 엔진은 실행할 Jetson에서 만듭니다.

```bash
cd ~/boodi-buddy
source .venv/bin/activate
python jetson/yolo/env_check.py
python jetson/yolo/export_engines.py FP16
ls -lh jetson/yolo/work/yolo26n{.pt,.onnx,_fp16.engine}
```

[변환 스크립트](jetson/yolo/export_engines.py)가 가중치를 내려받고 ONNX를 거쳐 FP16 엔진을 만듭니다. 자동 다운로드가 안 되면 위 링크의 파일을 `jetson/yolo/work/yolo26n.pt`에 둡니다. Vision은 `yolo26n_selected.engine`이 있으면 우선 사용하고, 없으면 `yolo26n_fp16.engine`을 읽습니다.

<details>
<summary><strong>발표 실험 재현용</strong> · 정적 ONNX 변환과 FP32·FP16·INT8 엔진 빌드</summary>

COCO val2017에서 보정용 100장과 평가용 210장을 분리합니다. 같은 FP32 ONNX에서 세 엔진을 생성합니다. 시연만 할 때는 생략할 수 있습니다.

```bash
cd ~/boodi-buddy
source .venv/bin/activate
(
  set -e
  cd jetson/yolo/work
  python ../prepare_food_data.py
  python - <<'PY'
from ultralytics import YOLO
YOLO("yolo26n.pt").export(format="onnx", imgsz=640, batch=1,
                          dynamic=False, half=False, device=0)
PY
)
./jetson/analysis/run.sh yolo
./jetson/analysis/run.sh vision-build FP32 FP16 INT8
```

[빌드 코드](jetson/analysis/scripts/vision_build.py)는 TF32를 끄고 INT8에 ONNX Runtime의 MinMax 보정을 적용합니다. `jetson/analysis/vision/`에 세 엔진이 생성되면 [7절](#measure)에서 비교합니다. 이전 실험의 ONNX와 해시가 다르면 깨끗한 체크아웃에서 다시 준비합니다.

</details>

<a id="train"></a>

## 4. LLM Fine-tuning (Colab)

이미 학습한 모델로 실행할 때는 [GGUF 배치](#weights)로 바로 이동합니다. 처음부터 학습할 때는 아래 두 노트북을 순서대로 실행합니다. [팀 Drive의 2차 학습·변환 원본](https://drive.google.com/drive/folders/1QleUfzvGCsqGqfIj22OMgxGASxNzwmtS)도 확인할 수 있습니다.

| 단계 | 노트북 | 실행 |
| --- | --- | --- |
| 1차 · 함수 선택 | [boodi_finetune_qwen3_hint.ipynb](llm/colab/boodi_finetune_qwen3_hint.ipynb) | [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/mightyTeddy922/boodi-buddy/blob/main/llm/colab/boodi_finetune_qwen3_hint.ipynb) |
| 2차 · 실행 결과 보고 | [Boodi_Exp04_Start.ipynb](llm/colab/exp04/Boodi_Exp04_Start.ipynb) | [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/mightyTeddy922/boodi-buddy/blob/main/llm/colab/exp04/Boodi_Exp04_Start.ipynb) |

### 학습 데이터와 하이퍼파라미터

1차에서는 Qwen3가 상황에 맞는 함수를 선택하도록 학습했습니다. 2차에서는 1차에서 선정한 LoRA 어댑터를 이어서 학습해, 장치의 응답을 보고 실행 결과까지 설명하도록 했습니다.

| 비교 항목 | 1차 · exp03 | 2차 · exp04 |
| :--- | :--- | :--- |
| **데이터 구성** | 이벤트 6종과 규칙 41개에 따른 판단 | 판단과 결과 보고 4종<br>성공, 보정 후 성공, 실패, 응답 미확인 |
| **전체 예시** | [판단 1,500행](llm/data_hint/) | [판단 1,500행 + 보고 3,297행 = 4,797행](https://drive.google.com/drive/folders/1pYcVYeuWXs8gPBI_CKk6Zzway-sIs1fG) |
| **학습 / 검증 / 시험** | 1,013 / 247 / 240 | 3,278 / 772 / 747 |
| **LoRA r / α / 드롭아웃** | 16 / 32 / 0.05 | 16 / 32 / 0.05 |
| **학습률 / 워밍업 비율** | 2 × 10⁻⁴ / 10% | 5 × 10⁻⁵ / 5% |
| **배치 크기 × 기울기 누적 횟수** | 2 × 8 = **16** | 8 × 2 = **16** |
| **에포크 / 업데이트** | 4에포크 / 256회 | 4에포크 / 820회 |
| **학습률 스케줄러 / 시드** | Cosine / 12 | Cosine / 12 |
| **학습 환경 / 소요 시간** | **Colab T4** / 5시간 7분 | **Colab A100** / 약 55분 11초 |

> **2차 학습의 GPU 설정**　발표 실험을 재현하려면 A100 런타임에서 `A100 = True`로 설정합니다. 노트북 기본값인 T4(`A100 = False`)에서는 배치 크기 1 × 누적 16회로 동일한 유효 배치 크기 16을 유지합니다.

UTF-8 JSONL 한 줄이 한 학습 예시입니다. `messages`에 상황과 정답 대사·함수 호출을, `tools`에 허용 함수 정의를 담습니다. 같은 상황의 판단과 결과 보고는 학습·검증·시험 중 같은 집합에 둡니다.

### Colab 실행 순서

**1차 · exp03**

1. **1–6단계**에서 환경과 데이터를 확인합니다. 3단계에서 `llm/data_hint/`의 `train.jsonl`, `val.jsonl`, `test.jsonl`을 올립니다.
2. **7–9단계**에서 튜닝 전 평가, LoRA 학습, 튜닝 후 평가를 차례로 진행합니다.
3. **10–12단계**에서 가중치를 병합하고 GGUF 변환과 서버 검사를 마칩니다. 검증 결과로 모델을 고른 뒤에만 **13단계**에서 `RUN_TEST = True`로 시험합니다.

**2차 · exp04**

1. **1–2단계**에서 GPU에 맞게 설정하고 새 실험에는 고유한 `RUN` 이름을 지정합니다. [학습 데이터 ZIP](https://drive.google.com/file/d/15FjhKjI6ExOeN0W608EdQVoy6_yE_Ax_/view)과 [exp03 어댑터](https://drive.google.com/drive/folders/1oEIrDyjRh3NdIciDf9nrrkwrSWPulxzd)가 자동으로 복사되지 않으면 ZIP과 `adapter_config.json`, `adapter_model.safetensors`를 직접 선택합니다.
2. **3–6단계**에서 학습 대상을 확인하고 exp03과 비교한 뒤 에포크별 검증 결과를 확인합니다.
3. **7단계**에서 검증으로 고른 에포크를 `PICK`에 지정합니다. 팀이 선정한 값은 `PICK = 4`입니다. 최종 시험에만 `FINAL_TEST = True`를 사용합니다.
4. **8단계**에서 `EXPORT = True`로 Q8_0 변환을 실행하고 `OUT` 폴더에서 GGUF를 다운로드합니다.

[노트북별 안내](llm/colab/README.md) · [CPU 변환 노트북](llm/colab/exp04/Boodi_Exp04_CPU_Export.ipynb)

<a id="weights"></a>

### GGUF 다운로드와 Jetson 전송

[팀 배포본 다운로드 · exp04 Q8_0](https://drive.google.com/file/d/13kqLHAAnl_cTjLOiMjsswjnSemviN-v1/view) · [실험 기록](https://drive.google.com/drive/folders/1oSGqttqwGpyIuTLswz_720H8-tTNRo-x)

Jetson에 저장소를 복제한 뒤, **다운로드한 PC**에서 파일이 있는 폴더를 열고 실행합니다. `USER@HOST`는 Jetson의 SSH 계정과 호스트 이름으로 바꿉니다.

```bash
ssh USER@HOST 'mkdir -p ~/boodi-buddy/models'
scp boodi-exp04-epoch4-Q8_0.gguf USER@HOST:~/boodi-buddy/models/
```

**Jetson**에서 팀 배포본을 [모델 프로필](llm/models.json)의 SHA-256과 대조합니다. 직접 재학습한 파일은 값이 달라질 수 있습니다.

```bash
cd ~/boodi-buddy
python3 - <<'PY' | sha256sum -c -
import json
p = json.load(open("llm/models.json"))["exp04"]
print(p["sha256"], " models/" + p["gguf"])
PY
```

<a id="install"></a>

## 5. Jetson 환경 설치

[실험 보드 기록](jetson/analysis/results/yolo/20261214-043021-precision-556679/environment.json)과 [패키지 버전](jetson/analysis/results/yolo/20261214-043021-precision-556679/config.json)을 기준으로 합니다.

| 항목 | 기준 환경 |
| --- | --- |
| 보드 | Jetson Orin Nano Super · [JetPack 6.2 / L4T 36.4.3](https://developer.nvidia.com/embedded/jetson-linux-r3643) · MAXN_SUPER |
| 추론 | Python 3.10 · Jetson용 PyTorch 2.8.0 · TensorRT 10.3.0 · Ultralytics 8.4.60 |
| 서비스 | llama.cpp b13209 · Docker Engine과 Compose v2 · BlueZ · 사용자 systemd |
| 주변 장치 | Nano 33 BLE Rev2 · Arduino CLI · USB 웹캠 · Raspberry Pi 4 |

### Python과 llama.cpp

JetPack의 CUDA·TensorRT, CUDA를 지원하는 [Jetson용 PyTorch와 torchvision](https://docs.ultralytics.com/guides/nvidia-jetson/), Docker Compose를 먼저 준비합니다. 아래는 호스트의 GPU 패키지를 가상환경에서 공유하는 구성입니다.

```bash
sudo apt-get update
sudo apt-get install -y git curl build-essential cmake libcurl4-openssl-dev \
  python3-venv python3-dev bluez fonts-noto-cjk sqlite3
git clone https://github.com/mightyTeddy922/boodi-buddy.git ~/boodi-buddy
cd ~/boodi-buddy
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -c 'import torch, torchvision, tensorrt; assert torch.cuda.is_available()'
python -m pip install -r jetson/requirements-runtime.txt
python -m pip install ultralytics==8.4.60 onnx onnxslim onnxruntime==1.23.2 \
  opencv-python PyYAML matplotlib
python jetson/yolo/env_check.py
docker compose version
bluetoothctl show

git clone --depth 1 --branch b13209 https://github.com/ggml-org/llama.cpp.git ~/llama.cpp-b13209
cmake -S ~/llama.cpp-b13209 -B ~/llama.cpp-b13209/build -DGGML_CUDA=ON
cmake --build ~/llama.cpp-b13209/build --target llama-server -j 2
~/llama.cpp-b13209/build/bin/llama-server --version
```

`cuda: True`와 Bluetooth의 `Powered: yes`를 확인합니다. 정밀도 비교 실험에는 `/usr/src/tensorrt/bin/trtexec`도 필요합니다.

### 모델 파일 배치와 llama-server 실행 옵션

[3절에서 엔진을 빌드](#vision)하고 [4절에서 GGUF를 전송](#weights)합니다. 아래 경로는 저장소 루트 `~/boodi-buddy` 기준입니다.

| 파일 | 배치 경로 | 용도 |
| --- | --- | --- |
| Qwen3 0.6B · exp04 | `models/boodi-exp04-epoch4-Q8_0.gguf` | 함수 선택과 실행 결과 보고 |
| YOLO26n · FP16 | `jetson/yolo/work/yolo26n_fp16.engine` | 최초 설치 시 음식 인식 |
| YOLO26n · 선정 엔진 | `jetson/yolo/work/yolo26n_selected.engine` | [정밀도 비교](#measure) 후 설치한 경우 우선 사용 |

[자동 기동 코드](jetson/ai_services.py)는 `~/llama.cpp-b13209/build/bin/llama-server`를 아래 설정으로 실행합니다. 직접 기동할 때는 [6절의 터미널별 명령](#manual)에서 같은 옵션을 확인할 수 있습니다.

| 실행 옵션 | 설정 의미 |
| --- | --- |
| `-m models/boodi-exp04-epoch4-Q8_0.gguf` · `--alias boodi-exp04` | 불러올 가중치와 게임이 확인할 모델 이름 |
| `-c 4096` · `-ngl 99` | 문맥 길이 4,096토큰, GPU에 올릴 레이어 수의 상한 99 |
| `--jinja` · `--chat-template-kwargs '{"enable_thinking":false}'` | Jinja 채팅 템플릿 사용, Qwen3의 생각 모드 비활성화 |
| `--host` · `--port 8081` | 자동 기동은 로컬 서버를 Docker 브리지에 연결하고, 수동 기동은 브리지 주소에 직접 바인딩 |

<details>
<summary><strong>최초 1회</strong> · Nano 게임 펌웨어 빌드와 업로드</summary>

USB로 Nano 한 대를 연결합니다. 업로드하면 기존 스케치가 바뀌므로 진행 중인 산책을 정산하고 게임 런타임을 먼저 중지합니다. Uno에는 업로드하지 않습니다.

```bash
cd ~/boodi-buddy
arduino-cli core update-index
arduino-cli core install arduino:mbed_nano
arduino-cli lib install ArduinoBLE Arduino_BMI270_BMM150
arduino-cli board list
python3 -m venv arduino/build/tools
arduino/build/tools/bin/python -m pip install pillow==12.2.0
./arduino/nano-game/build.sh --upload
```

부팅 후 `BOODI-12`로 광고하는지 확인합니다. [조작법과 재연결](arduino/nano-game/README.md)

</details>

<details>
<summary><strong>최초 1회</strong> · 개발 DB, 웹 계정과 실물 시연 설정</summary>

저장소 루트에서 실행합니다. 기존 설정과 DB는 유지합니다. 새 환경에서는 호스트와 컨테이너의 파일 소유자가 일치하도록 설정합니다.

```bash
cd ~/boodi-buddy
(
  cd jetson
  if [ ! -e .env ]; then
    sed -e "s/^JETSON_UID=.*/JETSON_UID=$(id -u)/" \
        -e "s/^JETSON_GID=.*/JETSON_GID=$(id -g)/" .env.example > .env
  fi
  mkdir -p data/development/sqlite
  if [ ! -f data/development/sqlite/boodi.db ]; then
    docker compose run --rm --build sqlite-init
  fi
)
./web/run.sh start
```

Jetson에서 웹 서비스를 시작한 뒤 브라우저로 대시보드(포트 `5000`)를 열고 웹 계정을 만듭니다. `jetson/.env`에서 `JETSON_MQTT_HOST`를 같은 네트워크에 있는 Raspberry Pi의 호스트 이름으로 설정하고 나머지 값을 아래와 같이 맞춥니다.

```dotenv
APP_ENV=development
JETSON_BLE_MODE=demo
JETSON_AI_ENABLED=1
JETSON_AI_EXTRA_EVENTS=1
JETSON_LLM_VERSION=exp04
JETSON_LLM_URL=http://host.docker.internal:8081
JETSON_VISION_HOST=host.docker.internal
JETSON_VISION_PORT=8080
JETSON_VISION_BUDGET_SECONDS=3
JETSON_GUARD_MODE=validate
JETSON_AI_REPORT=1
```

`nano.sh`가 보드 주소를 검색하고 연결 및 ACK 제한 시간을 지정합니다. 웹 계정이 이미 있으면 기존 계정으로 로그인합니다. [SQLite 초기화](jetson/README.md) · [웹 인증](web/README.md)

</details>

<a id="run"></a>

## 6. 실행 방법

**실행 순서**　Pi의 MQTT 브로커 → Jetson의 llama-server → YOLO26n Vision 서버 → 웹 대시보드 → 게임 런타임

처음 실행한다면 [5절](#install)의 펌웨어 업로드, DB 초기화와 웹 계정 설정을 먼저 마칩니다. 아래 ②의 `play 2`가 Jetson 쪽 서비스를 순서대로 준비합니다.

### ① Raspberry Pi에서 MQTT 브로커 시작

Pi에도 저장소를 복제하고 루트에서 실행합니다. [시연 설정](raspberry-pi/demo/mos.conf)은 익명 접속을 허용하므로 팀 전용망에서만 사용합니다. 기존 브로커가 같은 포트를 사용 중이면 두 번째 브로커를 띄우지 않습니다.

```bash
docker run --rm -d --name boodi-demo-mqtt \
  -p 1883:1883 -p 9001:9001 \
  -v "$PWD/raspberry-pi/demo/mos.conf:/mosquitto/config/mosquitto.conf:ro" \
  eclipse-mosquitto:2.0.23
docker logs boodi-demo-mqtt
```

### ② Jetson에서 게임 시작

Nano와 GPS의 전원을 켜고 웹캠을 연결합니다. `play 2`는 llama-server와 Vision의 응답을 확인하고 필요한 서버를 시작한 뒤 웹과 게임 런타임을 연결합니다.

```bash
cd ~/boodi-buddy
source .venv/bin/activate
./jetson/nano.sh play 2
./jetson/nano.sh status
```

**정상 기동 표시** — `LLM 2회 모드`, `Nano BLE 연결됨`, DHT11 온도·습도가 표시되면 웹 대시보드(포트 `5000`)에 로그인합니다. 조이스틱으로 이동하고 D5로 캐릭터와 메뉴를 선택합니다.

<a id="manual"></a>

<details>
<summary>직접 실행하는 경우 · llama-server 옵션과 Vision 서버 명령</summary>

자동 기동을 쓰지 않을 때만 실행합니다. 세 터미널 모두 `~/boodi-buddy`에서 `source .venv/bin/activate`를 실행합니다. 모델 서버는 Docker 내부에서만 접근하도록 기본 브리지의 주소에 연결합니다.

**터미널 A · Qwen3**

```bash
AI_HOST=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
~/llama.cpp-b13209/build/bin/llama-server \
  -m models/boodi-exp04-epoch4-Q8_0.gguf --alias boodi-exp04 \
  --jinja -c 4096 -ngl 99 --host "$AI_HOST" --port 8081 \
  --chat-template-kwargs '{"enable_thinking":false}'
```

**터미널 B · YOLO26n**

```bash
AI_HOST=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
python -m jetson.yolo.vision_server --bind "$AI_HOST" --port 8080 --source 0 --timeout 3
```

**터미널 C · 상태 확인 후 게임 기동**

```bash
AI_HOST=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
curl -fsS "http://$AI_HOST:8081/v1/models"
curl -fsS "http://$AI_HOST:8080/health"
./jetson/nano.sh start-pi --calls 2
./jetson/nano.sh status
```

</details>

### ③ 종료

`./jetson/nano.sh stop`은 게임 런타임만 중지합니다. 웹은 `./web/run.sh stop`, 위에서 만든 Pi 브로커는 Pi에서 `docker stop boodi-demo-mqtt`로 종료합니다. 자동으로 기동한 AI 서비스는 [실행 가이드](docs/NANO_AI_RUNBOOK.md)에서 상태를 확인합니다. 수동 실행한 서버는 각 터미널에서 `Ctrl+C`로 종료합니다.

<a id="check"></a>

## 7. 검증 방법

### 시연 시나리오

포만감·행복도·체력은 최대 100입니다. 증가량을 확인할 때는 여유가 있는 캐릭터를 선택합니다.

| 입력 · 센서 조건과 명령 | 전문가 모델 결과 또는 센서값 | 기대 함수 호출 또는 처리 | 기대 동작 |
| --- | --- | --- | --- |
| 깨어 있는 한성냥이, 포만감 50, 23°C에서 사과를 보여 주고 “밥 먹자” | `apple` 단독 확정, 신뢰도 0.5 이상 | `feed("apple")` | 먹기 표정·초록 LED·성공음, ACK 후 포만감 50 → 70 |
| 같은 조건에서 당근 제시 | `carrot` 확정 | `react("refuse", "red", "fast", "refuse")` | 거절 표정·빨간 LED·경고음, 먹기 보상 없음 |
| 빈 화면 또는 두 종류의 음식 | `null` 또는 `multiple` | 먹기 호출 생략 | 먹기 동작과 포만감 보상 없음 |
| “놀자” 수락 후 5초 안에 한 번 흔들기 | IMU 흔들림 감지 | `react`의 `play` → `PLAY_SHAKE` | 보라색 점멸 뒤 신남 동작과 성공음, 행복도 +5 |
| “산책 가자” 후 교내에서 유효 시간 1분을 채우고 D5 | GPS 교내 판정 | 산책 ID별 정산 | 체력 +1, 한 번의 산책에서 최대 +40 |
| 깨어 있을 때 “이제 자자”, 이어서 “일어나” | 웹 명령 | `set_sleep(true)` → `set_sleep(false)` | TFT와 웹에서 수면·기상 전환 |
| “기분 어때?” | 현재 상태 조회 | `get_status()` | DB에 저장된 상태를 대사로 확인 |

`validate` 모드에서는 모델이 실행 가능한 다른 반응을 고를 수 있습니다. 예상과 다르면 아래 기록에서 모델의 제안, 검사 후 명령, 실제 ACK를 구분해 확인합니다. 산책 중 BLE가 끊기면 Nano 전원을 유지합니다. 재연결 전에 재부팅하면 미전송 기록이 사라질 수 있습니다.

<details>
<summary>온디바이스 추론, 실제 촬영과 실행 이력 확인</summary>

팀 내부망을 유지한 채 외부 인터넷 연결을 끊고 밥 주기를 반복합니다. `tegrastats`로 Jetson 사용량을 확인합니다. 아래 `/detect`는 새 사진을 촬영하므로 게임 요청이 끝난 뒤 음식만 비춰서 호출합니다.

```bash
AI_HOST=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
curl -fsS "http://$AI_HOST:8081/v1/models"
curl -fsS --max-time 10 -X POST "http://$AI_HOST:8080/detect"
sqlite3 -readonly jetson/data/development/sqlite/boodi.db \
  "SELECT json_extract(input_json,'$.ai_result.executed_call'),
          json_extract(input_json,'$.ai_result.transport_results'),
          json_extract(input_json,'$.ai_result.report.source')
   FROM game_events WHERE json_extract(input_json,'$.ai_result') IS NOT NULL
   ORDER BY rowid DESC LIMIT 5;"
```

모델 별칭은 `boodi-exp04`입니다. `report.source`가 `llm`이면 2차 보고가 채택됐고, `first_call`·`template`·`system`이면 대체 문구를 썼습니다. `/health`만 성공하면 카메라와 GPU 추론은 아직 확인되지 않은 상태입니다.

</details>

### LLM 튜닝 전후 비교

[4절의 exp03 노트북](#train)에서 7단계와 9단계의 검증 결과를 비교합니다. 모델을 선정한 후 13단계에서 `RUN_TEST = True`로 실행하면 튜닝 전후 모델을 동일한 시험 240건으로 평가합니다. 함수를 호출할 때는 함수명과 인자가 모두 맞아야 완전 일치로 집계합니다. 호출이 필요 없는 상황에서는 함수를 호출하지 않아야 정답입니다.

다음 표의 첫 행은 Colab의 `qwen3_exp03` 결과입니다. 나머지 두 행은 Jetson에 배포한 GGUF의 평가 결과입니다.

| 평가 | 결과 | 근거 |
| --- | --- | --- |
| Colab · exp03 튜닝 전 → 후 | 76/240 (31.7%) → **212/240 (88.3%)** | [동일 시험셋 함수명·인자 완전 일치](jetson/analysis/results/colab-test.csv) |
| Jetson · exp03 → exp04, Q8_0 | 206/240 (85.8%) → **214/240 (89.2%)** | [노트북 기준 함수 선택](jetson/analysis/README.md#exp04) |
| Jetson · exp04 시험 보고 | **77/83 (92.8%)** | [실행 결과와 대사의 모순 검사](jetson/analysis/exp04-test-cases.csv) |

보고 시험은 성공·실패·응답 미확인을 가정한 입력으로 채점했습니다. 실제 게임기의 동작 성공률은 별도로 측정해야 합니다.

<a id="offline"></a>

### 장비 없이 저장된 결과 확인

저장소 루트에서 아래 명령을 실행합니다. `verify`는 데이터 분할, 정답, 파일 해시와 41개 규칙의 표본 순서를 검사하고 [저장된 Colab 기록](jetson/analysis/notebooks.json)으로 비교표를 다시 만듭니다. [팀의 측정 기록](jetson/analysis/results/yolo/20261214-043021-precision-556679/)을 임시 폴더에 복사한 뒤 `vision-compare`로 분석합니다. 원본은 그대로 유지됩니다.

> Linux 환경의 Bash와 Python 3.10을 기준으로 합니다. Windows에서는 WSL의 Linux 파일 시스템에 저장소를 복제하고 LF 줄바꿈을 유지하세요. Windows 기본 줄바꿈이나 파일 잠금 방식에 따라 분할 해시 검사와 엔진 교체 테스트가 실패할 수 있습니다.

```bash
python3 -m venv .venv-check
source .venv-check/bin/activate
python3 -m pip install requests matplotlib
./jetson/analysis/run.sh verify
./jetson/analysis/run.sh test
cat jetson/analysis/results/colab-test.csv
cat jetson/analysis/exp04-test.csv

BENCH=$(mktemp -d) &&
  cp -R jetson/analysis/results/yolo/20261214-043021-precision-556679/. "$BENCH/" &&
  ./jetson/analysis/run.sh vision-compare "$BENCH"
deactivate
```

**기대 결과**　`colab-test.csv`의 `qwen3_exp03` 완전 일치 건수는 튜닝 전 76건, 튜닝 후 212건입니다. 정밀도 비교 명령은 `FP16`을 출력합니다.

<a id="measure"></a>

### YOLO26n 정밀도별 추론 지연시간 측정

[3절](#vision)의 비교용 엔진 세 개를 만든 뒤 Jetson에서 아래 명령을 실행합니다. 평가 사진 210장으로 정확도를 측정하고, 각 구성에서 100회 예열 후 200장씩 3회 처리합니다.

- `yolo --measure`로 PyTorch FP32와 TensorRT FP32·FP16·INT8을 측정합니다. `metrics.csv`에서 `infer_ms_mean`은 평균 추론 시간, `image_ms_mean`은 사진 읽기와 전후 처리까지 포함한 장당 평균 시간입니다.
- `vision-compare`는 정확도와 장당 지연시간을 비교해 `decision.csv`에 선정 결과를 기록합니다.

```bash
cd ~/boodi-buddy
source .venv/bin/activate
(
  set -e
  cd jetson/analysis
  ./run.sh yolo --measure PT FP32 FP16 INT8
  RUN=$(ls -dt results/yolo/*-precision-* | head -1)
  ./run.sh vision-compare "$RUN"
  cat "$RUN/metrics.csv"
  cat "$RUN/decision.csv"
)
```

**기대 결과**　아래는 팀의 Jetson 측정값입니다. 같은 조건에서 실행해도 보드 부하와 클럭에 따라 지연시간은 달라질 수 있습니다.

| 구성 | mAP50–95 | 평균 추론 | 장당 평균 | 장당 p95 |
| --- | ---: | ---: | ---: | ---: |
| PyTorch FP32 | 0.2518 | 28.91 ms | 38.99 ms | 42.59 ms |
| TensorRT FP32 | 0.2518 | 25.39 ms | 44.76 ms | 53.74 ms |
| **TensorRT FP16** | **0.2518** | **12.61 ms** | **29.12 ms** | **35.42 ms** |
| TensorRT INT8 | 0.2308 | 15.20 ms | 32.53 ms | 39.73 ms |

팀 측정에서 **FP16**은 최고 mAP50–95와의 차이가 0.005 이내인 구성 중 장당 p95가 가장 짧았습니다. PyTorch FP32 대비 평균 추론 시간은 56.4%, 장당 평균 시간은 25.3% 줄었습니다. [원자료](jetson/analysis/results/yolo/20261214-043021-precision-556679/metrics.csv) · [밥 주기 지연 분석과 측정 범위](jetson/analysis/bottleneck/README.md)

<details>
<summary>선정 엔진 설치와 exp04 Q8_0 독립 시험</summary>

실험 폴더의 `decision.csv`를 확인하고, 측정한 엔진을 게임에 반영할 때만 `jetson/analysis/`에서 `./run.sh vision-install results/yolo/측정폴더명`을 실행합니다. 기존 선택 파일을 교체하며, 다음 Vision 서버 기동부터 적용됩니다.

LLM 시험은 [used_train.jsonl](https://drive.google.com/file/d/1ObWTUxMNlWhy1MKUpWQwR4ehpsjgMju7/view)과 [검증·시험 데이터](https://drive.google.com/drive/folders/1pYcVYeuWXs8gPBI_CKk6Zzway-sIs1fG)의 `val.jsonl`, `test.jsonl`을 Jetson의 `jetson/analysis/reference/exp04/`에 둡니다. 폴더가 없다면 저장소 루트에서 `mkdir -p jetson/analysis/reference/exp04`로 만듭니다. 팀 GGUF 원본을 사용합니다. 평가 스크립트가 SHA-256을 검사하고 `18081` 포트에 전용 서버를 시작합니다. 이전 `eval/test/exp04-Q8` 결과가 있으면 별도 보관 후 실행합니다.

```bash
cd ~/boodi-buddy/jetson/analysis
source ../../.venv/bin/activate
P="$PWD/reference/exp04"
./run.sh exp04 "$P" --split test --model ../../models/boodi-exp04-epoch4-Q8_0.gguf --label exp04-Q8
./run.sh exp04 "$P" --split test --summary exp04-Q8
cat "$P/exp04-test.csv"
```

팀 시험에서는 판단 240건 중 214건이 일치하고 보고 83건 중 77건이 통과했습니다. [세부 조건과 비교 절차](jetson/analysis/README.md#exp04)

</details>

## 8. 팀원 및 역할

| 팀원 | 담당 작업 | 기여율(발표안) |
| --- | --- | ---: |
| 장수정 | LLM 학습·평가, YOLO 최적화, 함수 검증, 초기 설계, 보고서 작성과 발표 | 40% |
| 박종하 | 게임 로직, 웹 명령 처리, BLE 규격, 납땜, 2차 모델 학습, 발표 자료 공동 제작 | 20% |
| 왕혜영 | 회로·상세 설계, Nano·GPS 구현, 웹·DB 연동, Jetson 성능 분석, 시연, 발표 자료 공동 제작 | 40% |

<p align="center"><a href="#top">맨 위로</a>　·　<a href="https://www.youtube.com/watch?v=CbN2s2bzBYE">시연 영상 보기</a></p>

