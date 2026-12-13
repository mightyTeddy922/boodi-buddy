const controls = document.getElementById("panel-controls");
const connection = document.getElementById("connection");
const yoloControls = document.getElementById("yolo-controls");
const yoloFeed = document.getElementById("yolo-feed");
const yoloResult = document.getElementById("yolo-result");
const foodLabels = { banana: "바나나", apple: "사과", orange: "오렌지", broccoli: "브로콜리", carrot: "당근" };
const eventList = document.getElementById("event-list");
const notification = document.getElementById("notification");
const notificationMessage = document.getElementById("notification-message");
const announcer = document.getElementById("notification-announcer");
const notificationClose = document.getElementById("notification-close");
const SUCCESS_DURATION_MS = 3500;
const ACTION_PREVIEW_MS = 1200;
const modes = ["깨어 있음", "신남", "배고픔", "먹기", "잠자기", "거절", "놀기", "걷기"];
const characters = [null, ["상상부기", "boogi"], ["한성냥이", "nyangi"], ["상찌", "sangjji"]];
const gpsLabels = { campus: "교내", outside: "교외", unavailable: "수신 실패" };
const menuSelect = document.getElementById("menu-id");
const backOption = menuSelect.querySelector('option[value="back"]');
const characterOption = menuSelect.querySelector('option[value="character"]');
const dashboardOption = menuSelect.querySelector('option[value="dashboard"]');
const dashboardEntry = document.getElementById("tft-dashboard-entry");
const dashboardScreen = document.getElementById("tft-dashboard");
const dashboardOptions = document.getElementById("tft-dashboard-options");
const dashboardConfirmOption = dashboardOptions.querySelector('option[value="dashboard-confirm"]');
const dashboardNotice = document.getElementById("dashboard-notice");
const dashboardConfirm = document.getElementById("dashboard-confirm");
const dashboardQr = document.getElementById("dashboard-qr");
const dashboardQrImage = document.getElementById("dashboard-qr-image");
const dashboardTestLabel = document.getElementById("dashboard-test-label");
const tftWalkOptions = document.getElementById("tft-walk-options");
const finishWalkOption = menuSelect.querySelector('option[value="walk-finish"]');
const menuWalkMinutes = document.getElementById("menu-walk-minutes");
const menuSleepMinutes = document.getElementById("menu-sleep-minutes");
const tft = document.getElementById("tft");
const tftMainOptions = document.getElementById("tft-main-options");
const tftCharacterOptions = document.getElementById("tft-character-options");
const tftFrame = document.getElementById("tft-frame");
const petSettings = document.getElementById("pet-settings-form");
const petFields = ["satiety", "happiness", "energy", "sleeping"];

let csrfToken = "";
let dashboardTest = false;
let connected = false;
let busy = false;
let notificationTimer;
let notificationSource;
let actionRuns;
let actionPreview;
let actionTimer;
let basicMode;
let menuWalkIsGps = false;
let gameEnabled = false;
let lastPetValues;
let activePetId;
let petOptionsKey;

function displayPetPicker(state) {
  const form = document.getElementById("pet-picker");
  const select = document.getElementById("pet-choice");
  const options = state.pet_options ?? [];
  form.hidden = options.length < 2;
  const key = JSON.stringify(options);
  const nextId = state.pet_state?.pet_id;
  if (key !== petOptionsKey) {
    select.replaceChildren(...options.map(({ name, pet_id }) => new Option(name, pet_id)));
    select.value = String(nextId);
    const list = document.getElementById("tft-character-list");
    list.replaceChildren(...options.map(({ name, pet_id }) => {
      const item = document.createElement("li");
      item.dataset.tftMenuValue = `pet:${pet_id}`;
      item.textContent = name;
      return item;
    }));
    tftCharacterOptions.replaceChildren(
      ...options.map(({ name, pet_id }) => new Option(name, `pet:${pet_id}`)),
      new Option("돌아가기", "cancel-character"),
    );
    petOptionsKey = key;
  }
  if (nextId !== activePetId) {
    select.value = String(nextId);
    activePetId = nextId;
    clearTimeout(actionTimer);
    actionPreview = undefined;
  }
}

