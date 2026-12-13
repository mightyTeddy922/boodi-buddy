# LLM 통합 가이드 (게임·통합 담당용)

팀 main 기준 선택형 연결 코드는 `jetson/ai_bridge.py`에 있다. **[AI 통합 수정본](../docs/AI_INTEGRATION_STATUS.md)을 먼저 읽는다.** 아래의 문자열 BLE/추가 DB 열 예시는 기존 AI 초안으로, 바이너리 시뮬레이터 및 팀 DB에 그대로 적용하지 않는다. 실제 BLE 전송/이벤트 큐는 아직 연결되지 않았다. 모델 실행(5절)은 그대로 사용한다.

## 1. 쓰는 파일 (모두 `llm/` 안)

| 파일 | 역할 |
|---|---|
| `runtime.py` | **엔진이 부르는 입구.** 힌트 붙이기 → llama-server 요청 → 응답 읽기 → 검증·보정을 한 번에 |
| `models.json` | 모델 버전 설정. `active`로 프롬프트·힌트·기대 모델을 선택 (실제 서버 모델은 5절에 따라 별도로 교체) |
| `system_prompt_exp01.txt`, `system_prompt_exp03.txt` | 학습 때와 같은 시스템 프롬프트 (수정 금지) |
| `llm_tools.json` | 함수 4개 정의 (학습 데이터와 동일) |
| `hints.py`, `thresholds.py` | 입력 정리·판단 힌트·기준값 |
| `guard.py`, `fallback_lines.json` | 검증·보정, 보정할 때 쓰는 검수 대사 |
| `data_gen/rules.py` | 판단 규칙 (guard가 사용, 수정 금지) |

Python 경로: 저장소 루트(`boodi-buddy/`)에서 실행하면 `from llm.runtime import LLMRuntime`로 쓸 수 있다. 추가로 설치할 것은 `requests`뿐이다.

## 2. orchestrator.py에 넣는 코드

```python
from llm.runtime import LLMRuntime, execute

llm = LLMRuntime()                    # models.json의 active 버전 (기본 exp01)
llm.ensure_server()                   # 시작할 때: 서버 모델이 설정과 다르면 RuntimeError → 엔진을 멈추고 모델·설정을 맞춘다

def on_event(situation):              # situation: interface.md 3장 상황 JSON (hint는 붙이지 않음)
    if already_processed(situation["event_id"]):     # 기존 SQLite 중복 실행 방지 정책 그대로 (먼저 확인)
        return
    rec = llm.ask(situation)                         # '무엇을 실행할지' 결정 (아직 아무것도 보내지 않음)
    text = execute(rec, send_wake, send_call)        # 깨우기 → 함수 순서로 실제 실행 (아래 두 함수는 엔진이 구현)
    if text:                                         # 실행이 모두 ACK로 확인됐을 때만 대사가 나온다
        save_and_publish_chat(situation["event_id"], text)   # SQLite + MQTT boodi/chat/out
    save_event_record(situation, rec)                # 4절 기록 (실행 예정·실제 결과 모두)

def send_wake():                      # rec["wake_before"]일 때만 불림 (자는 중 음식 인식, 식탐 50 이상)
    ok = ble_send_and_wait_ack("A,idle")             # 실행 ACK(K,cmd_id)까지 기다려 True/False (interface 2장 재전송 규칙 그대로)
    if ok:
        pet.sleeping = False; save_pet()             # 깨우기 ACK가 온 뒤에만 sleeping=false
    return ok

def send_call(call):                  # rec["executed_call"]일 때만 불림
    ok = all(ble_send_and_wait_ack(cmd) for cmd in to_ble_commands(call))   # interface 4.3 변환표
    if ok:
        apply_state_change(call)                     # 포만감 등은 ACK가 온 뒤에만 바꿈 (기획안 3.4)
    return ok
```

