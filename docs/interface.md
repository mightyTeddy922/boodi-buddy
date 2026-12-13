# 부디버디 인터페이스 명세 (초안 v0.5)

> **통합본 주의:** 본 문서의 LLM 입력/함수 계약(3~4절)은 보존한다. 문자열 BLE 명령 및 일부 DB/MQTT 예시는 기존 AI 초안이다. 팀 main의 바이너리 시뮬레이터 경로는 [AI 통합 수정본](AI_INTEGRATION_STATUS.md) 및 [BLE 명세](specifications/ble-protocol.md), 기존 DB 명세를 따른다. 실물 프로토콜은 담당자 합의 필요.

> 작성: 장수정 · 검토: 왕혜영, 박종하
> 기준: 세부 기획안 3장(시스템 구성과 통신)·7장(SQLite). 기획안과 다르면 기획안을 따르고 이 문서를 고친다.
> 이 문서에 없는 형식은 쓰지 않는다. 바꿀 때는 이 문서를 먼저 고치고 팀에 알린다.
> v0.5 (12/13): ① LLM 입력 JSON 끝에 판단 힌트 `hint` (3.3, exp03 모델 전용) ② 모델 버전별 시스템 프롬프트 (4.0) ③ 검증기를 규칙 기반 검증·보정 `guard`로 확장 (4.2) ④ 기록 필드 추가 (4.4) ⑤ 실행 예정과 실제 실행(ACK) 결과를 나눠 기록하고, 실행 실패 시 성공 대사를 출력하지 않음 (4.2 9~10). LLM 호출·힌트·검증은 `llm/runtime.py` 하나로 묶었다 (`llm/INTEGRATION.md`).

---

## 1. 전체 흐름

```
[게임기: Nano 33 BLE] --BLE Notify(event·walk)--> [Jetson: Bleak central → 게임 엔진 큐]
        ^                                                   |
        |                                     [YOLO26n 음식 검출] + [Flask POST /api/chat]
        |                                                   v
        |                                     LLM 입력 JSON (3장) → [llama-server :8081]
        |                                                   v
        |                                     [guard] --> 실패 시 규칙대로 (웹 명령은 무동작)
        |                                                   |
        +------------BLE Write(command)--------------------+--> SQLite 저장
                                                            +--> MQTT 발행 → [Pi Mosquitto] → 브라우저(WebSocket 9001)
```

- `USE_FAKE = True`이면 게임기 대신 `fake_sensor.py`의 가짜 장치가 같은 메시지를 만든다.
- 게임기가 준비되면 `USE_FAKE = False`로만 바꾼다. 진짜 쪽은 BLE 이름 `BOODI-12`로 자동 접속한다.

---

## 2. BLE GATT (게임기 ↔ Jetson)

- Nano 33 BLE = GATT peripheral (ArduinoBLE), Jetson = central (Bleak)
- 광고 이름 `BOODI-12`, 서비스 UUID `f3d23000-92bc-45d8-a923-045ddf66a91a`
- 모든 값은 **20바이트 이하 텍스트**. 필드 구분은 쉼표 `,`. 숫자는 정수만.

| Characteristic | UUID | 방향·속성 | 내용 |
|---|---|---|---|
| event | `f3d23001-92bc-45d8-a923-045ddf66a91a` | 게임기 → Jetson / Notify | 온습도, 흔들림, 메뉴 확정, 실행 ACK |
| command | `f3d23002-92bc-45d8-a923-045ddf66a91a` | Jetson → 게임기 / Write(응답 있음) | 애니메이션, LED, 부저, 상태 막대, 캐릭터, 산책 ACK |
| walk | `f3d23003-92bc-45d8-a923-045ddf66a91a` | 게임기 → Jetson / Notify | 산책 요약 분할 전송 |

### 2.1 event (게임기 → Jetson): `seq,타입,값`

`seq`는 0~9999 순번(넘으면 0부터). Jetson은 seq가 건너뛰면 누락으로 기록한다.

