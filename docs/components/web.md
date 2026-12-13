# Web

> 상태: 초기 설계 및 권장 환경. 원본 기획안 4, 8~11페이지의 웹 대시보드를 기준으로 한다.

## 1. 개요

웹 대시보드는 게임 상태를 사용자에게 표시하고 자연어 요청을 중앙 서버에 전달하는 브라우저 애플리케이션이다. Flask가 게임 데이터를 주입하지 않은 HTML, CSS, JavaScript 및 정적 리소스를 제공한다. 브라우저는 CSR 방식으로 공통 AJAX(fetch)를 사용해 인증된 HTTP API에서 필요한 데이터를 조회하고 MQTT over WebSocket으로 실시간 갱신한다. 별도의 프론트엔드 서버를 구성하지 않는다. 게임 규칙 및 데이터 정합성의 기준은 Jetson이다.

Flask 앱, 인증, 브라우저 자원과 Compose는 저장소 최상위의 [web/](../../web/)에서 관리한다.

## 2. 기술 스택 및 버전

| 기술 | 초기 기준 | 역할 |
| --- | --- | --- |
| HTML | HTML Living Standard (HTML5 계열) | 화면 구조 및 의미 |
| CSS | 현대 CSS 표준 기능 (Flexbox/Grid 등) | 화면 레이아웃 및 스타일; 단일 CSS 버전은 없음 |
| JavaScript | ECMAScript 2022(ES2022) 호환 범위 권장 | 상태 갱신, 이벤트 처리, HTTP 요청 |
| Flask | 3.1.x | 정적 자원 및 REST API 제공 |
| Jinja2 | 3.1.x (Flask 의존성) | 게임 데이터 SSR에 사용하지 않음 |
| Paho JavaScript | 1.1.0 | MQTT over WebSocket 구독 |
| MQTT | 3.1.1 | 메시지 프로토콜 |
| WebSocket | RFC 6455 | 브라우저 MQTT 전송 |
| 브라우저 | Chrome/Edge/Firefox/Safari의 유지보수 지원 버전 | 실제 시연 브라우저·버전은 검증 시 기록 |

별도 프론트엔드 프레임워크 및 Node.js 빌드 환경을 전제하지 않는다. Paho 1.1.0 배포 파일과 라이선스는 Web 정적 경로에서 제공한다. 브라우저는 릴리스의 `Paho.Client` API를 사용한다.

## 3. 화면 및 기능 요구사항

기획안의 대시보드는 캐릭터와 게임 상태, 센서 및 인식 결과, 자연어 명령, 산책·행동 이력을 한 화면에서 제공한다. 상세 시각 디자인은 UI 가이드라인에서 관리한다.

| ID | 기능 | 요구사항 |
| --- | --- | --- |
| WEB-001 | 초기 접속 | 게임 데이터 없는 Flask 화면을 로드하고 인증 후 공통 AJAX로 현재 게임 상태 및 이력을 가져온다. |
| WEB-002 | 펫 상태 | 캐릭터, 포만감, 행복도, 체력 및 수면 상태를 표시한다. |
| WEB-003 | 환경·인식 | 온습도, 음식 검출 결과 및 관련 상태를 표시한다. |
| WEB-004 | 자연어 입력 | 사용자가 텍스트 명령 또는 대화를 입력하고 접수 및 결과를 확인할 수 있어야 한다. |
| WEB-005 | 산책·보고 | 유효 산책 시간, 방문 지점, 체력 회복량 및 한글 행동 보고를 표시한다. |
| WEB-006 | 펫과 상호작용 | 서버 상태를 펫이 함께 놀 수 있는지 보여 주는 안내로 표시한다. |
| WEB-007 | 실시간 구독 | Pi MQTT 브로커의 WebSocket 구독을 통해 표시 상태를 갱신한다. |
| WEB-008 | 재접속 | 다시 구독하고 HTTP로 누락된 이력과 요청 결과를 복구한다. |
| WEB-009 | 중복 방지 | event_id 및 session_id로 이벤트 표시 중복을 방지한다. |
| WEB-010 | 인증 및 권한 | 세션 인증·인가, CSRF 검증과 401/403 처리에 대응하며 인증 전 보호 데이터를 조회·표시하지 않는다. MQTT는 별도 읽기 전용 인증을 사용한다. |

