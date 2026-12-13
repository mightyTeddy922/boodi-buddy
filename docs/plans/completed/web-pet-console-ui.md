# Web 캐릭터 화면 개편

- 사용자가 제시한 컬러 육성 게임기 화면을 Web의 시각 방향에 반영한다. 부디버디 스프라이트, 자체 배경과 독자적인 외곽 디자인을 사용한다.
- 기준은 [Web](../../components/web.md), [UI 디자인](../../guidelines/ui-design.md), [HTML](../../guidelines/html.md), [CSS](../../guidelines/css.md), [보안](../../guidelines/security.md)이다. [최초 설정과 게임 조회](../completed/web-first-run-and-game-data.md)의 기능과 인터페이스를 유지한다.
- [x] 캐릭터 방을 게임기 화면의 중심에 배치하고 상태·대화·기록의 시각적 위계를 조정한다.
- [x] Web UI 지침에 게임 화면, 파스텔 프레임, 조작 탐색 및 모바일 배치를 기록한다.
- [x] 로컬 브라우저에서 로그인 후 모바일·데스크톱 화면과 실제 캐릭터·배경을 확인하고 대시보드 검증을 재실행한다.

## 배경 제작

내장 ImageGen으로 캠퍼스 방 배경을 생성해 [campus-room.png](../../../web/static/scenes/campus-room.png)에 저장했다. 캐릭터는 [UI 지침](../../guidelines/ui-design.md)에 기록한 프로젝트 원본 스프라이트를 사용한다.

> Use case: stylized-concept. Asset: background only for Boodi Buddy, an original Korean campus virtual-pet website. Draw a cozy miniature pixel-art room in a front-facing 2D video-game view. Use a landscape 3:2 composition of chunky, crisply edged pixel clusters, with a color palette of muted peach, fresh lilac, periwinkle blue, pale mint and warm cream. Give the far wall an arched window with a campus garden and blue sky, one compact blue wooden bookshelf at the left, and a small mint floor plant at the right. A low soft peach rug defines a generous empty floor in the lower center for the app's separate character sprite. Have the vertical walls take roughly the top 55% and the floor take the lower 45%. Read clearly at 500 pixels wide, simple geometric furnishings, no microscopic detail or photographic textures. Original environment design, simple flat front perspective, no gradient shading. No characters, no text, no symbols, no clock, no device casing, no logos, no buttons or UI.

## 검증 결과

- 로컬 5000번 웹에 배포했다. 실제 개발 계정으로 로그인해 캠퍼스 배경과 상상부기 원본을 표시하고 로그아웃 후 화면이 숨겨지는 것을 확인했다.
- 1280px 및 390px 스크린샷을 검토했다. 320px과 390px에서 가로 넘침이 없었고 부디버디 캐릭터는 좁은 화면의 96px 프레임과 넓은 화면의 144px 프레임에서 표시됐다. 키보드 Enter로 산책 기록으로 이동했다.
- 주요 본문과 배경 토큰 조합의 명도 대비가 4.5:1 이상이며 Playwright의 인증·CSRF·이력·결과·반응형 검증이 통과했다.
