async (page) => {
  const webUrl = "http://127.0.0.1:15014/";
  const simulator = await page.context().newPage();
  const errors = [];
  const expect = (condition, message) => {
    if (!condition) throw new Error(message);
  };
  page.on("pageerror", (error) => errors.push(error.name));
  simulator.on("pageerror", (error) => errors.push(error.name));

  try {
    await page.goto(webUrl);
    const unauthorized = await page.request.get(new URL("api/state", webUrl).href);
    expect(unauthorized.status() === 401, "로그인 전 게임 API 접근이 허용됨");
    const socketOpening = page.waitForEvent("websocket", {
      predicate: (socket) => socket.url() === "ws://127.0.0.1:19004/mqtt",
    });
    await page.getByLabel("사용자명").fill("e2e-fixture");
    await page.locator("#login").getByLabel("비밀번호", { exact: true }).fill("browser-test-only");
    await page.getByRole("button", { name: "로그인", exact: true }).click();
    const socket = await socketOpening;
    await page.locator("#energy-value").getByText("50 / 100").waitFor();
    expect(await page.locator("#walk-history[open], #event-history[open]").count() === 0, "이력 영역이 기본으로 펼쳐짐");
    await page.locator("#walk-history summary").click();
    await page.locator("#event-history summary").click();

    await simulator.setViewportSize({ width: 390, height: 844 });
    await simulator.goto("http://127.0.0.1:15015/");
    const advanced = simulator.locator("#advanced-controls");
    expect(await advanced.getByRole("heading", { name: "가상 Jetson" }).count() === 0,
      "상세 설정이 기본 화면에 표시됨");
    await simulator.getByRole("button", { name: "연결", exact: true }).click();
    await page.getByText("펫이 함께 놀 준비를 마쳤어요.").waitFor();
    await advanced.getByText("상세 테스트", { exact: true }).click();
    await simulator.locator("#tft-character").getByText("상상부기").waitFor();
    const webPetState = page.locator("#sleeping");
    const webSprite = page.locator("#character-image");
    const spriteRow = () => webSprite.evaluate((image) => {
      const transform = getComputedStyle(image).transform;
      return transform === "none" ? 0 : -new DOMMatrix(transform).m42 / image.parentElement.clientHeight;
    });
    await webPetState.getByText("깨어 있음", { exact: true }).waitFor();
    await simulator.locator("#tft-mode").getByText("깨어 있음", { exact: true }).waitFor();
    expect(await spriteRow() === 0, "초기 포만감 30 대기 프레임 불일치");
    expect(await simulator.locator("#tft-energy").evaluate((meter) => meter.value === 50),
      "연결 직후 TFT 체력 동기화 실패");
    await simulator.getByText("펫 상태 설정", { exact: true }).click();
    const settings = simulator.locator("#pet-settings-form");
    await settings.getByLabel("포만감", { exact: true }).fill("29");
    await settings.getByLabel("행복도", { exact: true }).fill("65");
    await settings.getByLabel("체력", { exact: true }).fill("25");
    await settings.getByLabel("수면", { exact: true }).selectOption("1");
    const saveState = simulator.getByRole("button", { name: "상태 저장" });
    await saveState.click();
    await page.locator("#satiety-value").getByText("29 / 100").waitFor();
    await page.locator("#happiness-value").getByText("65 / 100").waitFor();
    await page.locator("#energy-value").getByText("25 / 100").waitFor();
    await webPetState.getByText("수면 중").waitFor();
    expect(await spriteRow() === 4, "배고픔보다 수면 프레임이 우선하지 않음");
    await simulator.locator("#tft-mode").getByText("잠자기").waitFor();
    const invalid = await simulator.evaluate(async () => {
      const session = await fetch("/api/session").then((response) => response.json());
      return (await fetch("/api/actions", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrf_token },
        body: JSON.stringify({ action: "set-pet-state", satiety: 42, happiness: 65, energy: 101, sleeping: 1 }),
      })).status;
    });
    expect(invalid === 400, "범위를 벗어난 펫 상태를 서버가 허용함");
    await simulator.getByRole("button", { name: "연결 해제" }).click();
    await settings.getByLabel("포만감", { exact: true }).fill("40");
    await settings.getByLabel("수면", { exact: true }).selectOption("0");
    await saveState.click();
    await webPetState.getByText("깨어 있음").waitFor();
    expect(await spriteRow() === 0, "포만감 40이 대기 프레임에 해당하지 않음");
    await simulator.getByRole("button", { name: "연결", exact: true }).click();
    await simulator.locator("#tft-mode").getByText("깨어 있음", { exact: true }).waitFor();
    const sleepMenu = simulator.getByLabel("메뉴", { exact: true });
    const confirmMenu = simulator.getByRole("button", { name: "메뉴 전송" });
    await sleepMenu.selectOption("4");
    await confirmMenu.click();
    await webPetState.getByText("수면 중", { exact: true }).waitFor();
    await simulator.locator("#tft-mode").getByText("잠자기", { exact: true }).waitFor();
    const enabledMenus = await sleepMenu.evaluate((element) => Array.from(element.options)
      .filter((option) => !option.hidden && !option.disabled && !option.parentElement.disabled)
      .map((option) => option.value));
    expect(enabledMenus.join(",") === "5", "수면 중 깨우기 이외의 메뉴가 열려 있음");
    await simulator.getByLabel("수면 시간 (분, 테스트용)").fill("25");
    await confirmMenu.click();
    await page.locator("#happiness-value").getByText("67 / 100").waitFor();
    await webPetState.getByText("깨어 있음", { exact: true }).waitFor();
    await simulator.locator("#tft-mode").getByText("깨어 있음", { exact: true }).waitFor();
    expect(await simulator.locator("#tft-happiness").evaluate((meter) => meter.value === 67), "TFT 행복도 반영 실패");
    await simulator.getByRole("button", { name: "GPS 산책 시작" }).click();
    await simulator.locator("#gps-seconds").fill("420");
    await simulator.getByRole("button", { name: "GPS 샘플 입력" }).click();
    await simulator.locator("#gps-summary").getByText("교내 420초", { exact: false }).waitFor();
    await simulator.getByRole("button", { name: "산책 적용하기", exact: true }).click();
    await page.locator("#energy-value").getByText("32 / 100").waitFor();
    await page.locator("#walks").getByText("7분 · 체력 +7", { exact: false }).waitFor();
    expect(await simulator.locator("#tft-energy").evaluate((meter) => meter.value === 32),
      "산책 정산 후 TFT 체력 동기화 실패");

    await simulator.getByLabel("온도 (°C)").fill("26");
    await simulator.getByRole("button", { name: "온습도 전송" }).click();
    await page.locator("#temperature").getByText("26 °C").waitFor();
    await page.locator("#humidity").getByText("60%").waitFor();
    await simulator.getByLabel("인식 음식").selectOption("banana");
    await simulator.getByRole("button", { name: "Vision 입력 설정" }).click();
    await page.locator("#food").getByText("바나나 · 90%").waitFor();

    const history = page.locator("#events");
    const actionButton = simulator.getByRole("button", { name: "ACTION 전송" });
    const actionChoice = simulator.getByLabel("동작", { exact: true });
    const actionStatus = page.locator("#pet-play-status");
    const ackMode = simulator.getByLabel("실행 ACK 모드");
    const applyAck = simulator.getByRole("button", { name: "ACK 모드 적용" });
    await simulator.getByLabel("메뉴", { exact: true }).selectOption("1");
    await simulator.getByRole("button", { name: "메뉴 전송" }).click();
    await history.getByText("완료 · 밥 주기 · 먹기", { exact: false }).waitFor();
    await page.locator('#character-image[data-action="3"]').waitFor();
    await actionStatus.getByText("동작 · 먹기", { exact: true }).waitFor();
    await page.locator("#satiety-value").getByText("60 / 100").waitFor();
    expect(await simulator.locator("#tft-satiety").evaluate((meter) => meter.value === 60),
      "밥 주기 후 TFT 포만감 동기화 실패");
    await actionButton.click();
    await page.locator("#satiety-value").getByText("80 / 100").waitFor();
    await ackMode.selectOption("failure");
    await applyAck.click();
    await actionChoice.selectOption("5");
    await actionButton.click();
    await history.getByText("실패 · 가상 Jetson 동작 · 거절", { exact: false }).waitFor();
    await ackMode.selectOption("lost");
    await applyAck.click();
    await actionChoice.selectOption("6");
    await actionButton.click();
    await history.getByText("실행 결과 미확인 · 가상 Jetson 동작 · 놀기", { exact: false }).waitFor();
    const playing = page.locator('#character-image[data-action="6"]');
    expect(await playing.count() === 0, "ACK 미확인 놀이를 웹에서 재생함");
    const getPlayResult = async () => {
      const response = await page.request.get(new URL("api/history", webUrl).href);
      return (await response.json()).events.filter((event) => event.text === "가상 Jetson 동작 · 놀기");
    };
    const [unknown] = await getPlayResult();
    await ackMode.selectOption("success");
    await applyAck.click();
    await simulator.getByRole("button", { name: "마지막 명령 재전송" }).click();
    await history.getByText("완료 · 가상 Jetson 동작 · 놀기", { exact: false }).waitFor();
    const confirmed = await getPlayResult();
    expect(confirmed.length === 1 && confirmed[0].event_id === unknown.event_id,
      "ACTION 재전송이 새 이력을 생성함");
    await playing.waitFor();
    await playing.waitFor({ state: "detached" });
    await settings.getByLabel("포만감", { exact: true }).fill("29");
    await saveState.click();
    await webPetState.getByText("배고픔", { exact: true }).waitFor();
    await simulator.locator("#tft-mode").getByText("배고픔", { exact: true }).waitFor();
    expect(await spriteRow() === 2, "포만감 29가 배고픔 프레임에 해당하지 않음");
    const roomTop = () => page.locator(".pet-room").evaluate((room) => room.getBoundingClientRect().top);
    const beforeShake = await roomTop();
    let releaseHistory;
    const paused = new Promise((resolve) => { releaseHistory = resolve; });
    const historyRoute = new URL("api/history", webUrl).href;
    const historyRequest = page.waitForRequest(historyRoute);
    const pauseHistory = async (route) => {
      await paused;
      await route.continue();
    };
    await page.route(historyRoute, pauseHistory);
    try {
      await simulator.getByRole("button", { name: "흔들기", exact: true }).click();
      await Promise.all([
        simulator.locator("#tft-mode").getByText("놀기", { exact: true }).waitFor(),
        historyRequest,
      ]);
      expect(await roomTop() === beforeShake, "MQTT 이력 조회 중 펫 화면 위치가 변경됨");
      expect(await page.locator("#session-status").textContent() === "", "자동 갱신 문구가 화면을 밀어냄");
    } finally {
      releaseHistory();
      await page.unrouteAll({ behavior: "wait" });
    }
    await playing.waitFor();
    const playStatus = page.locator("#pet-play-status");
    await playStatus.getByText("놀고 있어요", { exact: true }).waitFor();
    expect(await roomTop() === beforeShake, "놀이 안내가 펫 화면 위치를 변경함");
    const playbackObservedAt = Date.now();
    expect(await playing.evaluate((image) => {
      const transform = new DOMMatrix(getComputedStyle(image).transform);
      return transform.m42 === -6 * image.parentElement.clientHeight;
    }), "웹이 놀기 스프라이트 행을 표시하지 않음");
    await playing.waitFor({ state: "detached", timeout: 2400 });
    expect(Date.now() - playbackObservedAt >= 800, "웹 놀이가 TFT 표시 시간보다 일찍 종료됨");
    expect(await playStatus.textContent() === "", "놀이가 끝난 뒤 상태 안내가 남음");
    expect(await spriteRow() === 2, "놀이 후 배고픔 기본 프레임으로 복귀하지 않음");
    expect(await simulator.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      "모바일에서 가로 스크롤이 생김");

    const webPicker = page.getByLabel("캐릭터 선택");
    const webSelect = page.getByRole("button", { name: "캐릭터 변경" });
    expect(await webPicker.locator("option").count() === 3, "기본 캐릭터가 세 마리가 아님");
    await webPicker.selectOption({ label: "한성냥이" });
    await webSelect.click();
    await page.locator("#pet-name").getByText("한성냥이", { exact: true }).waitFor();
    await page.locator("#walks-status").getByText("산책 기록이 없습니다.").waitFor();
    await simulator.bringToFront();
    await simulator.locator("#tft-character").getByText("한성냥이", { exact: true }).waitFor();
    const arduinoMenu = simulator.getByLabel("메뉴", { exact: true });
    const enterMenu = simulator.getByRole("button", { name: "메뉴 전송" });
    await simulator.locator("#tft-character-entry").waitFor();
    await arduinoMenu.selectOption("character");
    expect(await simulator.locator("#tft-character-menu").isHidden(), "항목 선택만으로 캐릭터 목록이 열림");
    await enterMenu.click();
    await simulator.locator("#tft-character-menu").waitFor();
    await arduinoMenu.selectOption("cancel-character");
    await enterMenu.click();
    await simulator.locator("#tft-character-menu").waitFor({ state: "hidden" });
    expect(await page.locator("#pet-name").textContent() === "한성냥이", "돌아가기가 캐릭터를 변경함");
    await enterMenu.click();
    await simulator.locator("#tft-character-menu").waitFor();
    await arduinoMenu.selectOption({ label: "상찌" });
    await simulator.locator("#tft-character-list [aria-current]").getByText("상찌").waitFor();
    expect(await page.locator("#pet-name").textContent() === "한성냥이", "확정 전 캐릭터 변경");
    await enterMenu.click();
    await page.locator("#pet-name").getByText("상찌", { exact: true }).waitFor();
    await simulator.locator("#tft-character").getByText("상찌", { exact: true }).waitFor();
    await arduinoMenu.selectOption({ label: "산책 시작" });
    expect(await simulator.locator("#menu-walk-minutes").isHidden(), "산책 시작 메뉴에 분 입력 표시");
    await enterMenu.click();
    await simulator.locator("#tft-mode").getByText("걷기", { exact: true }).waitFor();
    await page.locator("#character-image[data-walking]").waitFor();
    await webPicker.selectOption({ label: "상상부기" });
    await webSelect.click();
    await page.getByText("산책을 끝내고 정산한 뒤 캐릭터를 바꿀 수 있습니다.").waitFor();
    await arduinoMenu.selectOption({ label: "산책 종료" });
    await simulator.locator("#menu-walk-minutes").fill("10");
    await enterMenu.click();
    await page.locator("#character-image[data-walking]").waitFor({ state: "detached" });
    await page.locator("#energy-value").getByText("60 / 100").waitFor();
    await webSelect.click();
    await page.locator("#pet-name").getByText("상상부기", { exact: true }).waitFor();
    await page.locator("#energy-value").getByText("32 / 100").waitFor();
    await page.locator("#walks").getByText("7분 · 체력 +7", { exact: false }).waitFor();

    const fallback = await page.context().newPage();
    try {
      await fallback.routeWebSocket("**/mqtt", (route) => route.close());
      await fallback.goto(webUrl);
      await fallback.locator("#events").getByText("완료 · 밥 주기 · 먹기", { exact: false }).first()
        .waitFor({ state: "attached" });
      expect(await fallback.locator("#character-image[data-action]").count() === 0, "이전 행동 이력을 재생함");
      await actionChoice.selectOption("1");
      await actionButton.click();
      await actionChoice.selectOption("7");
      await actionButton.click();
      await fallback.locator('#character-image[data-action="1"]').waitFor({ timeout: 8000 });
      await fallback.locator('#character-image[data-action="7"]').waitFor({ timeout: 4000 });
      await fallback.locator("#character-image[data-action]").waitFor({ state: "detached" });
    } finally {
      await fallback.close();
    }

    const closed = socket.waitForEvent("close");
    await page.getByRole("button", { name: "로그아웃", exact: true }).click();
    await closed;
    const rejected = await page.request.get(new URL("api/history", webUrl).href);
    expect(rejected.status() === 401, "로그아웃 이후 게임 API가 세션을 허용함");
    expect(errors.length === 0, "브라우저 JavaScript 오류");
    return "웹·TFT 수면 및 행복도 정산, 산책, ACTION, 펫 전환과 이력 분리 통과";
  } finally {
    await simulator.close();
  }
}
