# Arduino 게임기 펌웨어

실물 시연에는 [Nano 33 BLE Rev2용 Arduino C++ 게임 펌웨어](nano-game/README.md)를 사용한다. 진단 전용 스케치는 [별도로 관리](../hardware/ble-diagnostics/README.md)한다. 아래는 비교 검증용으로 보존한 MicroPython 구현 설명이다. 이 구현을 실제 보드에서 구동하려면 보드 프로필과 현장 검증이 필요하다. [개발 계획 및 배포 점검](../docs/plans/progress/arduino-device-firmware.md)

## 구성

- `main.py`는 검증한 `board_config.py`의 `create_profile()`과 `POLL_MS`를 사용한다. `nano_profile.py`가 주변 장치를 조립하고 `firmware.py`가 게임 루프를 실행한다.
- `device.py`와 `protocol.py`는 패킷 검증, 상태, 명령 중복 방지, 산책 보관·정산 ACK를 담당한다. 실제 TFT·LED·부저 실행이 끝난 뒤 `EXEC_ACK`를 보낸다.
- `ble_link.py`는 표준 MicroPython `bluetooth`용 게임 GATT를 제공한다. 과제 시연 모드는 `bluetooth`가 없는 nRF 빌드에서 `ubluepy_link.py`도 사용한다. Jetson은 두 Notify 특성을 구독한 뒤 초기 STATE를 보낸다.
- `peripherals.py`는 조이스틱 중앙 복귀, 버튼 디바운싱, 온습도·가속도 샘플 처리 및 효과음 재생을 담당한다. `tft.py`는 ST7735 RGB565 출력과 프레임 단위 애니메이션을 처리한다.
- `gps.py`는 NMEA RMC 위치를 검증한다. 승인된 분류 함수로 연속 교내 위치가 확인되면 시간과 방문 코드를 누적한다. 위치 미확정·교외·시간 공백 구간은 합산에서 제외한다.

## 보드 프로필 계약

`board_config.py`는 실제 설치 대상에서 아래 구성을 확인한 뒤 작성한다. 한성대 지도 경계와 GPS 최대 위치 간격은 기본값으로 제공한다.

| 프로필 항목 | 검증할 내용 |
| --- | --- |
| `io`, `panel` | `NanoIO`에 검증된 SPI, UART, MicroPython 핀 맵, DHT11 모듈, IMU 읽기와 PWM 생성기를 넣어 구성한다. `panel`에는 `width`, `height`, 색상·방향 `madctl`, 선택적 행·열 오프셋을 지정한다. |
| `sprite_files`, `labels_file`, `sprite_x`, `sprite_y`, `frame_ms` | 캐릭터 ID 1·2·3별 RGB565 파일과 `labels.bin`, 화면 위치·속도. 호스트에서 아래 변환 명령으로 만든다. |
| `input_timing` | `Inputs`의 ADC 임계값, 택트 디바운싱, 온습도·가속도 샘플 간격, 흔들림 임계값과 재감지 간격을 계측한다. |
| `sounds` | `0`은 끔이며 효과음 1·2의 `(Hz, ms)` 목록은 실측 후 공급한다. |
| `boundary`, `places`, `gps_max_gap_ms` | `io.uart`는 9600 bps·8N1. 지도 경계의 대체값은 테두리 순서의 `(위도, 경도)` 목록이다. `places`는 `{방문 코드: ((위도, 경도), 반경_m)}`이다. 위도와 경도는 백만분의 1도 정수다. |
| `ble_mode`, `peer_policy` | 과제 시연에서 `ble_mode = "demo"`를 지정한다. 생략 시 `secure`를 사용하며 이때만 `registered_peer`, `get_secret`, `subscribed`를 제공하는 `peer_policy`가 필요하다. |
| `advertising_us`, `walk_retry_ms`, `character_timeout_ms` | 순서대로 표준 `bluetooth` 광고 간격, 산책 동기화 재시도 간격, 캐릭터 확인 대기 시간이다. `ubluepy` 시연 모드는 광고 기본값을 사용한다. 캐릭터 확인 시간이 지나면 이 모드에서 STATUS로 다시 동기화한다. |

