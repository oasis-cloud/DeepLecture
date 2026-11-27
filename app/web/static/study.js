const bv = location.pathname.split("/").filter(Boolean).pop();
const player = document.getElementById("player");
const panel = document.getElementById("panel");
const askPop = document.getElementById("ask-pop");
let course = null;
let tab = "manuscript";
let sessionId = null;
let pendingQuote = null;
let questions = [];
let notes = [];
let chatMessages = [];
let materialsLoaded = false;
let watchTimer = null;

function seek(t) {
  player.currentTime = Number(t) || 0;
  player.play().catch(() => {});
}

document.body.addEventListener("click", (event) => {
  const button = event.target.closest("[data-jump]");
  if (!button) return;
  seek(button.dataset.jump);
});

function syncDocks() {
  const ready = Boolean(course && course.ready);
  document.getElementById("composer").classList.toggle("hidden", tab !== "chat" || !ready);
  document.getElementById("note-form").classList.toggle("hidden", tab !== "notes" || !ready);
}

document.querySelectorAll("[data-tab]").forEach((button) => {
  button.addEventListener("click", () => {
    tab = button.dataset.tab;
    document.querySelectorAll("[data-tab]").forEach((item) => {
      item.setAttribute("aria-selected", item === button ? "true" : "false");
    });
    syncDocks();
    render();
  });
});

player.addEventListener("timeupdate", () => {
  const nodes = [...panel.querySelectorAll("[data-t]")];
  let current = null;
  nodes.forEach((node) => {
    node.classList.remove("is-current");
    if (Number(node.dataset.t) <= player.currentTime + 0.25) current = node;
  });
  if (current) current.classList.add("is-current");
});

function renderPoints() {
  const box = document.getElementById("points");
  box.innerHTML = (course.mastery || []).map((point) => `
    <button class="chip status-${point.status}" type="button" data-jump="${point.t}">
      ${escapeHtml(point.title)} · ${escapeHtml(t(point.status === "ok" ? "mastery.ok" : point.status === "unstable" ? "mastery.unstable" : "mastery.unknown"))}
    </button>
  `).join("");
}

function renderManuscript() {
  const items = course.study.manuscript || [];
  panel.innerHTML = items.map((item) => `
    <article class="block" data-t="${item.t}">
      <div>${timeButton(item.t)} <strong>${escapeHtml(item.heading || "")}</strong></div>
      <p>${escapeHtml(item.text)}</p>
    </article>
  `).join("") || `<p class="muted">${escapeHtml(t("study.noManuscript"))}</p>`;
}

function renderSlides() {
  const slides = course.study.slides || [];
  panel.innerHTML = slides.map((slide) => `
    <article class="block" data-t="${slide.t}">
      <div>${timeButton(slide.t)} <strong>${escapeHtml(slide.title)}</strong></div>
      <ul>${(slide.bullets || []).map((bullet) => `<li>${escapeHtml(bullet)}</li>`).join("")}</ul>
      <p class="muted">${escapeHtml(slide.notes || "")}</p>
    </article>
  `).join("") || `<p class="muted">${escapeHtml(t("study.noSlides"))}</p>`;
}

function renderQuiz() {
  panel.innerHTML = questions.map((question) => `
    <article class="block" data-t="${question.t}">
      <div>${timeButton(question.t)} ${escapeHtml(question.question)}</div>
      ${(question.options || []).map((option) => `<div>${escapeHtml(option)}</div>`).join("")}
      <div class="row" style="margin-top:8px">
        <input data-answer-for="${question.id}" type="text" placeholder="${escapeHtml(t("study.answerPh"))}">
        <button class="ghost" type="button" data-grade="${question.id}">${escapeHtml(t("home.submit"))}</button>
      </div>
      <div id="q-${question.id}">${question.attempted ? escapeHtml(question.explain || "") : ""}</div>
    </article>
  `).join("") || `<p class="muted">${escapeHtml(t("study.noQuiz"))}</p>`;
  panel.querySelectorAll("[data-grade]").forEach((button) => {
    button.addEventListener("click", async () => {
      const answer = panel.querySelector(`[data-answer-for="${button.dataset.grade}"]`).value;
      const result = await api(`/api/questions/${button.dataset.grade}/answer`, {
        method: "POST",
        body: { answer },
      });
      document.getElementById(`q-${button.dataset.grade}`).textContent =
        (result.correct ? t("study.right") : t("study.wrong")) + (result.explain || "");
      course.mastery = await api(`/api/courses/${bv}/mastery`);
      questions = await api(`/api/courses/${bv}/questions`);
      renderPoints();
    });
  });
}

