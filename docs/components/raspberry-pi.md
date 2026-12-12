# Raspberry Pi

> 상태: 초기 설계 및 권장 환경. 원본 기획안 6, 10~11페이지 기준. 실제 설치 상태는 미확인이다.

## 1. 개요

Raspberry Pi 4는 Mosquitto MQTT 브로커를 운영한다. 브로커는 발행자의 메시지를 구독자에게 전달하는 중계 서버이다. Jetson이 발행한 상태와 이벤트를 브라우저에서 실시간으로 받을 수 있도록 하며, Arduino의 BLE 제어나 게임 판단 및 SQLite 저장은 수행하지 않는다.

소스 및 설정 위치: [raspberry-pi/](../../raspberry-pi/).

## 2. 기술 스택 및 버전

| 기술 | 초기 기준 | 설명 |
| --- | --- | --- |
| Raspberry Pi | Raspberry Pi 4 | ARM64 Linux 장치; 실제 RAM·모델 확인 |
| Raspberry Pi OS | Lite 64-bit, Debian 13 Trixie 권장 | 화면이 필요 없는 브로커 운영 환경 |
| 대체 OS | 기존 Bookworm(Debian 12) 설치 시 유지 검토 | 불필요한 OS 재설치 방지; 보안 지원 확인 |
| Mosquitto | 2.0.x | 기획안 기준; Trixie 배포 패키지 2.0.21 계열 |
| MQTT | 3.1.1 | Jetson과 브라우저에 동일 프로토콜 사용 |
| WebSocket | RFC 6455 | 브라우저의 MQTT 연결 |
| systemd | OS 제공 버전 | 호스트 Docker 서비스 운영에 사용 |
| Docker Engine / Docker Compose | 필수 인프라 구성 방식; 정확한 버전 TBD | ARM64 Linux용 Engine 및 Compose CLI 플러그인 |

권장 OS 및 브로커 버전은 2026-12-12 기준 공식 배포 자료를 참고했다. 실제 패키지와 보안 업데이트 버전은 장비에서 확인하고 기록한다. 이미 작동하는 Bookworm 환경을 임의로 재설치하지 않는다.

## 3. 통신 및 책임

| 리스너 | 프로토콜 | 접속 주체 | 권한 |
| --- | --- | --- | --- |
| 1883/TCP | MQTT | Jetson | boodi/# 발행 |
| 9001/TCP | MQTT over WebSocket | Web | boodi/# 구독 |

브라우저는 HTTP가 아닌 WebSocket 위의 MQTT로 브로커에 연결한다. 브라우저용 읽기 전용 계정과 Jetson용 쓰기 계정을 분리한다. 게임 조작은 Flask HTTP를 사용한다. 브로커를 거쳐 Arduino를 제어하지 않는다.

## 4. 기능 요구사항

| ID | 기능 | 요구사항 |
| --- | --- | --- |
| PI-001 | 브로커 | Mosquitto 2.0 계열을 기동하고 MQTT TCP 리스너를 제공한다. |
| PI-002 | 웹 연결 | WebSocket 리스너에서 브라우저 MQTT 구독을 지원한다. |
| PI-003 | 인증 | 기본적으로 익명 접속을 금지하고 계정 인증을 사용한다. |
| PI-004 | 권한 | Jetson 발행용 계정과 웹 읽기 전용 계정의 ACL을 구분한다. |
| PI-005 | 전달 | 명세에 정의된 토픽, QoS 및 Retain 메시지를 전달한다. |
| PI-006 | 운영 및 복구 | 재시작과 장애 복구 시 연결 상태 및 메시지 전달을 확인할 수 있어야 한다. |

## 5. 초기 설정 및 유지보수

기획안의 네이티브 설치 예시는 /etc/mosquitto/conf.d/boodibuddy.conf, password_file 및 acl_file을 사용하는 방식이다. 실제 배포는 Docker Compose를 기본으로 하며 이 설정을 컨테이너의 설정 경로에 맞추어 적용한다. 설정 파일을 읽는 경로, 중복 listener, 파일 소유자와 읽기 권한을 먼저 확인한다. 실제 설정 파일은 구현 계획 및 가이드라인 확정 후 작성한다.

기획안의 계정 구분은 boodi_jetson(발행), boodi_web(구독)이며 실제 암호는 저장소에 넣지 않는다. 브라우저에 쓰기 권한을 주지 않는다. 평문 TCP/WS는 기밀성 및 전송 중 무결성을 보장하지 않으므로 신뢰된 팀 전용망에서만 사용하며 외부 공개하지 않는다. TLS/WSS는 초기 필수 범위에서 제외한다. Flask 세션과 MQTT 인증은 별개이며 브라우저 읽기 자격 증명은 공개 정적 파일에 하드코딩하지 않는다. 전달 방식은 MQTT/API 명세에서 확정한다. 팀 공용 상태·이벤트만 발행하고 개인별 비밀 메시지 또는 개인정보를 발행하지 않는다. [보안 가이드](../guidelines/security.md)를 따른다.

환경 확인 예시:

