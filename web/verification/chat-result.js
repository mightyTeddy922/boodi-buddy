async (page) => {
  const view = await page.context().newPage();
  let result;
  let queries = 0;
  let release;
  const delayed = new Promise((resolve) => { release = resolve; });
  try {
    await view.route("**/paho-mqtt-min.js", (route) => route.fulfill({
      contentType: "application/javascript",
      body: `window.Paho = { Client: class {
        connect() { window.testClient = this; }
        disconnect() {}
      }};`,
    }));
    await view.route("**/api/**", async (route) => {
      const path = new URL(route.request().url()).pathname;
      const reply = (json, status = 200) => route.fulfill({ status, json });
      if (path === "/api/session") return reply({
        authenticated: true, csrf_token: "fixture",
        mqtt: { url: "ws://127.0.0.1:19001/mqtt", anonymous: true },
      });
      if (path === "/api/state") return reply({
        pet: { pet_id: 1, name: "상상부기", character_code: "boogi", satiety: 30, happiness: 50, energy: 50, sleeping: 0 },
        system: { online: true, arduino_connected: true }, env: null, vision: null,
      });
      if (path === "/api/history") return reply({ pet_id: 1, events: [], walks: [] });
      if (path === "/api/chat") {
        const { request_id } = route.request().postDataJSON();
        result = { request_id, event_id: "evt-fast", text: "기분 좋아! (기쁨 반응 표시)", execution_status: "success" };
        await delayed;
        return reply({ request_id }, 202);
      }
      if (result && path === "/api/chat/" + result.request_id) {
        queries += 1;
        return reply(result);
      }
      return reply({}, 404);
    });
    await view.goto("http://127.0.0.1:5000/");
    await view.getByLabel("메시지").fill("기분 어때?");
    const sent = view.waitForRequest("**/api/chat");
    const accepted = view.waitForResponse("**/api/chat");
    await view.getByRole("button", { name: "전송" }).click();
    const { request_id } = (await sent).postDataJSON();
    await view.evaluate((id) => {
      const payloadString = JSON.stringify({
        request_id: id, event_id: "evt-fast", text: "신뢰하지 않는 알림", execution_status: "success",
      });
      window.testClient.onMessageArrived({
        destinationName: "boodi/chat/out", payloadString, payloadBytes: new TextEncoder().encode(payloadString),
      });
    }, request_id);
    await view.getByText("기분 좋아!", { exact: true }).waitFor();
    release();
    await (await accepted).finished();
    await view.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    if (queries !== 1 || await view.locator("#chat-status").textContent() !== "완료" ||
        await view.locator("#check-chat").isVisible() || await view.locator("#chat button").isDisabled()) {
      throw new Error("접수 응답이 먼저 도착한 최종 결과를 덮어썼습니다.");
    }
    return "가상 MQTT 결과와 HTTP 조회가 202 응답보다 먼저 끝나는 경우 통과";
  } finally {
    release();
    await view.close();
  }
}
