# Web 브라우저 검증

[walk.js](walk.js)는 산책 진행 알림과 HTTP 새로고침을 통해 GPS 수신 상태, 교내 시간, 종료 버튼의 노출과 중복 방지, 채팅 초안 보존 및 모바일 배치를 검사한다. 5000번 포트에서 웹 자원을 읽고 HTTP와 MQTT 응답은 브라우저 안에서 제공한다.

[food-photo.js](food-photo.js)는 가상 응답과 캔버스로 만든 JPEG로 밥 주기 사진의 표시 크기, 확대와 닫기, 모바일 배치, 동일 ID 재요청 방지와 이전 사진 폐기를 확인한다. 실패 사진을 직접 열 때만 요청하고 ‘밥주기’가 별도 버튼이나 플래그 없이 한 번만 전송되는지도 검사한다. 실제 음식 사진이나 웹캠이 필요하지 않다.

대사 표시를 확인할 때는 아래의 `chat-result.js`와 `llm-display.js`를 함께 실행한다. 가상 MQTT 알림과 HTTP의 문구를 다르게 주고 인증된 응답의 대사만 표시하는지 검사한다. 자동 대사 노출, 미확인 결과 숨김, 중첩·전각 괄호 처리, HTML 텍스트 안전성, 캐릭터 전환 후 이전 대사 제거와 브라우저가 실제로 표시한 그림의 세로 위치도 확인한다.

저장소 루트에서 Web 의존성을 설치한 환경으로 `PYTHONPATH=web:. python3 -m unittest discover -s web/verification`을 실행합니다. [채팅 검사](test_chat.py)는 Flask 테스트 클라이언트와 루프백 내부 서버 2개, 임시 SQLite를 사용합니다. 최종 결과는 테스트가 DB에 기록하며 실제 장치 동작과 MQTT 발행은 검증하지 않습니다.

[chat-result.js](chat-result.js)는 Playwright에서 가상 MQTT 결과가 POST 응답보다 먼저 도착했을 때 같은 요청 ID로 조회한 최종 상태가 유지되는지 확인합니다. [dashboard.js](dashboard.js)는 알림이 없어도 수동 버튼 없이 결과를 자동으로 조회하고 전송 버튼이 다시 활성화되는지 검사합니다.

[llm-display.js](llm-display.js)는 5000번 포트의 웹 자원과 가상 HTTP 응답으로 포만감 29·30, 산책·수면 우선순위, 임의의 대사를 가진 웹 명령, 동작 ID가 없는 대화, 실패·미확인·중복 이벤트 처리를 검사한다. 진행 중인 동작의 남은 시간, 같은 명령의 중복 표시 방지, ACK 후 포만감 반영, 연속된 깨우기와 먹기도 검사한다.

저장소 루트에서 `./web/run.sh start`로 웹을 기동한 뒤 Playwright MCP에서 [dashboard.js](dashboard.js)를 실행합니다. 스크립트는 로컬 5000번 포트의 실제 웹 자원을 사용하고, 현재 브라우저에서 보내는 REST 요청만 가상 응답으로 대체합니다.

최초 계정 설정은 별도의 테스트 복사본과 비어 있는 인증 경로에서 검증합니다. Jetson 테스트 DB를 초기화하고 Web을 `APP_ENV=test WEB_PORT=15002 WEB_BIND_IP=127.0.0.1`로 실행한 뒤 [first-run.js](first-run.js)를 실행합니다. 이 스크립트는 실제 HTTP API를 사용해 최초 계정 설정, 비밀번호 재입력, 로그인, 캐릭터·이력, 중복 설정 거절 및 로그아웃을 확인합니다.

[simulator-live.js](simulator-live.js)는 초기 개발 시드를 적용한 격리 SQLite와 실제 Flask·Mosquitto를 사용합니다. Web은 15014번, Simulator 게임 모드는 15015번, 브로커 WebSocket은 19004번에 연결합니다. Web 테스트 계정에는 브로커의 읽기 자격 증명을 설정합니다. 이 검증은 Web을 새로고침하지 않고 체력과 산책 이력이 갱신되는지, ACTION 성공과 ACK 재확인이 재생에 반영되는지, WebSocket을 차단해도 연속 동작을 이력에서 복구하는지 확인합니다. 온습도·음식 수신과 로그아웃 시 소켓 종료도 검증합니다.
