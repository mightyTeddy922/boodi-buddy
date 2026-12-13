# Simulator 실제 게임 엔진 연동

- [Simulator](../../components/simulator.md) SIM-003·004·007·008의 실제 게임 엔진 통합 경로를 준비한다. [BLE](../../specifications/ble-protocol.md), [LLM](../../specifications/llm-interface.md), [게임 규칙](../../specifications/game-rules.md), [Jetson](../../components/jetson.md)을 참조한다.
- [ ] Jetson에 이벤트·명령 처리 진입점과 가상 전송 어댑터 계약을 확정한다.
- [ ] LLM 인자 타입, 가상 응답을 주입할 경계 및 오류 계약을 담당자와 확정한다.
- [ ] 실제 게임 엔진, 분리된 개발 DB·브로커 및 Web을 구성하고 먹이기, 산책 정산, 단절 복구를 통합 검증한다.
- [ ] 지원 호스트에서 실제 BLE central, 승인된 보안 연결 및 Arduino 응답을 검증한다.
- 현재 Jetson에는 Web용 읽기 서비스가 있으며 게임 실행 진입점과 LLM 세부 계약은 미정이다. 이 계획은 해당 계약이 합의된 뒤 착수한다.
