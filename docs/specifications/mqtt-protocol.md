# MQTT 통신 규격

> 기획안 기준 구현용 초안. 원본 3.2, 3.6, 3.6.1절의 토픽, 필드, QoS, Retain, 접속 포트를 유지한다. 아래 타입, 복구 순서 및 인증 정보 전달은 기존 보안 정책과 실제 연동에 필요한 최소 보완이다.

## 1. 연결

| 항목 | 규격 |
| --- | --- |
| Broker | Raspberry Pi 4, Mosquitto 2.0.x |
| Publisher | Jetson, Paho MQTT, MQTT 3.1.1, Pi LAN IP:1883 |
| Subscriber | Web, Paho JavaScript, MQTT 3.1.1 over WebSocket |
| WebSocket | ws://<Pi IP>:9001/mqtt |
| 데이터 | UTF-8 JSON 객체 |

Web은 읽기 전용이다. 게임 명령은 HTTP, Arduino 제어는 BLE를 사용한다. Simulator는 별도 브로커를 사용한다.

## 2. 토픽 목록 (원본 유지)

| 토픽 | 필드 | QoS | Retain |
| --- | --- | ---: | --- |
| boodi/sensor/env | temp, humidity | 0 | false |
| boodi/ai/vision | food, conf, latency_ms | 0 | false |
| boodi/pet/state | pet_id, name, satiety, happiness, energy, sleeping | 1 | true |
| boodi/event/walk | session_id, campus_minutes, place_ids, hp_gain | 1 | false |
| boodi/chat/out | 시작 알림은 event_id, phase. 결과는 event_id, text, request_id(명령 응답만) | 1 | false |
| boodi/system/status | online, arduino_connected, walking, walk_seconds, walk_zone (뒤 세 필드는 선택) | 1 | true |

모든 토픽은 Jetson에서 발행하고 Web에서 구독한다. 새 토픽을 추가하지 않는다. JSONL은 로그 형식이며 MQTT 메시지 형식이 아니다.

[Simulator 게임 실행 모드](simulator-usage.md)는 가상 Jetson의 발행을 분리된 개발 브로커에서 같은 계약으로 재현한다. 채팅 결과는 LLM·게임 요청 처리 연동에서 다룬다.

## 3. 메시지 규격

아래 필드 타입은 원본의 의미와 기존 DB/BLE 정의를 일치시키기 위한 보완이다. 예시는 실제 초기 상태 또는 실제 측정 결과가 아니다. 숫자는 유한한 JSON number이며 정수 항목에는 소수를 허용하지 않는다. 정의된 필드는 별도 표시가 없는 한 필수이다.

### 3.1 boodi/sensor/env

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| temp | number | 섭씨 온도 |
| humidity | number | 상대습도 %, 0~100 |

```json
{"temp":24.0,"humidity":60.0}
```

유효 센서 읽기만 발행한다. 미수신 값을 0으로 대체하지 않는다.

### 3.2 boodi/ai/vision

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| food | string | 확정 음식 식별자 |
| conf | number | 신뢰도 0~1 |
| latency_ms | number | 추론 지연 ms, 0 이상 |

```json
{"food":"banana","conf":0.95,"latency_ms":24.6}
```

음식 식별자는 banana, apple, orange, broccoli, carrot을 웹 전송용 초기 코드로 사용한다. 이는 LLM 학습 인자 계약을 변경하지 않는다. 모델의 실제 라벨은 Jetson에서 매핑한다. 인식 미확정 상태는 HTTP에서 null로 표시하고 정상 검출 메시지를 꾸며 발행하지 않는다.

### 3.3 boodi/pet/state

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| pet_id | integer | SQLite 펫 ID, JS 안전 정수 범위 |
| name | string | 표시 이름 |
| satiety | integer | 포만감 0~100 |
| happiness | integer | 행복도 0~100 |
| energy | integer | 체력 0~100 |
| sleeping | integer | 0 깨어 있음, 1 수면 |

```json
{"pet_id":1,"name":"상상부기","satiety":30,"happiness":50,"energy":50,"sleeping":0}
```

DB 확정 상태만 발행한다. 변경 후 및 재연결 시 최신 스냅샷을 발행한다. sleeping은 기존 SQLite/BLE 규격을 유지한다.