| 형식 | 예시 | 보내는 때 |
|---|---|---|
| `seq,E,온도,습도` | `12,E,24,55` | 2초마다 (°C, %) |
| `seq,V` | `13,V` | 흔들림 감지 (1초 안의 중복은 무시) |
| `seq,M,메뉴` | `14,M,feed` | 택트 스위치로 메뉴 확정: `feed` `status` `walk_start` `walk_end` |
| `seq,K,cmd_id` | `15,K,c0042` | 명령 실행 후 실행 ACK |

- 메뉴 이동(조이스틱)은 게임기 안에서만 처리하고 보내지 않는다.
- `M,feed`: Jetson이 음식 인식을 시작한다. `M,status`: Jetson이 상태 막대를 보내고 대시보드에 상태를 표시한다.
- `M,walk_start`·`M,walk_end`: 산책 시작·종료 알림. 산책 중에는 BLE가 끊겨도 게임기가 기록을 보관한다.

### 2.2 command (Jetson → 게임기): `cmd_id,코드,인자`

`cmd_id`는 `c` + 4자리 숫자 (`c0001`~`c9999`, 넘으면 처음부터).

| 형식 | 예시 | 뜻 |
|---|---|---|
| `cmd_id,A,동작` | `c0042,A,eat` | TFT 애니메이션: `idle` `happy` `hungry` `eat` `sleep` `refuse` `play` `walk` |
| `cmd_id,L,색,패턴` | `c0043,L,green,slow` | 3색 LED. 색: `red` `green` `blue` `yellow` `cyan` `purple` `white` `off` / 패턴: `on` `slow` `fast` |
| `cmd_id,S,효과음` | `c0044,S,eat` | 부저: `eat` `happy` `refuse` `warn` `sleep` `walk` `none` |
| `cmd_id,B,포만,행복,체력` | `c0045,B,70,85,60` | 상태 막대 (0~100) |
| `cmd_id,C,캐릭터` | `c0046,C,boogi` | 캐릭터: `boogi` `nyangi` `sangjji` |
| `cmd_id,W,session_id` | `c0047,W,ab12` | 산책 정산 완료 → 게임기가 기록 삭제 |

- 애니메이션: `idle` `hungry` `sleep` `walk`는 반복, `happy` `eat` `refuse` `play`는 한 번 재생 후 게임기가 현재 상태의 반복 동작으로 돌아간다 (산책 중 `walk`, 수면 중 `sleep`, 포만 30 미만 `hungry`, 그 외 `idle`).
- `A,sleep`을 받으면 수면 상태, `A,idle`·`A,hungry`를 받으면 깬 상태로 본다.
- ACK 규칙: Write 응답으로 전달을 확인하고, 실행 ACK(`K,cmd_id`)로 실제 적용을 확인한다. 500ms 안에 실행 ACK가 없으면 같은 cmd_id로 한 번만 재전송한다. 게임기는 마지막 cmd_id 5개를 기억해 같은 ID는 실행하지 않고 ACK만 보낸다.
- 연결이 끊기면 Jetson이 다시 스캔하고 Notify를 재구독한다.

### 2.3 walk (게임기 → Jetson): 산책 요약 분할 전송

| 형식 | 예시 | 뜻 |
|---|---|---|
| `session_id,H,교내분,지점수` | `ab12,H,25,2` | 헤더: GPS로 확인한 교내 유효 시간(분), 방문 지점 수 |
| `session_id,P,번호,지점ID` | `ab12,P,1,statue` | 방문 지점 하나 (번호는 1부터, 지점 ID는 10자 이하) |

- `session_id`: 산책 시작 때 게임기가 만드는 16진수 4자리. 재전송해도 같다.
- 게임기는 `walk_end` 뒤 연결되어 있으면 헤더 → 지점들 순서로 보내고, `W,session_id`를 받을 때까지 3초마다 다시 보낸다.
- Jetson은 헤더와 지점을 모두 모으면 정산·저장(한 트랜잭션)한 뒤 `W,session_id`를 Write한다. 이미 정산한 session_id면 저장 결과만 확인하고 ACK를 다시 보낸다.

---

## 3. LLM 입력 JSON

