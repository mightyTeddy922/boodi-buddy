import { ApiError, request } from "./ajax.js";
import { subscribe } from "./mqtt.js";

const STATS = ["satiety", "happiness", "energy"];
const FINAL_STATUS = { success: "완료", failed: "실패", unknown: "실행 결과 미확인" };
const FOOD_NAMES = {
  banana: "바나나", apple: "사과", broccoli: "브로콜리", carrot: "당근", orange: "오렌지",
};
const PHOTO_REASONS = {
  unconfirmed: "음식 미확정", multiple: "여러 종류 감지", low_confidence: "낮은 신뢰도",
};
const CHARACTER_IMAGES = {
  sangsang_bugi: "boogi.png", boogi: "boogi.png", nyangi: "nyangi.png", sangjji: "sangjji.png",
};
const STATE_FIELDS = [
  "pet-name", "sleeping", "temperature", "humidity", "food",
];
const INTERACTION_CHECKING = "펫과 함께할 수 있는지 확인하고 있어요.";
const ACTION_LABELS = ["대기", "신남", "배고픔", "먹기", "잠자기", "거절", "놀기", "걷기"];
const ACTION_DURATION_MS = 1200;
const PLAY_WAIT_MS = 5000;
const PLAY_TAILS = { sangsang_bugi: "부기", boogi: "부기", nyangi: "냥", sangjji: "찌" };
const HISTORY_REFRESH_MS = 5000;
const CHAT_POLL_MS = 1000;
const CHAT_WAIT_MS = 30000;
const RECENT_ACTION_LIMIT = 64;
const HUNGER_THRESHOLD = 30;
const PET_STATE_LABELS = { sleeping: "수면 중", hungry: "배고픔", idle: "깨어 있음" };
const KST_HOUR = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Seoul", hour: "2-digit", hourCycle: "h23",
});
const PERIOD_LABELS = { morning: "아침", day: "낮", evening: "저녁", night: "밤" };

/** @param {string} id @returns {HTMLElement} */
function element(id) {
  const node = document.getElementById(id);
  if (!(node instanceof HTMLElement)) throw new Error("Missing dashboard element");
  return node;
}

function startRoomLighting() {
  const room = element("pet-room");
  let timer;

  function update() {
    window.clearTimeout(timer);
    const now = Date.now();
    const hour = Number(KST_HOUR.format(now));
    let period = "morning";
    if (hour >= 20 || hour < 6) period = "night";
    else if (hour >= 17) period = "evening";
    else if (hour >= 10) period = "day";
    room.dataset.period = period;
    document.documentElement.dataset.period = period;
    display("environment-period", PERIOD_LABELS[period]);

    // Recheck on the next minute boundary so changes do not drift.
    timer = window.setTimeout(update, 60_000 - now % 60_000);
  }

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) update();
  });
  window.addEventListener("pageshow", update);
  update();
}

/** @param {string} id @param {string} value */
function display(id, value) {
  element(id).textContent = value;
}

/** @param {unknown} value @param {number} min @param {number} max */
function inRange(value, min, max) {
  return typeof value === "number" && Number.isFinite(value) && value >= min && value <= max;
}

/** @param {unknown} state */
function renderState(state) {
  const pet = state?.pet;
  if (typeof pet?.name !== "string" || ![0, 1].includes(pet.sleeping) ||
      !STATS.every((key) => Number.isInteger(pet[key]) && inRange(pet[key], 0, 100)) ||
      typeof state?.system?.online !== "boolean" ||
      typeof state.system.arduino_connected !== "boolean") {
    throw new ApiError(200, "invalid_response");
  }
  display("pet-name", pet.name);
  const baseState = pet.sleeping === 1 ? "sleeping" : pet.satiety < HUNGER_THRESHOLD ? "hungry" : "idle";
  const image = element("character-image");
  const hasCharacter = typeof pet.character_code === "string" &&
    Object.hasOwn(CHARACTER_IMAGES, pet.character_code);
  element("character-frame").hidden = !hasCharacter;
  if (hasCharacter) {
    const source = `/static/characters/${CHARACTER_IMAGES[pet.character_code]}`;
    if (image.getAttribute("src") !== source) image.src = source;
    image.alt = pet.name;
  } else {
    image.removeAttribute("src");
    image.alt = "";
  }
  image.dataset.baseState = baseState;
  for (const key of STATS) {
    const meter = element(key);
    meter.value = pet[key];
    meter.hidden = false;
    display(`${key}-value`, `${pet[key]} / 100`);
  }
  renderInteraction(state.system);
  renderWalking(state.system);
  if (state.env !== null && !renderEnvironment(state.env)) throw new ApiError(200, "invalid_response");
  if (state.vision !== null && !renderVision(state.vision)) throw new ApiError(200, "invalid_response");
}

