const $ = (id) => document.getElementById(id);

function showProvider(provider) {
  $("cursor-fields").classList.toggle("hidden", provider !== "cursor");
  $("openai-fields").classList.toggle("hidden", provider !== "openai");
}

async function loadSettings() {
  const settings = await api("/api/settings");
  document.querySelector(`input[name="provider"][value="${settings.provider}"]`).checked = true;
  showProvider(settings.provider);
  $("cursor-model").value = settings.cursor_model || "";
  $("cursor-key").placeholder = settings.cursor_key_set ? t("home.keySaved", { hint: settings.cursor_key_hint }) : "crsr_...";
  $("base-url").value = settings.llm_base_url || "";
  $("llm-model").value = settings.llm_model || "";
  $("vision-model").value = settings.llm_vision_model || "";
  $("embed-model").value = settings.embedding_model || "";
  $("llm-key").placeholder = settings.llm_key_set ? t("home.keySaved", { hint: settings.llm_key_hint }) : t("home.key");
  $("asr").value = settings.asr_mode;
  $("reply-lang").value = settings.response_language || "zh";
  if (settings.cookies_browser) $("browser").value = settings.cookies_browser;
  if (settings.ui_language && settings.ui_language !== LANG) await loadLocale(settings.ui_language);
  paintModelSummary();
}

function paintModelSummary() {
  const chosen = document.querySelector('input[name="provider"]:checked');
  if (!chosen) return;
  if (chosen.value === "cursor") {
    $("model-summary").textContent = `Cursor · ${$("cursor-model").value || ""}`;
  } else {
    $("model-summary").textContent = `${t("home.openai")} · ${$("llm-model").value || ""}`;
  }
}

function activeSource() {
  const selected = document.querySelector("[data-source][aria-selected='true']");
  return selected ? selected.dataset.source : "link";
}

document.querySelectorAll("[data-source]").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll("[data-source]").forEach((item) => {
      item.setAttribute("aria-selected", item === button ? "true" : "false");
    });
    const file = button.dataset.source === "file";
    $("source-link").classList.toggle("hidden", file);
    $("source-file").classList.toggle("hidden", !file);
  });
});

document.querySelectorAll('input[name="provider"]').forEach((input) => {
  input.addEventListener("change", () => {
    showProvider(input.value);
    paintModelSummary();
  });
});
$("cursor-model").addEventListener("input", paintModelSummary);
$("llm-model").addEventListener("input", paintModelSummary);

$("save-settings").addEventListener("click", async () => {
  const provider = document.querySelector('input[name="provider"]:checked').value;
  try {
    await api("/api/settings", {
      method: "POST",
      body: {
        provider,
        cursor_api_key: $("cursor-key").value,
        cursor_model: $("cursor-model").value,
        llm_base_url: $("base-url").value,
        llm_api_key: $("llm-key").value,
        llm_model: $("llm-model").value,
        llm_vision_model: $("vision-model").value,
        embedding_model: $("embed-model").value,
        asr_mode: $("asr").value,
        cookies_browser: $("browser").value,
        response_language: $("reply-lang").value,
        ui_language: LANG,
      },
    });
    $("settings-msg").textContent = t("home.saved");
    $("cursor-key").value = "";
    $("llm-key").value = "";
    paintModelSummary();
  } catch (err) {
    $("settings-msg").textContent = err.message;
  }
});

$("start").addEventListener("click", async () => {
  $("start-error").textContent = "";
  try {
    if (activeSource() === "file") {
      const chosen = $("file").files && $("file").files[0];
      if (!chosen) {
        $("start-error").textContent = t("error.bad_file");
        return;
      }
      const body = new FormData();
      body.append("file", chosen);
      body.append("cookies_browser", $("browser").value);
      await api("/api/uploads", { method: "POST", body });
      $("file").value = "";
    } else {
      if (!$("url").value.trim()) {
        $("start-error").textContent = t("error.need_url");
        return;
      }
      await api("/api/jobs", {
        method: "POST",
        body: { url: $("url").value, cookies_browser: $("browser").value },
      });
      $("url").value = "";
    }
    refresh();
  } catch (err) {
    $("start-error").textContent = err.message;
  }
});

function outlineEditor(job) {
  const outline = job.outline || { chapters: [], slides: [], knowledge_points: [] };
  const chapterFields = (outline.chapters || []).map((chapter, index) => `
    <label>${escapeHtml(t("home.chapter", { time: fmtTime(chapter.t) }))}</label>
    <input data-chapter="${index}" data-field="title" value="${escapeHtml(chapter.title)}">
  `).join("");
  const pointFields = (outline.knowledge_points || []).map((point, index) => `
    <label>${escapeHtml(t("home.point", { time: fmtTime(point.t) }))}</label>
    <input data-point="${index}" data-field="title" value="${escapeHtml(point.title)}">
  `).join("");
  return `
    <p class="muted">${escapeHtml(t("home.estimate", { left: job.calls_remaining || 0, used: job.calls_used || 0 }))}</p>
    ${chapterFields}
    ${pointFields}
    <button class="primary" type="button" data-confirm="${job.id}">${escapeHtml(t("home.confirm"))}</button>
  `;
}

