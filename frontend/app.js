"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const FMT = {
  header: "Имя\nДолжность\nemail: …\nphone: …\nlocation: …\nlinkedin: …",
  summary: "Один абзац, 3–5 предложений",
  skills: "Группа: навык, навык, навык  (по строке на группу)",
  exp: "Должность | Компания | Период | Город\n- достижение\n- достижение",
  education: "Степень | Учебное заведение | Годы",
  extras: "- строка\n- строка",
};
const fmtOf = (k) => (k.startsWith("exp_") ? FMT.exp : FMT[k] || "");

const S = { jd: "", job: null, blocks: [], match: null, template: "classic", templates: [], busy: new Set(), reviewed: false, blank: [] };
const DRAFT = "careerpr.draft.v2";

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
const target = () => Math.max(0, Math.min(100, +$("target").value || 80));
const lang = () => ($("lang").value === "auto" ? (S.job && S.job.language) || "en" : $("lang").value);
function save() {
  localStorage.setItem(DRAFT, JSON.stringify({ jd: $("jd").value, job: S.job, blocks: S.blocks, blank: S.blank, template: S.template, target: target() }));
}
function setReviewed(v) { S.reviewed = v; $("reviewed").checked = v; $("pdfBtn").disabled = !v; }
const status = (b) => (b.locked ? "locked" : !b.text.trim() ? "empty" : S.blank.includes(b.key) ? "edited" : "generated");
const STATUS_TXT = { locked: "✓ утверждён", empty: "пусто", edited: "изменён вручную", generated: "сгенерирован" };

// ---------- blocks UI
function renderBlocks() {
  $("blocks").innerHTML = S.blocks.map((b) => {
    const st = status(b), busy = S.busy.has(b.key);
    return `<div class="block ${b.locked ? "locked" : ""} ${busy ? "busy" : ""}" data-k="${b.key}">
      <div class="head"><b>${esc(b.title)}</b><span class="chip s-${st}">${busy ? "…работаю" : STATUS_TXT[st]}</span></div>
      <textarea rows="${Math.max(3, Math.min(14, b.text.split("\n").length + 1))}" data-edit placeholder="${esc(fmtOf(b.key))}">${esc(b.text)}</textarea>
      <div class="acts">
        <input data-instr placeholder="Инструкция для ИИ (необязательно): напр. «упор на тестирование»">
        <button class="ghost" data-act="generate" title="Создать с нуля">↻ Заново</button>
        <button class="ghost" data-act="extend" title="Оставить текст и добавить новое">＋ Догенерировать</button>
        <button class="ghost" data-act="rewrite" title="Переписать по инструкции">✎ Переписать</button>
        <button class="ghost" data-act="lock">${b.locked ? "Снять ✓" : "✓ Утвердить"}</button>
        <button class="ghost" data-act="clear">Очистить</button>
      </div></div>`;
  }).join("");
}
$("blocks").addEventListener("input", (e) => {
  if (!e.target.matches("[data-edit]")) return;
  const k = e.target.closest(".block").dataset.k, b = S.blocks.find((x) => x.key === k);
  b.text = e.target.value;
  if (!S.blank.includes(k)) S.blank.push(k);
  const chip = e.target.closest(".block").querySelector(".chip");
  chip.className = "chip s-edited"; chip.textContent = STATUS_TXT.edited;
  setReviewed(false); onChange();
});
$("blocks").addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-act]"); if (!btn) return;
  const card = btn.closest(".block"), k = card.dataset.k, b = S.blocks.find((x) => x.key === k);
  const act = btn.dataset.act;
  if (act === "lock") { b.locked = !b.locked; renderBlocks(); return save(); }
  if (act === "clear") { b.text = ""; S.blank = S.blank.filter((x) => x !== k); renderBlocks(); return onChange(); }
  const instr = card.querySelector("[data-instr]").value.trim();
  if (act === "rewrite" && !instr) return toast("Для «Переписать» напишите инструкцию", true);
  await genBlock(k, act, instr);
});