게임 엔진이 이벤트가 생길 때마다 하나 만든다. 인식 결과와 센서 값은 조회 함수가 아니라 **입력으로** 넣는다.

```json
{
  "event_id": "e0142",
  "event": "food_seen",
  "vision": {"food": "banana", "conf": 0.91, "person": true},
  "env": {"temp": 24, "humidity": 55},
  "shake": false,
  "walk": null,
  "pet": {
    "pet_id": 1,
    "name": "상상부기",
    "character": "boogi",
    "adult": true,
    "traits": {"appetite": 80, "active": 30, "grumpy": 20},
    "likes": ["banana"],
    "dislikes": ["broccoli"],
    "satiety": 30,
    "happiness": 60,
    "energy": 70,
    "intimacy": 55,
    "sleeping": false
  },
  "user": "부기야 이거 먹을래?"
}
```

| 필드 | 값 |
|---|---|
| `event` | `food_seen` `user_command` `shake` `env_change` `walk_return` `tick`(60초 점검) |
| `vision.food` | `banana` `apple` `orange` `broccoli` `carrot` / 인식 실패 `null` / 여러 개 `"multiple"` |
| `walk` | 산책 복귀 때만: `{"session_id": "ab12", "campus_minutes": 25, "places": ["statue", "spot2"], "hp_gain": 40}` (`hp_gain`은 게임 엔진이 3.1 식으로 계산한 실제 증가량) |
| `pet.character` | `boogi`(상상부기) `nyangi`(한성냥이) `sangjji`(상찌) |
| `pet.traits` | 0~100 정수: `appetite`(식탐) `active`(활발함) `grumpy`(까칠함) |
| `pet.energy` | 산책 복귀(`walk_return`) 때는 **정산 전** 체력. 정산 후 값은 게임 엔진이 `energy + hp_gain`으로 저장 |
| `pet.adult` `pet.intimacy` | 유지 여부 미정 (기획안 8.4) |
| `user` | 웹 대시보드 텍스트. 없으면 `null` |

### 3.1 산책 보상 계산 (게임 엔진)

```
회복량 = 교내 유효 시간(분) × 1 + 방문한 교내 지정 지점 수 × 5 + (동상 방문 시 10)
회복량은 한 번에 최대 40, 회복 후 체력은 100을 넘지 않는다 (계수·상한은 잠정값)
예: 교내 25분, 동상 포함 2곳 → 25 + 10 + 10 = 45 → 40 회복
체력이 이미 100이면 회복량은 0이지만, 교내 산책이 있었으면 산책 반응(W1/W2)은 그대로 한다
교내 시간 0분이고 방문 지점도 없을 때만 "산책 기록 없음"(W3)
```

### 3.2 자는 중 음식 인식

- 자는 중에 `food_seen`이 오면 입력의 `pet.sleeping`은 `true` 그대로 LLM에 보낸다.
- 식탐 50 미만이면 LLM은 호출하지 않고(규칙 F1) 펫은 계속 잔다.
- 식탐 50 이상이면 LLM이 F2~F9로 판단한다. 이때 게임 엔진은 결과 명령을 보내기 전에 `A,idle`로 깨우고, 실행 ACK가 온 뒤에 `sleeping = false`로 저장한다. 거절(F5~F7)이나 인식 실패(F2~F4)여도 깬 상태가 된다. 깨우기 ACK가 없으면 잠든 상태 그대로 두고 뒤 명령과 대사를 보내지 않는다.

### 3.3 판단 힌트 `hint` (v0.5, exp03 모델 전용)

작은 LLM이 숫자를 기준값과 비교하다 틀리는 것을 줄이려고, 게임 엔진이 비교 결과(참/거짓)를 입력 JSON **맨 마지막 키** `hint`로 붙인다. 어떤 함수를 부를지, 먹을지 말지는 넣지 않는다. 그 판단은 LLM이 한다.

