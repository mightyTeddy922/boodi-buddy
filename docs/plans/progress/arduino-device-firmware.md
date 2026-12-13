# Arduino 게임기 펌웨어

- 컴포넌트는 Arduino다. ARDUINO-001~009의 실물 펌웨어와 Jetson 연동을 개발한다.
- [Arduino](../../components/arduino.md), [BLE](../../specifications/ble-protocol.md), [게임 규칙](../../specifications/game-rules.md), [TFT](../../guidelines/ui-design.md), [Python](../../guidelines/python.md), [보안](../../guidelines/security.md), [Logging](../../guidelines/logging.md)을 따른다. [시뮬레이터 사용법](../../specifications/simulator-usage.md)과 [실제 게임 엔진 연동 계획](../requested/simulator-game-engine-integration.md)을 참조한다.
- [x] 시뮬레이터에서 사용하는 패킷과 호환되는 명령·이벤트·산책 처리 구현
- [ ] 안전한 BLE 전송, 보드·주변 장치 연동, TFT 및 게임기 입력·출력 구현
- [ ] 실제 보드와 Jetson에서 정상·오류·재연결 흐름 검증 및 배포 절차 문서화

완료 기준은 보드와 주변 장치, 선택한 BLE 모드의 연결 및 실행 ACK, 오프라인 산책과 중복 정산 방지를 실물에서 검증하고 실행 절차를 기록하는 것이다. 보호 모드의 실물 배포에는 BLE 인증과 미등록 장치 거절도 검증한다.

## 진행 및 검증 결과

