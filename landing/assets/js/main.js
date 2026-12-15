/* Interactive behavior for PageWise public landing page */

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
  initSummaryModeToggle();
  syncBackendPublicState();
});
