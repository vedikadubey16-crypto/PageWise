/* Interactive behavior for PageWise public landing page */

const DEMO_QA_PRESETS = {
  attention: {
    question: "Why does scaled dot-product attention divide by √d_k?",
    answer:
      "For large values of d_k, dot products grow large in magnitude, pushing the softmax function into regions with extremely small gradients. Scaling by 1/√d_k counteracts this effect.",
    pages: "Page 4",
    score: "0.91",
    chunkId: "doc_attn_p4_c11",
  },
  positional: {
    question: "How does the model encode token order without recurrence?",
    answer:
      "The Transformer injects positional encodings using sine and cosine functions of different frequencies added to the input embeddings at the bottoms of the encoder and decoder stacks.",
    pages: "Page 6",
    score: "0.88",
    chunkId: "doc_attn_p6_c17",
  },
  missing: {
    question: "What quarterly revenue figures are reported in this paper?",
    answer:
      "The uploaded document does not contain sufficient information to answer this question.",
    pages: null,
    score: null,
    chunkId: null,
  },
};

function initStickyHeader() {
  const header = document.getElementById("site-header");
  if (!header) return;

  const syncHeader = () => {
    header.classList.toggle("is-scrolled", window.scrollY > 12);
  };
  syncHeader();
  window.addEventListener("scroll", syncHeader, { passive: true });
}

function initProductDropdown() {
  const trigger = document.getElementById("product-dropdown-btn");
  const menu = document.getElementById("product-dropdown-menu");
  if (!trigger || !menu) return;

  const setOpen = (open) => {
    trigger.setAttribute("aria-expanded", String(open));
    menu.classList.toggle("is-open", open);
  };

  trigger.addEventListener("click", (event) => {
    event.stopPropagation();
    const currentlyOpen = trigger.getAttribute("aria-expanded") === "true";
    setOpen(!currentlyOpen);
  });

  menu.querySelectorAll("a, button").forEach((item) => {
    item.addEventListener("click", () => setOpen(false));
  });

  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target) && event.target !== trigger) {
      setOpen(false);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      setOpen(false);
    }
  });
}

function initMobileMenu() {
  const toggleBtn = document.getElementById("mobile-menu-toggle");
  const drawer = document.getElementById("mobile-drawer");
  if (!toggleBtn || !drawer) return;

  const setOpen = (open) => {
    toggleBtn.setAttribute("aria-expanded", String(open));
    drawer.classList.toggle("is-open", open);
    drawer.setAttribute("aria-hidden", String(!open));
  };

  toggleBtn.addEventListener("click", () => {
    const isOpen = toggleBtn.getAttribute("aria-expanded") === "true";
    setOpen(!isOpen);
  });

  drawer.querySelectorAll("a, button").forEach((el) => {
    el.addEventListener("click", () => setOpen(false));
  });

  window.addEventListener("resize", () => {
    if (window.innerWidth > 860) {
      setOpen(false);
    }
  });
}

function initScrollReveals() {
  const nodes = document.querySelectorAll("[data-reveal]");
  if (!nodes.length) return;

  if (
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    !("IntersectionObserver" in window)
  ) {
    nodes.forEach((node) => node.classList.add("is-visible"));
    return;
  }

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.12, rootMargin: "0px 0px -32px 0px" }
  );

  nodes.forEach((node) => observer.observe(node));
}

function initHeroPreviewNav() {
  const navBtns = document.querySelectorAll("[data-preview-tab]");
  const panels = document.querySelectorAll("[data-preview-panel]");
  if (!navBtns.length || !panels.length) return;

  navBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-preview-tab");
      navBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
      panels.forEach((panel) => {
        const match = panel.getAttribute("data-preview-panel") === target;
        panel.hidden = !match;
      });
    });
  });
}

