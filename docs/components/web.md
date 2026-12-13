# Web

> 상태: 초기 설계 및 권장 환경. 원본 기획안 4, 8~11페이지의 웹 대시보드를 기준으로 한다.

## 1. 개요

웹 대시보드는 게임 상태를 사용자에게 표시하고 자연어 요청을 중앙 서버에 전달하는 브라우저 애플리케이션이다. Flask가 게임 데이터를 주입하지 않은 HTML, CSS, JavaScript 및 정적 리소스를 제공한다. 브라우저는 CSR 방식으로 공통 AJAX(fetch)를 사용해 인증된 HTTP API에서 필요한 데이터를 조회하고 MQTT over WebSocket으로 실시간 갱신한다. 별도의 프론트엔드 서버를 구성하지 않는다. 게임 규칙 및 데이터 정합성의 기준은 Jetson이다.

개발 위치: [jetson/](../../jetson/) 내부 웹 영역. 세부 경로는 컴포넌트 구현 계획에서 확정한다.

## 2. 기술 스택 및 버전

| 기술 | 초기 기준 | 역할 |
| --- | --- | --- |
| HTML | HTML Living Standard (HTML5 계열) | 화면 구조 및 의미 |
| CSS | 현대 CSS 표준 기능 (Flexbox/Grid 등) | 화면 레이아웃 및 스타일; 단일 CSS 버전은 없음 |
| JavaScript | ECMAScript 2022(ES2022) 호환 범위 권장 | 상태 갱신, 이벤트 처리, HTTP 요청 |
| Flask | 3.1.x | Jetson과 동일한 HTTP 서버 |
| Jinja2 | 3.1.x (Flask 의존성) | 게임 데이터 SSR에 사용하지 않음 |
| Paho JavaScript | 1.1.0 후보 | MQTT over WebSocket 구독 |
| MQTT | 3.1.1 | 메시지 프로토콜 |
| WebSocket | RFC 6455 | 브라우저 MQTT 전송 |
| 브라우저 | Chrome/Edge/Firefox/Safari의 유지보수 지원 버전 | 실제 시연 브라우저·버전은 검증 시 기록 |

별도 React/Vue 등의 프론트엔드 프레임워크 및 Node.js 빌드 환경을 전제하지 않는다. Paho JS는 기획안의 통신용 라이브러리이며 웹 프레임워크가 아니다. Paho 1.1.0은 기존 기획과 호환되는 후보로 선택했다. 사용 중인 정확한 배포 파일·API namespace·보안 및 브라우저 호환성을 확인하고 고정한다. 외부 인터넷 차단 시연에 대비해 필요한 JS·CSS·이미지는 로컬에서 제공할 수 있어야 한다.

## 3. 화면 및 기능 요구사항

기획안의 대시보드는 캐릭터와 게임 상태, 센서 및 인식 결과, 자연어 명령, 산책·행동 이력을 한 화면에서 제공한다. 상세 시각 디자인은 UI 가이드라인에서 관리한다.

| ID | 기능 | 요구사항 |
| --- | --- | --- |
| WEB-001 | 초기 접속 | 게임 데이터 없는 Flask 화면을 로드하고 인증 후 공통 AJAX로 현재 게임 상태 및 이력을 가져온다. |
| WEB-002 | 펫 상태 | 캐릭터, 포만감, 행복도, 체력 및 수면 상태를 표시한다. |
| WEB-003 | 환경·인식 | 온습도, 음식 검출 결과 및 관련 상태를 표시한다. |
| WEB-004 | 자연어 입력 | 사용자가 텍스트 명령 또는 대화를 입력하고 접수 및 결과를 확인할 수 있어야 한다. |
| WEB-005 | 산책·보고 | 유효 산책 시간, 방문 지점, 체력 회복량 및 한글 행동 보고를 표시한다. |
| WEB-006 | 연결 상태 | Jetson 및 Arduino 연결 상태를 표시한다. 브라우저 자체의 연결 실패와 구분하는 세부 정책은 TBD이다. |
| WEB-007 | 실시간 구독 | Pi MQTT 브로커의 WebSocket 구독을 통해 표시 상태를 갱신한다. |
| WEB-008 | 재접속 | 다시 구독하고 HTTP로 누락된 이력과 요청 결과를 복구한다. |
| WEB-009 | 중복 방지 | event_id 및 session_id로 이벤트 표시 중복을 방지한다. |
| WEB-010 | 인증 및 권한 | 세션 인증·인가, CSRF 검증과 401/403 처리에 대응하며 인증 전 보호 데이터를 조회·표시하지 않는다. MQTT는 별도 읽기 전용 인증을 사용한다. |

