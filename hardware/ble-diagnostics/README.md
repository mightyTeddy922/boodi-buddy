# 부디버디 실물 연동 가이드

2026-12-13 · Jetson Orin Nano / Arduino Nano 33 BLE · 시뮬레이터에서 실물로 전환할 때 참고할 문서

> 이 폴더는 독립 실행용 하드웨어 진단 도구다. [게임용 BLE 명세](../../docs/specifications/ble-protocol.md)와 구분해서 사용한다. 실물 시연 중에는 [게임용 C++ 펌웨어](../../arduino/nano-game/README.md)를 사용한다. 진단 펌웨어를 다시 올리면 게임이 중단된다.

저장소 루트에서 `cd hardware/ble-diagnostics`로 이동한 후 [6절의 검사 명령](#6-재현-절차와-인수-체크리스트)을 실행한다. 진단 펌웨어가 이미 설치되어 있으면 USB 업로드를 생략한다.

## 1. 먼저 맞출 통신 경로

**Jetson과 Nano 사이의 센서값, 메뉴 입력, 장치 명령, 실행 결과, 산책 요약은 모두 BLE GATT로 주고받는다.** Nano가 BLE 주변장치(Peripheral), Jetson의 Python Bleak가 중앙장치(Central)다. 강의 Lab.4의 Part B·C·D를 적용한다.

```text
DHT11 · IMU · 버튼 → Nano ── event Notify ──→ Jetson 게임 엔진
TFT · RGB · 부저   ← Nano ←─ command Write ── Jetson
                     Nano ── EXEC_ACK ──────→ Jetson (event Notify)
GPS ── UART RX ───→ Nano ── walk Notify ───→ Jetson (산책 종료·재연결 후)
웹캠 ── USB 영상 ────────────────────────────→ Jetson
```

- **USB**는 Nano 펌웨어 업로드와 전원 공급에 쓴다. 센서 수신이나 액션 제어에 `pyserial`, `/dev/ttyACM*`, `Serial.read()`를 사용하지 않는다. BLE 연결 실패 시 연결 끊김을 표시하고 재검색한다. USB 또는 가상 데이터로 자동 전환하지 않는다.
- **UART**는 게임기 내부의 GPS → Nano 경로다. 진단 스케치는 `Serial1.begin(9600)`을 사용한다. 연결은 실물 보드의 RX 단자를 기준으로 한다. Uno는 GPS 전원만 공급한다.
- **웹캠**은 Jetson이 직접 읽는다. 웹 화면에는 Jetson이 확정한 상태를 Flask와 MQTT로 전달한다. Pi 브로커가 중단돼도 Nano와 Jetson의 BLE 제어는 유지한다.

### 실물 진단과 게임 연결

1. **펌웨어 언어** — 실물 게임기와 진단 도구는 Arduino C++ 및 ArduinoBLE를 사용한다. MicroPython 코어는 가상 검증용으로 유지한다.
2. **통신 규격** — 진단 스케치와 게임용 펌웨어는 광고명과 일부 UUID를 공유하지만 데이터 형식은 다르다. 게임 연동은 저장소의 `docs/specifications/ble-protocol.md` 초안을 기준으로 양쪽에서 같은 패킷을 구현한다. **진단 스케치를 그대로 연결해도 게임 명령은 동작하지 않는다.**

## 2. 회로와 실물 확인 결과

배선과 리비전별 RX 표기는 [Arduino 배선표](../../docs/components/arduino.md#3-하드웨어-및-배선)를 따른다. 아래 표는 진단 스케치로 확인한 결과를 기록한다. 아래 수치는 이전 실측 사례이며 게임 임계값으로 확정한 값이 아니다.

| 장치 | 배선·설정 | 확인한 동작과 구현 시 주의점 |
|---|---|---|
| DHT11 | DATA D2, GND, 3.3V 지원 모듈만 3V3 | 약 2.2초 간격으로 새 측정 10회 중 10회 성공. 24.8~24.9°C, 32%. DATA 풀업 유무와 전압 확인 |
| 내장 IMU | 내부 연결. 진단 기본값 `IMU_REV=2`, BMI270 계열 라이브러리 | 정지 시 약 1g, 움직일 때 최대 1.69g 사례. 보드 리비전 확인 후 드라이버 선택 |
| PS2 조이스틱 | VRx A0, VRy A1, 전원 3V3, GND, SW 미연결 | 10비트 ADC에서 중심 X≈500, Y≈537. 양축 끝값 약 0~1020. 각 축의 중심을 따로 보정 |
| 택트 스위치 | D5 ↔ 스위치 ↔ GND | 내부 풀업, 누르면 LOW. 30ms 디바운스 후 눌림 전환당 한 번 확정. 조이스틱 SW와 구분 |
| ST7735 TFT | SPI SCK D13, MOSI D11, RST D8, DC D9, CS D10 | 128×160 삼색 화면 확인. SCL/SDA 표기라도 여기선 SPI 사용. BLK 구동 조건 별도 확인. 캐릭터 애니메이션은 미검증 |
| RGB LED | R D6, G D7, B A3, 공통 양극 V는 3V3 | HIGH로 끄고 LOW로 한 색씩 점등 확인. 메카솔루션 모듈의 기판 내 채널별 220 Ω 저항 사용 |
| 수동형 피에조 | 제어 D3, 공통 GND | 1·2·3kHz 상승음 청취. 주파수와 지속시간을 지정하고 끝나면 출력 정지. 아래 핀 구분 확인 |
| GY-NEO6MV2 | TX → Nano UART RX, GPS RX 미연결, VCC → USB로 켠 Uno 5V, Uno·Nano·GPS 공통 GND | 9,600bps. 시야 내 위성 6개, 위치 계산 5개로 좌표 확정. 캠퍼스 방문 판정은 별도 검증 필요 |
| 웹캠 | Jetson USB, 실측 당시 `/dev/video0` | 3프레임 수신 확인. 음식 검출 및 모델 정확도는 별도 검증 |

### 확정 배선 — Uno로 GPS 전원 공급

**시연과 휴대용 구성 모두 Arduino Uno를 필수로 포함한다.** 납땜 없이 사용하는 구성으로, Nano의 VUSB 점퍼를 변경하지 않는다. Uno에는 별도 스케치나 Jetson 통신 코드가 필요 없다.

| 연결 | 역할 |
|---|---|
| USB 전원 → Uno USB 포트 → Uno 5V 핀 → GPS VCC | GPS에 전원 공급 |
| USB 전원 → Nano USB 포트 | 센서 처리와 BLE 통신을 담당하는 Nano에 전원 공급 |
| Uno GND ↔ GPS GND ↔ Nano GND | 세 장치의 기준 전위 공유 |
| GPS TX → Nano UART RX | 3.3V UART 신호로 위치 데이터 수신. GPS RX는 비워 둔다 |

전원을 끈 상태에서 배선한다. Uno 5V 레일과 Nano 3V3 레일은 분리한다. Nano GPIO에는 3.3V 신호만 연결하고, 모듈 정격과 합산 전류를 확인한다. 산책 중에는 보조배터리로 두 보드의 USB 전원을 모두 유지한다. BLE 연결이 살아 있어도 Uno의 전원이 끊기면 GPS 데이터가 멈추므로 두 상태를 따로 확인한다.

**부저** — 기획안은 2핀 예시다. 실제 3핀 모듈은 제품 핀맵을 확인한 뒤 S → D3, VCC → 모듈 정격 전원, − → 공통 GND로 연결한다. 가운데 핀이 항상 VCC라고 가정하지 않는다. 2핀 부품은 D3 직접 구동이 가능한 정격일 때만 사용한다. 상승음 테스트는 제어 방식만 검증한다.

## 3. 가상 입력을 실물로 바꾸는 방법

게임 엔진은 입력 출처에 관계없이 같은 이벤트를 처리한다. Jetson에서 가상 장치와 실물 BLE 중 하나만 선택한다. 실물 모드에서는 BLE 콜백이 수신 시각과 원본 바이트를 큐에 넣고, 별도 처리 루프가 검증과 게임 판단을 맡는다. 콜백에서 LLM이나 DB 작업을 기다리지 않는다.

| 가상 제어판 | 실물 동작 | 게임에 전달할 정보 |
|---|---|---|
| 온습도 전송 | D2 새 측정이 체크섬·범위 검사 통과 | `ENV` 1건. 실패한 읽기는 제외하고 마지막 유효값의 시각을 별도 유지 |
| 흔들기 | Nano가 가속도 변화와 재감지 간격을 판단 | `SHAKE` 1건. 원시 XYZ는 진단 전용 |
| 메뉴 선택 | 조이스틱으로 TFT 메뉴 이동 후 D5로 확정 | [게임용 메뉴 코드](../../docs/specifications/ble-protocol.md#42-이벤트-코드와-payload) 사용 |
| LED·소리·화면 명령 | Nano가 `ACTION` 또는 `STATE`를 실행 | 같은 `cmd_id`로 `EXEC_ACK` 반환. 성공·실패·응답 없음 구분 |
| 산책 종료·재전송 | GPS 기반 기록을 Nano에 보관 후 재연결 | `walk` 요약 전송. 재전송 시 같은 `session_id`와 내용 유지 |
| 가상 음식 인식 | Jetson 카메라 → YOLO 결과 | 기획안의 최근 5프레임 중 같은 음식 3회 이상 조건 확인 후 판단 |

### 센서와 화면이 동시에 동작할 때

- **DHT11** — Nano 33 BLE의 D2에서 20ms 시작 신호 뒤 6ms 동안 신호를 수집한다. [nRF52840 SPIM3의 EasyDMA](https://docs.nordicsemi.com/r/bundle/ps_nrf52840/page/spim.html) 수신 기능을 사용해 BLE 인터럽트를 허용한다. D2만 입력으로 사용하고 클록과 데이터 출력은 연결하지 않는다. `dht11.h`와 `dht11_frame.h`를 함께 사용하고 SPIM3를 다른 장치에 할당하지 않는다. 응답·펄스 폭·체크섬·범위 검사에 실패한 값은 사용하지 않는다. 0.5초 간격의 진단 알림 여러 개가 한 측정값을 반복할 수 있다.
- **입력** — 조이스틱은 중앙 무반응 구간을 두고 중앙 복귀 후 다음 방향을 받는다. D5는 짧게 눌러도 Nano가 직접 감지한다. 정지·기울이기·일반 보행·의도적 흔들기를 비교해 임계값과 재감지 시간을 정한다.
- **출력** — 긴 지연으로 BLE 처리, 버튼 감지, GPS 수신을 막지 않는다. 화면 프레임과 소리 종료 시각을 따로 관리한다. 48×48 RGB565 프레임 96개는 432KiB이므로 한 번에 SRAM에 올리지 않는다. Nano에 저장한 프레임을 동작 ID로 선택한다.

## 4. BLE 연동 시 가장 먼저 할 테스트

광고명 `BOODI-12`. 아래 UUID 앞 8자리에 공통 접미사 `-92bc-45d8-a923-045ddf66a91a`를 붙인다. 장치 이름만으로 신뢰 여부를 판단하지 않는다.

| 앞 8자리 | 역할 | 방향 |
|---|---|---|
| `f3d23000` | 프로젝트 서비스 | 연결 후 서비스 탐색 |
| `f3d23001` | event | Nano → Jetson Notify. 센서·메뉴·실행 ACK |
| `f3d23002` | command | Jetson → Nano Write with response |
| `f3d23003` | walk | Nano → Jetson Notify. 산책 요약 전용 |

**진단판과 게임판의 차이** — 이 폴더의 진단판은 20바이트 `0xD3` 상태, `0xD4` GPS 조각, 4바이트 명령과 `DONE`을 사용한다. `walk`가 없고 명령 길이도 4바이트로 제한된다. 게임판은 [BLE 명세](../../docs/specifications/ble-protocol.md)의 최대 특성 값 20바이트와 각 명령 길이(`ACTION` 8, `STATE` 10, `WALK_ACK` 13바이트)를 적용한다. 게임용 `event`는 16비트 순번과 `EXEC_ACK`를 사용한다.

**첫 통합 시험** — 아래는 BLE 명세 §7의 개발용 예시다. 모든 정수는 리틀엔디언이고 한 패킷은 최대 20바이트다. 실제 센서 기록과 구분한다.

| 순서 | 패킷 예시(16진수) | 기대 동작 |
|---|---|---|
| 1 | `01 00 01 F0 00 58 02` | Jetson이 ENV 순번 1을 24.0°C, 60.0%로 복원 |
| 2 | `11 00 00 00 01 03 01 01` | 별도 테스트 명령 17로 먹기 애니메이션·초록 LED·효과음 실행 |
| 3 | `02 00 04 11 00 00 00 00` | 순번 2, 명령 17에 대한 실행 성공 ACK 확인 |

1. Jetson이 검색 → 연결 → 서비스 확인 → event·walk 구독 → 상태 동기화 순으로 시작한다. 재연결 때도 구독을 복원한다.
2. 한 번에 명령 하나를 처리한다. Write 응답은 전달 확인이다. Nano는 실제 출력 처리 후 실행 결과를 통지한다. 물리적으로 소리가 났는지까지 ACK가 보증하지 않으므로 최초에는 직접 확인한다.
3. 동일 ID·동일 명령을 다시 받으면 출력을 반복하지 않고 기존 결과를 반환한다. 같은 ID에 다른 내용은 거절한다. ACK 유실은 결과 미확인으로 기록한다. 먹기 성공 ACK 전에 포만감을 증가시키지 않는다.
4. 인증, 페어링·본딩, 명령 허용 범위와 재시도 정책은 실물에서 검증한다. 표시용 MQTT가 끊겨도 장치 제어 경로는 BLE로 유지한다.

## 5. GPS 산책과 재연결

| 관측 결과 | 판정과 다음 동작 |
|---|---|
| UART 바이트 없음 | GPS VCC 실측, 공통 GND, GPS TX → Nano RX 및 9600 bps 확인 |
| 바이트는 있으나 유효한 GGA/RMC 없음 | NMEA 체크섬·문장 종류·수신 누락 확인 |
| 유효한 문장, 좌표 미확정 | 통신은 정상. 안테나와 하늘 시야 확인. 유효 시간 누적 중단 |
| 좌표 확정 | 최신 좌표와 캠퍼스 경계를 대조. 위치가 오래되거나 무효인 구간 제외 |

- 산책 시작·종료는 Nano에서 처리한다. BLE가 끊겨도 전원이 유지되는 동안 유효 초와 중복 제거한 지점 ID를 기록한다. 재부팅 이후 보존은 별도 시험이 필요하다.
- 교내 유효 초를 모두 합친 후 60으로 나눈 정수 몫을 사용한다. 경계, 지점별 좌표·반경, 위치 만료 기준은 현장에서 확정한다. 마지막 좌표로 통신 공백을 채우지 않는다.
- 종료 후 요약을 고정하고 `session_id`, 분할 번호·개수, 유효 분, 지점 목록을 전송한다. Jetson은 전체 분할을 검증하고 산책·지점·체력 변경을 한 트랜잭션으로 저장한다. 저장 성공 후에만 `WALK_ACK`를 보낸다. Nano는 일치하는 세션만 삭제하고 `EXEC_ACK`를 보낸다.
- 같은 산책을 재전송하면 기존 결과를 확인하고 한 번만 정산한다. 예를 들어 체력 85에서 25분, 동상 포함 2곳이면 계산값 45, 회복 상한 40, 실제 증가량 15, 최종 체력 100이다. 두 번째 수신 후에도 100이고 정산 행은 1개여야 한다.
- GPS 상세 진단은 요청 시에만 좌표를 표시한다. 게임용 BLE에는 요약만 보내고 공유 로그나 화면 캡처에 상세 위치를 남기지 않는다.

## 6. 재현 절차와 인수 체크리스트

이 폴더에서 실행한다. Jetson 실습 환경은 Python 3.10, Bleak 3.1.0, BlueZ, 웹캠 확인용 v4l2-ctl이다. Nano 빌드에는 Arduino CLI, `arduino:mbed_nano` 4.6.0, ArduinoBLE 2.1.0, Arduino_BMI270_BMM150 1.2.4를 사용했다.

```bash
python3 -B -m unittest -q       # 모의 데이터 및 파서 검사
./check_all.sh --dht           # BLE로 새 측정 10회 확인
./check_all.sh --gps           # BLE로 약 30초간 위성·위치 상태 확인
./check_all.sh --buzzer        # 수동형 상승음 확인
./check_all.sh                 # 화면·출력·입력·센서·카메라 종합 확인
```

**기존 게임 펌웨어를 보존해야 하면 업로드하지 않는다.** 진단 스케치를 설치할 때만 Nano를 USB로 연결해 `./check_all.sh --upload --dht`를 실행한다. 승인하면 보드의 현재 스케치가 교체된다. 이후 검사는 BLE를 사용한다. GPS에 전원만 공급하는 Uno에는 업로드하지 않는다.

참고 코드 위치 — `sensor_check/sensor_check.ino`는 Nano 입력과 BLE, `sensor_check/outputs.h`는 화면·LED·부저, `all_devices.py`는 Bleak 연결과 검사, `gps_detail.py`는 GPS 문장 해석을 담당한다. 위 명령은 진단판 전용이다. 게임판 검증에는 4절 패킷과 게임용 수신기를 쓴다.

### 실물 통합 완료 기준

- [ ] Nano에 별도 전원을 공급하고 Jetson과의 USB 데이터 케이블을 분리해도 BLE Notify, Write, 실행 ACK가 동작한다. Uno의 USB 전원과 공통 GND를 유지하고 GPS의 유효 GGA/RMC 수신도 함께 확인한다.
- [ ] BLE를 끄면 끊김이 표시되고 시리얼·가상값으로 전환되지 않는다. 재연결하면 새 센서값이 표시된다.
- [ ] TFT 애니메이션과 부저가 동작하는 동안 DHT11 새 측정 10회, GPS 문장 수신, D5 눌림·해제 10회를 함께 검사한다. 오류와 누락 건수를 기록한다.
- [ ] 시뮬레이터와 실물에 같은 명령을 주고 같은 이벤트 형식과 ACK 처리를 확인한다. 잘못된 길이, ACK 유실, 중복 명령도 검사한다.
- [ ] 산책 중 BLE 단절 → 복귀 → 정산 → 같은 세션 재전송 시 체력 중복 증가가 없다. DB 저장 실패 시 기록이 남는다.
- [ ] 음식 인식부터 Jetson 판단, Nano 출력, 실행 ACK, 웹 보고까지 같은 이벤트와 명령 ID로 추적한다.

## 기준 자료

- [부디버디 기획안](https://docs.google.com/document/d/1LgxLuELb6-m2--KaG2Ff109cvG4zNO1_B6uL0DquWz8/edit) §2~3, §6.1~6.2, §8~9
- [BLE 통신 Lab.4](https://docs.google.com/presentation/d/188-eCprOfZDk2eJ5RCqZIk7KmXpwMHMQpVHfUXJz6CQ/edit) Part B·C·D 및 USB와 BLE의 역할 구분
- 저장소 문서 `docs/components/arduino.md`, `docs/components/simulator.md`, `docs/specifications/ble-protocol.md`, `docs/specifications/game-rules.md`, `docs/guidelines/security.md`
- Arduino 공식 자료 [Nano 33 BLE Rev2 데이터시트](https://docs.arduino.cc/resources/datasheets/ABX00071-datasheet.pdf) 및 [핀 배치도](https://docs.arduino.cc/resources/pinouts/ABX00071-full-pinout.pdf)
