# LLM 실험 결과

원본 실험 결과 26개 파일은 첨부 llm.zip의 llm/results/에서 변경 없이 복사했다. system_eval/ 4개 파일은 기존 llm/eval/evaluate_system.py에 Qwen3 exp01과 exp03의 pred_after_val.csv를 입력하여 생성했다.

## 주요 결과

| 모델 | Val (247건) 함수 호출 완전 일치 | Q8_0 (41건) | Q4_K_M (41건) |
|---|---:|---:|---:|
| FunctionGemma exp01 | 100/247 (40.5%) | 7/41 (17.1%) | 5/41 (12.2%) |
| Qwen3 exp01 | 120/247 (48.6%) | 19/41 (46.3%) | 15/41 (36.6%) |
| Qwen3 exp03 | 210/247 (85.0%) | 36/41 (87.8%) | 30/41 (73.2%) |

exp03은 판단 힌트와 시스템 프롬프트를 함께 변경한 실험이다. 개별 개선의 효과는 분리하지 않았다. 양자화 평가 41건은 동일한 Validation 규칙 대표 샘플이며 독립 Test가 아니다.

## Guard 재평가

```bash
python llm/eval/evaluate_system.py --pred exp01=llm/results/qwen3/pred_after_val.csv --pred exp03=llm/results/qwen3_exp03/pred_after_val.csv --out llm/results/system_eval
```

출력 잘림 등을 반영한 평가에서 모델 완전 일치율은 48.2% → 84.6%, Guard 적용 후 규칙 준수 완전 일치율은 87.4% → 92.7%, 보정률(corrected+fallback)은 44.5% → 12.1%였다. Guard는 정답 생성에 사용한 규칙을 재사용하므로 이 결과는 LLM 일반화 성능이나 실제 하드웨어 실행 성공률이 아니다. 대사 불일치 검사는 휴리스틱이다.

## 학습 시간 및 실험 기록

- Exp03 1~3 epoch: 04:48~08:44, 236분(3시간 56분).
- Exp03 4 epoch: 71.0분(1시간 11분).
- 전체 학습 구간 합계: **307분(5시간 7분)**. 1~3 epoch의 시간은 사용자 기록의 시작·종료 시각 기준이며, 4 epoch은 재개 실행의 측정 시간이다. 중단 구간은 합계에 포함하지 않았다. summary.json의 71.0분은 마지막 실행 기록이므로 원본 값을 유지한다.
- 세 모델의 config.json에 기록된 전체 데이터 SHA-256은 첨부 데이터와 일치했다. Val CSV는 각각 247건, 양자화 CSV는 각각 41건이며 ID 누락·중복이 없다. Qwen3 exp01만 Test 240건 결과가 포함돼 있고, exp03 Test는 실행하지 않았다.
- 최종 배포 후보는 Qwen3 exp03 Q8_0이다. 모델 기본 설정은 Jetson에 해당 모델과 서버 별칭을 준비한 뒤 함께 전환한다. Jetson 실제 추론 속도 및 통합 동작은 별도 검증한다.
- 원본 실행 노트북은 로컬 증빙으로 보관한다. 이 묶음에는 기존 학습 노트북을 덮어쓰는 파일이나 모델 가중치가 없다.

## 실행 결과 보고 방식 비교 (2026-12-13)

[report_variants/](report_variants/README.md): 실행 결과를 `role: tool`로 다시 보내는 2회차 LLM 보고 4가지(R0·R1·R2·R4)와 방법 B(1회차 대사 + Python 확정 결과)를 Jetson exp03으로 비교했다. Validation 24사례의 가상 실행(성공·실패)과 strict Guard 조건이다. 2회차 방식은 모두 자동 검사 기준에 미달했고(함수 재호출, 캐릭터 어미·대사 품질 저하, 실패를 성공으로 보고), 시연은 방법 B로 정했다. B의 자동 검사 통과율은 실제 장치 성공률이나 LLM 정확도가 아니다.
