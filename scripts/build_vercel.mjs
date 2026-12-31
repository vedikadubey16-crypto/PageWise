import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, "..");
const OUT_DIR = path.join(ROOT_DIR, ".vercel_dist");

function normalizeBackendUrl(raw) {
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

function resolveBackendUrl() {
  const candidates = [
    process.env.BACKEND_API_URL,
    process.env.BACKEND_URL,
    process.env.PAGEWISE_BACKEND_URL,
    process.env.RENDER_EXTERNAL_URL,
    process.env.NEXT_PUBLIC_API_URL,
    process.env.VITE_API_BASE_URL,
    process.env.API_BASE_URL,
  ];
  for (const candidate of candidates) {
    if (typeof candidate === "string" && candidate.trim()) {
      const normalized = normalizeBackendUrl(candidate);
      if (normalized) {
        return normalized;
      }
    }
  }
  return "";
}

function copyRecursive(src, dest) {
  const stat = fs.statSync(src);
  if (stat.isDirectory()) {
    fs.mkdirSync(dest, { recursive: true });
    for (const entry of fs.readdirSync(src)) {
      copyRecursive(path.join(src, entry), path.join(dest, entry));
    }
    return;
  }
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  fs.copyFileSync(src, dest);
}

function measureDir(dir) {
  let bytes = 0;
  let files = 0;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      const sub = measureDir(fullPath);
      bytes += sub.bytes;
      files += sub.files;
    } else if (entry.isFile()) {
      bytes += fs.statSync(fullPath).size;
      files += 1;
    }
  }
  return { bytes, files };
}

fs.rmSync(OUT_DIR, { recursive: true, force: true });
fs.mkdirSync(OUT_DIR, { recursive: true });

// 1. Landing HTML + assets
for (const page of ["index.html", "privacy.html", "terms.html"]) {
  copyRecursive(path.join(ROOT_DIR, "landing", page), path.join(OUT_DIR, page));
}
copyRecursive(path.join(ROOT_DIR, "landing", "assets"), path.join(OUT_DIR, "landing", "assets"));

// 2. Auth & Dashboard HTML + assets
for (const page of ["login.html", "verify-otp.html", "dashboard.html"]) {
  copyRecursive(path.join(ROOT_DIR, "app_ui", page), path.join(OUT_DIR, page));
}
copyRecursive(path.join(ROOT_DIR, "app_ui", "assets"), path.join(OUT_DIR, "app-ui", "assets"));

// 3. Non-sensitive runtime configuration from Vercel environment variables
const backendUrl = resolveBackendUrl();
const appUrl = (process.env.APP_URL || "/login").trim() || "/login";

if (!backendUrl) {
  console.warn(
    "[PageWise Vercel Build] WARNING: BACKEND_API_URL is not set; frontend will default to same-origin /api/* calls."
  );
}

const appConfig = {
  backendUrl,
  appUrl,
};
fs.writeFileSync(
  path.join(OUT_DIR, "app-config.js"),
  `window.__PAGEWISE_CONFIG__ = ${JSON.stringify(appConfig)};\n`,
  "utf8"
);

fs.mkdirSync(path.join(OUT_DIR, "api"), { recursive: true });
fs.writeFileSync(
  path.join(OUT_DIR, "api", "public-config"),
  JSON.stringify({
    app_url: appUrl,
    backend_url: backendUrl,
    app_name: "PageWise",
  }),
  "utf8"
);

const requiredOutputs = [
  "index.html",
  "privacy.html",
  "terms.html",
  "login.html",
  "verify-otp.html",
  "dashboard.html",
  "app-config.js",
  path.join("api", "public-config"),
  path.join("landing", "assets", "pagewise-landing.js"),
  path.join("landing", "assets", "pagewise-landing.css"),
  path.join("app-ui", "assets", "js", "dashboard.js"),
];
for (const rel of requiredOutputs) {
  const target = path.join(OUT_DIR, rel);
  if (!fs.existsSync(target)) {
    throw new Error(`Missing required Vercel output file: ${rel}`);
  }
}

const { bytes, files } = measureDir(OUT_DIR);
const mb = (bytes / (1024 * 1024)).toFixed(2);
console.log(
  `[PageWise Vercel Build] Built ${files} static files (${mb} MB) in .vercel_dist (backendUrl=${backendUrl || "same-origin"})`
);
