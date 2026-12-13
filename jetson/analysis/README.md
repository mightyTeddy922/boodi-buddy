# 부디버디 1차 튜닝과 Jetson 추론 성능

1차 튜닝에서 선정한 모델은 **Qwen3 0.6B exp03 Q8_0**이다. 선정에는 검증셋을 사용했다. 별도의 시험 240건에서 Colab 모델은 212건, Jetson의 배포 모델은 206건을 맞혔다. 결과 보고를 위한 2차 학습본은 아직 비교하지 않았다.

## 분석 8개와 현재 범위

| 순서 | 비교할 내용 | 핵심 지표 | 현재 결과 |
|---|---|---|---|
| 1 | 튜닝 전후와 학습 과정 | 함수 완전 일치율, 검증 손실, 에포크 | [검증 247건](llm-tuning.png), [학습 곡선](results/epochs.png), [분할 확인](results/split-check.csv) |
| 2 | 모델과 양자화 형식 선정 | 일치율, 응답 p95, 용량, 파레토 후보 | [GGUF 6개 비교](results/selection-603c719991e3daee.png), [정확도와 지연](results/report/pareto.png) |
| 3 | 선정 모델의 일반화와 함수 유지 | 독립 시험 240건, 이벤트별 누락·과잉 호출 | [Colab 전후](results/colab-test.csv), [Jetson 오류](results/report/error-types.csv). 2차 학습 후 같은 시험을 반복한다. |
| 4 | 실제 실행 결과를 설명하는 능력 | 행동·이유·말투 일치, 재호출, 거짓 성공 보고 | 평가 코드 준비. 2차 학습본 미도착 |
| 5 | YOLO26n 추론 최적화 | mAP50, mAP50–95, AP50, 지연, FPS | [PyTorch FP32와 TensorRT FP16](results/yolo/20261214-034912-precision-114116/metrics.csv). TRT FP32·INT8 미측정 |
| 6 | 보드 자원 사용량 | RAM 최대, 평균 입력 전력, GPU 사용률과 온도 | [선정 모델 자원](results/llm/20261214-035511-exp03-q8-first-test-638504/resources.json) |
| 7 | 센서 입력부터 보고까지 | 단계별 평균·p50·p95, 장치 확인 비율 | [기존 처리 기록의 일부 단계](results/trace/20261214-034937-audit-579973/partial.csv). 전체 응답 실물 반복 시험은 남았다. |
| 8 | 병목과 Roofline | 생성 시간 비중, 레이어 시간, 연산 집약도, GFLOP/s | [FP16 레이어 분석](results/roofline/20261214-034829-yolo26n_fp16-787284/layers.png). DRAM 카운터 미측정 |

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

## 5. 추가 학습 모델이 도착했을 때

학습 단계와 호출 횟수를 구분한다. exp03의 1차 학습본도 실행 결과를 입력으로 하는 2차 호출을 할 수 있다. exp04 평가에는 실제 추가 학습본이 필요하다. 동일한 템플릿과 양자화로 가중치 차이를 비교한다.

~~~bash
./run.sh final --ft2 models/exp04-Q8_0.gguf --train2 /path/train2.jsonl --split rules41
# 검증으로 모델을 확정한 뒤
./run.sh final --ft2 models/exp04-Q8_0.gguf --train2 /path/train2.jsonl --split test
~~~

train2에는 각 행의 원본 학습 문항을 source_id 또는 id로 기록한다. 새로 만든 문항은 원본 출처를 검토해야 한다. ID 검사는 의미상 중복까지 보장하지 않는다. 같은 Qwen3 원본 GGUF가 있으면 --base 경로를 지정한다. 모델 파일명, 실제 양자화와 학습 이력은 실행 전에 확인한다. 기존 1차 파일의 재사용과 같은 가중치 간 비교는 거부한다.

- 함수 유지는 같은 240건에서 시험한다. 보고 품질은 함수 실행이 필요한 152건에 성공, 명시적 실패, 응답 유실을 각각 적용해 456건을 비교한다. 호출 생략과 get_status는 이 비교에서 제외한다. 확정된 참조 결과를 넣는 모의 평가이며 하드웨어를 제어하지 않는다.
- 실제 구현에서 성공에만 보내는 보고 요청을 실패와 유실로 넓힌 시험이다. 자동 통과율은 성공 조건에서만 표시한다. 재호출은 서버 측 tool_choice 제한에도 영향을 받는다.
- review.json에서 action_ok, reason_ok, tone_ok, false_success를 각각 0 또는 1로 기록한다. 판단 불가는 빈칸이다. 행동이 맞는지, 이유가 주어진 사실과 맞는지, 캐릭터 말투가 맞는지, 실패·유실에 성공을 주장했는지 확인한다. ./run.sh compare --pair 첫번째실험폴더 두번째실험폴더 로 다시 집계한다. 입력과 조건이 다르면 직접 비교하지 않으며, 수동 지표의 전후 차이는 전부 검토한 경우에만 계산한다.