### 3.4 boodi/event/walk

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| session_id | string | BLE 규격의 16자리 소문자 16진 ID |
| campus_minutes | integer | 유효 시간(분), 0 이상 |
| place_ids | string[] | 중복 없는 DB 지점 ID 목록 |
| hp_gain | integer | 실제 체력 증가량, 0~40 |

```json
{"session_id":"0000000000000001","campus_minutes":25,"place_ids":["statue"],"hp_gain":40}
```

방문 없음은 빈 배열이다. DB 정산 커밋 후 발행한다. 장소명은 HTTP 이력에서 조회하며 새 MQTT 필드를 추가하지 않는다. session_id로 중복 표시를 제거한다.

### 3.5 boodi/chat/out

Nano가 실제로 첫 프레임을 표시한 경우 Jetson은 현재 동작을 상태 파일에 기록하고 `{"event_id":"evt-001","phase":"started"}`를 발행한다. Web은 인증된 `GET /api/state`에서 같은 이벤트와 현재 펫을 확인해 남은 구간만 재생한다. 시작 알림에는 대사나 실행 결과가 없고, 요청을 완료하거나 수치를 변경하지 않는다. 지연·중복·순서 역전 시 이미 끝난 시작 알림은 무시한다.

최종 결과 형식은 다음과 같다.

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| event_id | string | DB 이벤트 ID |
| text | string | 한국어 대사·행동 보고 |
| request_id | string | 웹 명령 응답에만 필수, 일반 이벤트에는 생략 |
| execution_status | string | 웹 명령 응답에만 필수: success / failed / unknown |

```json
{"event_id":"evt-001","text":"이제 잘게!","request_id":"req-001","execution_status":"success"}
```

```json
{"event_id":"evt-002","text":"바나나를 맛있게 먹었어!"}
```

execution_status는 원본에 없는 최소 보완 필드이다. 기존 DB의 실행 상태를 웹이 성공/실패/미확인으로 구별하기 위해 명령 최종 결과에만 전달한다. pending/processing은 발행하지 않는다. 실패 또는 미확인 보고는 실제 성공으로 표현하지 않는다. report_text와 결과 상태를 저장한 뒤 발행한다. event_id로 중복 표시를 제거하고 request_id로 대기 요청을 완료한다.

Simulator ACTION 보고는 일반 이벤트 형식을 사용한다. Web은 메시지를 수신하면 인증된 HTTP 이력을 다시 조회해 저장된 실행 상태를 표시한다. 대시보드를 보고 있는 동안에는 5초 간격으로도 이력을 확인해 MQTT 알림이 누락된 동작을 반영한다.

### 3.6 boodi/system/status

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| online | boolean | 게임 서버 연결 상태 보고 |
| arduino_connected | boolean | 서버가 확인한 BLE 연결 상태 |
| walking | boolean, 선택 | Nano 또는 Simulator의 산책 시작부터 종료까지 true. 생략되거나 online=false이면 걷기 표시를 종료한다. |
| walk_seconds | integer, 선택 | 산책 중 Nano가 집계한 교내 누적 초 (0~3932159) |
| walk_zone | string, 선택 | 산책 중 GPS 미수신 no_data, 좌표 미확정 no_fix, 교내 campus, 교외 outside |

```json
{"online":true,"arduino_connected":true}
```

Jetson은 연결 전 Last Will을 {"online":false,"arduino_connected":false}로 등록한다(QoS 1, retain true). 정상 종료 시에도 같은 상태를 발행하고 연결 해제한다. 재연결 시 실제 상태를 다시 발행한다. online=false일 때 arduino_connected=false는 BLE 상태를 확인할 수 없다는 의미로 표시하며 실제 장치 전원 종료로 단정하지 않는다. 브라우저의 브로커 연결 실패와 Jetson 오프라인은 별개이다.

Jetson은 Nano의 WALK 메뉴 신호에 `walking=true`, 유효한 첫 종료 요약 수신에 false를 발행한다. BLE 연결이 끊기면 false를 발행하고 재연결 뒤 Nano가 산책 중이라고 알려 오면 복구한다. 연결이 끊긴 동안 Nano는 계속 기록한다. Simulator는 로컬 산책을 직접 확인할 수 있어 가상 BLE 단절 중에도 산책이 진행 중이면 true를 유지한다. 브라우저가 MQTT에 재접속하면 retained 상태를 받는다. 정산 결과는 기존 `boodi/event/walk`를 사용한다.

## 4. 인증 및 브로커 설정

