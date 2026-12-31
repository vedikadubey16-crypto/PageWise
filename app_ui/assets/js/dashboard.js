/* Protected PageWise Dashboard logic: auth guard, sidebar nav, upload, library, and AI tools */

import { apiFetch, clearAuthToken } from "./auth-common.js";
import { initQuizModule } from "./quiz.js?v=20261217";

let quizController = null;

const state = {
  user: null,
  documents: [],
  recentActivity: [],
  learningActivities: [],
  activityFilter: "all",
  selectedActivityId: null,
  stats: null,
  activeView: "dashboard",
  activeDocId: null,
  searchQuery: "",
  statusFilter: "all",
};

const els = {
  sidebar: document.getElementById("dash-sidebar"),
  overlay: document.getElementById("sidebar-overlay"),
  mobileTrigger: document.getElementById("mobile-sidebar-trigger"),
  sidebarClose: document.getElementById("sidebar-close-btn"),
  navButtons: Array.from(document.querySelectorAll("[data-dash-view]")),
  views: Array.from(document.querySelectorAll("[data-view-panel]")),
  searchInput: document.getElementById("dash-search-input"),
  statusFilter: document.getElementById("doc-status-filter"),
  notifBtn: document.getElementById("notif-btn"),
  notifPopover: document.getElementById("notif-popover"),
  notifList: document.getElementById("notif-list"),
  uploadInput: document.getElementById("pdf-file-input"),
  uploadBtns: Array.from(document.querySelectorAll("[data-trigger-upload]")),
  uploadCard: document.getElementById("upload-progress-card"),
  uploadStatusText: document.getElementById("upload-status-text"),
  uploadFill: document.getElementById("upload-progress-fill"),
  logoutBtn: document.getElementById("logout-btn"),
};

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = String(text ?? "");
  return div.innerHTML;
}

function initials(fullName) {
  const parts = String(fullName || "S").trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function formatDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    return "";
  }
}

function formatDateTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

function formatBytes(bytes) {
  const b = Number(bytes || 0);
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
  return `${(b / (1024 * 1024)).toFixed(2)} MB`;
}

function setMobileSidebar(open) {
  els.sidebar?.classList.toggle("is-open", open);
  els.overlay?.classList.toggle("is-open", open);
}

const VALID_VIEWS = new Set(["dashboard", "documents", "summary", "chat", "quiz", "activity", "settings"]);

function syncUrlState(viewName, activityId = null, { replace = false } = {}) {
  try {
    const url = new URL(window.location.href);
    if (!viewName || viewName === "dashboard") {
      url.searchParams.delete("view");
      url.searchParams.delete("activity_id");
    } else {
      url.searchParams.set("view", viewName);
      if (viewName === "activity" && activityId) {
        url.searchParams.set("activity_id", activityId);
      } else {
        url.searchParams.delete("activity_id");
      }
    }
    const nextPath = `${url.pathname}${url.search}`;
    const currentPath = `${window.location.pathname}${window.location.search}`;
    if (nextPath === currentPath) return;
    const historyState = { view: viewName, activityId: activityId || null };
    if (replace) {
      window.history.replaceState(historyState, "", nextPath);
    } else {
      window.history.pushState(historyState, "", nextPath);
    }
  } catch {
    // Ignore history API restrictions in embedded environments
  }
}

function showActivityListPanel() {
  const listCard = document.getElementById("activity-list-card");
  const detailCard = document.getElementById("activity-detail-card");
  if (listCard) listCard.hidden = false;
  if (detailCard) detailCard.hidden = true;
  state.selectedActivityId = null;
}

function goBackToLearningActivity({ updateHistory = true } = {}) {
  showActivityListPanel();
  if (state.activeView !== "activity") {
    switchView("activity", { updateHistory });
    return;
  }
  if (updateHistory) {
    syncUrlState("activity", null);
  }
  loadFullLearningActivities();
}

function switchView(viewName, { preserveActivityDetail = false, updateHistory = true } = {}) {
  const targetView = VALID_VIEWS.has(viewName) ? viewName : "dashboard";
  state.activeView = targetView;
  els.navButtons.forEach((btn) => {
    btn.classList.toggle("is-active", btn.getAttribute("data-dash-view") === targetView);
  });
  els.views.forEach((panel) => {
    panel.hidden = panel.getAttribute("data-view-panel") !== targetView;
  });
  setMobileSidebar(false);

  if (updateHistory && !(targetView === "activity" && preserveActivityDetail)) {
    syncUrlState(targetView, null);
  }

  if (["summary", "chat", "quiz"].includes(targetView)) {
    syncWorkspaceSelectors();
  }
  if (targetView === "chat") {
    const chatDocId = document.getElementById("chat-doc-select")?.value;
    if (chatDocId) loadSavedChatFeed(chatDocId);
  }
  if (targetView === "activity" && !preserveActivityDetail) {
    showActivityListPanel();
    loadFullLearningActivities();
  }
  if (targetView === "quiz" && quizController) {
    quizController.onViewActivated();
  }
}

function renderUserIdentity() {
  const user = state.user;
  if (!user) return;
  const first = (user.full_name || "Student").split(/\s+/)[0];
  const ini = initials(user.full_name);

  document.getElementById("sidebar-user-avatar").textContent = ini;
  document.getElementById("sidebar-user-name").textContent = user.full_name;
  document.getElementById("sidebar-user-email").textContent = user.email;
  document.getElementById("topbar-user-avatar").textContent = ini;
  document.getElementById("topbar-user-name").textContent = user.full_name;
  document.getElementById("welcome-heading").textContent = `Welcome back, ${first}!`;
  document.getElementById("settings-account-info").textContent =
    `${user.full_name} (${user.email}) — Verified Account`;
}