async function genBlock(key, mode, instruction = "") {
  if (!S.job) return toast("Сначала разберите вакансию", true);
  S.busy.add(key); renderBlocks();
  try {
    const r = await J("/blocks/generate", "POST", { jd: $("jd").value, job: S.job, blocks: S.blocks, key, mode, instruction, target: target(), llm: llm() });
    S.blocks.find((b) => b.key === key).text = r.text;
    S.blank = S.blank.filter((x) => x !== key);
    showMatch(r.match); trace(r.trace); setReviewed(false);
  } catch (e) { toast(e.message, true); }
  S.busy.delete(key); renderBlocks(); onChange(true);
}

// ---------- vacancy / generate all
async function analyze() {
  const jd = $("jd").value.trim();
  if (jd.length < 20) return toast("Вставьте текст вакансии", true);
  $("analyzeBtn").disabled = true; $("jobInfo").textContent = "анализ…";
  try {
    const r = await J("/analyze", "POST", { jd, llm: llm() });
    S.job = r.job; trace(r.trace);
    r.warnings.forEach((w) => toast(w, true));
    $("jobInfo").textContent = `${S.job.title || "вакансия"} · must: ${S.job.must.length}, nice: ${S.job.nice.length} · язык: ${S.job.language}`;
    await refreshMatch(); save();
    if ($("auto").checked) await genAll(false);
  } catch (e) { toast(e.message, true); $("jobInfo").textContent = ""; }
  $("analyzeBtn").disabled = false;
}
async function genAll(overwrite) {
  if (!S.job) return toast("Сначала разберите вакансию", true);
  const all = ["genEmpty", "regenAll", "boostBtn"]; all.forEach((i) => ($(i).disabled = true));
  toast("Генерирую блоки…");
  try {
    const r = await J("/blocks/generate-all", "POST", { jd: $("jd").value, job: S.job, blocks: S.blocks, target: target(), overwrite, boost_rounds: 2, llm: llm() });
    S.blocks = r.blocks;
    if (overwrite) S.blank = [];
    showMatch(r.match); trace(r.trace); setReviewed(false);
    r.log.forEach((l) => toast(l, true));
    renderBlocks(); await refreshText(); save();
    toast(r.match.score >= target() ? `Готово: совпадение ${r.match.score}%` : `Совпадение ${r.match.score}% (< ${target()}%) — дотяните вручную или повторите`, r.match.score < target());
  } catch (e) { toast(e.message, true); }
  all.forEach((i) => ($(i).disabled = false));
}

// ---------- match panel
function showMatch(m) {
  S.match = m; const t = target();
  $("score").textContent = m.score; $("targetLbl").textContent = t;
  $("meterFill").style.width = m.score + "%"; $("meterFill").style.background = m.score >= t ? "var(--ok)" : m.score >= t - 15 ? "var(--warn)" : "var(--bad)";
  $("meterTarget").style.left = t + "%";
  $("msplit").textContent = `must ${m.must_score}% · nice ${m.nice_score}%`;
  $("missing").innerHTML = m.missing.length ? m.missing.map((x) => `<span data-term="${esc(x)}" title="Клик — добавить в навыки">${esc(x)}</span>`).join("") : '<span class="muted" style="border:0">всё покрыто 🎉</span>';
  $("covered").innerHTML = m.covered.map((x) => `<span>${esc(x)}</span>`).join("");
}
async function refreshMatch() {
  if (!S.job) return;
  try { showMatch(await J("/match", "POST", { job: S.job, blocks: S.blocks, target: target() })); } catch (e) { toast(e.message, true); }
}
$("missing").addEventListener("click", (e) => {
  const term = e.target.dataset.term; if (!term) return;
  const sk = S.blocks.find((b) => b.key === "skills"); if (!sk) return;
  const lines = sk.text.split("\n").filter(Boolean);
  if (lines.length) lines[lines.length - 1] += ", " + term; else lines.push("Skills: " + term);
  sk.text = lines.join("\n"); if (!S.blank.includes("skills")) S.blank.push("skills");
  renderBlocks(); onChange();
});
function trace(t) { $("trace").textContent = t && t.length ? "ИИ-вызовов: " + t.length + " · " + t.reduce((a, x) => a + x.ms, 0) + " мс" : ""; }

