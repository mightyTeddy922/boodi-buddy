async (page) => {
  const url = "http://127.0.0.1:5000/";
  const pattern = "**/api/**";
  const uptimeMessage = "<b>가상 응답</b>";
  let authenticated = false;
  let requestId;
  let results = 0;
  let protectedReads = 0;
  let csrfRejected = false;
  let expireDuringRefresh = false;
  let system = { online: true, arduino_connected: false };
  const failures = [];

  function assert(condition, message) {
    if (!condition) throw new Error(message);
  }

  const onError = (error) => failures.push(error.name);
  page.on("pageerror", onError);
  const handler = async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const reply = (status, json) => route.fulfill({
      status, json, headers: { "cache-control": "no-store" },
    });
    const unauthorized = () => reply(401, { error: { code: "unauthenticated" } });
    if (path === "/api/session") {
      return reply(200, {
        authenticated, csrf_token: authenticated ? "fixture-after" : "fixture-before",
      });
    }
    if (path === "/api/login") {
      assert(request.headers()["x-csrf-token"] === "fixture-before", "로그인 CSRF 헤더 누락");
      const { username, password } = request.postDataJSON();
      if (username !== "fixture" || password !== "fixture-value") return unauthorized();
      authenticated = true;
      return reply(200, { authenticated: true });
    }
    if (path === "/api/logout") {
      assert(request.headers()["x-csrf-token"] === "fixture-after", "로그아웃 CSRF 헤더 누락");
      authenticated = false;
      return route.fulfill({ status: 204 });
    }
    protectedReads += 1;
    if (!authenticated) return unauthorized();
    if (path === "/api/state") {
      if (expireDuringRefresh) {
        authenticated = false;
        return unauthorized();
      }
      return reply(200, {
        pet: { pet_id: 1, name: "상상부기", satiety: 30, happiness: 50, energy: 50, sleeping: 0 },
        env: { temp: 24, humidity: 0 },
        vision: null,
        system,
      });
    }
    if (path === "/api/history") {
      const walk = {
        session_id: "0000000000000001", campus_minutes: 45, hp_gain: 40,
        place_ids: [], place_names: [], settled_at: "2026-12-12 11:56:28",
      };
      const event = {
        event_id: "fixture-event", text: uptimeMessage, execution_status: "success",
        created_at: "2026-12-12 11:57:00",
      };
      return reply(200, { events: [event, event], walks: [walk, walk] });
    }
    if (path === "/api/chat") {
      assert(request.headers()["x-csrf-token"] === "fixture-after", "명령 CSRF 헤더 누락");
      if (!csrfRejected) {
        csrfRejected = true;
        return reply(403, { error: { code: "csrf_invalid" } });
      }
      const payload = request.postDataJSON();
      assert(/^[a-f0-9]{32}$/.test(payload.request_id), "요청 ID 형식 오류");
      assert(payload.text === "상태를 알려줘", "요청 본문 오류");
      requestId = payload.request_id;
      return reply(202, { request_id: requestId });
    }
    if (path.startsWith("/api/chat/")) {
      assert(path === `/api/chat/${requestId}`, "결과 조회에서 요청 ID 변경");
      results += 1;
      if (results === 1) return reply(202, { request_id: requestId, execution_status: "processing" });
      return reply(200, {
        request_id: requestId, event_id: "result-1", text: uptimeMessage, execution_status: "unknown",
      });
    }
    return reply(404, { error: { code: "not_found" } });
  };

  async function login(password) {
    await page.getByLabel("사용자명").fill("fixture");
    await page.locator("#login").getByLabel("비밀번호", { exact: true }).fill(password);
    await page.getByRole("button", { name: "로그인", exact: true }).click();
  }

  await page.route(pattern, handler);
  try {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(url);
    await page.getByLabel("사용자명").waitFor();
    assert(protectedReads === 0, "인증 전에 보호 API를 호출함");
    await login("incorrect");
    await page.getByText("사용자명 또는 비밀번호를 확인해 주세요.").waitFor();
    await login("fixture-value");
    await page.getByText("상상부기", { exact: true }).waitFor();
    await page.getByText("0%", { exact: true }).waitFor();
    const walksSummary = page.locator("#walk-history summary");
    const eventsSummary = page.locator("#event-history summary");
    assert(await page.locator("#walk-history[open], #event-history[open]").count() === 0, "이력이 기본으로 펼쳐짐");
    await walksSummary.click();
    assert(await page.locator("#event-history[open]").count() === 0, "산책을 열자 행동 이력도 열림");
    await eventsSummary.click();
    await page.locator("#walks li").first().waitFor();
    assert(await page.locator("#walks li").count() === 1, "산책 중복 표시");
    assert(await page.locator("#events li").count() === 1, "행동 중복 표시");
    assert(await page.locator("#events li b").count() === 0, "서버 응답이 태그로 해석됨");
    const mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
    assert(!mobileOverflow, "모바일 가로 스크롤");
    await page.setViewportSize({ width: 1280, height: 900 });
    const columns = await page.locator("#dashboard").evaluate((node) =>
      getComputedStyle(node).gridTemplateColumns.split(" ").length);
    assert(columns === 2, "데스크톱 두 열 배치 오류");
    assert(await page.getByRole("navigation", { name: "대시보드 이동" }).count() === 0,
      "펫 상태 아래 이동 버튼이 표시됨");
    await page.getByRole("region", { name: "산책 기록" }).getByText("45분", { exact: false }).waitFor();
    await walksSummary.click();
    assert(await page.locator("#walks").isHidden(), "산책 기록이 접히지 않음");
    const interaction = page.getByRole("region", { name: "펫과 상호작용" });
    await interaction.getByText("펫의 움직임을 아직 확인할 수 없어요.").waitFor();
    assert(!/Jetson|Arduino|MQTT/.test(await page.locator("#dashboard").innerText()),
      "대시보드에 기기명이 노출됨");
    system = { online: true, arduino_connected: true };
    await page.getByRole("button", { name: "새로고침" }).click();
    await interaction.getByText("펫이 함께 놀 준비를 마쳤어요.").waitFor();
    system = { online: false, arduino_connected: false };
    await page.getByRole("button", { name: "새로고침" }).click();
    await interaction.getByText("지금은 함께 놀기 어려워요.", { exact: false }).waitFor();
    assert(await interaction.getByRole("link", { name: "말 걸기" }).count() === 0,
      "상호작용 안내에 말 걸기 버튼이 표시됨");

    await page.getByLabel("메시지").fill("상태를 알려줘");
    const send = page.getByRole("button", { name: "전송" });
    await send.click();
    await page.getByText("보안 확인이 만료되었습니다.", { exact: false }).waitFor();
    await send.click();
    await page.getByText("요청을 접수했습니다. 처리 중입니다.").waitFor();
    assert(await send.isDisabled(), "처리 중 중복 입력 허용");
    assert(await page.locator("#check-chat").count() === 0, "수동 결과 확인 버튼이 남아 있음");
    await page.getByText("요청을 처리 중입니다.", { exact: true }).waitFor();
    await page.getByText("실행 결과 미확인", { exact: true }).waitFor();
    assert(results === 2 && await send.isEnabled(), "자동 조회 또는 입력 복구 실패");
    assert(await page.locator("#chat-message").textContent() === uptimeMessage, "텍스트 표시 오류");
    assert((await page.locator("#chat-message b").count()) === 0, "결과가 태그로 해석됨");

    await page.getByRole("button", { name: "로그아웃" }).click();
    await page.locator("#login button:enabled").waitFor();
    assert((await page.locator("#session-status").textContent()) === "",
      "정상 로그아웃에 안내 문구가 표시됨");
    assert(await page.locator("#events li").count() === 0, "로그아웃 이후 이력 잔존");
    assert(!(await page.locator("#pet-speech").textContent()).trim(), "로그아웃 이후 대사 잔존");
    await login("fixture-value");
    await page.getByText("상상부기", { exact: true }).waitFor();
    await page.locator("#refresh:enabled").waitFor();
    expireDuringRefresh = true;
    await page.getByRole("button", { name: "새로고침" }).click();
    await page.getByText("세션이 만료되었습니다. 다시 로그인해 주세요.").waitFor();
    assert(await page.locator("#dashboard").isHidden(), "401 이후 대시보드 노출");
    assert(await page.locator("#walks li").count() === 0, "401 이후 이력 잔존");
    assert(failures.length === 0, "브라우저 JavaScript 예외 발생");
    return "로그인·이동 버튼 제거·펫 상호작용·산책 기록·대화 입력·CSRF·반응형·로그아웃·401 통과";
  } finally {
    page.off("pageerror", onError);
    await page.unroute(pattern, handler);
  }
}