### 캐릭터 대사와 표시

- 현재 펫의 인증된 이력 중 가장 최근 이벤트가 성공하면 대사를 캐릭터 아래에 표시한다. 자동 배고픔 알림도 같은 경로를 쓴다. 날짜·시간과 확인된 동작 이름을 함께 표시하고, 최신 결과가 실패·미확인이거나 대사가 없으면 말풍선을 숨긴다.
- 웹에서 보낸 요청의 답은 해당 요청 ID로 조회한다. 대화·말풍선·행동 이력에서 소괄호 설명을 빼고 텍스트로 표시한다. DB와 HTTP·MQTT의 보고 원문을 보존한다.
- 동작은 인증된 상태·이력의 동작 번호로 선택한다. 수면·산책·배고픔 등 기본 표정은 실제 상태에 따른다. 대사의 단어로 동작을 실행하지 않는다. LCD는 캐릭터와 메뉴를 표시하고 대사는 웹에서 읽는다.
- '놀기'는 여러 입력에 쓸 수 있는 동작이다. 웹 대화에서 놀이가 실행되어도 점수가 오르지 않는다. 깨어 있는 펫이 실제 흔들림을 감지하면 동작의 종류와 관계없이 [흔들기 보상](../specifications/game-rules.md)을 받는다.

## 4. 데이터 흐름 및 인터페이스

```mermaid
flowchart LR
    B["Browser"] <-->|HTTP: 조회/명령| F["Web / Flask"]
    F --> G["Jetson / Game Engine"]
    G -->|MQTT 발행| M["Pi / Mosquitto"]
    M -->|WebSocket 구독| B
```

HTTP 경로와 요청·응답은 [restful-api.md](../specifications/restful-api.md), MQTT 연결·토픽·메시지 및 전송 규격은 [mqtt-protocol.md](../specifications/mqtt-protocol.md)가 기준이다. 기획안은 GET /api/state, GET /api/history, POST /api/chat, GET /api/chat/{request_id}를 정의한다. 상세 스키마는 해당 명세에서 확정한다.

모든 REST API 호출은 공통 AJAX 모듈, MQTT 구독은 공통 MQTT 모듈을 사용한다. 로그인·로그아웃·세션 만료 및 권한 오류의 처리 계약은 REST API 명세에서 확정한다. 초기 조회와 실시간 수신이 교차할 수 있으므로 오래된 상태가 최신 상태를 덮어쓰지 않도록 순서 정책을 명세에서 정의한다. HTTP 202 접수는 요청 실행 성공과 구분한다. MQTT 결과가 누락되면 HTTP 결과 조회로 복구한다. 브라우저는 상태 변경 계산이나 물리 장치 제어를 직접 수행하지 않는다.

## 5. 초기 개발 및 유지보수

1. Web 컴포넌트의 요구사항과 UI 가이드 및 API·MQTT 명세를 확인한다.
2. 실제 Flask와 가상 데이터로 초기 화면 및 사용자 조작을 검증한다.
3. HTTP 초기 조회·명령 접수와 결과 표시를 연결한다.
4. Pi의 MQTT WebSocket 구독 및 연결 종료·복구를 검증한다.
5. 실제 장치 연결 후 서버 상태와 화면 표시를 대조한다.

브라우저 개발자 도구의 Network에서 HTTP 상태와 WebSocket 연결을, Console에서 JavaScript 오류를 확인한다. 사용자 및 LLM 출력 문자열은 안전하게 표시하고 임의 HTML 실행을 방지한다. 실제 자격 증명은 공개 정적 자원에 포함하지 않는다. 브라우저용 MQTT 읽기 자격 증명은 노출될 수 있으며 Flask 인증과 별개이므로 읽기 전용 ACL과 팀 전용망 정책을 적용한다. 인증 만료 및 로그아웃 시 보호 데이터와 MQTT 연결을 정리한다. 평문 통신의 한계 및 보안 검증은 [보안 가이드](../guidelines/security.md)를 따른다.

