# 부디버디 AI 통합 수정본 — 실행 순서

**최신 팀 main 연동은 [docs/AI_INTEGRATION_STATUS.md](docs/AI_INTEGRATION_STATUS.md)를 먼저 확인.** `jetson/ai_bridge.py`가 추가되었고 기존 가상 제어판 먹이기는 명시적으로 AI 모드를 켰을 때만 바뀐다. 아래는 기존 LLM 학습/배포 순서이며 문자열 BLE 예시는 바이너리 연결에 직접 사용하지 않는다.

저장소 루트에서 `python jetson/verification/test_ai_bridge.py`와 `python tools/ai_sim_demo.py --guard-only`로 장치 없이 확인 가능. 실제 Jetson/웹/펌웨어 연결은 미완료.

기존 LLM ZIP → exp03_guard → guard_fix → ack_fix 순서로 합친 파일이다. 기존 exp01 및 exp03 학습 데이터·프롬프트·노트북·Python 실행 코드는 그대로 보존했다. 통합 문서의 실행 예정 대사와 ACK 후 출력 대사를 구분하도록 정리했다. 현재 기본 모델 설정은 exp01이다. 이 ZIP에 GGUF 가중치, 실제 Jetson 엔진, 실측 결과 CSV는 포함되어 있지 않다.

## 1. 지금 — Colab exp03 학습

이미 같은 데이터 해시로 학습하고 있다면 중단하거나 다시 실행하지 않는다. 아직 시작하지 않았다면 Qwen 계정 Colab에 `llm/colab/boodi_finetune_qwen3_hint.ipynb`를 올리고 T4 GPU를 선택한다. 1~12번을 순서대로 실행한다. 3번에서 요청하는 파일은 **`llm/data_hint/`의 train.jsonl, val.jsonl, test.jsonl**이다 (`llm/data/`는 exp01 원본).

- 3번: 해시 일치 확인 (train `4ecde332acb8`, val `8bf3fd47acc9`, test `2c5467f0c8ed`).
- 4번: 프롬프트 앞부분 일치, 파서 왕복 1500/1500, 최대 토큰 길이 검사 확인.
- 8번: 학습 시작 및 정상 loss 확인. 4 epoch 중 val 완전 일치율이 가장 좋은 체크포인트를 선택한다.
- 9~12번: val 평가, GGUF 변환, 서버 41건 평가, 요약.
- 13번 Test는 실행하지 않는다. 모델 선정은 Validation으로만 한다.

결과 폴더: `MyDrive/boodi_llm/qwen3_0.6b/v3_hint_exp03/`. 학습이 끊긴 경우 동일 실험의 완전한 체크포인트가 남아 있을 때만 `RESUME_TRAINING=True`로 바꾸고 노트북의 재개 안내를 따른다. 학습이 끝났으면 8번을 재실행하지 않는다.

## 2. 학습과 병행 — 로컬 확인 및 팀원 전달

기존 팀 저장소에 `llm/`과 `docs/interface.md`를 병합한다. 기존 `jetson/`, 펌웨어, 웹 코드, DB를 삭제하거나 덮어쓰지 않는다. 통합 담당자는 `llm/INTEGRATION.md`를 먼저 읽는다. 기존 README 2장은 exp01 초기 참고용이다.

저장소 루트에서 (Windows에서는 `python3` 대신 `python` 또는 `py` 사용):

```bash
python3 -m pip install requests
python3 llm/tests/test_guard.py
```

학습 데이터 재생성은 필요 없다. 검증이 필요할 경우 기존 폴더가 아닌 별도 폴더에 생성한다.

```bash
python3 llm/data_gen/add_hints.py llm/data llm/data_hint_check llm/system_prompt_exp03.txt
python3 llm/data_gen/check.py llm/data_hint_check/dataset.jsonl
```

## 3. Jetson — 우선 exp01 배포 및 연동

기존 프로젝트의 Python 환경을 사용한다. llama.cpp CUDA 빌드가 이미 있다면 다시 빌드할 필요가 없다. 없으면 Jetson 터미널에서 다음을 수행한다(학습에 사용한 버전은 b13209; JetPack/CUDA 및 빌드 환경은 실제 장비에서 확인).

```bash
git clone --depth 1 --branch b13209 https://github.com/ggml-org/llama.cpp ~/llama.cpp
cd ~/llama.cpp
cmake -B build -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build --target llama-server -j 6
```

Qwen 학습 계정 Drive의 `boodi_llm/qwen3_0.6b/v3_final_exp01/gguf/qwen3_0.6b-Q8_0.gguf`를 내려받아 Jetson `~/boodi-buddy/models/`에 `qwen3_0.6b_exp01-Q8_0.gguf`라는 이름으로 넣는다. 기존 모델을 보존한다. SSH/SCP로 전송할 경우 사용자명과 IP는 실제 값으로 지정한다.

```bash
~/llama.cpp/build/bin/llama-server \
  -m ~/boodi-buddy/models/qwen3_0.6b_exp01-Q8_0.gguf \
  --alias boodi-exp01 --jinja -c 4096 --host 0.0.0.0 --port 8081 -ngl 99 \
  --chat-template-kwargs '{"enable_thinking": false}'
```

