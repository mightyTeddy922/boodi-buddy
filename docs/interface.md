# 부디버디 인터페이스 명세 (초안 v0.1)

> 작성: 장수정 · 검토: 왕혜영, 박종하
> 목적: 하드웨어 없이 세 명이 따로 개발해도 나중에 그대로 붙도록, 모듈 사이에 오가는 데이터 형식을 하나로 정한다.
> 이 문서에 없는 형식은 쓰지 않는다. 바꿀 때는 이 문서를 먼저 고치고 팀에 알린다.

---

## 1. 전체 흐름

```
[Arduino 또는 가짜 센서] --Serial 줄--> [Jetson: 센서 수신]
                                              |
[웹캠] --> [YOLO 인식] -----------------------+
                                              v
                                   [게임 엔진: 상태·이벤트 생성]
                                              |
                                     LLM 입력 JSON (3장)
                                              v
                                   [LLM: 함수 호출 + 보고 문장]
                                              |
                                     [검증기] --> 실패 시 기본 반응
                                              |
                              Arduino 명령 줄 (2.2) + MQTT 로그 (5장)
```

- `USE_FAKE = True`이면 Arduino 대신 `fake_sensor.py`가 같은 형식의 줄을 만든다.
- 부품이 도착하면 `USE_FAKE = False`로만 바꾼다. 나머지 코드는 건드리지 않는다.

---

## 2. Serial 프로토콜 (Arduino ↔ Jetson)

- 속도 115200bps, 한 줄에 메시지 하나, 줄 끝은 `\n`
- 필드 구분은 쉼표 `,`, 목록 안의 구분은 `|`
- 숫자는 정수만 쓴다 (Arduino 메모리 절약)

### 2.1 Arduino → Jetson

| 형식 | 예시 | 보내는 때 | 비고 |
|---|---|---|---|
| `E,온도,습도,조도` | `E,24,55,610` | 2초마다 | 온도 °C, 습도 %, 조도 0~1023 (클수록 밝음) |
| `V` | `V` | 진동 감지 시 | 1초 안의 중복은 Arduino가 무시 |
| `B,버튼` | `B,OK` | 버튼 입력 시 | 버튼: `UP` `DOWN` `LEFT` `RIGHT` `OK` `CANCEL` `LONG`(조이스틱 길게 = 전원) |
| `W,분,지점목록` | `W,25,statue\|library` | 산책 후 USB 재연결 시 1회 | 걸은 시간(분), 방문 지점 ID를 `\|`로 연결. 방문 없으면 `W,10,` |
| `K,명령ID` | `K,c0042` | 명령 실행 후 | ACK |

### 2.2 Jetson → Arduino

모든 명령 앞에 명령ID를 붙인다. 형식: `c` + 4자리 숫자 (`c0001`~`c9999`, 넘으면 처음부터).

| 형식 | 예시 | 뜻 |
|---|---|---|
| `ID,FACE,표정` | `c0042,FACE,happy` | LCD 표정 변경 |
| `ID,LED,색,패턴` | `c0043,LED,green,slow` | 3색 LED |
| `ID,SND,효과음` | `c0044,SND,eat` | 부저 |
| `ID,PARTS,눈썹,눈,입,귀,몸색,티어` | `c0045,PARTS,0,1,0,2,1,3` | 캐릭터 외형 (부위 번호, 티어 1~4) |
| `ID,BAR,포만,행복,체력` | `c0046,BAR,70,85,60` | 상태 막대 |
| `ID,WALK_ACK` | `c0047,WALK_ACK` | 산책 기록 정산 완료 → Arduino가 기록 삭제 |

- 값 목록
  - 표정: `normal` `happy` `tired` `eat` `refuse` `sleep` `dizzy` `confused`
  - LED 색: `red` `green` `blue` `yellow` `cyan` `purple` `white` `off`
  - LED 패턴: `on` `slow` `fast`
  - 효과음: `eat` `happy` `refuse` `warn` `sleep` `walk` `none`
- ACK 규칙: 500ms 안에 `K,ID`가 없으면 한 번만 재전송한다. Arduino는 마지막으로 실행한 명령ID 5개를 기억해서, 같은 ID가 다시 오면 실행하지 않고 ACK만 보낸다.

---

## 3. LLM 입력 JSON