- 계산은 **`llm/hints.py`의 `build_hints()`만 쓴다.** 학습 데이터도 같은 파일로 만들었으므로 엔진에서 따로 구현하지 않는다.
- 붙이는 위치: LLM 요청 직전. `situation = with_hints(situation)` 또는 `situation["hint"] = build_hints(situation)` (키 순서상 마지막이어야 함)
- 값을 모르면(센서 누락, 음식 인식 실패·여러 개) `null`이다. 정상이라고 가정하지 않는다.
- 힌트를 만들기 전에 입력을 정리한다(`hints.sanitize`): 숫자 모양 문자열은 숫자로, 숫자가 아니거나 NaN·Infinity·불리언·범위 밖 값은 `null`로 바꾼다. 범위: 포만·행복·체력·친밀도·습도·성격 0~100, 신뢰도 0~1, 온도 -40~85℃, 산책 시간 0~1440분, 회복량 0~40. 좋아함·싫어함 목록이 문자열 목록이 아니면 `null`, 등록되지 않은 음식 이름은 입력 문제로 기록한다. 정상 입력은 바뀌지 않는다. 바꾼 값은 입력 JSON에도 반영되므로 원래 수치와 힌트가 어긋나지 않는다.
- 기준값은 `llm/thresholds.py` 한 곳에서 관리한다(학습 데이터를 만든 `rules.py`와 같은지 자동 확인).
- 자는지 여부는 이미 `pet.sleeping`에 있으므로 힌트에 넣지 않는다.

| 이벤트 | 힌트 (기준) |
|---|---|
| `food_seen` | `low_conf`(신뢰도 < 0.5), `liked_food`, `disliked_food`, `full_for_food`(포만 ≥ 60 + 식탐×0.5, 좋아하는 음식 +10), `hot`(온도 ≥ 30), `wake_to_eat`(식탐 ≥ 50), `low_appetite_for_heat`(식탐 < 70). 음식이 `null`·`multiple`이면 앞의 넷은 `null` |
| `env_change` | `hot`(온도 ≥ 30), `humid`(습도 ≥ 70), `cold`(온도 ≤ 15) |
| `tick` | `hungry`(포만 < 30), `tired`(체력 < 20), `unhappy`(행복 < 30) |
| `shake` | `tired`, `hot`, `high_activity`(활발함 ≥ 60), `high_grumpiness`(까칠함 ≥ 60) |
| `user_command` | `tired`, `high_grumpiness` |
| `walk_return` | `valid_walk`(교내 시간 > 0 또는 방문 지점 있음), `visited_statue`, `recovered_energy`(`hp_gain` > 0) |

예 (`food_seen`, 상상부기, 바나나, 신뢰도 0.79, 18℃, 포만 26):
```json
"hint": {"low_conf": false, "liked_food": true, "disliked_food": false, "full_for_food": false,
         "hot": false, "wake_to_eat": true, "low_appetite_for_heat": false}
```

---

## 4. LLM 함수 (Function Calling)

### 4.0 모델 버전과 시스템 프롬프트 (v0.5)

| 모델 | 시스템 프롬프트 파일 | `hint` | GGUF 이름 (Jetson `models/`) | llama-server `--alias` |
|---|---|---|---|---|
| exp01 | `llm/system_prompt_exp01.txt` (한 문장) | 안 붙임 | `qwen3_0.6b_exp01-Q8_0.gguf` | `boodi-exp01` |
| exp03 | `llm/system_prompt_exp03.txt` (힌트 뜻, 이벤트별 판단 순서, 출력 규칙, 말투) | 붙임 | `qwen3_0.6b_exp03-Q8_0.gguf` | `boodi-exp03` |

- 학습 때와 똑같은 문장을 써야 하므로 프롬프트는 파일에서 읽는다. 버전은 `llm/models.json`의 `active` 하나로 정하고, 프롬프트·힌트 사용·모델 파일이 함께 바뀐다.
- 서버에 뜬 모델이 설정과 같은지 `LLMRuntime.verify_server()`로 확인한다 (`--alias` 이름 또는 GGUF 파일명 비교).

