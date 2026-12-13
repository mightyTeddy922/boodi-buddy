# CSS 개발 가이드라인

## 1. 기본 원칙

- 일반 CSS 표준을 사용한다. 별도 프레임워크, 전처리기, 빌드 도구를 임의 추가하지 않는다.
- 디자인의 원본은 [ui-design.md](ui-design.md)이다. 다마고치 미츠 스타일과 부디버디 자체 리소스, 색상, 도트 및 가독성을 유지한다.
- HTML은 구조, CSS는 외형, JavaScript는 동작이다. CSS에서 인증·인가나 게임 로직을 구현하지 않는다.
- 공통 스타일과 화면별 스타일을 분리하고 한 영역 수정이 무관한 영역에 영향을 주지 않도록 한다.
- 외부 CDN·웹 폰트에 의존하지 않고 Flask의 로컬 리소스를 사용한다.

## 2. 파일과 명명

| 구분 | 책임 |
| --- | --- |
| common.css | 공통 토큰, 기본 요소, 공통 레이아웃·UI |
| dashboard.css | 화면 고유 레이아웃 및 스타일 |
| 컴포넌트 CSS | 반복 UI가 커질 경우 필요한 단위로 분리 |

파일명은 예시이며 실제 경로는 개발 계획에서 확정한다. 공통 CSS를 먼저 로드하고 화면별 CSS를 이후 적용한다. 필요 이상의 파일 및 디자인 시스템을 만들지 않는다.

- 파일명, 사용자 정의 속성, 기본 클래스 이름은 kebab-case로 작성한다.
- 컴포넌트 클래스는 BEM의 block, block__element, block--modifier 형태를 우선 사용한다. is-loading, is-disconnected 등 명시적인 상태 클래스도 허용한다. 모든 요소에 기계적으로 클래스를 부여하지 않는다.
- red-box, left-div보다 pet-status 등 의미 중심의 이름을 사용한다.
- 들여쓰기는 2칸 공백, 한 줄에 하나의 선언, 콜론 뒤 공백, 세미콜론을 사용한다. 배치·크기, 박스 모델, 글자, 시각 표현, 애니메이션 순으로 관련 선언을 묶는다.
- 낮고 예측 가능한 선택자 명시도를 유지한다. id 선택자, 깊은 DOM 의존, 과도한 덮어쓰기와 !important 사용을 지양한다. 예외가 필요하면 근거를 기록한다.

## 3. 디자인 토큰 및 재사용

- 공통 색상, 글꼴, 간격, 모서리 등은 CSS 사용자 정의 속성으로 관리한다. 이름은 --color-text, --space-md 등 의미 중심으로 작성한다.
- 디자인 가이드의 팔레트를 사용하며 같은 의미의 값을 여러 파일에서 반복 정의하지 않는다.
- 버튼, 상태 막대, 카드, 메시지, 연결 표시 등 반복 표현을 공통화한다. 화면 전용 선택자는 해당 영역에 한정한다.
- 한글 글꼴 및 이미지의 라이선스와 가독성을 확인한다. 오프라인용 로컬 글꼴 또는 시스템 대체 글꼴을 사용한다.
- JS는 상태 클래스나 검증된 속성을 변경한다. 수치 표시에는 meter 등 기본 요소 또는 제한된 숫자 CSS 속성을 사용한다. 외부 문자열을 CSS 선언이나 URL로 직접 조립하지 않는다.

## 4. 레이아웃 및 반응형

- Flexbox/Grid를 우선 사용한다. absolute/fixed, 고정 너비·높이 및 불필요한 z-index 경쟁을 피한다.
- 작은 화면부터 구성하고 콘텐츠에 맞는 미디어 쿼리로 확장한다. 구체적인 분기점은 실제 시연 화면에서 확정한다.
- 텍스트와 공간에는 rem 등 상대 단위를 검토하고 도트 이미지·테두리 등 픽셀 정확도가 필요한 경우 px을 사용한다.
- 유연한 너비, max-width, box-sizing, 줄바꿈을 적용한다. 긴 한글 메시지와 많은 이력으로 영역이 잘리지 않게 한다.
- 일반 화면 가로 스크롤을 지양하되 표 등 필요한 콘텐츠 영역의 자체 스크롤을 허용한다.
- 캐릭터 도트는 원본 비율 및 픽셀 경계를 유지하고 가능한 정수 배율과 image-rendering: pixelated를 적용한다.

## 5. 상태 및 접근성

- 로딩, 오류, 인증 필요, 권한 부족, 연결 끊김, 오래된 데이터, 빈 결과를 정상 화면과 구분한다.
- 색상만으로 의미를 전달하지 않는다. UI 가이드의 본문 대비 4.5:1 이상 목표와 실제 읽기 편한 글자 크기를 확인한다.
- hover, focus-visible, active, disabled 등 조작 상태를 정의하고 키보드 포커스를 제거하지 않는다.
- hidden 속성을 일반 display 규칙으로 무효화하지 않는다. CSS 숨김, pointer-events, opacity는 보안 또는 인증 판단의 대체 수단이 아니다. 실제 버튼 disabled와 동작을 일치시킨다.
- prefers-reduced-motion을 고려하며 모션을 줄여도 핵심 상태 정보는 남긴다. 과도한 깜빡임이나 전체 화면 전환을 지양한다.
- 화면 확대와 시스템 글꼴 변경 시 주요 조작 및 정보 접근을 유지한다.

## 6. 성능 및 유지보수

- 불필요한 레이아웃 재계산과 장식 효과를 줄인다. 적합한 경우 transform/opacity를 사용하고 transition: all을 남용하지 않는다.
- 외부 @import 및 불필요한 리소스 요청을 금지한다. 사용하지 않는 규칙, 임시 디버그 스타일을 제거한다.
- 실제 시연 브라우저에서 호환성과 대체 표현을 확인한다. 새로운 라이브러리 도입은 협의한다.
- 디자인 토큰·클래스·화면 상태 변경 시 HTML/JS 및 UI 문서를 함께 갱신한다.

## 7. 예시

```css
:root {
  --color-text: #493d46;
  --color-surface: #fffdf5;
  --color-warning: #8a561e;
  --space-md: 1rem;
  --radius-md: 0.75rem;
}

.pet-status {
  display: grid;
  gap: var(--space-md);
  padding: var(--space-md);
  border-radius: var(--radius-md);
  background-color: var(--color-surface);
  color: var(--color-text);
}

.pet-status__message {
  overflow-wrap: anywhere;
}

.pet-status--stale .pet-status__message {
  color: var(--color-warning);
}

.pet-status__sprite {
  image-rendering: pixelated;
}

button:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 3px;
}

@media (prefers-reduced-motion: reduce) {
  .pet-status__sprite {
    animation: none;
  }
}
```

색상은 UI 가이드 기준이며 간격 및 클래스는 작성 형식 설명용이다.

## 8. 완료 기준

- [ ] 공통/화면 전용 스타일 분리, 토큰 및 클래스 일관성 확인.
- [ ] 도트 원본 비율과 UI 가이드 유지 확인.
- [ ] 선택자 명시도, 중복 및 불필요한 덮어쓰기 점검.
- [ ] 작은 화면, 글자 확대, 긴 메시지, 최대 데이터에서 표시 확인.
- [ ] 로딩/실패/연결/포커스, 명도 대비 및 모션 감소 확인.
- [ ] 실제 브라우저와 오프라인 환경 검증.

관련: [HTML](html.md), [JavaScript](javascript.md), [UI](ui-design.md), [Web](../components/web.md), [보안](security.md).
