/* Login, Sign Up, and Forgot Password behavior for /login */

import {
  apiFetch,
  clearAlert,
  clearAuthToken,
  getAuthToken,
  getBackendBaseUrl,
  isValidEmail,
  setAuthToken,
  setButtonLoading,
  showAlert,
} from "./auth-common.js";

const tabLogin = document.getElementById("tab-login");
const tabSignup = document.getElementById("tab-signup");
const panelLogin = document.getElementById("panel-login");
const panelSignup = document.getElementById("panel-signup");
const panelForgot = document.getElementById("panel-forgot");
const authTabsContainer = document.getElementById("auth-tabs");
const alertBox = document.getElementById("auth-alert");

function switchTab(mode) {
  clearAlert(alertBox);
  panelForgot.hidden = true;
  authTabsContainer.hidden = false;

  const isLogin = mode === "login";
  tabLogin.classList.toggle("is-active", isLogin);
  tabLogin.setAttribute("aria-selected", String(isLogin));
  tabSignup.classList.toggle("is-active", !isLogin);
  tabSignup.setAttribute("aria-selected", String(!isLogin));

  panelLogin.hidden = !isLogin;
  panelSignup.hidden = isLogin;
}

function showForgotPanel() {
  clearAlert(alertBox);
  authTabsContainer.hidden = true;
  panelLogin.hidden = true;
  panelSignup.hidden = true;
  panelForgot.hidden = false;
}

function initPasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-toggle-password");
      const input = document.getElementById(targetId);
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      btn.setAttribute("aria-pressed", String(show));
    });
  });
}

async function initAuthProviders() {
  const googleSection = document.getElementById("google-auth-section");
  if (!googleSection) return;
  try {
    const providers = await apiFetch("/api/auth/providers");
    googleSection.hidden = !providers.google_enabled;
  } catch {
    googleSection.hidden = true;
  }
}

function initLoginForm() {
  const form = document.getElementById("login-form");
  const submitBtn = document.getElementById("login-submit-btn");
  if (!form) return;

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearAlert(alertBox);

    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;
    const rememberMe = document.getElementById("login-remember").checked;

    if (!isValidEmail(email)) {
      showAlert(alertBox, "Please enter a valid email address.");
      return;
    }
    if (!password) {
      showAlert(alertBox, "Please enter your password.");
      return;
    }

    setButtonLoading(submitBtn, true, "Sign In", "Signing in...");
    try {
      const res = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password, remember_me: rememberMe }),
      });

      if (res.requires_otp) {
        sessionStorage.setItem("pagewise_pending_email", res.email || email);
        sessionStorage.setItem("pagewise_remember_me", String(rememberMe));
        sessionStorage.setItem(
          "pagewise_otp_cooldown",
          String(res.resend_cooldown_seconds || 60)
        );
        window.location.href = `/verify-otp?email=${encodeURIComponent(res.email || email)}`;
        return;
      }

      if (res.access_token) {
        setAuthToken(res.access_token, rememberMe);
      }
      showAlert(alertBox, "Signed in successfully. Opening dashboard...", "success");
      window.location.href = "/dashboard";
    } catch (err) {
      showAlert(alertBox, err.message || "Unable to sign in.");
      setButtonLoading(submitBtn, false, "Sign In", "Signing in...");
    }
  });
}