function jobName(job) {
  const match = String(job.url || "").match(/BV[0-9A-Za-z]+/);
  return job.bv || (match && match[0]) || t("home.thisLesson");
}

async function refresh() {
  const [jobs, courses, due] = await Promise.all([
    api("/api/jobs"),
    api("/api/courses"),
    api("/api/review/due"),
  ]);
  $("jobs").innerHTML = jobs.length ? jobs.map((job) => `
    <article class="item" id="job-${job.id}">
      <strong>${escapeHtml(t("stage." + job.stage))}</strong>
      <span>${escapeHtml(jobText(job))}</span>
      <div class="muted">${escapeHtml(jobName(job))}</div>
      ${typeof job.progress === "number" ? "" : (job.calls_used ? `<div class="muted">${escapeHtml(t("home.calls", { n: job.calls_used }))}</div>` : "")}
      ${progressBar(job)}
      ${job.error ? `<div class="error">${escapeHtml(localizeError(job.error))}</div>` : ""}
      ${job.stage === "awaiting_outline" ? `<div class="outline"></div>` : ""}
      ${job.stage === "done" && job.bv ? `<a href="/study/${job.bv}">${escapeHtml(t("home.open"))}</a>` : ""}
    </article>
  `).join("") : `<p class="muted">${escapeHtml(t("home.noneJobs"))}</p>`;

  for (const job of jobs) {
    if (job.stage !== "awaiting_outline") continue;
    const full = await api(`/api/jobs/${job.id}`);
    const slot = document.querySelector(`#job-${job.id} .outline`);
    if (slot) slot.innerHTML = outlineEditor(full);
  }
  document.querySelectorAll("[data-confirm]").forEach((button) => {
    button.addEventListener("click", () => confirmJob(button.dataset.confirm));
  });

  $("courses").innerHTML = courses.length ? courses.map((course) => `
    <article class="item">
      <a href="/study/${course.bv}"><strong>${escapeHtml(course.title)}</strong></a>
      <div class="muted">${fmtTime(course.duration)} · ${course.ready ? escapeHtml(t("home.ready")) : escapeHtml(t("home.preparing"))}</div>
    </article>
  `).join("") : `<p class="muted">${escapeHtml(t("home.noneCourses"))}</p>`;

  $("due").innerHTML = due.length ? due.map((question) => `
    <article class="item">
      <div>${escapeHtml(question.question)}</div>
      ${(question.options || []).map((option) => `<div class="muted">${escapeHtml(option)}</div>`).join("")}
      <div class="row" style="margin-top:8px">
        <input data-answer-for="${question.id}" type="text" placeholder="${escapeHtml(t("home.answer"))}">
        <button class="ghost" type="button" data-grade="${question.id}">${escapeHtml(t("home.submit"))}</button>
      </div>
      <div id="grade-${question.id}"></div>
    </article>
  `).join("") : `<p class="muted">${escapeHtml(t("home.noneDue"))}</p>`;
  document.querySelectorAll("[data-grade]").forEach((button) => {
    button.addEventListener("click", () => gradeDue(button.dataset.grade));
  });
}

async function confirmJob(jobId) {
  const full = await api(`/api/jobs/${jobId}`);
  const outline = full.outline;
  document.querySelectorAll(`#job-${jobId} [data-chapter]`).forEach((input) => {
    outline.chapters[input.dataset.chapter][input.dataset.field] = input.value;
  });
  document.querySelectorAll(`#job-${jobId} [data-point]`).forEach((input) => {
    outline.knowledge_points[input.dataset.point][input.dataset.field] = input.value;
  });
  await api(`/api/jobs/${jobId}/confirm`, { method: "POST", body: { outline } });
  refresh();
}

async function gradeDue(questionId) {
  const answer = document.querySelector(`[data-answer-for="${questionId}"]`).value;
  const result = await api(`/api/questions/${questionId}/answer`, { method: "POST", body: { answer } });
  const slot = document.getElementById(`grade-${questionId}`);
  slot.innerHTML = `<p>${result.correct ? escapeHtml(t("home.correct")) : escapeHtml(t("home.wrong"))}。${escapeHtml(result.explain || "")}</p>
    <a href="/study/${result.bv}?t=${Math.floor(result.t)}">${escapeHtml(t("home.review"))}</a>`;
}

window.onLanguage = () => {
  paintModelSummary();
  refresh();
};
loadLocale().then(() => {
  bindLanguage();
  return loadSettings();
}).then(() => {
  refresh();
  api("/api/health").then((health) => {
    $("ffmpeg-note").classList.toggle("hidden", health.ffmpeg);
  }).catch(() => {});
});
setInterval(() => {
  const active = document.activeElement;
  if (active && active.closest && active.closest(".outline")) return;
  refresh();
}, 1500);
