const TOPICS = new Map([
  ["boodi/sensor/env", 0], ["boodi/ai/vision", 0], ["boodi/pet/state", 1],
  ["boodi/event/walk", 1], ["boodi/chat/out", 1], ["boodi/system/status", 1],
]);

/** 로그인 세션에서 명시한 Pi 시연에서만 계정 없이 구독한다. */
export function subscribe(settings, { signal, message, connected, disconnected }) {
  if (!settings) return;
  const demo = settings.anonymous === true;
  if (!demo && (settings.username !== "boodi_web" || typeof settings.password !== "string")) return;
  const endpoint = new URL(settings.url);
  if (!["ws:", "wss:"].includes(endpoint.protocol) || endpoint.pathname !== "/mqtt" ||
      endpoint.username || endpoint.password || endpoint.search || endpoint.hash) return;
  const id = Array.from(crypto.getRandomValues(new Uint8Array(8)),
    (byte) => byte.toString(16).padStart(2, "0")).join("");
  const client = new globalThis.Paho.Client(endpoint.href, `web-${id}`);
  let timer;
  let delay = 1000;

  function retry() {
    if (signal.aborted) return;
    clearTimeout(timer);
    timer = setTimeout(connect, delay);
    delay = Math.min(10_000, delay * 2);
  }

  function connect() {
    if (signal.aborted) return;
    client.connect({
      ...(demo ? {} : { userName: settings.username, password: settings.password }),
      mqttVersion: 4, cleanSession: true, timeout: 5,
      onSuccess() {
        if (signal.aborted) return;
        delay = 1000;
        let pending = TOPICS.size;
        for (const [topic, qos] of TOPICS) {
          client.subscribe(topic, {
            qos, timeout: 5,
            onSuccess() {
              if (--pending === 0 && !signal.aborted) connected();
            },
            onFailure() {
              if (!signal.aborted && client.isConnected()) client.disconnect();
            },
          });
        }
      },
      onFailure(error) {
        if (signal.aborted) return;
        disconnected();
        if (error.errorCode !== 6) retry();
      },
    });
  }

  client.onConnectionLost = () => {
    if (signal.aborted) return;
    disconnected();
    retry();
  };
  client.onMessageArrived = (packet) => {
    if (signal.aborted || !TOPICS.has(packet.destinationName)) return;
    let data;
    try {
      if (packet.payloadBytes.byteLength > 16_384) return;
      data = JSON.parse(packet.payloadString);
    } catch {
      return;
    }
    if (data && typeof data === "object" && !Array.isArray(data)) {
      message(packet.destinationName, data);
    }
  };
  signal.addEventListener("abort", () => {
    clearTimeout(timer);
    try {
      client.disconnect();
    } catch {
      // 연결 타이머만 대기 중이면 종료할 소켓이 없다.
    }
  }, { once: true });
  connect();
}