`execute()`가 지키는 것 (자체 테스트로 확인):
- 깨우기에 실패하면 함수 명령을 보내지 않는다 (`execution_results.call = "skipped"`). 잠든 상태 그대로다.
- 깨우기나 함수 실행이 하나라도 실패하면 대사를 출력하지 않는다 (`output_text = ""`). "냠냠 맛있어" 같은 성공 대사가 실제로 먹지 않았는데 나가지 않게 한다.
- 함수 없이 깨우기만 하는 경우(자는 중 음식 인식 후 거절·인식 실패)도 실행할 것이 있으므로 `pending`이고, 깨우기 ACK를 확인한다.
- 실행할 것이 없으면(대사만 있는 경우) 대사를 그대로 출력하고 `execution_status = "none"`.
- `send_wake`/`send_call`이 예외를 내면 실패로 기록한다 (`execution_error`).
- **엔진 쪽에서 구현할 것**: `ble_send_and_wait_ack`(실행 ACK 대기·재전송), `to_ble_commands`(4.3 변환표), ACK 뒤 상태 저장. 이 부분은 엔진 소스가 필요해 여기서는 테스트용 가짜 함수로만 확인했다.
- 실행 실패를 웹에 알리고 싶으면 `rec["execution_status"] == "failed"`일 때 캐릭터 대사가 아닌 시스템 문구(예: "기기 응답 없음")를 따로 띄운다. 캐릭터 대사로 성공을 말하지는 않는다.

- 중복 실행 방지는 엔진의 기존 SQLite 정책이 먼저다. 엔진에 그런 확인이 아직 없을 때만 `LLMRuntime(dedupe=True)`를 쓴다.
- 서버 모델 확인(`ensure_server`)을 하지 않으면 첫 `ask()`가 대신 확인하고, 다르면 RuntimeError를 낸다. 경고만 하고 넘어가지 않는다.
- 서버가 꺼지거나 시간이 초과돼도(30초) 예외를 던지지 않는다. 규칙 이벤트는 규칙대로 실행하고, 웹 명령은 의도를 알 수 없으니 **아무것도 하지 않는다** (자는 중 idle 반응도 없음).
- `ask()`는 `None`처럼 객체가 아닌 입력은 서버에 보내지 않고 처리한다 (단, 서버 모델 불일치는 의도적으로 RuntimeError를 낸다). 입력이 비정상이면 `executed_call = None`, `fallback`과 사유가 돌아온다.
- 상태 질문(`get_status`)인데 포만감·행복도·체력 중 하나라도 없거나 비정상이면 실행하지 않는다 (`fallback`).
- 모델 출력에 함수 호출 태그가 남으면(종료 태그만 있음, 정상 호출 뒤 태그 추가) 파싱 오류(`stray_tool_tag`)로 보고 guard가 처리한다.
- 기존에 만든 검증 코드(interface 4.2 v0.4)가 있다면 `executed_call`에는 다시 적용하지 않아도 된다. guard가 같은 검사를 포함한다.

## 3. `ask()` 반환값

```json
{
  "event_id": "e0142", "event": "food_seen", "model_version": "exp01",
  "predicted_call": [{"name": "react", "arguments": {...}}], "predicted_text": "모델 원래 대사",
  "executed_call": {"name": "feed", "arguments": {"food": "banana"}},
  "executed_text": "실행이 모두 성공하면 보여 줄 대사 (빈 문자열이면 표시 안 함)",
  "validation_status": "accepted | no_call | corrected | fallback",
  "correction_reason": ["wrong_function"], "expected_rule": "F8",
  "input_issues": [], "wake_before": true, "latency_ms": 812,
  "planned_actions": ["wake", "call"],
  "execution_status": "pending",
  "execution_results": {"wake": null, "call": null},
  "output_text": null
}
```

- `executed_call`, `wake_before`, `planned_actions`: 실행 **예정** (guard의 결정). 실제로 실행됐다는 뜻이 아니다.
- `execution_status`, `execution_results`, `output_text`: 실제 실행 **결과**. `execute()`가 채운다.