```bash
cat /etc/os-release
uname -m
dpkg-query -W mosquitto mosquitto-clients
apt-cache policy mosquitto
systemctl status mosquitto --no-pager
sudo ss -ltnp '( sport = :1883 or sport = :9001 )'
journalctl -u mosquitto -n 50 --no-pager
```

위 mosquitto 패키지·systemd 명령은 기존 네이티브 설치 확인용이다. Compose 배포 상태는 아래 Docker 명령으로 확인한다. 호스트의 기존 Mosquitto가 포트를 점유하면 중복 기동하지 않고 전환 계획을 수립한다.

### 장애 진단

| 현상 | 확인 순서 |
| --- | --- |
| 브로커 실행 실패 | 설정 문법, 포트 중복, 비밀번호·ACL 파일 권한, 서비스 로그 |
| Jetson 접속 실패 | Pi IP, 방화벽, 1883 리스너, 인증 |
| 브라우저 구독 실패 | 9001 WebSocket 리스너, 경로, 인증, ACL, 브라우저 콘솔 |
| 상태 갱신 누락 | 발행 여부, 토픽 오타, QoS/Retain, 재구독 |
| 오래된 상태 표시 | Retain 상태 갱신 및 서버 연결 상태 정책 확인 |

브로커 장애 중 Jetson의 실제 게임기 제어 및 HTTP 조회는 유지되어야 한다. 브로커가 복구되면 클라이언트 재연결 및 최신 상태 복구는 Jetson/Web 책임이다. Last Will과 Retain의 세부 정책은 MQTT 명세에서 확정한다.

### Docker Compose 인프라 구성

Raspberry Pi는 Mosquitto를 Docker Compose로 운영한다. raspberry-pi/에서 독립적인 compose.yaml과 브로커 설정을 관리하는 것을 권장한다. 공식 eclipse-mosquitto ARM64 이미지의 2.0.x 계열을 사용하고 실제 패치 태그 또는 digest는 검증 후 고정한다. OS의 apt 패키지 버전과 컨테이너 이미지 버전은 별도로 기록한다.

| 항목 | 구성 원칙 |
| --- | --- |
| 서비스 | Mosquitto 단일 브로커 컨테이너 |
| 이미지 | eclipse-mosquitto:2.0 계열; 실제 태그/digest 확정 필요 |
| 포트 | 1883/TCP, 9001/TCP; 팀 로컬망에서 접근 |
| 설정 | /mosquitto/config에 읽기 전용 설정 및 접근 제한된 인증·ACL 파일 연결 |
| 데이터 | 지속성 사용 시 환경별 호스트 로컬 데이터 디렉터리를 /mosquitto/data에 bind mount |
| 로그 | 컨테이너 로그 또는 승인된 /mosquitto/log 저장 방식 |
| 재시작 | 재부팅 후 서비스 복구 정책 설정 및 실제 검증 |
| 권한 | 익명 연결 금지, Jetson 발행용과 Web 읽기 전용 계정 분리 |

설정 파일, 실제 자격 증명 파일, 영속 데이터 디렉터리를 분리하고 필요한 파일만 읽기 전용 또는 읽기·쓰기 bind mount로 연결한다. 실제 자격 증명과 데이터는 Git에 포함하지 않는다. 설정과 로컬 경로 권한을 확인하고 불필요한 컨테이너 권한을 부여하지 않는다.

```bash
docker version
docker compose version
docker compose config --quiet
docker compose up -d
docker compose ps
docker compose logs --tail=100
```

Compose 파일 작성 이후 위 명령을 실행하고 두 리스너, 인증, ACL, 재시작 및 상태 복구를 검증한다. Pi와 Jetson은 별도 Docker 호스트이므로 LAN 주소로 접속한다. 공통 운영 규칙은 [Docker 가이드](../guidelines/docker.md)를 따른다.

공식 자료: [Mosquitto Docker 이미지](https://hub.docker.com/_/eclipse-mosquitto), [Docker Compose](https://docs.docker.com/compose/).

## 6. 완료 기준 및 미결정 사항

Jetson 계정으로 발행하고 웹 계정으로 구독할 수 있어야 한다. 웹 계정 발행 및 무인증 연결은 거절되어야 한다. 브로커 종료·복구, 최신 상태 조회, 실시간 이벤트 전달을 검증하고 OS·브로커 버전 및 실행 절차를 기록한다.

미정: 실제 OS 및 이미지 패치 버전·digest, Docker Engine·Compose 버전, IP 할당 방식, TLS 및 네트워크 제한, 지속성·Last Will·재연결 세부 설정.

## 7. 관련 문서 및 공식 자료

- [MQTT 가이드](../guidelines/mqtt.md), [Docker](../guidelines/docker.md), [Logging](../guidelines/logging.md), [보안](../guidelines/security.md), [MQTT 통신 규격](../specifications/mqtt-protocol.md), [Jetson](jetson.md), [Web](web.md)
- [Raspberry Pi OS 지원](https://www.raspberrypi.com/for-industry/software-support/), [Debian Trixie Mosquitto](https://packages.debian.org/trixie/mosquitto), [Mosquitto 설정 매뉴얼](https://mosquitto.org/man/mosquitto-conf-5.html)
- [개발 계획](../plans/requested/): 파일명 raspberry-pi-기능.md, 위 요구사항 ID를 참조한다.