function renderNotes() {
  panel.innerHTML = notes.map((note) => `
    <article class="block" data-t="${note.t}">
      <div>${timeButton(note.t)} <button class="ghost" type="button" data-del-note="${note.id}">${escapeHtml(t("study.delete"))}</button></div>
      ${note.quote ? `<div class="quote">${escapeHtml(note.quote)}</div>` : ""}
      <p>${escapeHtml(note.text)}</p>
    </article>
  `).join("") || `<p class="muted">${escapeHtml(t("study.noNotes"))}</p>`;
  panel.querySelectorAll("[data-del-note]").forEach((button) => {
    button.addEventListener("click", async () => {
      await api(`/api/notes/${button.dataset.delNote}`, { method: "DELETE" });
      notes = await api(`/api/courses/${bv}/notes`);
      renderNotes();
    });
  });
}

function renderChat(messages) {
  panel.innerHTML = `<div class="chat-log">${(messages || []).map((message) => `
    <div class="bubble ${message.role}">
      ${message.quote ? `<div class="quote">${escapeHtml(message.quote.text || "")}</div>` : ""}
      <div>${escapeHtml(message.content)}</div>
      ${(message.citations || []).map((cite) => timeButton(cite.t, `${fmtTime(cite.t)} ${cite.summary || ""}`)).join(" ")}
      ${message.correct === true ? `<div class="status-ok">${escapeHtml(t("study.judgeRight"))}</div>` : ""}
      ${message.correct === false ? `<div class="error">${escapeHtml(t("study.judgeWrong"))}</div>` : ""}
    </div>
  `).join("")}</div>
  <div class="row" style="margin-top:8px">
    <button class="ghost" type="button" id="explain">${escapeHtml(t("study.explain"))}</button>
    <button class="ghost" type="button" id="quiz-me">${escapeHtml(t("study.quizMe"))}</button>
  </div>
  ${pendingQuote ? `<div class="quote">${escapeHtml(t("study.willAsk", { text: pendingQuote.text }))}</div>` : ""}`;
  document.getElementById("explain").onclick = () => send("explain");
  document.getElementById("quiz-me").onclick = () => send("quiz");
}

function renderPreparing() {
  const job = course.job;
  const stage = job ? t("stage." + job.stage) : t("home.preparing");
  const detail = job ? jobText(job) : "";
  const calls = job && job.calls_used && typeof job.progress !== "number"
    ? `<div class="muted">${escapeHtml(t("home.calls", { n: job.calls_used }))}</div>`
    : "";
  const error = job && job.error ? `<div class="error">${escapeHtml(localizeError(job.error))}</div>` : "";
  panel.innerHTML = `
    <p>${escapeHtml(t("study.preparing"))}</p>
    <strong>${escapeHtml(stage)}</strong>
    <div class="muted">${escapeHtml(detail)}</div>
    ${calls}
    ${progressBar(job)}
    ${error}
    <p><a href="/">${escapeHtml(t("study.backHome"))}</a></p>
    <p class="muted">${escapeHtml(t("study.notReady"))}</p>
  `;
}

function render() {
  if (!course) return;
  if (!course.ready) {
    renderPreparing();
    return;
  }
  if (tab === "manuscript") renderManuscript();
  else if (tab === "slides") renderSlides();
  else if (tab === "quiz") renderQuiz();
  else if (tab === "notes") renderNotes();
  else renderChat(chatMessages);
}

async function ensureSession() {
  if (!sessionId) {
    const session = await api("/api/tutor/sessions", { method: "POST", body: { scope: "course", bv } });
    sessionId = session.id;
  }
  return sessionId;
}