기획안의 계정/ACL을 유지한다. Docker 지침에 따라 설정과 비밀값은 별도 파일에 보관하고 읽기 전용 bind mount로 연결한다. 아래 경로는 컨테이너 기준 예시이다.

```conf
listener 1883
protocol mqtt
listener 9001
protocol websockets
allow_anonymous false
password_file /mosquitto/config/boodibuddy.passwd
acl_file /mosquitto/config/boodibuddy.acl
```

```conf
user boodi_jetson
topic write boodi/#

user boodi_web
topic read boodi/#
```

Flask 인증 후 REST 명세의 세션 조회로 읽기 전용 계정과 WebSocket 주소를 전달한다. 브라우저 메모리에만 보관하고 공개 JS에 하드코딩하지 않는다. MQTT 인증은 Flask 세션과 별개이며 노출된 읽기 자격 증명을 로그아웃으로 폐기할 수 없다. 쓰기 계정은 절대 전달하지 않는다. 평문 TCP/WS는 팀 전용 신뢰망에만 사용하며 도청·변조 방지를 보장하지 않는다. 실제 비밀번호와 운영 파일은 Git에 포함하지 않는다.

## 5. 연결 및 복구

- 각 클라이언트에 충돌하지 않는 client_id를 사용하고 초기에는 clean session=true로 연결한다. Web은 6개 토픽을 각 지정 QoS로 재구독한다.
- 인증 이후 HTTP 상태·이력 조회와 MQTT 연결을 수행한다. QoS 1의 중복 및 retained 값의 오래됨을 고려한다.
- 순서 충돌을 최소화하기 위해 새 version 필드를 추가하지 않고, pet/state Notify에 해당하는 MQTT 메시지는 화면 갱신 신호로 사용하여 인증된 GET /api/state를 재조회한다. 최초/재접속 시에도 해당 HTTP 스냅샷을 기준으로 한다. 조회 중 새 상태 신호가 오면 완료 후 한 번 더 조회하고 동시 조회를 합치며 이전 응답이 최신 화면을 덮어쓰지 않게 한다. MQTT 스냅샷을 HTTP 확정값 위에 직접 덮어쓰지 않는다.
- 센서와 음식 인식은 연결 중 최신 수신값을 표시한다. 초기 HTTP 조회 중 해당 토픽을 수신했다면 해당 필드를 뒤늦은 초기 응답으로 덮어쓰지 않는다. 원본에 절대 순서 필드가 없으므로 완전한 메시지 순서 보장을 주장하지 않는다.
- 채팅·산책 이력은 MQTT와 HTTP 결과를 event_id/session_id로 병합한다. 누락 이력은 GET /api/history, 대기 중 채팅은 GET /api/chat/{request_id}로 복구한다.
- 연결이 끊기면 데이터 미확인/오래됨을 표시하고 인증된 HTTP 조회로 복구한다. 재연결은 1초부터 최대 10초까지 지수 백오프(초기 구현 제안), 인증 오류는 무조건 재시도하지 않는다. 로그아웃/401 시 연결 및 타이머를 종료한다.
- DB 성공과 MQTT 전송 성공을 구분한다. 브로커 장애 시 게임 처리와 HTTP는 유지하고 재연결 후 현재 상태를 다시 발행한다. 별도 영속 메시지 큐는 추가하지 않는다.

## 6. 검증

- 원본 토픽 6개 및 QoS/Retain 일치, JSON 타입/범위, 발행·구독 ACL을 검증한다.
- Retain, Last Will, 재연결, 중복 메시지, HTTP 복구 및 실패/미확인 채팅 표시를 검증한다.
- MQTT 중단 중 게임 및 인증된 HTTP 조회가 유지되는지 확인한다.
- 로그는 logging.md의 JSONL/KST 기준을 사용한다.

관련: [REST API](restful-api.md), [MQTT 가이드](../guidelines/mqtt.md), [보안](../guidelines/security.md), [DB](table-definition.md), [Docker](../guidelines/docker.md).

## 팀 전용망 시연

[개발 환경의 start-pi](../../jetson/README.md#팀-전용망에서-raspberry-pi-mqtt-사용)에서는 [시연 브로커](../../raspberry-pi/demo/mos.conf)에 한해 Jetson과 웹이 계정 없이 접속한다. 같은 망의 장치도 메시지를 발행·구독할 수 있다. 시연 전용망에서만 실행한다. 운영 환경은 기존 인증과 ACL을 유지한다. 토픽과 메시지 형식은 동일하다.
