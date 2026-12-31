/* 6-digit OTP verification interaction, countdown timer, and resend flow */

import { apiFetch, clearAlert, setAuthToken, setButtonLoading, showAlert } from "./auth-common.js";

const otpBoxes = Array.from(document.querySelectorAll(".otp-box"));
const otpForm = document.getElementById("otp-form");
const verifyBtn = document.getElementById("verify-otp-btn");
const resendBtn = document.getElementById("resend-otp-btn");
const timerText = document.getElementById("resend-countdown");
const alertBox = document.getElementById("otp-alert");
const emailDisplay = document.getElementById("otp-email-display");

let isSubmitting = false;
let cooldownSeconds = 0;
let timerHandle = null;

function resolveTargetEmail() {
  const params = new URLSearchParams(window.location.search);
  const fromQuery = (params.get("email") || "").trim();
  const fromSession = (sessionStorage.getItem("pagewise_pending_email") || "").trim();
  return fromQuery || fromSession;
}

function getOtpValue() {
  return otpBoxes.map((b) => b.value.trim()).join("");
}

function syncBoxVisuals() {
  otpBoxes.forEach((box) => {
    box.classList.toggle("is-filled", box.value.length === 1);
  });
}

function startCooldown(seconds) {
  if (timerHandle) {
    clearInterval(timerHandle);
  }
  cooldownSeconds = Math.max(0, Number(seconds) || 0);

  const renderTimer = () => {
    if (cooldownSeconds <= 0) {
      clearInterval(timerHandle);
      timerHandle = null;
      resendBtn.disabled = false;
      timerText.textContent = "Eligible now";
      return;
    }
    resendBtn.disabled = true;
    const mins = String(Math.floor(cooldownSeconds / 60)).padStart(2, "0");
    const secs = String(cooldownSeconds % 60).padStart(2, "0");
    timerText.textContent = `Resend in ${mins}:${secs}`;
    cooldownSeconds -= 1;
  };

  renderTimer();
  if (cooldownSeconds > 0) {
    timerHandle = setInterval(renderTimer, 1000);
  }
}

function initOtpInputs() {
  otpBoxes.forEach((box, index) => {
    box.addEventListener("input", (event) => {
      const digits = event.target.value.replace(/\D/g, "");
      if (!digits) {
        box.value = "";
        syncBoxVisuals();
        return;
      }

      if (digits.length > 1) {
        // Distribute pasted or autofilled digits across boxes
        digits.split("").slice(0, otpBoxes.length - index).forEach((ch, offset) => {
          otpBoxes[index + offset].value = ch;
        });
        const nextFocus = Math.min(otpBoxes.length - 1, index + digits.length);
        otpBoxes[nextFocus].focus();
      } else {
        box.value = digits;
        if (index < otpBoxes.length - 1) {
          otpBoxes[index + 1].focus();
        }
      }
      syncBoxVisuals();
    });

    box.addEventListener("keydown", (event) => {
      if (event.key === "Backspace") {
        if (box.value === "" && index > 0) {
          otpBoxes[index - 1].value = "";
          otpBoxes[index - 1].focus();
          syncBoxVisuals();
          event.preventDefault();
        }
      } else if (event.key === "ArrowLeft" && index > 0) {
        otpBoxes[index - 1].focus();
        event.preventDefault();
      } else if (event.key === "ArrowRight" && index < otpBoxes.length - 1) {
        otpBoxes[index + 1].focus();
        event.preventDefault();
      }
    });

    box.addEventListener("paste", (event) => {
      const text = (event.clipboardData || window.clipboardData).getData("text");
      const digits = text.replace(/\D/g, "").slice(0, 6);
      if (!digits) return;
      event.preventDefault();
      otpBoxes.forEach((b, i) => {
        b.value = digits[i] || "";
      });
      syncBoxVisuals();
      const focusIdx = Math.min(5, Math.max(0, digits.length - 1));
      otpBoxes[focusIdx].focus();
    });
  });
}

async function handleVerify(event) {
  event.preventDefault();
  if (isSubmitting) return;
  clearAlert(alertBox);

  const email = resolveTargetEmail();
  if (!email) {
    showAlert(alertBox, "Missing email context. Please return to Login and sign up again.");
    return;
  }

  const code = getOtpValue();
  if (!/^\d{6}$/.test(code)) {
    showAlert(alertBox, "Please enter all 6 digits of your verification code.");
    const firstEmpty = otpBoxes.find((b) => !b.value);
    (firstEmpty || otpBoxes[0]).focus();
    return;
  }

  isSubmitting = true;
  setButtonLoading(verifyBtn, true, "Verify & Continue", "Verifying...");

  try {
    const rememberMe = sessionStorage.getItem("pagewise_remember_me") === "true";
    const res = await apiFetch("/api/auth/verify-otp", {
      method: "POST",
      body: JSON.stringify({ email, otp: code, remember_me: rememberMe }),
    });

    if (res.access_token) {
      setAuthToken(res.access_token, rememberMe);
    }
    sessionStorage.removeItem("pagewise_pending_email");
    sessionStorage.removeItem("pagewise_otp_cooldown");
    showAlert(alertBox, res.message || "Verified! Redirecting to dashboard...", "success");
    setTimeout(() => {
      window.location.href = "/dashboard";
    }, 450);
  } catch (err) {
    showAlert(alertBox, err.message || "Verification failed. Please check the code.");
    setButtonLoading(verifyBtn, false, "Verify & Continue", "Verifying...");
    isSubmitting = false;
  }
}

async function handleResend() {
  clearAlert(alertBox);
  const email = resolveTargetEmail();
  if (!email) {
    showAlert(alertBox, "Missing email address. Please return to Login.");
    return;
  }

  resendBtn.disabled = true;
  try {
    const res = await apiFetch("/api/auth/resend-otp", {
      method: "POST",
      body: JSON.stringify({ email, purpose: "register" }),
    });
    showAlert(alertBox, res.message || "A new verification code has been sent.", "info");
    startCooldown(res.resend_cooldown_seconds || 60);
    otpBoxes.forEach((b) => {
      b.value = "";
    });
    syncBoxVisuals();
    otpBoxes[0]?.focus();
  } catch (err) {
    showAlert(alertBox, err.message || "Unable to resend OTP.");
    if (err.retryAfter > 0) {
      startCooldown(err.retryAfter);
    } else {
      resendBtn.disabled = false;
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const email = resolveTargetEmail();
  if (emailDisplay) {
    emailDisplay.textContent = email || "your email address";
  }
  if (!email) {
    showAlert(
      alertBox,
      "No pending registration email found. Return to Login to sign in or create an account.",
      "info"
    );
  }

  initOtpInputs();
  otpBoxes[0]?.focus();

  const initialCooldown = Number(sessionStorage.getItem("pagewise_otp_cooldown") || "60");
  startCooldown(email ? initialCooldown : 0);

  otpForm?.addEventListener("submit", handleVerify);
  resendBtn?.addEventListener("click", handleResend);
});
