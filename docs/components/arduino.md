# Arduino

> 강의 Lab.4 방식으로 실물 시연에 Arduino C++과 ArduinoBLE를 사용한다. [Nano 게임 빌드](../../arduino/nano-game/)는 Jetson의 기존 BLE demo 계약과 TFT 리소스를 공유한다. 기존 MicroPython 구현은 비교·가상 검증용으로 유지한다. 아래 MicroPython 전용 설치 조건은 C++ 빌드에 적용하지 않는다.

## 1. 개요

Arduino Nano 33 BLE는 사용자가 들고 다니는 게임기이다. MCU 위에서 펌웨어를 실행하며 Jetson처럼 Ubuntu나 일반 CPython을 실행하지 않는다. 센서와 입력 장치의 데이터를 수집하고 BLE를 통해 전달하며, Jetson이 판단한 동작을 TFT·LED·부저에 출력한다. GPS 산책은 BLE 범위를 벗어나도 기록할 수 있어야 한다.

소스 위치: [arduino/](../../arduino/). 전체 구성: [ARCHITECTURE.md](../../ARCHITECTURE.md).

실물 Nano는 D5로 산책 시작을 확정한 때부터 종료를 누를 때까지만 GPS 수신 상태, 교내외 판정과 산책 시간을 표시한다. 메뉴를 이동할 때와 정산 대기 중에는 캐릭터를 중앙에 표시한다. 마지막 RMC가 유효 시간 간격을 넘겼거나 위치가 미확정이면 교내외 판정을 보류한다. 산책 시간에는 [GPS 산책 규칙](../specifications/game-rules.md#5-gps-산책)의 유효 누적 시간만 분과 초로 표시한다. GPS 좌표는 보드 밖으로 전송하지 않는다.

Nano 게임기는 BLE를 초기화하기 전에 [nRF52840 난수 발생기](https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/rng.html)에서 첫 산책 ID를 한 번 준비한다. 시도 횟수를 제한하고 산책을 시작할 때마다 다음 ID를 메모리에서 계산한다. 0은 사용하지 않는다. 초기화에 실패하면 산책 메뉴에 오류를 표시하고 다른 입력과 센서 처리는 계속한다.

교외에서의 모의 산책 검사는 검증 전용 빌드에서 합성 GPS 문장을 입력한다. LCD에 모의 상태를 표시하고 일반 게임과 다른 BLE 서비스를 사용한다. Jetson은 임시 DB에만 정산하고 운영 MQTT로 발행하지 않는다. 일반 게임 빌드는 실제 GPS UART만 사용한다.

## 2. 기술 스택 및 버전

| 기술 | 초기 기준 | 설명 |
| --- | --- | --- |
| Arduino Nano 33 BLE | 메인 보드 | 대상 제품명은 Nano 33 BLE다. 실물 SKU·리비전과 펌웨어 호환성은 업로드 전에 확인한다. |
| Arduino Uno | GPS 전원 공급 | USB 전원을 받아 GPS 캐리어의 VCC에 5V를 공급한다. 프로젝트 펌웨어는 Nano에 배포한다. |
| MCU | nRF52840, Cortex-M4F | 하드웨어 플랫폼 |
| GPIO 로직 | 3.3 V | 5 V 신호 직결 금지 |
| Flash / SRAM | 1 MiB / 256 KiB (칩 기준) | 런타임 사용량 제외 실제 가용량 측정 필요 |
| MicroPython | 보드용 공식/제조사 지원 안정 펌웨어; 정확한 버전 TBD | 보드 리비전 확인 및 BLE peripheral 지원 검증 후 고정 |
| MicroPython API | machine, time 및 보드별 BLE·IMU API | CPython 라이브러리를 그대로 설치할 수 없음 |
| BLE | GATT peripheral, BLE 5 계열 하드웨어 | 실제 펌웨어의 Notify/Write 및 MTU 확인 |
| GPS | GY-NEO6MV2(NEO-6M), UART 9600 bps | 위치 수신 및 산책 기록 |
| TFT | 1.8인치 ST7735, SPI (기획안) | 화면 및 애니메이션 |
| 온습도 | DHT11 | 외부 센서 |
| 개발 도구 | Arduino Lab for MicroPython 또는 지원 도구; 버전 TBD | 실제 펌웨어에 맞는 업로드·REPL 방법 |

MicroPython 전체 릴리스 번호를 그대로 Nano 33 BLE의 지원 버전으로 가정하지 않는다. 공식 Arduino 문서는 MicroPython 지원을 안내하지만 원본 보드, Sense, Rev2의 펌웨어와 내장 IMU 드라이버는 다를 수 있다. 예를 들어 MicroPython 다운로드 페이지의 ARDUINO_NANO_33_BLE_SENSE 대상은 실제 비-Sense 보드에 설치 가능한지 확인하기 전까지 사용하지 않는다. 부트로더 변경 요구사항과 복구 방법도 사전 확인한다. 기획안의 ArduinoBLE(C++ 라이브러리)는 MicroPython에서 그대로 사용할 수 없다. 대체 API가 요구사항을 만족하지 못하면 언어를 임의 변경하지 않고 협의한다.

## 3. 하드웨어 및 배선

기획안의 GPIO 표와 통합·상세 배선도(그림 5~7)를 기준으로 한다. 표의 핀은 별도 보드를 명시한 경우를 제외하면 Nano 33 BLE의 핀이다. [부디버디 기획안 6장](https://docs.google.com/document/d/1LgxLuELb6-m2--KaG2Ff109cvG4zNO1_B6uL0DquWz8/edit?tab=t.0)

| 부품 | 배선 | 확인 사항 |
| --- | --- | --- |
| ST7735 TFT | SCL(SPI SCK) → D13, SDA(SPI MOSI) → D11, RST → D8, DC → D9, CS → D10 | TFT 모듈의 SCL·SDA 표기는 이 배선에서 SPI 신호를 뜻함 |
| TFT 전원 | VDD → 3V3(모듈 지원 시), GND → 공통 GND | BLK 백라이트의 구동 방식과 소비 전류 확인 |
| DHT11 | DATA → D2, VCC → 3V3(모듈 지원 시), GND → 공통 GND | DATA–VCC 풀업 확인. 기판에 풀업이 없으면 DATA와 3V3 사이에 추가 |
| 수동 피에조 부저 | + → D3, − → 공통 GND | 극성과 구동 전류를 확인해 GPIO 직접 구동 가능 여부 판단 |
| PS2 조이스틱 | VRx → A0, VRy → A1, +5V 표기 핀 → 3V3, GND → 공통 GND, SW 미연결 | 방향 입력 |
| 택트 스위치 | 누를 때 연결되는 두 접점 → D5와 GND | D5 내부 풀업 사용. 메뉴 확정 입력의 디바운싱 시간은 실측 |
| GPS (GY-NEO6MV2) | VCC → Uno 5V, GND → 공통 GND, GPS TX → Nano UART RX, GPS RX 미연결 | 9600 bps 수신 전용. GPS TX가 3.3 V 로직인지 연결 전에 확인 |
| 메카솔루션 RGB LED 모듈 | R → D6, G → D7, B → A3, V → 3V3(공통 양극 확인 후) | 기판 내 채널별 220 Ω 저항 사용. LOW로 한 채널씩 점등 |
| 내장 IMU | 내부 연결 | 가속도 및 흔들림 |

시연과 교내 산책에서 Nano와 Uno는 각각 USB로 전원을 공급받는다. Uno의 5V 핀은 GPS 전원에 사용한다. Uno·Nano·GPS의 GND를 공통으로 연결하고 Uno 5V와 Nano 3V3 전원 레일을 분리한다. Nano가 GPS 데이터를 수신하고 Jetson과 BLE로 통신한다. GPS 캐리어의 5V 전원 지원 여부와 TX 신호 레벨은 실물에서 확인한다.

GPS TX의 연결 기준은 Nano 보드의 **RX** 표기다. 기획안 그림의 D0/RX와 Rev2 공식 핀아웃의 D1/RX는 숫자 표기가 다르다. 실물 리비전과 보드 표기를 확인한 뒤 펌웨어의 UART 수신 핀을 확정한다. [Nano 33 BLE 핀아웃](https://docs.arduino.cc/resources/pinouts/ABX00030-full-pinout.pdf) · [Rev2 핀아웃](https://docs.arduino.cc/resources/pinouts/ABX00071-full-pinout.pdf)

GPS 수신 코드는 NEO-6 기본 UART 형식인 9600 bps, 8N1에서 NMEA RMC 문장을 처리한다. 체크섬과 좌표 형식을 검증한 뒤 유효한 위치와 위치 미확정을 구분한다. 교내 경계, 방문 반경 및 샘플 간 유효 시간 판정은 [게임 규칙](../specifications/game-rules.md#5-gps-산책)을 따른다. [NEO-6 데이터시트](https://content.u-blox.com/sites/default/files/products/documents/NEO-6_DataSheet_%28GPS.G6-HW-09005%29.pdf#page=22)

Nano GPIO는 3.3 V 신호 레벨을 사용한다. 공식 핀아웃의 25 mA 외부 전류 한도는 VDD에서 공급하는 전류와 GPIO 전류의 합계에 적용한다. 전원 연결 전에 전체 부하와 핀별 한도를 확인하고, 필요하면 부품에는 정격에 맞는 별도 정전압 전원을 사용하며 GND를 공통으로 연결한다. [Nano 33 BLE 핀아웃](https://docs.arduino.cc/resources/pinouts/ABX00030-full-pinout.pdf) · [Rev2 핀아웃](https://docs.arduino.cc/resources/pinouts/ABX00071-full-pinout.pdf)

## 4. 기능 요구사항

| ID | 기능 | 요구사항 |
| --- | --- | --- |
| ARDUINO-001 | 초기화 | 센서, 화면, 입력·출력 장치 및 BLE 서비스를 초기화한다. |
| ARDUINO-002 | 온습도 | DHT11 센서값을 읽고 Notify를 통해 서버에 전달한다. |
| ARDUINO-003 | 흔들림 | 내장 가속도 센서로 흔들림 이벤트를 감지한다. 임계값·재감지 간격은 실측 후 확정한다. |
| ARDUINO-004 | 메뉴 | 조이스틱 이동 및 택트 확정으로 깨어 있을 때 밥 주기·산책·상태 보기·재우기를 선택하고 수면 중에는 깨우기만 선택한다. |
| ARDUINO-005 | 표시 | TFT 기본 화면에는 캐릭터를 표시한다. 상태 보기를 확정하면 포만감·행복도·체력 막대를 표시한다. 기본 화면으로 돌아가는 항목도 조이스틱 이동과 택트 확정으로 조작한다. |
| ARDUINO-006 | 출력 | 서버 명령에 따라 LED, 부저 및 애니메이션을 실행하고 실제 실행 결과를 응답한다. |
| ARDUINO-007 | BLE | 광고, GATT Notify 및 Write를 제공하고 cmd_id 중복 실행을 방지한다. |
| ARDUINO-008 | GPS 산책 | BLE 연결 없이도 캠퍼스 유효 시간 및 지정 지점 방문을 기록한다. |
| ARDUINO-009 | 산책 동기화 | 복귀 후 동일 세션 ID로 분할 전송하고 정산 ACK 수신 후 기록을 비운다. |

## 5. 화면 및 상태 동작

TFT 기본 화면 왼쪽 위의 **캐릭터 선택**은 조이스틱으로 이동해 택트 스위치로 연다. 목록에서 상상부기·한성냥이·상찌를 고르고 확정한다. **돌아가기**로 목록을 닫는다. 선택 저장 및 화면 확정은 [BLE 메뉴 규격](../specifications/ble-protocol.md#42-이벤트-코드와-payload)을 따른다.

기획안에서는 상상부기·한성냥이·상찌 3종과 대기·신남·배고픔·먹기·잠자기·거절·놀기·걷기의 8개 동작을 정의한다. 동작당 48×48 px, 4프레임이다. 수면, 산책, 배고픔(포만감 30 미만), 대기 순으로 기본 화면을 선택하고 일회성 동작 후 기본 상태로 복귀한다. 세부 상태 정책은 게임 규칙을 따른다.

RGB565 원본 프레임 96개의 용량은 442,368 byte(432 KiB)이다. 전체 프레임을 SRAM에 올릴 수 없고, MicroPython 런타임·BLE와 함께 플래시에 저장 가능한지도 검증해야 한다. 프레임 단위 출력 등 메모리 절약 방법은 측정 후 선택한다. 기획안의 이미지 파일이 확보되어 있다는 의미는 아니다.

## 6. BLE 및 오프라인 동작

Arduino는 peripheral, Jetson은 central이다. 기획안의 광고명은 BOODI-12이며 event(Notify), command(Write), walk(Notify) 특성으로 나뉜다. UUID 및 바이너리 구조는 BLE 명세에서 관리한다. 기획안의 기본 ATT MTU에 맞춘 20바이트 이하 값 설계를 실물에서 확인한다.

과제 시연에서는 사용자 승인에 따라 페어링·본딩 없이 연결하는 `demo` 모드를 사용한다. 보호 모드에서는 실제 보드와 MicroPython 펌웨어에서 페어링·본딩·암호화·신뢰 장치 확인과 미등록 장치 거절을 검증한다. 두 모드 모두 명령 길이·타입·범위·식별자를 검증한다. [BLE 명세](../specifications/ble-protocol.md#8-연결-보안-및-로그) · [보안 가이드](../guidelines/security.md)

Write 응답은 전송 확인이고 실행 ACK는 실제 출력 결과 확인이다. 동일 cmd_id의 재전송, seq 누락, 재부팅 후 중복 방지 범위는 BLE 명세에서 확정한다.

산책 중에는 GPS 기록을 유지하고 복귀 시 분할 송신한다. 연결 단절과 전원 종료는 서로 다른 장애이다. 전원 차단 후 기록 복원 여부 및 비휘발성 저장 정책은 TBD이며 검증 전 복원 가능하다고 가정하지 않는다.

## 7. 초기 개발 및 유지보수

1. 실물 보드의 정확한 제품명·리비전·IMU 칩을 확인한다.
2. 공식 보드 자료와 호환 펌웨어·부트로더·복구 절차를 확인한다.
3. 펌웨어 설치 후 REPL에서 버전·가용 메모리 및 모듈 제공 여부를 확인한다.
4. 부품을 개별 검증하고 BLE Notify/Write 및 실제 실행 ACK를 확인한다.
5. 가상 Jetson과 연동한 뒤 실제 Jetson과 전체 루프 및 산책을 검증한다.

MicroPython REPL 확인 예시(모듈 지원 여부에 따라 다름):

```python
import sys
import os
import gc
print(sys.implementation)
print(os.uname())
print(gc.mem_free())
```

BLE/IMU 드라이버 이름과 버전, 펌웨어 파일·SHA, 플래시 방법, 가용 RAM 및 소비 전류는 검증 결과와 함께 기록한다.

| 문제 | 확인 |
| --- | --- |
| REPL 연결 안 됨 | USB 데이터 케이블, 포트 권한, 부트로더·펌웨어 |
| BLE 서비스가 안 보임 | 실제 펌웨어 BLE peripheral 지원, 광고명, UUID |
| LCD 깨짐 | SPI 핀, 초기화·색상 순서, 전원, 프레임 크기 |
| GPS 수신 실패 | UART 속도·배선, 야외 수신, fix 유효성 |
| 센서 오동작 | 전압·풀업·IMU 드라이버, 샘플 및 임계값 |
| 재부팅·메모리 부족 | 전원 안정성, 힙 여유, 이미지 및 버퍼 사용량 |
| 명령 중복 | cmd_id 기록 및 실행 ACK 처리 |

### Docker Compose 적용 범위

Arduino Nano 33 BLE는 MCU 기반 장치이므로 Docker Engine 및 Docker Compose를 실행하지 않는다. 실제 펌웨어는 보드에 직접 설치한다. Docker Compose는 호스트 측 시뮬레이터·개발 인프라에 적용한다. 펌웨어 업로드 도구를 컨테이너에서 실행하는 방안은 USB 및 부트로더 호환성을 확인한 후 필요 시 검토하며 필수 배포 방식으로 가정하지 않는다. 관련 문서: [Simulator](simulator.md), [Docker 가이드](../guidelines/docker.md).

## 8. 완료 기준 및 미결정 사항

각 부품의 독립 동작, BLE 양방향 전송·ACK, 메뉴·표시, 오프라인 산책·재연결 및 중복 정산 방지를 실제 장비와 함께 검증한다. 펌웨어 버전, 보드 리비전, 전원 및 메모리 예산, 장치별 테스트 결과를 개발 계획에 기록한다.

미정 항목은 실제 보드 리비전 및 펌웨어·드라이버, MicroPython 핀 식별자, LCD 메모리 전략, 샘플 주기, 흔들림 임계값, 디바운싱, GPS 좌표·반경, 기록 영속성, 재시도·중복 방지 세부 규칙이다.

## 9. 관련 문서 및 공식 자료

- [Python](../guidelines/python.md), [UI 디자인](../guidelines/ui-design.md), [Logging](../guidelines/logging.md), [보안](../guidelines/security.md), [BLE 프로토콜](../specifications/ble-protocol.md), [게임 규칙](../specifications/game-rules.md)
- [Arduino Nano 33 BLE](https://docs.arduino.cc/hardware/nano-33-ble), [Rev2](https://docs.arduino.cc/hardware/nano-33-ble-rev2/), [Arduino MicroPython](https://docs.arduino.cc/micropython/), [MicroPython 보드별 다운로드](https://micropython.org/download/), [MicroPython 문서](https://docs.micropython.org/)
- [개발 계획](../plans/requested/): 파일명 arduino-기능.md, 위 요구사항 ID를 참조한다.