`nano_io.py`의 `DhtReading`, `CommonAnodeLed`, `PassiveTone`은 검증된 MicroPython 장치 객체를 연결한다. `LSM9DS1`은 장치 ID를 확인한 뒤 원판의 내부 I²C 가속도 채널을 사용한다. 다른 IMU가 탑재되어 있으면 실물 리비전에 맞는 드라이버가 필요하다. [LSM9DS1 데이터시트](https://www.st.com/resource/en/datasheet/lsm9ds1.pdf)

대상은 **Arduino Nano 33 BLE**이며, **Arduino Uno**의 5V 핀은 GPS에 전원을 공급한다. GPS TX는 Nano RX에 연결한다. [배선 및 전압 확인 절차](../docs/components/arduino.md#3-하드웨어-및-배선)

## 과제 시연용 BLE 설정

공식 Arduino MicroPython Installer가 실제 보드를 인식하면 해당 SKU용 MicroPython을 설치한다. REPL에서 `verification/board_probe.py`를 실행해 `bluetooth` 또는 `ubluepy` API를 확인한다. `board_config.py`의 프로필에 `ble_mode = "demo"`를 지정하고 Jetson의 `jetson/.env`에 `JETSON_BLE_MODE=demo`와 해당 보드의 `JETSON_BLE_ADDRESS`를 설정한다. 이 모드는 페어링·본딩과 링크 인증을 생략하므로 통제된 과제 시연에서 사용한다. [Arduino 설치 문서](https://docs.arduino.cc/micropython/first-steps/install-guide/) · [Jetson 설정](../jetson/README.md#arduino-연결과-게임-런타임)

## 한성대학교 산책 기준

서울 성북구 한성대학교 본교를 적용한다. 기본 경계는 OpenStreetMap의 way 223434839 버전 15에서 가져온 꼭짓점 31개다. 게임기에서 산책을 시작한 동안 연속된 두 유효 GPS 위치와 연결 구간이 모두 교내이고 샘플 간격이 2.5초 이내일 때만 시간을 합산한다. 산책 전후, 교외, 위치를 놓친 구간은 집계하지 않는다. 기본 방문 지점은 비어 있으며 지점 보너스용 좌표와 반경은 현장에서 확인한 뒤 등록한다.

지도 경계 부근의 실제 GPS 판정은 현장에서 확인한다. 경계 데이터 © OpenStreetMap contributors, ODbL 1.0. [한성대학교 공식 캠퍼스 안내](https://www.hansung.ac.kr/campusMap/hansung/view.do) · [OpenStreetMap 경계](https://www.openstreetmap.org/way/223434839) · [라이선스](https://www.openstreetmap.org/copyright)

## TFT 리소스 생성

호스트에서 Pillow 12.2.0을 사용한다. Nano 런타임에는 Pillow를 설치하지 않는다. 기존 Web 캐릭터 PNG 세 장을 48×48 프레임 순서로 변환한다. 한글 라벨의 검증용 글꼴은 Noto Sans KR을 사용했다. 배포 리소스에 생성된 `FONT-LICENSE.txt`를 포함한다. [글꼴 라이선스](https://raw.githubusercontent.com/google/fonts/main/ofl/notosanskr/OFL.txt) · [캐릭터 출처](../docs/guidelines/ui-design.md#41-캐릭터-참고-자료-및-리소스)

캐릭터 파일 세 개는 합계 442,368바이트다. 참고용 MicroPython 1.29.0 nRF 링커의 기본 쓰기 가능 파일시스템 예약은 64 KiB이므로 이 기본값을 사용하는 빌드에는 원본 캐릭터 파일이 들어가지 않는다. 선택한 실물 빌드에서 `board_probe.py`로 여유 공간을 측정하고 전체 설치에 필요한 공간을 확인한다. [nRF 링커 정의](https://github.com/micropython/micropython/blob/v1.29.0/ports/nrf/boards/memory.ld)

```sh
PYTHONPATH=arduino python3 arduino/tools/build_tft_assets.py \
  --font /path/to/NotoSansKR.ttf --font-license /path/to/OFL.txt
PYTHONPATH=arduino python3 arduino/verification/profile_smoke.py arduino/build/tft-assets
MICROPYPATH=arduino:arduino/verification micropython arduino/verification/profile_smoke.py arduino/build/tft-assets
```

## 호스트 검증

저장소 루트에서 실행한다. `micropython`은 Unix 포트이며 실제 보드 검증에는 별도 장비가 필요하다.

```sh
for test in core_smoke gps_smoke firmware_smoke ble_smoke ubluepy_smoke tft_smoke; do
  PYTHONPATH=arduino python3 "arduino/verification/$test.py" || exit
  MICROPYPATH=arduino:arduino/verification micropython "arduino/verification/$test.py" || exit
done
PYTHONPATH=arduino:simulator python3 arduino/verification/simulator_contract.py
PYTHONPATH=.:arduino:simulator python3 arduino/verification/jetson_contract.py
```

마지막 명령은 Python 3.10에서 게임기 루프와 Jetson 런타임을 가상 전송으로 연결하며 임시 SQLite를 사용한다.

### 가상 Nano 전체 배포 검증

위에서 생성한 TFT 리소스를 `arduino/build/tft-assets/`에 준비한다. Linux ARM64에서 Jetson 런타임 의존성과 `dbus-run-session`이 있는 환경을 사용한다. 가상 보드가 핀, IMU, TFT, GPS UART 및 BLE GATT를 제공하고, Jetson은 실제 Bleak Linux 백엔드로 격리 D-Bus에 연결한다. 테스트 좌표와 장치 주소는 운영 설정에 포함하지 않는다.

```sh
PYTHONPATH="$PWD:$PWD/arduino:$PWD/arduino/verification" dbus-run-session -- sh -c \
  'DBUS_SYSTEM_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" python arduino/verification/virtual_deployment.py -v'
```

검증 대상은 정상 부팅, 미등록 장치 거절, 캐릭터 변경, Vision 인식값 수신 후 판단 미연동 시 거절, 교내 GPS 산책·연결 단절·정산 ACK 유실, 재연결 후 단일 정산, 실행 ACK 유실 후 자동 재실행 방지, 가상 보드 재부팅 후 저장 상태 복원이다.

## 실물 확인

1. [Arduino 설치 문서](https://docs.arduino.cc/micropython/first-steps/install-guide/)와 [컴포넌트 정의](../docs/components/arduino.md)에 따라 보드 SKU와 런타임을 확인한다. `verification/board_probe.py`로 64비트 ID 처리, 힙 및 필수 모듈을 확인한다.
2. UART를 연결한 뒤 REPL에서 `verification/gps_probe.py`의 `sample(uart)`로 수신 바이트와 위치 확인 건수를 비교한다. 실외에서 실제 fix 확인 후 현장 좌표로 분류 결과를 검증한다.
3. 시험 프로필로 화면, 조이스틱, 택트, DHT11, IMU, LED, 부저를 확인한다. 선택한 BLE 모드에서 두 Notify 구독, Write, 동작 완료 ACK 및 재연결을 확인한다. 보호 모드에서는 인증 및 미등록 장치 거절을 추가 확인한다.
4. 승인된 프로필에서 부팅과 게임 루프를 실행한 뒤 산책 중 단절·재연결·정산, 중복 명령, 외부 DB 실패 시 기록 보관과 웹 보고를 검증한다.