LLM은 아래 4개만 호출한다. 체력 회복량과 확률은 LLM이 아니라 게임 코드가 계산한다.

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
    "description": "도트 애니메이션, LED, 효과음으로 감정을 표현한다 (거절, 투정, 기쁨, 놀기 등)",
    "parameters": {"type": "object", "properties": {
      "emotion": {"type": "string", "enum": ["happy", "refuse", "play", "hungry", "idle"]},
      "led": {"type": "string", "enum": ["red", "green", "blue", "yellow", "cyan", "purple", "white", "off"]},
      "pattern": {"type": "string", "enum": ["on", "slow", "fast"]},
      "sound": {"type": "string", "enum": ["happy", "refuse", "warn", "none"]}
    }, "required": ["emotion", "led", "pattern", "sound"]}}},
  {"type": "function", "function": {
    "name": "set_sleep",
    "description": "잠들거나 깬다 ('이제 자자', '일어나')",
    "parameters": {"type": "object", "properties": {
      "on": {"type": "boolean"}
    }, "required": ["on"]}}},
  {"type": "function", "function": {
    "name": "get_status",
    "description": "현재 상태를 말한다. '기분 어때?' 같은 질문에만 쓴다",
    "parameters": {"type": "object", "properties": {}}}}
]
```

`react.emotion` 값은 도트 애니메이션 동작 이름과 같다. 먹기·잠자기·걷기는 각각 `feed`, `set_sleep`, 산책 메뉴에서 나온다.

### 4.1 LLM 출력
- 함수 호출 0개 또는 1개 + 한국어 보고 문장 1~2문장
- 잡담(예: "오늘 시험 망했어")은 함수 호출 없이 문장만. 자는 중이면 잠꼬대로 답한다
- 정기 점검에서 할 일이 없거나 자는 중(T1, T5)이면 함수도 대사도 없다(빈 문자열). 게임 엔진은 아무것도 하지 않는다
- 보고 문장은 SQLite에 저장하고 MQTT `boodi/chat/out`으로 웹 대시보드에 띄운다 (TFT는 한글 불가)

### 4.2 검증·보정 (`llm/guard.py`, v0.5)

LLM이 함수를 고르는 구조는 그대로 두고, 고른 결과가 게임 규칙에 어긋날 때만 고친다. 순서:
1. **입력 검사**: `rules.decide()`가 읽는 값 전체(모든 이벤트에서 `pet.sleeping`·`pet.traits`·`env.temp`·`env.humidity`, 이벤트별 추가 값)가 없거나 비정상(3.3)이면 판단하지 않고 상태를 바꾸지 않는다 (`executed_call = null`, 대사 없음, `fallback`). 산책은 방문 지점이 등록된 지점(`statue`, `spot2`, `spot3`)인지, `hp_gain`이 산책 기록·정산 전 체력으로 계산한 값과 같은지도 본다(정산은 엔진이 하고 guard는 확인만). 예상하지 못한 오류도 같은 방식으로 처리하고 사유를 남긴다.
2. **응답 형식 검사**: 함수 이름·인자 enum·자료형·호출 개수(0~1개), 서버 오류·출력 잘림.
3. **이벤트별 허용 함수**
   | 이벤트 | 허용 |
   |---|---|
   | `food_seen` | `feed`, `react`, 호출 없음 |
   | `user_command` | `set_sleep`, `react`, `get_status`, 호출 없음 |
   | `env_change`, `walk_return` | `react`, 호출 없음 |
   | `tick`, `shake` | `react`, `set_sleep`, 호출 없음 |
4. **규칙 비교** (`food_seen`·`env_change`·`tick`·`shake`·`walk_return`): 학습 정답을 만든 `rules.py`의 `decide()`로 규칙 번호와 기대 함수를 구한다. 모델과 다르면 기대 함수로 바꾼다. 잘못된 함수, 틀린 인자, 호출 누락, 불필요한 호출, 여러 개 호출, 인식과 다른 `feed` 음식이 모두 여기서 고쳐진다. 우선순위도 `decide()`의 순서를 따른다 (예: 정기 점검에서 배고픔과 피곤함이 같이 맞으면 배고픔 반응).
5. **`user_command`**: 사용자 의도는 코드가 알 수 없으므로 `decide()`를 쓰지 않고 다른 행동으로 바꾸지 않는다. 아래 명백한 위반만 막는다.
   - `feed`(카메라 인식 없음) → 호출 제거
   - 자는데 `set_sleep(true)`, 깨어 있는데 `set_sleep(false)` → 호출 제거
   - 자는 중 `react` → 호출 제거
   - 체력 < 20인데 놀기 → `react(refuse, blue, slow, none)`
   - 놀기·칭찬의 인자 오류 → 정해진 인자로
   - 그 밖의 `react` 조합 → 호출 제거
   - 형식이 깨졌거나 서버 오류로 의도를 알 수 없으면 **아무것도 하지 않는다** (자는 중 idle 반응도 내지 않음)
   - 함수를 고치거나 빼거나 넣었으면 모델의 원래 대사는 쓰지 않는다 (실행할 함수에 맞는 대사, 함수가 없으면 무응답)
6. **대사 보정** (키워드·정규식 방식이라 명백한 모순만 잡는다. 문장 의미 전체를 이해하지는 않는다): 함수가 맞아도 대사가 어긋나면 바꾼다. 어긋남의 기준은 다음과 같다.
   - 다른 캐릭터 어미, 인식과 다른 음식 이름
   - 먹으면서 거절하는 말, 먹지 않는데 '먹을게'
   - 재우면서 '놀자!', 깨우거나 놀면서 '잘게'
   - 상태 수치를 항목별로 비교해 틀림 (포만감·행복도·체력이 서로 바뀐 것도 잡음), 산책 회복량·시간 틀림
   - 실제 상황과 반대인 표현 (9℃인데 '더워', 포만 84인데 '배고파' 등, 부정형 제외)
   - 자는 중인데 잠꼬대가 아님, 규칙과 반대인 어미 기분, 대사가 필요 없는 규칙(T1·T5)인데 대사가 있음 함수를 바꾸거나 넣거나 뺐을 때는 그 규칙의 검수 대사(`llm/fallback_lines.json`, Dataset v3 Final train 대사, 수치는 실제 값으로 치환)를 쓴다. 실제 상황과 어긋나는 표현이 든 문장은 고르지 않는다. 상태 질문(U5)은 문장을 재활용하지 않고 실제 수치와 맞는 상태 설명만 붙여 만든다. LLM을 다시 부르지 않는다.
7. **서버 오류·시간 초과·출력 잘림**: 규칙 이벤트는 규칙대로 실행하고, `user_command`는 아무것도 하지 않는다 (`fallback`).
8. 같은 `event_id` 중복 실행 방지는 **엔진의 SQLite 정책**을 따른다. `runtime`의 메모리 중복 방지는 기본으로 꺼져 있다.
9. **자는 중 음식 인식**: `wake_before = true`이면 엔진은 명령을 보내기 전에 `A,idle`로 깨우고, 실행 ACK가 온 뒤에만 `sleeping = false`로 저장한다. 깨우기에 실패하면 뒤 명령과 대사를 보내지 않는다 (3.2와 같음).
10. guard의 결과는 '무엇을 실행할지' 결정이다 (실행 예정). 실제 실행은 `runtime.execute()`가 깨우기 → 함수 순서로 하며 BLE 실행 ACK로 성공 여부를 기록한다. 하나라도 실패하면 성공을 뜻하는 대사는 출력하지 않는다. 포만감 같은 상태는 ACK가 온 뒤에만 바꾼다 (기획안 3.4).
11. 상태 질문(`get_status`)은 포만감·행복도·체력이 모두 있어야 실행한다. 대사의 수치는 소수점까지 통째로 비교한다 ('11.9점' ≠ 11).
12. 함수 호출 태그가 남는 출력(종료 태그만, 정상 호출 뒤 태그 추가)은 파싱 오류로 본다.

`validation_status`: `accepted`(그대로 실행, 함수 있음), `no_call`(함수 없음이 맞음), `corrected`(함수·인자·대사를 고침), `fallback`(입력 오류·서버 오류·형식 오류로 대체).

### 4.3 함수 → BLE 명령 변환 (게임 엔진)

| 함수 | 보내는 명령 |
|---|---|
| `feed(banana)` | `A,eat` → `L,green,on` → `S,eat` → `B,…` |
| `react(e, c, p, s)` | `A,e` → `L,c,p` → `S,s` (s가 none이면 생략) |
| `set_sleep(true)` | `A,sleep` → `L,off,on` → `S,sleep` |
| `set_sleep(false)` | `A,idle`(포만 30 미만이면 `A,hungry`) → `L,white,slow` |
| `get_status()` | `B,…` (보고 문장으로 상태 설명) |
| 산책 정산 후 | `B,…` → `S,walk` → `A,happy` → `W,session_id` |

### 4.4 판단 기록 (v0.5, SQLite `game_events`에 추가할 열)

`runtime.ask()`로 실행 계획을 받은 뒤 `runtime.execute()`로 ACK 결과를 반영하고 기록한다. 기존 `function_name`·`function_args_json`은 `execution_results.call == "acked"`인 경우에만 `executed_call`의 이름·인자를 저장하며 그 외에는 null로 둔다. `validation_status`는 Guard 결과를 유지한다. `report_text`에는 `executed_text`가 아닌 `output_text`를 저장한다 (실행 실패·무응답이면 빈 문자열). 실행 예정 함수·대사는 `executed_call_json`·`executed_text`로 별도 보존한다.

| 필드 | 뜻 |
|---|---|
| `model_version` | exp01 / exp03 |
| `predicted_call`, `predicted_text` | 모델이 원래 낸 함수 목록·대사 (모델 정확도는 이것으로만 계산) |
| `executed_call`, `executed_text` | 검증 후 실행 **예정** 함수와, 실행이 모두 성공했을 때 보여 줄 대사 |
| `validation_status`, `correction_reason` | 4.2의 상태와 사유 목록 |
| `expected_rule` | 규칙으로 확인 가능한 이벤트의 규칙 번호 (`user_command`는 null) |
| `input_issues` | 비정상 입력 목록 |
| `wake_before` | 명령 전에 깨워야 하는지 |
| `latency_ms` | LLM 요청부터 응답까지 시간 |
| `planned_actions` | 실행 예정 순서 (`wake`, `call`) |
| `execution_status` | 실행할 것이 있으면 `pending` → `execute()`가 `acked`/`failed`로 갱신, 없으면 `none` |
| `execution_results` | 단계별 결과 `{"wake": acked/failed, "call": acked/failed/skipped}` (예정에 없으면 null) |
| `output_text` | ACK 확인 후 출력할 대사 (실행 실패·무응답이면 빈 문자열). `report_text`와 MQTT 발행에 사용. |

---

## 5. Flask HTTP API (Jetson :5000)

| 메서드·경로 | 요청 | 응답 |
|---|---|---|
| `GET /` | 대시보드 접속 | HTML 화면 |
| `GET /api/state` | 첫 접속·재접속 상태 조회 | 펫 상태, 온습도, 최근 음식 인식, 연결 상태 |
| `GET /api/history` | `limit` (기본 20) | 최근 행동 보고와 정산된 산책 기록(교내 시간, 장소명, 회복량) |
| `POST /api/chat` | JSON: `request_id`, `text` | 202 접수 및 `request_id`. 게임 큐에 넣을 수 없으면 503 |
| `GET /api/chat/{request_id}` | WebSocket 응답 누락 시 조회 | 202 처리 중, 200 완료(`text`, `event_id`), 404 알 수 없는 요청 |

- 게임 엔진은 같은 `request_id`의 중복 실행을 막고 결과를 SQLite에 저장한다.

---

## 6. MQTT 토픽 (웹 화면 표시 전용)

- 브로커: Raspberry Pi 4의 Mosquitto. Jetson은 TCP `1883`에 발행(`boodi_jetson`, 쓰기 권한), 브라우저는 WebSocket `ws://<Pi IP>:9001/mqtt`로 구독(`boodi_web`, 읽기 전용)
- 브로커가 끊겨도 게임기 제어(BLE)와 HTTP 조회는 계속 동작해야 한다.

