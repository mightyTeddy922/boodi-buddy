# Jetson

> 상태: 초기 설계 및 권장 환경. 실제 설치·실행 검증 전. 원본 기획안 2~13, 17~19페이지 및 상위 아키텍처를 기준으로 작성한다.

## 1. 개요

Jetson Orin Nano는 부디버디의 중앙 게임 서버이다. 일반적인 Linux 컴퓨터에 NVIDIA GPU가 결합된 엣지 AI 플랫폼이며, Arduino와 달리 운영체제 위에서 Python 애플리케이션과 AI 추론 서비스를 실행한다. 게임 상태의 기준은 Jetson에 있고, Arduino는 센서·물리 액션, Raspberry Pi는 웹 이벤트 중계를 담당한다.

소스 위치: [jetson/](../../jetson/). 전체 구성: [ARCHITECTURE.md](../../ARCHITECTURE.md).

## 2. 기술 스택 및 버전

2026-12-12 기준 공식 문서에서 확인 가능한 호환 계열을 초기 권장값으로 선정했다. 최신 버전을 일괄 설치하는 의미가 아니며 실제 장비 버전과 검증 결과를 별도로 기록해야 한다.

| 기술 | 초기 기준 | 역할 및 선정 이유 |
| --- | --- | --- |
| NVIDIA Jetson Orin Nano | 실제 모듈 및 RAM 용량 확인 필요 | ARM64 엣지 AI 서버 |
| JetPack | 6.2.1 (권장 기준) | Orin을 지원하는 Ubuntu 22.04 기반의 일관된 AI 스택 |
| Jetson Linux (L4T) | 36.4.4 | NVIDIA 드라이버 및 보드 지원 |
| Ubuntu | 22.04 LTS, ARM64 | JetPack 기본 OS |
| Linux kernel | 5.15 계열 | JetPack 기본 커널 |
| CPython | 3.10.x | Ubuntu 22.04 기본 계열; OS Python 교체 금지 |
| CUDA | 12.6 | GPU 연산 |
| cuDNN | 9.3 | 딥러닝 연산 라이브러리 |
| TensorRT | 10.3 | 최적화된 모델 추론 |
| BlueZ | 5.64 계열 | Linux BLE 스택; 실제 OS 패키지 확인 |
| Flask | 3.1.x | HTTP API 및 HTML 제공 |
| Jinja2 | 3.1.x | Flask 의존성; 게임 데이터 SSR에는 사용하지 않음 |
| Bleak | 1.1.1 후보 | Python 3.10 및 BlueZ 5.55 이상 지원 |
| paho-mqtt | 2.1.0 후보 | MQTT 발행 클라이언트 |
| MQTT | 3.1.1 | Pi 브로커와 통신 |
| SQLite | 3.37.2 계열 | Ubuntu 기본 계열; Python sqlite3 연결 버전 확인 |
| Ultralytics | 8.4.x (YOLO26 지원 빌드) | 음식 검출 및 모델 변환; 정확한 패치 검증 필요 |
| YOLO | YOLO26n | 기획안의 사전학습 검출 모델 |
| PyTorch / torchvision / ONNX / OpenCV | TBD | JetPack, ARM64, 모델 변환 호환 조합 확인 후 고정 |
| llama.cpp / llama-server | TBD (릴리스 또는 커밋 SHA) | 별도 담당자 모델의 로컬 추론 서버 |
| Docker Engine / Docker Compose | 필수 인프라 구성 방식; 정확한 버전 TBD | JetPack 호환 Docker Engine 및 Compose CLI 플러그인 사용 |

JetPack 구성품은 독립적으로 최신 버전으로 교체하지 않는다. 이미 설치된 JetPack이 다르면 먼저 실제 조합을 확인하고 호환성을 검토한다. Python 3.10 및 Ubuntu 22.04의 지원 수명도 추후 유지보수 계획에서 확인한다. 라이브러리 패치 버전은 설치·통합 검증 후 의존성 파일과 함께 고정한다.

## 3. 내부 구성과 책임

