async (page) => {
  const url = "http://127.0.0.1:15014/";
  const login = page.locator("#login");
  const oldPassword = "8910";
  const newPassword = "fixture-updated-password";
  const signIn = async (password) => {
    await login.getByLabel("사용자명").fill("password-fixture");
    await login.getByLabel("비밀번호", { exact: true }).fill(password);
    await login.getByRole("button", { name: "로그인" }).click();
  };

  await page.goto(url);
  await signIn(oldPassword);
  const change = page.getByRole("button", { name: "비밀번호 변경", exact: true });
  await change.click();
  const form = page.locator("#password-form");
  const current = form.getByLabel("현재 비밀번호", { exact: true });
  const confirmation = form.getByLabel("새 비밀번호 재입력", { exact: true });
  const submit = form.getByRole("button", { name: "변경하고 다시 로그인" });
  await current.fill("wrong");
  await form.getByLabel("새 비밀번호", { exact: true }).fill(newPassword);
  await confirmation.fill("different-value");
  await submit.click();
  await form.getByText("새 비밀번호 재입력 값이 일치하지 않습니다.").waitFor();
  await confirmation.fill(newPassword);
  await submit.click();
  await form.getByText("현재 비밀번호가 올바르지 않습니다.").waitFor();

  await current.fill(oldPassword);
  await submit.click();
  await page.getByText("비밀번호를 변경했습니다. 다시 로그인해 주세요.").waitFor();
  await signIn(oldPassword);
  await page.getByText("사용자명 또는 비밀번호를 확인해 주세요.").waitFor();
  await signIn(newPassword);
  await change.waitFor();
  await page.getByRole("button", { name: "로그아웃" }).click();
  await login.getByRole("button", { name: "로그인" }).waitFor();
  return "짧은 초기 비밀번호 로그인, 재입력과 현재 비밀번호 거절, 변경 후 기존 비밀번호 거절 및 새 비밀번호 로그인 통과";
}