| 토픽 | 주요 필드 | QoS / Retain |
|---|---|---|
| `boodi/sensor/env` | `temp`, `humidity` | 0 / OFF |
| `boodi/ai/vision` | `food`, `conf`, `latency_ms` | 0 / OFF |
| `boodi/pet/state` | `pet_id`, `name`, `satiety`, `happiness`, `energy`, `sleeping` | 1 / ON |
| `boodi/event/walk` | `session_id`, `campus_minutes`, `place_ids`, `hp_gain` | 1 / OFF |
| `boodi/chat/out` | `event_id`, `text`, `request_id`(명령 응답에만) | 1 / OFF |
| `boodi/system/status` | `online`, `arduino_connected` | 1 / ON |

---

## 7. 가짜 게임기 (부품 연결 전)

- 파일: `jetson/fake_sensor.py`
- `get_source(use_fake=True)`가 돌려주는 객체는 진짜(BLE)든 가짜든 같은 함수를 가진다.
  - `read(timeout)`: `("event", "12,E,24,55")` 또는 `("walk", "ab12,H,25,2")`, 없으면 `None`
  - `send(line)`: 2.2 형식의 명령 보내기 (20바이트 넘으면 오류)
- 키보드 명령이나 시나리오 파일로 상황을 만든다. 명령 목록은 `python fake_sensor.py` 실행 후 `help`.
- 받은 명령은 터미널에 `[LED] green slow`처럼 출력하고 실행 ACK를 돌려준다.
- 진짜 게임기 테스트: `python fake_sensor.py --real --demo-cmds` (`pip install bleak`)

