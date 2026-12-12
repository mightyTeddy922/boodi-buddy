# REST API 명세

> 기획안 기준 구현용 초안. 원본 3.5.1절의 경로와 주요 응답을 유지한다. JSON 구조, 인증, 입력 검증, 실패 응답 및 큐 처리 규칙은 기존 합의와 구현에 필요한 최소 보완이다.

## 1. 기본 규격

Flask는 Jetson LAN IP:5000에서 HTML/CSS/JS와 API를 동일 출처로 제공한다. HTML에 게임 데이터를 주입하지 않고 공통 AJAX(fetch)로 조회한다. HTTPS는 초기 필수 범위에서 제외하며 팀 전용 신뢰망에서만 HTTP를 사용한다.

API JSON은 UTF-8, Content-Type: application/json을 사용한다. 보호 응답과 인증 응답은 Cache-Control: no-store를 적용한다. JSON 필드명은 snake_case, DB 일시는 KST yyyy-MM-dd HH:mm:ss를 사용한다. 별도 공통 성공 envelope는 추가하지 않는다.

## 2. 경로 목록

| Method | Path | 기능 | 인증 |
| --- | --- | --- | --- |
| GET | / | 정적 대시보드/로그인 UI | 공개 |
| GET | /api/state | 현재 상태 | 필요 |
| GET | /api/history | 최근 행동·산책 이력 | 필요 |
| POST | /api/chat | 자연어 요청 접수 | 필요 + CSRF |
| GET | /api/chat/{request_id} | 처리 결과 조회 | 필요 |
| GET | /api/session | 세션 확인 및 CSRF 발급 | 공개(응답 제한) |
| POST | /api/login | 로그인 | CSRF |
| POST | /api/logout | 로그아웃 | 필요 + CSRF |

앞의 5개는 기획안 원본이다. 뒤의 3개는 기존 세션 인증 정책을 실제 구현하기 위한 최소 추가 API이다. 회원가입, 역할 관리, 비밀번호 찾기, 별도 CRUD API는 추가하지 않는다.

## 3. 인증

단일 시연용 계정을 서버의 보호 설정에 사용자명 및 안전한 비밀번호 해시로 관리한다. 사용자 테이블은 추가하지 않는다. Flask 서명 세션 쿠키를 사용하고 HttpOnly, SameSite=Lax, Path=/를 설정한다. 서명 키는 런타임 비밀 설정으로 관리한다. 초기 세션 유효기간은 로그인 후 8시간(제안), 절대 만료 기준이며 보호 요청에서 검사한다. HTTP에서는 Secure 쿠키 보호를 주장하지 않는다.

모든 상태 변경 요청은 X-CSRF-Token 헤더에 서버 발급 토큰을 넣는다. 서버는 세션에 연결된 난수 토큰과 비교한다. 로그인 전에도 GET /api/session으로 토큰을 발급하며 로그인 성공 시 기존 세션을 정리하고 토큰을 교체한다. 토큰은 URL, 로그, 영구 브라우저 저장소에 넣지 않는다. 비밀번호 해시는 안전한 검증 함수로 검사하고 로그인 실패 횟수를 제한한다(초기 제안: IP와 계정별 1분 동안 5회 실패 후 429, 메모리 내 제한).

### 3.1 GET /api/session

미인증 응답 200:

```json
{"authenticated":false,"csrf_token":"example-pre-login-token"}
```

인증 응답 200:

```json
{"authenticated":true,"csrf_token":"example-session-token","mqtt":{"url":"ws://192.0.2.10:9001/mqtt","username":"boodi_web","password":"example-only"}}
```

mqtt 설정은 서버 런타임에서 읽는다. 브라우저는 메모리에만 저장하고 실제 비밀번호를 로그 또는 정적 파일에 넣지 않는다. 쓰기 계정은 반환하지 않는다. 주소는 설명용이다. 세션이 만료되면 미인증 응답을 반환하고 보호 API는 401로 거절한다.

### 3.2 POST /api/login

요청:

```json
{"username":"demo","password":"example-only"}
```

성공 200: {"authenticated":true}. 이후 GET /api/session으로 교체된 CSRF 토큰 및 MQTT 정보를 조회한다. 실패 401, CSRF 오류 403, 과도한 실패 429. 사용자 존재 여부를 노출하지 않는다.

### 3.3 POST /api/logout