async function send(mode) {
  const input = document.getElementById("chat-input");
  const content = input.value;
  await ensureSession();
  const session = await api(`/api/tutor/sessions/${sessionId}/messages`, {
    method: "POST",
    body: { content, mode, t: player.currentTime || 0, quote: pendingQuote },
  });
  input.value = "";
  pendingQuote = null;
  chatMessages = session.messages;
  renderChat(chatMessages);
}

document.getElementById("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  send("chat").catch((err) => alert(err.message));
});

document.getElementById("save-note").addEventListener("click", async () => {
  const text = document.getElementById("note-text").value.trim();
  if (!text) return;
  await api(`/api/courses/${bv}/notes`, {
    method: "POST",
    body: { t: player.currentTime || 0, text },
  });
  document.getElementById("note-text").value = "";
  notes = await api(`/api/courses/${bv}/notes`);
  renderNotes();
});

document.addEventListener("mouseup", () => {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || !panel.contains(selection.anchorNode)) {
    askPop.style.display = "none";
    return;
  }
  const block = selection.anchorNode.parentElement.closest("[data-t]");
  if (!block) {
    askPop.style.display = "none";
    return;
  }
  const rect = selection.getRangeAt(0).getBoundingClientRect();
  askPop.style.display = "block";
  askPop.style.left = `${rect.left}px`;
  askPop.style.top = `${rect.bottom + 6}px`;
  askPop.dataset.t = block.dataset.t;
  askPop.dataset.text = selection.toString();
});

askPop.addEventListener("click", () => {
  pendingQuote = { t: Number(askPop.dataset.t), text: askPop.dataset.text, source: tab };
  askPop.style.display = "none";
  document.querySelector('[data-tab="chat"]').click();
  document.getElementById("chat-input").focus();
});

const params = new URLSearchParams(location.search);
player.addEventListener("loadedmetadata", () => {
  if (params.get("t")) seek(params.get("t"));
});

function showVideo(url) {
  const empty = document.getElementById("stage-empty");
  if (!url) {
    player.classList.add("hidden");
    empty.classList.remove("hidden");
    return;
  }
  player.classList.remove("hidden");
  empty.classList.add("hidden");
  if (!player.currentSrc.includes(`/media/${bv}/video`)) player.src = url;
}

async function applyCourse(next) {
  const becameReady = Boolean(next.ready && (!course || !course.ready));
  course = next;
  document.getElementById("title").textContent = course.title || "";
  document.getElementById("summary").textContent = course.ready ? (course.summary || "") : "";
  document.getElementById("export").classList.toggle("hidden", !course.ready);
  if (course.ready) document.getElementById("export").href = `/api/courses/${bv}/export.pptx`;
  showVideo(course.video_url);
  syncDocks();
  if (!course.ready) {
    document.getElementById("points").innerHTML = "";
    renderPreparing();
    return;
  }
  if (!materialsLoaded || becameReady) {
    questions = await api(`/api/courses/${bv}/questions`);
    notes = await api(`/api/courses/${bv}/notes`);
    materialsLoaded = true;
  }
  renderPoints();
  render();
}

function watchCourse() {
  if (watchTimer) return;
  watchTimer = setInterval(async () => {
    try {
      const next = await api(`/api/courses/${bv}`);
      if (next.ready) {
        clearInterval(watchTimer);
        watchTimer = null;
        await applyCourse(next);
        return;
      }
      course = next;
      document.getElementById("title").textContent = next.title || "";
      showVideo(next.video_url);
      renderPreparing();
    } catch (_err) {
      /* 下一轮再试 */
    }
  }, 1500);
}

async function boot() {
  const next = await api(`/api/courses/${bv}`);
  await applyCourse(next);
  if (!next.ready) watchCourse();
}

window.onLanguage = () => {
  if (!course) return;
  if (!course.ready) renderPreparing();
  else render();
};
loadLocale().then(() => {
  bindLanguage();
  return boot();
}).catch((err) => {
  document.getElementById("title").textContent = err.message;
  document.getElementById("summary").innerHTML = `<a href="/">${escapeHtml(t("study.backHome"))}</a>`;
});
