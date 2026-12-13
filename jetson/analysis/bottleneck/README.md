# Jetson의 밥 주기 지연과 센서 결합 효과

2026년 12월 14일, 팀 main 1ae948a의 게임 세션과 Qwen3 0.6B exp04 Q8_0 및 YOLO26n TensorRT FP16을 사용했다. Orin Nano Super의 전력 모드는 MAXN_SUPER이고 클럭은 고정하지 않았다. [모델 선정과 시험 분할](../README.md)은 기존 결과를 유지한다. 이번 시험으로 모델을 다시 선정하거나 게임 설정을 바꾸지 않았다.

## 밥 주기에서 오래 걸리는 단계

![공개 사진을 반복 재생하고 가상 장치로 응답한 세션의 구간별 시간](replay.png)

| 판정 | 요청 수 | 영상 평균 | 판단 평균 | 보고 평균 | 세션 평균 | 중앙값 | p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 바나나 확정 | 10 | 51 | 624 | 432 | 1,137 | 1,132 | 1,440 |
| 미검출 | 10 | 3,022 | 633 | 호출 없음 | 3,678 | 3,760 | 3,921 |

단위는 ms다. 실제 GameSession의 밥 주기 진입부터 세션 처리 반환까지 벽시계 경과 시간을 쟀다. 입력은 미리 읽은 공개 사진을 프레임마다 반복한 것이다. 로컬 HTTP로 영상 판정, JPEG 처리, 모델 호출과 검증, 임시 SQLite 반영, 필요한 경우 가상 장치 응답과 2차 보고를 거쳤다. 웹캠 기동과 노출 보정, 실제 무선·장치 시간, MQTT 전송과 브라우저 표시 시간은 제외했다. 세션 시작 전 초기 상태 동기화도 제외했다. [요청별 기록](replay/events.csv)의 빈 단계는 호출하지 않았다. p95는 오름차순 ⌈0.95n⌉번째로 각 10건에서는 최댓값과 같다.

- 바나나 확정 10건 모두 먹기와 상태 동기화를 실행했다. 가상 응답은 20/20건이며 포만감은 매번 30에서 50으로 올랐다. 두 LLM 호출이 합쳐서 92.8%다. 첫 건은 1,440ms, 나머지 9건의 평균은 1,104ms다. 모델을 이미 올린 상태여서 최초 기동 시간은 알 수 없다.
- 미검출 10건 모두 장치 명령과 2차 보고 없이 포만감 30을 유지했다. 영상 판정이 82.2%로 3초 제한 시간의 영향이 크다. 첫 건 3,921ms, 이후 평균 3,651ms다. 실행 기록의 success는 요청 처리가 끝났다는 뜻이다. 실제 먹기는 action과 상태 변화로 확인했다.
- [측정 구간 전체의 보드 자원](replay/resources.json)은 200ms 간격 234표본에서 RAM 최대 6,910MB, 스왑 최대 3,398MB, 입력 전력 평균 12.12W였다. 사진 교체·초기화와 동시 실행 서비스가 포함돼 있다. 애플리케이션 단독 전력이나 요청당 에너지로 환산하지 않았다.
- 첫 번째 프레임 시험에서 정답이 바나나 한 종류인 45장 중 신뢰도 0.5 이상 바나나로 나온 앞 10장과 미검출 앞 10장을 교대로 처리했다. 부기는 깨어 있고 포만감 30, 행복도·체력 각 50, 온도 24°C, 습도 55%다. 두 경로가 얼마나 자주 일어나는지나 실제 영상에서 투표가 얼마나 정확한지는 이 표본으로 추정할 수 없다.

### 실물과 재생의 경계