function displayPetSettings(state) {
  const inGame = state.game_enabled === true;
  petSettings.dataset.action = inGame ? "set-pet-state" : "command";
  petSettings.elements.namedItem("code").disabled = inGame;
  const character = petSettings.elements.namedItem("character_id");
  character.disabled = inGame;
  character.hidden = inGame;
  document.getElementById("character-label").hidden = inGame;
  document.getElementById("pet-settings-submit").textContent = inGame ? "상태 저장" : "STATE 전송";
  if (!state.pet_state) return;
  const values = petFields.map((field) => state.pet_state[field]);
  if (lastPetValues?.every((value, index) => value === values[index])) return;
  lastPetValues = values;
  for (const [index, field] of petFields.entries()) petSettings.elements.namedItem(field).value = values[index];
}

function displayTftMode() {
  const mode = basicMode === 4 || basicMode === 7 ? basicMode : actionPreview ?? basicMode;
  tftFrame.toggleAttribute("data-action", actionPreview !== undefined && mode === actionPreview);
  const modeLabel = document.getElementById("tft-mode");
  modeLabel.textContent = modes[mode] ?? "동기화 대기";
  tftFrame.style.setProperty("--sprite-row", mode ?? 0);
}

function displayTft(state) {
  const [characterId, satiety, happiness, energy, sleeping] = state.state_args ?? [];
  const walking = Boolean(state.walk_id) && !state.walk_waiting;
  const menuSleeping = (state.pet_state?.sleeping ?? sleeping) === 1;
  const showingStatus = !walking && !menuSleeping && state.status_view_open === true;
  if ((walking || menuSleeping) && !tftCharacterOptions.hidden) setTftCharacterMenu(false);
  document.getElementById("tft-scene").hidden = showingStatus;
  document.getElementById("tft-status").hidden = !showingStatus;
  document.getElementById("tft-stats").hidden = !state.state_args;
  document.getElementById("tft-status-empty").hidden = Boolean(state.state_args);
  backOption.hidden = !showingStatus;
  backOption.disabled = !showingStatus;
  document.getElementById("tft-back-choice").hidden = !showingStatus;
  const characterSelectionAvailable = !walking && !menuSleeping && state.pet_options?.length >= 2 && !showingStatus;
  characterOption.hidden = !characterSelectionAvailable;
  characterOption.disabled = !characterSelectionAvailable;
  document.getElementById("tft-character-entry").hidden = !characterSelectionAvailable;
  dashboardOption.hidden = walking || menuSleeping || showingStatus;
  dashboardOption.disabled = dashboardOption.hidden;
  dashboardEntry.hidden = dashboardOption.hidden;
  if (dashboardOption.hidden && !dashboardScreen.hidden) closeDashboardScreen();
  if (!showingStatus && menuSelect.value === "back") menuSelect.value = "3";
  for (const value of ["1", "2", "3", "4", "5"]) {
    const option = menuSelect.querySelector(`option[value="${value}"]`);
    option.hidden = menuSleeping !== (value === "5");
    option.disabled = option.hidden || (value === "4" && Boolean(state.walk_id));
    tft.querySelector(`[data-tft-menu-value="${value}"]`).hidden = option.hidden;
  }
  if (menuSleeping) menuSelect.value = "5";
  else if (menuSelect.value === "5" || menuSelect.selectedOptions[0]?.disabled) menuSelect.value = "1";
  if (!menuSleeping) menuSleepMinutes.value = "";
  displayTftWalkMenu(walking, state.walk_mode === "gps");
  highlightMenu();
  const character = characters[characterId];
  const sprite = document.getElementById("tft-sprite");
  tftFrame.hidden = !character;
  document.getElementById("tft-character").textContent = character?.[0] ?? "캐릭터 대기";
  if (character) {
    const source = `/static/characters/${character[1]}.png`;
    if (sprite.getAttribute("src") !== source) {
      sprite.src = source;
      clearTimeout(actionTimer);
      actionPreview = undefined;
    }
  }
  for (const [stat, value] of Object.entries({ satiety, happiness, energy })) {
    document.getElementById(`tft-${stat}`).value = value ?? 0;
  }
  basicMode = sleeping ? 4 : walking ? 7 : character ? (satiety < 30 ? 2 : 0) : undefined;
  if (state.last_action) {
    const [animationId, ledId, soundId] = state.last_action;
    const led = ["끔", "초록", "빨강", "파랑", "노랑", "청록", "보라", "흰색"][ledId % 8];
    const pattern = ["", " 느린 점멸", " 빠른 점멸"][Math.floor(ledId / 8)];
    const sound = ["끔", "먹는 효과음", "짧은 경고음", "기쁨", "거절"][soundId];
    document.getElementById("tft-output").textContent = `마지막 출력 · LED ${led}${pattern} · 부저 ${sound}`;
    document.getElementById("tft-output").dataset.led = ledId % 8;
    if (actionRuns !== undefined && state.action_runs > actionRuns) {
      actionPreview = animationId;
      clearTimeout(actionTimer);
      actionTimer = setTimeout(() => {
        actionPreview = undefined;
        displayTftMode();
      }, ACTION_PREVIEW_MS);
    }
  }
  const started = actionRuns !== undefined && state.action_runs > actionRuns;
  actionRuns = state.action_runs;
  displayTftMode();
  if (started) for (const animation of sprite.getAnimations()) animation.currentTime = 0;
}

