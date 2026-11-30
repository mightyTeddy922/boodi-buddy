# 부디버디 (Boodi Buddy)

한성대학교 마스코트를 키우는 다마고치형 IoT 펫.
지능형 IoT 통신시스템 기말 프로젝트 · 팀 12 (장수정, 왕혜영, 박종하)

> 현재 상태: 코드·펌웨어 초안. PC 테스트와 펌웨어 컴파일까지 확인했고 **실물(Jetson·Uno·센서)과 LLM·YOLO는 아직 확인 전**.

## 실행
```bash
python -m edge.main --sim --rules      # 하드웨어·LLM 없이 키보드로 (Python 3.10+, 설치 불필요)
pip install -r requirements-dev.txt && python -m pytest
python -m edge.main                    # Jetson: requirements.txt와 llama-server·Mosquitto 필요
python -m dashboard.server             # http://localhost:8000
```
평가·시연에서는 `--no-fallback`을 붙인다. 없으면 LLM 실패 시 규칙이 대신 판단하고 기록에 `rules`로 남는다.

## 구조
**인식**(YOLO·센서) → **판단**(파인튜닝 LLM) → **행동**(검증 후 Arduino) → **보고**(MQTT 대시보드)

Jetson Orin Nano가 AI와 게임 데이터를, Arduino Uno가 센서와 출력을 맡고 USB 시리얼로 연결한다.

| 폴더 | 내용 | 역할 |
| --- | --- | --- |
| `firmware/` | Arduino 펌웨어 (센서·LCD·LED·부저·GPS) | 하드웨어 |
| `hardware/` | 핀맵·회로 | 하드웨어 |
| `edge/vision/` | YOLO 음식 인식, TensorRT | AI |
| `edge/llm/` | LLM 호출, 함수 정의·검증기 | AI · 게임·통합 |
| `edge/game/` | 상태·상점·교배·산책 정산 | 게임·통합 |
| `edge/comm/` | 시리얼·MQTT | 하드웨어 · 게임·통합 |
| `dashboard/` | MQTT 대시보드 | 게임·통합 |
| `training/` | 데이터셋 720건, LoRA·GGUF 변환 | AI |
| `evaluation/` | 성능 측정 스크립트·결과 | AI |
| `tests/` | 테스트 | 공통 |
| `docs/` | 기획안·일정·결정 | 공통 |

## 문서
- [기획안](docs/기획안.md) · [간단 버전](docs/기획안_간단.md)
- [할 일과 일정](docs/할일.md)
- [회의에서 정할 것](docs/확인필요.md)
- [통신 규격](docs/통신규격.md) · [핀맵](hardware/README.md) · [펌웨어](firmware/README.md) · [파인튜닝](training/README.md)
- [협업 규칙](CONTRIBUTING.md)
- [드라이브 원본](https://drive.google.com/drive/folders/1Iq2LlN90Sw224yN0olTJv_aGoCeJqcro) (`docs/source/`는 2026-11-30 사본)