| 현상 | 확인 순서 |
| --- | --- |
| 화면 로딩 실패 | Flask 접속, HTTP 응답, 정적 파일 경로 |
| 데이터 표시 안 됨 | 초기 조회 JSON, 필드 이름, 브라우저 오류 |
| 실시간 갱신 실패 | Pi 주소·9001 리스너, WebSocket, 인증, 구독 토픽 |
| 채팅 결과 미표시 | HTTP 접수 상태, request_id, MQTT 결과, HTTP 재조회 |
| 중복/오래된 상태 | event_id/session_id 및 메시지 순서·Retain 처리 |
| 오프라인 시연 실패 | 외부 CDN/폰트 의존성 및 로컬 리소스 제공 여부 |

### Docker Compose 배포

Web은 [웹 Compose](../../web/compose.yaml)로 Flask와 브라우저 자원을 함께 배포한다. HTML, CSS, JavaScript 및 템플릿은 애플리케이션 이미지 또는 승인된 정적 파일 배포 방식으로 제공하며, 독립 프론트엔드 컨테이너나 Node.js 서버를 기본 구성에 추가하지 않는다. Flask의 5000 포트가 LAN 브라우저에서 접근 가능해야 하고, 브라우저는 Raspberry Pi의 실제 LAN 주소와 WebSocket 9001 포트를 사용한다. Docker 내부 서비스 이름은 브라우저가 직접 해석할 수 있다고 가정하지 않는다. 프론트엔드 실행 환경은 브라우저이며 Docker는 서버 배포 및 개발 검증에 적용된다.

Flask의 `/`에서 대시보드 HTML을, `/static/`에서 CSS와 JavaScript를 제공한다. 브라우저의 REST 흐름은 [Web 대시보드 계획](../plans/progress/web-dashboard.md)에 기록한 가상 API로 검증한다. 최초 계정 설정·세션·로그인·로그아웃·비밀번호 변경은 Web의 Flask에서 실행되며 계정 설정은 [Web 실행 절차](../../web/README.md)에 따라 준비한다. 상태·이력과 저장된 명령 결과는 Jetson 조회 서비스에 요청한다. 원본 캐릭터는 로컬 정적 파일에서 읽는다. 로그인과 대시보드 흐름은 [Playwright 검증](../../web/verification/README.md)으로 확인한다. 웹은 [실행 스크립트](../../web/run.sh)로 실행·종료한다. 자세한 배포 책임은 [Jetson](jetson.md), [Raspberry Pi](raspberry-pi.md), [Docker 가이드](../guidelines/docker.md)를 따른다.

## 6. 완료 기준 및 미결정 사항

기획된 화면 요소가 서버 상태를 일관되게 표시하고 채팅·산책 이력·실시간 갱신이 작동해야 한다. 브로커 중단 상태에서도 HTTP 조회가 유지되고 복구 이후 이벤트가 중복 표시되지 않는지 검증한다. 실제 사용 브라우저와 라이브러리 버전, 테스트 환경, 화면 및 연결 실패 결과를 개발 계획에 기록한다.

추가 검증: 인증 전 보호 API 401, 권한 오류 403, CSRF 실패, 세션 만료·로그아웃, MQTT 계정·ACL, 공통 AJAX 오류 및 XSS 방어를 확인한다.

Jetson 게임 명령 처리와 모델 연결은 후속 작업이다. 입력 제한과 자동 결과 조회 주기의 제안값은 [REST 명세](../specifications/restful-api.md)를 기준으로 합의한다.

## 7. 관련 문서 및 공식 자료

- [HTML](../guidelines/html.md), [CSS](../guidelines/css.md), [JavaScript](../guidelines/javascript.md), [UI 디자인](../guidelines/ui-design.md), [MQTT](../guidelines/mqtt.md), [Logging](../guidelines/logging.md), [보안](../guidelines/security.md)
- [HTTP API](../specifications/restful-api.md), [MQTT 통신 규격](../specifications/mqtt-protocol.md), [게임 규칙](../specifications/game-rules.md), [Jetson](jetson.md), [Raspberry Pi](raspberry-pi.md)
- [HTML Living Standard](https://html.spec.whatwg.org/), [MDN JavaScript](https://developer.mozilla.org/en-US/docs/Web/JavaScript), [MDN CSS](https://developer.mozilla.org/en-US/docs/Web/CSS), [Paho JavaScript](https://github.com/eclipse-paho/paho.mqtt.javascript), [Flask](https://flask.palletsprojects.com/en/stable/)
- [개발 계획](../plans/requested/): 파일명 web-기능.md, 위 요구사항 ID를 참조한다.
