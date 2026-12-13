# Jetson과 Web 사이의 게임 조회와 명령 접수

[REST API](restful-api.md)는 브라우저와 Web의 경계다. Web Compose는 Jetson에서 정의한 `game-data` 서비스와 내부 네트워크를 공유한다. 이 서비스는 호스트 포트를 공개하지 않는다. 게임 조회는 읽기 전용 SQLite에서 `active_pet`에 저장된 선택을 사용한다.

| 내부 요청 | 결과 |
| --- | --- |
| GET /state | 공개 API의 펫 상태 및 캐릭터 코드 |
| GET /history?limit=N | 공개 API의 활성 펫 행동·산책 이력 |
| GET /chat/{request_id} | 저장된 활성 펫의 처리 상태 또는 결과 |
| POST /chat | 게임 런타임에 명령 접수, [REST §7](restful-api.md)과 같은 요청·응답 |

개발 Web은 별도의 내부 네트워크와 서버 전용 키로 Simulator의 `POST /internal/active-pet`에 캐릭터 선택을 전달한다. Simulator가 산책 제약을 확인하고 DB에 저장한다. 브라우저에는 키를 전달하지 않는다.

데이터 구조와 정렬은 [REST API](restful-api.md)를 따른다. SQLite나 활성 펫이 준비되지 않으면 503을 반환한다. `game-data`는 Jetson 데이터 디렉터리의 `runtime-status.json`에서 게임 런타임 상태, Arduino 연결 상태, 온습도와 선택적 Vision 결과를 읽는다. 런타임은 5초마다, 동작과 산책 시작·종료 시에도 즉시 파일을 교체한다. 같은 Jetson의 단조 시계로 동작 경과 시간을 구하고 만료된 동작은 생략한다. 15초 동안 갱신이 없거나 파일을 읽을 수 없으면 `system.online=false`, `arduino_connected=false`, `env=null`, `vision=null`을 반환한다. 현재 연결의 마지막 밥 주기 요청에서 음식이 확정됐으면 `vision`에 담고, 새 요청이 진행 중이거나 미확정이면 `null`을 사용한다.

## 명령 접수와 기존 GameSession 연결

1. Flask가 세션과 CSRF를 확인하고 `request_id`와 앞뒤 공백을 제거한 `text`만 UTF-8 JSON으로 `http://command-intake:8100/chat`에 전달한다. 브라우저 쿠키와 토큰은 전달하지 않는다. 조회는 계속 `game-data:8000`을 사용한다.
2. Nano 개발 구성은 Web과 게임 런타임만 참여하는 전용 내부망에서 `command-intake` 별칭을 사용한다. 접수 서버는 해당 주소에만 바인딩하며 호스트에 포트를 공개하지 않는다. AI 담당이 세션에서 접수 가능할 때 `make_server(CommandProcessor(db_path, notify))`를 기동하고 중단 시 닫는다. 접수 서버가 없으면 Web은 503을 반환한다.
3. 처리기는 `event_type='user_command'`, `input_json={"text":"재워줘"}` 형태로 저장한다. 같은 요청은 완료 후에도 새 행이나 알림 없이 기존 ID를 반환한다. 실행 담당은 입력을 모델의 `user`로 전달하고 완료 시에도 중복 비교를 위해 원래 `text`를 유지한다. 기존 AI 기록은 `user` 필드로도 비교한다.
4. 신규 행 커밋 후 HTTP 스레드에서 동기 콜백 `notify(event_id: str) -> None`을 한 번 호출한다. 콜백은 이벤트 루프에 스레드 안전하게 알림만 예약한다. 알림이 유실돼도 접수는 유효하다. 런타임은 시작·재연결·알림 시와 알림 누락에 대비한 주기 점검 시 DB에서 대기를 확인한다.
5. AI 담당은 기존 세션에서 저장된 펫을 확인하고 대기 순서대로 해당 행을 원자적으로 선점한 경우만 실행한다. 새 ID 발급이나 `run_event()` 재접수를 하지 않는다. 복구와 최종 저장은 [REST §7~8](restful-api.md), 발행은 [MQTT §3.5](mqtt-protocol.md)를 따른다.