// ---------- text review
let timer;
function onChange(now) {
  save(); clearTimeout(timer);
  timer = setTimeout(async () => { await refreshMatch(); await refreshText(); }, now ? 0 : 450);
}
async function refreshText() {
  try {
    const r = await J("/preview-text", "POST", { blocks: S.blocks, lang: lang() });
    $("textPreview").textContent = S.blocks.some((b) => b.text.trim()) ? r.text : "Заполните блоки…";
    $("warnings").innerHTML = r.warnings.map((w) => `<li>${esc(w)}</li>`).join("");
  } catch (e) { toast(e.message, true); }
}
$("reviewed").addEventListener("change", (e) => setReviewed(e.target.checked));

// ---------- templates + pdf
function renderTpls() {
  $("tplList").innerHTML = S.templates.map((t) => `<div class="tpl ${t.id === S.template ? "sel" : ""}" data-id="${t.id}">
    ${t.builtin ? "" : '<span class="del" data-del title="Удалить">✕</span>'}<b>${esc(t.title)}</b><small>${t.builtin ? "встроенный" : "мой · " + esc(t.id)}</small></div>`).join("");
}
$("tplList").addEventListener("click", async (e) => {
  const card = e.target.closest(".tpl"); if (!card) return;
  if (e.target.matches("[data-del]")) {
    try { S.templates = (await J("/templates/" + card.dataset.id, "DELETE")).templates; if (!S.templates.some((t) => t.id === S.template)) S.template = "classic"; renderTpls(); } catch (err) { toast(err.message, true); }
    return;
  }
  S.template = card.dataset.id; renderTpls(); save();
});
function download(blob, name) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }
const fname = () => (($("textPreview").textContent.split("\n")[0] || "cv").trim().replace(/\s+/g, "_") || "cv");
$("pdfBtn").addEventListener("click", async () => {
  try {
    const r = await api("/render/pdf", "POST", { blocks: S.blocks, template: S.template, lang: lang(), max_pages: +$("pages").value, text_reviewed: S.reviewed });
    download(await r.blob(), fname() + ".pdf");
    $("pdfInfo").textContent = "страниц: " + r.headers.get("X-Pages");
  } catch (e) { toast(e.message, true); }
});
$("txtBtn").addEventListener("click", () => download(new Blob([$("textPreview").textContent], { type: "text/plain" }), fname() + ".txt"));
$("expBtn").addEventListener("click", () => download(new Blob([JSON.stringify({ job: S.job, blocks: S.blocks }, null, 2)], { type: "application/json" }), "cv-blocks.json"));
$("impBlocks").addEventListener("change", async (e) => {
  try {
    const j = JSON.parse(await e.target.files[0].text());
    if (!Array.isArray(j.blocks)) throw new Error("нет поля blocks");
    S.blocks = j.blocks; if (j.job) S.job = j.job; S.blank = S.blocks.filter((b) => b.text).map((b) => b.key);
    setReviewed(false); renderBlocks(); onChange(true); toast("Блоки импортированы");
  } catch (err) { toast("Не удалось импортировать: " + err.message, true); }
  e.target.value = "";
});
$("tplFile").addEventListener("change", async (e) => {
  const f = e.target.files[0]; if (!f) return;
  $("tplHtml").value = await f.text(); if (!$("tplName").value) $("tplName").value = f.name.replace(/\.[^.]+$/, "");
});
$("tplImport").addEventListener("click", async () => {
  try {
    const r = await J("/templates/import", "POST", { name: $("tplName").value || "my-template", html: $("tplHtml").value, auto: $("tplAuto").checked, llm: llm() });
    S.templates = r.templates; S.template = r.id; renderTpls(); save();
    $("tplInfo").textContent = "✓ добавлен: " + r.id + (r.notes ? " · " + r.notes : "");
  } catch (e) { toast(e.message, true); }
});