| 영역 | 책임 | 책임지지 않는 것 |
| --- | --- | --- |
| Flask | 화면·API, 입력 검증, 요청 접수·조회 | 직접 BLE 제어 및 임의 게임 상태 변경 |
| Game Engine | 이벤트 처리, 상태 전이, 정책 검증, 저장 조정 | AI 모델 학습 |
| Vision | 웹캠 입력, 음식 검출·안정화 | 먹기 여부 결정 |
| LLM 연동 | 상태 전달, 함수 호출 결과 수신·검증 | 모델 내부 학습 또는 장치 직접 제어 |
| BLE 연동 | 검색, 연결, Notify 수신, Write 및 실행 ACK | 상태 계산의 기준 결정 |
| SQLite | 상태와 이력 영속화, 산책 정산 트랜잭션 | 장치 통신 |
| MQTT 발행 | 웹 표시용 상태·이벤트 전달 | 게임 제어 경로 |
| Web | 사용자 인터페이스 제공 | 서버 상태의 독립적 변경 |

위 표는 논리적 책임 구분이며 아직 확정되지 않은 Python 패키지명이나 실행 프로세스 수를 규정하지 않는다.

## 4. 기능 요구사항

| ID | 기능 | 요구사항 및 기대 결과 |
| --- | --- | --- |
| JETSON-001 | 시작 및 상태 복구 | 저장된 펫 상태를 조회하고 연결 상태를 구분한다. 초기값은 게임 규칙에서 정의한다. |
| JETSON-002 | BLE 연결 | Arduino의 GATT 이벤트를 구독하고 연결 종료 후 재검색·재구독한다. |
| JETSON-003 | 센서 및 이벤트 | 온습도·흔들림·메뉴 입력을 내부 게임 큐에서 처리한다. |
| JETSON-004 | 음식 인식 | 최근 5프레임 중 3프레임 이상 동일 음식 검출 시 확정한다. 대상은 바나나·사과·오렌지·브로콜리·당근이다. |
| JETSON-005 | LLM 판단 | 음식, 환경, 펫 상태 및 텍스트 명령을 전달하고 함수·인자·실행 조건·중복을 검증한다. |
| JETSON-006 | 장치 제어 | 검증한 명령을 BLE Write로 전송하고 cmd_id의 실제 실행 ACK를 확인한다. 먹기 성공만 포만감에 반영한다. |
| JETSON-007 | 게임 상태 | 포만감·행복도·체력·수면 및 성격 정보를 관리한다. 수치 계산은 게임 코드가 담당한다. |
| JETSON-008 | 산책 정산 | 전체 세션 수신 후 정산·방문 지점·체력 변경을 한 트랜잭션으로 저장하고 중복 정산을 방지한다. |
| JETSON-009 | HTTP | 게임 데이터 없는 화면·정적 자원, 인증된 상태·이력 조회, 비동기 채팅 접수 및 결과 조회를 제공한다. |
| JETSON-010 | MQTT | 상태 및 보고를 Pi에 발행한다. 브로커 장애 중 핵심 게임 기능과 HTTP 조회가 유지되어야 한다. |
| JETSON-011 | 성능·추적 | 이벤트와 AI 판단·실행 ACK를 연결할 수 있는 기록을 남긴다. |
| JETSON-012 | 접근 제어 | 보호 API의 세션 인증·인가 및 CSRF를 검증하고 비인가 요청을 거절한다. 서버에서 입력·권한 및 게임 상태를 검증한다. |

## 5. 대표 동작 흐름

1. Arduino의 메뉴 이벤트와 센서값을 수신한다.
2. 음식 인식 결과를 확보한 뒤 LLM에 판단을 요청한다.
3. 허용된 함수와 인자 및 게임 정책을 검증한다. 잘못된 판단은 명세의 기본 반응으로 처리한다.
4. BLE로 실행 명령을 보내고 Write 응답과 실제 실행 ACK를 구분한다.
5. 성공 결과를 SQLite에 기록하고 웹 표시용 이벤트를 MQTT로 발행한다.

채팅 요청은 Flask에서 게임 큐로 전달한다. 산책은 Arduino가 오프라인에서 기록하고 복귀 후 정산한다. 상태 변경 순서, 큐 크기, 타임아웃·재시도는 명세 확정 대상이다.

## 6. 초기 개발 및 유지보수

실제 환경을 변경하기 전에 아래 읽기 위주의 확인 명령을 실행한다. 미설치 명령은 별도로 기록한다.

```bash
cat /etc/os-release
cat /etc/nv_tegra_release
uname -m
python3 --version
dpkg-query -W nvidia-jetpack nvidia-l4t-core bluez libnvinfer10
python3 -c "import sqlite3; print(sqlite3.sqlite_version)"
python3 -c "import tensorrt; print(tensorrt.__version__)"
bluetoothctl show
ls /dev/video*
ss -ltn
```

