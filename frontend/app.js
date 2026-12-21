"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// job = разобранная вакансия (ключевые слова), jdOfJob = текст, для которого она разобрана,
// lang = язык, на котором сгенерировано резюме, dirty = резюме правили руками
const S = { match: null, job: null, jdOfJob: "", lang: "", template: "classic", templates: [], dirty: false, busy: false };
const DRAFT = "careerpr.draft.v3";

// ---------- helpers
function toast(msg, err = false) {
  const t = $("toast");
  t.textContent = msg; t.className = err ? "err" : ""; clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.add("hidden"), err ? 7000 : 2500);
}
async function api(path, method = "GET", body) {
  const r = await fetch("/api" + path, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) {
    let d = r.statusText;
    try { const j = await r.json(); d = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch (_) {}
    throw new Error(d);
  }
  return r;
}
const J = async (p, m, b) => (await api(p, m, b)).json();
const llm = () => ({ provider: $("provider").value, model: $("model").value.trim(), api_key: $("key").value.trim(), consent: $("consent").checked });
const target = () => { const v = parseInt($("target").value, 10); return Number.isNaN(v) ? 80 : Math.max(0, Math.min(100, v)); };
const effLang = () => ($("lang").value === "auto" ? S.lang || (S.job && S.job.language) || "en" : $("lang").value);
const hasMd = () => $("md").value.trim().length > 0;

function save() {
  try {
    localStorage.setItem(DRAFT, JSON.stringify({
      jd: $("jd").value, job: S.job, jdOfJob: S.jdOfJob, lang: S.lang, md: $("md").value, dirty: S.dirty,
      template: S.template, target: target(), tailoring: $("tailoring").value, language: $("lang").value, pages: $("pages").value,
    }));
  } catch (_) { /* переполнено/запрещено — не критично */ }
}
function updateButtons() {
  const has = hasMd();
  $("genBtn").disabled = S.busy;
  $("regenBtn").disabled = S.busy || !has;
  $("pdfBtn").disabled = S.busy || !has;
  $("mdBtn").disabled = !has;
}
function setBusy(v) { S.busy = v; updateButtons(); }

// ---------- 1. vacancy -> markdown CV
async function generate(regen) {
  const jd = $("jd").value.trim();
  if (jd.length < 20) return toast("Вставьте текст вакансии (или нажмите «Тестовые данные»)", true);
  if (regen && S.dirty && !confirm("Ручные правки резюме пропадут. Перегенерировать?")) return;
  setBusy(true); $("jobInfo").textContent = "генерирую…";
  try {
    const reuse = S.job && S.jdOfJob === jd ? S.job : null; // вакансия не менялась — не разбираем заново
    const r = await J("/generate", "POST", { jd, job: reuse, target: target(), language: $("lang").value, tailoring: $("tailoring").value, llm: llm() });
    S.job = r.job; S.jdOfJob = jd; S.lang = r.language; S.dirty = false;
    $("md").value = r.md;
    showMatch(r.match); showWarnings([]);
    jobInfo(); trace(r.trace);
    if (r.warnings.length) toast(r.warnings.join("\n"), true);
    else toast(r.match.score >= target() ? `Готово: совпадение ${r.match.score}%` : `Совпадение ${r.match.score}% (< ${target()}%) — поправьте руками или перегенерируйте`, r.match.score < target());
    save();
  } catch (e) { toast(e.message, true); $("jobInfo").textContent = ""; }
  setBusy(false);
}
function jobInfo() {
  if (!S.job) return ($("jobInfo").textContent = "");
  $("jobInfo").textContent = `${S.job.title || "вакансия"} · must: ${S.job.must.length}, nice: ${S.job.nice.length} · язык: ${S.lang || S.job.language}`;
}
function trace(t) { $("cvInfo").textContent = t && t.length ? `ИИ-вызовов: ${t.length} · ${t.reduce((a, x) => a + x.ms, 0)} мс` : ""; }

// ---------- 2. match + editing
function showMatch(m) {
  S.match = m;
  const t = target();
  $("score").textContent = m ? m.score : "—"; $("targetLbl").textContent = t;
  $("meterTarget").style.left = t + "%";
  if (!m) {
    $("meterFill").style.width = "0";
    $("msplit").textContent = "";
    $("missing").innerHTML = '<span class="muted none">после генерации</span>'; $("covered").innerHTML = "";
    return;
  }
  $("meterFill").style.width = m.score + "%";
  $("meterFill").style.background = m.score >= t ? "var(--ok)" : m.score >= t - 15 ? "var(--warn)" : "var(--bad)";
  $("msplit").textContent = `must ${m.must_score}% · nice ${m.nice_score}%`;
  $("missing").innerHTML = m.missing.length ? m.missing.map((x) => `<span>${esc(x)}</span>`).join("") : '<span class="muted none">всё покрыто 🎉</span>';
  $("covered").innerHTML = m.covered.map((x) => `<span>${esc(x)}</span>`).join("");
}
function showWarnings(w) { $("warnings").innerHTML = (w || []).map((x) => `<li>${esc(x)}</li>`).join(""); }
async function refreshMatch() {
  if (!S.job || !hasMd()) return;
  try {
    const m = await J("/match", "POST", { job: S.job, md: $("md").value, target: target() });
    showMatch(m); showWarnings(m.warnings);
  } catch (e) { toast(e.message, true); }
}
let timer;
$("md").addEventListener("input", () => {
  S.dirty = true; updateButtons(); save();
  clearTimeout(timer); timer = setTimeout(refreshMatch, 450);
});
$("target").addEventListener("input", () => { save(); showMatch(S.match); refreshMatch(); });
$("regenBtn").addEventListener("click", () => generate(true));
$("genBtn").addEventListener("click", () => generate(false));

// ---------- 3. template -> pdf
function renderTpls() {
  $("tplList").innerHTML = S.templates.map((t) => `<div class="tpl ${t.id === S.template ? "sel" : ""}" data-id="${esc(t.id)}">
    <b>${esc(t.title)}</b><small>${t.builtin ? "встроенный" : "мой · " + esc(t.id)}</small></div>`).join("");
}
$("tplList").addEventListener("click", (e) => {
  const card = e.target.closest(".tpl"); if (!card) return;
  S.template = card.dataset.id; renderTpls(); save();
});
function download(blob, name) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }
const fname = () => {
  const m = $("md").value.match(/^#\s+(.+)$/m);
  return ((m ? m[1] : "cv").trim().replace(/\s+/g, "_").replace(/[\\/:*?"<>|]/g, "")) || "cv";
};
$("pdfBtn").addEventListener("click", async () => {
  setBusy(true); $("pdfInfo").textContent = "создаю PDF…";
  try {
    const r = await api("/render/pdf", "POST", { md: $("md").value, template: S.template, lang: effLang(), max_pages: +$("pages").value });
    download(await r.blob(), fname() + ".pdf");
    $("pdfInfo").textContent = "страниц: " + r.headers.get("X-Pages");
  } catch (e) { toast(e.message, true); $("pdfInfo").textContent = ""; }
  setBusy(false);
});
$("mdBtn").addEventListener("click", () => download(new Blob([$("md").value], { type: "text/markdown" }), fname() + ".md"));

// ---------- profile dialog
$("profileBtn").addEventListener("click", async () => {
  try { $("profileJson").value = JSON.stringify(await J("/profile"), null, 2); $("profileDlg").showModal(); } catch (e) { toast(e.message, true); }
});
$("profileClose").addEventListener("click", () => $("profileDlg").close());
$("profileSave").addEventListener("click", async () => {
  try { await J("/profile", "PUT", JSON.parse($("profileJson").value)); toast("Профиль сохранён"); $("profileDlg").close(); } catch (e) { toast(e.message, true); }
});

// ---------- misc inputs
$("jd").addEventListener("input", save);
for (const id of ["tailoring", "lang", "pages"]) $(id).addEventListener("change", save);

// ---------- sample vacancies (кнопка «Тестовые данные»)
const SAMPLES = [
  `Senior QA Automation Engineer
Company: Acme Cloud GmbH, Vienna (hybrid)
We are looking for a Senior QA Automation Engineer to own quality of our web platform.
Requirements:
- 5+ years of experience in test automation
- Python, pytest, Playwright or Selenium
- REST API testing (Postman, requests), CI/CD (GitHub Actions or GitLab CI), Docker
- Experience with test strategy, regression and performance testing (k6 or JMeter)
Nice to have: Kubernetes, AWS, LLM / AI application testing, BDD (Cucumber)
Responsibilities: build and maintain automation frameworks, integrate tests into CI/CD, mentor the team.`,
  `AI Agents Engineer (LLM)
Remote, EU. We build autonomous AI agents for customer support.
Requirements:
- 4+ years of software engineering, strong Python and FastAPI
- Hands-on with LLM, RAG, LangChain or LangGraph, prompt engineering, tool calling
- Vector databases (pgvector, Qdrant), PostgreSQL, Redis
- Evaluation of LLM applications, monitoring, Docker, AWS
Nice to have: TypeScript, Kubernetes, MLOps, fine-tuning.
You will design, ship and evaluate AI agents in production.`,
  `Senior Python Backend Developer
Berlin / remote. Fintech scale-up, 200+ engineers.
Требования:
- 7+ лет опыта разработки на Python (FastAPI, Django)
- PostgreSQL, Redis, Kafka, REST API, микросервисы
- Docker, Kubernetes, CI/CD, AWS
- Покрытие кода тестами (pytest), code review, agile/scrum
Будет плюсом: GraphQL, Terraform, Elasticsearch, опыт с LLM.`,
];
let sampleIdx = 0;
$("sampleBtn").addEventListener("click", () => {
  $("jd").value = SAMPLES[sampleIdx++ % SAMPLES.length];
  S.job = null; S.jdOfJob = "";
  $("jobInfo").textContent = "тестовая вакансия подставлена — нажмите «Сгенерировать резюме»";
  save();
});

// ---------- init
(async function init() {
  try {
    const cfg = await J("/config");
    $("provider").innerHTML = Object.entries(cfg.providers.providers).map(([k, v]) => `<option value="${k}">${k}${v.ready ? "" : " (нет ключа в .env)"} — ${esc(v.model)}</option>`).join("");
    $("provider").value = cfg.providers.default;
    const st = cfg.settings;
    $("target").value = st.target_match; $("tailoring").value = st.tailoring; $("lang").value = st.language; $("pages").value = st.max_pages;
    S.templates = cfg.templates; S.template = st.template;
    const d = JSON.parse(localStorage.getItem(DRAFT) || "null");
    if (d) {
      $("jd").value = d.jd || ""; S.job = d.job || null; S.jdOfJob = d.jdOfJob || ""; S.lang = d.lang || ""; S.dirty = !!d.dirty;
      $("md").value = d.md || "";
      if (d.template) S.template = d.template;
      if (d.target != null) $("target").value = d.target;
      if (d.tailoring) $("tailoring").value = d.tailoring;
      if (d.language) $("lang").value = d.language;
      if (d.pages) $("pages").value = d.pages;
    }
    if (!S.templates.some((t) => t.id === S.template)) S.template = "classic";
    renderTpls(); jobInfo(); showMatch(null); updateButtons();
    await refreshMatch();
  } catch (e) { toast("Бэкенд недоступен: " + e.message, true); }
})();
