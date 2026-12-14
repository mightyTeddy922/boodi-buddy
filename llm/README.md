# 부디버디 LLM 파트 정리 (담당: 장수정)

현재 배포 모델은 **Qwen3 0.6B exp04 Q8_0**이다. [학습·변환 노트북과 입력 준비](colab/README.md), [Jetson 평가 결과](../jetson/analysis/README.md#exp04)를 참고한다.

초기 Function Calling 모델은 **Qwen3 0.6B + LoRA**로 정했다. 데이터셋 v3 Final(1,500건)로 학습했고, 실험 이름은 `v3_final_exp01`이다.

이 문서는 두 가지를 정리한다.
1. GitHub에 올릴 파일
2. 통합 단계에서 반드시 써야 하는 파일과 넣는 위치·방법 (③ 통합 담당용)

| 항목 | 값 |
|---|---|
| 모델 | Qwen/Qwen3-0.6B + LoRA (r16, alpha 32), GGUF **Q8_0** 배포 |
| val 함수 호출 완전 일치율 | 0.486 (FunctionGemma 270M: 0.405) |
| test 튜닝 전 → 후 | 완전 일치율 0.317 → 0.512, 함수명 정확도 0.317 → 0.650, 인자 정확도 0.000 → 0.500 |
| 배포 형식 | llama.cpp `llama-server` (OpenAI 호환 API, `--jinja`) |

자세한 실험 기록은 구글 문서 `장수정_작업일지` 7장에 있다.

> **12/13 변경:** ① exp03 학습 준비 완료 (실제 완료 여부는 Colab 확인) (판단 힌트 + 규칙을 담은 시스템 프롬프트). val에서 exp01보다 좋으면 바꾸고 아니면 exp01 유지. ② 어느 모델이든 **규칙 기반 검증·보정(guard)** 을 함께 쓴다. ③ LLM 호출·힌트·검증을 `llm/runtime.py` 하나로 묶었다. **통합은 2장 대신 [`INTEGRATION.md`](INTEGRATION.md)를 따른다.** 2장은 모델 실행 정보로만 참고한다.

---

## 1. GitHub에 올릴 파일

```
boodi-buddy/
├── docs/
│   └── interface.md                      ← v0.5 (이미 있으면 최신본으로 덮어쓰기)
└── llm/
    ├── README.md                         ← 이 문서
    ├── INTEGRATION.md                    ← 통합 가이드 (엔진 담당용)
    ├── runtime.py                        ← LLM 호출 입구 (힌트·요청·응답·검증) + execute() (ACK 확인 후 대사)
    ├── guard.py                          ← 규칙 기반 검증·보정
    ├── fallback_lines.json               ← 보정 때 쓰는 검수 대사 (train 분할에서)
    ├── hints.py                          ← 입력 정리·판단 힌트 (엔진·학습 데이터 공용)
    ├── thresholds.py                     ← 기준값 한 곳 (rules.py와 같은지 자동 확인)
    ├── models.json                       ← 모델 버전 설정 (active)
    ├── system_prompt_exp01.txt           ← exp01 시스템 프롬프트
    ├── system_prompt_exp03.txt           ← exp03 시스템 프롬프트 (힌트 뜻·판단 순서·출력 규칙)
    ├── llm_tools.json                    ← 함수 4개 정의
    ├── tests/test_guard.py               ← guard 자체 테스트
    ├── eval/evaluate_system.py           ← 모델 단독 vs 모델+guard 평가 (예측 CSV로)
    ├── data_gen/                         ← 데이터 생성·검사 코드 (v3 최종본 폴더에서)
    │   ├── rules.py                      ← 판단 규칙표 v1.1 (decide 함수)
    │   ├── phrases.py                    ← 대사 문장 풀
    │   ├── generate.py                   ← 입력 JSON·정답 생성 (seed 12, 1,500건)
    │   ├── check.py                      ← 자동 검사
    │   ├── split.py                      ← train/val/test 분할
    │   ├── apply_review.py               ← 검수한 대사를 ID 기준으로 덮어쓰기
    │   ├── add_hints.py                  ← data → data_hint 변환·검증 (exp03)
    │   └── build_fallback_lines.py       ← fallback_lines.json 만들기
    ├── data/                             ← 최종 데이터 (v3 최종본 폴더에서)
    │   ├── README.md                     ← v3 최종본 폴더의 README (데이터 재현 방법)
    │   ├── dataset.jsonl                 ← 전체 1,500건
    │   ├── train.jsonl                   ← 1,013건
    │   ├── val.jsonl                     ← 247건
    │   ├── test.jsonl                    ← 240건
    │   ├── dataset_review_v3_final.csv   ← apply_review.py 입력 (재현에 필요)
    │   └── dialogue_changes_v3_final.csv ← 직접 고친 대사 760건 기록
    ├── data_hint/                        ← exp03 데이터 (data에 hint와 exp03 프롬프트만 반영, 정답·대사·분할 동일)
    │   ├── dataset.jsonl  train.jsonl  val.jsonl  test.jsonl
    │   └── hint_report.json              ← 건수·해시
    ├── colab/                            ← 학습·평가·변환 소스와 재현 절차
    │   ├── boodi_finetune_qwen3.ipynb
    │   ├── boodi_finetune_functiongemma.ipynb
    │   ├── boodi_finetune_qwen3_hint.ipynb   ← exp03
    │   ├── Boodi_Colab.ipynb                ← exp03 캐릭터 반응 확인
    │   ├── exp04/                           ← 추가 학습, CPU 변환, 보고 입력 예제
    │   └── README.md                        ← 파일별 용도와 실행 설정
    └── results/                          ← 두 계정 드라이브 boodi_llm/<모델>/v3_final_exp01/ 에서
        ├── qwen3/
        │   ├── summary.json              ← 전체 지표·학습 설정·버전
        │   ├── epoch_eval.json           ← epoch별 val 완전 일치율
        │   ├── train_log.json
        │   ├── config.json
        │   ├── pred_before_val.csv  pred_after_val.csv
        │   ├── pred_before_test.csv pred_after_test.csv
        │   └── server_Q8_0_rules41.csv  server_Q4_K_M_rules41.csv
        ├── functiongemma/                ← 위와 같은 파일 (test 파일은 없음)
        └── qwen3_exp03/                  ← 드라이브 boodi_llm/qwen3_0.6b/v3_hint_exp03/ 에서
```

**주의**
- 데이터와 `data_gen/` 코드는 **v3 최종본 폴더**(`BoodiBuddy_dataset_v3_final`)에서 가져온다. 다른 곳에 있는 데이터는 대사를 검수하기 전 버전일 수 있다. 데이터 파일 SHA-256 앞자리는 train `d57f59f4ae1b`, val `541d91a99cf8`, test `87e65c8d7c5b`이다.
- 노트북은 Colab에서 `파일 → 다운로드 → .ipynb 다운로드`로 받는다. 직접 고친 셀을 대조하고 실행 출력, 토큰과 세션 정보는 제외한다.
- exp02 등 다른 실험을 쓰게 되면 `results/`에 그 실험 폴더를 추가하고, 이 문서의 모델 정보를 고친다.

**올리지 않는 것**

| 파일 | 이유 |
|---|---|
| GGUF 모델 (Q8_0 610MB, Q4_K_M 378MB) | GitHub는 100MB 넘는 파일을 받지 않는다. 드라이브에 둔다 (2장). |
| LoRA 어댑터, 체크포인트, 병합 모델 | 크고, 배포에는 GGUF만 필요하다. 드라이브 `lora_adapter/`에 남아 있다. |
| `pilot_50*`, `dataset_review.csv`·`_v2.csv`, `dialogue_changes_final_9.csv` | 중간 산출물 (마지막 9건은 760건에 포함) |
| Hugging Face 토큰, Colab 실행 PDF | 비밀 정보, 중복 자료 |

저장소 루트 `.gitignore`에 아래를 추가한다.
```
models/
*.gguf
*.safetensors
```

---

## 2. 통합 단계에서 반드시 쓰는 것 (exp01 초기 구현 참고용)

> **주의:** 2장의 이전 `ask_llm()` 예제와 검증 정책은 신규 엔진에 그대로 적용하지 않는다. 최신 배포 명령, 모델 별칭, Guard, ACK 처리 및 기록은 [INTEGRATION.md](INTEGRATION.md)를 따른다.

아래 네 가지는 **학습 때와 똑같이** 맞춰야 한다. 하나라도 다르면 정확도가 떨어진다.

| # | 무엇 | 어디에서 | 어디에 넣나 |
|---|---|---|---|
| 1 | 모델 파일 `qwen3_0.6b-Q8_0.gguf` | Qwen 학습 계정 드라이브 `MyDrive/boodi_llm/qwen3_0.6b/v3_final_exp01/gguf/` | Jetson `~/boodi-buddy/models/` (git에 넣지 않음) |
| 2 | system 프롬프트 문장 | 이 문서 2.3 (데이터의 system 메시지와 같음) | `jetson/orchestrator.py`가 매 요청에 넣음 |
| 3 | tools 정의 (함수 4개) | 이 문서 2.4 = `docs/interface.md` 4장 | `jetson/orchestrator.py`가 매 요청에 넣음 |
| 4 | 상황 JSON 형식 | `docs/interface.md` 3장 | 게임 엔진이 이벤트마다 만들어 user 메시지로 보냄 |

### 2.1 모델 파일 옮기기

1. Qwen 학습 계정 드라이브에서 `qwen3_0.6b-Q8_0.gguf`(610MB)를 내려받는다.
2. Jetson으로 복사한다 (Tailscale SSH 사용 예).
   ```bash
   scp qwen3_0.6b-Q8_0.gguf <jetson-user>@<jetson-tailscale-ip>:~/boodi-buddy/models/
   ```
3. Q4_K_M(378MB)도 있지만 41건 확인에서 정확도가 떨어졌다(완전 일치율 0.463 → 0.366). 속도가 부족할 때만 쓴다.

### 2.2 Jetson에서 llama-server 실행

llama.cpp는 학습 노트북에서 사용한 **b13209**를 CUDA로 빌드한다.
```bash
git clone --depth 1 --branch b13209 https://github.com/ggml-org/llama.cpp ~/llama.cpp
cd ~/llama.cpp
cmake -B build -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build --target llama-server -j 6
```

실행 명령 (구버전 참고용; 실제 배포는 INTEGRATION.md 5절의 모델별 파일명과 `--alias` 사용):
```bash
~/llama.cpp/build/bin/llama-server \
  -m ~/boodi-buddy/models/qwen3_0.6b-Q8_0.gguf \
  --jinja -c 4096 --host 0.0.0.0 --port 8081 -ngl 99 \
  --chat-template-kwargs '{"enable_thinking": false}'
```
- `--jinja`: 필수. 없으면 tools가 무시된다.
- `--chat-template-kwargs '{"enable_thinking": false}'`: 필수. Qwen3의 생각 모드를 끈다. 학습도 끈 상태로 했다.
- `-c 4096`: exp01 기준 최대 약 890토큰. exp03은 Colab 4번 셀의 실제 길이 검사로 확인한다.
- 확인: `curl http://localhost:8081/health` → `{"status":"ok"}`

### 2.3 system 프롬프트 (그대로 복사)

```
너는 한성대 마스코트 다마고치 '부디버디'의 두뇌다. 사용자 메시지는 게임 상황 JSON이다. 캐릭터의 성격·상태·주변 환경을 보고 필요할 때만 함수 하나를 호출하고, 캐릭터 말투로 왜 그렇게 했는지 한국어 1~2문장으로 말한다.
```

### 2.4 tools 정의 (그대로 복사)

`docs/interface.md` 4장과 같은 내용이다. `jetson/llm_tools.json` 같은 파일로 저장해 읽어 쓰는 것을 권장한다.
```json
[
  {"type": "function", "function": {"name": "feed", "description": "인식된 음식을 먹는다",
    "parameters": {"type": "object", "properties": {
      "food": {"type": "string", "enum": ["banana", "apple", "orange", "broccoli", "carrot"]}},
      "required": ["food"]}}},
  {"type": "function", "function": {"name": "react", "description": "도트 애니메이션, LED, 효과음으로 감정을 표현한다 (거절, 투정, 기쁨, 놀기 등)",
    "parameters": {"type": "object", "properties": {
      "emotion": {"type": "string", "enum": ["happy", "refuse", "play", "hungry", "idle"]},
      "led": {"type": "string", "enum": ["red", "green", "blue", "yellow", "cyan", "purple", "white", "off"]},
      "pattern": {"type": "string", "enum": ["on", "slow", "fast"]},
      "sound": {"type": "string", "enum": ["happy", "refuse", "warn", "none"]}},
      "required": ["emotion", "led", "pattern", "sound"]}}},
  {"type": "function", "function": {"name": "set_sleep", "description": "잠들거나 깬다 ('이제 자자', '일어나')",
    "parameters": {"type": "object", "properties": {"on": {"type": "boolean"}}, "required": ["on"]}}},
  {"type": "function", "function": {"name": "get_status", "description": "현재 상태를 말한다. '기분 어때?' 같은 질문에만 쓴다",
    "parameters": {"type": "object", "properties": {}}}}
]
```

### 2.5 상황 JSON 만들기 (게임 엔진)

`docs/interface.md` 3장 형식 그대로 만든다. 학습 데이터와 같게 하려면 다음을 지킨다.
- **키 순서:** `event_id, event, vision, env, shake, walk, pet, user`. `pet` 안은 `pet_id, name, character, adult, traits, likes, dislikes, satiety, happiness, energy, intimacy, sleeping` 순서.
- **문자열 변환:** `json.dumps(obj, ensure_ascii=False)`로 한글을 그대로 둔다.
- **음식 없음:** `vision.food`는 `null`, `conf`는 `0.0`.
- **산책 복귀:** `pet.energy`는 정산 **전** 체력이고, `walk.hp_gain`은 엔진이 계산한 실제 회복량이다 (interface 3.1).
- **자는 중 음식 인식:** `pet.sleeping`은 `true` 그대로 보낸다 (interface 3.2).

### 2.6 요청 보내고 응답 읽기 (`jetson/orchestrator.py`)

```python
import json, requests

SYSTEM_PROMPT = "너는 한성대 마스코트 다마고치 '부디버디'의 두뇌다. ..."   # 2.3 전체
TOOLS = json.load(open("jetson/llm_tools.json", encoding="utf-8"))        # 2.4

def ask_llm(situation: dict):
    body = {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(situation, ensure_ascii=False)},
        ],
        "tools": TOOLS,
        "temperature": 0,
        "max_tokens": 128,
    }
    r = requests.post("http://127.0.0.1:8081/v1/chat/completions", json=body, timeout=30)
    msg = r.json()["choices"][0]["message"]
    calls = [{"name": c["function"]["name"],
              "arguments": json.loads(c["function"]["arguments"] or "{}")}
             for c in (msg.get("tool_calls") or [])]
    text = (msg.get("content") or "").strip()   # 캐릭터 대사
    return calls, text
```

응답 처리 순서:
1. **함수 0~1개 + 대사**가 온다. `arguments`는 JSON **문자열**이라 `json.loads`가 필요하다.
2. **검증** (`docs/interface.md` 4.2): 함수 이름, enum 값, `feed`의 음식이 이번 `vision.food`와 같은지 확인한다. 어기면 `react(idle, white, on, none)`으로 대체한다. 함수가 2개 이상 오면 첫 번째만 쓰거나 대체한다.
3. **명령 변환** (`docs/interface.md` 4.3): 함수를 BLE 명령(`A,…` `L,…` `S,…` `B,…`)으로 바꿔 게임기로 보낸다.
4. **대사**는 SQLite에 저장하고 MQTT `boodi/chat/out`으로 웹 대시보드에 보낸다 (TFT는 한글 불가).
5. **함수도 대사도 없으면**(정기 점검에서 할 일 없음 등, 규칙 T1·T5) 아무것도 하지 않는다.
6. **요청 실패·시간 초과**면 4.2의 대체 동작을 하고 `validation_status = fallback`으로 기록한다.

### 2.7 따로 정할 것

- **자는 중 + 식탐 50 미만 음식 인식 (규칙 F1):** interface 3.2대로 LLM을 부르지 않고 계속 재우면 된다. 부르더라도 모델은 함수 없이 잠꼬대만 하도록 학습돼 있어 문제는 없다.
- **(선택) 규칙 검사 안전장치:** 모델의 함수 선택 정확도는 약 50%이고, 특히 호출하면 안 될 때 부르는 경우가 46%다. 시연 안정성이 중요하면 엔진이 `llm/data_gen/rules.py`의 `decide(situation)`으로 정답 함수를 계산해 모델 결과와 비교할 수 있다. `decide`는 `(규칙 번호, 함수 또는 None)`을 돌려준다. 단 `user_command` 이벤트는 생성기 내부 값(`_intent`)이 필요해 그대로는 쓸 수 없다. 음식·흔들기·환경·산책·점검 이벤트에만 쓴다.
- **속도:** Jetson에서 토큰/초와 평균 응답 시간을 재서 작업일지 7.3에 적는다 (Colab CPU에서는 Q8_0이 건당 약 14초였다. Jetson GPU에서는 더 빨라야 한다).

---

## 3. exp03과 guard

실행 순서는 저장소 루트의 [START_HERE.md](../START_HERE.md)를 참고한다.

**exp03 데이터** = Dataset v3 Final + 입력 끝 `hint` + 시스템 프롬프트 `system_prompt_exp03.txt`. 그 밖의 것(id, 규칙, 입력값, 발화, 정답 함수·인자, 대사, 대조 쌍, 분할)은 그대로다.
```bash
python3 llm/data_gen/add_hints.py llm/data llm/data_hint llm/system_prompt_exp03.txt
```
이 명령은 다음을 확인한다: 기준값이 `rules.py`와 같은지, 정상 입력이 바뀌지 않는지, 정답·대사가 그대로인지, 힌트만으로 규칙 번호를 되찾을 수 있는지.
해시: train `4ecde332acb8`, val `8bf3fd47acc9`, test `2c5467f0c8ed`.

**학습 설정**은 exp01과 같다: Qwen3 0.6B, LoRA r16·α32·dropout 0.05, 4 epoch, lr 2e-4, 배치 2×8, gradient checkpointing, seed 12. 기본 모델에서 새로 학습하고, 결과는 `qwen3_0.6b/v3_hint_exp03/`에 둔다. 노트북은 `colab/boodi_finetune_qwen3_hint.ipynb`.

**모델 선정은 val로만** 한다. exp03의 Test는 보류한다.
```bash
python3 llm/eval/evaluate_system.py --pred exp01=<exp01 pred_after_val.csv> --pred exp03=<exp03 pred_after_val.csv>
```
결과에서 '모델 완전 일치율'은 모델 자체 성능이고, '시스템 완전 일치율'은 guard를 거친 규칙 준수 성능이다. guard와 정답이 같은 `rules.py`를 쓰므로 규칙 이벤트의 시스템 정확도는 높게 나오는 것이 당연하다. 보고서에서는 둘을 구분해 적는다.

guard의 대사 검사는 키워드·정규식 방식이라 명백한 모순만 잡는다. **guard 정책**(허용 함수, 보정 규칙, 대체 대사, 상태)은 `docs/interface.md` v0.5의 4.2, 기록 형식은 4.4, 모델 교체 방법은 `INTEGRATION.md` 5절에 있다.