function initSummaryModeToggle() {
  const buttons = document.querySelectorAll("[data-summary-mode]");
  const titleEl = document.getElementById("summary-preview-heading");
  const bodyEl = document.getElementById("summary-preview-copy");
  if (!buttons.length || !titleEl || !bodyEl) return;

  const modes = {
    complete: {
      heading: "Complete Document Summary",
      copy: "The Transformer replaces recurrent layers with multi-head self-attention, enabling parallel sequence modeling and shorter path lengths across dependencies [Page 2, Page 3].",
    },
    section: {
      heading: "Chapter / Section-wise Summary",
      copy: "Section 3.2 (Pages 3–5) introduces Scaled Dot-Product Attention and Multi-Head projections; Section 3.5 (Page 6) details sinusoidal positional encodings.",
    },
    short: {
      heading: "Short Executive Summary",
      copy: "Introduces the Transformer architecture built entirely on attention mechanisms, achieving state-of-the-art WMT translation quality with faster parallel training [Page 1, Page 8].",
    },
  };

  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.getAttribute("data-summary-mode");
      const content = modes[mode];
      if (!content) return;
      buttons.forEach((b) => b.classList.toggle("is-selected", b === btn));
      titleEl.textContent = content.heading;
      bodyEl.textContent = content.copy;
    });
  });
}

function initDemoModal() {
  const modal = document.getElementById("demo-modal");
  const openers = document.querySelectorAll("[data-open-demo]");
  const closeBtn = document.getElementById("demo-modal-close");
  if (!modal || !openers.length || !closeBtn) return;

  let lastFocused = null;

  const openModal = (triggerEl) => {
    lastFocused = triggerEl || document.activeElement;
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
    closeBtn.focus();
  };

  const closeModal = () => {
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
    if (lastFocused && typeof lastFocused.focus === "function") {
      lastFocused.focus();
    }
  };

  openers.forEach((btn) => {
    btn.addEventListener("click", (event) => {
      event.preventDefault();
      openModal(btn);
    });
  });

  closeBtn.addEventListener("click", closeModal);
  modal.addEventListener("click", (event) => {
    if (event.target === modal) {
      closeModal();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && modal.classList.contains("is-open")) {
      closeModal();
    }
  });

  // Demo step tabs
  const stepTabs = modal.querySelectorAll("[data-demo-step]");
  const stepPanels = modal.querySelectorAll("[data-demo-panel]");
  stepTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.getAttribute("data-demo-step");
      stepTabs.forEach((t) => {
        const active = t === tab;
        t.classList.toggle("is-active", active);
        t.setAttribute("aria-selected", String(active));
      });
      stepPanels.forEach((p) => {
        p.hidden = p.getAttribute("data-demo-panel") !== target;
      });
    });
  });

  // Demo interactive sample question switcher
  const presetBtns = modal.querySelectorAll("[data-qa-preset]");
  const qEl = document.getElementById("demo-qa-question");
  const aEl = document.getElementById("demo-qa-answer");
  const citeBox = document.getElementById("demo-qa-citation");
  const citePage = document.getElementById("demo-qa-page");
  const citeScore = document.getElementById("demo-qa-score");

  presetBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-qa-preset");
      const preset = DEMO_QA_PRESETS[key];
      if (!preset || !qEl || !aEl || !citeBox) return;

      presetBtns.forEach((b) => b.classList.toggle("is-selected", b === btn));
      qEl.textContent = preset.question;
      aEl.textContent = preset.answer;

      if (preset.pages) {
        citeBox.hidden = false;
        citePage.textContent = `${preset.pages} • ${preset.chunkId}`;
        citeScore.textContent = `Similarity ${preset.score}`;
      } else {
        citeBox.hidden = true;
      }
    });
  });
}

async function syncBackendPublicState() {
  const statusDot = document.getElementById("footer-api-dot");
  const statusText = document.getElementById("footer-api-text");

  try {
    const cfgRes = await fetch("/api/public-config", { cache: "no-store" });
    if (cfgRes.ok) {
      const cfg = await cfgRes.json();
      if (cfg.app_url) {
        document.querySelectorAll("[data-workspace-link]").forEach((link) => {
          link.setAttribute("href", cfg.app_url);
        });
      }
    }
  } catch {
    // Keep safe default workspace links.
  }

  try {
    const healthRes = await fetch("/api/health", { cache: "no-store" });
    if (healthRes.ok && statusDot && statusText) {
      const health = await healthRes.json();
      statusDot.classList.add("is-online");
      statusText.textContent = `API Online • ${health.embedding_model || "all-MiniLM-L6-v2"}`;
    }
  } catch {
    if (statusText) {
      statusText.textContent = "API Ready on Local Backend";
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initStickyHeader();
  initProductDropdown();
  initMobileMenu();
  initScrollReveals();
  initHeroPreviewNav();
  initSummaryModeToggle();
  initDemoModal();
  syncBackendPublicState();
});