## 6. 음식 인식과 보드 자원

팀의 jetson/yolo/README.md에 따라 준비한 work/의 원본 가중치와 음식 사진을 사용한다. ./run.sh yolo 는 분석용 vision/에 복사한 뒤 보정 100장과 평가 210장의 해시 중복을 검사한다. 엔진 변환은 이 Jetson에서 한다. 생성 파일은 vision/에만 둔다.

~~~bash
./run.sh resources idle --seconds 30
./run.sh yolo
./run.sh yolo --measure FP16 PT
# 별도 측정 시간에 엔진을 다시 만들고 네 구성을 비교
./run.sh yolo --build FP32 FP16 INT8 --measure PT FP32 FP16 INT8
~~~

이번에는 기존 FP16 엔진을 사용했다. 새로 만들 때는 TF32를 끈다. 설정이 다른 엔진을 혼합하지 않는다. 정밀도 이름은 빌드 옵션이며 모든 레이어의 자료형을 보장하지 않는다. 배치 1, 입력 640×640으로 100회 예열 후 200회씩 세 번 잰다. p50과 p95는 전체 600회에서 계산한다.

| 구성 | mAP50 | mAP50–95 | 추론 평균 | 장당 평균 / p95 | FPS | 보드 평균 전력 |
|---|---:|---:|---:|---:|---:|---:|
| PyTorch FP32 | 0.3714 | 0.2518 | 29.82ms | 39.94 / 43.69ms | 25.03 | 10.09W |
| TensorRT FP16 | 0.3719 | 0.2521 | 12.59ms | 29.15 / 35.23ms | 34.30 | 6.50W |

[장당 처리 시간](results/report/vision.png)은 파일 읽기와 전후 처리를 포함한다. 평균 추론 시간은 57.8%, 장당 시간은 27.0% 감소했다. FP16의 추론 외 구간은 16.57ms다. 실행 환경과 정밀도가 함께 달라졌으므로 정밀도만의 효과는 TensorRT FP32를 추가해야 구분된다. yolo.csv는 이전 20회 예열 실험의 기록이다.

## 7. 실물 통합 시간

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

trtexec으로 전송을 제외한 GPU 실행을 746회 측정했다. 중앙값 4.024ms와 p95 4.040ms다. 레이어별 별도 측정에서 첫 합성곱의 입력 형식 변환이 평균 0.172ms(3.6%)로 가장 길었다. 일반 추론 지연과 프로파일러가 켜진 시간을 합산하지 않는다.

[Roofline](https://docs.nvidia.com/nsight-compute/ProfilingGuide/index.html#roofline)은 같은 정밀도·전력 조건의 연산 상한과 DRAM 대역폭을 사용한다. counters-template.csv의 열에 같은 커널의 실측치를 넣는다. FLOP 수는 연산 종류와 Tensor Core 사용 여부에 따라 검토한다. INT8 TOPS를 FP16 GFLOP/s로 대입하지 않는다.

~~~bash
./run.sh roofline --csv measured.csv --peak-gflops "$PEAK" --bandwidth-gbs "$BW" --source "$SOURCE"
~~~

연산 집약도는 FLOP 수를 DRAM 읽기와 쓰기 바이트 합으로 나눈 값이다. 성능 상한은 연산 상한과 대역폭×연산 집약도 중 작은 값이다. 실제 커널 카운터가 없어 메모리 병목 여부는 미확정이다.

## 결과 보관

./run.sh package 로 공유용 ZIP을 만든다. 모델 가중치, 카메라 사진, 원본 노트북과 일반 대화·장치 로그, DB와 수동 평가 원문은 제외한다. 공유용 함수 평가 행에서는 생성 대사를 제거한다. 원본 폴더의 results/와 vision/ 전체를 그대로 게시하지 않는다. 분석 기준은 [기말 프로젝트 안내](https://drive.google.com/file/d/1qoB07sMY8jxjxr2ngzOYARDlisI9LGU7/view) 7.1절과 [Jetson 측정 강의](https://drive.google.com/file/d/17IU1MvBD1BokIImvvhT_S26EZAIXS5X7/view)다.
