# 부디버디 YOLO (음식 인식) — 담당: 장수정

사전학습 **YOLO26n**(COCO 80종)을 그대로 쓴다. 바나나·사과·오렌지·브로콜리·당근·사람을 이미 알기 때문에 학습은 하지 않는다.
할 일은 세 가지다.
1. Jetson에서 **ONNX → TensorRT FP32·FP16·INT8**로 바꾼다.
2. 정확도와 속도를 비교한다 (기획안 5.1, 채점 항목 E1·E2).
3. 게임 엔진이 쓸 **`vision.py`**(5프레임 중 3프레임 투표)를 넘긴다.

## 측정한 엔진으로 게임 실행

[네 구성 비교와 재현 절차](../analysis/README.md#6-음식-인식과-보드-자원)에 따라 같은 Jetson에서 만든 엔진을 검사한다. 원본 FP16 엔진은 그대로 둔다. `vision-install`은 결과 해시를 확인하고 `work/yolo26n_selected.engine`만 교체한다. 시작할 때 선택 파일이 없으면 `work/yolo26n_fp16.engine`을 사용한다. 수동 실행에서 지정한 `--engine` 경로가 우선이다.

기존 Vision 서버에는 재기동 후 적용된다. 자동 실행 중이면 진행 중인 밥 주기가 끝난 후 호스트의 `boodi-ai-vision.service`를 중지하고 [Nano 실행 절차](../../docs/NANO_AI_RUNBOOK.md)에서 사용하던 모드로 다시 시작한다. 원복할 때는 선택 파일의 이름을 바꿔 보관한 뒤 기존 FP16 경로로 재기동한다. 자동 실행은 이미 응답하는 다른 서버를 강제로 바꾸지 않는다.

## 파일

| 파일 | 어디서 실행 | 하는 일 |
|---|---|---|
| `env_check.py` | Jetson | 0단계: torch·CUDA·TensorRT·ultralytics, 전력 모드 확인 |
| `prepare_food_data.py` | Jetson | 1단계: COCO val2017에서 음식 사진만 골라 보정용·평가용으로 나눔 |
| `export_engines.py` | Jetson | 2단계: FP32·FP16·INT8 TensorRT 엔진 만들기 |
| `benchmark_yolo.py` | Jetson | 3단계: 정밀도별 mAP·지연시간·FPS 표 (`work/benchmark.md`) |
| `vision.py` | Jetson | 4단계: 음식 인식 모듈 (엔진이 import) + 실시간 확인 도구 + 화면 사진 저장(`--snapshot`) |
| `common.py` | — | 공통 설정 (음식 목록, 파일 경로) |
| `tools/laptop_cam_server.py` | **노트북** | Jetson에 웹캠이 없을 때 노트북 카메라를 Jetson으로 보냄 |

결과물(데이터, 엔진, 측정 결과)은 모두 `jetson/yolo/work/`에 생긴다. 이 폴더는 GitHub에 올리지 않는다. 엔진은 그 Jetson 전용이라 다른 기기에서는 다시 만들어야 한다.
`.gitignore`에 추가:
```
jetson/yolo/work/
```

## 전체 순서 (예상 1.5~2.5시간)

### 0. Jetson에 파일 올리기 (노트북에서)
```bash
ssh <jetson-user>@<jetson-tailscale-ip> "mkdir -p ~/boodi-buddy/jetson"
scp -r jetson/yolo <jetson-user>@<jetson-tailscale-ip>:~/boodi-buddy/jetson/
ssh <jetson-user>@<jetson-tailscale-ip>
cd ~/boodi-buddy
```
이후 명령은 모두 Jetson의 `~/boodi-buddy`에서 실행한다. 오래 걸리는 단계는 `tmux`(또는 `screen`) 안에서 돌리면 SSH가 끊겨도 계속 돈다: `tmux new -s yolo`, 다시 붙기는 `tmux attach -t yolo`.

### 1. 환경 확인 (5분)
```bash
python3 jetson/yolo/env_check.py
```
- `torch`의 `cuda: True`, `tensorrt`, `ultralytics`가 모두 나오면 통과.
- `ultralytics`가 없으면 `pip3 install ultralytics onnx onnxslim`
- `cuda: False`이거나 torch가 없으면 일반 `pip install torch`로는 안 된다. **JetPack에 맞는 NVIDIA용 torch**가 필요하다. 먼저 팀원에게 수업 실습 때 쓰던 환경(가상환경·Docker)이 있는지 물어보고 그 환경을 쓴다. 없으면 Ultralytics의 Jetson 안내(https://docs.ultralytics.com/guides/nvidia-jetson/)를 따른다.
- 가상환경을 새로 만들면 `--system-site-packages`를 붙여야 JetPack의 TensorRT가 보인다.

### 2. 전력 모드·클럭 고정 (측정 조건, 2분)
```bash
sudo nvpmodel -q          # 현재 모드 확인 → 보고서에 기록
sudo jetson_clocks        # 클럭 고정 (재부팅하면 풀림)
```
`sudo` 비밀번호가 없으면 팀원에게 부탁한다. 못 하면 현재 모드만 기록하고 그대로 측정한다.

### 3. 평가·보정용 사진 준비 (10~20분, COCO 약 1GB 내려받기)
```bash
python3 jetson/yolo/prepare_food_data.py
```
- COCO val2017 5,000장 중 음식 5종이 있는 사진만 고른다. 100장은 **INT8 보정용**, 나머지는 **평가용**이다. 둘은 겹치지 않는다.
- 직접 찍은 사과 사진을 보정에 더하고 싶으면 사진을 Jetson 폴더(예: `~/my_apples`)에 올린 뒤 `--extra-calib ~/my_apples`를 붙인다. 라벨이 없는 사진이라 평가에는 쓰지 않는다.

### 4. TensorRT 엔진 만들기 (15~30분)
```bash
python3 jetson/yolo/export_engines.py            # FP32, FP16, INT8 모두
```
- `work/yolo26n_fp32.engine`, `_fp16.engine`, `_int8.engine`과 중간 산출물 `yolo26n.onnx`가 생긴다.
- 하나만 다시 만들 때: `python3 jetson/yolo/export_engines.py INT8`

### 5. 정확도·속도 비교 (10~20분)
```bash
python3 jetson/yolo/benchmark_yolo.py
```
- 결과는 `work/benchmark.md`(보고서용 표)와 `work/benchmark.json`에 저장된다.
- 지표: 음식 5종 mAP50·mAP50-95, 음식별 AP50, 추론 ms(모델만), 전체 ms·FPS(사진 1장 넣고 결과까지), 파일 크기.
- PyTorch(.pt) 결과도 기준선으로 같이 나온다.
- **어떤 엔진을 쓸지:** INT8의 mAP가 FP16보다 크게 떨어지지 않으면(예: 0.02 이내) INT8, 아니면 FP16을 게임에 쓴다. INT8이 더 느리거나 부정확하게 나와도 그대로 기록한다 (기획안 5.1).

### 6. 실시간 확인 (웹캠 없이: 노트북 카메라, 10분)
1. **노트북**에서 (Python, `pip install opencv-python` 필요):
   ```bash
   python tools/laptop_cam_server.py --bind <노트북 Tailscale IP>
   ```
   노트북 브라우저에서 `http://localhost:8090`에 카메라 화면이 보이면 성공이다. Windows 방화벽 창이 뜨면 허용한다. Mac은 터미널의 카메라 권한을 허용한다.
2. 노트북 Tailscale IP(100.x.x.x)를 확인한다: Tailscale 앱 또는 `tailscale ip -4`
3. **Jetson**에서:
   ```bash
   python3 jetson/yolo/vision.py --source http://<노트북 Tailscale IP>:8090/frame.jpg
   ```
4. 노트북 카메라에 사과를 보여 주면 프레임마다 `apple conf 0.87 …`이 찍히고, 5프레임 중 3번 이상이면 `✅ 확정 {"food": "apple", …}`이 나온다.
5. 밥 주기 1회처럼 시험: `--once` (3초 안에 확정, 못 하면 `food: null`)

노트북 방식은 네트워크 시간이 섞이므로 **속도 측정에는 쓰지 않는다**. 속도는 5단계 값을 쓴다. 사과 말고 다른 음식은 화면에 사진을 띄워 비춰 보거나, 사진 폴더로 시험한다: `--source ~/some_photos`

### 7. 게임 엔진(③)에 넘기기
```python
from jetson.yolo.vision import FoodVision, open_source

vision = FoodVision()   # 선정해 설치한 엔진 우선
cam = open_source(0)                                           # Jetson 웹캠 (/dev/video0)

# 게임기에서 '밥 주기'를 확정한 뒤
v = vision.wait_for_food(cam, timeout=3.0)
situation["vision"] = {"food": v["food"], "conf": v["conf"], "person": v["person"]}
# MQTT boodi/ai/vision 발행: {"food": v["food"], "conf": v["conf"], "latency_ms": v["latency_ms"]}
```
- `food`: `banana` `apple` `orange` `broccoli` `carrot`, 서로 다른 음식이 함께 잡히면 `multiple`, 3초 안에 확정 못 하면 `None`(규칙 F2). interface.md 3장 형식 그대로다.
- `conf`: 확정한 음식이 검출된 프레임들의 평균 신뢰도. 검출 기준을 0.25로 두어서 0.25~0.5 사이의 낮은 신뢰도도 나오고, LLM이 이를 보고 판단한다(규칙 F4, 힌트 `low_conf`).
- 같은 음식 이벤트를 두 번 처리하지 않는 것은 엔진 쪽 규칙(`event_id`)을 따른다.

### 8. 웹캠 확인 (혼자 원격으로, 팀원은 꽂기만)
음식을 보여 주는 인식 확인은 6단계(노트북 카메라 + 사과)에서 끝낸다. 모델·코드는 같고 카메라만 다르다.
웹캠은 "열리는지, 화면이 제대로 찍히는지, 아무것도 없을 때 음식을 잘못 잡지 않는지"만 원격으로 본다.
1. 장치 확인: `ls /dev/video*` → `/dev/video0`이 보이면 인식된 것. 없으면 팀원에게 다른 포트(본체)에 꽂아 달라고 한다.
   보이는데 안 열리면 `groups`에 `video`가 있는지 확인한다.
2. 화면 사진 찍기 (Jetson):
   ```bash
   python3 jetson/yolo/vision.py --source 0 --snapshot ~/cam.jpg
   ```
   `~/cam.jpg`(원본)와 `~/cam_det.jpg`(검출 박스)가 생긴다. 노트북으로 가져와 열어 본다:
   ```bash
   scp <jetson-user>@<jetson-tailscale-ip>:~/cam*.jpg .
   ```
   방향·밝기·초점, 음식을 들이밀 자리가 화면에 들어오는지 본다. 밝기 평균이 30 아래면 너무 어둡다.
3. 잘못 잡지 않는지: `python3 jetson/yolo/vision.py --source 0 --once` → 음식이 없으면 `"food": null`이어야 한다.

### 9. 시연 직전 (현장, 5분)
- 강의실에서 웹캠 앞에 사과를 들고 `python3 jetson/yolo/vision.py --source 0 --once` → `apple` 확정되는지 본다 (기획안 8.2 오인식 대비).
- 안 잡히면: 조명을 밝게 / 사과를 카메라에서 30~60cm / 배경을 단순하게. 그래도 안 되면 `--det-conf 0.2`로 낮춰 본다.

## 보고서에 남길 것
- `work/env.json`: JetPack, torch·TensorRT 버전, 전력 모드
- `work/food_data.json`: 보정·평가 사진 수, 음식별 박스 수
- `work/export_log.json`: 엔진별 파일 크기, 변환 시간
- `work/benchmark.md`: 정밀도별 비교표 (그대로 붙이기)
- 실시간 확인 화면 캡처 (노트북 카메라 + 사과, 확정 로그)

- 통합 보완: 노트북 카메라 서버의 `X-Frame-ID`가 같은 캡처는 중복 집계하지 않는다. 오래된 캡처는 서버가 503을 반환한다. `--once` 사진 폴더 시험에서 같은 파일을 3회 반복해 확정하지 않는다. 평균 신뢰도는 반올림 없이 Guard로 전달한다. 카메라 서버 기본 바인딩은 로컬(127.0.0.1)이므로 원격 테스트 때 위처럼 Tailscale IP를 지정한다.

## Nano 실물 런타임 연결

게임 런타임의 VisionClient에 연결하는 호스트 HTTP 서비스(`vision_server.py`)를 추가했다. 실제 실행 설정은 [Nano AI 실행 가이드](../../docs/NANO_AI_RUNBOOK.md)를 따른다. 기존 5프레임 투표와 모델/양자화 평가 코드는 변경하지 않는다.
