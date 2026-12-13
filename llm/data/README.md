# 부디버디 데이터셋 v3 Final

전체 1,500건, v3 대비 한성냥이 F9 대사 9건만 추가 수정(누적 760건). ID, 입력, 정답 함수와 인자, 규칙, 대조 쌍, 그룹 및 기존 분할 순서 유지.

- dataset.jsonl: 전체 데이터
- train.jsonl / val.jsonl / test.jsonl: 1013 / 247 / 240건
- dataset_review_v3_final.csv: 최종 검수용 CSV
- dialogue_changes_final_9.csv: 이번 수정 전후 대사
- dialogue_changes_v3_final.csv: v2 대비 전체 수정 내역
- apply_review.py: 원본 JSONL에 최종 CSV 대사를 ID 기준으로 적용

## 재현
원본 생성 코드를 seed 12로 실행한 뒤 `python apply_review.py 원본.jsonl dataset_review_v3_final.csv dataset.jsonl` 실행. 다른 seed에는 적용하지 말 것. 원본 생성 템플릿 및 판단 규칙은 그대로 유지했다. 모델별 학습 템플릿 적용, 실제 학습 및 Jetson 테스트는 별도 필요. 수면 처리 정책은 첨부 interface.md 기준 유지. F1의 실제 LLM 호출 생략과 대사 표시 방식은 통합 시 확인 필요.
