# Nano 게임기 실물 시연

Nano 33 BLE Rev2에는 Arduino C++을 올리고 Jetson은 기존 Python 게임 런타임을 실행한다. 이 구성은 통제된 실습망에서 사용하는 BLE `demo` 모드다. 보드 이름과 주소를 확인하고 두 Notify 구독 후 첫 STATE를 기다린다. 암호화와 상대방 인증은 제공하지 않는다. [게임 BLE 규격](../../docs/specifications/ble-protocol.md) · [배선](../../hardware/ble-diagnostics/README.md)

## 현재 실습용 Jetson에서 실행

게임 펌웨어가 올라간 상태에서 저장소 루트에서 실행한다. 초기화된 개발 DB, 로컬 Mosquitto 및 Web 계정, 호스트의 BlueZ와 Python Bleak, Docker Compose가 필요하다.

```sh
./jetson/nano.sh start
./jetson/nano.sh status
```

- 첫 시작은 BOODI-12 한 대를 찾고 개발용 시뮬레이터 제어판을 정지한다. SQLite 백업을 `jetson/backups/`에 만든 후 Web과 런타임을 기동한다. MQTT는 기존 Jetson 개발 브로커를 사용한다. Pi 배포 설정은 [Jetson 문서](../../jetson/README.md)를 따른다.
- [대시보드](http://127.0.0.1:5000)에서 실물 온습도와 선택한 캐릭터를 확인한다. 활성 캐릭터는 게임기에서 바꾼다. USB는 전원과 스케치 업로드용이다. Uno는 GPS 전원만 공급한다.
- 실행 중에는 Jetson이 BLE 연결을 유지한다. 다른 검사 스크립트에서 검색되지 않을 수 있다. 장치가 이미 연결됐는지는 먼저 `status`로 확인한다. `stop`은 게임 연결만 종료한다. `simulator`는 실물 연결을 중지하고 기존 개발 제어판으로 전환한다.
- 별도 실물 검사는 `./jetson/nano.sh stop` → `./jetson/nano.sh check` → `./jetson/nano.sh start` 순서로 실행한다. 검사 중 두 가지 동작, LED와 효과음이 출력된다. 중복 명령과 충돌 거절, 온습도, 재접속을 확인한다. 개발 DB의 캐릭터 상태는 읽기만 하고 명령 ID 범위는 예약한다. 이때 산책은 시작하지 않는다.
- 기존 `check_all.sh`는 진단 펌웨어 전용이다. 진단 스케치를 다시 올리면 게임이 중단되고 RAM에 남은 산책 기록이 사라진다.

## 조작과 확인

조이스틱을 끝으로 움직여 한 칸씩 이동하고 중앙으로 돌린다. D5와 GND 사이의 택트 스위치로 확정한다. 위쪽의 캐릭터 선택이 강조된 상태에서 D5를 누르면 상상부기·한성냥이·상찌·돌아가기가 하단에 표시된다. 하단 메뉴는 밥 주기, 산책, 상태 보기, 재우기 순이다.

- 상태 보기는 포만감·행복도·체력을 표시한다. D5로 돌아간다. 수면 중에는 깨우기를 선택한다.
- IMU는 연속 샘플의 가속도 벡터 차이가 0.7g 이상이면 흔들림을 알린다. 평소에는 2초 이내 재감지를 막는다. 웹 놀이 수락 후 5초 동안에는 첫 흔들림을 PLAY_SHAKE로 전달한다. 이때의 놀이 동작과 보라색 점멸은 무음이며, Jetson이 흔들림을 확인하면 신남 동작과 성공음을 요청한다. 독립적인 흔들기 동작과 보상은 기존 게임 규칙을 따른다.
- 온습도는 유효한 측정만 약 2.2초 간격으로 전송한다. GPS는 Nano RX에서 9600 bps로 받는다. 교내에서 연속으로 확인된 구간만 누적하며 정산 요약은 분 단위다. 방문 지점은 미설정이다. 미정산 기록은 전원이 유지되는 동안 재전송한다.
- 웹에서 산책하려면 진행 중인 기록을 먼저 정산하고 같은 버전의 Nano 펌웨어와 Jetson 런타임을 사용한다. 게임기 메뉴 또는 웹 채팅에서 ‘산책 가자’로 시작한다. 산책 중에는 LCD와 웹에서 위치 구분과 교내 누적 시간을 확인한다. D5, 웹의 ‘산책 종료’ 버튼 또는 같은 채팅 명령으로 마친다. BLE 연결이 끊기면 D5로 마칠 수 있다.
- 밥 주기는 현재 Jetson의 `_feed`가 거절 동작을 보낸다. 이 시연에서는 Vision·LLM 서비스를 시작하지 않는다. 거절 동작은 빨간 LED와 약 0.32초 동안 1.2 kHz 경고음을 낸다. 흔들기·메뉴 이동·재우기·깨우기에는 소리가 없다. 녹색 LED와 1 → 2 → 3 kHz 상승음은 별도 출력 검사로 확인할 수 있다.
- `docker logs --since 2m boodi-jetson-runtime-game-runtime-1 2>&1 | grep -E 'ble_input|ble_command_ack|walk_settled|runtime_connection'`으로 입력과 ACK를 확인한다.

## BLE가 끊겼을 때

Nano는 연결이 끊겨도 산책을 계속 기록한다. ArduinoBLE가 광고를 재개한 뒤 1초간 연결이 없으면 광고를 다시 설정한다. 설정에 실패하면 1초 뒤 재시도한다. Jetson이 두 알림을 다시 구독하고 `STATE` 실행 응답을 받으면 게임 입력을 재개한다. 재연결을 기다리는 동안 전원을 유지한다.

온습도는 D2 신호를 SPIM3의 수신 버퍼에 기록한 뒤 해석한다. 무선 인터럽트를 차단하지 않으며 별도 배선은 필요 없다. `./jetson/nano.sh status`와 Jetson 런타임 로그에서 `ble_connected`, `ble_command_ack` 이후 `boodi/sensor/env`가 주기적으로 발행되는지 확인한다.

펌웨어 업로드가 중단돼 Nano의 USB 포트가 사라졌을 때는 [Arduino 부트로더 모드](https://support.arduino.cc/hc/en-us/articles/5779192727068-Reset-your-board)를 사용한다. Nano의 RESET을 빠르게 두 번 누르고 주황색 LED가 천천히 밝아졌다 어두워지면 게임 런타임을 멈춘 뒤 아래 업로드 절차를 따른다. 재부팅하면 아직 전송하지 않은 산책 기록이 지워진다.

## LCD에서 GPS 확인하기

조이스틱으로 산책을 고르고 D5로 확정하면 캐릭터 아래에 GPS 상태, 위치, 산책 시간이 나타난다. 산책 중에는 BLE가 끊겨도 계속 표시된다. Nano는 위도·경도를 화면에 표시하거나 BLE로 전송하지 않는다.

산책 메뉴에 `산책 오류`가 보이면 부팅 때 산책 기록 번호를 준비하지 못한 상태다. 다른 메뉴와 센서는 계속 동작한다. 이때는 GPS 수신을 기다려도 시작할 수 없다. Nano를 한 번 재시작하고 같은 표시가 반복되면 난수 초기화를 점검한다. 산책 화면이 정상적으로 열렸고 시간이 00:00이어도 교외이거나 위치가 미확정이면 정상이다. 종료 버튼은 GPS 상태와 무관하게 사용할 수 있다.

| GPS | 위치 | 의미 |
|---|---|---|
| 수신 없음 | 확인 대기 | 시작 후 검증된 RMC 문장이 없거나 마지막 수신 후 2.5초가 지났다. 계속되면 Uno 전원과 GPS TX → Nano RX, 공통 GND를 확인한다. |
| 좌표 미확정 | 확인 대기 | RMC는 수신했지만 유효 위치를 얻지 못했다. 하늘이 트인 곳에서 다시 확인한다. |
| 좌표 확정 | 교외 | 유효 위치가 설정된 캠퍼스 경계 밖이다. 산책 시간은 늘지 않는다. |
| 좌표 확정 | 교내 | 현재 위치가 경계 안에 있다. 산책 중 연속된 두 유효 지점과 그 사이 구간이 모두 교내일 때만 시간이 쌓인다. |

산책 시간은 분:초 형식이다. GPS가 끊겨도 기존 누적 시간은 유지된다. D5로 산책을 종료하면 세 줄이 바로 사라지고 캐릭터가 중앙으로 돌아간다. 정산이 지연되면 연결 상태 줄에 정산 대기가 표시된다. 다음 산책 시작 시 00:00으로 초기화한다. 전원을 끄면 보드의 시간 표시는 초기화되고 Jetson에 정산한 기록은 DB에 남는다. 보상은 누적된 시간 중 온전한 분만 사용한다.

## 교외에서 모의 산책 검사

저장소 루트에서 아래 명령을 각각 사용할 수 있다. 기본 검사는 Nano를 건드리지 않고 실제 C++ GPS 파서에 합성 RMC 문장을 넣는다. BLE 요약을 Jetson에서 해석한 뒤 임시 SQLite에서 정산과 캐릭터별 체력을 검사한다. 1초 간격 예시 74건은 `arduino/build/mock-walk.nmea`에 생성된다.

```sh
./arduino/verification/mock_walk.sh
```

실물 검사는 개발용 게임 서버와 Nano가 연결되고 진행 중인 산책이 없을 때 사용한다. 실제 GPS 펌웨어와 검사 펌웨어를 둘 다 빌드한 뒤 Nano에만 검사 펌웨어를 올린다. 검사가 끝나면 일반 게임 펌웨어를 다시 올리고 서버 연결을 복구한다. 도중에 USB를 뽑지 않는다. 업로드 중 연결이 끊겼다면 아래의 일반 게임 업로드 절차로 복구한다.

| 명령 | 동작 |
| --- | --- |
| `./arduino/verification/mock_walk.sh --nano` | 버튼을 조작하지 않고 약 73초간 자동 산책한다. 빌드와 두 번의 업로드 시간이 추가된다. |
| `./arduino/verification/mock_walk.sh --manual` | 모의 상찌가 뜨면 산책을 고르고 D5를 누른다. 산책 시간 01:00이 지난 뒤 다시 D5로 종료한다. 동기화부터 종료까지 4분 안에 진행한다. |

검사용 Nano는 `BOODI-M`으로 광고하고 LCD에 **모의**를 표시한다. 처음 3초는 좌표 미확정, 다음 4초는 교외, 이후는 교내다. 체력은 유효 교내 시간 1분당 1씩 오른다. 상찌의 체력은 50에서 시작해 1분 정산 후 51이 된다. 결과는 터미널에서 확인한다. 검사 중에는 일반 대시보드에 연결 끊김이 표시될 수 있다. 검사 전용 BLE 서비스에서 받은 값은 MQTT로 발행하지 않고 임시 DB는 종료 시 삭제한다. 실제 GPS 수신 성능과 현장 경계 정확도는 별도 검증 대상이다.

## 다시 빌드할 때

Arduino CLI의 `arduino:mbed_nano`, ArduinoBLE, Arduino_BMI270_BMM150와 Noto CJK 글꼴이 필요하다. 기본 글꼴 경로가 다르면 `NANO_FONT`와 `NANO_FONT_LICENSE`를 지정한다. 빌드 스크립트가 기존 TFT 변환기로 웹 PNG의 세 캐릭터, 한글 라벨과 색상, 캠퍼스 경계를 변환하고 진단 코드의 DHT11·패널 초기화를 함께 빌드한다. 글꼴 라이선스는 `arduino/build/tft-assets/FONT-LICENSE.txt`에 생성된다. 경계 데이터 © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright).

```sh
python3 -m venv arduino/build/tools
arduino/build/tools/bin/python -m pip install pillow==12.2.0
./arduino/nano-game/build.sh
g++ -std=c++17 -Wall -Wextra -Iarduino/build/nano-game arduino/verification/nano_game.cpp -o arduino/build/host-check
arduino/build/host-check
```

업로드는 기존 Nano 스케치를 교체한다. 게임 런타임을 멈추고 `./arduino/nano-game/build.sh --upload`를 실행한다. USB 식별자가 일치하는 Nano 한 대만 선택한다. 진단 모드로 돌아갈 때에는 `./hardware/ble-diagnostics/check_all.sh --upload`를 사용한다.