function renderWalking(system) {
  const image = element("character-image");
  const walking = system?.online === true && system.arduino_connected === true &&
    system.walking === true && image.dataset.baseState !== "sleeping";
  const seconds = system?.walk_seconds;
  const valid = walking && Number.isInteger(seconds) && inRange(seconds, 0, 65535 * 60 + 59);
  element("walk-live").hidden = !walking;
  const zones = { campus: "교내", outside: "교외", no_data: "GPS 미수신", no_fix: "좌표 미확정" };
  display("walk-zone", valid && Object.hasOwn(zones, system.walk_zone) ? zones[system.walk_zone] : "확인 중");
  display("walk-time", valid ? `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}` : "--:--");
  element("walk-end").disabled = !valid || element("chat").querySelector("button").disabled;
  image.toggleAttribute("data-walking", walking);
  element("sleeping").toggleAttribute("data-hungry", !walking && image.dataset.baseState === "hungry");
  if (image.dataset.baseState) {
    display("sleeping", walking ? "산책 중" : PET_STATE_LABELS[image.dataset.baseState]);
  }
}

function renderInteraction({ online, arduino_connected: arduinoConnected, walking }) {
  let interaction = "지금은 함께 놀기 어려워요. 잠시 후 다시 확인해 주세요.";
  if (online) {
    interaction = arduinoConnected
      ? "펫이 함께 놀 준비를 마쳤어요."
      : "펫의 움직임을 아직 확인할 수 없어요.";
  }
  display("interaction-status", online && arduinoConnected && walking
    ? "함께 산책 중이에요." : interaction);
}

function renderEnvironment(env) {
  if (!Number.isFinite(env?.temp) || !inRange(env?.humidity, 0, 100)) return false;
  display("temperature", `${env.temp} °C`);
  display("humidity", `${env.humidity}%`);
  return true;
}

function renderVision(vision) {
  if (!Object.hasOwn(FOOD_NAMES, vision?.food) || !inRange(vision?.conf, 0, 1) ||
      !Number.isFinite(vision.latency_ms) || vision.latency_ms < 0) return false;
  display("food", `${FOOD_NAMES[vision.food]} · ${Math.round(vision.conf * 100)}%`);
  return true;
}

/** @param {string} id @param {string[]} rows @param {string} emptyMessage */
function renderList(id, rows, emptyMessage) {
  element(id).replaceChildren(...rows.map((row) => {
    const item = document.createElement("li");
    item.textContent = row;
    return item;
  }));
  display(`${id}-status`, rows.length ? "" : emptyMessage);
}

/** 실행 설명은 화면에서만 제외한다. 짝이 없는 괄호는 대사로 남긴다.
 * @param {string} text
 * @returns {string}
 */
function dialogue(text) {
  let line = "";
  let start = 0;
  let depth = 0;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "(" || text[i] === "（") {
      if (depth === 0) start = i;
      depth++;
    } else if (depth && (text[i] === ")" || text[i] === "）")) {
      depth--;
    } else if (depth === 0) {
      line += text[i];
    }
  }
  if (depth) line += text.slice(start);
  return line.replace(/\s+/gu, " ").trim();
}

/** @param {{execution_status: string, text: string, created_at: string, animation_id?: number}} [event] */
function renderSpeech(event) {
  const tail = element("character-image").dataset.playTail;
  const line = tail ? `놀아 줘~ 나를 살짝 흔들어 줘 ${tail}!` :
    event?.execution_status === "success" ? dialogue(event.text) : "";
  const row = event?.animation_id;
  const action = Number.isInteger(row) ? ACTION_LABELS[row] : undefined;
  const context = tail ? "놀이 대기 중" :
    line ? [event.created_at.slice(5, 16), action].filter(Boolean).join(" · ") : "";
  const bubble = element("pet-speech");
  if (!line) bubble.hidden = true;
  if (element("pet-speech-context").textContent !== context) display("pet-speech-context", context);
  if (element("pet-speech-line").textContent !== line) display("pet-speech-line", line);
  if (line) bubble.hidden = false;
}

/** @param {unknown} history */
function renderHistory(history) {
  if (!Array.isArray(history?.events) || !Array.isArray(history?.walks)) {
    throw new ApiError(200, "invalid_response");
  }
  const events = new Map();
  for (const event of history.events) {
    if (typeof event?.event_id !== "string" || typeof event.text !== "string" ||
        typeof event.created_at !== "string" ||
        !Object.hasOwn(FINAL_STATUS, event.execution_status)) {
      throw new ApiError(200, "invalid_response");
    }
    if (!events.has(event.event_id)) events.set(event.event_id, [
      event.created_at, FINAL_STATUS[event.execution_status], dialogue(event.text),
    ].filter(Boolean).join(" · "));
  }
  const walks = new Map();
  for (const walk of history.walks) {
    if (typeof walk?.session_id !== "string" || typeof walk.settled_at !== "string" ||
        !Number.isSafeInteger(walk.campus_minutes) || walk.campus_minutes < 0 ||
        !Number.isInteger(walk.hp_gain) || !inRange(walk.hp_gain, 0, 40) ||
        !Array.isArray(walk.place_ids) || !Array.isArray(walk.place_names) ||
        walk.place_ids.length !== walk.place_names.length ||
        !walk.place_ids.every((id) => typeof id === "string") ||
        !walk.place_names.every((name) => typeof name === "string")) {
      throw new ApiError(200, "invalid_response");
    }
    const places = walk.place_names.join(", ") || "방문 지점 없음";
    if (!walks.has(walk.session_id)) walks.set(walk.session_id,
      `${walk.settled_at} · ${walk.campus_minutes}분 · 체력 +${walk.hp_gain} · ${places}`);
  }
  renderSpeech(history.events[0]);
  renderList("events", [...events.values()], "행동 이력이 없습니다.");
  renderList("walks", [...walks.values()], "산책 기록이 없습니다.");
}