초기에는 서버 상태·DB·큐를 실제 애플리케이션으로 개발하고, Arduino·Vision·LLM 연동은 가상 응답으로 검증한 뒤 실제 장치 및 모델로 교체한다. JetPack 제공 TensorRT Python 바인딩을 사용하는 경우 가상환경에서 접근 가능한지 확인한다. 설치·실행 명령은 실제 구현 후 README 및 계획에 기록한다.

### 장애 진단

| 현상 | 확인 순서 |
| --- | --- |
| BLE 연결 실패 | 어댑터 → 광고/UUID → 연결 → Notify 구독 → 패킷 계약 |
| 카메라 검출 실패 | 장치 권한 → 영상 입력 → 모델 로딩 → 클래스·신뢰도 |
| GPU 추론 오류 | L4T → CUDA/TensorRT → ARM64 패키지 → 엔진 생성 환경 |
| LLM 응답 이상 | localhost 서버 → 모델·템플릿 → 함수 호출 형식 → 검증 결과 |
| 상태 불일치 | event_id/cmd_id/session_id → 실행 ACK → DB 정산 및 MQTT 발행 |
| 웹 갱신 실패 | HTTP 상태 → Pi 연결 → 발행 결과 → 브라우저 구독 |

운영 상태 확인에는 tegrastats를 활용할 수 있다. 실측 시 전력 모드·클럭·입력·워밍업 조건을 기록한다. TensorRT 엔진은 대상 장비 및 실행 스택에서 호환성을 확인하며 무조건 다른 환경의 파일을 재사용하지 않는다.

### Docker Compose 인프라 구성

Jetson의 애플리케이션 및 인프라는 Docker Compose로 구성하는 것을 기본 원칙으로 한다. JetPack, NVIDIA 드라이버, 커널, 호스트 BlueZ 등 하드웨어 의존 기반은 호스트에 유지한다. 실제 compose.yaml은 기능별 개발 계획을 거쳐 jetson/에서 관리하는 것을 권장한다.

| 구성 요소 | 배포 원칙 |
| --- | --- |
| Flask / Game Engine / Web | Python 애플리케이션 컨테이너에서 실행하며 내부 모듈·프로세스 분리는 계획에서 확정 |
| Vision / YOLO | JetPack/L4T와 호환되는 ARM64 GPU 컨테이너에서 실행하는 방향; 독립 서비스 여부 TBD |
| llama-server | 별도 추론 서비스 컨테이너를 기본 후보로 하며 모델 및 GPU 접근 검증 후 확정 |
| SQLite | 별도 DB 서버 컨테이너를 만들지 않고 애플리케이션에서 파일 DB 접근; 데이터 디렉터리를 독립된 호스트 로컬 경로에 보존하고 bind mount로 연결 |
| BLE | 호스트 BlueZ 및 D-Bus 접근을 최소 권한으로 검증; 컨테이너 연동 실패 시 호스트 어댑터 방식 등 예외를 협의 |
| USB 카메라 | 필요한 장치 파일만 매핑하고 실제 캡처·권한을 검증 |
| MQTT | Pi의 실제 LAN 주소로 연결; Jetson에 운영 브로커를 중복 배치하지 않음 |

NVIDIA Container Runtime 및 컨테이너 이미지의 L4T 호환성을 우선 검증한다. 일반 x86 GPU 이미지나 무조건적인 privileged 모드를 사용하지 않는다. 모델, DB, 설정 및 로그의 저장 위치를 분리한다. 설정은 별도 파일로 관리하고 필요한 데이터는 환경별 호스트 로컬 디렉터리에서 bind mount로 연결한다. 백업 방식을 정의한다. SQLite의 WAL/SHM 파일까지 동일한 로컬 데이터 디렉터리에서 관리한다. llama-server가 별도 컨테이너라면 localhost가 아닌 Compose 서비스 이름으로 내부 접속하며, 기획안의 127.0.0.1:8081은 동일 호스트/프로세스 네트워크에서의 논리적 접속 기준으로 해석한다. 실제 주소 변경은 LLM 인터페이스 명세와 함께 확정한다. 외부 공개는 Flask 5000을 기본으로 하고 LLM 포트는 필요한 경우에만 공개한다.

