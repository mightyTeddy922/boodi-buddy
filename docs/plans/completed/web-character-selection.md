# 기본 펫 3종과 캐릭터 전환

- [게임 규칙](../../specifications/game-rules.md), [테이블 정의](../../specifications/table-definition.md), [REST](../../specifications/restful-api.md) 및 [보안](../../guidelines/security.md)을 갱신한다.
- [x] 개발·운영 시드에 기본 펫 세 마리를 제공한다. [기존 DB 이관](jetson-active-pet-migration.md)은 초기 펫과 이력을 보존했다.
- [x] Web과 Simulator에 같은 활성 펫 선택을 제공한다. SQLite에 저장하고 기존 MQTT 및 가상 Arduino STATE를 사용한다. 기록 중 또는 미정산 산책이 있으면 전환을 거절한다.
- [x] 격리 Playwright에서 웹과 Simulator 양방향 전환, 펫별 수치·이력, 산책 중 전환 거절을 확인했다. 재시작 후 선택, 미인증·CSRF·미등록 ID 거절, 내부 키 검증, 단위 테스트 13개를 확인했다.
- [x] 로컬 개발 Web과 Simulator를 배포했다. 시뮬레이터 재생성으로 메모리 이벤트 콘솔은 초기화됐다. 실제 Jetson 연결 경계는 후속 통합에서 검증한다.