function displayTftWalkMenu(walking, gps) {
  menuWalkIsGps = gps;
  tft.classList.toggle("tft--walking", walking);
  tftMainOptions.hidden = walking || !tftCharacterOptions.hidden || !dashboardScreen.hidden;
  tftMainOptions.disabled = tftMainOptions.hidden;
  tftWalkOptions.hidden = !walking;
  tftWalkOptions.disabled = !walking;
  finishWalkOption.disabled = !walking;
  document.getElementById("tft-walk-finish").hidden = !walking;
  if (walking) menuSelect.value = "walk-finish";
  else if (menuSelect.value === "walk-finish") menuSelect.value = "2";
}

function highlightMenu() {
  const endingWalk = menuSelect.value === "walk-finish" && !finishWalkOption.disabled && !menuWalkIsGps;
  document.getElementById("menu-walk-fields").hidden = !endingWalk;
  menuWalkMinutes.disabled = !endingWalk;
  const testingSleep = gameEnabled && menuSelect.value === "5";
  document.getElementById("menu-sleep-fields").hidden = !testingSleep;
  menuSleepMinutes.disabled = !testingSleep;
  for (const item of tft.querySelectorAll("[data-tft-menu-value]")) {
    if (item.dataset.tftMenuValue === menuSelect.value) item.setAttribute("aria-current", "true");
    else item.removeAttribute("aria-current");
  }
}

function setTftCharacterMenu(open) {
  tft.classList.toggle("tft--choosing", open);
  document.getElementById("tft-character-menu").hidden = !open;
  tftMainOptions.hidden = open;
  tftMainOptions.disabled = open;
  tftCharacterOptions.hidden = !open;
  tftCharacterOptions.disabled = !open;
  menuSelect.value = open ? `pet:${activePetId}` : "character";
  highlightMenu();
}

function showDashboardNotice() {
  if (dashboardOption.disabled) return;
  dashboardNotice.hidden = false;
  dashboardConfirm.hidden = false;
  dashboardQr.hidden = true;
  dashboardScreen.hidden = false;
  tft.classList.add("tft--dashboard");
  tftMainOptions.hidden = true;
  tftMainOptions.disabled = true;
  dashboardOptions.hidden = false;
  dashboardOptions.disabled = false;
  dashboardConfirmOption.hidden = false;
  dashboardConfirmOption.disabled = false;
  menuSelect.value = "dashboard-confirm";
  highlightMenu();
}

function closeDashboardScreen() {
  dashboardScreen.hidden = true;
  tft.classList.remove("tft--dashboard");
  dashboardQrImage.removeAttribute("src");
  dashboardOptions.hidden = true;
  dashboardOptions.disabled = true;
  tftMainOptions.hidden = false;
  tftMainOptions.disabled = false;
  menuSelect.value = dashboardOption.disabled ? "1" : "dashboard";
  highlightMenu();
}

function showDashboardQr() {
  dashboardNotice.hidden = true;
  dashboardConfirm.hidden = true;
  dashboardConfirmOption.hidden = true;
  dashboardConfirmOption.disabled = true;
  dashboardTestLabel.hidden = !dashboardTest;
  dashboardQrImage.src = "/api/dashboard-qr.svg";
  dashboardQr.hidden = false;
  menuSelect.value = "dashboard-back";
  highlightMenu();
}

function closeNotification() {
  clearTimeout(notificationTimer);
  const returnFocus = notificationClose === document.activeElement;
  notification.hidden = true;
  announcer.textContent = "";
  if (returnFocus) notificationSource?.focus({ preventScroll: true });
}