function filteredDocuments() {
  return state.documents.filter((doc) => {
    const matchesSearch =
      !state.searchQuery ||
      doc.filename.toLowerCase().includes(state.searchQuery.toLowerCase());
    const matchesStatus =
      state.statusFilter === "all" ||
      (state.statusFilter === "processing"
        ? !["indexed", "failed"].includes(doc.status)
        : doc.status === state.statusFilter);
    return matchesSearch && matchesStatus;
  });
}

const STATUS_LABELS = {
  pending: "Processing",
  extracting: "Extracting text",
  chunking: "Chunking",
  embedding: "Generating embeddings",
  indexed: "Indexed",
  failed: "Failed",
};

function statusBadgeHtml(status) {
  if (status === "indexed") {
    return '<span class="status-badge status-badge--indexed">Indexed</span>';
  }
  if (status === "failed") {
    return '<span class="status-badge status-badge--failed">Failed</span>';
  }
  const label = STATUS_LABELS[status] || status;
  return `<span class="status-badge status-badge--processing">${escapeHtml(label)}</span>`;
}

function renderDocumentLists() {
  const docs = filteredDocuments();
  const containers = [
    document.getElementById("dashboard-doc-list"),
    document.getElementById("library-doc-list"),
  ];

  containers.forEach((container) => {
    if (!container) return;
    if (!docs.length) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>${state.documents.length ? "No matching documents" : "No PDFs uploaded yet"}</h3>
          <p>${
            state.documents.length
              ? "Try clearing your search or status filter."
              : "Upload your first PDF to start generating summaries, Q&A citations, and quizzes."
          }</p>
          ${
            state.documents.length
              ? ""
              : '<button type="button" class="btn btn-primary btn-sm" id="empty-upload-btn">Upload PDF</button>'
          }
        </div>
      `;
      container.querySelector("#empty-upload-btn")?.addEventListener("click", () => {
        els.uploadInput?.click();
      });
      return;
    }

    container.innerHTML = docs
      .map(
        (doc) => `
      <div class="doc-row">
        <div class="doc-row-main">
          <div class="doc-row-icon" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
              <path d="M14 2v6h6" />
            </svg>
          </div>
          <div style="min-width:0;">
            <div class="doc-row-title">${escapeHtml(doc.filename)}</div>
            <div class="doc-row-meta">
              ${formatDate(doc.uploaded_at)} • ${doc.page_count || 0} pages • ${doc.chunk_count || 0} chunks • ${formatBytes(doc.file_size_bytes)}
            </div>
          </div>
        </div>
        <div class="doc-row-actions">
          ${statusBadgeHtml(doc.status)}
          ${
            doc.status !== "indexed"
              ? `<button type="button" class="btn btn-secondary btn-sm" data-retry-doc="${escapeHtml(doc.document_id)}">Retry</button>`
              : ""
          }
          <button type="button" class="btn btn-secondary btn-sm" data-open-doc="${escapeHtml(doc.document_id)}" ${
          doc.status === "indexed" ? "" : "disabled"
        }>Open</button>
          <button type="button" class="btn-danger-ghost" data-delete-doc="${escapeHtml(doc.document_id)}">Delete</button>
        </div>
      </div>
    `
      )
      .join("");

    container.querySelectorAll("[data-open-doc]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeDocId = btn.getAttribute("data-open-doc");
        switchView("summary");
      });
    });

    container.querySelectorAll("[data-retry-doc]").forEach((btn) => {
      btn.addEventListener("click", () => handleRetryDocument(btn.getAttribute("data-retry-doc")));
    });

    container.querySelectorAll("[data-delete-doc]").forEach((btn) => {
      btn.addEventListener("click", () => handleDeleteDocument(btn.getAttribute("data-delete-doc")));
    });
  });
}

function activityBadgeClass(activityType) {
  const t = String(activityType || "").toLowerCase();
  if (t.includes("quiz")) return "activity-type-badge activity-type-badge--quiz";
  if (t.includes("summary")) return "activity-type-badge activity-type-badge--summary";
  if (t.includes("chat")) return "activity-type-badge activity-type-badge--chat";
  return "activity-type-badge activity-type-badge--upload";
}

function renderActivityRowHtml(act) {
  const title = act.title || act.document_name || "Learning Activity";
  const docLabel = act.document_name ? `Document: ${escapeHtml(act.document_name)}` : "";
  const when = formatDateTime(act.timestamp);
  const detailText = act.detail ? escapeHtml(act.detail) : "";
  const metaParts = [docLabel, when, detailText].filter(Boolean);
  const isAvailable = act.can_open !== false;
  const openLabel = isAvailable ? "Open &rarr;" : "Unavailable";

  return `
    <button
      type="button"
      class="activity-item ${isAvailable ? "" : "activity-item--unavailable"}"
      data-activity-id="${escapeHtml(act.activity_id)}"
      aria-label="Open ${escapeHtml(act.activity_type)}: ${escapeHtml(title)}"
    >
      <div class="activity-item-main">
        <div class="activity-title-row">
          <span class="activity-title">${escapeHtml(title)}</span>
          <span class="${activityBadgeClass(act.activity_type)}">${escapeHtml(act.activity_type)}</span>
        </div>
        <div class="activity-meta">${metaParts.join(" • ")}</div>
      </div>
      <div class="activity-item-side">
        ${act.score_display ? `<span class="activity-score-pill">${escapeHtml(act.score_display)}</span>` : ""}
        <span class="activity-open-hint">${openLabel}</span>
      </div>
    </button>
  `;
}

function bindActivityRowClicks(container) {
  if (!container) return;
  container.querySelectorAll("[data-activity-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const actId = btn.getAttribute("data-activity-id");
      if (actId) openActivityDetail(actId);
    });
  });
}

function renderRecentActivity() {
  const dashList = document.getElementById("dashboard-activity-list");
  if (dashList) {
    const items = state.recentActivity.slice(0, 5);
    if (!items.length) {
      dashList.innerHTML = `
        <div class="empty-state">
          <h3>No activity yet</h3>
          <p>Recent uploads, summaries, quizzes, and Q&amp;A sessions appear here automatically.</p>
        </div>
      `;
    } else {
      dashList.innerHTML = items.map(renderActivityRowHtml).join("");
      bindActivityRowClicks(dashList);
    }
  }

  renderFullActivityList();

  if (els.notifList) {
    els.notifList.innerHTML = state.recentActivity.length
      ? state.recentActivity
          .slice(0, 4)
          .map(
            (a) =>
              `<button type="button" data-notif-activity-id="${escapeHtml(a.activity_id)}" style="display:block; width:100%; text-align:left; background:none; border:0; border-bottom:1px solid #f1f5f9; padding:8px 4px; font-size:0.82rem; cursor:pointer;"><strong>${escapeHtml(a.activity_type)}</strong>: ${escapeHtml(a.title || a.document_name)}</button>`
          )
          .join("")
      : '<div style="font-size:0.82rem; color:#64748b;">No new notifications yet.</div>';

    els.notifList.querySelectorAll("[data-notif-activity-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-notif-activity-id");
        if (els.notifPopover) els.notifPopover.hidden = true;
        els.notifBtn?.setAttribute("aria-expanded", "false");
        if (id) openActivityDetail(id);
      });
    });
  }
}

function renderFullActivityList() {
  const fullList = document.getElementById("full-activity-list");
  if (!fullList) return;

  const source = state.learningActivities.length ? state.learningActivities : state.recentActivity;
  const filtered = source.filter((item) => {
    if (state.activityFilter === "all") return true;
    if (state.activityFilter === "Quiz") {
      return String(item.activity_type || "").startsWith("Quiz");
    }
    return item.activity_type === state.activityFilter;
  });

  if (!filtered.length) {
    fullList.innerHTML = `
      <div class="empty-state">
        <h3>${source.length ? "No matching activities" : "No learning activity yet"}</h3>
        <p>${
          source.length
            ? "Try selecting a different activity type filter."
            : "Complete a quiz, generate a PDF summary, or chat with a document to build your learning history."
        }</p>
      </div>
    `;
    return;
  }

  fullList.innerHTML = filtered.map(renderActivityRowHtml).join("");
  bindActivityRowClicks(fullList);
}

async function loadFullLearningActivities() {
  const fullList = document.getElementById("full-activity-list");
  if (fullList && !state.learningActivities.length && !state.recentActivity.length) {
    fullList.innerHTML = '<div class="activity-loading-box">Loading your learning activities...</div>';
  }
  try {
    const items = await apiFetch("/api/dashboard/activities?limit=50");
    state.learningActivities = Array.isArray(items) ? items : [];
    renderFullActivityList();
  } catch (err) {
    if (fullList) {
      fullList.innerHTML = `
        <div class="empty-state">
          <h3>Unable to load activities</h3>
          <p>${escapeHtml(err.message || "Please try refreshing the page.")}</p>
        </div>
      `;
    }
  }
}

function renderQuizReviewDetail(results) {
  const topicRows = (results.topic_performance || [])
    .map(
      (tp) => `
      <tr>
        <td>${escapeHtml(tp.topic)}</td>
        <td>${tp.questions_attempted}</td>
        <td>${tp.correct_answers}</td>
        <td>${tp.incorrect_answers}</td>
        <td>${Number(tp.accuracy_percentage || 0).toFixed(0)}%</td>
      </tr>`
    )
    .join("");

  const weakHtml = (results.weak_topics || []).length
    ? `<div class="quiz-alert quiz-alert--error" style="margin:16px 0;">
        <strong>Recommended Revision Topics:</strong>
        <ul style="margin:6px 0 0 18px; padding:0;">
          ${results.weak_topics.map((w) => `<li>${escapeHtml(w.recommendation)}</li>`).join("")}
        </ul>
      </div>`
    : `<div class="quiz-alert quiz-alert--info" style="margin:16px 0;">Strong performance across all topics in this quiz.</div>`;

  const reviewHtml = (results.question_reviews || [])
    .map((item, idx) => {
      const optionsHtml = (item.options || []).length
        ? `<div class="activity-option-list">
            ${item.options
              .map((opt) => {
                const isCorrectOpt = opt === item.correct_answer;
                const isUserOpt = opt === item.user_answer;
                let cls = "activity-option-pill";
                let tag = "";
                if (isCorrectOpt) {
                  cls += " activity-option-pill--correct";
                  tag = isUserOpt ? " (Your answer • Correct)" : " (Correct answer)";
                } else if (isUserOpt) {
                  cls += " activity-option-pill--wrong";
                  tag = " (Your answer)";
                }
                return `<div class="${cls}">${escapeHtml(opt)}${escapeHtml(tag)}</div>`;
              })
              .join("")}
          </div>`
        : "";

      return `
        <div class="review-card ${item.is_correct ? "review-card--correct" : "review-card--incorrect"}">
          <div class="quiz-badges" style="margin-bottom:8px;">
            <span class="quiz-badge">${escapeHtml(item.topic)}</span>
            <span class="quiz-badge ${item.is_correct ? "" : "quiz-badge--neutral"}">${item.is_correct ? "Correct" : "Incorrect"}</span>
            ${item.page_number ? `<span class="quiz-badge quiz-badge--neutral">Page ${item.page_number}</span>` : ""}
          </div>
          <div style="font-weight:700; color:#0f172a; margin-bottom:6px;">Q${idx + 1}. ${escapeHtml(item.question_text)}</div>
          ${optionsHtml}
          <div style="font-size:0.85rem; margin-bottom:4px;">Selected Answer: <strong>${escapeHtml(item.user_answer || "Not answered")}</strong></div>
          <div style="font-size:0.85rem; margin-bottom:8px; color:#047857;">Correct Answer: <strong>${escapeHtml(item.correct_answer)}</strong></div>
          <div style="font-size:0.84rem; color:#475569; line-height:1.5;">${escapeHtml(item.explanation)}</div>
        </div>`;
    })
    .join("");

  return `
    <div class="activity-detail-header">
      <div>
        <h2 class="activity-detail-title">${escapeHtml(results.title)}</h2>
        <p class="activity-detail-sub">${escapeHtml(results.document_name)} • Submitted ${formatDateTime(results.submitted_at)}</p>
      </div>
    </div>
    <div class="quiz-score-grid">
      <div class="stat-tile"><div class="stat-label">Total Score</div><div class="stat-value">${results.score} / ${results.total_questions}</div></div>
      <div class="stat-tile"><div class="stat-label">Correct</div><div class="stat-value">${results.correct_answers}</div></div>
      <div class="stat-tile"><div class="stat-label">Incorrect</div><div class="stat-value">${results.incorrect_answers}</div></div>
      <div class="stat-tile"><div class="stat-label">Percentage</div><div class="stat-value">${Number(results.percentage || 0).toFixed(0)}%</div></div>
    </div>
    ${
      topicRows
        ? `<h3 style="font-size:0.95rem; margin:0 0 8px;">Topic-Wise Performance</h3>
           <table class="topic-table">
             <thead><tr><th>Topic</th><th>Attempted</th><th>Correct</th><th>Incorrect</th><th>Accuracy</th></tr></thead>
             <tbody>${topicRows}</tbody>
           </table>`
        : ""
    }
    ${weakHtml}
    <h3 style="font-size:0.95rem; margin:18px 0 10px;">Questions &amp; Answers</h3>
    ${reviewHtml}
  `;
}

function renderSummaryActivityDetail(detail) {
  const s = detail.summary;
  const pages = (s.pages_covered || []).length ? `Pages ${s.pages_covered.join(", ")}` : "All indexed pages";
  const sectionsHtml = (s.sections || []).length
    ? `<div style="margin-top:16px;">
        <h3 style="font-size:0.95rem; margin:0 0 8px;">Section Breakdown</h3>
        ${s.sections
          .map(
            (sec) => `
            <div class="activity-section-card">
              <h4>${escapeHtml(sec.title)} ${sec.page_range ? `<span style="font-weight:500; color:#64748b;">(${escapeHtml(sec.page_range)})</span>` : ""}</h4>
              <div style="font-size:0.88rem; color:#334155; white-space:pre-wrap; line-height:1.55;">${escapeHtml(sec.summary)}</div>
            </div>`
          )
          .join("")}
      </div>`
    : "";

  return `
    <div class="activity-detail-header">
      <div>
        <h2 class="activity-detail-title">${escapeHtml(detail.activity.title || s.document_name)}</h2>
        <p class="activity-detail-sub">
          ${escapeHtml(s.document_name)} • ${escapeHtml(pages)} • ${s.chunks_processed} chunks in ${s.batches_processed} batches
        </p>
      </div>
    </div>
    <div class="workspace-output-box" style="margin-top:0;">${escapeHtml(s.content)}</div>
    ${sectionsHtml}
  `;
}

function renderChatActivityDetail(detail) {
  const msgs = detail.chat_messages || [];
  const doc = detail.document;
  const feedHtml = msgs.length
    ? msgs
        .map((m) => {
          if (m.role === "user") {
            return `<div class="chat-msg chat-msg--user">${escapeHtml(m.content)}</div>`;
          }
          const pages = [...new Set((m.sources || []).map((s) => `Page ${s.page_number}`))];
          const citeText = pages.length ? `\n\nSources: ${pages.join(", ")}` : "";
          return `<div class="chat-msg chat-msg--assistant">${escapeHtml(m.content + citeText)}</div>`;
        })
        .join("")
    : `<div class="empty-state"><h3>No saved messages</h3><p>${escapeHtml(detail.message || "This conversation has no persisted messages yet.")}</p></div>`;

  const canContinue = doc && doc.status === "indexed";
  return `
    <div class="activity-detail-header">
      <div>
        <h2 class="activity-detail-title">${escapeHtml(detail.activity.title || detail.activity.document_name)}</h2>
        <p class="activity-detail-sub">Preserved Q&amp;A conversation (${msgs.length} messages)</p>
      </div>
      ${
        canContinue
          ? `<button type="button" class="btn btn-primary btn-sm" id="activity-continue-chat-btn">Continue Conversation</button>`
          : ""
      }
    </div>
    <div class="chat-history-feed" style="max-height:520px;">${feedHtml}</div>
  `;
}

async function openActivityDetail(activityId, { updateHistory = true } = {}) {
  if (!activityId) return;
  if (state.activeView !== "activity") {
    switchView("activity", { preserveActivityDetail: true, updateHistory: false });
  }
  if (updateHistory) {
    syncUrlState("activity", activityId);
  }
  const listCard = document.getElementById("activity-list-card");
  const detailCard = document.getElementById("activity-detail-card");
  const detailBody = document.getElementById("activity-detail-body");
  const detailBadges = document.getElementById("activity-detail-badges");
  if (!detailCard || !detailBody || !listCard) return;

  state.selectedActivityId = activityId;
  listCard.hidden = true;
  detailCard.hidden = false;
  if (detailBadges) detailBadges.innerHTML = "";
  detailBody.innerHTML = '<div class="activity-loading-box">Loading saved activity...</div>';

  try {
    const detail = await apiFetch(`/api/dashboard/activities/${encodeURIComponent(activityId)}`);
    const act = detail.activity;

    if (detailBadges) {
      detailBadges.innerHTML = `
        <span class="${activityBadgeClass(act.activity_type)}">${escapeHtml(act.activity_type)}</span>
        <span class="quiz-badge quiz-badge--neutral">${escapeHtml(formatDateTime(act.timestamp))}</span>
        ${act.score_display ? `<span class="activity-score-pill">${escapeHtml(act.score_display)}</span>` : ""}
      `;
    }

    if (!detail.available || detail.kind === "unavailable") {
      detailBody.innerHTML = `
        <div class="empty-state">
          <h3>Activity Unavailable</h3>
          <p>${escapeHtml(detail.message || "This learning activity is no longer available.")}</p>
          <button type="button" class="btn btn-secondary btn-sm" id="activity-unavail-back-btn">Back to Learning Activity</button>
        </div>
      `;
      detailBody.querySelector("#activity-unavail-back-btn")?.addEventListener("click", () => goBackToLearningActivity());
      return;
    }

    if (detail.kind === "quiz_results" && detail.quiz_results) {
      detailBody.innerHTML = renderQuizReviewDetail(detail.quiz_results);
      return;
    }

    if (detail.kind === "quiz_pending" && detail.quiz_public) {
      const q = detail.quiz_public;
      detailBody.innerHTML = `
        <div class="activity-detail-header">
          <div>
            <h2 class="activity-detail-title">${escapeHtml(q.title)}</h2>
            <p class="activity-detail-sub">${escapeHtml(q.document_name)} • ${q.total_questions} questions • ${escapeHtml(q.difficulty)} difficulty</p>
          </div>
          <button type="button" class="btn btn-primary btn-sm" id="activity-resume-quiz-btn">Resume This Quiz</button>
        </div>
        <div class="empty-state" style="text-align:left;">
          <h3>Quiz In Progress</h3>
          <p style="margin-bottom:0;">This quiz has been generated from your PDF and has not been submitted yet. Click <strong>Resume This Quiz</strong> to continue without generating a new quiz.</p>
        </div>
      `;
      detailBody.querySelector("#activity-resume-quiz-btn")?.addEventListener("click", () => {
        state.activeDocId = q.document_id;
        switchView("quiz");
        quizController?.resumeQuiz(q);
      });
      return;
    }

    if (detail.kind === "summary" && detail.summary) {
      detailBody.innerHTML = renderSummaryActivityDetail(detail);
      return;
    }

    if (detail.kind === "chat") {
      detailBody.innerHTML = renderChatActivityDetail(detail);
      detailBody.querySelector("#activity-continue-chat-btn")?.addEventListener("click", () => {
        state.activeDocId = act.document_id;
        switchView("chat");
      });
      return;
    }

    if (detail.kind === "document" && detail.document) {
      const d = detail.document;
      const indexed = d.status === "indexed";
      detailBody.innerHTML = `
        <div class="activity-detail-header">
          <div>
            <h2 class="activity-detail-title">${escapeHtml(d.filename)}</h2>
            <p class="activity-detail-sub">${d.page_count || 0} pages • ${d.chunk_count || 0} chunks • ${formatBytes(d.file_size_bytes)} • Uploaded ${formatDateTime(d.uploaded_at)}</p>
          </div>
          ${statusBadgeHtml(d.status)}
        </div>
        ${
          indexed
            ? `<div style="display:flex; flex-wrap:wrap; gap:10px;">
                <button type="button" class="btn btn-secondary btn-sm" id="act-doc-summary">Open AI Summary</button>
                <button type="button" class="btn btn-secondary btn-sm" id="act-doc-chat">Open Chat</button>
                <button type="button" class="btn btn-primary btn-sm" id="act-doc-quiz">Take Quiz</button>
              </div>`
            : `<p class="activity-detail-sub">Status: ${escapeHtml(d.status_message || d.status)}</p>`
        }
      `;
      detailBody.querySelector("#act-doc-summary")?.addEventListener("click", () => {
        state.activeDocId = d.document_id;
        switchView("summary");
      });
      detailBody.querySelector("#act-doc-chat")?.addEventListener("click", () => {
        state.activeDocId = d.document_id;
        switchView("chat");
      });
      detailBody.querySelector("#act-doc-quiz")?.addEventListener("click", () => {
        state.activeDocId = d.document_id;
        switchView("quiz");
      });
    }
  } catch (err) {
    detailBody.innerHTML = `
      <div class="empty-state">
        <h3>Unable to open activity</h3>
        <p>${escapeHtml(err.message || "Please return to Learning Activity and try again.")}</p>
        <button type="button" class="btn btn-secondary btn-sm" id="activity-err-back-btn">Back to Learning Activity</button>
      </div>
    `;
    detailBody.querySelector("#activity-err-back-btn")?.addEventListener("click", () => goBackToLearningActivity());
  }
}

function renderProgressSection() {
  const container = document.getElementById("progress-container");
  if (!container || !state.stats) return;

  if (state.stats.documents_count === 0) {
    container.innerHTML = `
      <div class="empty-state">
        <h3>Start building your study library</h3>
        <p>Upload your first PDF to track processed pages, AI summaries, and questions answered.</p>
        <button type="button" class="btn btn-primary btn-sm" id="progress-upload-btn">Upload Your First PDF</button>
      </div>
    `;
    container.querySelector("#progress-upload-btn")?.addEventListener("click", () => {
      els.uploadInput?.click();
    });
    return;
  }

  container.innerHTML = `
    <div class="stats-grid">
      <div class="stat-tile">
        <div class="stat-label">Documents Indexed</div>
        <div class="stat-value">${state.stats.indexed_documents}</div>
      </div>
      <div class="stat-tile">
        <div class="stat-label">Pages Processed</div>
        <div class="stat-value">${state.stats.total_pages}</div>
      </div>
      <div class="stat-tile">
        <div class="stat-label">AI Summaries</div>
        <div class="stat-value">${state.stats.summaries_generated}</div>
      </div>
      <div class="stat-tile">
        <div class="stat-label">Questions Asked</div>
        <div class="stat-value">${state.stats.questions_asked}</div>
      </div>
    </div>
  `;
}

function syncWorkspaceSelectors() {
  const indexedDocs = state.documents.filter((d) => d.status === "indexed");
  if (!state.activeDocId && indexedDocs.length) {
    state.activeDocId = indexedDocs[0].document_id;
  }
  ["summary-doc-select", "chat-doc-select", "quiz-doc-select"].forEach((id) => {
    const sel = document.getElementById(id);
    if (!sel) return;
    if (!indexedDocs.length) {
      sel.innerHTML = '<option value="">Upload and index a PDF first</option>';
      return;
    }
    sel.innerHTML = indexedDocs
      .map((d) => `<option value="${escapeHtml(d.document_id)}">${escapeHtml(d.filename)}</option>`)
      .join("");
    if (state.activeDocId && indexedDocs.some((d) => d.document_id === state.activeDocId)) {
      sel.value = state.activeDocId;
    }
  });
}

async function refreshOverview() {
  try {
    const data = await apiFetch("/api/dashboard/overview");
    state.user = data.user;
    state.documents = data.documents || [];
    state.recentActivity = data.recent_activity || [];
    state.learningActivities = data.recent_activity || [];
    state.stats = data.stats;

    renderUserIdentity();
    renderDocumentLists();
    renderRecentActivity();
    renderProgressSection();
    syncWorkspaceSelectors();
  } catch (err) {
    if (err.status === 401) {
      window.location.href = "/login";
    }
  }
}

async function pollDocumentUntilDone(created, displayName) {
  const pctMap = {
    pending: "20%",
    extracting: "40%",
    chunking: "60%",
    embedding: "85%",
    indexed: "100%",
  };

  let current = created;
  const pollStartedAt = Date.now();
  const maxPollMs = 240000;
  let consecutivePollErrors = 0;

  while (!["indexed", "failed"].includes(current.status)) {
    const fallbackLabel = STATUS_LABELS[current.status] || "Processing";
    els.uploadStatusText.textContent =
      current.status_message || `${fallbackLabel}: ${displayName}...`;
    els.uploadFill.style.width = pctMap[current.status] || "35%";
    if (Date.now() - pollStartedAt > maxPollMs) {
      throw new Error(
        `Indexing stalled at "${current.status_message || current.status}". Please retry or re-upload the PDF.`
      );
    }
    const waitMs = consecutivePollErrors > 0 ? 2000 : 800;
    await new Promise((r) => setTimeout(r, waitMs));
    try {
      current = await apiFetch(`/api/dashboard/documents/${created.document_id}/status`);
      consecutivePollErrors = 0;
    } catch (pollErr) {
      consecutivePollErrors += 1;
      const isTransientProxy = [502, 503, 504].includes(pollErr.status);
      if (consecutivePollErrors >= (isTransientProxy ? 5 : 3)) {
        throw pollErr;
      }
    }
  }

  if (current.status === "indexed") {
    els.uploadFill.style.width = "100%";
    els.uploadStatusText.textContent = `Indexed ${current.filename} (${current.page_count} pages, ${current.chunk_count} chunks).`;
    state.activeDocId = current.document_id;
    setTimeout(() => {
      els.uploadCard.hidden = true;
    }, 2500);
  } else {
    els.uploadStatusText.textContent = `Failed: ${current.error_detail || current.status_message || "Could not process PDF."}`;
  }

  await refreshOverview();
  return current;
}

async function handlePdfUpload(file) {
  if (!file) return;
  if (!String(file.name || "").toLowerCase().endsWith(".pdf")) {
    els.uploadCard.hidden = false;
    els.uploadStatusText.textContent = "Upload error: Only PDF files (.pdf) are supported.";
    els.uploadFill.style.width = "0%";
    els.uploadInput.value = "";
    return;
  }

  els.uploadCard.hidden = false;
  els.uploadStatusText.textContent = `Uploading ${file.name}...`;
  els.uploadFill.style.width = "15%";

  const VERCEL_SAFE_DIRECT_BYTES = 3.5 * 1024 * 1024;
  const preferDirectStorage = file.size > VERCEL_SAFE_DIRECT_BYTES;

  try {
    let created = null;
    let shouldUseMultipart = !preferDirectStorage;

    if (preferDirectStorage) {
      try {
        const init = await apiFetch("/api/dashboard/documents/upload-url", {
          method: "POST",
          body: JSON.stringify({
            filename: file.name,
            file_size_bytes: file.size,
          }),
        });
        els.uploadStatusText.textContent = `Transferring ${file.name} directly to storage...`;
        els.uploadFill.style.width = "30%";

        const putRes = await fetch(init.signed_url, {
          method: init.method || "PUT",
          headers: {
            "Content-Type": "application/pdf",
            "x-upsert": "true",
          },
          body: file,
        });
        if (!putRes.ok) {
          throw new Error(`Direct storage upload failed (${putRes.status}).`);
        }

        els.uploadStatusText.textContent = `Indexing ${file.name} (extracting, chunking, embedding)...`;
        els.uploadFill.style.width = "55%";
        created = await apiFetch("/api/dashboard/documents/process-storage", {
          method: "POST",
          body: JSON.stringify({
            document_id: init.document_id,
            filename: file.name,
            storage_path: init.storage_path,
            file_size_bytes: file.size,
            process_async: true,
          }),
        });
      } catch (directErr) {
        if (directErr && (directErr.status === 501 || directErr.status === 503)) {
          if (file.size > 4.2 * 1024 * 1024 && !["localhost", "127.0.0.1"].includes(window.location.hostname)) {
            throw new Error(
              "PDFs over 4 MB on Vercel require direct-to-storage upload via Supabase Storage (configure SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)."
            );
          }
          shouldUseMultipart = true;
        } else {
          throw directErr;
        }
      }
    }

    if (shouldUseMultipart) {
      const formData = new FormData();
      formData.append("file", file);
      created = await apiFetch("/api/dashboard/documents/upload?process_async=true", {
        method: "POST",
        body: formData,
      });
    }

    await pollDocumentUntilDone(created, file.name);
  } catch (err) {
    els.uploadStatusText.textContent = `Upload error: ${err.message}`;
  } finally {
    els.uploadInput.value = "";
  }
}

async function handleRetryDocument(documentId) {
  if (!documentId) return;
  const existing = state.documents.find((d) => d.document_id === documentId);
  const label = existing ? existing.filename : "PDF";

  els.uploadCard.hidden = false;
  els.uploadStatusText.textContent = `Retrying indexing for ${label}...`;
  els.uploadFill.style.width = "20%";

  try {
    const queued = await apiFetch(
      `/api/dashboard/documents/${encodeURIComponent(documentId)}/retry?process_async=true`,
      { method: "POST" }
    );
    await pollDocumentUntilDone(queued, label);
  } catch (err) {
    els.uploadStatusText.textContent = `Retry error: ${err.message}`;
  }
}

async function handleDeleteDocument(documentId) {
  if (!documentId) return;
  try {
    await apiFetch(`/api/dashboard/documents/${documentId}`, { method: "DELETE" });
    if (state.activeDocId === documentId) {
      state.activeDocId = null;
    }
    await refreshOverview();
  } catch (err) {
    alert(err.message || "Could not delete document.");
  }
}

let chatBubbleFadeTimer = null;
let chatBubbleHideTimer = null;

function clearChatBubbleTimers() {
  if (chatBubbleFadeTimer) {
    clearTimeout(chatBubbleFadeTimer);
    chatBubbleFadeTimer = null;
  }
  if (chatBubbleHideTimer) {
    clearTimeout(chatBubbleHideTimer);
    chatBubbleHideTimer = null;
  }
}

function setChatMascotState(nextState, statusLabel = null) {
  const companion = document.getElementById("chat-mascot-companion");
  const statusText = document.getElementById("chat-mascot-status-text");
  const bubble = document.getElementById("chat-answer-bubble");
  if (!companion) return;

  clearChatBubbleTimers();
  companion.setAttribute("data-mascot-state", nextState);

  if (statusText) {
    if (statusLabel) {
      statusText.textContent = statusLabel;
    } else if (nextState === "thinking") {
      statusText.textContent = "Thinking...";
    } else if (nextState === "ready") {
      statusText.textContent = "Answer ready";
    } else if (nextState === "error") {
      statusText.textContent = "Request failed";
    } else {
      statusText.textContent = "Ready to help";
    }
  }

  if (bubble) {
    bubble.classList.remove("is-visible", "is-fading");
    if (nextState === "ready") {
      bubble.hidden = false;
      requestAnimationFrame(() => {
        bubble.classList.add("is-visible");
      });
      // Keep the message bubble visible briefly after API success, then fade out naturally
      chatBubbleFadeTimer = setTimeout(() => {
        bubble.classList.remove("is-visible");
        bubble.classList.add("is-fading");
        chatBubbleHideTimer = setTimeout(() => {
          bubble.hidden = true;
          bubble.classList.remove("is-fading");
          if (companion.getAttribute("data-mascot-state") === "ready") {
            companion.setAttribute("data-mascot-state", "idle");
            if (statusText) statusText.textContent = "Ready to help";
          }
        }, 480);
      }, 3600);
    } else {
      bubble.hidden = true;
    }
  }
}

async function loadSavedChatFeed(docId) {
  const feed = document.getElementById("dashboard-chat-feed");
  if (!feed) return;
  setChatMascotState("idle");
  if (!docId) {
    feed.innerHTML = "";
    return;
  }
  try {
    const res = await apiFetch(`/api/dashboard/chat/${encodeURIComponent(docId)}/history`);
    const msgs = res.messages || [];
    feed.innerHTML = msgs
      .map((m) => {
        if (m.role === "user") {
          return `<div class="chat-msg chat-msg--user">${escapeHtml(m.content)}</div>`;
        }
        const pages = [...new Set((m.sources || []).map((s) => `Page ${s.page_number}`))];
        const citeText = pages.length ? `\n\nSources: ${pages.join(", ")}` : "";
        return `<div class="chat-msg chat-msg--assistant">${escapeHtml(m.content + citeText)}</div>`;
      })
      .join("");
    feed.scrollTop = feed.scrollHeight;
  } catch {
    feed.innerHTML = "";
  }
}

function initWorkspaceTools() {
  // Summary tool
  document.getElementById("run-summary-btn")?.addEventListener("click", async () => {
    const docId = document.getElementById("summary-doc-select").value;
    const summaryType = document.getElementById("summary-type-select").value;
    const out = document.getElementById("summary-output");
    if (!docId) return;
    out.hidden = false;
    out.textContent = "Generating RAG summary across document batches...";
    try {
      const res = await apiFetch("/api/dashboard/summary", {
        method: "POST",
        body: JSON.stringify({ document_id: docId, summary_type: summaryType }),
      });
      out.textContent = res.content;
      await refreshOverview();
    } catch (err) {
      out.textContent = `Unable to generate summary: ${err.message}`;
    }
  });

  // Chat tool
  document.getElementById("chat-doc-select")?.addEventListener("change", (e) => {
    state.activeDocId = e.target.value;
    loadSavedChatFeed(e.target.value);
  });

  document.getElementById("dashboard-chat-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const docId = document.getElementById("chat-doc-select").value;
    const input = document.getElementById("dashboard-chat-input");
    const submitBtn = document.getElementById("dashboard-chat-submit");
    const feed = document.getElementById("dashboard-chat-feed");
    const question = input.value.trim();
    if (!docId || !question) return;

    input.value = "";
    feed.innerHTML += `<div class="chat-msg chat-msg--user">${escapeHtml(question)}</div>`;

    const thinkingNode = document.createElement("div");
    thinkingNode.className = "chat-msg chat-msg--thinking";
    thinkingNode.innerHTML =
      '<span class="chat-violet-spinner" aria-hidden="true"></span><span>Finding relevant passages in your PDF...</span>';
    feed.appendChild(thinkingNode);
    feed.scrollTop = feed.scrollHeight;

    setChatMascotState("thinking");
    if (submitBtn) submitBtn.disabled = true;

    try {
      const res = await apiFetch("/api/dashboard/chat", {
        method: "POST",
        body: JSON.stringify({ document_id: docId, question }),
      });
      thinkingNode.remove();
      const pages = (res.sources || []).map((s) => `Page ${s.page_number}`);
      const citeText = pages.length ? `\n\nSources: ${[...new Set(pages)].join(", ")}` : "";
      feed.innerHTML += `<div class="chat-msg chat-msg--assistant">${escapeHtml(res.answer + citeText)}</div>`;
      feed.scrollTop = feed.scrollHeight;
      setChatMascotState("ready");
      await refreshOverview();
    } catch (err) {
      thinkingNode.remove();
      feed.innerHTML += `<div class="chat-msg chat-msg--assistant">Error: ${escapeHtml(err.message)}</div>`;
      feed.scrollTop = feed.scrollHeight;
      setChatMascotState("error", "Unable to answer");
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}

function restoreRouteFromLocation() {
  const params = new URLSearchParams(window.location.search);
  const rawView = params.get("view") || "dashboard";
  const activityId = params.get("activity_id");
  const targetView = VALID_VIEWS.has(rawView) ? rawView : "dashboard";

  if (targetView === "activity" && activityId) {
    openActivityDetail(activityId, { updateHistory: false });
    return;
  }
  switchView(targetView, { updateHistory: false });
}

document.addEventListener("DOMContentLoaded", async () => {
  await refreshOverview();

  document.getElementById("activity-back-btn")?.addEventListener("click", () => goBackToLearningActivity());
  document.getElementById("activity-type-filter")?.addEventListener("change", (e) => {
    state.activityFilter = e.target.value;
    renderFullActivityList();
  });

  els.mobileTrigger?.addEventListener("click", () => setMobileSidebar(true));
  els.sidebarClose?.addEventListener("click", () => setMobileSidebar(false));
  els.overlay?.addEventListener("click", () => setMobileSidebar(false));

  els.navButtons.forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.getAttribute("data-dash-view")));
  });

  document.querySelectorAll("[data-open-feature]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.getAttribute("data-open-feature")));
  });

  els.searchInput?.addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderDocumentLists();
  });

  els.statusFilter?.addEventListener("change", (e) => {
    state.statusFilter = e.target.value;
    renderDocumentLists();
  });

  els.notifBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    const isHidden = els.notifPopover.hidden;
    els.notifPopover.hidden = !isHidden;
    els.notifBtn.setAttribute("aria-expanded", String(isHidden));
  });

  document.addEventListener("click", (e) => {
    if (els.notifPopover && !els.notifPopover.contains(e.target) && e.target !== els.notifBtn) {
      els.notifPopover.hidden = true;
      els.notifBtn?.setAttribute("aria-expanded", "false");
    }
  });

  els.uploadBtns.forEach((btn) => {
    btn.addEventListener("click", () => els.uploadInput?.click());
  });
  els.uploadInput?.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) handlePdfUpload(file);
  });

  els.logoutBtn?.addEventListener("click", async () => {
    try {
      await apiFetch("/api/auth/logout", { method: "POST" });
    } finally {
      clearAuthToken();
      window.location.href = "/login";
    }
  });

  initWorkspaceTools();
  quizController = initQuizModule({ onActivityUpdate: refreshOverview });

  window.addEventListener("popstate", () => {
    restoreRouteFromLocation();
  });
  restoreRouteFromLocation();
});
