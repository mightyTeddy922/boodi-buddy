# 데이터셋과 파인튜닝

1. `python -m training.make_dataset` → `data/draft.jsonl` 720건
2. 팀이 전수 검수. `target`을 고치면 `edited`, 확인을 마치면 `reviewed`를 `true`로 바꾼다.
3. Colab에서 `python -m training.train_lora --model <모델> --limit 40 --allow-unreviewed`로 먼저 끝까지 한 번 돌린다.
4. llama.cpp로 변환하고 Jetson에서 실행한다.
   - `python convert_hf_to_gguf.py runs/lora/merged --outfile model-f16.gguf`
   - `llama-quantize model-f16.gguf model-q4.gguf Q4_K_M`
   - `llama-server -m model-q4.gguf --jinja -ngl 99 --host 127.0.0.1 --port 8080`
5. `python -m evaluation.llm_eval --label tuned`

**초안의 정답은 `edge/llm/rules.py` 규칙이 만들었다.** 그대로 쓰면 모델은 규칙을 흉내 낼 뿐이고,
Test 정확도도 "규칙과 얼마나 같은가"를 뜻한다. 검수에서 정답과 문장을 다양하게 고쳐야 의미가 있다.
문장 종류가 적으므로(명령 24, 잡담 12, 상태 8, 교배 5) 팀이 쓴 문장을 추가하는 것이 좋다.

AI 활용 기록: 초안 생성 코드와 예시 문장을 Claude Code로 작성 (요청: "기획서 기준으로 미리 코드나 펌웨어를 구성").
