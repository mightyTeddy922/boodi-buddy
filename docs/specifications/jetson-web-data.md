# Jetson과 Web 사이의 게임 조회와 명령 접수

[REST API](restful-api.md)는 브라우저와 Web의 경계다. Web Compose는 Jetson에서 정의한 `game-data` 서비스와 내부 네트워크를 공유한다. 이 서비스는 호스트 포트를 공개하지 않는다. 게임 조회는 읽기 전용 SQLite에서 `active_pet`에 저장된 선택을 사용한다.

| 내부 요청 | 결과 |
| --- | --- |
| GET /state | 공개 API의 펫 상태 및 캐릭터 코드 |
| GET /history?limit=N | 공개 API의 활성 펫 행동·산책 이력 |
| GET /chat/{request_id} | 저장된 활성 펫의 처리 상태 또는 결과 |
| POST /chat | 게임 런타임에 명령 접수, [REST §7](restful-api.md)과 같은 요청·응답 |
| GET /food-photo/{photo_id} | 인증을 확인한 Flask가 내부 command-intake의 8100 포트에서 음식 또는 최근 인식 실패 JPEG 조회 |

게임 런타임은 기존 Vision의 `POST /detect` 요청에 `X-Food-Photo: 1`을 붙인다. 한 종류를 확정하면 해당 음식 영역만 추출한다. 미확정 또는 여러 종류가 검출된 경우 마지막으로 분석한 프레임을 축소한다. 유효 프레임이 없으면 사진도 없다. 긴 변은 최대 960px, JPEG는 최대 128KiB다. 품질 94에서 시작해 용량 초과 시 원본에서 더 작은 사진을 만든다. 웹은 작은 사진을 원래 크기보다 늘리지 않는다. 이 내부 응답에만 선택 필드 `photo`로 Base64를 붙인다. 사진을 만들지 못해도 판단은 계속한다.

USB 웹캠 중 장치 ID가 `046d:0825`인 카메라는 YUYV 800×600 20fps를 요청한다. 다른 장치는 MJPEG 1920×1080 30fps를 요청하며 미지원 장치에서는 협상된 해상도와 속도를 사용한다. Jetson V4L2 카메라는 첫 화면부터 최대 0.6초간 자동 색 보정을 기다린다. 첫 화면이 늦으면 보정 대기를 줄여 3초 제한 시간 중 마지막 0.75초는 바로 분석할 수 있게 한다. 분석한 화면이 없는 경우는 서비스 오류로 처리한다. 모델 입력 크기와 투표 기준은 유지한다.

현재 BLE 세션이 이번 음식과 최근 인식 실패 사진을 메모리에 한 장씩 보관한다. 상태 파일과 game-data는 [사진 조회 명세](restful-api.md)에 따라 식별자와 실패 정보를 전달한다. 프레임과 JPEG를 DB, 상태 파일, 모델 입력, MQTT에 포함하지 않는다.

개발 Web은 별도의 내부 네트워크와 서버 전용 키로 Simulator의 `POST /internal/active-pet`에 캐릭터 선택을 전달한다. Simulator가 산책 제약을 확인하고 DB에 저장한다. 브라우저에는 키를 전달하지 않는다.

데이터 구조와 정렬은 [REST API](restful-api.md)를 따른다. SQLite나 활성 펫이 준비되지 않으면 503을 반환한다. `game-data`는 Jetson 데이터 디렉터리의 `runtime-status.json`에서 게임 런타임 상태, Arduino 연결 상태, 온습도와 선택적 Vision 결과를 읽는다. 런타임은 5초마다, 동작과 산책 시작·종료 시에도 즉시 파일을 교체한다. 같은 Jetson의 단조 시계로 동작 경과 시간을 구하고 만료된 동작은 생략한다. 15초 동안 갱신이 없거나 파일을 읽을 수 없으면 `system.online=false`, `arduino_connected=false`, `env=null`, `vision=null`을 반환한다. 현재 연결의 마지막 밥 주기 요청에서 음식이 확정됐으면 `vision`에 담고, 새 요청이 진행 중이거나 미확정이면 `null`을 사용한다.

## 명령 접수와 기존 GameSession 연결

1. Flask가 세션과 CSRF를 확인하고 `request_id`와 앞뒤 공백을 제거한 `text`만 UTF-8 JSON으로 `http://command-intake:8100/chat`에 전달한다. 브라우저 쿠키와 토큰은 전달하지 않는다. 조회는 계속 `game-data:8000`을 사용한다.
2. Nano 개발 구성은 Web과 게임 런타임만 참여하는 전용 내부망에서 `command-intake` 별칭을 사용한다. 접수 서버는 해당 주소에만 바인딩하며 호스트에 포트를 공개하지 않는다. AI 담당이 세션에서 접수 가능할 때 `make_server(CommandProcessor(db_path, notify))`를 기동하고 중단 시 닫는다. 접수 서버가 없으면 Web은 503을 반환한다.
3. 처리기는 `event_type='user_command'`, `input_json={"text":"재워줘"}` 형태로 저장한다. 같은 요청은 완료 후에도 새 행이나 알림 없이 기존 ID를 반환한다. 실행 담당은 입력을 모델의 `user`로 전달하고 완료 시에도 중복 비교를 위해 원래 `text`를 유지한다. 기존 AI 기록은 `user` 필드로도 비교한다.
4. 신규 행 커밋 후 HTTP 스레드에서 동기 콜백 `notify(event_id: str) -> None`을 한 번 호출한다. 콜백은 이벤트 루프에 스레드 안전하게 알림만 예약한다. 알림이 유실돼도 접수는 유효하다. 런타임은 시작·재연결·알림 시와 알림 누락에 대비한 주기 점검 시 DB에서 대기를 확인한다.
5. AI 담당은 기존 세션에서 저장된 펫을 확인하고 대기 순서대로 해당 행을 원자적으로 선점한 경우만 실행한다. 새 ID 발급이나 `run_event()` 재접수를 하지 않는다. 복구와 최종 저장은 [REST §7~8](restful-api.md), 발행은 [MQTT §3.5](mqtt-protocol.md)를 따른다.
6. 처리기는 [밥 주기 명령](restful-api.md#7-post-apichat)에만 접수 당시의 `camera_session`을 내부 입력에 기록한다. 실행 시 같은 웹 요청 행에서 BLE 세션과 유효 시간을 확인한 뒤 DB 쓰기 트랜잭션을 닫고 보드와 같은 Vision 경로를 호출한다. 모델에는 `food_seen` 상황과 인식값을 전달한다. 일반 대화는 기존 `user_command`를 사용한다.
7. 산책 시작·종료는 접수 당시 연결 식별자 `walk_session`을 기록한다. 종료는 Nano가 보낸 현재 산책 ID `finish_id`도 대조한다. 일치하는 기기에 [BLE 명령](ble-protocol.md)을 보내고 실행 결과를 기록한다. 진행 중에는 위치 구분과 교내 누적 초를 상태 파일과 MQTT에 함께 갱신한다. 종료 요약이 오면 기존 정산 절차와 `walk_return` 보고를 실행한다.

놀이 대기 중에는 상태의 `system.action`에 `play_wait: true`, 애니메이션 6, 지속 시간 5000ms와 경과 시간을 제공한다. 대기 안내는 남은 시간 동안만 표시한다. 성공 동작은 같은 이벤트의 새 명령으로 전달하며 기존 640ms 동작과 동일하게 재생한다.