- [x] `arduino/device.py`, `arduino/protocol.py`에 ENV·SHAKE·MENU·EXEC_ACK, ACTION·STATE의 출력 완료 처리, 명령 중복 방지, 산책 요약·WALK_ACK 처리를 구현했다. 제어판과 실물 코드의 의존성을 분리하고 패킷 호환성을 테스트한다.
- [x] Python 3.10 및 MicroPython 1.29.0 Unix에서 코어 검증 세 묶음을 통과했다. 명세 예시, 모드별 기본 화면, 성공·거절·재시도, 64비트 산책 ID, 분할 및 미정산 기록 보호를 확인했다.
- [x] Python 3.10에서 가상 Jetson 패킷 교차 검증 2건과 기존 Simulator 테스트 15건을 통과했다.
- [x] [Arduino README](../../../arduino/README.md)에 실행 절차 및 남은 조건을 기록했다.
- [x] 메인 보드를 Arduino Nano 33 BLE로, GPS 전원 공급 보드를 Arduino Uno로 확인하고 [Arduino 정의](../../components/arduino.md#3-하드웨어-및-배선)에 반영했다.
- [x] `arduino/gps.py`에 제한된 크기의 UART 읽기 및 NMEA RMC 수신·검증을 구현했다. Python 3.10과 MicroPython 1.29.0 Unix에서 분할 수신, 체크섬 오염, 긴 프레임 이후 재동기화, 좌표 범위, 유효 위치와 미확정 위치 구분을 확인했다. 좌표는 백만분의 1도 정수로 반환하며, `verification/gps_probe.py`의 진단 출력에는 좌표를 포함하지 않는다.
- [x] MicroPython Unix에서 가상 UART를 GPS 진단에 연결했다. 25바이트의 위치 미확정 문장 입력에 수신 25바이트, 유효 0건, 미확정 1건이 반환됐다. 코어, 가상 Jetson 호환 2건, 기존 Simulator 15건도 다시 통과했다.
- [x] 실물 진단 문서의 GPS 수신 단자 표기와 메뉴 코드 참조를 기존 명세에 맞췄다. Arduino 코어는 수면 중 깨우기만 전송하고, 상태 미확인 또는 산책 중·미정산 상태에서는 재우기를 거절한다. CPython 3.10과 MicroPython Unix에서 상태별 허용·거절과 정산 후 재우기 허용을 확인했다.
- 런타임 호환성을 위해 타입 힌트·CPython 전용 모듈 대신 경계에서 크기·자료형·범위를 검증한다. 명령 결과는 최근 8건을 저장하는 초기 메모리 제한을 적용했다. 이전 ID 범위는 계속 거절하며 보드의 힙과 지연을 측정한 뒤 크기를 확인한다.

## 부팅 루프 추가 전 배포 점검

이 시점에는 게임 자동 시작 진입점, 게임용 GATT peripheral, 인증, 주변 장치 입력·출력 및 GPS의 교내·방문·유효 시간 판정이 연결되지 않아 게임용 배포를 보류했다. 후속 구현과 현재 상태는 아래에 기록한다.

- Mac의 MicroPython 1.29.0 Unix에서 코어와 GPS 검증을 다시 통과했다. Python 3.10에서 가상 Jetson 호환 2건, Simulator 15건, C++ 진단과 함께 쓰는 호스트 프로그램 16건을 통과했다. Jetson 런타임 최신 검증 12건은 Linux ARM64에서 통과했다. macOS에서는 BlueZ 전용 어댑터 테스트가 CoreBluetooth를 호출해 1건 오류가 났다.
- Arduino `Device`와 Jetson `GameSession`을 가상 바이트 전송으로 직접 연결하고 격리 SQLite에서 검증했다. STATE 반영, 온습도 수신, 흔들기 ACTION 및 실행 ACK, 산책 정산과 WALK_ACK, 같은 요약 재수신 시 정산 1건 유지, 대시보드 내부 이력 읽기가 통과했다. 출력 콜백 성공을 모의했고 실물 동작은 실행하지 않았다.
- 위 통합 확인에서 `재우기`는 Jetson 런타임이 의도적으로 보류했다. 음식 인식에 따른 먹기 성공, 실제 BLE 인증·재연결, GPS 현장 판정, TFT·센서·부저 동시 동작은 검증 범위 밖이다.
- C++ 진단 스케치에는 게임용 `walk` 특성이 없고 명령 값은 4바이트다. Jetson은 게임용 `event`·`command`·`walk` 세 특성을 검사한다. `walk`가 없는 진단 서비스는 GATT 확인 단계에서 거절된다는 것을 Jetson 테스트로 확인했다.
- Linux ARM64에서 Arduino CLI 1.6.0과 `arduino:mbed_nano` 4.6.0으로 진단 스케치를 `arduino:mbed_nano:nano33ble` 대상으로 컴파일했다. `IMU_REV=1`은 플래시 344,816바이트·전역 RAM 71,704바이트, `IMU_REV=2`는 플래시 365,520바이트·전역 RAM 72,360바이트였다. 두 빌드 모두 성공했으며 보드 업로드는 수행하지 않았다. 진단 안내는 리비전별 숫자 대신 GPS TX → Nano RX로 표시한다.
- 실물 장비를 확보하면 보드 리비전과 런타임을 확인한 뒤 부팅, 입력/출력, BLE 등록 정상·거절, ACK 성공·실패·유실, GPS 산책·재연결·중복 정산 방지를 확인한다.

## 부팅 및 주변 장치 연동 구현

사용자는 MicroPython 우선 방침을 유지했고 다른 언어로의 전환은 별도 결정하기로 했다. 보드에 설치할 `board_config.py`에 필요한 장치·보안·입력 보정·GPS 설정은 [Arduino 실행 문서](../../../arduino/README.md)에 기록했다.

| 요구사항 | 구현 및 실물 잔여 검증 |
| --- | --- |
| ARDUINO-001 초기화 | 부팅 및 장치 조립 경로를 추가했다. Nano 펌웨어·핀 매핑과 운영 프로필을 확인해야 한다. |
| ARDUINO-002·003 온습도·흔들림 | 주기, 샘플 유효성, 가속도 변화, 재감지 처리를 구현했다. 실제 DHT11과 해당 IMU 드라이버 및 임계값 확인이 필요하다. |
| ARDUINO-004·005 메뉴·표시 | 조이스틱·택트 디바운싱, 게임 메뉴, 상태 화면 전환, ST7735 RGB565 프레임 출력을 연결했다. 실제 TFT의 방향·색상, 승인된 RGB565 파일과 메뉴·상태 표시 콜백, 캐릭터 선택 저장 계약이 남았다. |
| ARDUINO-006 출력·ACK | ACTION 화면과 효과음이 끝난 뒤 성공 ACK를 생성하고 실패 및 재연결을 처리한다. 실물 LED·PWM 출력과 효과음 설정이 남았다. |
| ARDUINO-007 BLE | 표준 MicroPython `bluetooth`용 GATT 어댑터를 구현했다. 등록 확인, 암호화·인증·본딩 및 해당 특성 구독을 통과해야 한다. Nano에서 지원되는 런타임 API와 사전 등록·구독 확인 구현이 남았다. |
| ARDUINO-008·009 GPS 및 정산 | 연속 교내 fix 집계, 유효 위치 공백 제외, 단절 후 재전송·정산 ACK를 연결했다. 승인된 교내 경계, 방문 위치·반경 및 fix 간격이 필요하다. |

- 검토한 [MicroPython 1.29.0 nRF 포트 소스](https://github.com/micropython/micropython/blob/v1.29.0/ports/nrf/Makefile)는 `ubluepy` 주변장치 구현을 포함한다. [표준 bluetooth API](https://docs.micropython.org/en/latest/library/bluetooth.html)가 비-Sense Nano 설치본에서 같은 방식으로 제공되는지는 확인이 필요하다. 표준 API용 어댑터를 실물 지원으로 간주하지 않는다.
- CPython 3.10과 MicroPython 1.29.0 Unix에서 각각 5개 검증 스크립트를 통과했다. 부팅 루프, 출력 완료 ACK와 화면 오류, 이전 연결 ACK 차단, GPS 시각 중복·역순·자정 경계, 구독 대기·재연결, GATT 등록·접속 거절, TFT SPI 주소와 프레임 순서를 확인했다.
- 게임기 루프를 Jetson 런타임과 가상 전송으로 연결한 테스트 1건을 통과했다. 온습도 전달부터 흔들기 출력 ACK와 상태 동기화, 산책 정산·재전송, 임시 SQLite의 단일 산책 이력까지 확인했다. 가상 Jetson 호환 2건, Simulator 15건, Linux ARM64 Jetson 런타임 12건도 통과했다.

## Nano 프로필, 화면 및 캐릭터 선택 후속 개발

- [x] `NanoIO`가 입력·출력 객체를 생성하고 기존 런타임에 연결한다. LSM9DS1 가속도, DHT11 읽기, 공통 양극 LED 및 PWM 부저의 호스트 검증을 통과했다. 센서 리비전·핀 표기·타이밍은 실물 프로필에서 결정한다.
- [x] 기존 캐릭터 PNG에서 캐릭터마다 32개의 RGB565 프레임과 Noto Sans KR 한글 라벨을 생성했다. 메뉴·상태 막대·연결 상태·정산 대기를 그리는 코드를 연결했다. 실제 생성 리소스로 상태 막대 0·50·100, 프레임 변경과 시험 프로필의 STATE 적용을 CPython과 MicroPython Unix에서 확인했다. 생성물은 `arduino/build/tft-assets/`에 있고 실물 저장 공간은 측정 전이다.
- [x] 승인된 좌표를 받는 교내 경계·방문 반경 판정기를 연결했다. 가상 좌표에서 꼭짓점·오목 경계·영역 밖·방문 반경·교차 경계 거절을 검증했다. 운영 좌표를 구성하려면 현장 측량값이 필요하다.
- [x] 사용자가 승인한 `MENU_SELECT` 6~8을 Arduino·Jetson·Simulator에 적용했다. SQLite 활성 펫 저장 및 재연결 유지, 산책 중 선택 거절, STATE 확인 유실 시 재연결, 캐릭터 변경 전 기존 펫 수치 유지를 검증했다. Chrome에서 제어판 캐릭터 선택이 코드 7을 보내고 SQLite와 TFT에 반영되는 것을 확인했다. SQLite 스키마와 Web HTTP·MQTT 형식은 그대로 사용한다.
- [x] 최신 Jetson 재우기·깨우기를 게임기 루프와 연결한 가상 통합 검증에서 양쪽 STATE 반영을 확인했다. Simulator 17건, Linux ARM64 Jetson 테스트 13건과 게임기 루프 통합 1건을 통과했다. Simulator의 `STATE` 실행 실패 시 TFT 캐릭터 추가 선택을 제한하고 재연결 후 회복하는 경우도 포함한다.

## 가상 Nano 배포 검증

실물 Nano가 제공해야 하는 GPIO·SPI·I²C·UART·BLE API를 검증용 프로필로 구성했다. 운영 `main.py` 및 보드 장치 조립·게임 루프를 사용하며, Jetson의 실제 Bleak Linux 백엔드는 격리 D-Bus의 가상 BlueZ에 연결한다. 테스트에서는 가상 GPS 좌표와 사전 확인된 Vision 결과를 주입한다.

- [x] Linux ARM64에서 `virtual_deployment.py` 2건이 통과했다. 부팅과 미등록 장치 거절, TFT·캐릭터 전환, 재우기·깨우기, 가상 온습도·IMU·부저, Vision 결과 발행과 현재 먹이기 거절 정책을 확인했다.
- [x] NMEA RMC를 가상 GPS UART로 전달해 교내 1분 및 지정 지점 1곳을 집계했다. 산책 중 연결 단절과 재연결 후 `WALK_ACK` Write 유실을 재현했다. Arduino의 요약 보관, SQLite 정산 1건과 체력 증가 16, 재전송 후 보관 해제를 확인했다.
- [x] 실제 게임 명령 처리 흐름에서 `ACTION` 실행 ACK만 유실시켜 Jetson이 결과를 미확인으로 저장하고 재연결 때 동작을 자동 재실행하지 않는 것을 확인했다. 가상 Nano 재부팅 후 초기 상태에서 시작해 서버에 저장된 캐릭터·포만감·행복도·체력을 받았다.
- [x] MicroPython Unix 검증 6개, Simulator 17건, Linux ARM64 Jetson 런타임 15건과 기존 격리 D-Bus 연동 1건, Vision 7건을 다시 통과했다.
- 이 검증은 MicroPython 코어와 가상 장치를 대상으로 한다. 실물 C++ 시연 결과는 [Nano 게임기 검증 내역](arduino-nano-game.md)을 따른다.

## 과제 시연 BLE와 한성대학교 GPS 적용

- [x] Arduino `ble_mode="demo"`와 Jetson `JETSON_BLE_MODE=demo`로 페어링과 수동 신뢰 등록을 생략한다. Jetson은 설정한 주소를 검색해 GATT를 검사하고 두 Notify 특성을 구독한 뒤 초기 STATE를 전송한다. Nano는 표준 `bluetooth` 또는 nRF `ubluepy` 어댑터를 사용한다.
- [x] 서울 한성대학교 본교의 OpenStreetMap 경계를 기본 설정했다. 산책 전후, 교외 및 위치 공백은 체력 회복 시간에서 제외한다. 최대 위치 간격 기본값은 2.5초이며 보너스 방문 지점은 별도 현장 확인 후 적용한다. [경계 출처 및 실행 설정](../../../arduino/README.md#한성대학교-산책-기준)
- [x] CPython과 MicroPython 1.29.0 Unix에서 각각 검증 스크립트 7개를 통과했다. 실제 지도 경계에 대한 NMEA 집계, 산책 전 위치 무시, 교외·위치 공백 제외, `ubluepy` 연결·Notify·재연결과 STATUS 복구를 확인했다.
- [x] Linux ARM64 Jetson 15건 및 격리 D-Bus 가상 배포 3건을 통과했다. 실제 Bleak Linux 백엔드로 미페어링 시연 연결 및 동작, BlueZ에서 차단된 장치의 거절, 보호 모드 회귀를 검증했다. Simulator 제어판 17건도 통과했다.

## 실물 검증 및 남은 결정

- 현재 Mac에서 Arduino USB 시리얼 포트가 식별되지 않았다. 보드 리비전과 실제 MicroPython 빌드, UART/SPI/IMU 및 GPIO 매핑, 메모리와 전원, TFT 및 부저 타이밍은 실물에서 검증해야 한다.
- 과제 시연은 공식 설치 도구가 실물 SKU에 제공하는 MicroPython으로 BLE API를 확인한다. 실제 Nano와 Jetson 간 Notify/Write, ACK 및 재연결은 실물에서 검증한다. 보호 모드의 인증 및 신뢰 장치 등록은 보호 배포 시 검증한다.
- 캐릭터 RGB565 파일은 442,368바이트다. 64 KiB 쓰기 가능 파일시스템을 예약하는 참고 nRF 기본 링커 설정에서는 그대로 설치할 수 없다. 실제 빌드의 가용 파일시스템과 배포 리소스 크기를 확인하기 전까지 실물 배포 판정을 보류한다.
- 실제 Jetson의 게임 실행 진입점과 장치 연동은 [Jetson 게임 런타임 계획](jetson-game-runtime.md)에서 관리한다.
- 지도 경계에서 수신되는 실외 GPS의 판정과 방문 좌표·반경, 센서 임계값·디바운싱, 재시도 간격은 실물에서 확인한다. 전원 종료 후 기록 정책은 미정이다.
- [Jetson 게임 런타임](jetson-game-runtime.md)에서 실제 음식 인식과 판단까지의 통합 검증이 남아 있다. 현재 실물 시연의 밥 주기는 거절 동작을 유지한다.
