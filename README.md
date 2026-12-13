# Boodi Buddy (부디버디)

한성대학교 캠퍼스와 상호작용하는 다마고치형 지능형 IoT 게임.

지능형 IoT 통신시스템 기말 프로젝트 · 팀 12

## 프로젝트 소개

부디버디는 카메라와 센서를 통해 주변 환경을 인식하고, Jetson에서 실행되는 온디바이스 LLM이 캐릭터의 행동을 판단하며, Arduino 게임기가 그 결과를 화면과 물리적 액션으로 표현하는 프로젝트이다.

캠퍼스 산책, 음식 인식, 환경 반응, 자연어 대화를 통해 인식 → 판단 → 행동 → 보고의 전체 루프를 구현한다.

## 주요 기능

아래는 기획안에 정의된 목표 기능이며, 실제 구현 완료 여부를 의미하지 않는다.

| 기능 | 설명 |
| --- | --- |
| 음식 인식 | 웹캠과 YOLO26n을 이용한 음식 검출 및 먹기·거절 판단 |
| 센서 반응 | 온습도와 흔들림에 따른 캐릭터 반응 |
| GPS 산책 | 캠퍼스 유효 산책 시간 및 지정 지점 방문 기록과 복귀 후 정산 |
| 캐릭터 | 상상부기, 한성냥이, 상찌의 성격과 상태에 따른 행동 |
| 자연어 명령 | 웹에서 수면 전환, 상태 조회 및 대화 |
| 게임기 | TFT LCD, 조이스틱, 택트 스위치, LED, 부저 |
| 웹 대시보드 | 캐릭터 상태, 센서, 인식 결과, 산책 및 행동 이력 표시 |

## 기술 스택

| 개발 요소 | 기술 및 실행 환경 |
| --- | --- |
| Jetson | Jetson Orin Nano, Python, SQLite, Bleak, Paho MQTT |
| Arduino | Arduino Nano 33 BLE Rev2, Arduino C++ · ArduinoBLE |
| Raspberry Pi | Raspberry Pi 4, Mosquitto |
| Web | Flask, HTML, CSS, JavaScript(fetch 기반 공통 AJAX), Paho JS, CSR |
| Vision | YOLO26n, ONNX, TensorRT |
| LLM | llama-server, Function Calling; 모델 및 학습은 별도 담당 |
| Simulator | Python |
| 개발 환경 | Docker Compose 기반; 별도 인프라 설정 파일 및 환경별 호스트 로컬 데이터 bind mount |

Jetson은 Python과 Bleak로 Nano에 연결한다. 실물 게임기는 Arduino C++로 구동하며 MicroPython 코어도 가상 검증에 사용한다. 웹 프론트엔드는 별도 프레임워크 없이 구성한다.

## 저장소 구조

```text
boodi-buddy/
├── AGENTS.md
├── README.md
├── ARCHITECTURE.md
├── .gitignore
├── .editorconfig
├── docs/
│   ├── guidelines/
│   ├── components/
│   ├── specifications/
│   └── plans/
│       ├── requested/
│       ├── progress/
│       └── completed/
├── jetson/
├── web/
├── arduino/
├── raspberry-pi/
├── simulator/
│   ├── jetson/
│   └── arduino/
└── llm-training/
```

웹 소스는 Web 컴포넌트의 Flask 애플리케이션에서 게임 데이터를 주입하지 않은 HTML/CSS/JS로 제공한다. 브라우저가 공통 AJAX로 REST API를 호출하고 MQTT로 실시간 갱신한다. Flask 세션 인증과 MQTT 계정·ACL을 적용하며 초기 평문 통신은 신뢰된 팀 전용망에 제한한다. 상세 정책은 [보안 가이드](docs/guidelines/security.md)를 따른다. llm-training은 별도 팀원 담당 영역으로 유지한다.

## 문서

- [부디버디 프로그램 구현 가이드](docs/course-integration-checklist.md)
- [개발 에이전트 지침](AGENTS.md)
- [시스템 아키텍처](ARCHITECTURE.md)
- [개발 가이드라인](docs/guidelines/)
- [컴포넌트 정의](docs/components/)
- [상세 명세](docs/specifications/)
- [개발 요청](docs/plans/requested/)
- [개발 진행](docs/plans/progress/)
- [개발 완료](docs/plans/completed/)

본 프로젝트는 문서 중심 개발을 적용한다. 기능, 인터페이스, 개발 규칙은 관련 문서에서 정의하며, 문서화되지 않은 개발은 진행하지 않는다. 빈 문서는 아직 명세가 작성되지 않은 상태를 의미한다.

## 개발 및 실행

