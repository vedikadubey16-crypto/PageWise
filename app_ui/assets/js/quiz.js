/* Interactive Quiz Generation, Player, Submission Confirmation, and Learning Analytics */

import { apiFetch } from "./auth-common.js";

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = String(text ?? "");
  return div.innerHTML;
}

export function initQuizModule({ onActivityUpdate } = {}) {
  const docSelect = document.getElementById("quiz-doc-select");
  const modeSelect = document.getElementById("quiz-mode-select");
  const countWrap = document.getElementById("quiz-practice-count-wrap");
  const countSelect = document.getElementById("quiz-practice-count");
  const topicWrap = document.getElementById("quiz-topic-wrap");
  const topicSelect = document.getElementById("quiz-topic-select");
  const customTopicInput = document.getElementById("quiz-custom-topic");
  const loadTopicsBtn = document.getElementById("quiz-load-topics-btn");
  const diffSelect = document.getElementById("quiz-difficulty-select");
  const formatSelect = document.getElementById("quiz-format-select");
  const generateBtn = document.getElementById("quiz-generate-btn");

  const alertEl = document.getElementById("quiz-alert");
  const setupCard = document.getElementById("quiz-setup-card");
  const playerCard = document.getElementById("quiz-player-card");
  const resultsCard = document.getElementById("quiz-results-card");
  const analyticsBox = document.getElementById("quiz-analytics-panel");

  const confirmModal = document.getElementById("quiz-confirm-modal");
  const confirmSummary = document.getElementById("quiz-confirm-summary");
  const confirmCancel = document.getElementById("quiz-confirm-cancel");
  const confirmSubmit = document.getElementById("quiz-confirm-submit");

  if (!docSelect || !modeSelect || !generateBtn) {
    return { onViewActivated: () => {} };
  }

  const qState = {
    activeQuiz: null,
    currentIndex: 0,
    answers: {},
    isGenerating: false,
    isSubmitting: false,
  };

  function showQuizAlert(message, type = "error") {
    alertEl.textContent = message;
    alertEl.className = `quiz-alert quiz-alert--${type}`;
    alertEl.hidden = false;
  }

  function clearQuizAlert() {
    alertEl.hidden = true;
    alertEl.textContent = "";
  }

  function syncModeFields() {
    const mode = modeSelect.value;
    topicWrap.hidden = mode !== "topic_wise";
    countWrap.hidden = mode !== "practice";
    if (mode === "topic_wise" && docSelect.value && topicSelect.options.length <= 1) {
      loadTopicsForDocument();
    }
  }

  async function loadTopicsForDocument() {
    const docId = docSelect.value;
    if (!docId) return;
    clearQuizAlert();
    loadTopicsBtn.disabled = true;
    loadTopicsBtn.textContent = "Loading...";
    try {
      const res = await apiFetch(`/api/quiz/topics/${encodeURIComponent(docId)}`);
      const topics = res.topics || [];
      topicSelect.innerHTML = topics.length
        ? topics.map((t) => `<option value="${escapeHtml(t)}">${escapeHtml(t)}</option>`).join("")
        : '<option value="">No topics detected — enter custom topic</option>';
    } catch (err) {
      showQuizAlert(err.message || "Could not extract topics from this PDF.");
    } finally {
      loadTopicsBtn.disabled = false;
      loadTopicsBtn.textContent = "Refresh Topics";
    }
  }

  async function loadAnalytics() {
    if (!analyticsBox) return;
    try {
      const data = await apiFetch("/api/quiz/analytics");
      if (!data.total_quizzes_taken) {
        analyticsBox.innerHTML = `
          <div class="empty-state">
            <h3>No quiz analytics yet</h3>
            <p>Complete your first PDF quiz to unlock topic-wise accuracy and revision insights.</p>
          </div>
        `;
        return;
      }

      const weakHtml = data.weak_topics.length
        ? `<div class="quiz-alert quiz-alert--warn" style="margin-top:12px;">
            <strong>Recommended Revision:</strong>
            <ul style="margin:6px 0 0 18px; padding:0;">
              ${data.weak_topics.map((w) => `<li>${escapeHtml(w.recommendation)}</li>`).join("")}
            </ul>
          </div>`
        : `<div class="quiz-alert quiz-alert--info" style="margin-top:12px;">Great work — all tested topics are at or above 70% accuracy.</div>`;

      const topicRows = data.topic_performance
        .map(
          (tp) => `
          <tr>
            <td><strong>${escapeHtml(tp.topic)}</strong></td>
            <td>${tp.correct_answers}/${tp.questions_attempted}</td>
            <td>
              <span class="accuracy-bar-track">
                <span class="accuracy-bar-fill ${tp.is_weak_topic ? "accuracy-bar-fill--weak" : ""}" style="width:${tp.accuracy_percentage}%;"></span>
              </span>
              <strong>${tp.accuracy_percentage.toFixed(0)}%</strong>
            </td>
          </tr>`
        )
        .join("");

      const recentHtml = (data.recent_quizzes || [])
        .filter((q) => q.status === "submitted")
        .slice(0, 5)
        .map(
          (q) => `
          <div class="activity-item">
            <div style="min-width:0;">
              <div class="activity-title">${escapeHtml(q.title)}</div>
              <div class="activity-meta">${q.score}/${q.total_questions} (${Number(q.percentage || 0).toFixed(0)}%) • ${escapeHtml(q.difficulty)}</div>
            </div>
            <button type="button" class="btn btn-secondary btn-sm" data-view-quiz-results="${escapeHtml(q.quiz_id)}">Results</button>
          </div>`
        )
        .join("");

      analyticsBox.innerHTML = `
        <div class="quiz-score-grid" style="grid-template-columns: repeat(3, minmax(0, 1fr));">
          <div class="stat-tile">
            <div class="stat-label">Quizzes Taken</div>
            <div class="stat-value">${data.total_quizzes_taken}</div>
          </div>
          <div class="stat-tile">
            <div class="stat-label">Questions Answered</div>
            <div class="stat-value">${data.total_questions_answered}</div>
          </div>
          <div class="stat-tile">
            <div class="stat-label">Overall Accuracy</div>
            <div class="stat-value">${data.overall_accuracy_percentage.toFixed(0)}%</div>
          </div>
        </div>
        <table class="topic-table">
          <thead>
            <tr><th>Topic</th><th>Correct</th><th>Accuracy</th></tr>
          </thead>
          <tbody>${topicRows}</tbody>
        </table>
        ${weakHtml}
        ${recentHtml ? `<div style="margin-top:16px;"><h3 style="font-size:0.88rem; margin:0 0 8px;">Recent Quizzes</h3><div class="activity-list">${recentHtml}</div></div>` : ""}
      `;

      analyticsBox.querySelectorAll("[data-view-quiz-results]").forEach((btn) => {
        btn.addEventListener("click", () => openQuizResults(btn.getAttribute("data-view-quiz-results")));
      });
    } catch {
      // Ignore transient analytics fetch error.
    }
  }

  function renderActiveQuestion() {
    const quiz = qState.activeQuiz;
    if (!quiz) return;

    const total = quiz.questions.length;
    const idx = qState.currentIndex;
    const q = quiz.questions[idx];
    const answeredCount = Object.keys(qState.answers).length;
    const pct = Math.round(((idx + 1) / total) * 100);

    document.getElementById("quiz-active-title").textContent = quiz.title;
    document.getElementById("quiz-active-badges").innerHTML = `
      <span class="quiz-badge">${escapeHtml(quiz.document_name)}</span>
      <span class="quiz-badge quiz-badge--neutral">${escapeHtml(quiz.mode.replace("_", " "))}</span>
      <span class="quiz-badge quiz-badge--neutral">${escapeHtml(quiz.difficulty)}</span>
      <span class="quiz-badge quiz-badge--neutral">${total} Questions</span>
    `;
    document.getElementById("quiz-progress-label").textContent = `Question ${idx + 1} of ${total}`;
    document.getElementById("quiz-answered-label").textContent = `${answeredCount} of ${total} answered`;
    document.getElementById("quiz-player-progress-fill").style.width = `${pct}%`;

    const selected = qState.answers[q.question_id] || "";
    const pageBadge = q.page_number ? `<span class="quiz-badge quiz-badge--neutral">Page ${q.page_number}</span>` : "";

    document.getElementById("quiz-question-container").innerHTML = `
      <div class="quiz-question-card">
        <div class="quiz-badges">
          <span class="quiz-badge">${escapeHtml(q.topic)}</span>
          <span class="quiz-badge quiz-badge--neutral">${q.question_type === "true_false" ? "True / False" : "Multiple Choice"}</span>
          ${pageBadge}
        </div>
        <h3 class="quiz-question-text">${escapeHtml(q.question_text)}</h3>
        <div class="quiz-options-list" role="radiogroup" aria-label="Answer options">
          ${q.options
            .map((opt) => {
              const isChecked = selected === opt;
              return `
                <label class="quiz-option-card ${isChecked ? "is-selected" : ""}">
                  <input type="radio" name="quiz_opt_${escapeHtml(q.question_id)}" value="${escapeHtml(opt)}" ${isChecked ? "checked" : ""} />
                  <span>${escapeHtml(opt)}</span>
                </label>`;
            })
            .join("")}
        </div>
      </div>
    `;

    document
      .querySelectorAll(`input[name="quiz_opt_${q.question_id}"]`)
      .forEach((radio) => {
        radio.addEventListener("change", (e) => {
          qState.answers[q.question_id] = e.target.value;
          renderActiveQuestion();
        });
      });

    document.getElementById("quiz-prev-btn").disabled = idx === 0;
    document.getElementById("quiz-next-btn").disabled = idx >= total - 1;
  }

  function renderResults(results) {
    setupCard.hidden = false;
    playerCard.hidden = true;
    resultsCard.hidden = false;

    const topicRows = results.topic_performance
      .map(
        (tp) => `
        <tr>
          <td><strong>${escapeHtml(tp.topic)}</strong></td>
          <td>${tp.questions_attempted}</td>
          <td>${tp.correct_answers}</td>
          <td>${tp.incorrect_answers}</td>
          <td>
            <span class="accuracy-bar-track">
              <span class="accuracy-bar-fill ${tp.is_weak_topic ? "accuracy-bar-fill--weak" : ""}" style="width:${tp.accuracy_percentage}%;"></span>
            </span>
            <strong>${tp.accuracy_percentage.toFixed(0)}%</strong>
          </td>
        </tr>`
      )
      .join("");

    const weakHtml = results.weak_topics.length
      ? `<div class="quiz-alert quiz-alert--warn" style="margin:16px 0;">
          <strong>Topics Recommended for Revision:</strong>
          <ul style="margin:6px 0 0 18px; padding:0;">
            ${results.weak_topics.map((w) => `<li>${escapeHtml(w.recommendation)}</li>`).join("")}
          </ul>
        </div>`
      : `<div class="quiz-alert quiz-alert--info" style="margin:16px 0;">Strong performance across all topics in this quiz.</div>`;

    const reviewHtml = results.question_reviews
      .map(
        (item, idx) => `
        <div class="review-card ${item.is_correct ? "review-card--correct" : "review-card--incorrect"}">
          <div class="quiz-badges" style="margin-bottom:8px;">
            <span class="quiz-badge">${escapeHtml(item.topic)}</span>
            <span class="quiz-badge ${item.is_correct ? "" : "quiz-badge--neutral"}">${item.is_correct ? "Correct" : "Incorrect"}</span>
            ${item.page_number ? `<span class="quiz-badge quiz-badge--neutral">Page ${item.page_number}</span>` : ""}
          </div>
          <div style="font-weight:700; color:#0f172a; margin-bottom:8px;">Q${idx + 1}. ${escapeHtml(item.question_text)}</div>
          <div style="font-size:0.86rem; margin-bottom:4px;">Your answer: <strong>${escapeHtml(item.user_answer || "Not answered")}</strong></div>
          <div style="font-size:0.86rem; margin-bottom:8px; color:#047857;">Correct answer: <strong>${escapeHtml(item.correct_answer)}</strong></div>
          <div style="font-size:0.84rem; color:#475569; line-height:1.5;">${escapeHtml(item.explanation)}</div>
        </div>`
      )
      .join("");

    resultsCard.innerHTML = `
      <div class="dash-card-header">
        <div>
          <h2 class="dash-card-title">${escapeHtml(results.title)}</h2>
          <div style="font-size:0.82rem; color:#64748b;">Results &amp; PDF-Grounded Explanations</div>
        </div>
        <button type="button" class="btn btn-secondary btn-sm" id="quiz-new-btn">New Quiz</button>
      </div>
      <div class="quiz-score-grid">
        <div class="stat-tile"><div class="stat-label">Total Score</div><div class="stat-value">${results.score} / ${results.total_questions}</div></div>
        <div class="stat-tile"><div class="stat-label">Correct</div><div class="stat-value">${results.correct_answers}</div></div>
        <div class="stat-tile"><div class="stat-label">Incorrect</div><div class="stat-value">${results.incorrect_answers}</div></div>
        <div class="stat-tile"><div class="stat-label">Percentage</div><div class="stat-value">${results.percentage.toFixed(0)}%</div></div>
      </div>
      <h3 style="font-size:0.95rem; margin:0 0 8px;">Topic-Wise Performance</h3>
      <table class="topic-table">
        <thead><tr><th>Topic</th><th>Attempted</th><th>Correct</th><th>Incorrect</th><th>Accuracy</th></tr></thead>
        <tbody>${topicRows}</tbody>
      </table>
      ${weakHtml}
      <h3 style="font-size:0.95rem; margin:18px 0 10px;">Answer Review</h3>
      ${reviewHtml}
    `;

    resultsCard.querySelector("#quiz-new-btn")?.addEventListener("click", () => {
      resultsCard.hidden = true;
      setupCard.hidden = false;
    });
  }

  async function openQuizResults(quizId) {
    clearQuizAlert();
    try {
      const results = await apiFetch(`/api/quiz/${encodeURIComponent(quizId)}/results`);
      renderResults(results);
      resultsCard.scrollIntoView({ behavior: "smooth" });
    } catch (err) {
      showQuizAlert(err.message || "Could not load quiz results.");
    }
  }

  async function handleGenerate() {
    if (qState.isGenerating) return;
    clearQuizAlert();

    const docId = docSelect.value;
    if (!docId) {
      showQuizAlert("Please upload and index a PDF document first.");
      return;
    }

    const mode = modeSelect.value;
    const selectedTopic =
      mode === "topic_wise"
        ? (customTopicInput.value.trim() || topicSelect.value.trim())
        : null;
    if (mode === "topic_wise" && !selectedTopic) {
      showQuizAlert("Please select or enter a topic from the PDF for Topic-Wise Quiz.");
      return;
    }

    const payload = {
      document_id: docId,
      mode,
      difficulty: diffSelect.value,
      question_format: formatSelect.value,
      selected_topic: selectedTopic,
      question_count: mode === "practice" ? Number(countSelect.value) : null,
    };

    qState.isGenerating = true;
    generateBtn.disabled = true;
    generateBtn.textContent = "Generating Quiz...";

    try {
      const quiz = await apiFetch("/api/quiz/generate", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      qState.activeQuiz = quiz;
      qState.currentIndex = 0;
      qState.answers = {};
      setupCard.hidden = true;
      resultsCard.hidden = true;
      playerCard.hidden = false;
      renderActiveQuestion();
      if (onActivityUpdate) onActivityUpdate();
    } catch (err) {
      showQuizAlert(err.message || "Unable to generate quiz.");
    } finally {
      qState.isGenerating = false;
      generateBtn.disabled = false;
      generateBtn.textContent = "Generate Quiz";
    }
  }

  function openSubmitConfirmation() {
    clearQuizAlert();
    const quiz = qState.activeQuiz;
    if (!quiz) return;
    const total = quiz.questions.length;
    const answered = Object.keys(qState.answers).length;
    if (answered === 0) {
      showQuizAlert("Your quiz submission is empty. Please answer the questions before submitting.");
      return;
    }
    const remaining = total - answered;
    confirmSummary.textContent =
      remaining > 0
        ? `You have answered ${answered} of ${total} questions (${remaining} unanswered). Please answer all questions before submitting.`
        : `You have answered all ${total} questions. Ready to submit your quiz for grading?`;
    confirmSubmit.disabled = remaining > 0;
    confirmModal.hidden = false;
  }

  async function handleFinalSubmit() {
    if (qState.isSubmitting || !qState.activeQuiz) return;
    qState.isSubmitting = true;
    confirmSubmit.disabled = true;
    confirmSubmit.textContent = "Submitting...";

    try {
      const results = await apiFetch(
        `/api/quiz/${encodeURIComponent(qState.activeQuiz.quiz_id)}/submit`,
        {
          method: "POST",
          body: JSON.stringify({ answers: qState.answers }),
        }
      );
      confirmModal.hidden = true;
      qState.activeQuiz = null;
      renderResults(results);
      await loadAnalytics();
      if (onActivityUpdate) onActivityUpdate();
    } catch (err) {
      confirmModal.hidden = true;
      showQuizAlert(err.message || "Quiz submission failed.");
    } finally {
      qState.isSubmitting = false;
      confirmSubmit.disabled = false;
      confirmSubmit.textContent = "Confirm & Submit";
    }
  }

  modeSelect.addEventListener("change", syncModeFields);
  docSelect.addEventListener("change", () => {
    if (modeSelect.value === "topic_wise") loadTopicsForDocument();
  });
  loadTopicsBtn?.addEventListener("click", loadTopicsForDocument);
  generateBtn.addEventListener("click", handleGenerate);

  document.getElementById("quiz-prev-btn")?.addEventListener("click", () => {
    if (qState.currentIndex > 0) {
      qState.currentIndex -= 1;
      renderActiveQuestion();
    }
  });
  document.getElementById("quiz-next-btn")?.addEventListener("click", () => {
    if (qState.activeQuiz && qState.currentIndex < qState.activeQuiz.questions.length - 1) {
      qState.currentIndex += 1;
      renderActiveQuestion();
    }
  });
  document.getElementById("quiz-submit-btn")?.addEventListener("click", openSubmitConfirmation);
  document.getElementById("quiz-exit-btn")?.addEventListener("click", () => {
    playerCard.hidden = true;
    setupCard.hidden = false;
  });
  confirmCancel?.addEventListener("click", () => {
    confirmModal.hidden = true;
  });
  confirmSubmit?.addEventListener("click", handleFinalSubmit);

  return {
    onViewActivated: () => {
      syncModeFields();
      loadAnalytics();
    },
    resumeQuiz: (quizPublic) => {
      if (!quizPublic) return;
      clearQuizAlert();
      qState.activeQuiz = quizPublic;
      qState.currentIndex = 0;
      qState.answers = {};
      setupCard.hidden = true;
      resultsCard.hidden = true;
      playerCard.hidden = false;
      renderActiveQuestion();
      loadAnalytics();
    },
  };
}
