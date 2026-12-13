# Jetson과 Web 사이의 게임 조회

[REST API](restful-api.md)는 브라우저와 Web의 경계다. Web Compose는 Jetson에서 정의한 `game-data` 서비스와 내부 네트워크를 공유한다. 이 서비스는 호스트 포트를 공개하지 않는다. 게임 조회는 읽기 전용 SQLite에서 `active_pet`에 저장된 선택을 사용한다.

| 내부 요청 | 결과 |
| --- | --- |
| GET /state | 공개 API의 펫 상태 및 캐릭터 코드 |
| GET /history?limit=N | 공개 API의 활성 펫 행동·산책 이력 |
| GET /chat/{request_id} | 저장된 활성 펫의 처리 상태 또는 결과 |

개발 Web은 별도의 내부 네트워크와 서버 전용 키로 Simulator의 `POST /internal/active-pet`에 캐릭터 선택을 전달한다. Simulator가 산책 제약을 확인하고 DB에 저장한다. 브라우저에는 키를 전달하지 않는다.

데이터 구조와 정렬은 [REST API](restful-api.md)를 따른다. SQLite나 활성 펫이 준비되지 않으면 503을 반환한다. `game-data`는 Jetson 데이터 디렉터리의 `runtime-status.json`에서 게임 런타임 상태, Arduino 연결 상태, 온습도와 선택적 Vision 결과를 읽는다. 런타임은 5초마다, 동작과 산책 시작·종료 시에도 즉시 파일을 교체한다. 같은 Jetson의 단조 시계로 동작 경과 시간을 구하고 만료된 동작은 생략한다. 15초 동안 갱신이 없거나 파일을 읽을 수 없으면 `system.online=false`, `arduino_connected=false`, `env=null`, `vision=null`을 반환한다. 현재 연결의 마지막 밥 주기 요청에서 음식이 확정됐으면 `vision`에 담고, 새 요청이 진행 중이거나 미확정이면 `null`을 사용한다. 채팅 신규 접수는 요청 형식을 검증한 다음 503을 반환하며 대기 행을 쓰지 않는다. Web이 브라우저 세션과 CSRF를 검증하고, 브라우저는 내부 서비스에 직접 접근하지 않는다.
