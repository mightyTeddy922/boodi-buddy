# Simulator 버튼 응답 팝업

- [Simulator](../../components/simulator.md)와 [사용법](../../specifications/simulator-usage.md)의 개발 제어판에서 제목 아래 설명과 결과 문구를 정리한다. [UI 디자인](../../guidelines/ui-design.md), [CSS](../../guidelines/css.md), [보안](../../guidelines/security.md)을 참고한다.
- [x] 제목 아래 설명과 상시 결과 문구를 제거했다. 요청 중에는 버튼에 처리 상태를 표시하고, 완료 시 화면 오른쪽 위에 결과를 표시한다. 성공 팝업은 자동으로 닫히며 요청 오류와 실행 ACK 실패·유실은 별도로 표시한다.
- [x] 격리 Compose 환경에서 단위 테스트 7개가 통과했다. Playwright로 390px 화면의 처리 중 상태, 성공·오류·ACK 유실 팝업, 자동 및 수동 닫기, 명령 중복 방지와 산책·Vision 흐름을 확인했다. 사용법에 팝업 동작을 기록했다.
- [x] 개발용 이미지를 다시 빌드하고 실행 중인 컨테이너에 화면 파일을 반영했다. 반영 직전에 Gunicorn 작업자가 응답 시간 초과로 재기동되어 이전 가상 기록은 초기화되었다. 파일 반영 전후 컨테이너와 가상 장치 상태는 동일했으며 HTTP로 최신 화면 파일 세 개를 확인했다.