/**
 * 요청 결과를 알리고 입력 흐름을 유지한다.
 * @param {string} message
 * @param {"success" | "warning" | "error"} kind
 * @param {HTMLButtonElement} [source]
 */
function notify(message, kind, source) {
  clearTimeout(notificationTimer);
  notificationSource = source;
  notification.dataset.kind = kind;
  notificationMessage.textContent = message;
  notification.hidden = false;
  announcer.textContent = message;
  if (kind === "success") {
    notificationTimer = setTimeout(closeNotification, SUCCESS_DURATION_MS);
  }
}

notificationClose.addEventListener("click", closeNotification);

/** @param {Record<string, unknown> | undefined} body */
function usesYolo(body) {
  return !yoloControls.hidden && (body?.action === "menu" && body.menu_id === 1
    || body?.action === "command" && body.code === "action" && body.animation_id === 3);
}

/**
 * 로컬 제어판 API만 호출한다.
 * @param {string} path
 * @param {Record<string, unknown> | undefined} [body]
 * @returns {Promise<Record<string, unknown>>}
 * @throws {Error} 요청 또는 JSON 응답 오류
 */
async function request(path, body) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), usesYolo(body) ? 20000 : 5000);
  try {
    const response = await fetch(path, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json", "X-CSRF-Token": csrfToken } : {},
      body: body ? JSON.stringify(body) : undefined,
      mode: "same-origin",
      credentials: "same-origin",
      redirect: "error",
      signal: controller.signal,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "제어판 요청이 실패했습니다.");
    return data;
  } finally {
    clearTimeout(timeout);
  }
}

/** @param {Record<string, unknown>} state */
function display(state) {
  gameEnabled = state.game_enabled === true;
  displayPetPicker(state);
  displayTft(state);
  displayPetSettings(state);
  document.getElementById("walk-ack").hidden = state.game_enabled;
  connected = state.connected;
  connection.textContent = connected ? "연결 해제" : "연결";
  document.getElementById("connection-value").textContent = connected ? "연결됨" : "연결 끊김";
  document.getElementById("ack-mode").value = state.ack_mode;
  const placeCodes = state.place_codes.length
    ? `등록 코드 ${state.place_codes.join(", ")}` : "등록 코드 없음";
  document.getElementById("place-codes").textContent = placeCodes;
  document.getElementById("gps-place-codes").textContent = placeCodes;
  const gpsMode = state.walk_mode === "gps";
  const recordingWalk = Boolean(state.walk_id) && !state.walk_waiting;
  const walkKind = state.walk_waiting ? "WALK_ACK 대기" : "산책 기록 중";
  document.getElementById("walk-state").textContent = state.walk_id
    ? `${walkKind} · ${gpsMode ? "GPS" : "분 단위"} · ${state.walk_id}` : "기록 없음";
  document.getElementById("walk-start-choices").hidden = Boolean(state.walk_id);
  document.getElementById("gps-walk-controls").hidden = !recordingWalk || !gpsMode;
  document.querySelector('form[data-action="finish-walk"]').hidden = !recordingWalk || gpsMode;
  document.querySelector('[data-action="resend-walk"]').hidden = !state.walk_waiting;
  const gps = state.gps;
  document.getElementById("gps-summary").textContent = gps
    ? `최근 ${gpsLabels[gps.fix]} · 교내 ${gps.seconds}초 · 방문 ${gps.places.length ? gps.places.join(", ") : "없음"}`
    : "GPS 샘플 없음";
  const summary = state.last_summary;
  document.getElementById("received-walk").textContent = summary
    ? `수신 산책 ${summary.session_id} · ${summary.minutes}분` : "수신한 산책 없음";
  document.getElementById("device-state").textContent = state.state_args
    ? `STATE 수신: ${state.state_args.join(" / ")}` : "수신한 STATE 없음";
  document.getElementById("execution-count").textContent = `가상 ACTION 실행 ${state.action_runs}회`;
  const yolo = state.vision_mode === "yolo";
  yoloControls.hidden = !yolo;
  yoloFeed.disabled = !connected || Boolean(state.walk_id) || state.pet_state?.sleeping === 1;
  document.querySelector('form[data-action="vision"]').hidden = yolo;
  document.getElementById("vision-heading").textContent = yolo ? "YOLO 최근 인식 결과" : "가상 Vision";
  if (yolo) {
    const vision = state.vision;
    if (!vision) yoloResult.textContent = "인식 대기 중";
    else if (!vision.food) yoloResult.textContent = "음식을 찾지 못했어요. 카메라에 더 가까이 보여 주세요.";
    else if (vision.food === "multiple") yoloResult.textContent = "여러 음식이 보여요. 한 종류만 보여 주세요.";
    else yoloResult.textContent = `${foodLabels[vision.food]} · 신뢰도 ${(vision.conf * 100).toFixed(1)}% · 프레임당 ${vision.latency_ms} ms`;
  }
  document.getElementById("vision-value").textContent = state.vision
    ? JSON.stringify(state.vision, null, 2) : "미검출";
  document.getElementById("events-empty").hidden = state.events.length !== 0;
  eventList.replaceChildren(...state.events.map((event) => {
    const row = document.createElement("li");
    const heading = document.createElement("strong");
    const time = document.createElement("time");
    heading.textContent = `${event.event} · ${event.direction} · ${event.outcome}`;
    time.dateTime = event.timestamp;
    time.textContent = event.timestamp;
    row.append(heading, time);
    if (event.packet) {
      const packet = document.createElement("code");
      packet.textContent = event.packet;
      row.append(packet);
    }
    return row;
  }));
}

