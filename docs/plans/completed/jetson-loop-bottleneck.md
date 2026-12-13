# Jetson의 최종 모델과 전체 루프 병목 분석

[성능 분석](../../../jetson/analysis/README.md)에서 선정한 exp04 Q8_0과 YOLO26n TensorRT FP16을 대상으로 [최종 프로젝트 안내](https://drive.google.com/file/d/1qoB07sMY8jxjxr2ngzOYARDlisI9LGU7/view) E1, E4, E5 및 7.1절의 근거를 보완한다. [게임 규칙](../../specifications/game-rules.md)과 [모델 계약](../../specifications/llm-interface.md)은 변경하지 않는다.

- [x] 기존 측정치의 출처와 측정 범위를 확인한다.
- [x] 전체 루프와 모델 내부 지연을 분리하고 보드 자원 및 측정 한계를 기록한다.
- [x] 재현용 명령과 비식별화한 표·그림을 추가하고 원자료 재집계와 회귀 검사를 수행한다.

실행 로그 원문, 사용자 대화, 장치 식별자, 카메라 영상 및 모델 가중치는 공개하지 않는다. 실물·재생·추정 결과를 구별하고, 미측정한 하드웨어 카운터로 병목의 원인을 단정하지 않는다.

## 검증 기록

- [측정 범위와 재현 절차](../../../jetson/analysis/bottleneck/README.md) 및 [집계](../../../jetson/analysis/bottleneck/summary.json)를 남겼다. 기존 시험 323행과 일치하는지 검사했다. 공개 사진 630회 처리, 24장에 대한 온습도 조건 비교, 가상 ACK가 있는 세션 재생 20회와 실물 사례를 분리했다.
- GPU 기준 시험과 TensorRT 레이어 계측을 수행했다. Nsight Compute의 실제 DRAM 카운터는 관리자 권한이 없어 사용하지 않았다. 텐서 크기 가정에 따른 차이를 함께 표시했다. 실물 카메라부터 화면 표시까지의 반복 시험은 이번 재생 시험의 범위에서 제외한다.
- 분석 테스트 26건, 보고 방식 및 exp04 회귀 테스트 30건 통과. 개발·운영 시드는 별도 메모리 DB에서 각각 외래키 검사 위반 0건이었다. 기존 LLM 프롬프트 파일의 ResourceWarning이 출력되며 제품 코드와 DB 스키마는 변경하지 않았다.
