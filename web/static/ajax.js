const REQUEST_TIMEOUT_MS = 10000;

export class ApiError extends Error {
  /** @param {number} status @param {string} code */
  constructor(status, code) {
    super(code);
    this.status = status;
    this.code = code;
  }
}

/**
 * 동일 출처의 JSON API 또는 음식 사진을 조회한다.
 * @param {string} path
 * @param {{body?: Record<string, string>, method?: string, csrf?: string,
 *   signal?: AbortSignal, jpeg?: boolean}} [options]
 * @returns {Promise<{status: number, data: unknown}>}
 * @throws {ApiError} HTTP, 네트워크, 시간 초과 또는 응답 형식 오류
 */
export async function request(path, { body, method = "GET", csrf, signal, jpeg = false } = {}) {
  if (!path.startsWith("/api/")) {
    throw new ApiError(0, "invalid_path");
  }
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (signal?.aborted) {
    cancel();
  }
  signal?.addEventListener("abort", cancel, { once: true });
  const timeout = setTimeout(() => controller.abort("timeout"), REQUEST_TIMEOUT_MS);
  const headers = { Accept: jpeg ? "image/jpeg" : "application/json" };
  if (body) headers["Content-Type"] = "application/json";
  if (csrf) headers["X-CSRF-Token"] = csrf;
  try {
    const response = await fetch(path, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
      credentials: "same-origin",
      mode: "same-origin",
      redirect: "error",
      signal: controller.signal,
    });
    if (response.status === 204) return { status: 204, data: null };
    if (response.ok && jpeg) {
      if (response.headers.get("content-type") !== "image/jpeg") throw new ApiError(response.status, "invalid_response");
      return { status: response.status, data: await response.blob() };
    }

    let data;
    if (response.headers.get("content-type")?.split(";")[0].trim() === "application/json") {
      try {
        data = await response.json();
      } catch (error) {
        if (controller.signal.aborted) throw error;
      }
    }
    if (!response.ok) {
      throw new ApiError(response.status, data?.error?.code ?? "http_error");
    }
    if (data === undefined) throw new ApiError(response.status, "invalid_response");
    return { status: response.status, data };
  } catch (error) {
    if (error instanceof ApiError) throw error;
    const code = controller.signal.reason === "timeout" ? "timeout" : "network_error";
    throw new ApiError(0, code);
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener("abort", cancel);
  }
}
