# 로깅 가이드라인

## 1. 목적 및 적용 범위

부디버디의 개발·실행·장애 분석·성능 평가를 위한 공통 로그 형식을 JSON Lines(JSONL)로 통일한다. Jetson, Arduino, Raspberry Pi, Web 및 Simulator에 적용한다. 각 플랫폼의 출력 제약과 외부 프로그램의 로그 형식은 아래 예외 규칙을 따른다.

로그는 장애 분석 및 기말 프로젝트 증빙에 활용하되 SQLite 게임 이력, 통신 메시지 또는 상태의 원본 저장소를 대체하지 않는다. 로그를 남기기 위해 API·MQTT·BLE 계약을 임의로 변경하지 않는다.

## 2. JSONL 형식

- 하나의 로그 이벤트를 하나의 JSON 객체로 직렬화하고 줄바꿈(LF)으로 종료한다. 문자 인코딩은 UTF-8, 파일 확장자는 .jsonl을 사용한다.
- JSON 배열, 여러 줄로 들여쓴 JSON, 일반 텍스트 접두어 및 구분선은 사용하지 않는다. 메시지 내부 줄바꿈과 스택 트레이스는 JSON 문자열의 이스케이프 형태로 기록한다.
- JSON 직렬화 라이브러리를 사용하며 문자열 연결로 JSON을 직접 조립하지 않는다. NaN 및 Infinity 등 표준 JSON으로 표현할 수 없는 숫자는 기록하지 않는다.
- 각 레코드는 독립적으로 파싱할 수 있어야 한다. 출력이 섞이지 않도록 단일 로그 호출에서 완성된 레코드를 출력한다.
- 필드명은 snake_case, 로그 레벨은 대문자, event 이름은 의미 있는 소문자 snake_case로 통일한다.
- 공통 필드 의미와 타입을 임의로 변경하지 않는다. 추가 필드는 details에 넣고 새로운 공통 필드가 필요하면 이 문서를 갱신한다.

## 3. 공통 필드

| 필드 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| timestamp | string 또는 null | 필수 | 이벤트 발생 시각, 한국 표준시(KST, UTC+09:00) ISO 8601(RFC 3339), 예: 2026-12-12T09:00:00.123+09:00. 신뢰할 수 있는 시각이 없으면 null |
| level | string | 필수 | DEBUG / INFO / WARNING / ERROR / CRITICAL |
| component | string | 필수 | jetson / arduino / raspberry-pi / web / simulator |
| module | string | 필수 | 실제 모듈 또는 서비스 이름, 예: game_engine, ble, flask, mosquitto |
| event | string | 필수 | 검색 가능한 이벤트 이름, 예: ble_command_ack |
| message | string | 필수 | 사람이 이해할 수 있는 간결한 설명 |
| environment | string | 필수 | development / production / test 중 실행 환경 |
| event_id | string | 해당 시 | 게임 이벤트 식별자 |
| request_id | string | 해당 시 | 웹 요청 식별자, 상세 API에서 정의한 값 |
| cmd_id | string 또는 integer | 해당 시 | BLE 명령 식별자, 실제 BLE 명세의 타입 준수 |
| session_id | string 또는 integer | 해당 시 | 산책 세션 식별자. 인증 세션 토큰을 기록하지 않는다 |
| duration_ms | number | 해당 시 | 단조 시계를 기반으로 측정한 처리 시간(ms), 0 이상 |
| outcome | string | 해당 시 | success / failure / rejected / pending / skipped |
| error | object | 해당 시 | 오류 종류(type), 안전한 설명(message), 필요 시 정제된 stack_trace |
| details | object | 선택 | 승인된 이벤트별 추가 필드 |
| uptime_ms | integer | 해당 시 | 장치 부팅 이후 경과 시간(ms), 장치 시계 제약 시 사용 |
| received_at | string | 해당 시 | 수집 측에서 실제 수신한 KST 시각. 발생 시각과 구분 |
| boot_id | string | 선택 | 재부팅 전후 uptime_ms를 구분하는 식별자(지원 가능한 환경) |

필수 필드는 항상 포함한다. 선택 필드는 관련 값이 있는 경우만 포함하며 임의의 식별자를 생성해 기존 이벤트와 연결된 것처럼 기록하지 않는다. ID 타입은 관련 명세를 따르고, 예시의 값은 실제 프로토콜 정의를 의미하지 않는다. event는 로그 유형이고 event_id는 실제 게임 이벤트의 식별자이다.