[추가 실물 기록](device.csv)에서 웹 놀이 1건은 6,599ms, 실행 응답은 3/3건이었다. 이 중 명령 응답은 1,250ms, 상태 동기화는 302ms였다. 나머지 구간 중 별도 분류되지 않은 3,230ms에는 흔들기를 기다리는 시간이 포함된다. 주기 점검 1건은 2,525ms, 명령 응답은 868ms였다. [이전 주기 점검](../exp04-runtime.csv)은 2,948ms로 2차 대사 대신 1차 대사를 사용했다. 동작과 사용자 대기 조건이 달라 실물 사례의 평균을 내거나 재생 값에 BLE 시간을 더하지 않았다. 실물 카메라에서 시작해 Nano 실행과 화면 갱신을 포함한 반복 시험은 남았다. [실물 측정 절차](../README.md#7-실물-통합-시간)를 따른다.

## 모델 내부 지연

![출력 토큰과 생성 시간, YOLO 합성곱 Roofline 추정](models.png)

- [기존 독립 시험 323행](timing.csv)을 공개한 문항 ID·입력 해시·시간과 대조했다. 판단 240건의 평균 628.28ms 중 토큰 생성이 542.28ms(86.31%), 보고 83건의 489.90ms 중 생성이 370.18ms(75.56%)였다. 평균 생성률은 각각 70.10, 70.58토큰/초다. 출력 토큰 수를 설명 변수로 하는 절편 포함 최소제곱 직선의 기울기는 각각 13.60, 13.71ms/토큰이다. 생성 시간과 출력 길이는 같은 추론에서 측정됐다. 짧은 보고를 비교할 때에는 지연과 함께 이유 누락과 거짓 성공 보고도 검사해야 한다.
- [배포용 검출기](frames/frames.csv)의 100장 예열 후 같은 210장을 3회씩 처리했다. 회차별 평균은 31.32, 29.93, 30.13ms다. 전체 평균 30.46ms 중 JPEG 읽기·복호화 8.51, 전처리 4.92, 추론 12.64, 후처리 2.97, 나머지 1.41ms였다. 중앙값은 30.11ms, p95는 35.98ms다. 파일 읽기가 없는 사진 재생의 한 프레임과 직접 비교할 수 없다.
- [TensorRT 단독 재측정](engine/gpu.json)은 입출력 전송을 제외한 736회에서 중앙값 4.055ms, p95 4.318ms였다. [별도 레이어 계측](engine/layers.csv)의 첫 입력 형식 변환은 0.176ms(전체 레이어 시간의 3.70%)였다. 이 계측 실행을 세션 시간이나 프레임 시간에 더하지 않는다.
- [CUDA 기준 시험](engine/ceilings.csv)은 각 연산을 2초 이상 예열한 뒤 200회씩 3묶음으로 실행했다. 32MiB 복사에서 읽기와 쓰기 양쪽을 포함한 유효 대역폭의 중앙값은 95.39GB/s다. 2,048차 정방행렬곱(FP16 입력과 출력, FP32 누산)의 중앙값은 8,286.84GFLOP/s다. 이 두 벤치마크의 비율은 86.87FLOP/byte다. 장치의 사양상 최고치와 구분한다.
- [합성곱 97개](engine/conv.csv)의 연산 수는 가중치 개수 × 배치 × 출력 높이 × 출력 너비 × 2로 근사했다. 채널 정렬을 반영해 입력·출력·가중치·편향을 각 1회 옮긴다고 뒀다. 소요 시간에는 융합 연산이 포함되며 연산량에는 합성곱만 포함했다. 기준선은 min(행렬곱 성능, 복사 대역폭 × 연산 집약도)이다. 분기점 왼쪽 62개가 전체 레이어 계측 시간의 39.57%를 차지했다. 바이트 가정을 절반 또는 두 배로 바꾸면 34개(21.95%) 또는 94개(56.63%)다. Jetson Orin의 DRAM 전송량은 아래의 추가 계측에서도 제공되지 않았다. 지연이 큰 저집약도 계층을 후속 계측 대상으로 좁히는 데 쓴다.

## GPU 커널 측정과 일반 추론 재검사

![YOLO26n의 GPU 커널 시간과 L2 요청량](kernels.png)

**Nsight Compute 2024.3.1로 커널 382건의 시간과 L2 요청 섹터 수를 측정했다.** 배포용 TensorRT FP16 엔진에 trtexec의 임의 입력(1×3×640×640)을 주고 호스트와 GPU 사이의 입력·출력 전송을 제외했다. 커널 이름과 grid·block 차원의 전체 순서를 대조했다. [191개 호출](engine/kernels.csv)이 두 번 연속 나타났고 각 호출을 한 번씩 계측했다. 하나의 세션에서 얻은 두 구간이다. 208개 TensorRT 레이어와 191개 GPU 커널을 순서대로 대응시키지 않았다.

| 이름으로 분류한 연산 | 구간당 호출 수 | 시간 합 평균 | 시간 비중 | L2 요청량 평균 | L2 비중 |
|---|---:|---:|---:|---:|---:|
| 합성곱·행렬곱 | 101 | 7.55ms | 60.2% | 186.98MiB | 69.8% |
| 텐서 배치 변환 | 46 | 2.39ms | 19.1% | 40.81MiB | 15.2% |
| 원소별 연산 | 26 | 1.12ms | 8.9% | 25.40MiB | 9.5% |
| 기타·융합 | 18 | 1.49ms | 11.8% | 14.87MiB | 5.5% |
| 전체 | 191 | 12.55ms | 100% | 268.05MiB | 100% |

- [두 구간의 커널 시간 합](engine/launches.csv)은 12.605ms와 12.494ms였다. L2 요청량은 8,782,424섹터와 8,784,798섹터에 [섹터당 32바이트](https://docs.nvidia.com/nsight-compute/ProfilingGuide/#memory-chart)를 곱한 268.02MiB와 268.09MiB다. 각 비율은 두 구간을 합쳐 계산했다. L2 요청량에는 캐시 적중과 같은 주소의 반복 요청도 포함된다. 모델 크기나 RAM 사용량, DRAM 읽기·쓰기 바이트와 구분한다.
- 합성곱·행렬곱이 두 지표에서 가장 큰 비중을 차지했다. 배치 변환도 46건에 걸쳐 커널 시간의 19.1%였다. 변환을 줄인 엔진으로 같은 사진 210장의 정확도와 실제 지연을 비교할 근거다. 이 비율을 그대로 단축 가능한 시간으로 해석할 수 없다.
- 한 구간에서 23건은 스레드 블록 수가 GPU의 다중 프로세서(SM) 8개보다 작았다. 커널 시간 중 비중은 13.1%다. 이들 호출은 단독으로 모든 SM에 블록을 배정할 수 없다. SM당 실행 물량을 나타내는 launch__waves_per_multiprocessor가 1 미만인 87건(34.4%)에는 이 23건이 포함된다. 두 비율을 합산하거나 GPU의 전체 유휴 시간으로 해석하지 않는다. [NVIDIA의 실행 지표 설명](https://docs.nvidia.com/nsight-compute/ProfilingGuide/#metrics-reference)
- 계측 중 캐시 초기화와 클럭 고정을 해제했다. 커널별 SM 주파수의 평균은 304.46MHz였다. 같은 엔진에서 프로파일러를 끈 [일반 추론 재검사 738회](engine/recheck.csv)의 GPU 시간은 중앙값 4.051ms, p95 4.081ms였다. 모델 지연은 일반 추론 결과로, 서비스 지연은 앞서 기술한 세션 시험으로 판단한다.
- 앞선 별도 실행은 세 번째 구간에서 NVMAP_IOC_GET_FD 오류와 LaunchFailed가 기록됐다. [482행 중 불완전한 마지막 100행을 제외](engine/partial/coverage.json)했다. 시간 값이 없던 마지막 한 건과 앞 99건이 해당한다. [남은 두 구간](engine/partial/launches.csv)은 재실행 4회와 기본 캐시 설정에서 측정했다. 정상 실행과 조건이 달라 표와 그림에 합산하지 않았다.
- 첫 실행에서 관리자 권한으로 요청한 dram__bytes_read.sum, dram__bytes_write.sum, dram__bytes.sum 세 열이 모두 없었다. [NVIDIA의 Jetson Orin 지원 답변](https://forums.developer.nvidia.com/t/dram-bytes-read-sum-is-n-a/326176)에 따르면 CPU와 GPU가 메모리를 공유하는 이 칩은 해당 DRAM 지표를 지원하지 않는다. 수치가 0개라는 것은 측정값이 없다는 의미다. 그래서 후속 정상 실행에서는 L2 지표를 사용했다. 기존 Roofline의 텐서 기반 추정은 별도로 유지했다.

## 온습도 입력이 행동에 미치는 영향

| 주입한 온도 | 기대 행동 | 인식만 | 인식과 온습도 |
|---|---|---:|---:|
| 24°C | 바나나 먹기(F9) | 24/24 | 24/24 |
| 31°C | 더위로 거절(F7) | 0/24 | 24/24 |

[입력별 기록](fusion/pairs.csv)은 Guard 적용 전 단일 함수명과 인자 전체를 정답 규칙과 대조한 결과다. 첫 프레임 시험에서 정답 음식이 바나나 한 종류인 45장 중 바나나를 신뢰도 0.5 이상으로 인식한 24장을 사용했다. 21장은 조건을 충족하지 않았다. 한성냥이의 식탐 40, 포만감 30, 습도 55%를 고정했다. 인식 단독 조건에서는 환경과 더위 힌트를 모두 빼고 두 온도의 요청 본문이 같은지 확인했다. 같은 응답을 두 기준으로 채점해 총 72회 호출로 96행을 만들었다. 시드 12로 사진별 세 조건의 순서를 섞었다. 센서 값을 주입한 조건부 비교다. 31°C에서 인식만으로는 모두 먹기를 선택했다. 고온을 구별하는 정보와 힌트를 함께 추가한 효과이므로 두 요소의 개별 효과나 실물 LED·부저 성공률로 해석할 수 없다.

## 재현

저장소의 jetson/analysis에서 Python 3.10, Matplotlib과 Noto CJK 글꼴로 공개 결과를 다시 집계한다. 모델 파일이나 실물 장치는 필요 없다.

~~~bash
./run.sh bottleneck
./run.sh test
~~~

Jetson에서 다시 측정할 때는 기존 배포용 엔진, 동일한 공개 평가 사진·라벨 및 exp04 Q8_0 서버를 준비한다. [엔진·입력 기준](../results/yolo/20261214-043021-precision-556679/config.json)과 [모델 SHA-256](../exp04-test.csv)을 확인한다. 서버 별칭은 boodi-exp04다. 아래 실행은 별도 결과 폴더를 만들며 운영 DB와 장치에는 쓰지 않는다. 각 명령이 출력한 경로를 변수에 지정한다.

~~~bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
PY=../../.venv/bin/python
URL=http://127.0.0.1:18084
"$PY" scripts/profile_vision.py
# FRAMES는 방금 생성된 frames 폴더 경로
python3 scripts/fusion.py "$FRAMES/frames.csv" --url "$URL"
"$PY" scripts/replay.py "$FRAMES/frames.csv" --url "$URL"
./run.sh roofline --engine ../yolo/work/yolo26n_selected.engine
# ENGINE은 방금 생성된 roofline 폴더 경로
python3 scripts/conv_roof.py "$ENGINE"
/usr/local/cuda/bin/nvcc -O3 -arch=sm_87 scripts/ceilings.cu -lcublas -o "$ENGINE/ceilings"
"$ENGINE/ceilings" > "$ENGINE/ceilings.csv"
~~~

재측정은 서버 부하·캐시·클럭의 영향을 받는다. 새 폴더 안에 frames, fusion, replay, engine 이름으로 각 실행 결과를 두고 동일 시험의 timing.csv를 복사한 후 ./run.sh bottleneck 경로 로 집계한다. 시드 12는 조건 순서에만 적용한다. 기존 시험 원본을 보유한 경우 python3 scripts/export_timing.py 원본폴더 출력경로 로 시간 열을 다시 뽑을 수 있다. 원본 대화, 사진, 로그와 모델은 저장소에 넣지 않는다.

### 커널 재측정

공개 결과를 재집계할 때는 관리자 권한이 필요 없다. 새 커널 계측은 해당 Jetson에서 Nsight Compute에 권한을 줄 수 있을 때만 실행한다. SOURCE는 신뢰할 수 있는 배포 엔진을 준비하는 새 폴더, NEW는 위에서 사용한 새 결과 폴더다. 아래 준비 단계에서 Ultralytics 메타데이터를 제거한 뒤 검증한 엔진과 해시가 일치할 때만 진행한다.

~~~bash
set -e
SOURCE="$(mktemp -d)"
PYTHONPATH=scripts python3 - "$SOURCE" <<'PY'
import hashlib
import sys
from pathlib import Path
from export_ncu import PLAN
from yolo import SOURCE, bare_engine
plan = bare_engine(SOURCE / "yolo26n_selected.engine")
if hashlib.sha256(plan).hexdigest() != PLAN:
    raise ValueError("다른 엔진")
(Path(sys.argv[1]) / "engine.plan").write_bytes(plan)
PY
TRT=/usr/src/tensorrt/bin/trtexec
NCU=/opt/nvidia/nsight-compute/2024.3.1/ncu
NVIDIA_TF32_OVERRIDE=0 "$TRT" --loadEngine="$SOURCE/engine.plan" \
  --noDataTransfers --warmUp=500 --duration=3 --iterations=200 --exportTimes="$SOURCE/after.json"
sudo -v
sudo -H NVIDIA_TF32_OVERRIDE=0 "$NCU" --config-file off --clock-control none --cache-control none \
  --metrics gpu__time_duration.sum,sm__cycles_elapsed.avg.per_second,lts__t_sectors.sum \
  --launch-count 382 --page raw --print-units base --csv --log-file stderr \
  "$TRT" --loadEngine="$SOURCE/engine.plan" --noDataTransfers --warmUp=0 --duration=0 --iterations=5 \
  >"$SOURCE/trtexec.log" 2>"$SOURCE/ncu.log"
python3 scripts/export_ncu.py "$SOURCE" "${NEW:?새 결과 폴더 필요}/engine" --recheck "$SOURCE/after.json"
~~~

커널 이름과 블록·그리드 차원은 일치 여부 확인용 해시로 대체했다. 원본 로그의 장치명, 사용자 경로, 프로세스 번호는 공개하지 않는다. 정상 실행은 191개 호출이 같은 순서로 두 번 나타나고 L2 열이 있어야 한다. 실패한 최초 실행의 원본이 있는 경우에만 다음 명령으로 별도 검증한다. 복구 모드는 LaunchFailed가 기록된 실행에서 완전한 구간을 골라 정상 실행의 커널 순서와 대조한다. 두 실행의 계측값은 섞지 않는다.

~~~bash
python3 scripts/export_ncu.py "$INTERRUPTED" "$NEW/engine/partial" --recover-complete
./run.sh bottleneck "$NEW"
~~~
