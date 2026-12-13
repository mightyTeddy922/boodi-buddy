async (page) => {
  const origin = "http://127.0.0.1:15002";
  const username = "first-run-test";
  const password = `Fixture-${Date.now()}-only`;
  const setupForm = page.locator("#setup");
  const loginForm = page.locator("#login");
  await page.goto(origin);
  await page.getByRole("heading", { name: "최초 계정 설정" }).waitFor();
  const apiChecks = await page.evaluate(async () => {
    const session = await fetch("/api/session");
    const body = await session.json();
    const state = await fetch("/api/state");
    const blocked = await fetch("/api/setup", { method: "POST" });
    return { setup: body.setup_required, state: state.status, blocked: blocked.status };
  });
  if (!apiChecks.setup || apiChecks.state !== 401 || apiChecks.blocked !== 403) {
    throw new Error("최초 설정 보호 조건이 일치하지 않습니다.");
  }
  await page.getByLabel("아이디", { exact: true }).fill(username);
  await setupForm.getByLabel("비밀번호", { exact: true }).fill(password);
  await page.getByLabel("비밀번호 재입력", { exact: true }).fill("Wrong-confirmation");
  await page.getByRole("button", { name: "계정 설정" }).click();
  await page.getByText("비밀번호 재입력 값이 일치하지 않습니다.").waitFor();
  await page.getByLabel("비밀번호 재입력", { exact: true }).fill(password);
  await page.getByRole("button", { name: "계정 설정" }).click();
  await page.getByText("계정을 설정했습니다. 로그인해 주세요.").waitFor();
  await page.getByLabel("사용자명", { exact: true }).fill(username);
  await loginForm.getByLabel("비밀번호", { exact: true }).fill(password);
  await page.getByRole("button", { name: "로그인", exact: true }).click();
  await page.getByRole("img", { name: "상상부기" }).waitFor();
  await page.locator("#walk-history summary").click();
  await page.getByText("45분", { exact: false }).waitFor();
  const drawn = await page.locator("#character-image").evaluate(async (image) => {
    await image.decode();
    return image.naturalWidth === 192 && image.naturalHeight === 384;
  });
  if (!drawn) throw new Error("상상부기 원본을 표시하지 못했습니다.");
  const results = await page.evaluate(async ({ username, password }) => {
    const { csrf_token: csrf } = await (await fetch("/api/session")).json();
    const headers = { "Content-Type": "application/json", "X-CSRF-Token": csrf };
    const repeat = await fetch("/api/setup", {
      method: "POST",
      headers,
      body: JSON.stringify({ username, password, password_confirmation: password }),
    });
    const invalidHistory = await fetch("/api/history?limit=101");
    const post = await fetch("/api/chat", {
      method: "POST",
      headers,
      body: JSON.stringify({ request_id: "fixture-unavailable", text: "상태를 알려줘" }),
    });
    const result = await fetch("/api/chat/fixture-unavailable");
    return [repeat.status, invalidHistory.status, post.status, result.status];
  }, { username, password });
  if (String(results) !== "409,400,503,404") throw new Error("API 거절 응답이 일치하지 않습니다.");
  await page.getByRole("button", { name: "로그아웃" }).click();
  await page.locator("#login button:enabled").waitFor();
  if (await page.locator("#session-status").textContent()) {
    throw new Error("정상 로그아웃에 안내 문구가 표시됩니다.");
  }
  if (await page.getByRole("heading", { name: "최초 계정 설정" }).isVisible()) {
    throw new Error("설정이 끝난 뒤 초기 폼을 표시합니다.");
  }
  return "최초 설정·재입력 검증·로그인·SQLite 이력·원본 PNG·중복 거절·로그아웃 통과";
}
