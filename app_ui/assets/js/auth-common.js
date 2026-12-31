/* Shared utilities for PageWise authentication & OTP screens */

const TOKEN_STORAGE_KEY = "pagewise_session_token";
let configHydrationPromise = null;

function normalizeBackendBaseUrl(raw) {
  let value = String(raw || "").trim();
  if (!value) return "";
  if (!/^https?:\/\//i.test(value)) {
    const isLocal = /^(localhost|127\.0\.0\.1)(:|\/|$)/i.test(value);
    value = `${isLocal ? "http" : "https"}://${value}`;
  }
  value = value.replace(/\/+$/, "");
  value = value.replace(/\/api(?:\/auth)?$/i, "");
  return value.replace(/\/+$/, "");
}

export function getBackendBaseUrl() {
  const cfg = typeof window !== "undefined" ? window.__PAGEWISE_CONFIG__ : null;
  const raw = cfg && typeof cfg.backendUrl === "string" ? cfg.backendUrl : "";
  return normalizeBackendBaseUrl(raw);
}

async function ensureRuntimeConfig() {
  if (typeof window === "undefined") return;
  const existing = window.__PAGEWISE_CONFIG__;
  if (existing && typeof existing.backendUrl === "string" && existing.backendUrl.trim()) {
    return;
  }
  if (!configHydrationPromise) {
    configHydrationPromise = (async () => {
      try {
        const res = await fetch("/api/public-config", { credentials: "same-origin" });
        if (!res.ok) return;
        const data = await res.json();
        if (data && typeof data === "object") {
          window.__PAGEWISE_CONFIG__ = {
            ...(window.__PAGEWISE_CONFIG__ || {}),
            backendUrl: normalizeBackendBaseUrl(data.backend_url || ""),
            appUrl: data.app_url || (window.__PAGEWISE_CONFIG__ && window.__PAGEWISE_CONFIG__.appUrl) || "/login",
          };
        }
      } catch {
        // Keep defaults gracefully
      }
    })();
  }
  await configHydrationPromise;
}

export function resolveApiUrl(url) {
  const path = String(url || "");
  if (/^https?:\/\//i.test(path)) {
    return path;
  }
  const base = getBackendBaseUrl();
  if (base && path.startsWith("/")) {
    return `${base}${path}`;
  }
  return path;
}

export function getAuthToken() {
  try {
    return (
      sessionStorage.getItem(TOKEN_STORAGE_KEY) ||
      localStorage.getItem(TOKEN_STORAGE_KEY) ||
      ""
    );
  } catch {
    return "";
  }
}

export function setAuthToken(token, rememberMe = false) {
  if (!getBackendBaseUrl() || !token) return;
  try {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    if (rememberMe) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    }
  } catch {
    // Storage unavailable
  }
}

export function clearAuthToken() {
  try {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Storage unavailable
  }
}

export async function apiFetch(url, options = {}) {
  await ensureRuntimeConfig();
  const headers = {
    ...(options.headers || {}),
  };
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const baseUrl = getBackendBaseUrl();
  const token = baseUrl ? getAuthToken() : "";
  if (token && !headers["Authorization"]) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const targetUrl = resolveApiUrl(url);
  const response = await fetch(targetUrl, {
    credentials: baseUrl ? "include" : "same-origin",
    ...options,
    headers,
  });

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    if (response.status === 401 && baseUrl) {
      clearAuthToken();
    }
    let fallbackDetail = `Request failed (${response.status}).`;
    if (response.status === 404 && !data && !baseUrl && String(url || "").startsWith("/api/")) {
      fallbackDetail =
        "API endpoint not found (404). Set BACKEND_API_URL in Vercel Environment Variables to your Render backend URL and redeploy.";
    } else if ([502, 503, 504].includes(response.status) && !(data && data.detail)) {
      fallbackDetail = `Server temporarily unavailable or restarted while processing (HTTP ${response.status}). Please retry in a moment.`;
    }
    const detail = data && data.detail ? data.detail : fallbackDetail;
    const err = new Error(detail);
    err.status = response.status;
    err.retryAfter = Number(response.headers.get("Retry-After") || 0);
    throw err;
  }

  return data;
}

export function showAlert(el, message, type = "error") {
  if (!el) return;
  el.textContent = message;
  el.className = `auth-alert auth-alert--${type}`;
  el.hidden = false;
}

export function clearAlert(el) {
  if (!el) return;
  el.hidden = true;
  el.textContent = "";
}

export function setButtonLoading(btn, loading, idleLabel, loadingLabel) {
  if (!btn) return;
  btn.disabled = loading;
  if (loading) {
    btn.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span><span>${loadingLabel}</span>`;
  } else {
    btn.textContent = idleLabel;
  }
}

export function isValidEmail(email) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(email || "").trim());
}
