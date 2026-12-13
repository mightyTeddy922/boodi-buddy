# 부디버디 모델 선정과 Jetson 추론 성능

1차 튜닝에서 선정한 모델은 **Qwen3 0.6B exp03 Q8_0**이다. 선정에는 검증셋을 사용했다. 별도의 시험 240건에서 Colab 모델은 212건, Jetson의 배포 모델은 206건을 맞혔다. 실행 결과 보고를 추가 학습한 뒤 [exp04 Q8_0](#exp04)을 선정했다.

## 분석 8개와 현재 범위

| 순서 | 비교할 내용 | 핵심 지표 | 현재 결과 |
|---|---|---|---|
| 1 | 튜닝 전후와 학습 과정 | 함수 완전 일치율, 검증 손실, 에포크 | [검증 247건](llm-tuning.png), [학습 곡선](results/epochs.png), [분할 확인](results/split-check.csv) |
| 2 | 모델과 양자화 형식 선정 | 일치율, 응답 p95, 용량, 파레토 후보 | [GGUF 6개 비교](results/selection-603c719991e3daee.png), [정확도와 지연](results/report/pareto.png) |
| 3 | 선정 모델의 일반화와 함수 유지 | 독립 시험 240건, 이벤트별 누락·과잉 호출 | [Colab 전후](results/colab-test.csv), [Jetson 오류](results/report/error-types.csv). 추가 학습 후에도 같은 판단 입력을 사용한다. |
| 4 | 실제 실행 결과를 설명하는 능력 | 행동·이유·말투 일치, 재호출, 거짓 성공 보고 | [exp04 보고 검사](#exp04) |
| 5 | YOLO26n 추론 최적화 | mAP50, mAP50–95, AP50, 지연, FPS | [4개 구성 비교](results/yolo/20261214-043021-precision-556679/metrics.csv) 및 [TensorRT FP16 선정](results/yolo/20261214-043021-precision-556679/decision.csv) |
| 6 | 보드 자원 사용량 | RAM 최대, 평균 입력 전력, GPU 사용률과 온도 | [선정 모델 자원](results/llm/20261214-035511-exp03-q8-first-test-638504/resources.json) |
| 7 | 센서 입력과 행동·보고 | 단계별 시간, 응답 수, 센서 결합 | [실물 사례 및 밥 주기 재생 20건](bottleneck/README.md), [온습도 입력 비교](bottleneck/fusion/pairs.csv). 실물 밥 주기 반복 시험은 남았다. |
| 8 | 병목과 Roofline | 생성 시간 비중, 레이어 시간, 연산 집약도, GFLOP/s | [출력 길이와 합성곱 97개](bottleneck/models.png), [GPU 커널 382건과 L2 요청량](bottleneck/kernels.png), [집계와 측정 한계](bottleneck/README.md). Orin의 DRAM 카운터 미지원 |

## 1. 데이터와 1차 학습

팀의 [FunctionGemma](https://drive.google.com/file/d/1fHXCHaqZ7PKZ8gK5mxpJzSjRYmhkH1WA/view), [Qwen3 exp01](https://drive.google.com/file/d/1BbbE0UyG_hB4PhZQ3BahGTWGFtyJB7XL/view), [Qwen3 exp03](https://drive.google.com/file/d/1122NiotqJGNOQHUCkfFfulnoHaPyLkNW/view) 실행 노트북과 저장소의 llm/data_gen/split.py, llm/results를 대조했다. [notebooks.json](notebooks.json)은 실행본의 SHA-256과 시험 셀에 출력된 집계값을 보존한다. exp03의 시험 건수는 셀의 비율과 분모에서 역산했다. 문항별 Colab 시험 CSV가 없어 Colab과 Jetson의 개별 정오 전환은 집계하지 않았다.

- 원본 1,500건을 시드 12, 규칙별 목표 70/15/15로 분할했다. 같은 그룹은 함께 배정한다. 학습 1,013건, 검증 247건, 시험 240건이다. 세 세트 사이 그룹 중복은 0건이다.
- 학습 노트북에서 set_seed, seed, data_seed 모두 12다. 원본과 힌트 버전의 파일 해시 6개, 문항 순서, 정답, 도구 스키마를 검사한다. exp03은 입력의 판단 힌트와 시스템 프롬프트도 바뀌었다.
- 함수 호출 완전 일치는 유효한 함수명과 모든 인자가 맞거나, 호출 생략이 정답이고 생략한 경우다. 모델 출력은 Guard 적용 전에 채점한다.

| 구성 | 검증 튜닝 전 | 검증 1차 튜닝 후 | 시험 튜닝 전 → 후 |
|---|---:|---:|---:|
| FunctionGemma 270M | 11/247 (4.45%) | 100/247 (40.49%) | 미실시 |
| Qwen3 0.6B exp01 | 75/247 (30.36%) | 120/247 (48.58%) | 76 → 123/240 (51.25%) |
| Qwen3 0.6B exp03 | 75/247 (30.36%) | 210/247 (85.02%) | 76 → 212/240 (88.33%) |

exp03은 exp01이 틀린 검증 문항을 98건 더 맞혔고 반대로 8건을 놓쳤다. 차이는 +36.44%p다. 172개 그룹을 단위로 3,000회 재표집한 95% 구간은 +27.99~+45.09%p다. 이는 고정된 두 모델의 문항 구성에 따른 불확실성이다. 재학습 시의 변동은 측정하지 않았다. [대응 비교](results/val-paired.csv)

## 2. Jetson에서 1차 모델 선정

2026-12-14, 팀 코드 7161041, Orin Nano Super, L4T R36.4.3, MAXN_SUPER. 기존 게임 서비스를 유지하고 localhost의 별도 llama-server에서 순차 실행했다. 클럭을 고정하지 않은 각 1회 측정이다. 기동·예열을 제외했다. 보드 전력과 RAM은 다른 서비스의 영향을 포함한다.

| 모델 | 형식 | 노트북 기준 정답 | p50 / p95 (ms) | 생성 토큰/초 | 평균 전력 (W) |
|---|---|---:|---:|---:|---:|
| FunctionGemma | Q4_K_M | 5/41 | 1104 / 1121 | 124.3 | 14.51 |
| FunctionGemma | Q8_0 | 5/41 | 1071 / 1104 | 111.5 | 14.79 |
| Qwen3 exp01 | Q4_K_M | 15/41 | 570 / 934 | 63.7 | 15.84 |
| Qwen3 exp01 | Q8_0 | 19/41 | 665 / 951 | 68.7 | 18.09 |
| Qwen3 exp03 | Q4_K_M | 31/41 | 655 / 988 | 64.3 | 16.15 |
| Qwen3 exp03 | Q8_0 | 36/41 | 704 / 946 | 69.0 | 18.31 |

검증셋에서 규칙명과 ID 순으로 정렬한 뒤 Python random.Random(12)로 규칙마다 1건을 뽑았다. [41문항 ID와 순서](results/rules41.csv)가 기존 서버 CSV 6개와 일치한다. 각 실험의 저장된 system, user, tools를 사용하고 temperature 0, 최대 128토큰, 문맥 4096, 동시 요청 1, 학습 문항 예열 2회로 측정했다. Qwen은 thinking을 껐다. 모델별 채팅 템플릿, 서버 빌드, GPU와 캐시가 달라 Colab의 결과와 일부 차이가 있다.

- [이번 Jetson 검사](results/selection-603c719991e3daee.csv)는 protocol=notebook이다. 정확도는 notebook_exact_pct, 오름차순 95번째 백분위의 요청 시간은 ms_p95다. 파레토 후보는 exp01 Q4와 exp03 Q8이다. p95가 가장 짧은 후보보다 12.2ms 길고 정답이 21건 많은 exp03 Q8을 선정했다. 이 정도 지연 차이의 재현 여부는 반복 측정이 필요하다.
- [기존 GGUF 검사](llm-gguf.csv)는 Colab 서버 측정이다. [이 그림](llm-pareto.png)은 파일 용량과 정확도 기준이다. [게임 입력 참고 검사](results/selection-239da6910c20e8b9.csv)는 게임 런타임으로 입력을 재구성하고 순서를 섞었다. 세 표의 결과를 합산하지 않는다.
- 일반 exact_pct는 길이 제한으로 잘린 출력도 실패로 처리한다. notebook_exact_pct는 노트북처럼 구조화된 함수와 인자를 검사한다. raw 태그가 남은 경우 실패 처리한다. guard_pct는 실행 전 규칙 검사 결과로, BLE 동작 성공률과 구분한다.

## 3. 최종 후보 1차 시험

[exp03 Q8_0 결과](results/llm/20261214-035511-exp03-q8-first-test-638504/scores.json)에서 206/240(85.83%)이 일치했다. 대사가 잘린 호출 생략 문항 1건을 실패로 보면 205/240(85.42%)이다. Colab 212건과의 차이에는 실행 환경 변경도 포함된다.

- 164건 중 151건에서 필요한 함수와 인자가 맞았다. 누락 9건, 다른 함수·인자 4건이다. 생략이 정답인 76건 중 21건에서 불필요하게 호출했다.
- [유형별 결과](results/report/events.png)에서 사용자 명령은 58/82다. 오답 24건 중 과잉 호출 14건, 누락 9건, 다른 호출 1건이다.
- 평균 응답 642.39ms, p50 761.46ms, p95 911.62ms, 요청별 평균 생성 속도 70.09토큰/초다. 입력 처리 평균 69.61ms와 생성 평균 556.30ms를 구분한다. RAM 최대 5,871MB, 평균 보드 전력 18.41W다. 측정 구간은 요청 전송부터 응답 파싱까지다.

## 4. 실행 순서

체크아웃의 jetson/analysis 또는 로컬 별도 폴더에서 실행한다. 별도 폴더에서는 옆의 boodi-buddy-team을 사용하며 BOODI_TEAM 환경 변수로 저장소 절대 경로를 바꿀 수 있다. 시스템 Python 3.10에 requests, matplotlib와 한글 글꼴 Noto Sans CJK가 필요하다. 이미지 평가에는 팀 저장소의 .venv와 Jetson용 PyTorch, CUDA, TensorRT, Ultralytics, OpenCV와 PyYAML을 사용한다.

~~~bash
./run.sh verify
./run.sh test
./run.sh summary
~~~

위 명령은 학습이나 추론 없이 분할 검증, 단위 테스트, CSV와 그래프 재생성을 수행한다. 원본 실행 노트북 3개를 reference 폴더에 둘 경우에만 ./run.sh verify --extract로 요약을 갱신한다. 개별 실험은 results 아래의 시간별 폴더에 쌓이며 완료 표시가 있는 LLM 실험만 집계한다. 본 문서의 수치는 위 실험 시점에 해당한다.

~~~bash
./run.sh models --fetch
export LLAMA_SERVER="$HOME/llama.cpp-b13209/build/bin/llama-server"
./run.sh selection
./run.sh first-test
~~~

[팀 GGUF](https://drive.google.com/drive/folders/1xLi9ciMGQ0UR5HBdpFo4NmHUIXmULKHh) 6개가 이미 있으면 해시만 확인한다. 직접 받기 권한이 제한된 경우 models/drive.json의 파일명대로 models/에 둔다. 18081 포트의 전용 서버를 사용하므로 한 번에 한 실험만 실행한다. 전체 검증은 ./run.sh selection --split val 로 수행한다. 시험 결과를 모델 선정이나 재학습에 사용하지 않는다.

## exp04

### 실행 결과를 다시 학습한 이유

exp03의 정답은 함수 선택과 첫 대사였다. 실제 실행 결과가 나올 때까지는 입력한 음식과 다른 행동으로 보정됐는지, 장치가 응답했는지 알 수 없다. exp04는 같은 Qwen3 0.6B exp03 LoRA 어댑터에서 이어서 최초 판단 1,013행과 결과 보고 2,265행을 학습했다. 4에포크, 학습률 0.00005, 실질 배치 16, 시드 12로 820회 업데이트했다. [학습 자료](https://drive.google.com/drive/folders/1pYcVYeuWXs8gPBI_CKk6Zzway-sIs1fG)와 [체크포인트 및 검증 기록](https://drive.google.com/drive/folders/1oSGqttqwGpyIuTLswz_720H8-tTNRo-x)을 참조한다.

### Jetson 검증과 선정

| 가중치 | MiB | 판단 일치 / 41 | 성공 보고 / 31 | 실패 보고 / 26 | 미확인 보고 / 26 | 판단 p95 (ms) | 보고 p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| exp03 Q8_0 | 609.82 | 36 | 22 | 0 | 0 | 938 | 742 |
| exp04 F16 | 1142.68 | 36 | 28 | 26 | 26 | 2489 | 1517 |
| **exp04 Q8_0** | **609.82** | **36** | **29** | **25** | **26** | **941** | **620** |
| exp04 Q4_K_M | 378.33 | 27 | 25 | 13 | 19 | 962 | 642 |

[검증 집계](exp04-val.csv) · [문항별 기록](exp04-val-cases.csv) · [그래프](exp04-val.png)

- 각 규칙에서 시드 12로 한 건씩 선택했다. 판단 입력은 런타임의 힌트와 프롬프트를 사용했다. 정답 함수명과 인자가 모두 일치해야 하며 호출 생략도 채점했다. 잘린 응답은 오답이다.
- 첫 판단의 오답과 독립적으로 같은 참조 함수와 합성 tool 결과를 제공했다. 성공 31행에 보정 후 성공 4행과 조회 1행이 포함된다. 별도 프로그램이 exp03에도 실패·미확인 결과를 제공했다. 기존 실물 exp03이 실패 보고를 시도했다는 의미는 아니다.
- 보고 통과는 서버 오류·재호출이 없고 [자동 검사](../../llm/report.py)를 통과한 경우다. 한글 형식, 캐릭터 어미, 음식·수치·수면 모순 및 실패와 미확인 표현 등을 확인한다. 의미상 정확성, 자연스러움과 실물 성공률은 이 수치로 판단할 수 없다.
- 각 모델을 Jetson의 별도 llama-server에서 실행했다. 문맥 4096, GPU 레이어 99, 슬롯 1, CPU 스레드 2, temperature 0, 사고 모드 끔, 워밍업 2회, 측정 1회다. 입력별 전송부터 응답 수신까지 측정했다. 캐시와 동시 실행 서비스가 지연에 영향을 줄 수 있다. 특히 Q4 초반에는 별도 가중치 변환도 일부 겹쳤다.
- 판단 일치, 보고 통과, 각 단계 p95 및 용량을 비교했다. exp04 Q8_0은 F16과 정답 수 및 통과 수가 같고 두 지연과 용량이 모두 작았다. Q4_K_M은 용량이 가장 작지만 함수 판단 9건을 더 틀렸다. 판단 일치 수, 보고 통과 수, 판단 p95, 보고 p95, 크기 순으로 exp04 후보를 선정했다. 독립 시험은 선정에 사용하지 않는다.

### 선정 후 별도 시험

[시험 집계](exp04-test.csv) · [문항별 결과](exp04-test-cases.csv) · [기존 exp03 시험](results/llm/20261214-035511-exp03-q8-first-test-638504/rows.jsonl)

원본 상황은 학습 1,013건, 검증 247건, 시험 240건으로 나뉜다. 세 분할 사이에 중복된 상황 ID와 그룹은 없었다. exp03과 exp04의 판단 입력 및 정답을 대조하고 시험 240건은 기존 노트북 방식으로 입력 해시까지 확인했다. 시드 12는 규칙당 1건을 뽑을 때 사용한다. 시험의 첫 판단은 전수 검사했다. 두 차례 중단된 부분 실행은 제외하고 323건을 완주한 결과만 집계했다.

| Jetson 모델 | 노트북 기준 일치 | 잘린 응답을 오답 처리한 일치 / 전체 | 호출 누락 | 불필요한 호출 |
| --- | ---: | ---: | ---: | ---: |
| exp03 Q8_0 | 206/240 (85.8%) | 205/240 | 9 | 21 |
| **exp04 Q8_0** | **214/240 (89.2%)** | **214/240** | **7** | **19** |

노트북 기준으로 18건이 오답에서 정답으로, 10건이 정답에서 오답으로 바뀌었다. exp03은 함수가 맞았지만 생성이 잘린 응답 1건이 있었다. exp04는 잘린 응답이 없었다.

시험에서 규칙별로 고른 41개 상황의 보고 83건은 같은 참조 도구 결과를 제공해 따로 평가했다. 성공 27/31건, 실패 25/26건, 미확인 25/26건으로 **77/83건(92.8%)**이 자동 검사를 통과했다. 성공을 부정한 대사 4건, 실패와 미확인을 구분하지 못한 대사 각각 1건이 차단됐다. 함수 재호출은 없었다. 이 검사로 실제 장치의 성공률이나 사람이 느끼는 자연스러움을 측정할 수는 없다.

| exp04 Q8_0 단계 | HTTP 평균 | p95 | 입력 처리 평균 | 토큰 생성 평균 | 생성 시간 비중 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 판단 240건 | 628.3 ms | 907.3 ms | 69.4 ms | 542.3 ms | 86.3% |
| 보고 83건 | 489.9 ms | 646.5 ms | 102.4 ms | 370.2 ms | 75.6% |

두 단계 모두 응답 시간에서 토큰 생성이 차지하는 비중이 가장 컸다. 평균은 각 표본의 HTTP 요청부터 응답까지이며, 입력과 생성은 서버의 내부 시간이다. 두 표본을 더해 게임 전체 응답 시간을 구할 수 없다. 동시에 동작한 다른 서비스까지 포함해 Jetson 전체 RAM 최대 6,243 MB, 평균 입력 전력 18.41 W를 측정했다. 200 ms 주기 총 929개 표본이며 모델 단독 사용량과 구분한다.

### 재현 방법

1. 이 폴더에서 `./run.sh models --fetch`로 exp03을 준비한다. `reference/exp04/`에 위 링크의 `used_train.jsonl`, `val.jsonl`, `test.jsonl`, `boodi-exp04-epoch4-Q8_0.gguf`를 둔다. 파일과 모델을 Git에 추가하지 않는다.
2. F16과 Q4_K_M을 재생성할 경우 [Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B/tree/c1899de289a04d12100db370d81485cdf75e47ca)의 모델, 설정, 토크나이저를 `base/`에, 4에포크의 `adapter_config.json`, `adapter_model.safetensors`를 `adapter/`에 둔다. 두 폴더 모두 `reference/exp04/` 아래에 둔다. Jetson의 PyTorch 2.8, safetensors, 변환기 의존성(Transformers 4.57.6 등), llama.cpp b13209를 사용한다. 병합 스크립트는 해당 원본과 어댑터 해시만 허용한다. 병합본을 직접 Q8_0으로 내보내 Drive 파일과 바이트 단위로 일치함을 확인했다.
3. 아래 명령은 빈 실험 디렉터리에서 실행한다. 재측정할 때는 기존 eval 폴더를 별도 보관한다. 자동 채점은 실험 폴더의 JSONL이 모두 남아 있을 때 재실행할 수 있다.

~~~bash
P="$PWD/reference/exp04"
LLAMA="$HOME/llama.cpp-b13209"
PY=../../.venv/bin/python
"$PY" scripts/merge_exp04.py "$P"
"$PY" "$LLAMA/convert_hf_to_gguf.py" "$P/merged" --outtype f16 --outfile "$P/exp04-F16.gguf"
"$LLAMA/build/bin/llama-quantize" "$P/exp04-F16.gguf" "$P/exp04-Q4_K_M.gguf" Q4_K_M 2

./run.sh exp04 "$P" --model models/qwen3_0.6b_exp03-Q8_0.gguf --label exp03-Q8
./run.sh exp04 "$P" --model "$P/exp04-Q4_K_M.gguf" --label exp04-Q4
./run.sh exp04 "$P" --model "$P/exp04-F16.gguf" --label exp04-F16
./run.sh exp04 "$P" --model "$P/boodi-exp04-epoch4-Q8_0.gguf" --label exp04-Q8
./run.sh exp04 "$P" --summary exp03-Q8 exp04-F16 exp04-Q8 exp04-Q4
./run.sh exp04_plot "$P/exp04-val.csv" "$P/exp04-val.png"
./run.sh exp04 "$P" --split test --model "$P/boodi-exp04-epoch4-Q8_0.gguf" --label exp04-Q8
./run.sh exp04 "$P" --split test --summary exp04-Q8
~~~

기존 `./run.sh final`은 exp03에서 생성한 별도 스트레스 시험용이다. 여기에 제시된 실험은 실제 exp04 데이터에 맞춘 `./run.sh exp04`를 사용한다.

## 6. 음식 인식과 보드 자원

Jetson Orin Nano Super의 MAXN_SUPER 모드에서 YOLO26n 사전학습 가중치 한 벌을 비교했다. 음식 5종은 바나나·사과·오렌지·브로콜리·당근이다. 추가 학습은 하지 않았다. 팀의 jetson/yolo/README.md에 따라 Jetson의 work/에 yolo26n.pt와 정적 FP32 yolo26n.onnx, 음식 사진·라벨과 YAML을 준비한다. 세 엔진은 같은 ONNX에서 출발한다. INT8 변환에는 ONNX Runtime 1.23.2도 사용했다.

~~~bash
./run.sh yolo
./run.sh vision-build FP32 && ./run.sh vision-build FP16 && ./run.sh vision-build INT8 && \
    ./run.sh yolo --measure PT FP32 FP16 INT8
# 바로 위 명령으로 생성된 결과 디렉터리를 사용한다.
RUN=$(ls -dt results/yolo/*-precision-* | head -1)
./run.sh vision-compare "$RUN"
./run.sh vision-game "$RUN"
# 이전 배포본은 별도 프로세스로 비교한다. PR 체크아웃에서 실행하는 예시다.
./run.sh vision-game "$RUN" --before ../yolo/work/yolo26n_fp16.engine
PYTHONPATH=scripts python3 -c 'from figures import yolo; import sys; yolo(sys.argv[1])' "$(basename "$RUN")"
~~~

- 분석용 vision/에서만 엔진을 만든다. 독립 폴더에서 실행할 때는 --before 뒤에 보관한 기존 엔진 경로를 지정한다. 이전 엔진을 확인하지 않을 때는 --before가 붙은 줄을 생략한다. 새로 측정한 결과를 확인하기 전에는 실행 중인 서버의 모델을 바꾸지 않는다.
- TensorRT 10.3에서 TF32를 끄고 작업 공간을 512MiB로 설정했다. TensorRT 10.3의 내장 보정 중 그래프 최적화 오류가 발생했다. INT8은 ONNX Runtime에서 사진 100장을 RGB, 0~1 범위로 변환해 MinMax 방식으로 보정했다. 합성곱 입력과 채널별 가중치에 대칭 INT8 양자화·역양자화 연산을 명시했다. 평가용 210장과 해시가 겹치지 않는다. 정밀도 이름은 빌드 옵션이며 각 레이어의 실제 자료형에는 차이가 있을 수 있다.
- 정확도는 평가용 210장 전체를 대상으로 했다. 시간은 파일명순 앞 200장을 3회 반복해 600회 측정했다. 각 구성에 100회 예열을 먼저 수행했다. 입력은 640×640, 배치는 1이다. 장당 시간은 파일 읽기, 전처리, 추론, 후처리와 동기화를 포함하며 웹캠 촬영, 투표, LLM, BLE는 제외한다.
- 서비스 실행을 유지했고 클럭은 고정하지 않았다. RAM과 전력은 보드 전체 수치다. [엔진과 데이터 해시](results/yolo/20261214-043021-precision-556679/config.json), [반복별 시간](results/yolo/20261214-043021-precision-556679/trials.csv), [음식별 AP50](results/yolo/20261214-043021-precision-556679/classes.csv), [단일 프레임 시험](results/yolo/20261214-043021-precision-556679/game-frames.csv)에서 원자료를 볼 수 있다.

| 구성 | mAP50 | mAP50–95 | 추론 평균 | 장당 평균 / p95 | FPS | 최대 RAM | 평균 전력 |
|---|---:|---:|---:|---:|---:|---:|---:|
| PyTorch FP32 | 0.3714 | 0.2518 | 28.91ms | 38.99 / 42.59ms | 25.65 | 6,050MB | 10.15W |
| TensorRT FP32 | 0.3714 | 0.2518 | 25.39ms | 44.76 / 53.74ms | 22.34 | 6,168MB | 7.29W |
| TensorRT FP16 | 0.3711 | 0.2518 | 12.61ms | 29.12 / 35.42ms | 34.34 | 6,184MB | 6.47W |
| TensorRT INT8 | 0.3474 | 0.2308 | 15.20ms | 32.53 / 39.73ms | 30.74 | 6,222MB | 6.32W |

[파레토 후보](results/report/vision-pareto.png)는 PyTorch FP32, TensorRT FP32, TensorRT FP16이다. mAP50–95가 최고점에서 0.005 이내인 후보 중 장당 시간 p95가 가장 짧은 **TensorRT FP16**을 택했다. 이 허용 폭은 이번 배포의 판단 기준이다. 통계적 동등성을 뜻하지 않는다. [장당 처리 시간](results/report/vision.png)에서 PyTorch FP32 대비 추론 평균은 56.4%, 장당 평균은 25.3% 줄었다.

실제 게임의 FoodVision.detect로 평가 사진 210장을 한 장씩 입력했다. 정답에 여러 음식 종류가 있으면 multiple로 비교했다. TensorRT FP16의 분류 결과는 115건이 일치했다. 이 수치는 단일 프레임의 종류 일치이며 검출 상자의 mAP 및 실제 5프레임 투표 성공률과 다르다. [이전 두 구성 측정](results/yolo/20261214-034912-precision-114116/metrics.csv)과 yolo.csv는 기존 엔진으로 진행했던 별도 실험이다.

### 선정과 설치

PyTorch FP32를 변환 전 기준으로 사용했다. TensorRT FP32는 추론 평균이 3.52ms 짧았으나 추론 외 구간이 10.08ms에서 19.37ms로 늘어 장당 시간은 5.77ms 길어졌다. 같은 TensorRT에서 FP32를 FP16으로 변경하면 추론 평균은 25.39ms에서 12.61ms로, 장당 시간은 44.76ms에서 29.12ms로 줄었다. FP16은 최고 mAP50–95인 TensorRT FP32와 0.000067 차이였고 세 번 모두 p95가 가장 짧았다. INT8은 용량이 4.72MiB로 가장 작았지만 FP16에 비해 mAP50–95가 0.0210 낮고 p95는 4.31ms 길었다. FP16 대비 INT8의 AP50 하락 폭은 오렌지가 0.0473으로 가장 컸다.

이전 FP16 엔진의 [단일 프레임 검사](results/yolo/20261214-043021-precision-556679/previous-frames.csv)는 116/210, 새 FP16은 115/210이었다. 실제 게임에서 지정한 음식 종류를 맞히는지 보는 보조 검사로, 이전 배포본보다 정확도가 개선됐다는 근거는 없다. 새로 비교한 네 구성은 같은 조건에서 선정했고, 이전 배포본은 TF32 설정이 달라 파레토 비교에 포함하지 않았다.

측정한 Jetson에서 `./run.sh vision-install "$RUN"`으로 엔진을 설치한다. 네 구성의 측정을 다시 검증하고, 선정된 파일의 SHA-256이 일치할 때만 로컬 `jetson/yolo/work/yolo26n_selected.engine`을 교체한다. 원래 `yolo26n_fp16.engine`은 남겨 둔다. 새로 기동한 Vision 서비스에서 선택 파일에 맞춰 TF32를 비활성화한다. 게임·시뮬레이터가 선택 파일을 읽으며 기존 서비스 전환 방법은 팀 저장소의 jetson/yolo/README.md에 정리했다. 이 장치에서는 게임 컨테이너의 VisionClient가 웹캠의 JPEG와 검출 결과를 수신했다. 해당 요청은 음식 미검출로 응답했으며 게임 상태를 갱신하지 않았다.

## 7. 실물 통합 시간

[exp04 Q8_0 실물 주기 점검 1건](exp04-runtime.csv)에서 배고픔에 대한 react 명령은 Nano가 실행 완료를 응답했다. Jetson 세션 처리 2,948.3 ms 중 1차 판단 1,233.7 ms, 검증 1.7 ms, BLE 명령과 응답 대기 848.6 ms, 2차 보고 831.1 ms, 기타 33.1 ms였다. 보고가 성공한 결과를 부정해 런타임에서 차단하고 검증된 1차 대사를 썼다. 동작을 다시 실행하지 않았다.

게임 처리 구간의 종료 로그 시각에서 세션 시간을 뺀 범위에 들어오는 tegrastats 표본 15개에서 보드 RAM은 최대 5,993 MB였다. 이 사례는 타이머로 시작하며 카메라를 사용하지 않는다. 밥 주기의 영상 인식이 포함된 반복 실험, 실제 화면 갱신까지의 측정과 구분한다.

./run.sh audit 은 기존 SQLite를 읽기 전용으로 열고 사용자 입력과 식별자를 제외한 단계별 집계만 남긴다. 115건의 기존 AI 기록에는 모든 단계의 시각이 없어 전체 응답 시간을 산출하지 않았다.

실물 반복 측정은 기존 팀 start-pi AI 런타임에서만 진행한다. trace-runtime.sh start와 restore는 게임 컨테이너를 재생성하므로 진행 중인 게임과 시연을 마친 뒤 실행한다. check는 설정 문법만 확인한다.

~~~bash
./trace-runtime.sh check
./trace-runtime.sh start
# 같은 음식과 조명에서 밥 주기를 20회 반복한다.
./trace-runtime.sh logs > calls1.log
./trace-runtime.sh restore
./run.sh trace calls1.log
~~~

호출 횟수를 바꾼 조건은 별도 파일에 기록한다. 대시보드에서 browser.js를 개발자 콘솔로 실행하고 window.boodiTiming.save()로 내려받은 browser.jsonl도 trace에 전달할 수 있다. 요청 시작 안내부터 최종 상태의 DOM 갱신까지 측정한다. Jetson 내부는 세션 처리 시작부터 종료까지다. 카메라와 인식, 1차 판단, Guard, BLE 명령과 상태 동기화, 2차 보고, 기타 시간으로 나눈다. BLE 시간에는 ACK 대기가 포함된다. 비동기 화면 갱신과 세션 시간을 서로 더하지 않는다. 첫 요청과 반복 요청, 실패와 성공은 별도로 기록한다. 실제 버튼 입력부터 화면 동작까지는 동일 영상에 두 시점을 촬영해 검증한다.

## 8. 병목 분석

~~~bash
./run.sh roofline --engine vision/yolo26n_fp16.engine
# 성능 카운터 사용이 허용된 환경에서만
./run.sh roofline --engine vision/yolo26n_fp16.engine --ncu --skip 0 --count 3
~~~

trtexec으로 전송을 제외한 GPU 실행을 739회 측정했다. 중앙값은 4.055ms, p95는 4.070ms다. [별도 레이어 계측 결과](results/roofline/20261214-043322-yolo26n_fp16-448353/layers.csv)와 일반 추론 지연은 합산하지 않는다.

[Roofline](https://docs.nvidia.com/nsight-compute/ProfilingGuide/index.html#roofline)은 같은 정밀도·전력 조건의 연산 상한과 DRAM 대역폭을 사용한다. counters-template.csv의 열에 같은 커널의 실측치를 넣는다. FLOP 수는 연산 종류와 Tensor Core 사용 여부에 따라 검토한다. INT8 TOPS를 FP16 GFLOP/s로 대입하지 않는다.

~~~bash
./run.sh roofline --csv measured.csv --peak-gflops "$PEAK" --bandwidth-gbs "$BW" --source "$SOURCE"
~~~

연산 집약도는 FLOP 수를 DRAM 읽기와 쓰기 바이트 합으로 나눈 값이다. 성능 상한은 연산 상한과 대역폭×연산 집약도 중 작은 값이다. Jetson Orin의 DRAM 바이트 수는 관리자 권한으로도 제공되지 않았다. [Nsight Compute 추가 계측](bottleneck/README.md#gpu-커널-측정과-일반-추론-재검사)에서는 정상 실행의 382건을 사용했다. 구간당 L2 캐시 요청량은 평균 268.05MiB였다. 중단된 이전 실행은 별도로 기록했다. 일반 추론 재검사 738회에서 GPU 시간 중앙값은 4.051ms였다.

## 결과 보관

./run.sh package 로 공유용 ZIP을 만든다. 모델 가중치, 카메라 사진, 원본 노트북과 일반 대화·장치 로그, DB와 수동 평가 원문은 제외한다. 공유용 함수 평가 행에서는 생성 대사를 제거한다. 원본 폴더의 results/와 vision/ 전체를 그대로 게시하지 않는다. 분석 기준은 [기말 프로젝트 안내](https://drive.google.com/file/d/1qoB07sMY8jxjxr2ngzOYARDlisI9LGU7/view) 7.1절과 [Jetson 측정 강의](https://drive.google.com/file/d/17IU1MvBD1BokIImvvhT_S26EZAIXS5X7/view)다.