### 시간 기준

Jetson·Raspberry Pi·Web·Simulator는 가능한 한국 표준시(KST, UTC+09:00) 시각을 기록한다. 모든 로그의 시간 필드는 Asia/Seoul 기준으로 변환하고 +09:00 오프셋을 포함한다. 호스트나 브라우저의 로컬 시간대 설정에 의존하지 않는다. CPython에서는 timezone(timedelta(hours=9)) 또는 검증된 ZoneInfo('Asia/Seoul')을 사용한다. JavaScript의 Date.toISOString()은 UTC Z 형식이므로 공통 로거에서 KST로 명시 변환한다. 원래 순간은 유지하며 Z 문자열의 접미사만 교체하지 않는다. 벽시계의 정확도와 장치 간 동기화는 실제 환경에서 확인한다. Arduino 등 RTC 또는 신뢰 가능한 절대 시각이 없는 환경에서는 timestamp를 null로 유지하고 uptime_ms를 기록한다. 수집 측은 실제 수신 시각을 received_at에 추가할 수 있지만 추정 시각을 이벤트 발생 시각으로 바꾸지 않는다. 경과 시간은 단조 시계(예: Python time.monotonic_ns, JavaScript performance.now, MicroPython ticks_diff)를 사용하고 리셋·랩어라운드를 고려한다.

## 4. 로그 레벨

| 레벨 | 사용 기준 |
| --- | --- |
| DEBUG | 개발 중 세부 처리 상태, 제한된 디버깅 정보 |
| INFO | 서비스 시작·종료, 정상 요청 처리, 상태 전환, 연결·재연결, 정산 성공 |
| WARNING | 잘못된 입력 거절, 재시도, 연결 단절, 지연 증가, 복구 가능한 문제 |
| ERROR | 요청 처리 실패, 장치 실행 실패, 예외, 복구가 필요한 오류 |
| CRITICAL | 핵심 서비스 실행 불가, DB 접근 불가 등 즉시 대응이 필요한 치명적 장애 |

기본 레벨은 개발 DEBUG, 운영 INFO를 제안한다. 테스트는 검증 목적에 맞게 설정한다. 환경 설정에서 레벨을 변경할 수 있도록 하고 운영에서 고빈도 디버그 출력을 기본 활성화하지 않는다. 보안 거절·실패와 중요 상태 전환은 필요한 수준으로 유지한다. 예외는 책임 있는 처리 경계에서 한 번 기록하며 동일 오류의 중복 기록을 피한다.

## 5. 이벤트 추적 및 기록 범위

- Web의 자연어 명령은 request_id를 기준으로 접수, 검증, 처리, 결과 및 복구를 추적한다.
- Jetson은 음식 검출 결과, LLM 호출 제안 및 검증 결과, 실제 행동, 게임 상태 변경, SQLite 저장, MQTT 발행을 가능한 동일 event_id로 연결한다.
- BLE는 cmd_id에 따라 명령 송신·수신·실행 ACK를 연결한다. GATT Write 응답과 실제 실행 ACK를 별도 이벤트로 기록한다.
- 산책은 session_id로 분할 전송, 중복 여부, 정산 트랜잭션, WALK_ACK를 추적한다. 인증 세션의 값과 혼동하지 않는다.
- 각 식별자의 생성·전달·중복 정책은 restful-api.md, mqtt-protocol.md, ble-protocol.md 및 game-rules.md를 따른다. 로그를 위해 BLE 패킷에 새 필드를 임의 추가하지 않는다.
- 성능 측정에는 duration_ms, 처리 단계, 성공 여부와 실제 측정 조건을 기록한다. YOLO 프레임별 로그, 센서 샘플 및 반복 메시지는 필요 시 샘플링·집계하되 평가용 원시 측정 및 실패 증빙이 필요한 경우에는 승인된 별도 측정 실행에서 확보한다.
- 인증 실패, 인가 거절, CSRF 검증 실패, 비정상 입력, MQTT ACL 거절, BLE 인증 실패는 유형과 결과를 기록하되 비밀값을 포함하지 않는다.

## 6. 컴포넌트별 적용