// ---------- settings / profile / misc
$("saveSettings").addEventListener("click", async () => {
  try {
    await J("/settings", "PUT", { target_match: target(), tailoring: $("tailoring").value, language: $("lang").value, max_pages: +$("pages").value, template: S.template });
    toast("Сохранено в профиль");
  } catch (e) { toast(e.message, true); }
});
$("profileBtn").addEventListener("click", async () => { $("profileJson").value = JSON.stringify(await J("/profile"), null, 2); $("profileDlg").showModal(); });
$("profileClose").addEventListener("click", () => $("profileDlg").close());
$("profileSave").addEventListener("click", async () => {
  try {
    const r = await J("/profile", "PUT", JSON.parse($("profileJson").value));
    toast("Профиль сохранён"); $("profileDlg").close();
    if (S.blocks.every((b) => !b.text.trim())) { S.blocks = r.blocks; renderBlocks(); }
  } catch (e) { toast(e.message, true); }
});
$("analyzeBtn").addEventListener("click", analyze);
$("genEmpty").addEventListener("click", () => genAll(false));
$("regenAll").addEventListener("click", () => confirm("Перегенерировать все блоки, кроме утверждённых ✓? Ручные правки в них пропадут.") && genAll(true));
$("boostBtn").addEventListener("click", () => genAll(false));
$("resetBlocks").addEventListener("click", async () => {
  if (!confirm("Очистить все блоки?")) return;
  S.blocks = (await J("/config")).blocks; S.blank = []; setReviewed(false); renderBlocks(); onChange(true);
});
$("target").addEventListener("input", () => { showMatch(S.match || { score: 0, must_score: 0, nice_score: 0, missing: [], covered: [] }); save(); refreshMatch(); });
$("lang").addEventListener("change", () => { refreshText(); setReviewed(false); });
$("jd").addEventListener("input", save);

// ---------- sample vacancies (for testing)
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
  S.job = null; $("jobInfo").textContent = "тестовая вакансия подставлена — нажмите «Разобрать вакансию»";
  setReviewed(false); save();
});

// ---------- init
(async function init() {
  try {
    const cfg = await J("/config");
    $("provider").innerHTML = Object.entries(cfg.providers.providers).map(([k, v]) => `<option value="${k}">${k}${v.ready ? "" : " (нет ключа в .env)"} — ${esc(v.model)}</option>`).join("");
    $("provider").value = cfg.providers.default;
    const st = cfg.settings; $("target").value = st.target_match; $("tailoring").value = st.tailoring; $("lang").value = st.language; $("pages").value = st.max_pages;
    S.templates = cfg.templates; S.template = st.template; S.blocks = cfg.blocks;
    const d = JSON.parse(localStorage.getItem(DRAFT) || "null");
    if (d) { $("jd").value = d.jd || ""; S.job = d.job; if (d.blocks && d.blocks.length) S.blocks = d.blocks; if (d.template) S.template = d.template; if (d.target) $("target").value = d.target; S.blank = d.blank || []; }
    if (!S.templates.some((t) => t.id === S.template)) S.template = "classic";
    renderBlocks(); renderTpls(); setReviewed(false);
    if (S.job) $("jobInfo").textContent = `${S.job.title || "вакансия"} · must: ${S.job.must.length}, nice: ${S.job.nice.length}`;
    await refreshMatch(); await refreshText(); $("targetLbl").textContent = target(); $("meterTarget").style.left = target() + "%";
  } catch (e) { toast("Бэкенд недоступен: " + e.message, true); }
})();