/** @param {unknown} error @returns {string} */
function errorMessage(error) {
  if (!(error instanceof ApiError)) return "화면을 갱신하지 못했습니다.";
  if (error.code === "csrf_invalid") return "보안 확인이 만료되었습니다. 세션을 다시 확인해 주세요.";
  if (error.code === "invalid_current_password") return "현재 비밀번호가 올바르지 않습니다.";
  if (error.code === "invalid_response") return "서버 응답 형식을 확인할 수 없습니다.";
  if (error.code === "timeout") return "서버 응답 시간이 지났습니다.";
  if (error.code === "network_error") return "서버에 연결할 수 없습니다.";
  switch (error.status) {
    case 400: return "입력 내용을 확인해 주세요.";
    case 401: return "로그인이 필요합니다.";
    case 403: return "이 작업을 수행할 권한이 없습니다.";
    case 404: return "서버에서 이 기능을 제공하지 않습니다.";
    case 409: return "요청 ID가 다른 요청과 충돌했습니다.";
    case 429: return "요청이 너무 많습니다. 잠시 후 다시 시도해 주세요.";
    default: return "서비스를 일시적으로 사용할 수 없습니다.";
  }
}

class Dashboard {
  #scope = new AbortController();
  #csrf = "";
  #activeRequest = null;
  #chatTimer;
  #chatDeadline = 0;
  #checkingChat = false;
  #authenticated = false;
  #live = {};
  #mqttUnavailable = false;
  #refreshPending = false;
  #actionSignals = new Set();
  #started = new Map();
  #actionResults = null;
  #actionQueue = [];
  #actionTimer;
  #petId = null;
  #petOptionsKey = "";
  #photoId = null;
  #photoUrl = null;
  #failedPhotoId = null;