| 컴포넌트 | 기록 대상 | 출력 및 고려 사항 |
| --- | --- | --- |
| Jetson | Game Engine, YOLO, LLM, BLE, MQTT, DB 처리 및 예외 | Python logging 기반 공통 JSONL formatter. 서비스 표준 출력 사용 |
| Arduino | 부팅, 센서·입력 이벤트, BLE 연결 및 명령/ACK, GPS 산책 및 오류 | 가능한 USB Serial/REPL 진단 출력에 JSONL 사용. 가용 메모리·시계·전력 제약 고려 |
| Raspberry Pi | Mosquitto 시작·종료, 연결·해제, 인증·ACL 거절, 장애 | Mosquitto 자체 로그는 원본 형식을 보존하고 필요 시 수집 단계에서 JSONL로 변환 |
| Web | Flask 요청·인증과 브라우저 공통 AJAX·MQTT 처리, 인증 만료, 오류 및 화면 상태 | 서버 인증 이벤트는 JSONL로 출력하고, 공통 JS 로거는 JSON.stringify 결과를 브라우저 콘솔에 출력한다. 중앙 수집 API는 기본 범위에 추가하지 않음 |
| Simulator | 가상 장치·AI 응답, 테스트 입력·결과, 장애 시나리오 | Python JSONL 로거 사용, component=simulator 및 실제 가상화 대상 명시 |

Arduino의 실제 로그 출력이 BLE/센서/GPS 처리 및 배터리에 과도한 부담을 주지 않도록 제한한다. USB가 연결되지 않은 산책 중 진단 로그 유실 가능성을 인정하고 별도의 승인 없이 영속 로그 저장이나 BLE 로그 전송을 도입하지 않는다. 산책 기록의 보존은 로그와 별개인 게임 기능이다.

Flask/Werkzeug, YOLO, llama-server 등 외부 라이브러리 및 실행 프로그램의 로그는 지원 범위 내에서 공통 형식으로 변환한다. JSONL을 직접 지원하지 않는 외부 프로그램의 일반 텍스트를 그대로 JSONL 파일에 혼합하지 않는다. 원본 출력을 별도로 보존하거나 안전한 수집 단계에서 원문을 JSON 문자열 필드로 감싸고 실제 수신 시각·출처를 기록한다. 외부 로그의 원문 역시 민감정보를 포함할 수 있으므로 접근 및 반출을 제한한다. 변환 실패는 명확히 구분하며 파싱되지 않은 값을 임의로 추정하지 않는다.

## 7. 출력, 저장 및 운영

- Docker Compose 환경의 애플리케이션 로그는 stdout/stderr를 기본으로 사용한다. 직접 파일 저장이 필요한 경우에만 승인된 로컬 경로 또는 볼륨에 UTF-8 .jsonl 파일을 기록한다.
- Docker logging driver의 JSON 메타데이터와 애플리케이션 JSONL 레코드는 서로 다른 계층이다. Docker 내부 로그 파일을 애플리케이션이 직접 쓰거나 그 포맷을 애플리케이션 로그 규격으로 간주하지 않는다.
- 로그 출력에 실패하거나 저장 공간이 부족해도 게임 상태의 성공 여부를 임의로 변경하지 않는다. 오류를 안전하게 보고하고 무한 재시도 및 저장 공간 고갈을 방지한다.
- 로그 로테이션과 최대 저장 크기/파일 수 또는 보존 기간을 설정한다. 구체적인 값은 실제 저장 공간과 평가·운영 요구를 확인하고 개발 계획에서 확정한다. 로그 파일 무제한 누적을 금지한다.
- 개발·운영·가상 검증 로그를 분리한다. 실제 운영 로그와 자격 증명 파일은 Git에 커밋하지 않는다. 필요한 제외 규칙은 실제 로그 경로 확정 시 .gitignore에 반영한다.
- 중앙 로그 수집 서버, 외부 SaaS 또는 별도의 관측 인프라를 기본 요구사항으로 추가하지 않는다.

## 8. 보안 및 개인정보

[security.md](security.md)를 따른다. 로그에 비밀번호, 비밀번호 해시, 세션 쿠키, 인증/CSRF 토큰, 서명 키, MQTT 자격 증명, 전체 인증 헤더, 개인 식별 정보 및 사용자의 상세 GPS 이동 경로를 남기지 않는다. 사용자 입력, LLM 전체 프롬프트·응답, HTTP 본문, BLE 원시 패킷은 기본적으로 기록하지 않는다. 허용 목록 기반의 필요한 구조화 필드(예: 검출 음식 종류, 검증된 함수명, 정제된 인자, 결과 코드, 지연)를 남긴다. 팀 평가 증빙을 위한 별도 데이터 수집은 필요한 범위와 사용 권한을 확인하고 민감정보를 제거한다.