/**
 * @param {Record<string, unknown>} body
 * @param {HTMLButtonElement} button
 * @param {boolean} [closeTftPicker]
 */
async function execute(body, button, closeTftPicker = false) {
  if (busy) return;
  const label = button.textContent.trim();
  const restoreFocus = button === document.activeElement;
  const walkEnd = body.action === "finish-walk";
  const recognizing = usesYolo(body);
  if (recognizing) yoloResult.textContent = "음식을 인식하고 있어요. 잠시 그대로 보여 주세요.";
  busy = true;
  controls.disabled = true;
  button.setAttribute("aria-busy", "true");
  try {
    const state = await request("/api/actions", body);
    if (closeTftPicker) setTftCharacterMenu(false);
    display(state);
    const savedPet = body.action === "set-pet-state";
    const sleepMenu = state.game_enabled && body.action === "menu" && [4, 5].includes(body.menu_id);
    const isCommand = body.action === "command" || body.action === "resend-command"
      || state.game_enabled && ["connection", "finish-walk", "resend-walk", "shake", "set-pet-state", "select-pet"].includes(body.action);
    const event = isCommand || body.action === "menu" ? state.events[0] : undefined;
    if (event?.event === "feed_result") {
      notify(event.message, event.outcome, button);
    } else if (body.action === "menu" && body.walk_phase === "start") {
      notify("산책을 시작했어요.", "success", button);
    } else if (walkEnd && !state.connected && state.walk_waiting) {
      notify("산책 기록을 보관했어요. 연결한 뒤 산책 재전송을 눌러 주세요.", "success", button);
    } else if (walkEnd && state.walk_waiting) {
      notify("산책 기록을 전송했어요. WALK_ACK를 기다리고 있어요.", "warning", button);
    } else if (walkEnd && Number.isInteger(body.minutes)) {
      notify(`${body.minutes}분 산책을 정산했어요.`, "success", button);
    } else if (savedPet && !state.connected) {
      notify("펫 상태를 저장했습니다. Arduino는 연결할 때 갱신됩니다.", "success", button);
    } else if (savedPet && (event?.event === "exec_ack_missing" || event?.outcome === "failure")) {
      notify("펫 상태를 저장했습니다. Arduino의 STATE 반영을 확인하지 못했습니다.", "warning", button);
    } else if (savedPet) {
      notify("펫 상태를 저장했습니다.", "success", button);
    } else if (sleepMenu && (event?.event === "exec_ack_missing" || event?.outcome === "failure")) {
      notify("수면 상태를 저장했어요. 연결을 다시 하면 Arduino 표시가 갱신돼요.", "warning", button);
    } else if (sleepMenu && body.menu_id === 4) {
      notify("잠들었어요.", "success", button);
    } else if (sleepMenu) {
      const gain = state.events.find((item) => item.event === "sleep_changed")?.happiness_gain ?? 0;
      notify(gain > 0 ? `깨어났어요. 행복도 +${gain}점` : "깨어났어요.", "success", button);
    } else if (event?.event === "exec_ack_missing") {
      notify("명령을 보냈습니다. 실행 ACK를 확인하지 못했습니다.", "warning", button);
    } else if (event?.event === "exec_ack" && event.outcome === "failure") {
      notify("명령을 보냈지만 실행 ACK가 실패했습니다.", "warning", button);
    } else {
      notify(`${label} 요청을 처리했습니다.`, "success", button);
    }
  } catch (error) {
    if (recognizing) yoloResult.textContent = "인식 결과를 확인하지 못했어요.";
    if (walkEnd || recognizing) {
      try {
        display(await request("/api/state"));
      } catch {
        // 기존 실패 메시지를 유지한다.
      }
    }
    const message = error.name === "AbortError" ? "제어판 응답 시간이 지났습니다." : error.message;
    notify(message, "error", button);
  } finally {
    button.removeAttribute("aria-busy");
    controls.disabled = false;
    busy = false;
    if (restoreFocus && document.activeElement === document.body) button.focus({ preventScroll: true });
  }
}