  start() {
    element("food-photo").addEventListener("click", () => {
      if (this.#photoUrl) element("food-viewer").showModal();
    });
    element("failed-photo").addEventListener("click", () => this.#openFailedPhoto());
    element("failed-viewer").addEventListener("close", () => this.#releaseFailedImage());
    element("setup").addEventListener("submit", (event) => this.#setup(event));
    element("login").addEventListener("submit", (event) => this.#login(event));
    element("chat").addEventListener("submit", (event) => {
      event.preventDefault();
      this.#sendChat(element("message").value.trim());
    });
    element("walk-end").addEventListener("click", () => {
      if (!element("walk-live").hidden) this.#sendChat("산책 종료", true);
    });
    element("retry-session").addEventListener("click", () => this.#session());
    element("refresh").addEventListener("click", () => this.#refresh(this.#scope.signal, true));
    element("logout").addEventListener("click", () => this.#logout());
    element("change-password").addEventListener("click", () => this.#togglePassword());
    element("password-form").addEventListener("submit", (event) => this.#changePassword(event));
    element("pet-picker").addEventListener("submit", (event) => this.#selectPet(event));
    window.addEventListener("pagehide", () => this.#clear());
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) this.#session();
    });
    this.#session();
  }

  #clear() {
    this.#scope.abort();
    this.#clearPhoto();
    this.#setFailedPhoto(null);
    this.#scope = new AbortController();
    this.#authenticated = false;
    this.#csrf = "";
    this.#activeRequest = null;
    clearTimeout(this.#chatTimer);
    this.#checkingChat = false;
    this.#live = {};
    renderWalking(false);
    this.#mqttUnavailable = false;
    this.#refreshPending = false;
    this.#actionSignals.clear();
    this.#resetActions();
    this.#petId = null;
    this.#petOptionsKey = "";
    element("pet-picker").hidden = true;
    element("pet-choice").replaceChildren();
    element("pet-picker").querySelector("button").disabled = false;
    display("pet-picker-status", "");
    element("dashboard").hidden = true;
    element("session-actions").hidden = true;
    element("login-panel").hidden = true;
    element("setup-panel").hidden = true;
    element("password-panel").hidden = true;
    element("change-password").setAttribute("aria-expanded", "false");
    element("password-form").reset();
    element("password-form").querySelector("button").disabled = false;
    display("password-status", "");
    element("setup").querySelector("button").disabled = true;
    element("retry-session").hidden = true;
    element("refresh").disabled = false;
    element("logout").disabled = false;
    element("chat").querySelector("button").disabled = true;
    element("login").querySelector("button").disabled = true;
    element("login").reset();
    element("setup").reset();
    element("chat").reset();
    element("character-frame").hidden = true;
    element("character-image").removeAttribute("src");
    element("character-image").alt = "";
    for (const id of ["chat-status", "chat-message"]) display(id, "");
    for (const key of STATE_FIELDS) display(key, "미확인");
    display("interaction-status", INTERACTION_CHECKING);
    for (const key of STATS) {
      element(key).hidden = true;
      element(key).removeAttribute("value");
      display(`${key}-value`, "미확인");
    }
    for (const id of ["walks", "events"]) renderList(id, [], "");
  }

  async #session(message = "", afterUnauthorized = false) {
    this.#clear();
    const { signal } = this.#scope;
    element("login-panel").hidden = false;
    display("session-status", "세션을 확인하는 중입니다.");
    try {
      const { data } = await request("/api/session", { signal });
      if (signal.aborted) return;
      if (typeof data?.authenticated !== "boolean" ||
          typeof data?.csrf_token !== "string" || !data.csrf_token) {
        throw new ApiError(200, "invalid_response");
      }
      if (afterUnauthorized && data.authenticated) {
        display("session-status", "인증 상태를 확인할 수 없습니다. 세션을 다시 확인해 주세요.");
        element("retry-session").hidden = false;
        return;
      }
      this.#csrf = data.csrf_token;
      if (data.setup_required === true && !data.authenticated) {
        element("login-panel").hidden = true;
        element("setup-panel").hidden = false;
        element("setup").querySelector("button").disabled = false;
        display("session-status", "");
        return;
      }
      this.#authenticated = data.authenticated;
      element("session-actions").hidden = !data.authenticated;
      element("dashboard").hidden = !data.authenticated;
      element("login-panel").hidden = data.authenticated;
      element("login").querySelector("button").disabled = data.authenticated;
      element("chat").querySelector("button").disabled = !data.authenticated;
      display("session-status", message);
      if (data.authenticated) {
        const initial = this.#refresh(signal);
        const historyTimer = setInterval(() => {
          if (!document.hidden && !element("refresh").disabled) this.#refresh(signal);
        }, HISTORY_REFRESH_MS);
        signal.addEventListener("abort", () => clearInterval(historyTimer), { once: true });
        if (data.mqtt) {
          try {
            subscribe(data.mqtt, {
              signal,
              message: (topic, payload) => this.#receive(topic, payload, signal),
              connected: () => {
                this.#mqttUnavailable = false;
                this.#refresh(signal);
              },
              disconnected: () => {
                this.#mqttUnavailable = true;
                this.#live = {};
                renderWalking(false);
                for (const id of ["temperature", "humidity", "food"]) display(id, "미확인");
                display("interaction-status", INTERACTION_CHECKING);
                this.#refresh(signal);
              },
            });
          } catch {
            this.#mqttUnavailable = true;
          }
        }
        await initial;
      }
    } catch (error) {
      if (signal.aborted) return;
      const message = error.status === 404
        ? "웹 로그인 API가 아직 연결되지 않았습니다."
        : errorMessage(error);
      display("session-status", message);
      element("retry-session").hidden = false;
    }
  }

  async #setup(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button");
    if (button.disabled || !this.#csrf) return;
    const { signal } = this.#scope;
    const fields = new FormData(form);
    const body = {
      username: String(fields.get("username")).trim(),
      password: String(fields.get("password")),
      password_confirmation: String(fields.get("password_confirmation")),
    };
    if (body.password !== body.password_confirmation) {
      display("session-status", "비밀번호 재입력 값이 일치하지 않습니다.");
      return;
    }
    button.disabled = true;
    try {
      await request("/api/setup", { method: "POST", body, csrf: this.#csrf, signal });
      if (!signal.aborted) await this.#session("계정을 설정했습니다. 로그인해 주세요.");
    } catch (error) {
      if (signal.aborted) return;
      if (error.status === 409) return this.#session("계정이 이미 설정되어 있습니다.");
      display("session-status", errorMessage(error));
    } finally {
      if (!signal.aborted) button.disabled = false;
    }
  }

  async #login(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button");
    if (button.disabled || !this.#csrf) return;
    const { signal } = this.#scope;
    const fields = new FormData(form);
    const body = { username: String(fields.get("username")), password: String(fields.get("password")) };
    element("password").value = "";
    button.disabled = true;
    try {
      await request("/api/login", { method: "POST", body, csrf: this.#csrf, signal });
      if (!signal.aborted) await this.#session();
    } catch (error) {
      if (signal.aborted) return;
      if (error.code === "csrf_invalid") return this.#session("보안 세션을 갱신했습니다.");
      const message = error.status === 401 ? "사용자명 또는 비밀번호를 확인해 주세요." : errorMessage(error);
      display("session-status", message);
    } finally {
      if (!signal.aborted) button.disabled = false;
    }
  }

  #togglePassword() {
    const panel = element("password-panel");
    panel.hidden = !panel.hidden;
    element("change-password").setAttribute("aria-expanded", String(!panel.hidden));
    if (panel.hidden) {
      element("password-form").reset();
      display("password-status", "");
    } else {
      element("current-password").focus();
    }
  }

  async #changePassword(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button");
    if (!this.#authenticated || !this.#csrf || button.disabled) return;
    const body = Object.fromEntries(new FormData(form));
    if (body.new_password !== body.new_password_confirmation) {
      display("password-status", "새 비밀번호 재입력 값이 일치하지 않습니다.");
      return;
    }
    if (body.new_password === body.current_password) {
      display("password-status", "현재 비밀번호와 다른 값을 입력해 주세요.");
      return;
    }
    const { signal } = this.#scope;
    button.disabled = true;
    display("password-status", "");
    try {
      await request("/api/password", { method: "POST", body, csrf: this.#csrf, signal });
      if (!signal.aborted) await this.#session("비밀번호를 변경했습니다. 다시 로그인해 주세요.");
    } catch (error) {
      if (signal.aborted) return;
      if (error.status === 401) return this.#session("세션이 만료되었습니다.", true);
      display("password-status", errorMessage(error));
      form.elements.namedItem("current_password").value = "";
    } finally {
      if (!signal.aborted) button.disabled = false;
    }
  }

  async #logout() {
    const { signal } = this.#scope;
    const button = element("logout");
    button.disabled = true;
    try {
      await request("/api/logout", { method: "POST", csrf: this.#csrf, signal });
      if (!signal.aborted) await this.#session();
    } catch (error) {
      if (signal.aborted) return;
      if (error.status === 401) return this.#session("세션이 만료되었습니다.", true);
      this.#clear();
      display("session-status", `로그아웃을 확인하지 못했습니다. ${errorMessage(error)}`);
      element("retry-session").hidden = false;
    }
  }

  #receive(topic, data, signal) {
    switch (topic) {
      case "boodi/sensor/env":
        if (renderEnvironment(data)) this.#live.env = data;
        break;
      case "boodi/ai/vision":
        if (renderVision(data)) {
          this.#clearPhoto();
          this.#refresh(signal);
        }
        break;
      case "boodi/system/status":
        if (typeof data.online === "boolean" && typeof data.arduino_connected === "boolean" &&
            (data.walking === undefined || typeof data.walking === "boolean")) {
          this.#live.system = data;
          if (!data.online || !data.arduino_connected) {
            this.#stopPlayWait();
            this.#clearPhoto();
            this.#setFailedPhoto(null);
          }
          renderInteraction(data);
          renderWalking(data);
        }
        break;
      case "boodi/pet/state":
        if (Number.isSafeInteger(data.pet_id) && typeof data.name === "string" &&
            [0, 1].includes(data.sleeping) &&
            STATS.every((key) => Number.isInteger(data[key]) && inRange(data[key], 0, 100))) {
          this.#refresh(signal);
        }
        break;
      case "boodi/event/walk":
        if (/^[a-f0-9]{16}$/.test(data.session_id) &&
            Number.isSafeInteger(data.campus_minutes) && data.campus_minutes >= 0 &&
            Array.isArray(data.place_ids) && data.place_ids.every((id) => typeof id === "string") &&
            Number.isInteger(data.hp_gain) && inRange(data.hp_gain, 0, 40)) {
          this.#refresh(signal);
        }
        break;
      case "boodi/chat/out":
        if (data.phase === "started" && typeof data.event_id === "string") {
          // MQTT는 알림만 전달한다. 동작과 남은 시간은 Jetson의 현재 상태에서 확인한다.
          this.#readAction(data.event_id, signal);
          break;
        }
        if (typeof data.event_id !== "string" || typeof data.text !== "string") break;
        if (data.request_id !== undefined && (typeof data.request_id !== "string" ||
            !Object.hasOwn(FINAL_STATUS, data.execution_status))) break;
        // MQTT는 갱신 신호다. 동작은 인증된 HTTP 이력에서만 읽는다.
        this.#actionSignals.add(data.event_id);
        if (this.#actionSignals.size > RECENT_ACTION_LIMIT) {
          this.#actionSignals.delete(this.#actionSignals.values().next().value);
        }
        if (this.#activeRequest && data.request_id === this.#activeRequest) this.#checkChat();
        else this.#refresh(signal);
        break;
    }
  }

  #releaseFailedImage() {
    const image = element("failed-full");
    image.hidden = true;
    if (image.hasAttribute("src")) URL.revokeObjectURL(image.src);
    image.removeAttribute("src");
  }

  /** @param {{id: string, reason: string, captured_at: number} | null} photo */
  #setFailedPhoto(photo) {
    const valid = typeof photo?.id === "string" && /^[0-9a-f]{32}$/.test(photo.id) &&
      Object.hasOwn(PHOTO_REASONS, photo.reason) && Number.isSafeInteger(photo.captured_at) &&
      photo.captured_at > 0 && photo.captured_at < 1e11;
    const id = valid ? photo.id : null;
    if (id === this.#failedPhotoId) return;
    element("failed-viewer").close();
    this.#releaseFailedImage();
    this.#failedPhotoId = id;
    element("failed-photo").hidden = !id;
    if (!id) return;
    const time = new Date(photo.captured_at * 1000).toLocaleTimeString("en-GB", { timeZone: "Asia/Seoul" });
    display("failed-detail", `${time} · ${PHOTO_REASONS[photo.reason]}`);
  }

  async #openFailedPhoto() {
    const id = this.#failedPhotoId;
    if (!id) return;
    const viewer = element("failed-viewer");
    const image = element("failed-full");
    const signal = this.#scope.signal;
    display("failed-title", element("failed-detail").textContent);
    display("failed-status", "사진을 불러오는 중이에요.");
    viewer.showModal();
    try {
      const { data } = await request(`/api/food-photo/${id}`, { jpeg: true, signal });
      if (signal.aborted || id !== this.#failedPhotoId || !viewer.open) return;
      image.src = URL.createObjectURL(data);
      await image.decode();
      if (signal.aborted || id !== this.#failedPhotoId || !viewer.open) return;
      display("failed-status", "");
      image.hidden = false;
    } catch (error) {
      if (signal.aborted || id !== this.#failedPhotoId || !viewer.open) return;
      this.#releaseFailedImage();
      if (error.status === 401) return this.#session("세션이 만료되었습니다. 다시 로그인해 주세요.", true);
      display("failed-status", error.status === 404 ? "사진이 만료되었거나 교체됐어요." : "사진을 불러올 수 없어요.");
    }
  }

  #clearPhoto() {
    element("food-viewer").close();
    element("food-photo").hidden = true;
    for (const id of ["food-full", "food-thumbnail"]) element(id).removeAttribute("src");
    if (this.#photoUrl) URL.revokeObjectURL(this.#photoUrl);
    this.#photoId = this.#photoUrl = null;
  }

  /** @param {object} state @param {AbortSignal} signal */
  async #updatePhoto(state, signal) {
    const id = state.system.food_photo_id;
    const food = FOOD_NAMES[state.vision?.food];
    if (!food || !state.system.arduino_connected || typeof id !== "string" || !/^[0-9a-f]{32}$/.test(id)) {
      this.#clearPhoto();
      return;
    }
    if (this.#photoId === id) return;
    this.#clearPhoto();
    this.#photoId = id;
    try {
      const { data } = await request(`/api/food-photo/${id}`, { jpeg: true, signal });
      if (signal.aborted || this.#photoId !== id) return;
      const url = URL.createObjectURL(data);
      this.#photoUrl = url;
      const thumb = element("food-thumbnail");
      thumb.src = url;
      await thumb.decode();
      if (signal.aborted || this.#photoUrl !== url) return;
      element("food-full").src = url;
      element("food-full").alt = `웹캠에서 인식한 ${food}`;
      display("photo-title", `${food} · 인식 신뢰도 ${Math.round(state.vision.conf * 100)}%`);
      element("food-photo").hidden = false;
    } catch (error) {
      if (signal.aborted || this.#photoId !== id) return;
      this.#clearPhoto();
      if (error.status === 401) this.#session("세션이 만료되었습니다. 다시 로그인해 주세요.", true);
    }
  }

  #resetActions() {
    renderSpeech();
    clearTimeout(this.#actionTimer);
    this.#started.clear();
    this.#actionTimer = undefined;
    this.#actionQueue.length = 0;
    this.#actionResults = null;
    this.#clearActionDisplay();
  }

  #stopPlayWait() {
    if (!element("character-image").dataset.playTail) return;
    clearTimeout(this.#actionTimer);
    this.#actionTimer = undefined;
    this.#clearActionDisplay();
  }

  #clearActionDisplay() {
    const image = element("character-image");
    if (image.dataset.playTail) {
      delete image.dataset.playTail;
      renderSpeech();
    }
    delete image.dataset.action;
    image.style.removeProperty("--action-row");
    image.style.removeProperty("--action-duration");
    display("pet-play-status", "");
  }

  #renderPetPicker(state) {
    const form = element("pet-picker");
    const select = element("pet-choice");
    const options = Array.isArray(state.pet_options) ? state.pet_options : [];
    const key = JSON.stringify(options);
    if (key !== this.#petOptionsKey) {
      select.replaceChildren(...options.map(({ name, pet_id }) => new Option(name, pet_id)));
      select.value = String(state.pet.pet_id);
      this.#petOptionsKey = key;
    }
    if (this.#petId !== state.pet.pet_id) {
      if (!this.#activeRequest) {
        display("chat-status", "");
        display("chat-message", "");
      }
      this.#resetActions();
      select.value = String(state.pet.pet_id);
      this.#petId = state.pet.pet_id;
    }
    form.hidden = !state.pet_selection_available || options.length < 2;
  }

  async #selectPet(event) {
    event.preventDefault();
    const button = event.currentTarget.querySelector("button");
    const petId = Number(element("pet-choice").value);
    if (button.disabled || !this.#authenticated || petId === this.#petId) return;
    const { signal } = this.#scope;
    button.disabled = true;
    display("pet-picker-status", "");
    try {
      await request("/api/pets/active", { method: "POST", body: { pet_id: petId }, csrf: this.#csrf, signal });
      if (!signal.aborted) await this.#refresh(signal);
    } catch (error) {
      if (signal.aborted) return;
      if (error.status === 401) return this.#session("세션이 만료되었습니다.", true);
      display("pet-picker-status", error.code === "walk_pending"
        ? "산책을 끝내고 정산한 뒤 캐릭터를 바꿀 수 있습니다." : errorMessage(error));
    } finally {
      if (!signal.aborted) button.disabled = false;
    }
  }

  async #readAction(eventId, signal) {
    try {
      const { data } = await request("/api/state", { signal });
      if (!signal.aborted && (!eventId || data.system?.action?.event_id === eventId)) {
        this.#syncAction(data);
      }
    } catch {
      // 시작을 놓친 경우 완료 이력이 도착할 때 한 번 재생한다.
    }
  }

  #syncAction(state, delay = 0) {
    const action = state.system?.action;
    if (!action || !state.system.online || !state.system.arduino_connected ||
        action.pet_id !== this.#petId || state.pet?.pet_id !== this.#petId) {
      this.#stopPlayWait();
      return;
    }
    const inviting = action.play_wait === true;
    const tail = inviting ? PLAY_TAILS[state.pet.character_code] : undefined;
    const { event_id: id, cmd_id: cmd, animation_id: row, duration_ms: duration, elapsed_ms } = action;
    if (typeof id !== "string" || !id || !Number.isInteger(cmd) || cmd < 0 ||
        !Number.isInteger(row) || row < 0 || row >= ACTION_LABELS.length ||
        (inviting && (row !== 6 || typeof tail !== "string" || state.pet.sleeping || state.system.walking)) ||
        duration !== (inviting ? PLAY_WAIT_MS : 640) || !Number.isInteger(elapsed_ms) || elapsed_ms < 0 ||
        elapsed_ms + delay >= duration || this.#actionResults?.get(id) === "success" ||
        this.#started.get(id)?.cmd >= cmd) return;
    this.#started.set(id, { cmd, row });
    if (this.#started.size > RECENT_ACTION_LIMIT) this.#started.delete(this.#started.keys().next().value);
    clearTimeout(this.#actionTimer);
    this.#clearActionDisplay();
    this.#showAction(row, duration, elapsed_ms + delay, tail);
  }

  #queueConfirmedActions(events) {
    const image = element("character-image");
    if (image.dataset.action === "6" && image.dataset.baseState === "sleeping") {
      clearTimeout(this.#actionTimer);
      this.#actionTimer = undefined;
      this.#clearActionDisplay();
    }
    const previous = this.#actionResults;
    const results = previous ?? new Map();
    for (const event of [...events].reverse()) {
      const signaled = this.#actionSignals.delete(event.event_id);
      const row = event.animation_id;
      if (!Number.isInteger(row) || row < 0 || row >= ACTION_LABELS.length) continue;
      const known = results.get(event.event_id);
      if (event.execution_status === "success" && known !== "success" && (previous || signaled) &&
          this.#started.get(event.event_id)?.row !== row) {
        this.#actionQueue.push(row);
      }
      results.delete(event.event_id);
      results.set(event.event_id, event.execution_status);
    }
    while (results.size > RECENT_ACTION_LIMIT) results.delete(results.keys().next().value);
    this.#actionResults = results;
    this.#playNextAction();
  }

  #playNextAction() {
    if (this.#actionTimer !== undefined) return;
    const image = element("character-image");
    if (element("character-frame").hidden) {
      this.#actionQueue.length = 0;
      return;
    }
    while (this.#actionQueue.length) {
      const row = this.#actionQueue.shift();
      if (row === 6 && image.dataset.baseState === "sleeping") continue;
      this.#showAction(row, ACTION_DURATION_MS, 0);
      return;
    }
  }

  #showAction(row, duration, elapsed, tail = undefined) {
    const image = element("character-image");
    image.style.setProperty("--action-row", String(row));
    image.style.setProperty("--action-duration", `${duration}ms`);
    image.dataset.action = String(row);
    if (tail) {
      image.dataset.playTail = tail;
      renderSpeech();
      display("pet-play-status", "흔들기를 기다려요");
    } else {
      display("pet-play-status", row === 6 ? "놀고 있어요" : `동작 · ${ACTION_LABELS[row]}`);
    }
    for (const animation of image.getAnimations()) animation.currentTime = elapsed;
    this.#actionTimer = setTimeout(() => {
      this.#actionTimer = undefined;
      this.#clearActionDisplay();
      this.#playNextAction();
    }, duration - elapsed);
  }

  /** @param {AbortSignal} signal @param {boolean} [showProgress] */
  async #refresh(signal, showProgress = false) {
    const button = element("refresh");
    if (signal.aborted) return;
    if (button.disabled) {
      this.#refreshPending = true;
      return;
    }
    button.disabled = true;
    if (showProgress) display("session-status", "상태와 이력을 불러오는 중입니다.");
    try {
      const [{ data: state, received }, { data: history }] = await Promise.all([
        request("/api/state", { signal }).then(result => ({ ...result, received: performance.now() })),
        request("/api/history", { signal }),
      ]);
      if (signal.aborted) return;
      if (history.pet_id !== undefined && history.pet_id !== state.pet?.pet_id) {
        this.#refreshPending = true;
        return;
      }
      // 이전 응답의 환경값을 null인 최신 응답 위에 남기지 않는다.
      for (const id of ["temperature", "humidity", "food"]) display(id, "미확인");
      renderState({ ...state, ...this.#live });
      this.#setFailedPhoto(state.system.arduino_connected ? state.system.failed_food_photo : null);
      this.#updatePhoto(state, signal);
      this.#renderPetPicker(state);
      this.#syncAction(state, performance.now() - received);
      if (this.#mqttUnavailable && !this.#live.system) display("interaction-status", INTERACTION_CHECKING);
      renderHistory(history);
      this.#queueConfirmedActions(history.events);
      display("session-status", "");
    } catch (error) {
      if (signal.aborted) return;
      if (error.status === 401) {
        return this.#session("세션이 만료되었습니다. 다시 로그인해 주세요.", true);
      }
      display("interaction-status", "지금은 펫의 상태를 확인하기 어려워요.");
      const message = error.status === 404
        ? "로그인했습니다. 게임 상태와 이력 API는 아직 연결되지 않았습니다."
        : `상태와 이력을 갱신하지 못했습니다. ${errorMessage(error)}`;
      display("session-status", message);
    } finally {
      if (!signal.aborted) {
        button.disabled = false;
        if (this.#refreshPending) {
          this.#refreshPending = false;
          this.#refresh(signal);
        }
      }
    }
  }

  async #sendChat(text, keepDraft = false) {
    const form = element("chat");
    const button = form.querySelector("button");
    if (!this.#authenticated || button.disabled || this.#activeRequest || !text) return;
    const { signal } = this.#scope;
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    const id = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    this.#activeRequest = id;
    this.#chatDeadline = performance.now() + CHAT_WAIT_MS;
    button.disabled = true;
    element("walk-end").disabled = true;
    this.#sentText = keepDraft ? null : text;
    display("chat-message", "");
    display("chat-status", "요청을 보내는 중입니다.");
    try {
      const result = await request("/api/chat", {
        method: "POST", body: { request_id: id, text }, csrf: this.#csrf, signal,
      });
      // 빠른 MQTT 결과 조회가 접수 응답보다 먼저 끝날 수 있다.
      if (signal.aborted || this.#activeRequest !== id) return;
      if (result.status !== 202 || result.data?.request_id !== id) {
        throw new ApiError(200, "invalid_response");
      }
      this.#clearSentText();
      display("chat-status", "요청을 접수했습니다. 처리 중입니다.");
      this.#scheduleChatCheck();
    } catch (error) {
      if (signal.aborted || this.#activeRequest !== id) return;
      if (error.status === 401) return this.#session("세션이 만료되었습니다.", true);
      if (error.status === 503) {
        this.#finishChat("지금은 요청을 처리할 수 없어요. 기기 연결과 산책 상태를 확인해 주세요.");
        return;
      }
      if (error.status === 0 || error.status >= 500 || error.code === "invalid_response") {
        display("chat-status", "접수 여부를 확인하고 있어요.");
        this.#scheduleChatCheck();
        return;
      }
      this.#finishChat(errorMessage(error));
    }
  }

  #scheduleChatCheck() {
    if (!this.#activeRequest || this.#checkingChat) return;
    clearTimeout(this.#chatTimer);
    this.#chatTimer = setTimeout(() => this.#checkChat(), CHAT_POLL_MS);
  }

  async #checkChat() {
    const id = this.#activeRequest;
    if (!id || this.#checkingChat) return;
    clearTimeout(this.#chatTimer);
    if (performance.now() >= this.#chatDeadline) {
      this.#finishChat("아직 결과를 확인하지 못했어요. 잠시 뒤 행동 이력을 확인해 주세요.");
      return;
    }
    this.#checkingChat = true;
    const { signal } = this.#scope;
    try {
      const { status, data } = await request(`/api/chat/${encodeURIComponent(id)}`, { signal });
      if (signal.aborted || this.#activeRequest !== id) return;
      if (data?.request_id !== id) throw new ApiError(200, "invalid_response");
      if (status === 202 && ["pending", "processing"].includes(data.execution_status)) {
        // MQTT 시작 알림을 놓쳐도 5초 대기 중에 현재 동작을 확인한다.
        if (data.execution_status === "processing") this.#readAction(null, signal);
        display("chat-status", "요청을 처리 중입니다.");
        return;
      }
      if (status !== 200 || !Object.hasOwn(FINAL_STATUS, data.execution_status) ||
          typeof data.event_id !== "string" || typeof data.text !== "string") {
        throw new ApiError(200, "invalid_response");
      }
      display("chat-message", dialogue(data.text));
      this.#clearSentText();
      this.#finishChat(FINAL_STATUS[data.execution_status]);
      await this.#refresh(signal);
    } catch (error) {
      if (signal.aborted || this.#activeRequest !== id) return;
      if (error.status === 401) return this.#session("세션이 만료되었습니다.", true);
      if (error.status === 404 && error.code === "not_found") {
        this.#finishChat("저장된 요청을 찾지 못했습니다.");
        return;
      }
      display("chat-status", "결과를 다시 확인하고 있어요.");
    } finally {
      if (!signal.aborted && this.#activeRequest === id) {
        this.#checkingChat = false;
        this.#scheduleChatCheck();
      }
    }
  }

  #sentText = null;

  #clearSentText() {
    const field = element("message");
    if (this.#sentText !== null && field.value.trim() === this.#sentText) field.value = "";
    this.#sentText = null;
  }

  /** @param {string} message */
  #finishChat(message) {
    this.#activeRequest = null;
    clearTimeout(this.#chatTimer);
    this.#checkingChat = false;
    element("chat").querySelector("button").disabled = false;
    element("walk-end").disabled = element("walk-live").hidden || element("walk-time").textContent === "--:--";
    display("chat-status", message);
  }
}

startRoomLighting();
new Dashboard().start();
