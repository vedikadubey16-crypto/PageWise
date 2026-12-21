/* Shared utilities for PageWise authentication & OTP screens */

export async function apiFetch(url, options = {}) {
  const headers = {
    ...(options.headers || {}),
  };
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(url, {
    credentials: "same-origin",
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
    let fallbackDetail = `Request failed (${response.status}).`;
    if ([502, 503, 504].includes(response.status) && !(data && data.detail)) {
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
