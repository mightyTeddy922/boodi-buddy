async (page) => {
  const view = await page.context().newPage();
  const expect = (condition, message) => {
    if (!condition) throw new Error(message);
  };
  const pet = {
    pet_id: 1, name: "상상부기", character_code: "boogi",
    satiety: 30, happiness: 50, energy: 50, sleeping: 0,
  };
  const system = { online: true, arduino_connected: true, walking: false };
  const event = (id, row, status = "success", text = "오늘도 신나부기!") => ({
    event_id: id, animation_id: row, execution_status: status, text,
    created_at: "2026-12-13 12:00:00",
  });
  const events = [event("past", 3)];
  const seed = {
    "/api/session": { authenticated: true, csrf_token: "llm-display-test" },
    "/api/state": { pet, system, env: null, vision: null },
    "/api/history": { pet_id: 1, events, walks: [] },
  };
  const sprite = view.locator("#character-image");
  const refresh = async () => {
    const done = view.waitForResponse("**/api/history");
    await view.locator("#refresh").click();
    await done;
    await view.locator("#refresh:enabled").waitFor();
  };
  try {
    await view.route("**/api/**", (route) => {
      const data = seed[new URL(route.request().url()).pathname];
      return route.fulfill({ status: data ? 200 : 404, json: data ?? {} });
    });
    await view.goto("http://127.0.0.1:5000/");
    await sprite.waitFor();
    expect(await sprite.getAttribute("data-base-state") === "idle", "포만감 30");
    expect(await sprite.getAttribute("data-action") === null, "로그인 시 과거 동작 재생");
    pet.satiety = 29;
    events.unshift(event("lost", 3, "unknown"), event("fail", 5, "failed"),
      event("bad", 9), event("chat", undefined, "success", "밥 주기 · 먹기"));
    await refresh();
    expect(await sprite.getAttribute("data-base-state") === "hungry", "포만감 29");
    expect(await sprite.getAttribute("data-action") === null, "잘못된 동작이나 대사로 재생");
    events.unshift({ ...event("play", 6), request_id: "web-request" });
    await refresh();
    await view.locator('#character-image[data-action="6"]').waitFor();
    await refresh();
    await view.locator("#character-image:not([data-action])").waitFor({ timeout: 2000 });
    expect(await sprite.getAttribute("data-base-state") === "hungry", "놀기 후 복귀");
    events.find((item) => item.event_id === "lost").execution_status = "success";
    await refresh();
    await view.locator('#character-image[data-action="3"]').waitFor();
    await view.locator("#character-image:not([data-action])").waitFor();
    system.walking = true;
    events.unshift(event("env", 5, "success", "너무 덥다부기!"));
    await refresh();
    await view.locator('#character-image[data-walking][data-action="5"]').waitFor();
    expect(await sprite.evaluate((image) =>
      new DOMMatrix(getComputedStyle(image).transform).m42 === -5 * image.parentElement.clientHeight),
      "산책 중 동작 우선순위");
    await view.locator("#character-image[data-walking]:not([data-action])").waitFor();
    pet.sleeping = 1;
    await refresh();
    await view.locator('#character-image[data-base-state="sleeping"]:not([data-walking])').waitFor();
    pet.sleeping = 0;
    system.walking = false;
    system.action = { event_id: "live", cmd_id: 34, animation_id: 3, pet_id: 2,
      elapsed_ms: 110, duration_ms: 640 };
    await refresh();
    expect(await sprite.getAttribute("data-action") === null, "다른 펫의 동작 실행");
    system.action.pet_id = 1;
    await refresh();
    await view.locator('#character-image[data-action="3"]').waitFor();
    expect(await view.locator("#satiety").evaluate(el => el.value) === 29, "시작 신호로 포만감 증가");
    await view.locator("#character-image:not([data-action])").waitFor({ timeout: 1100 });
    await refresh();
    expect(await sprite.getAttribute("data-action") === null, "동일 시작 신호 재생");
    delete system.action;
    events.unshift(event("live", 3));
    pet.satiety = 49;
    await refresh();
    expect(await sprite.getAttribute("data-action") === null, "이미 표시한 동작을 ACK 이후 다시 재생");
    expect(await view.locator("#satiety").evaluate(el => el.value) === 49, "포만감 갱신 누락");
    system.action = { event_id: "two", cmd_id: 35, animation_id: 0, pet_id: 1,
      elapsed_ms: 0, duration_ms: 640 };
    await refresh();
    expect(await sprite.getAttribute("data-action") === "0", "깨우기 시작 누락");
    system.action.cmd_id++;
    system.action.animation_id = 3;
    await refresh();
    expect(await sprite.getAttribute("data-action") === "3", "같은 이벤트의 두 번째 명령 누락");
    return "포만감·수면·산책, 명령·환경 반응, 중복·실패·유실 및 대사 독립성 통과";
  } finally {
    await view.close();
  }
}
