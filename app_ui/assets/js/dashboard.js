/* Protected PageWise Dashboard logic: auth guard, sidebar nav, upload, library, and AI tools */

import { apiFetch } from "./auth-common.js";
import { initQuizModule } from "./quiz.js";

let quizController = null;

const state = {
  user: null,
  documents: [],
  recentActivity: [],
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

function switchView(viewName) {
  state.activeView = viewName;
  els.navButtons.forEach((btn) => {
    btn.classList.toggle("is-active", btn.getAttribute("data-dash-view") === viewName);
  });
  els.views.forEach((panel) => {
    panel.hidden = panel.getAttribute("data-view-panel") !== viewName;
  });
  setMobileSidebar(false);

  if (["summary", "chat", "concepts", "quiz"].includes(viewName)) {
    syncWorkspaceSelectors();
  }
  if (viewName === "quiz" && quizController) {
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

function statusBadgeHtml(status) {
  if (status === "indexed") {
    return '<span class="status-badge status-badge--indexed">Ready</span>';
  }
  if (status === "failed") {
    return '<span class="status-badge status-badge--failed">Failed</span>';
  }
  return `<span class="status-badge status-badge--processing">${escapeHtml(status)}</span>`;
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
              : "Upload your first PDF to start generating summaries, Q&A citations, and key concepts."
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

    container.querySelectorAll("[data-delete-doc]").forEach((btn) => {
      btn.addEventListener("click", () => handleDeleteDocument(btn.getAttribute("data-delete-doc")));
    });
  });
}

function renderRecentActivity() {
  const lists = [
    document.getElementById("dashboard-activity-list"),
    document.getElementById("full-activity-list"),
  ];

  lists.forEach((listEl, idx) => {
    if (!listEl) return;
    const items = idx === 0 ? state.recentActivity.slice(0, 5) : state.recentActivity;
    if (!items.length) {
      listEl.innerHTML = `
        <div class="empty-state">
          <h3>No activity yet</h3>
          <p>Recent uploads, summaries, and Q&amp;A sessions appear here automatically.</p>
        </div>
      `;
      return;
    }

    listEl.innerHTML = items
      .map(
        (act) => `
      <div class="activity-item">
        <div style="min-width:0;">
          <div class="activity-title">${escapeHtml(act.activity_type)} — ${escapeHtml(act.document_name)}</div>
          <div class="activity-meta">${formatDate(act.timestamp)}${act.detail ? ` • ${escapeHtml(act.detail)}` : ""}</div>
        </div>
        ${
          state.documents.some((d) => d.document_id === act.document_id && d.status === "indexed")
            ? `<button type="button" class="btn btn-ghost btn-sm" data-act-doc="${escapeHtml(act.document_id)}">Open</button>`
            : ""
        }
      </div>
    `
      )
      .join("");

    listEl.querySelectorAll("[data-act-doc]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeDocId = btn.getAttribute("data-act-doc");
        switchView("chat");
      });
    });
  });

  if (els.notifList) {
    els.notifList.innerHTML = state.recentActivity.length
      ? state.recentActivity
          .slice(0, 4)
          .map(
            (a) =>
              `<div style="padding:7px 0; border-bottom:1px solid #f1f5f9; font-size:0.82rem;"><strong>${escapeHtml(a.activity_type)}</strong>: ${escapeHtml(a.document_name)}</div>`
          )
          .join("")
      : '<div style="font-size:0.82rem; color:#64748b;">No new notifications yet.</div>';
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
  ["summary-doc-select", "chat-doc-select", "concepts-doc-select", "quiz-doc-select"].forEach((id) => {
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

async function handlePdfUpload(file) {
  if (!file) return;
  const formData = new FormData();
  formData.append("file", file);

  els.uploadCard.hidden = false;
  els.uploadStatusText.textContent = `Uploading ${file.name}...`;
  els.uploadFill.style.width = "15%";

  try {
    const created = await apiFetch("/api/dashboard/documents/upload?process_async=true", {
      method: "POST",
      body: formData,
    });

    const pctMap = {
      pending: "20%",
      extracting: "45%",
      chunking: "65%",
      embedding: "85%",
      indexed: "100%",
    };

    let current = created;
    while (!["indexed", "failed"].includes(current.status)) {
      els.uploadStatusText.textContent = current.status_message || `Processing ${file.name}...`;
      els.uploadFill.style.width = pctMap[current.status] || "35%";
      await new Promise((r) => setTimeout(r, 600));
      current = await apiFetch(`/api/dashboard/documents/${created.document_id}/status`);
    }

    if (current.status === "indexed") {
      els.uploadFill.style.width = "100%";
      els.uploadStatusText.textContent = `Indexed ${current.filename} (${current.page_count} pages, ${current.chunk_count} chunks).`;
      state.activeDocId = current.document_id;
      setTimeout(() => {
        els.uploadCard.hidden = true;
      }, 2500);
    } else {
      els.uploadStatusText.textContent = `Failed: ${current.error_detail || "Could not process PDF."}`;
    }

    await refreshOverview();
  } catch (err) {
    els.uploadStatusText.textContent = `Upload error: ${err.message}`;
  } finally {
    els.uploadInput.value = "";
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
  document.getElementById("dashboard-chat-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const docId = document.getElementById("chat-doc-select").value;
    const input = document.getElementById("dashboard-chat-input");
    const feed = document.getElementById("dashboard-chat-feed");
    const question = input.value.trim();
    if (!docId || !question) return;

    input.value = "";
    feed.innerHTML += `<div class="chat-msg chat-msg--user">${escapeHtml(question)}</div>`;
    feed.scrollTop = feed.scrollHeight;

    try {
      const res = await apiFetch("/api/dashboard/chat", {
        method: "POST",
        body: JSON.stringify({ document_id: docId, question }),
      });
      const pages = (res.sources || []).map((s) => `Page ${s.page_number}`);
      const citeText = pages.length ? `\n\nSources: ${[...new Set(pages)].join(", ")}` : "";
      feed.innerHTML += `<div class="chat-msg chat-msg--assistant">${escapeHtml(res.answer + citeText)}</div>`;
      feed.scrollTop = feed.scrollHeight;
      await refreshOverview();
    } catch (err) {
      feed.innerHTML += `<div class="chat-msg chat-msg--assistant">Error: ${escapeHtml(err.message)}</div>`;
    }
  });

  // Concepts tool
  document.getElementById("run-concepts-btn")?.addEventListener("click", async () => {
    const docId = document.getElementById("concepts-doc-select").value;
    const out = document.getElementById("concepts-output");
    if (!docId) return;
    out.hidden = false;
    out.textContent = "Extracting key concepts and definitions...";
    try {
      const res = await apiFetch("/api/dashboard/concepts", {
        method: "POST",
        body: JSON.stringify({ document_id: docId }),
      });
      const lines = [
        `Topics: ${(res.important_topics || []).join(", ")}`,
        "",
        "Key Concepts:",
        ...(res.key_concepts || []).map((c) => `- ${c.term} (Pages ${(c.pages || []).join(", ")}): ${c.definition}`),
        "",
        "Main Takeaways:",
        ...(res.main_takeaways || []).map((t) => `- ${t}`),
      ];
      out.textContent = lines.join("\n");
      await refreshOverview();
    } catch (err) {
      out.textContent = `Unable to extract concepts: ${err.message}`;
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  await refreshOverview();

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
    await apiFetch("/api/auth/logout", { method: "POST" });
    window.location.href = "/login";
  });

  initWorkspaceTools();
  quizController = initQuizModule({ onActivityUpdate: refreshOverview });
});