function initSignupForm() {
  const form = document.getElementById("signup-form");
  const submitBtn = document.getElementById("signup-submit-btn");
  if (!form) return;

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearAlert(alertBox);

    const fullName = document.getElementById("signup-name").value.trim();
    const email = document.getElementById("signup-email").value.trim();
    const password = document.getElementById("signup-password").value;
    const confirmPassword = document.getElementById("signup-confirm").value;

    if (fullName.length < 2) {
      showAlert(alertBox, "Please enter your full name (at least 2 characters).");
      return;
    }
    if (!isValidEmail(email)) {
      showAlert(alertBox, "Please enter a valid email address.");
      return;
    }
    if (password.length < 8) {
      showAlert(alertBox, "Password must be at least 8 characters long.");
      return;
    }
    if (password !== confirmPassword) {
      showAlert(alertBox, "Passwords do not match.");
      return;
    }

    setButtonLoading(submitBtn, true, "Create Account", "Creating account...");
    try {
      const res = await apiFetch("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          full_name: fullName,
          email,
          password,
          confirm_password: confirmPassword,
        }),
      });

      sessionStorage.setItem("pagewise_pending_email", res.email || email);
      sessionStorage.setItem("pagewise_remember_me", "false");
      sessionStorage.setItem(
        "pagewise_otp_cooldown",
        String(res.resend_cooldown_seconds || 60)
      );
      window.location.href = `/verify-otp?email=${encodeURIComponent(res.email || email)}`;
    } catch (err) {
      showAlert(alertBox, err.message || "Registration failed.");
      setButtonLoading(submitBtn, false, "Create Account", "Creating account...");
    }
  });
}

function initForgotForms() {
  const requestForm = document.getElementById("forgot-request-form");
  const requestBtn = document.getElementById("forgot-send-btn");
  const resetForm = document.getElementById("forgot-reset-form");
  const resetBtn = document.getElementById("forgot-reset-btn");
  let resetEmail = "";

  if (requestForm) {
    requestForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      clearAlert(alertBox);
      const email = document.getElementById("forgot-email").value.trim();
      if (!isValidEmail(email)) {
        showAlert(alertBox, "Please enter a valid email address.");
        return;
      }

      setButtonLoading(requestBtn, true, "Send Reset Code", "Sending code...");
      try {
        const res = await apiFetch("/api/auth/forgot-password", {
          method: "POST",
          body: JSON.stringify({ email }),
        });
        resetEmail = email;
        showAlert(alertBox, res.message, "info");
        requestForm.hidden = true;
        resetForm.hidden = false;
      } catch (err) {
        showAlert(alertBox, err.message);
      } finally {
        setButtonLoading(requestBtn, false, "Send Reset Code", "Sending code...");
      }
    });
  }

  if (resetForm) {
    resetForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      clearAlert(alertBox);
      const otp = document.getElementById("reset-otp").value.trim();
      const newPassword = document.getElementById("reset-password").value;
      const confirmPassword = document.getElementById("reset-confirm").value;

      if (!/^\d{6}$/.test(otp)) {
        showAlert(alertBox, "Enter the 6-digit verification code.");
        return;
      }
      if (newPassword.length < 8 || newPassword !== confirmPassword) {
        showAlert(alertBox, "Passwords must be at least 8 characters and match.");
        return;
      }

      setButtonLoading(resetBtn, true, "Update Password", "Updating...");
      try {
        const res = await apiFetch("/api/auth/reset-password", {
          method: "POST",
          body: JSON.stringify({
            email: resetEmail,
            otp,
            new_password: newPassword,
            confirm_password: confirmPassword,
          }),
        });
        resetForm.hidden = true;
        requestForm.hidden = false;
        switchTab("login");
        showAlert(alertBox, res.message, "success");
      } catch (err) {
        showAlert(alertBox, err.message);
      } finally {
        setButtonLoading(resetBtn, false, "Update Password", "Updating...");
      }
    });
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  if (getBackendBaseUrl() && getAuthToken()) {
    try {
      await apiFetch("/api/auth/me");
      window.location.replace("/dashboard");
      return;
    } catch {
      clearAuthToken();
    }
  }

  tabLogin?.addEventListener("click", () => switchTab("login"));
  tabSignup?.addEventListener("click", () => switchTab("signup"));

  document.getElementById("switch-to-signup")?.addEventListener("click", () => switchTab("signup"));
  document.getElementById("switch-to-login")?.addEventListener("click", () => switchTab("login"));
  document.getElementById("open-forgot-btn")?.addEventListener("click", showForgotPanel);
  document.getElementById("back-from-forgot")?.addEventListener("click", () => switchTab("login"));

  const params = new URLSearchParams(window.location.search);
  if (params.get("mode") === "signup") {
    switchTab("signup");
  }

  initPasswordToggles();
  initAuthProviders();
  initLoginForm();
  initSignupForm();
  initForgotForms();
});
