async (page) => {
  const view = await page.context().newPage();
  const system = { online: true, arduino_connected: true, walking: false };
  const posted = [];
  const send = async (change) => {
    Object.assign(system, change);
    await view.evaluate((data) => {
      const payloadString = JSON.stringify(data);
      window.testClient.onMessageArrived({
        destinationName: "boodi/system/status", payloadString, payloadBytes: new TextEncoder().encode(payloadString),
      });
    }, system);
  };
  const check = (ok, reason) => { if (!ok) throw new Error(reason); };
  try {
    await view.route("**/paho-mqtt-min.js", route => route.fulfill({
      contentType: "application/javascript",
      body: "window.Paho={Client:class{connect(){window.testClient=this}disconnect(){}}};",
    }));
    await view.route("**/api/**", route => {
      const path = new URL(route.request().url()).pathname;
      const reply = (json, status = 200) => route.fulfill({ status, json });
      if (path === "/api/session") return reply({
        authenticated: true, csrf_token: "fixture", mqtt: { url: "ws://127.0.0.1:19001/mqtt", anonymous: true },
      });
      if (path === "/api/state") return reply({
        system, env: null, vision: null,
        pet: { pet_id: 2, name: "한성냥이", character_code: "nyangi", satiety: 45, happiness: 50, energy: 53, sleeping: 0 },
      });
      if (path === "/api/history") return reply({ pet_id: 2, events: [], walks: [] });
      if (path === "/api/chat") {
        if (route.request().headers()["x-csrf-token"] !== "fixture") return reply({}, 403);
        const { request_id, text } = route.request().postDataJSON();
        posted.push(text);
        return reply({ request_id }, 202);
      }
      if (path.startsWith("/api/chat/")) return reply({
        request_id: path.split("/").pop(), event_id: "walk-end", execution_status: "success", text: "산책을 마쳤어요.",
      });
      return reply({}, 404);
    });
    await view.goto("http://127.0.0.1:5000/");
    await view.waitForFunction(() => window.testClient && document.querySelector("#pet-name").textContent === "한성냥이");
    const end = view.locator("#walk-end");
    check(!await end.isVisible(), "평소에 산책 종료 버튼이 보임");
    await send({ walking: true });
    await end.waitFor();
    check(await end.isDisabled(), "첫 진행 알림 전에 종료 활성화");
    for (const [walk_zone, label] of Object.entries({
      no_data: "GPS 미수신", no_fix: "좌표 미확정", campus: "교내", outside: "교외",
    })) {
      await send({ walk_zone, walk_seconds: 245 });
      check(await view.locator("#walk-zone").innerText() === label, "위치 표시 오류");
      check(await view.locator("#walk-time").innerText() === "04:05", "누적 시간 오류");
    }
    for (const width of [1280, 360]) {
      await view.setViewportSize({ width, height: 850 });
      check(await view.evaluate(() => document.body.scrollWidth <= window.innerWidth), "화면 가로 넘침");
    }
    await view.locator("#message").fill("작성 중인 글");
    await end.click();
    await send({ walk_seconds: 246 });
    check(await end.isDisabled(), "처리 중 중복 요청 가능");
    await send({ walking: false });
    await view.getByText("산책을 마쳤어요.", { exact: true }).waitFor();
    check(await view.locator("#message").inputValue() === "작성 중인 글", "채팅 초안 유실");
    check(!await end.isVisible(), "종료 후에도 버튼이 보임");
    system.walking = true;
    await view.reload();
    await end.waitFor();
    check(await view.locator("#walk-time").innerText() === "04:06", "HTTP 복원 오류");
    await view.locator("#message").fill("산책종료");
    await view.locator("#chat button").click();
    await view.getByText("산책을 마쳤어요.", { exact: true }).waitFor();
    check(posted.join(",") === "산책 종료,산책종료", "종료 요청 오류");
    await send({ arduino_connected: false });
    check(!await end.isVisible(), "연결 해제 후에도 버튼이 보임");
    return "산책 현황과 종료 요청 확인";
  } finally {
    await view.close();
  }
};