Compose는 호스트별로 독립 실행한다. Jetson과 Pi 사이의 통신은 LAN을 사용하고 단일 Compose 브리지 네트워크가 물리 장비를 넘나든다고 가정하지 않는다.

실제 구성 파일이 작성된 후 해당 디렉터리에서 확인할 명령 예시:

```bash
docker version
docker compose version
docker info
docker compose config --quiet
docker compose up -d
docker compose ps
docker compose logs --tail=100
```

컨테이너 재생성 후 DB와 모델 파일의 보존, GPU 추론, BLE 재연결 및 카메라 입력을 검증한다. 실제 호스트·이미지·런타임 버전과 배포 방법을 기록한다. 상세 공통 규칙은 [Docker 가이드](../guidelines/docker.md)를 따른다.

공식 자료: [Docker Compose](https://docs.docker.com/compose/), [NVIDIA Cloud-Native on Jetson](https://developer.nvidia.com/embedded/jetson-cloud-native/).

### 인증 및 보안

Flask는 게임 데이터 SSR을 수행하지 않고 정적 화면과 REST API를 제공한다. 보호 API는 세션 인증과 요청별 인가를 적용하고 상태 변경에는 CSRF를 검증한다. 비밀번호는 안전한 해시로 저장하며 세션 키·MQTT 자격 증명은 런타임 설정으로 관리한다. 게임 엔진만 게임 상태를 변경하며 SQLite 접근은 Jetson 내부 데이터 접근 계층에 제한한다. llama-server는 불필요하게 외부 공개하지 않는다. 로그인 및 세션·권한 모델, DB와 API 계약은 상세 명세에서 확정한다. BLE 보안은 Arduino의 실제 펌웨어 지원 여부를 검증한다. 평문 HTTP/MQTT는 팀 전용 신뢰망에 제한하며 통신 중 무결성을 보장하지 않는다. [보안 가이드](../guidelines/security.md)를 따른다.

## 7. 검증 및 완료 기준

- 음식 인식부터 실행 ACK까지 전체 루프와 예외 동작을 검증한다.
- 동일 이벤트 및 산책 세션의 중복 반영이 없는지 확인한다.
- MQTT 중단 중에도 게임과 인증된 HTTP 조회가 가능한지 확인한다.
- 인증 실패, 권한 부족, CSRF 실패, 비정상 입력 및 중복 요청을 검증하고 실제 BLE 보안 지원 여부를 기록한다.
- 동일 조건에서 FP32/FP16/INT8, LLM 튜닝 전후 및 전체 루프 20회 측정을 수행한다(기획안 기준).
- 실제 환경 버전·실행 절차·로그·측정 결과를 해당 개발 계획에 기록한다.

## 8. 미결정 사항

실제 JetPack/메모리, 패키지 패치 조합, LLM 모델 및 llama-server 버전, 큐 처리·ACK 유실 복구 정책, 내부 패키지, Docker Engine·Compose 버전, GPU·BLE·카메라 접근 방식, 서비스 분리와 포트 외부 공개 범위. 원본 기획안의 기능과 충돌하는 변경은 협의한다.

## 9. 관련 문서 및 공식 자료

- [Python](../guidelines/python.md), [SQLite](../guidelines/sqlite.md), [MQTT](../guidelines/mqtt.md), [Docker](../guidelines/docker.md), [Logging](../guidelines/logging.md), [보안](../guidelines/security.md)
- [HTTP API](../specifications/restful-api.md), [DB](../specifications/table-definition.md), [BLE](../specifications/ble-protocol.md), [MQTT 통신 규격](../specifications/mqtt-protocol.md), [LLM](../specifications/llm-interface.md), [게임 규칙](../specifications/game-rules.md)
- [NVIDIA JetPack 6.2.1](https://developer.nvidia.com/embedded/jetpack-sdk-621), [Ultralytics Jetson 가이드](https://docs.ultralytics.com/guides/nvidia-jetson), [TensorRT 내보내기](https://docs.ultralytics.com/integrations/tensorrt), [Flask 3.1](https://flask.palletsprojects.com/en/stable/installation/), [Bleak 1.1.1](https://pypi.org/project/bleak/1.1.1/), [Paho MQTT 2.1.0](https://pypi.org/project/paho-mqtt/2.1.0/), [llama-server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server)
- [개발 계획](../plans/requested/): 파일명 jetson-기능.md, 위 요구사항 ID를 참조한다.
