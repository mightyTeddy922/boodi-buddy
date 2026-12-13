# Arduino

> 상태: 초기 설계. 원본 기획안 2~8, 14~17페이지를 기준으로 한다. MicroPython은 이후 합의한 우선 개발 방향이며, 실제 하드웨어 검증을 완료하지 않았다.

## 1. 개요

Arduino Nano 33 BLE는 사용자가 들고 다니는 게임기이다. MCU 위에서 펌웨어를 실행하며 Jetson처럼 Ubuntu나 일반 CPython을 실행하지 않는다. 센서와 입력 장치의 데이터를 수집하고 BLE를 통해 전달하며, Jetson이 판단한 동작을 TFT·LED·부저에 출력한다. GPS 산책은 BLE 범위를 벗어나도 기록할 수 있어야 한다.

소스 위치: [arduino/](../../arduino/). 전체 구성: [ARCHITECTURE.md](../../ARCHITECTURE.md).

## 2. 기술 스택 및 버전

| 기술 | 초기 기준 | 설명 |
| --- | --- | --- |
| Arduino Nano 33 BLE | 원본 보드 또는 Rev2 실물 확인 필요 | 두 리비전의 IMU 및 펌웨어 호환성을 구분 |
| MCU | nRF52840, Cortex-M4F | 하드웨어 플랫폼 |
| GPIO 로직 | 3.3 V | 5 V 신호 직결 금지 |
| Flash / SRAM | 1 MiB / 256 KiB (칩 기준) | 런타임 사용량 제외 실제 가용량 측정 필요 |
| MicroPython | 보드용 공식/제조사 지원 안정 펌웨어; 정확한 버전 TBD | 보드 리비전 확인 및 BLE peripheral 지원 검증 후 고정 |
| MicroPython API | machine, time 및 보드별 BLE·IMU API | CPython 라이브러리를 그대로 설치할 수 없음 |
| BLE | GATT peripheral, BLE 5 계열 하드웨어 | 실제 펌웨어의 Notify/Write 및 MTU 확인 |
| GPS | NEO-6M, UART 9600 bps (기획안) | 위치 및 산책 기록 |
| TFT | 1.8인치 ST7735, SPI (기획안) | 화면 및 애니메이션 |
| 온습도 | DHT11 | 외부 센서 |
| 개발 도구 | Arduino Lab for MicroPython 또는 지원 도구; 버전 TBD | 실제 펌웨어에 맞는 업로드·REPL 방법 |

MicroPython 전체 릴리스 번호를 그대로 Nano 33 BLE의 지원 버전으로 가정하지 않는다. 공식 Arduino 문서는 MicroPython 지원을 안내하지만 원본 보드, Sense, Rev2의 펌웨어와 내장 IMU 드라이버는 다를 수 있다. 예를 들어 MicroPython 다운로드 페이지의 ARDUINO_NANO_33_BLE_SENSE 대상은 실제 비-Sense 보드에 설치 가능한지 확인하기 전까지 사용하지 않는다. 부트로더 변경 요구사항과 복구 방법도 사전 확인한다. 기획안의 ArduinoBLE(C++ 라이브러리)는 MicroPython에서 그대로 사용할 수 없다. 대체 API가 요구사항을 만족하지 못하면 언어를 임의 변경하지 않고 협의한다.

## 3. 하드웨어 및 배선

원본 기획안의 GPIO 배선이다. 핀의 MicroPython 표기 및 실제 모듈 전압·전류를 확인하고 전원을 연결한다.

| 부품 | 신호 / Nano 33 BLE 핀 | 역할 |
| --- | --- | --- |
| ST7735 TFT | SCK D13, MOSI D11, CS D10, DC D9, RESET D8 | 캐릭터·메뉴 |
| TFT 전원 | VCC 3V3 (기획안), BL은 모듈 사양, GND | 백라이트 전류 검증 |
| DHT11 | DATA D2, VCC 3V3 지원 시, GND | 온습도 |
| 피에조 부저 | D3, GND (기획안) | 효과음; 구동 전류 확인 |
| PS2 조이스틱 | VRx A0, VRy A1, 3V3, GND | 메뉴 이동; SW 미사용 |
| 택트 스위치 | D5, GND | 메뉴 확정, 내부 풀업 |
| NEO-6M GPS | TX→D0(RX), RX←D1(TX) | UART; 전원 및 신호 레벨 확인 |
| RGB LED | R D6, G D7, B A3, 각 330Ω | 기분 표현; 공통 극성 확인 |
| 내장 IMU | 내부 연결 | 가속도 및 흔들림 |