---

## 8. 폴더 구조

```
boodi-buddy/
├── docs/interface.md            ← 이 문서
├── arduino/boodi/
│   ├── boodi.ino                ← 게임기 펌웨어 (BLE peripheral)
│   └── boodi_sprites.h          ← 도트 프레임 (자동 생성)
├── tools/make_sprites.py        ← 스프라이트 .rgb565le → boodi_sprites.h 변환
├── jetson/
│   ├── fake_sensor.py           ← 게임기 연결 (가짜 / BLE)
│   ├── vision.py                ← YOLO26n + 음식 인식 상태 머신
│   ├── orchestrator.py          ← LLM 호출 + 검증 + 명령 변환
│   ├── game/                    ← 상태, 산책 정산, SQLite (기획안 7장)
│   └── dashboard/               ← Flask 웹 대시보드 + MQTT 발행
├── llm/                         ← 데이터셋, Colab 노트북, 평가 결과
│   ├── runtime.py               ← LLM 호출 입구 (힌트·요청·응답·검증)
│   ├── hints.py  thresholds.py  ← 판단 힌트·입력 정리·기준값 (엔진과 학습 데이터가 같이 씀)
│   ├── guard.py                 ← 검증·보정, fallback_lines.json (검수 대사 풀)
│   └── models.json  system_prompt_exp01.txt  system_prompt_exp03.txt  llm_tools.json
├── scenarios/                   ← 가짜 게임기 시나리오 (JSON)
└── benchmarks/                  ← 측정 결과
```

---

## 9. 팀 확인 필요 (기획안 8.4와 같이 관리)

- [ ] 캠퍼스 경계 좌표, 동상 외 교내 지점 2~3곳의 ID·좌표·반경
- [ ] 산책 회복식 계수와 상한 (×1, ×5, 보너스 10, 최대 40)
- [ ] 파인튜닝 데이터 약 670건 유지 여부
- [ ] 흔들림 임계값(현재 0.7g)과 재감지 간격(1초)
- [ ] 택트 스위치 디바운싱 시간(현재 30ms)과 LCD 메뉴 순서(현재 FEED → WALK → STATUS)
- [ ] `adult`, `intimacy` 유지 여부 (PARTS·티어는 도트 애니메이션 방식이라 명세에서 뺌)
- [ ] MQTT 계정 비밀번호, Pi·Jetson IP
