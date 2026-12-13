# Jetson 모델 학습 소스 대조 및 보관

## 목적과 범위

팀 Drive의 학습·변환·확인 코드를 GitHub에서 검토할 수 있도록 [LLM 자료](../../../llm/README.md)에 정리한다. [Jetson 구성](../../components/jetson.md), [LLM 계약](../../specifications/llm-interface.md), [보안 지침](../../guidelines/security.md), [검증 기록](../../../jetson/analysis/README.md#exp04)을 기준으로 삼는다. 배포 모델, 장치 동작, DB와 API는 유지한다.

## 작업 및 완료 기준

- [x] 팀 폴더와 압축 목록을 확인하고 원본 내용과 저장소를 비교한다.
- [x] 중복을 제거하고 누락된 셀과 파일을 보관한다. 새로 실행할 때 달라지는 설정과 외부 입력을 명시한다.
- [x] 노트북 형식, 코드 구문, 원본 대조, 민감 정보와 출력 제외, 관련 회귀 검사를 확인한다.

원본별 경로와 차이를 설명하고 검증 결과와 미확인 범위를 기록하면 완료한다.

## 결과

- 팀 프로젝트 폴더를 재귀적으로 조사하고 ZIP 3개의 파일 목록을 대조했다. 수업 자료와 모델이 생성한 파일은 팀 작성 코드에서 제외했다. 노트북 12개 중 4개는 다른 사본과 SHA-256이 같았다. 데이터 ZIP의 Python 파일도 압축 해제본과 동일했다.
- [노트북 목록과 사본 변경점](../../../llm/colab/README.md)에 기존 3개와 새 노트북 5개, 참고용 Python 파일 1개를 정리했다. 서비스 코드와 모델 선택은 유지했다.
- 노트북 8개를 nbformat으로 검증하고 코드 76셀을 IPython 변환 후 컴파일했다. 문서에 기재한 기본 설정과 누락된 EPOCHS 초기화를 제외하고 Drive와 셀 순서·코드가 일치했다. 출력과 자격 증명 패턴을 점검했다.
- exp04 학습 노트북 3개의 데이터 로더로 ZIP을 읽었다. 학습 3,278건, 검증 772건, 시험 747건 사이에 중복 그룹이 없고 학습 입력 해시가 저장된 run.json과 일치했다. 참고 함수의 이유 보정, 인자 변경, 상태 조회도 확인했다.
- 저장소 루트에서 `./jetson/analysis/run.sh test` 31건, `python3 -m unittest discover -s llm/tests -v` 30건, `python3 -m unittest jetson.verification.test_exp04_report -v` 5건을 통과했다.

## 검증 범위

Colab 인증·GPU 재학습과 GGUF 재변환은 실행하지 않았다. Drive 원본과 이미 배포된 모델은 변경하지 않았다.
