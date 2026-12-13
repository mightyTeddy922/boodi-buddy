# Web 흔들기 놀이 애니메이션

- [UI 디자인](../../guidelines/ui-design.md#42-캐릭터-동작-및-상태-표시)과 [게임 규칙](../../specifications/game-rules.md#4-센서-반응)에 따라 웹에서 확인된 놀이 결과를 캐릭터의 일회성 움직임으로 표시한다.
- [x] 기존 MQTT 행동 보고의 이벤트 ID와 인증된 HTTP 이력을 연결해 깨어 있는 캐릭터의 확인된 놀이를 재생한다. 프로토콜과 DB는 변경하지 않았다.
- [x] 격리 SQLite·Mosquitto를 연결한 실제 브라우저에서 흔들기 후 TFT와 웹의 놀이 프레임, 웹의 기본 프레임 복귀, 미확인 ACK의 미재생을 검증했다.
- [x] 실행 중인 개발 Web에 CSS·JavaScript를 반영하고 HTTP로 최신 파일을 확인했다.
