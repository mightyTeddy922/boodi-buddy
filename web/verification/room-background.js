async (page) => {
  const view = await page.context().newPage();
  const expect = (condition, message) => {
    if (!condition) throw new Error(message);
  };
  const seed = {
    "/api/session": { authenticated: true, csrf_token: "room-fixture" },
    "/api/state": {
      pet: { pet_id: 1, name: "상상부기", character_code: "sangsang_bugi", satiety: 30,
        happiness: 50, energy: 50, sleeping: 0 },
      env: { temp: 23, humidity: 58 }, vision: null,
      system: { online: true, arduino_connected: true },
    },
    "/api/history": { pet_id: 1, walks: [], events: [] },
  };
  try {
    await view.route("**/api/**", (route) => {
      const payload = seed[new URL(route.request().url()).pathname];
      return route.fulfill({ status: payload ? 200 : 404, json: payload ?? {} });
    });
    await view.clock.install({ time: new Date("2026-12-13T05:59:15+09:00") });
    await view.setViewportSize({ width: 390, height: 844 });
    await view.goto("http://127.0.0.1:5000/");
    await view.getByRole("img", { name: "상상부기" }).waitFor();
    await view.clock.pauseAt(new Date("2026-12-13T05:59:50+09:00"));
    const appearances = [];
    const check = async (period, label, collect = false) => {
      const result = await view.evaluate(async () => {
        const room = document.getElementById("pet-room");
        const momo = room.querySelector(".room-momo");
        await momo.decode();
        return {
          period: room.dataset.period,
          environmentPeriod: document.getElementById("environment-period").textContent,
          temperature: document.getElementById("temperature").textContent,
          colors: [getComputedStyle(room).backgroundImage, getComputedStyle(document.body).backgroundColor,
            getComputedStyle(document.querySelector(".panel--environment")).backgroundColor],
          adjacent: momo.getBoundingClientRect().right <
            document.getElementById("character-frame").getBoundingClientRect().left,
        };
      });
      expect(result.period === period && result.environmentPeriod === label, "환경과 펫 방 시간대 불일치");
      expect(result.temperature === "23 °C", "시간대 변경으로 온도 값이 변함");
      expect(result.adjacent, "모모가 펫 캐릭터를 가림");
      if (collect) appearances.push(result.colors);
    };
    await check("night", "밤", true);
    await view.clock.runFor(10_100);
    await check("morning", "아침", true);
    for (const [time, period, label] of [
      ["09:59:59", "morning", "아침"], ["10:00:00", "day", "낮"],
      ["17:00:00", "evening", "저녁"], ["20:00:00", "night", "밤"],
      ["23:59:59", "night", "밤"],
    ]) {
      await view.clock.setSystemTime(new Date("2026-12-13T" + time + "+09:00"));
      await view.evaluate(() => window.dispatchEvent(new Event("pageshow")));
      await check(period, label, period === "day" || period === "evening");
    }
    await view.clock.setSystemTime(new Date("2026-12-14T00:00:00+09:00"));
    await view.evaluate(() => window.dispatchEvent(new Event("pageshow")));
    await view.setViewportSize({ width: 1280, height: 900 });
    await check("night", "밤");
    for (let index = 0; index < 3; index += 1) {
      expect(new Set(appearances.map((colors) => colors[index])).size === 4, "네 시간대의 색이 구분되지 않음");
    }
    return "한국 시간 경계와 새로고침 없는 전환, 환경 카드 색·라벨, 모바일·데스크톱의 모모 검증 통과";
  } finally {
    await view.close();
  }
}
