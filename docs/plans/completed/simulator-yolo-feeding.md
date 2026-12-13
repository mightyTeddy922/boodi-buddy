# Simulator 밥 주기와 YOLO26n 연동

## 목적과 범위

Jetson에서 실행하는 [시뮬레이터](../../components/simulator.md)에 [음식 인식 모듈](../../../jetson/yolo/README.md)을 선택적으로 연결한다. 가상 Arduino의 밥 주기와 먹기 테스트 양쪽에 같은 인식값을 적용한다. 수동 입력 기본값, [게임 규칙](../../specifications/game-rules.md), [MQTT](../../specifications/mqtt-protocol.md), [BLE](../../specifications/ble-protocol.md), DB 구조를 유지한다. 실물 게임 런타임과 LLM 배포는 범위에서 제외한다.

## 완료 기준 및 검증

- [x] 새 요청마다 최근 5프레임 중 3회 일치하는 음식만 사용하고 카메라를 해제한다.
- [x] 미검출·복수 음식·낮은 신뢰도·카메라 오류·ACK 유실과 재전송을 검증한다.
- [x] 기본 모드 회귀 테스트와 격리 DB에서 실제 엔진 및 제어판 동작을 확인한다.
- [x] [실행 절차](../../specifications/simulator-usage.md)와 검증 결과를 기록한다.

## 진행 상황

기존 수동 Vision 입력과 같은 경로에 연결한다. 모델과 카메라 선택은 서버 환경에서만 허용한다. 이 장비에서 생성한 엔진과 평가 데이터는 Git에 포함하지 않는다.

## 검증 결과

- `PYTHONPATH=simulator:. python -B -m unittest discover -s simulator/verification`에서 제어판 21건 통과. 자동 모드의 수동 주입 거절, 인식 실패, 카메라 해제, ACK 재전송, 이중 정산 방지를 포함한다.
- `PYTHONPATH=simulator:. python -B -m unittest discover -s jetson/verification`에서 37건 통과. 음식 전용 모델의 클래스 순서와 사람 클래스 생략을 모의 검증했다. 저장소의 기존 pytest 39건도 통과했다.
- Chromium 390px에서 기본 제어판의 [브라우저 검증](../../../simulator/verification/panel.js)을 통과했다. 수동 모드에서 YOLO 버튼이 숨겨지고 기존 재우기 메뉴를 포함한 네 항목이 표시되는지 확인했다.
- 별도의 개발 DB에서 실제 FP16 엔진과 서로 다른 COCO 바나나 사진 3장을 사용했다. 제어판에서 밥 주기를 누르자 평균 신뢰도 82.96%, 먹기 명령과 정상 가상 ACK, 포만감 30 → 50을 확인했다.
- USB 웹캠에서 음식 미검출과 요청 종료 후 장치 해제를 확인했다. 실물 음식을 웹캠 앞에 제시하는 시험, Nano의 실제 실행 ACK 및 Qwen3 배포 검증은 별도 작업이다.

## 측정 조건과 한계

Jetson Orin Nano, L4T 36.4.3, MAXN_SUPER, PyTorch 2.8.0, TensorRT 10.3.0, Ultralytics 8.4.60에서 [기존 벤치마크](../../../jetson/yolo/benchmark_yolo.py)를 실행했다. 사전학습 YOLO26n, 입력 크기 640, 배치 1로 COCO val2017 음식 사진 310장 중 보정용 100장을 제외한 210장을 평가했다. 지연 시간은 워밍업 20회 이후 200회 평균이다.

| 실행 방식 | 음식 5종 mAP50 | mAP50–95 | 모델 추론 | 이미지 처리 전체 | 초당 이미지 |
| --- | ---: | ---: | ---: | ---: | ---: |
| PyTorch FP32 | 0.372 | 0.250 | 36.60 ms | 46.35 ms | 21.6 |
| TensorRT FP16 | 0.372 | 0.252 | 12.67 ms | 28.38 ms | 35.2 |

이 값은 해당 장비의 단일 실행 결과다. 카메라 열기, 복수 프레임 투표, 장치 ACK 대기는 이미지 벤치마크에 포함되지 않는다. TensorRT FP32와 INT8은 이번 측정에서 제외했다.