요청 본문 없음, CSRF 헤더 필수. 성공 204, 세션 및 쿠키를 정리한다. 브라우저는 MQTT 연결, 대기 요청, 타이머, 보호 데이터를 정리한다. 기본 Flask 서명 쿠키 방식은 이미 탈취된 쿠키의 즉시 서버 측 폐기를 보장하지 않는다. 또한 MQTT 계정은 별개이다. 이 한계를 팀 전용망 정책으로 제한한다.

## 4. GET /

200 text/html. 게임 데이터 없는 화면과 로컬 정적 리소스를 제공한다. 인증 전 로그인 UI만 활성화한다. HTML 제공 자체는 인증 성공을 의미하지 않는다.

## 5. GET /api/state

200 응답 예시:

```json
{
  "pet": {
    "pet_id": 1,
    "name": "상상부기",
    "satiety": 30,
    "happiness": 50,
    "energy": 50,
    "sleeping": 0
  },
  "env": {"temp": 24.0, "humidity": 60.0},
  "vision": {"food": "banana", "conf": 0.95, "latency_ms": 24.6},
  "system": {"online": true, "arduino_connected": true}
}
```

pet, env, vision, system은 각각 MQTT의 대응 payload 타입을 사용한다. env/vision은 유효 정보가 아직 없거나 현재 유효성을 확인할 수 없으면 null이다. pet은 저장된 활성 펫 상태이며 존재하지 않으면 503으로 초기화 문제를 보고한다. system.online은 응답하는 서버의 준비 상태이며 브로커 연결 여부와 동일하지 않다. 모든 상태 수치는 서버에서 계산한다. 초기 조회 및 재연결 시 사용한다.

## 6. GET /api/history

Query: limit (정수, 기본 20, 1~100; 상한은 구현 제안). 범위 오류 400. 행동과 산책 각각 최대 limit건을 반환하며 최신순으로 정렬한다(생성/정산 일시 내림차순 및 ID로 동률 정렬). 삭제된 일반 이력은 제외한다. 행동은 최종 처리된 보고만 조회한다.

200 응답 예시:

```json
{
  "events": [
    {
      "event_id": "evt-001",
      "text": "이제 잘게!",
      "created_at": "2026-12-12 09:30:00",
      "request_id": "req-001",
      "execution_status": "success"
    }
  ],
  "walks": [
    {
      "session_id": "0000000000000001",
      "campus_minutes": 25,
      "place_ids": ["statue"],
      "place_names": ["상상부기 동상"],
      "hp_gain": 40,
      "settled_at": "2026-12-12 09:35:00"
    }
  ]
}
```

events의 request_id는 웹 요청에만 포함한다. execution_status는 DB의 최종 상태이다. text는 report_text를 사용하며 최종 실패/미확인에도 안전한 한국어 보고를 저장한다. walks의 place_ids와 place_names는 동일 순서로 대응한다. 과거 방문의 참조 지점이 논리 삭제되어도 기존 이름을 조회할 수 있게 한다. 이력 없음은 빈 배열이다. 별도 페이지네이션은 추가하지 않는다. 누락 복구는 최근 이력 범위이며 모든 과거 이벤트 재생을 보장하지 않는다.

## 7. POST /api/chat

요청:

```json
{"request_id":"req-001","text":"이제 자자"}
```

| 필드 | 타입 | 필수 | 규칙 |
| --- | --- | --- | --- |
| request_id | string | O | 1~64자 ASCII 영문·숫자·하이픈·밑줄, 클라이언트 생성, 재조회/재전송에 동일 값 |
| text | string | O | 공백 제거 후 1~500자, 사용자 자연어 |

길이 및 허용 문자 제한은 초기 구현 제안이다. JSON 형식과 타입 검증, 세션 인증 및 CSRF 검증 후 현재 활성 펫에 요청을 연결한다. 임의 게임 수치, 사용자 ID, 함수 실행 명령을 추가 입력으로 받지 않는다.

202 응답: {"request_id":"req-001"}.

