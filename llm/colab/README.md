# 부디버디 학습 노트북

**추가 학습을 시작하려면 [Boodi_Exp04_Start.ipynb](exp04/Boodi_Exp04_Start.ipynb) 하나를 연다.** exp03 LoRA를 이어서 학습한다. exp04 학습 노트북 세 개는 입력을 준비하는 방식과 배치 설정이 달라서 하나만 선택한다. 배포 모델은 [Qwen3 0.6B exp04, epoch 4, Q8_0](../../jetson/analysis/README.md#exp04)이다.

## 파일별 용도

| 단계 | 파일 | 입력과 용도 |
| --- | --- | --- |
| exp01 | [boodi_finetune_functiongemma.ipynb](boodi_finetune_functiongemma.ipynb) | [기본 데이터](../data/)로 FunctionGemma 270M 학습·평가 |
| exp01 | [boodi_finetune_qwen3.ipynb](boodi_finetune_qwen3.ipynb) | 같은 분할로 Qwen3 0.6B 학습·평가 |
| exp03 | [boodi_finetune_qwen3_hint.ipynb](boodi_finetune_qwen3_hint.ipynb) | [판단 힌트가 포함된 데이터](../data_hint/)로 Qwen3 학습, GGUF 변환, llama-server 점검 |
| exp03 확인 | [Boodi_Colab.ipynb](Boodi_Colab.ipynb) | exp03 어댑터를 선택하고 온습도에 따른 상찌의 반응 비교 |
| exp04 | [Boodi_Exp04_Start.ipynb](exp04/Boodi_Exp04_Start.ipynb) | 팀 파일 자동 복사. T4 기본값, A100 선택 가능 |
| exp04 | [Boodi_Exp04_Colab.ipynb](exp04/Boodi_Exp04_Colab.ipynb) | 팀 파일 자동 복사. T4 배치 1 |
| exp04 | [Boodi_Exp04_Full_4Epoch_T4.ipynb](exp04/Boodi_Exp04_Full_4Epoch_T4.ipynb) | 입력 직접 준비. 원본 파일명에 T4가 있지만 저장된 설정은 A100용 배치 8 |
| exp04 변환 | [Boodi_Exp04_CPU_Export.ipynb](exp04/Boodi_Exp04_CPU_Export.ipynb) | 학습이 끝난 어댑터를 CPU에서 기본 모델에 병합하고 Q8_0 GGUF로 변환 |
| exp04 참고 | [exp04_facts.py](exp04/exp04_facts.py) | 학습 자료에 동봉된 보고 입력 보정 예제. 서비스는 [report.py](../report.py)를 사용한다. |

## exp04 재현 순서

1. Colab에서 팀 Drive에 접근할 수 있는 계정으로 [Start 노트북](exp04/Boodi_Exp04_Start.ipynb)을 연다. [데이터 ZIP](https://drive.google.com/file/d/15FjhKjI6ExOeN0W608EdQVoy6_yE_Ax_/view)과 [exp03 LoRA](https://drive.google.com/drive/folders/1oEIrDyjRh3NdIciDf9nrrkwrSWPulxzd)의 `adapter_model.safetensors`, `adapter_config.json`이 필요하다. 자동 복사가 실패하면 2단계 안내에 따라 세 파일을 선택한다.
2. 새 실험은 새 `RUN` 이름을 정한다. 기존 체크포인트를 이어갈 때는 같은 입력과 설정을 유지한다. 기존 [실행 기록](https://drive.google.com/drive/folders/1oSGqttqwGpyIuTLswz_720H8-tTNRo-x)은 배치 8, 누적 2, 시드 12, 학습률 0.00005, 4에포크다. Start에서 이 배치를 쓰려면 A100 런타임과 `A100 = True`를 선택한다. T4 기본 설정은 배치 1, 누적 16이다.
3. 검수 변경이 없는 원본 기준으로 최초 판단 1,013건과 결과 보고 2,265건을 학습한다. 검증 772건과 시험 747건을 분리한다. 6단계에서 후보를 비교하고 7단계에서 `PICK`을 지정한다. 시험셋 평가는 최종 선택 후에만 `FINAL_TEST = True`로 켠다.
4. 팀 선정본은 `PICK = 4`로 두고 8단계의 `EXPORT = True`로 변환한다. 별도 CPU 노트북을 쓰면 첫 셀의 `run`을 학습 때의 `OUT`으로 맞춘다. Start의 T4 기준 경로는 `MyDrive/Boodi_Exp04_personal/qwen3_0.6b/v4_report_exp04/full_01/four_epochs`이며, CPU 노트북 기본 경로는 수동 입력용 `MyDrive/boodi_llm/qwen3_0.6b/v4_report_exp04/full_a100_01/four_epochs`다. CPU 노트북은 기존 출력 파일을 유지한다.

## Drive 사본과의 차이

- [팀 폴더](https://drive.google.com/drive/folders/1Iq2LlN90Sw224yN0olTJv_aGoCeJqcro)의 프로젝트 파일을 기준으로 정리했다. 같은 내용의 중복 사본은 한 번만 보관한다. 실행 출력, 인증 정보, 가중치, 체크포인트와 exp04 원본 데이터는 커밋하지 않는다. 체크포인트의 채팅 템플릿은 Qwen3 기본 토크나이저에 포함된 내용과 같다.
- exp01·exp03은 새 실행에서 체크포인트 재개와 시험셋 평가가 자동으로 켜지지 않도록 GitHub의 기존 기본값을 유지했다. 원본 실행 시 Qwen3 두 노트북은 `RUN_TEST = True`, exp03은 `RESUME_TRAINING = True`였다. exp03의 11단계에 서버 기동 점검과 재빌드 셀을 반영했다.
- 수동 입력용 exp04 사본에 누락된 `EPOCHS = 4`를 복구하고 GPU 안내를 실제 배치에 맞췄다. CPU 변환의 기본 `EXPORT_EPOCH`는 3에서 4로 변경했다. [기존 실행 원본에 대한 검증 기록](../../jetson/analysis/notebooks.json)은 그대로 유지한다.