| `execution_status` | 뜻 |
|---|---|
| `none` | 실행할 것 없음 (대사만 또는 무응답) |
| `pending` | 실행할 것 있음, 아직 실행 전 |
| `acked` | 예정한 것 모두 실행 ACK 확인 |
| `failed` | 하나 이상 실패 (깨우기 실패면 함수는 `skipped`) |

## 4. 기록 (SQLite `game_events`)

`execute()` 이후 기록한다. 기존 열은 다음과 같이 채운다.
- `function_name`, `function_args_json` ← `execution_results.call == "acked"`인 경우에만 `executed_call.name`, `executed_call.arguments`를 저장하고, 그 외에는 null (실행 예정은 별도로 기록).
- `validation_status` ← 그대로 (Guard의 판단 결과이며 실행 성공 여부와 별개).
- `report_text` ← `output_text` (실행 실패 또는 무응답이면 빈 문자열).

추가 열(`TEXT`, JSON은 문자열로): `model_version`, `predicted_call_json`, `predicted_text`, `correction_reason_json`, `expected_rule`, `input_issues_json`, `latency_ms`(INTEGER), `planned_actions_json`, `executed_call_json`, `executed_text`, `execution_status`(`acked`/`failed`/`none`), `execution_results_json`, `output_text`.
- `executed_call_json`과 `executed_text`는 실행 예정 값이다. `output_text`는 ACK 확인 후 출력할 대사이며, SQLite `report_text`와 MQTT 발행에 이 값만 사용한다. 실제 MQTT 전달 성공 여부는 엔진에서 별도로 확인한다.
- 일부 BLE 명령만 성공한 경우에도 전체 함수는 `failed`로 기록한다. 이미 적용된 하드웨어 동작이 자동 복구된다는 뜻은 아니다.

**모델 정확도는 `predicted_*`로만 계산한다.** `executed_*`는 guard를 거친 실행 예정 결과이며 실제 실행 성공 여부는 `execution_results`로 확인한다.

## 5. 모델 바꾸기 (exp01 ↔ exp03)

1. Jetson에 두 모델을 다른 이름으로 둔다 (드라이브의 파일 이름은 둘 다 `qwen3_0.6b-Q8_0.gguf`라서 받을 때 이름을 바꾼다).
   ```
   ~/boodi-buddy/models/qwen3_0.6b_exp01-Q8_0.gguf   ← boodi_llm/qwen3_0.6b/v3_final_exp01/gguf/
   ~/boodi-buddy/models/qwen3_0.6b_exp03-Q8_0.gguf   ← boodi_llm/qwen3_0.6b/v3_hint_exp03/gguf/
   ```
2. llama-server를 그 모델과 별칭으로 실행한다 (`<v>` = exp01 또는 exp03).
   ```bash
   ~/llama.cpp/build/bin/llama-server -m ~/boodi-buddy/models/qwen3_0.6b_<v>-Q8_0.gguf --alias boodi-<v> \
     --jinja -c 4096 --host 0.0.0.0 --port 8081 -ngl 99 --chat-template-kwargs '{"enable_thinking": false}'
   ```
3. `llm/models.json`의 `"active"`를 같은 버전으로 바꾸고 엔진을 다시 시작한다. `verify_server()`가 `True`인지 확인한다.

**모델과 설정은 반드시 짝을 맞춘다.** exp03 모델에 exp01 설정(힌트 없음, 짧은 프롬프트)으로 보내면 학습 때와 입력이 달라져 정확도가 떨어진다. 그 반대도 같다. exp03에 문제가 있으면 1~3을 exp01로 되돌리면 된다.

## 6. 확인 방법 (Jetson 없이도 가능)

```bash
python3 llm/tests/test_guard.py      # guard 자체 테스트 (정답 3,000건 불변, 오류 주입 23종, 비정상 입력 14종,
                                     #   대체 대사 1,500건 전수, 대사 규칙 6종, ACK·입력·파싱 24종, 서버 모델 불일치)
```
