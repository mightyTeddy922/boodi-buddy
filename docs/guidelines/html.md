# HTML 개발 가이드라인

## 1. 역할 및 실행 환경

- HTML Living Standard를 기준으로 화면의 의미, 구조와 접근성을 정의한다. CSS는 표현, JavaScript는 동작과 데이터 조회를 담당한다.
- Flask에서 게임 데이터 없는 HTML/CSS/JS를 제공하고 인증 후 공통 AJAX로 데이터를 조회하는 CSR을 사용한다. Jinja2는 데이터 없는 공통 구조에만 사용할 수 있으며 게임 데이터 SSR 및 인라인 데이터 주입을 하지 않는다.
- 화면 구조만 읽어도 영역의 목적과 동작 연결 지점을 알 수 있게 작성한다. 별도 프론트엔드 프레임워크나 빌드 환경을 임의로 추가하지 않는다.
- 디자인은 [ui-design.md](ui-design.md), 기능은 [Web](../components/web.md)을 기준으로 한다.

## 2. 작성 및 명명 규칙

- doctype, html lang="ko", UTF-8 charset, viewport, 의미 있는 title을 명시한다.
- 태그·속성명은 소문자, 속성값은 큰따옴표, 들여쓰기는 2칸 공백을 사용한다. 일반 요소의 닫는 태그를 생략하지 않고 void 요소에 닫는 태그를 붙이지 않는다.
- HTML 파일·id·data-* 이름은 의미 있는 kebab-case를 사용한다. id는 문서 내 유일해야 한다. 클래스명은 css.md를 따른다.
- CSS는 class, JS 동작 연결은 안정적인 id 또는 data-*를 사용한다. 스타일 변경이 JS 동작을 깨뜨리지 않도록 한다.
- 불필요한 div 중첩, 의미 없는 이름, 복제된 영역을 줄인다. 반복 구조는 필요한 경우 HTML template로 관리한다.
- HTML/CSS/JS의 공유 식별자를 변경하면 관련 코드와 테스트를 함께 수정한다. 주석은 비자명한 구조와 목적을 설명한다.

## 3. 시맨틱 구조

| 요소 | 사용 목적 |
| --- | --- |
| header, main, footer | 주요 화면 랜드마크 |
| section, h1~h6 | 내용 영역과 제목 계층 |
| nav, a | 실제 탐색 및 이동 |
| button | 사용자 동작 실행 |
| form, label, input, textarea | 입력 및 제출 |
| ul, ol, li | 이력 및 목록 |
| table, th, td | 행·열 관계의 데이터 |
| meter, progress | 범위가 있는 상태값과 작업 진행률을 구분 |

- 화면의 주 제목은 h1, 하위 제목은 의미에 따라 계층화한다. 글자 크기만을 이유로 태그를 선택하지 않는다.
- 클릭 가능한 div 대신 button 또는 a를 사용한다. 표는 레이아웃용이 아니라 표 데이터에 사용하며 제목/설명 및 th의 scope를 지정한다.
- 게임 상태값은 meter 등을 우선 검토하고 수치, 범위, 라벨을 함께 제공한다.

## 4. CSR 및 표시 상태

- 최초 HTML에는 데이터 영역과 로딩·미확인 표현만 정의한다. 서버가 확정하지 않은 게임 값을 실제 값처럼 표시하지 않는다.
- 인증 전에는 보호 데이터를 조회·표시하지 않는다. 인증 만료/로그아웃 시 관련 화면과 데이터를 정리한다.
- 로딩, 빈 결과, 오류, 권한 부족, 연결 끊김, 오래된 데이터 및 정상 상태를 구분할 수 있는 구조를 제공한다.
- HTML template 복제, 안전한 DOM 생성 및 텍스트 출력을 이용한다. API/MQTT/LLM 문자열을 HTML로 해석하여 삽입하지 않는다.
- hidden 및 data-*는 보안 저장소가 아니다. 비밀값, 자격 증명, 불필요한 원본 응답을 DOM에 포함하지 않는다.

## 5. 폼 및 접근성