다른 Jetson 터미널에서:

```bash
curl http://127.0.0.1:8081/health
curl http://127.0.0.1:8081/v1/models
cd ~/boodi-buddy
python3 -c 'from llm.runtime import LLMRuntime; r=LLMRuntime(); r.ensure_server(); print(r.verify_server())'
```

`llm/models.json`의 `active`는 `exp01`이어야 한다. 엔진에 적용하기 전 LLM 단독 응답 시간과 토큰/초를 확인한다. YOLO 실험을 병행할 경우 단독 및 LLM 동시 실행 시의 속도·메모리도 확인한다.

## 4. exp03 완료 후 — 모델 비교

각 실험 Drive 폴더의 `pred_after_val.csv`를 다음 이름으로 저장소에 복사한다 (ZIP에는 실제 결과가 없음).

- `llm/results/qwen3/pred_after_val.csv` (exp01)
- `llm/results/qwen3_exp03/pred_after_val.csv` (exp03)

저장소 루트에서:

```bash
python3 llm/eval/evaluate_system.py --pred exp01=llm/results/qwen3/pred_after_val.csv --pred exp03=llm/results/qwen3_exp03/pred_after_val.csv --out llm/results/system_eval
```

`summary.md`, `summary.json`, 모델별 행 CSV가 생성된다. 모델 단독 정확도와 Guard 적용 후 규칙 준수 성능을 구분한다. 이 오프라인 평가는 BLE 실행 성공률을 측정하지 않는다. 12번 셀 요약 및 Q8_0 서버 결과(동일 41건), Jetson 속도도 함께 고려한다.

exp03 채택 시 해당 실험 Drive `gguf/qwen3_0.6b-Q8_0.gguf`를 `models/qwen3_0.6b_exp03-Q8_0.gguf`로 복사한다. 기존 서버를 종료한 후 위 서버 명령에서 파일명과 `--alias`를 exp03으로 바꾸고, `models.json`의 `active`도 `exp03`으로 바꾼 다음 엔진을 재시작한다. `active`만 바꿔도 서버 모델이 자동 교체되는 것은 아니다. 문제 발생 시 세 가지를 모두 exp01로 복귀한다.

## 5. 실제 엔진 및 BLE 통합 — 담당자와 진행

`llm/INTEGRATION.md` 2절의 `LLMRuntime.ask()` → `execute()` 예제를 따른다. 엔진이 실제 `send_wake`, `send_call`, ACK 대기·재전송, 명령 변환 및 상태 저장을 구현해야 한다. 게임기에서 실행 ACK(`K,cmd_id`)를 받은 뒤에만 상태를 변경한다. 동일 cmd_id 재전송, SQLite event_id 중복 방지를 유지한다. 부분 실행 실패는 실제 장비에서 복구 정책을 확인한다.

- `predicted_text`: 모델 원래 대사 (분석용).
- `executed_text`: Guard가 선택한 실행 예정 대사 (분석용).
- `output_text`: `execute()`의 ACK 결과를 반영한 출력 대사. SQLite `report_text`와 MQTT 발행은 이 값만 사용한다. 실패 시 빈 문자열이다.
- `execution_results.call == "acked"`일 때만 기존 `function_name`·`function_args_json`을 실제 실행값으로 기록한다. 실행 예정은 `executed_call_json`으로 별도 보존한다. 실제 SQLite 열 제약 및 기존 소비 코드와의 호환성은 통합 담당자가 확인해야 한다.

정상 먹기·거절·낮은 신뢰도, 수면·기상, 복합 조건 우선순위, 웹 명령, 산책 정산, 중복 이벤트, 기상 및 함수 ACK 실패, 서버 오류를 시험한다. 실제 장비에서 최소 20회 전체 루프를 측정하고 실패 사유를 남긴다. 시연 전 모델 복구 절차를 확인한다.

## 6. 제출·보고서

GitHub에는 `llm/`과 `docs/interface.md`, 실제 프로젝트 코드 및 평가 결과를 올린다. GGUF·체크포인트·토큰은 올리지 않는다. `.gitignore`에 `models/`, `*.gguf`, `*.safetensors`를 추가한다. 실행이 끝난 Colab 노트북은 결과가 포함된 버전을 별도로 내려받는다. 실제 결과와 가정·오프라인 규칙 검사를 구분해 보고한다.

## 패키지 검증 범위

- Guard 자체 테스트: 정답 3,000건 변경 없음, 오류 주입 23/23, 비정상 14/14, 대사 규칙 6/6, 신규 ACK·입력·파싱 24/24, 서버 모델 불일치 테스트 통과. 대체 대사 1,500건은 자체 휴리스틱 검사 기준 오류 없음.
- exp03 데이터 재생성 후 네 JSONL 바이트 동일, 각 파일 check.py 오류 0건. exp01 분할 해시도 원본과 동일. exp03 노트북 해시 설정 및 Python 구문 확인.
- 실제 GPU 학습, 실측 모델 성능, Jetson CUDA 빌드, BLE ACK, SQLite 스키마와 MQTT 발행은 검증하지 않았다. 통합용 예시는 실제 엔진 소스에 맞게 적용해야 한다.