게임 엔진이 이벤트가 생길 때마다 하나 만든다. 인식 결과와 센서 값은 조회 함수가 아니라 **입력으로** 넣는다.

```json
{
  "event_id": "e0142",
  "event": "food_seen",
  "vision": {"food": "banana", "conf": 0.91, "person": true},
  "env": {"temp": 24, "humidity": 55, "light": "bright"},
  "shake": false,
  "walk": null,
  "pet": {
    "name": "상상부기",
    "character": "boogi",
    "gen": 1,
    "adult": true,
    "traits": {"appetite": 80, "active": 30, "grumpy": 20},
    "likes": ["banana"],
    "dislikes": ["broccoli"],
    "satiety": 30,
    "happiness": 60,
    "energy": 70,
    "intimacy": 55,
    "sleeping": false,
    "breed_ticket": false
  },
  "user": "부기야 이거 먹을래?"
}
```

| 필드 | 값 |
|---|---|
| `event` | `food_seen` `user_command` `shake` `env_change` `walk_return` `breed_menu` `tick`(60초 점검) |
| `vision.food` | `banana` `apple` `orange` `broccoli` `carrot` / 인식 실패 `null` / 여러 개 `"multiple"` |
| `env.light` | `bright`(조도 ≥ 400) `dark`(< 400) — 기준값은 테스트 후 조정 |
| `walk` | 산책 복귀 때만: `{"minutes": 25, "places": ["statue"], "coins": 40}` (코인은 게임 엔진이 계산한 값) |
| `pet.character` | `boogi`(상상부기) `nyangi`(한성냥이) `sangjji`(상찌), 2세대는 `child_001` 식 |
| `pet.traits` | 0~100 정수: `appetite`(식탐) `active`(활발함) `grumpy`(까칠함) |
| `user` | 사용자 말이 없으면 `null` |

---

## 4. LLM 함수 (Function Calling)

LLM은 아래 5개만 호출한다. 코인·가격·확률 계산, 상점은 LLM이 아니라 게임 엔진이 한다.

```json
[
  {"type": "function", "function": {
    "name": "feed",
    "description": "인식된 음식을 먹는다",
    "parameters": {"type": "object", "properties": {
      "food": {"type": "string", "enum": ["banana", "apple", "orange", "broccoli", "carrot"]}
    }, "required": ["food"]}}},
  {"type": "function", "function": {
    "name": "react",
    "description": "표정, LED, 효과음으로 감정을 표현한다 (거절, 투정, 기쁨 등)",
    "parameters": {"type": "object", "properties": {
      "emotion": {"type": "string", "enum": ["happy", "tired", "refuse", "dizzy", "confused", "normal"]},
      "led": {"type": "string", "enum": ["red", "green", "blue", "yellow", "cyan", "purple", "white", "off"]},
      "pattern": {"type": "string", "enum": ["on", "slow", "fast"]},
      "sound": {"type": "string", "enum": ["happy", "refuse", "warn", "none"]}
    }, "required": ["emotion", "led", "pattern", "sound"]}}},
  {"type": "function", "function": {
    "name": "set_sleep",
    "description": "잠들거나 깬다",
    "parameters": {"type": "object", "properties": {
      "on": {"type": "boolean"}
    }, "required": ["on"]}}},
  {"type": "function", "function": {
    "name": "get_status",
    "description": "현재 상태를 말한다. '기분 어때?' 같은 질문에만 쓴다",
    "parameters": {"type": "object", "properties": {}}}},
  {"type": "function", "function": {
    "name": "breed",
    "description": "다른 캐릭터와 교배를 요청한다",
    "parameters": {"type": "object", "properties": {
      "partner": {"type": "string", "enum": ["boogi", "nyangi", "sangjji"]}
    }, "required": ["partner"]}}}
]
```

### 4.1 LLM 출력
- 함수 호출 0개 또는 1개 + 한국어 보고 문장 1~2문장
- 잡담(예: "오늘 시험 망했어")은 함수 호출 없이 문장만
- 보고 문장은 MQTT `boodi/chat/out`으로 보내 대시보드에 띄운다 (LCD는 한글 불가)

