const STRINGS = { zh: null, en: null };
let LANG = localStorage.getItem("deeplecture-language") || "zh";

function t(key, args) {
  const pack = STRINGS[LANG] || {};
  const fallback = STRINGS.en || {};
  let text = pack[key] || fallback[key] || key;
  if (args) {
    Object.entries(args).forEach(([name, value]) => {
      text = text.replaceAll(`{${name}}`, value ?? "");
    });
  }
  return text;
}

function localizeError(detail) {
  const raw = typeof detail === "string" ? detail : JSON.stringify(detail);
  const first = raw.split("\n")[0];
  const rest = raw.split("\n").slice(1).join("\n");
  const known = (STRINGS[LANG] && STRINGS[LANG][first]) || (STRINGS.en && STRINGS.en[first]);
  if (!known) return raw;
  return t(first) + (rest ? `\n${rest}` : "");
}

function jobText(job) {
  if (job.message_key === "status.downloading") {
    const args = job.message_args || {};
    const bits = [];
    if (args.percent) bits.push(`${args.percent}%`);
    if (args.size) bits.push(args.size);
    if (args.speed) bits.push(args.speed);
    if (args.eta) bits.push(t("status.eta", { eta: args.eta }));
    return t("status.downloading", { detail: bits.join(" · ") });
  }
  if (job.message_key) return t(job.message_key, job.message_args || {});
  return job.message || "";
}

async function loadLocale(lang) {
  LANG = lang === "en" ? "en" : "zh";
  localStorage.setItem("deeplecture-language", LANG);
  document.documentElement.lang = LANG === "zh" ? "zh-CN" : "en";
  if (!STRINGS.en) STRINGS.en = await fetch("/static/locales/en.json?v=6").then((response) => response.json());
  if (!STRINGS[LANG]) STRINGS[LANG] = await fetch(`/static/locales/${LANG}.json?v=6`).then((response) => response.json());
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const value = t(el.dataset.i18n);
    if (el.dataset.i18nAttr === "placeholder") el.placeholder = value;
    else el.textContent = value;
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    el.placeholder = t(el.dataset.i18nPlaceholder);
  });
  const select = document.getElementById("lang");
  if (select) select.value = LANG;
  if (document.body.dataset.title) document.title = t(document.body.dataset.title);
}

function bindLanguage() {
  const select = document.getElementById("lang");
  if (!select || select.dataset.bound) return;
  select.dataset.bound = "1";
  select.value = LANG;
  select.addEventListener("change", async () => {
    await loadLocale(select.value);
    try {
      await api("/api/settings", { method: "POST", body: { ui_language: LANG } });
    } catch (_err) {
      /* 语言仍留在本机 */
    }
    if (typeof window.onLanguage === "function") window.onLanguage();
  });
}

async function api(path, options = {}) {
  const opts = { headers: {}, ...options };
  if (opts.body && typeof opts.body !== "string" && !(opts.body instanceof FormData)) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.body);
  }
  const response = await fetch(path, opts);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const data = await response.json();
      detail = data.detail || detail;
    } catch (_err) {
      /* 保留状态文本 */
    }
    throw new Error(localizeError(typeof detail === "string" ? detail : JSON.stringify(detail)));
  }
  if (response.status === 204) return null;
  const type = response.headers.get("content-type") || "";
  if (type.includes("application/json")) return response.json();
  return response;
}

function progressBar(job) {
  if (!job) return `<div class="bar busy"><span></span></div>`;
  const running = !["done", "error", "awaiting_outline"].includes(job.stage);
  if (typeof job.progress === "number") {
    const width = Math.max(0, Math.min(100, job.progress));
    return `<div class="bar"><span style="width:${width}%"></span></div>`;
  }
  if (running) return `<div class="bar busy"><span></span></div>`;
  return "";
}

function fmtTime(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const minutes = Math.floor(total / 60);
  const secs = total % 60;
  return String(minutes).padStart(2, "0") + ":" + String(secs).padStart(2, "0");
}

function timeButton(t, label) {
  return `<button class="time" type="button" data-jump="${Number(t) || 0}">${label || fmtTime(t)}</button>`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