- 게임 큐 접수는 실행 성공이 아니다. DB의 game_events에 request_id(UNIQUE), event_id, pet_id, input_json의 정규화된 text 및 pending 상태를 저장하고 커밋한 뒤 202를 반환한다.
- 별도 영속 큐 테이블은 만들지 않는다. 초기 구현에서는 기존 pending 행 자체를 작업 대기열로 사용하고 내부 작업자가 순차 처리한다. 필요하면 메모리 큐는 깨우기 신호로만 사용한다. 큐 수용량 확인 및 신규 삽입을 동일 쓰기 트랜잭션에서 수행한다. 초기 대기 상한 20건(제안). 접수 불가/DB 장애 시 503, 미접수 행이 실행되지 않도록 롤백한다.
- 기존 request_id는 내용 및 대상 펫을 비교한다. 동일하면 새 작업을 만들지 않고 202와 동일 ID를 반환한다(완료 상태도 GET으로 확인). 다른 요청 또는 논리 삭제된 ID의 재사용은 409.
- 작업자는 pending을 processing으로 원자적으로 변경한 후 LLM/장치를 호출한다. 성공 상태 및 게임 변경은 같은 트랜잭션에서 커밋한다. failed/unknown도 최종 보고와 저장 후 MQTT로 발행한다.
- 재기동 시 pending은 아직 실행되지 않은 작업으로 복구하고 processing은 자동 재실행하지 않고 unknown으로 확정한다. 실제 장치 실행 여부를 추측하지 않는다. 장애 시 처리 결과와 로그를 확인한다.

## 8. GET /api/chat/{request_id}

인증된 단일 시연 계정의 요청만 조회한다. 동일 ID의 실행을 다시 요청하지 않는다.

| HTTP | 조건 |
| --- | --- |
| 202 | pending / processing |
| 200 | success / failed / unknown (처리 종결, 성공 여부는 별도 필드) |
| 404 | 존재하지 않거나 논리 삭제된 요청 |

202 예시: {"request_id":"req-001","execution_status":"processing"}.

200 예시:

```json
{
  "request_id": "req-001",
  "event_id": "evt-001",
  "text": "이제 잘게!",
  "execution_status": "success"
}
```

원본 완료 응답 text/event_id를 유지한다. request_id 및 execution_status는 대응 요청과 최종 실패/미확인 구분을 위한 최소 보완이다. failed/unknown도 200으로 조회하되 UI는 성공과 구분한다. MQTT 결과와 동일한 ID/보고/상태를 사용한다. 브라우저는 MQTT 결과가 없으면 1초 간격으로 순차 조회하고 최초 30초 이후에는 대기 안내 및 사용자 재조회로 전환한다(초기 제안). 타임아웃이 실제 실패를 의미하지 않으므로 새 ID로 자동 재요청하지 않는다.

## 9. 오류 계약

오류는 JSON 객체 {"error":{"code":"invalid_request","message":"잘못된 요청입니다."}} 형식으로 반환한다. 원본 성공 응답은 envelope로 감싸지 않는다. 상세 내부 예외, SQL, 스택 및 비밀값을 노출하지 않는다.

| HTTP | code | 의미 |
| --- | --- | --- |
| 400 | invalid_request | JSON/필드/범위 오류 |
| 401 | unauthenticated | 인증 필요 또는 로그인 실패 |
| 403 | forbidden / csrf_invalid | 권한 또는 CSRF 오류 |
| 404 | not_found | 알 수 없는 요청 |
| 409 | request_conflict | 같은 ID에 다른 내용 또는 재사용 불가 |
| 415 | unsupported_media_type | JSON 필수 요청의 잘못된 Content-Type |
| 429 | rate_limited | 로그인 시도 제한 |
| 500 | internal_error | 예상하지 못한 서버 오류 |
| 503 | unavailable | 큐 접수 불가 또는 저장소/서비스 준비 실패 |

공통 AJAX는 HTTP 오류와 네트워크 오류를 구분한다. 401 수신 시 보호 데이터 및 MQTT를 정리한다. 실패를 빈 데이터로 숨기지 않는다. 204 응답은 JSON 파싱하지 않는다.

## 10. 검증 및 범위

기존 API 5개와 MQTT 6개를 유지한다. 신규 인증 API 3개, JSON 타입 및 오류 계약, 기존 DB의 실행 상태 및 작업 대기열만 보완한다. 별도 테이블·토픽·회원 기능·LLM 함수는 추가하지 않는다. 초기 제한값은 실제 시연에서 확인하고 설정으로 관리한다.

검증: 비인증/CSRF/로그인 만료, 입력 오류, 202 및 503, 동일 요청 중복과 409, 재기동 복구, 실패/unknown 결과, MQTT 단절 후 상태·이력·결과 조회, JSONL 로그 및 KST 일시를 확인한다. 실제 구현 및 보안 검증은 아직 수행하지 않았다.

관련: [MQTT](mqtt-protocol.md), [DB](table-definition.md), [게임 규칙](game-rules.md), [보안](../guidelines/security.md), [JavaScript](../guidelines/javascript.md).