### 4.2 검증기 규칙 (실행 전)
1. 함수 이름이 위 5개 중 하나인가
2. 인자 값이 enum 안에 있는가
3. `feed`의 food가 **이번 이벤트의** `vision.food`와 같은가 (없는 음식 먹이기 차단)
4. `breed`는 게임 엔진이 조건(성체, 친밀도, 티켓)을 다시 확인
5. 같은 `event_id`로 두 번 실행하지 않는다
6. 하나라도 어기면 `react(confused, white, on, none)`로 대체하고 로그를 남긴다

### 4.3 함수 → Arduino 명령 변환 (게임 엔진이 담당)

| 함수 | 보내는 명령 |
|---|---|
| `feed(banana)` | `FACE,eat` → `SND,eat` → `LED,green,on` → `BAR,…` |
| `react(e, c, p, s)` | `FACE,e` → `LED,c,p` → `SND,s` (s가 none이면 생략) |
| `set_sleep(true)` | `FACE,sleep` → `LED,off,on` → `SND,sleep` |
| `set_sleep(false)` | `FACE,normal` → `LED,white,slow` |
| `get_status()` | `BAR,…` (보고 문장으로 상태 설명) |
| `breed(p)` | 결과가 나오면 `PARTS,…` → `SND,happy` |

---

## 5. MQTT 토픽 (브로커: Jetson의 Mosquitto, 아이디·비밀번호 인증)

| 토픽 | 내용 | 보내는 쪽 | QoS |
|---|---|---|---|
| `boodi/sensor/env` | `{"temp":24,"humidity":55,"light":610}` | 센서 수신 | 0 |
| `boodi/sensor/shake` | `{"ts": 1733750000}` | 센서 수신 | 0 |
| `boodi/ai/vision` | `{"food":"banana","conf":0.91,"latency_ms":18}` | YOLO | 0 |
| `boodi/ai/decision` | LLM 입력, 함수 호출, 검증 결과, 응답 시간 | 오케스트레이터 | 1 |
| `boodi/actuator/result` | `{"cmd":"c0042,FACE,happy","ack":true}` | 센서 수신 | 1 |
| `boodi/pet/state` | 펫 상태 전체 | 게임 엔진 | 1 |
| `boodi/event/walk` | 산책 기록과 정산 결과 | 게임 엔진 | 1 |
| `boodi/event/breed` | 교배 결과 (부위·성격·티어) | 게임 엔진 | 1 |
| `boodi/chat/in` | `{"text":"이제 자자"}` | 대시보드 | 1 |
| `boodi/chat/out` | `{"text":"졸려… 잘 자!","event_id":"e0143"}` | 오케스트레이터 | 1 |
| `boodi/system/status` | 연결 상태 | 각 모듈 | 1 |

---

## 6. 가짜 센서 (하드웨어 도착 전)

- 파일: `jetson/fake_sensor.py`
- `get_source(use_fake=True)`가 돌려주는 객체는 진짜든 가짜든 같은 함수를 가진다.
  - `read_line()`: 2.1 형식의 줄 하나 (없으면 `None`)
  - `send(line)`: 2.2 형식의 명령 보내기
- 가짜 센서는 키보드 명령이나 시나리오 파일로 상황을 만든다. 명령 목록은 `python fake_sensor.py --help` 참고.
- 받은 명령은 터미널에 `[LED] green slow`처럼 출력하고 ACK를 돌려준다.

---

## 7. 폴더 구조

```
BoodiBuddy/
├── docs/interface.md        ← 이 문서
├── arduino/boodi/boodi.ino
├── jetson/
│   ├── fake_sensor.py       ← 센서 수신 (가짜/진짜)
│   ├── vision.py            ← YOLO + 음식 인식 상태 머신
│   ├── orchestrator.py      ← LLM 호출 + 검증 + 명령 변환
│   ├── game/                ← 상태, 상점, 교배, 산책 정산
│   └── dashboard/           ← MQTT 대시보드
├── llm/                     ← 데이터셋, Colab 노트북, 평가 스크립트
├── scenarios/               ← 가짜 센서 시나리오 (JSON)
└── benchmarks/              ← 측정 결과
```

---

## 8. 팀 확인 필요

- [ ] 조도 기준값 400이 적당한지 (실제 센서 도착 후 조정)
- [ ] 교내 산책 지점 ID와 이름 (`statue`=상상부기 동상 외 2~3곳)
- [ ] 표정·효과음 목록이 도트 그래픽·부저 작업량에 맞는지
- [ ] 2세대 캐릭터 ID 규칙
- [ ] MQTT 아이디·비밀번호
