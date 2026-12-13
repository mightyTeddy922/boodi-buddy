async (page) => {
  const url = "http://127.0.0.1:15011/";
  const expect = (value, message) => {
    if (!value) throw new Error(message);
  };
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.name));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(url);
  await page.getByRole("heading", { name: "부디버디 Simulator" }).waitFor();
  expect(!(await page.locator("#advanced-controls").evaluate((details) => details.open)), "상세 테스트 기본 접힘");
  await page.getByText("상세 테스트", { exact: true }).click();
  const dashboard = page.locator("#tft").getByRole("region", { name: "웹 대시보드" });
  const menu = page.getByLabel("메뉴", { exact: true });
  const confirmMenu = page.getByRole("button", { name: "메뉴 전송" });
  await menu.selectOption("dashboard");
  await confirmMenu.click();
  await dashboard.getByText("같은 신뢰할 수 있는 네트워크", { exact: false }).waitFor();
  expect(await dashboard.locator("#dashboard-qr").isHidden(), "확인 전에 TFT QR이 표시됨");
  await menu.selectOption("dashboard-confirm");
  await confirmMenu.click();
  await dashboard.getByRole("img", { name: "웹 대시보드 접속 QR 코드" }).waitFor();
  expect(!(await dashboard.textContent()).includes("://"), "TFT에 접속 주소 텍스트가 표시됨");
  await menu.selectOption("dashboard-back");
  await confirmMenu.click();
  await dashboard.waitFor({ state: "hidden" });
  await menu.selectOption("1");
  expect(await page.getByText("메모리 기반 BLE 패킷 검증", { exact: true }).count() === 0,
    "제목 아래 설명 문구가 표시됨");
  const popup = page.locator("#notification");
  const statusView = page.locator("#tft-status");
  const closeStatus = async () => {
    await menu.selectOption("back");
    await page.locator(".tft-menu [aria-current]").getByText("기본 화면으로", { exact: true }).waitFor();
    expect(await statusView.isVisible(), "복귀 항목 선택만으로 상태 화면이 닫힘");
    await confirmMenu.click();
    await statusView.waitFor({ state: "hidden" });
  };
  const envButton = page.locator('form[data-action="env"] button');
  await envButton.click();
  await popup.getByText("가상 Arduino가 연결되어 있지 않습니다.").waitFor();
  expect(await popup.getAttribute("data-kind") === "error", "실패가 오류 팝업으로 표시되지 않음");
  await popup.getByRole("button", { name: "닫기" }).click();
  await popup.waitFor({ state: "hidden" });
  await menu.selectOption("3");
  expect(await statusView.isHidden(), "메뉴 이동만으로 상태 화면이 열림");
  await confirmMenu.click();
  await statusView.getByText("아직 동기화된 상태가 없습니다.").waitFor();
  await closeStatus();
  await page.getByRole("button", { name: "연결", exact: true }).click();
  await page.getByText("연결됨", { exact: true }).waitFor();
  let release;
  const delayed = new Promise((resolve) => { release = resolve; });
  const holdRequest = async (route) => {
    await delayed;
    await route.continue();
  };
  await page.route("**/api/actions", holdRequest);
  try {
    await envButton.click();
    await page.locator('form[data-action="env"] button[aria-busy="true"]').waitFor();
    expect(await envButton.isDisabled(), "처리 중 버튼이 활성화됨");
    release();
    await popup.getByText("온습도 전송 요청을 처리했습니다.").waitFor();
  } finally {
    release();
    await page.unrouteAll({ behavior: "wait" });
  }
  await page.locator("#event-list").getByText("env · arduino → jetson · success").waitFor();
  expect(await popup.getAttribute("data-kind") === "success", "성공 팝업이 표시되지 않음");

  await page.getByLabel("실행 ACK 모드").selectOption("lost");
  await page.getByRole("button", { name: "ACK 모드 적용" }).click();
  await page.locator("#event-list").getByText("ack_mode · local · success").waitFor();
  await page.getByRole("button", { name: "ACTION 전송" }).click();
  await page.locator("#event-list").getByText("exec_ack_missing · arduino → jetson · pending").waitFor();
  await popup.getByText("명령을 보냈습니다. 실행 ACK를 확인하지 못했습니다.").waitFor();
  expect(await popup.getAttribute("data-kind") === "warning", "ACK 유실이 경고 팝업으로 표시되지 않음");
  await page.getByText("가상 ACTION 실행 1회", { exact: true }).waitFor();

  await page.getByLabel("실행 ACK 모드").selectOption("success");
  await page.getByRole("button", { name: "ACK 모드 적용" }).click();
  await page.getByRole("button", { name: "마지막 명령 재전송" }).click();
  await page.locator("#event-list").getByText("exec_ack · arduino → jetson · success").waitFor();
  expect(await page.getByText("가상 ACTION 실행 1회", { exact: true }).isVisible(), "중복 ACTION 실행");

  await page.getByRole("button", { name: "연결 해제" }).click();
  await page.getByText("연결 끊김", { exact: true }).waitFor();
  await page.getByRole("button", { name: "분 단위 산책 시작" }).click();
  await page.getByText("산책 기록 중", { exact: false }).waitFor();
  expect(await page.locator("#gps-walk-controls").isHidden(), "분 단위 산책에 GPS 입력 노출");
  await page.locator("#minutes").fill("10");
  await page.getByRole("button", { name: "산책 종료 및 전송" }).click();
  await page.getByText("WALK_ACK 대기", { exact: false }).waitFor();
  await page.getByRole("button", { name: "연결", exact: true }).click();
  await page.getByText("연결됨", { exact: true }).waitFor();
  await page.getByRole("button", { name: "산책 재전송" }).click();
  await page.getByText("수신 산책", { exact: false }).waitFor();
  await page.getByRole("button", { name: "WALK_ACK 전송" }).click();
  await page.getByText("기록 없음", { exact: true }).waitFor();
  await page.getByLabel("인식 음식").selectOption("banana");
  await page.getByRole("button", { name: "Vision 입력 설정" }).click();
  await page.locator("#vision-value").getByText("banana", { exact: false }).waitFor();
  await popup.getByText("Vision 입력 설정 요청을 처리했습니다.").waitFor();
  await popup.waitFor({ state: "hidden", timeout: 6000 });
  const tft = page.locator("#tft-mode");
  const sprite = page.locator("#tft-sprite");
  await page.getByText("펫 상태 설정", { exact: true }).click();
  await page.getByRole("button", { name: "STATE 전송" }).click();
  await tft.getByText("배고픔").waitFor();
  await page.waitForFunction(() => document.getElementById("tft-sprite").naturalWidth > 0);
  expect(await sprite.evaluate((image) => {
    const frame = image.parentElement;
    return frame.clientWidth === frame.clientHeight && image.clientWidth === 4 * frame.clientWidth
      && image.clientHeight === 8 * frame.clientHeight && getComputedStyle(frame).overflow === "hidden"
      && Number.parseFloat(getComputedStyle(image).top) === -2 * frame.clientHeight;
  }), "TFT가 배고픔 행의 한 프레임을 표시하도록 잘리지 않음");
  expect(await page.locator("#tft-satiety").evaluate((meter) => meter.value) === 30, "TFT 포만감 표시");
  await page.getByLabel("수면", { exact: true }).selectOption("1");
  await page.getByRole("button", { name: "STATE 전송" }).click();
  await tft.getByText("잠자기").waitFor();
  expect(await sprite.evaluate((image) =>
    Number.parseFloat(getComputedStyle(image).top) === -4 * image.parentElement.clientHeight),
  "수면 스프라이트 행 불일치");
  await page.getByLabel("수면", { exact: true }).selectOption("0");
  await page.getByRole("button", { name: "STATE 전송" }).click();
  await tft.getByText("배고픔").waitFor();
  await page.getByRole("button", { name: "ACTION 전송" }).click();
  await tft.getByText("먹기").waitFor();
  await page.locator("#tft-output").getByText("LED 초록", { exact: false }).waitFor();
  await tft.getByText("배고픔").waitFor();
  await page.getByLabel("실행 ACK 모드").selectOption("failure");
  await page.getByRole("button", { name: "ACK 모드 적용" }).click();
  await page.getByRole("button", { name: "ACTION 전송" }).click();
  await popup.getByText("명령을 보냈지만 실행 ACK가 실패했습니다.").waitFor();
  expect(await tft.textContent() === "배고픔", "실패한 명령이 TFT를 변경함");
  await page.getByLabel("실행 ACK 모드").selectOption("success");
  await page.getByRole("button", { name: "ACK 모드 적용" }).click();
  const menuValues = await page.locator(".tft-menu span:not([hidden])")
    .evaluateAll((items) => items.map((item) => item.dataset.tftMenuValue));
  expect(menuValues.join(",") === "1,2,3,4", "밥·산책·상태·재우기 메뉴 불일치");
  expect(await page.locator("#yolo-controls").isHidden(), "수동 모드에 YOLO 조작 노출");
  expect(await statusView.isHidden(), "기본 화면에 게이지 표시");
  await menu.selectOption("2");
  await page.locator(".tft-menu [aria-current]").getByText("산택", { exact: true }).waitFor();
  await confirmMenu.click();
  const menuEvents = page.locator("#event-list").getByText("menu_select · arduino → jetson · success");
  await menuEvents.first().waitFor();
  expect(await statusView.isHidden(), "산책 메뉴에서 상태가 표시됨");
  expect(await sprite.isVisible(), "TFT 캐릭터 미표시");
  await tft.getByText("걷기", { exact: true }).waitFor();
  expect(await menu.locator("option:enabled").count() === 1, "산책 중 다른 메뉴를 선택할 수 있음");
  await page.locator(".tft-menu [aria-current]").getByText("산책 종료", { exact: true }).waitFor();
  await menu.selectOption("walk-finish");
  await page.locator("#menu-walk-minutes").fill("5");
  await confirmMenu.click();
  await page.locator("#received-walk").getByText("· 5분", { exact: false }).waitFor();
  await page.getByRole("button", { name: "WALK_ACK 전송" }).click();
  await page.locator("#walk-state").getByText("기록 없음", { exact: true }).waitFor();
  await menu.selectOption("3");
  await page.locator(".tft-menu [aria-current]").getByText("상태", { exact: true }).waitFor();
  expect(await statusView.isHidden(), "상태 보기 선택만으로 게이지 표시");
  await confirmMenu.click();
  await statusView.getByText("포만감", { exact: true }).waitFor();
  expect(await page.locator("#tft-satiety").evaluate((meter) => meter.value === 30),
    "상태 보기의 포만감 값 불일치");
  expect(await menuEvents.count() === 2, "연결 중 코드 3의 메뉴 이벤트 누락");
  await closeStatus();
  await sprite.waitFor();

  await page.getByRole("button", { name: "연결 해제" }).click();
  await confirmMenu.click();
  await statusView.getByText("포만감", { exact: true }).waitFor();
  expect(await menuEvents.count() === 2, "오프라인 상태 보기가 BLE 패킷을 보냄");
  await closeStatus();
  await page.getByRole("button", { name: "GPS 산책 시작" }).click();
  await tft.getByText("걷기").waitFor();
  expect(await menu.locator("option:enabled").count() === 1, "GPS 산책 중 다른 메뉴를 선택할 수 있음");
  expect(await page.locator("#menu-walk-minutes").isHidden(), "GPS 산책 종료 메뉴에 분 입력 표시");
  expect(await page.locator("#minutes").isHidden(), "GPS 산책에 분 단위 입력 노출");
  expect(await page.getByRole("button", { name: "산책 종료 및 전송" }).isHidden(), "GPS 산책에 분 단위 종료 버튼 노출");
  const applyWalk = page.getByRole("button", { name: "산책 적용하기", exact: true });
  await applyWalk.click();
  await popup.getByText("GPS 샘플을 한 번 이상 입력하세요.").waitFor();
  await popup.getByRole("button", { name: "닫기" }).click();
  await page.locator("#gps-seconds").fill("35");
  await page.locator("#gps-place").fill("1");
  const gpsButton = page.getByRole("button", { name: "GPS 샘플 입력" });
  await gpsButton.click();
  await page.locator("#gps-summary").getByText("교내 35초 · 방문 1", { exact: false }).waitFor();
  await gpsButton.click();
  await page.locator("#gps-summary").getByText("교내 70초 · 방문 1", { exact: false }).waitFor();
  await page.getByLabel("가상 GPS 위치").selectOption("outside");
  await page.locator("#gps-place").fill("");
  await gpsButton.click();
  await page.locator("#gps-summary").getByText("최근 교외 · 교내 70초", { exact: false }).waitFor();
  await applyWalk.click();
  await page.getByText("WALK_ACK 대기", { exact: false }).waitFor();
  await page.getByRole("button", { name: "연결", exact: true }).click();
  await page.getByRole("button", { name: "산책 재전송" }).click();
  await page.locator("#received-walk").getByText("· 1분", { exact: false }).waitFor();
  await page.getByRole("button", { name: "WALK_ACK 전송" }).click();
  await page.getByRole("button", { name: "GPS 산책 시작" }).waitFor();
  expect(await page.locator("#gps-walk-controls").isHidden(), "산책 정산 이후 GPS 입력 노출");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "모바일 가로 스크롤");
  expect(errors.length === 0, "브라우저 예외가 발생했습니다.");
  return "팝업·ACK·산책 복구·Vision·GPS 샘플과 요약·TFT 동기화와 복귀·390px 검증 통과";
}
