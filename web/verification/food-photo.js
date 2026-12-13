async (page) => {
  const view = await page.context().newPage();
  const system = { online: true, arduino_connected: true };
  const state = {
    pet: { pet_id: 1, name: "상상부기", character_code: "boogi", satiety: 70, happiness: 50, energy: 50, sleeping: 0 },
    system, env: { temp: 24.5, humidity: 40 }, vision: null,
  };
  const seed = {
    "/api/session": { authenticated: true, csrf_token: "photo-test" },
    "/api/state": state,
    "/api/history": { pet_id: 1, events: [], walks: [] },
  };
  const refresh = async () => {
    const done = view.waitForResponse("**/api/history");
    await view.locator("#refresh").click();
    await done;
    await view.locator("#refresh:enabled").waitFor();
  };
  let gets = 0;
  const posts = [];
  const image = await view.evaluate(() => {
    const canvas = document.createElement("canvas");
    return canvas.toDataURL("image/jpeg").split(",")[1];
  });
  try {
    await view.route("**/api/**", route => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/chat") {
        posts.push(route.request().postDataJSON());
        return route.fulfill({ status: 503, json: {} });
      }
      const ids = [system.food_photo_id, system.failed_food_photo?.id].filter(Boolean);
      if (ids.some(id => path === "/api/food-photo/" + id) && route.request().method() === "GET") {
        gets++;
        return route.fulfill({ contentType: "image/jpeg", body: Buffer.from(image, "base64") });
      }
      return route.fulfill(seed[path] ? { json: seed[path] } : { status: 404 });
    });
    await view.goto("http://127.0.0.1:5000/");
    await view.locator("#dashboard").waitFor();
    const thumb = view.locator("#food-photo");
    if (await thumb.isVisible()) throw Error("사진이 없을 때 노출");
    system.food_photo_id = "b".repeat(32);
    state.vision = { food: "banana", conf: .875, latency_ms: 15 };
    await refresh();
    await thumb.click();
    await view.locator("#food-viewer[open]").waitFor();
    if (await view.locator("#food-full").evaluate(img => img.clientWidth > img.naturalWidth)) {
      throw Error("작은 사진을 원본보다 확대함");
    }
    if (!(await view.locator("#photo-title").textContent()).includes("바나나")) throw Error("음식 불일치");
    await view.keyboard.press("Escape");
    await view.setViewportSize({ width: 360, height: 800 });
    await refresh();
    if (gets !== 1 || await view.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
      throw Error("사진 중복 요청 또는 가로 넘침");
    }
    await thumb.click();
    await view.locator("#food-viewer button").click();
    state.vision = null;
    delete system.food_photo_id;
    await refresh();
    await thumb.waitFor({ state: "hidden" });
    if (await view.locator("#food-full").getAttribute("src")) throw Error("이전 사진 잔존");
    const failed = view.locator("#failed-photo");
    system.failed_food_photo = { id: "d".repeat(32), reason: "unconfirmed", captured_at: 1700000000 };
    await refresh();
    await failed.waitFor();
    if (gets !== 1 || !(await failed.textContent()).includes("미확정")) throw Error("미확정 사진 자동 요청 또는 사유 불일치");
    await failed.click();
    await view.locator("#failed-full").waitFor();
    if (gets !== 2) throw Error("실패 사진 조회 누락");
    await view.keyboard.press("Escape");
    await view.waitForFunction(() => !document.querySelector("#failed-full").hasAttribute("src"));
    system.food_photo_id = "a".repeat(32);
    state.vision = { food: "apple", conf: .6, latency_ms: 15 };
    await refresh();
    await thumb.waitFor();
    if (!await failed.isVisible() || gets !== 3 || await view.evaluate(() => document.documentElement.scrollWidth > innerWidth)) {
      throw Error("성공 후 실패 사진 유실 또는 모바일 배치 오류");
    }
    await failed.click();
    await view.locator("#failed-full").waitFor();
    delete system.failed_food_photo;
    await view.evaluate(() => document.querySelector("#refresh").click());
    await failed.waitFor({ state: "hidden" });
    if (await view.locator("#failed-viewer").isVisible() || !await thumb.isVisible()) throw Error("실패 사진 만료 처리 오류");
    await view.locator("#message").fill("밥주기");
    if (await view.locator("#capture-food").count() || await view.locator("#chat button").count() !== 1) {
      throw Error("밥 주기 전용 버튼 잔존");
    }
    await view.locator("#chat button").click();
    await view.locator("#chat button:enabled").waitFor();
    if (posts.length !== 1 || "capture_food" in posts[0] || posts[0].text !== "밥주기") {
      throw Error("밥 주기 채팅 전송 오류");
    }
    return "밥 주기 채팅·사진 표시 크기·모바일·중복 방지·실패 사진 수동 조회·만료 통과";
  } finally {
    await view.close();
  }
}
