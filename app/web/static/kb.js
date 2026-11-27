const scope = document.getElementById("scope");
const hits = document.getElementById("hits");
const log = document.getElementById("log");
let sessionId = null;
let lastQuery = null;

function jumpLink(hit) {
  return `/study/${hit.bv}?t=${Math.floor(hit.t || 0)}`;
}

async function loadCourses() {
  const courses = await api("/api/courses");
  courses.forEach((course) => {
    const option = document.createElement("option");
    option.value = course.bv;
    option.textContent = course.title;
    scope.appendChild(option);
  });
}

async function runSearch() {
  const rows = await api("/api/kb/search", {
    method: "POST",
    body: { query: document.getElementById("q").value, bv: scope.value },
  });
  hits.innerHTML = rows.length ? rows.map((hit) => `
    <article class="item">
      <a href="${jumpLink(hit)}">${escapeHtml(hit.title || hit.bv)} · ${fmtTime(hit.t)}</a>
      <div class="muted">${escapeHtml(hit.kind)}</div>
      <p>${escapeHtml(hit.text)}</p>
    </article>
  `).join("") : `<p class="muted">${escapeHtml(t("kb.none"))}</p>`;
}

document.getElementById("finder").addEventListener("submit", (event) => {
  event.preventDefault();
  lastQuery = document.getElementById("q").value;
  runSearch().catch((err) => {
    hits.innerHTML = `<p class="error">${escapeHtml(err.message)}</p>`;
  });
});

function paint(messages) {
  const rows = messages || [];
  document.getElementById("chat-empty").classList.toggle("hidden", rows.length > 0);
  log.innerHTML = rows.map((message) => `
    <div class="bubble ${message.role}">
      <div>${escapeHtml(message.content)}</div>
      ${(message.citations || []).map((cite) => `
        <a href="/study/${cite.bv}?t=${Math.floor(cite.t)}">${fmtTime(cite.t)} ${escapeHtml(cite.summary || "")}</a>
      `).join(" ")}
    </div>
  `).join("");
}

document.getElementById("talk").addEventListener("submit", async (event) => {
  event.preventDefault();
  const error = document.getElementById("talk-error");
  error.textContent = "";
  try {
    if (!sessionId) {
      const created = await api("/api/tutor/sessions", {
        method: "POST",
        body: { scope: scope.value ? "course" : "all", bv: scope.value },
      });
      sessionId = created.id;
    }
    const input = document.getElementById("talk-input");
    const session = await api(`/api/tutor/sessions/${sessionId}/messages`, {
      method: "POST",
      body: { content: input.value, mode: "chat" },
    });
    input.value = "";
    paint(session.messages);
  } catch (err) {
    error.textContent = err.message;
  }
});

scope.addEventListener("change", () => {
  sessionId = null;
  log.innerHTML = "";
  document.getElementById("chat-empty").classList.remove("hidden");
});

window.onLanguage = () => {
  if (lastQuery !== null) runSearch().catch(() => {});
};

loadLocale().then(() => {
  bindLanguage();
  return loadCourses();
});