## 4. 데이터 흐름 및 인터페이스

```mermaid
flowchart LR
    B["Browser"] <-->|HTTP: 조회/명령| F["Flask / Game Engine"]
    F -->|MQTT 발행| M["Pi / Mosquitto"]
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

Web은 Jetson의 Flask 애플리케이션과 함께 Docker Compose로 배포한다. HTML, CSS, JavaScript 및 템플릿은 애플리케이션 이미지 또는 승인된 정적 파일 배포 방식으로 제공하며, 독립 프론트엔드 컨테이너나 Node.js 서버를 기본 구성에 추가하지 않는다. Flask의 5000 포트가 LAN 브라우저에서 접근 가능해야 하고, 브라우저는 Raspberry Pi의 실제 LAN 주소와 WebSocket 9001 포트를 사용한다. Docker 내부 서비스 이름은 브라우저가 직접 해석할 수 있다고 가정하지 않는다. 프론트엔드 실행 환경은 브라우저이며 Docker는 서버 배포 및 개발 검증에 적용된다.

자세한 배포 책임과 서비스 구성은 [Jetson](jetson.md), [Raspberry Pi](raspberry-pi.md), [Docker 가이드](../guidelines/docker.md)를 따른다. 실제 컨테이너 배포 후 정적 자원 제공, HTTP 조회 및 WebSocket 연결을 검증한다.

## 6. 완료 기준 및 미결정 사항

기획된 화면 요소가 서버 상태를 일관되게 표시하고 채팅·산책 이력·실시간 갱신이 작동해야 한다. 브로커 중단 상태에서도 HTTP 조회가 유지되고 복구 이후 이벤트가 중복 표시되지 않는지 검증한다. 실제 사용 브라우저와 라이브러리 버전, 테스트 환경, 화면 및 연결 실패 결과를 개발 계획에 기록한다.

추가 검증: 인증 전 보호 API 401, 권한 오류 403, CSRF 실패, 세션 만료·로그아웃, MQTT 계정·ACL, 공통 AJAX 오류 및 XSS 방어를 확인한다.

미정: 로그인/로그아웃 및 CSRF API 계약, 인증·세션 처리 방식, MQTT 읽기 자격 증명 전달, 구체적인 화면 구성·반응형 기준, HTML/JS/CSS 파일 위치, Paho 배포 파일 버전 검증, 로딩·실패 표시, 입력 길이 제한, 결과 조회 주기, 최신 상태 순서 정책.

## 7. 관련 문서 및 공식 자료

- [HTML](../guidelines/html.md), [CSS](../guidelines/css.md), [JavaScript](../guidelines/javascript.md), [UI 디자인](../guidelines/ui-design.md), [MQTT](../guidelines/mqtt.md), [Logging](../guidelines/logging.md), [보안](../guidelines/security.md)
- [HTTP API](../specifications/restful-api.md), [MQTT 통신 규격](../specifications/mqtt-protocol.md), [게임 규칙](../specifications/game-rules.md), [Jetson](jetson.md), [Raspberry Pi](raspberry-pi.md)
- [HTML Living Standard](https://html.spec.whatwg.org/), [MDN JavaScript](https://developer.mozilla.org/en-US/docs/Web/JavaScript), [MDN CSS](https://developer.mozilla.org/en-US/docs/Web/CSS), [Paho JavaScript](https://github.com/eclipse-paho/paho.mqtt.javascript), [Flask](https://flask.palletsprojects.com/en/stable/)
- [개발 계획](../plans/requested/): 파일명 web-기능.md, 위 요구사항 ID를 참조한다.