3.3 V 신호 레벨과 공통 GND를 유지한다. 기획안에 인용된 외부 전류 제한(25 mA)은 해당 보드 공식 핀아웃의 적용 조건을 실물 리비전에서 확인한다. 모든 모듈의 합산 소비 전류를 검토하고 필요 시 적합한 별도 정전압 공급을 사용한다. DHT11 풀업, GPS 캐리어 레벨, TFT 백라이트 전류 및 부저 구동 방식은 실제 모듈 데이터시트로 검증한다. 보조배터리 및 케이스에 부품을 고정할 때 단락과 전원 불안정을 방지한다.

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

TFT 기본 화면 왼쪽 위의 **캐릭터 선택**은 조이스틱으로 이동해 택트 스위치로 연다. 목록에서 상상부기·한성냥이·상찌를 고르고 확정한다. **돌아가기**로 선택을 취소한다. 실물의 선택 저장 요청 방식은 Jetson 연동 시 확정한다.

기획안에서는 상상부기·한성냥이·상찌 3종과 대기·신남·배고픔·먹기·잠자기·거절·놀기·걷기의 8개 동작을 정의한다. 동작당 48×48 px, 4프레임이다. 수면, 산책, 배고픔(포만감 40 미만), 대기 순으로 기본 화면을 선택하고 일회성 동작 후 기본 상태로 복귀한다. 세부 상태 정책은 게임 규칙을 따른다.

RGB565 원본 프레임 96개의 용량은 442,368 byte(432 KiB)이다. 전체 프레임을 SRAM에 올릴 수 없고, MicroPython 런타임·BLE와 함께 플래시에 저장 가능한지도 검증해야 한다. 프레임 단위 출력 등 메모리 절약 방법은 측정 후 선택한다. 기획안의 이미지 파일이 확보되어 있다는 의미는 아니다.

## 6. BLE 및 오프라인 동작

Arduino는 peripheral, Jetson은 central이다. 기획안의 광고명은 BOODI-12이며 event(Notify), command(Write), walk(Notify) 특성으로 나뉜다. UUID 및 바이너리 구조는 BLE 명세에서 관리한다. 기획안의 기본 ATT MTU에 맞춘 20바이트 이하 값 설계를 실물에서 확인한다.

보안 페어링·본딩·암호화 및 신뢰 장치 확인 가능 여부를 실제 보드와 MicroPython 펌웨어에서 검증한다. 광고명·MAC 주소·UUID만으로 인증되었다고 간주하지 않는다. 미등록 장치 명령 거절과 명령 길이·타입·범위·식별자 검증을 적용할 방식은 BLE 명세에서 확정한다. 지원하지 않는 경우 임의 우회하지 않고 사용자에게 보고하고 제한된 시연 조건 또는 대체 방식을 협의한다. [보안 가이드](../guidelines/security.md)를 따른다.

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

미정: 정확한 리비전/펌웨어/드라이버, 핀 매핑, LCD 메모리 전략, 샘플 주기, 흔들림 임계값, 디바운싱, GPS 좌표·반경, 기록 영속성, 재시도·중복 방지 세부 규칙.

## 9. 관련 문서 및 공식 자료

- [Python](../guidelines/python.md), [UI 디자인](../guidelines/ui-design.md), [Logging](../guidelines/logging.md), [보안](../guidelines/security.md), [BLE 프로토콜](../specifications/ble-protocol.md), [게임 규칙](../specifications/game-rules.md)
- [Arduino Nano 33 BLE](https://docs.arduino.cc/hardware/nano-33-ble), [Rev2](https://docs.arduino.cc/hardware/nano-33-ble-rev2/), [Arduino MicroPython](https://docs.arduino.cc/micropython/), [MicroPython 보드별 다운로드](https://micropython.org/download/), [MicroPython 문서](https://docs.micropython.org/)
- [개발 계획](../plans/requested/): 파일명 arduino-기능.md, 위 요구사항 ID를 참조한다.