- 모든 입력에 label을 연결한다. placeholder로 라벨을 대체하지 않는다. 입력 목적에 맞는 type, name, autocomplete 및 명세의 required/maxlength 등을 적용한다.
- button에는 type="button" 또는 type="submit"을 명시한다. submit 이벤트를 처리하여 Enter와 키보드 제출을 지원한다.
- 로그인 비밀번호가 기본 GET 제출이나 스크립트 실패로 URL에 포함되지 않도록 POST 기반 제출 및 오류 처리를 검증한다.
- 클라이언트 검사는 사용성을 위한 것이며 서버 검증과 인증·인가를 대체하지 않는다. 중복 제출은 UI와 서버 정책을 함께 적용한다.
- 의미 있는 이미지에는 alt를, 장식 이미지에는 빈 alt를 지정한다. 키보드 조작과 자연스러운 탭 순서를 유지하고 양의 tabindex를 지양한다.
- 필요한 상태 안내는 role="status", aria-live, aria-describedby 등으로 연결한다. 센서값마다 과도하게 알리지 않는다. 기본 시맨틱 요소를 우선하고 실제 동작과 다른 ARIA를 넣지 않는다.
- 화면 전환과 오류 안내 후 포커스가 숨겨진 영역에 남지 않도록 한다. 색상·아이콘만으로 중요한 정보를 전달하지 않는다.

## 6. 리소스 및 보안

- 스타일과 스크립트는 외부 로컬 파일로 제공한다. 인라인 style, onclick, javascript: URL을 기본 사용하지 않는다.
- 자체 스크립트는 type="module"을 기본으로 검토한다. Paho JS의 일반 스크립트 로딩 순서와 실제 API는 검증한다.
- CSS/JS/이미지/폰트는 Flask에서 제공하여 인터넷 CDN 없이 실행할 수 있게 한다.
- 실제 비밀번호, 토큰, MQTT 쓰기 계정 및 비밀값을 HTML·스크립트에 하드코딩하지 않는다. 외부 URL과 동적 속성은 허용된 값만 사용한다.
- 인증 API와 CSRF는 명세를 따른다. HTTP 평문 통신의 한계 및 보안 요구사항은 [security.md](security.md)를 따른다.

## 7. 예시

실제 경로·화면 ID를 확정하지 않는 구조 예시이다.

```html
<!doctype html>
<html lang="ko">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>부디버디</title>
    <link rel="stylesheet" href="/static/css/common.css">
    <script type="module" src="/static/js/dashboard.js"></script>
  </head>
  <body>
    <main>
      <h1>부디버디</h1>
      <section class="pet-status" aria-labelledby="pet-status-heading">
        <h2 id="pet-status-heading">캐릭터 상태</h2>
        <p id="pet-name">미확인</p>
        <p id="status-message" role="status">데이터 확인 중</p>
        <div id="energy-panel" hidden>
          <label for="pet-energy">체력</label>
          <meter id="pet-energy" min="0" max="100" value="0"></meter>
          <span id="pet-energy-value"></span>
        </div>
      </section>
    </main>
  </body>
</html>
```

검증된 서버 상태를 받은 후 meter 및 수치와 패널 표시를 갱신한다. 숨겨진 0은 실제 초기 게임 상태를 뜻하지 않는다.

## 8. 완료 기준

- [ ] HTML 문법, 시맨틱 구조, 유일한 id 및 역할 분리 확인.
- [ ] 최초 미확인 상태, 인증 전후 및 오류 표시 확인.
- [ ] 폼 제출, 키보드, 라벨, 이미지 대체 텍스트, 포커스 확인.
- [ ] 사용자/LLM 문자열의 안전한 출력 및 비밀값 미노출 확인.
- [ ] 오프라인 리소스 로딩과 실제 시연 브라우저 확인.
- [ ] 공유 식별자 변경 시 CSS/JS 및 문서 정합성 확인.

관련: [CSS](css.md), [JavaScript](javascript.md), [UI](ui-design.md), [보안](security.md), [REST API](../specifications/restful-api.md), [HTML 표준](https://html.spec.whatwg.org/).