for (const form of document.querySelectorAll("form[data-action]")) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const button = event.submitter ?? form.querySelector("button[type='submit']");
    if (form.dataset.action === "menu") {
      const choice = menuSelect.value;
      if (choice === "dashboard") {
        showDashboardNotice();
        return;
      }
      if (choice === "dashboard-confirm" && !dashboardConfirmOption.disabled && !dashboardScreen.hidden) {
        showDashboardQr();
        return;
      }
      if (choice === "dashboard-back" && !dashboardScreen.hidden) {
        closeDashboardScreen();
        return;
      }
      if (choice === "character" || choice === "cancel-character") {
        setTftCharacterMenu(choice === "character");
        return;
      }
      if (choice.startsWith("pet:")) {
        execute({ action: "select-pet", pet_id: Number(choice.slice(4)) }, button, true);
        return;
      }
      if (choice === "back") {
        execute({ action: "close-device-status" }, button);
        return;
      }
      if (choice === "2") {
        execute({ action: "menu", menu_id: 2, walk_phase: "start" }, button);
        return;
      }
      if (choice === "walk-finish" && !finishWalkOption.disabled) {
        const body = { action: "finish-walk" };
        if (!menuWalkIsGps) Object.assign(body, { minutes: menuWalkMinutes.valueAsNumber, places: [] });
        execute(body, button);
        return;
      }
    }
    const body = { action: form.dataset.action };
    for (const [name, value] of new FormData(form)) {
      const field = form.elements.namedItem(name);
      switch (field.dataset.type || field.type) {
        case "number": body[name] = Number(value); break;
        case "optional": body[name] = value || null; break;
        case "optional-number": body[name] = value === "" ? null : Number(value); break;
        case "list": body[name] = value.trim() ? value.split(",").map((item) => Number(item.trim())) : []; break;
        default: body[name] = value;
      }
    }
    if (body.code === "action") {
      body.led_id += 8 * body.led_pattern;
      delete body.led_pattern;
    }
    execute(body, button);
  });
}

for (const button of document.querySelectorAll("button[data-action]")) {
  button.addEventListener("click", () => {
    const { action, mode } = button.dataset;
    execute(mode ? { action, mode } : { action }, button);
  });
}

yoloFeed.addEventListener("click", () => {
  execute({ action: "menu", menu_id: 1 }, yoloFeed);
});
connection.addEventListener("click", () => {
  execute({ action: "connection", connected: !connected }, connection);
});
const walkAck = document.getElementById("walk-ack");
walkAck.addEventListener("click", () => {
  execute({ action: "command", code: "walk_ack" }, walkAck);
});

async function start() {
  try {
    const session = await request("/api/session");
    csrfToken = session.csrf_token;
    dashboardTest = session.dashboard_test === true;
    display(await request("/api/state"));
    controls.disabled = false;
    if (activePetId !== undefined) setTimeout(checkActivePet, 1000);
  } catch (error) {
    notify("제어판에 연결할 수 없습니다. 페이지를 새로고침해 주세요.", "error");
  }
}

async function checkActivePet() {
  try {
    if (!busy && !document.hidden) {
      const previous = activePetId;
      const state = await request("/api/state");
      if (!busy && activePetId === previous && state.pet_state?.pet_id !== previous) display(state);
    }
  } catch {
    // 다음 조회에서 연결을 다시 확인한다.
  } finally {
    setTimeout(checkActivePet, 1000);
  }
}

menuSelect.addEventListener("change", highlightMenu);
highlightMenu();
start();