초기 단계에서는 서버와 가상 Arduino·Jetson 및 AI 응답을 이용하여 인터페이스를 검증하고, 이후 실제 장비 및 모델로 교체하면서 통합한다. 가상 구현은 회귀 검증을 위해 유지한다.

MQTT 브로커는 [Raspberry Pi 운영 구성](raspberry-pi/README.md) 또는 [Simulator 로컬 구성](simulator/README.md)으로 시작한다. Flask는 [Web 실행 절차](web/README.md), 환경별 SQLite는 [Jetson 실행 절차](jetson/README.md)를 따른다.

### Nano 33 BLE 게임기

[펌웨어 빌드와 게임 실행 절차](arduino/nano-game/README.md)에 따라 설정한다. 개발용 Jetson에서 게임 런타임을 시작하려면 `./jetson/nano.sh start`, 연결과 센서 상태를 보려면 `./jetson/nano.sh status`를 사용한다. `./arduino/verification/mock_walk.sh`는 보드 없이 GPS 산책과 보상을 임시 DB로 검사한다.

현재 배선은 [Nano 실물 연동 가이드](hardware/ble-diagnostics/README.md)를 따른다. Nano가 센서를 읽고 Jetson과 BLE로 통신하며 Uno는 GPS에 전원만 공급한다. 진단 펌웨어를 올리면 게임이 중단된다.

### Uno·USB 시리얼 기반 초기 구현

아래의 초기 배선용 스케치는 현재 GPS 전원을 공급하는 Uno에 올리지 않는다.

초기 구현은 별도로 실행할 수 있다. `edge/`는 인식·판단·게임 로직과 시리얼 통신을 담당하고, `firmware/`는 센서와 출력을 Uno에 연결한 초기 배선용이다. `dashboard/`는 초기 MQTT 규격을 사용하는 로컬 대시보드다. `training/`과 `evaluation/`에는 학습 데이터 초안과 평가 스크립트가 있다.

저장소 루트에서 Python 3.10 이상으로 키보드 시뮬레이션을 실행한다. 종료하려면 `q`를 입력한다.

```bash
python -m edge.main --sim --rules
python -m pip install -r requirements-dev.txt
python -m pytest
```

Uno 초안의 실물 실행 명령은 `python -m edge.main`이다. 의존성은 `requirements.txt`를 참고하고 llama-server와 Mosquitto를 준비한다. `--no-fallback`을 지정하면 LLM 오류 시 규칙 기반 판단으로 전환하지 않는다. 초기 대시보드는 `python -m dashboard.server`로 시작해 [로컬 8000번 포트](http://127.0.0.1:8000/)에서 확인한다. 이 초안의 실물 연동 및 LLM·YOLO 추론은 검증 전이다.

### 초기 기획 및 구현 자료

- [기획안](docs/기획안.md) · [간단 버전](docs/기획안_간단.md)
- [할 일과 일정](docs/할일.md)
- [회의에서 정할 것](docs/확인필요.md)
- [통신 규격](docs/통신규격.md) · [핀맵](hardware/README.md) · [펌웨어](firmware/README.md) · [파인튜닝](training/README.md)
- [협업 규칙](CONTRIBUTING.md)
- [드라이브 원본](https://drive.google.com/drive/folders/1Iq2LlN90Sw224yN0olTJv_aGoCeJqcro) (`docs/source/`는 2026-11-30 사본)

## 기말 프로젝트 검증 목표

- 외부 인터넷 없이 Jetson에서 LLM 추론 및 함수 호출을 실행한다.
- 음식 검출 결과와 실제 센서값을 판단에 반영한다.
- BLE를 통해 LED·부저 등 물리 액션을 실행하고 ACK를 확인한다.
- 별도 담당자가 수행하는 커스텀 LLM 파인튜닝 및 배포 결과를 연동한다.
- 모델 및 전체 루프의 정확도, 지연, 성공률, 메모리·전력을 측정한다.
- MQTT 브로커 중단 중에도 핵심 게임 기능과 HTTP 조회가 유지되는지 검증한다.

## 참고 자료

기획의 기준은 팀의 「부디버디 (Boodi Buddy) 기획안 상세 ver」(22페이지)이다. 해당 원본 PDF는 현재 저장소에 포함되어 있지 않다. 기획안과 이후 합의가 다른 경우 차이를 명시하고 관련 문서를 최신화한다.

## 모델 성능 측정

[1차 튜닝과 Jetson 추론 성능 분석](jetson/analysis/README.md)에서 데이터 분할, 모델 선정 근거와 시험 결과를 확인할 수 있다. 저장된 측정값은 모델 가중치 없이도 재집계할 수 있다.

```bash
cd jetson/analysis
./run.sh test
./run.sh summary
```