예외 메시지·스택 트레이스·외부 프로그램 로그에도 비밀값이 포함될 수 있으므로 정제하고, 안전한 로그만 내보낸다. 웹 브라우저에 기록된 내용은 사용자에게 노출됨을 전제로 한다. JSON 직렬화 및 입력 크기 제한으로 개행 삽입과 로그 위조 위험을 줄인다. JSONL 형식 자체가 로그의 암호학적 무결성이나 위변조 방지를 보장하지 않는다.

## 9. JSONL 예시

다음은 구조 설명을 위한 가상 로그이다. 모든 레코드는 독립적인 한 줄이다.

```jsonl
{"timestamp":"2026-12-12T09:00:00.123+09:00","level":"INFO","component":"jetson","module":"game_engine","event":"vision_detected","message":"음식 인식 완료","environment":"development","event_id":"evt-001","duration_ms":24.6,"outcome":"success","details":{"food":"banana","confidence":0.95}}
{"timestamp":"2026-12-12T09:00:00.300+09:00","level":"INFO","component":"jetson","module":"llm","event":"llm_function_validated","message":"함수 호출 검증 완료","environment":"development","event_id":"evt-001","outcome":"success","details":{"function":"feed","food":"banana"}}
{"timestamp":"2026-12-12T09:00:00.500+09:00","level":"INFO","component":"jetson","module":"ble","event":"ble_command_ack","message":"장치 실행 ACK 확인","environment":"development","event_id":"evt-001","cmd_id":17,"outcome":"success"}
{"timestamp":null,"level":"INFO","component":"arduino","module":"ble","event":"action_executed","message":"먹기 동작 실행","environment":"development","cmd_id":17,"uptime_ms":8231,"outcome":"success"}
{"timestamp":"2026-12-12T09:00:01.050+09:00","level":"WARNING","component":"jetson","module":"flask","event":"api_authentication_rejected","message":"인증되지 않은 요청 거절","environment":"development","outcome":"rejected","details":{"method":"GET","route":"/api/state","status_code":401}}
{"timestamp":"2026-12-12T09:00:02.000+09:00","level":"ERROR","component":"jetson","module":"sqlite","event":"database_write_failed","message":"DB 저장 실패","environment":"development","event_id":"evt-002","outcome":"failure","error":{"type":"OperationalError","message":"database is locked"}}
```

## 10. 검증 및 변경 관리

- [ ] 각 줄이 UTF-8 JSON 객체 하나로 독립적으로 파싱되는가?
- [ ] 필수 필드, 타입, 레벨, KST 시각(+09:00) 또는 시계 미확인 정책이 일관되는가?
- [ ] JSON 문자열에 포함된 개행·따옴표·한글이 올바르게 직렬화되는가?
- [ ] 동일 이벤트·요청·BLE 명령·산책 세션의 관련 로그를 추적할 수 있는가?
- [ ] 가상 실행과 실제 장비 검증을 구분하며 실제 처리 시간과 결과를 기록하는가?
- [ ] 정상·실패·인증 거절·재연결·중복 처리 로그가 있는가?
- [ ] 비밀값 및 개인정보 노출이 없고 외부 로그가 JSONL 파일과 혼합되지 않는가?
- [ ] Docker 출력, 로테이션 및 저장 공간 제한이 실제 실행 환경에서 검증되었는가?
- [ ] 로깅이 게임 처리·센서·BLE·GPS 동작에 과도한 지연을 유발하지 않는가?

공통 필드, 이벤트 명명, 저장 방식 및 로그 출력 계약이 변경되면 이 문서와 관련 개발 계획을 같은 작업에서 갱신한다. 실제 검증 전 로그 기능의 완료를 선언하지 않는다.

관련 문서: [보안](security.md), [Python](python.md), [JavaScript](javascript.md), [Docker](docker.md), [Jetson](../components/jetson.md), [Arduino](../components/arduino.md), [Raspberry Pi](../components/raspberry-pi.md), [Web](../components/web.md), [Simulator](../components/simulator.md), [AGENTS.md](../../AGENTS.md).
