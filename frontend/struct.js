"use strict";
// Редактор структуры <-> Markdown. Разбор MD делает бэкенд (/api/parse), сборка — здесь.
let ST = null;
const H = {
  en: ["Summary", "Skills", "Experience", "Education", "Additional"],
  ru: ["О себе", "Навыки", "Опыт работы", "Образование", "Дополнительно"],
  de: ["Profil", "Kenntnisse", "Berufserfahrung", "Ausbildung", "Weiteres"],
};
const lines = (s) => s.split("\n").map((x) => x.trim()).filter(Boolean);

function toMd(d, lang) {
  const L = H[lang] || H.en;
  const out = [`# ${d.name}`];
  if (d.title) out.push(`**${d.title}**`);
  if (d.contacts) out.push(d.contacts);
  const sec = (i, rows) => { if (rows.length) out.push("", `## ${L[i]}`, ...rows); };
  const join = (a) => a.join(a.every(Boolean) ? " — " : " | ");
  sec(0, lines(d.summary));
  sec(1, d.skills.filter((s) => s.items).map((s) => `- **${s.group || "Skills"}:** ${s.items}`));
  sec(2, d.experience.filter((e) => e.role || e.company || e.bullets).flatMap((e) => [
    `### ${e.role}${e.company ? " — " + e.company : ""}`,
    ...(e.period || e.location ? [`*${[e.period, e.location].filter(Boolean).join(" · ")}*`] : []),
    ...lines(e.bullets).map((b) => `- ${b}`), ""]));
  if (out.at(-1) === "") out.pop();
  sec(3, d.education.filter((e) => e.degree || e.institution).map((e) => "- " + join([e.degree, e.institution, e.period])));
  sec(4, lines(d.extras).map((x) => `- ${x}`));
  for (const block of d.rest) out.push("", block);
  return out.join("\n") + "\n";
}

const fld = (path, label, value, rows) =>
  `<label>${label}${rows ? `<textarea rows="${rows}" data-p="${path}">${esc(value)}</textarea>` : `<input data-p="${path}" value="${esc(value)}">`}</label>`;
// галочки: что переписывать ИИ и какие должности с датами не трогать
const FLAGS = (() => { try { return JSON.parse(localStorage.getItem("careerpr.flags")) || {}; } catch (_) { return {}; } })();
const on = (k) => FLAGS[k] ?? !["all", "education", "extras"].includes(k);
const box = (k, label) => `<label class="check"><input type="checkbox" data-f="${k}" ${on(k) ? "checked" : ""}>${label}</label>`;
const group = (key, i, fields) =>
  `<fieldset>${key === "experience" ? box("lock" + i, "🔒 Не менять должность, компанию, даты и город") + box("re" + i, "Переписать достижения") : ""}<div class="grid">${fields.map(([f, l]) => fld(`${key}.${i}.${f}`, l, ST[key][i][f])).join("")}</div>${key === "experience" ? fld(`${key}.${i}.bullets`, "Достижения (по одному в строке)", ST[key][i].bullets, 4) : ""}</fieldset>`;
const FIELDS = {
  skills: [["group", "Группа"], ["items", "Навыки через запятую"]],
  experience: [["role", "Должность"], ["company", "Компания"], ["period", "Период"], ["location", "Город"]],
  education: [["degree", "Степень / курс"], ["institution", "Учебное заведение"], ["period", "Период"]],
};

function drawStruct() {
  if (!ST) return ($("struct").innerHTML = '<p class="muted">Появится после генерации.</p>');
  const list = (key, title) => `<h3>${title}</h3>${ST[key].map((_, i) => group(key, i, FIELDS[key])).join("")}<button class="ghost" data-add="${key}">+ добавить</button>`;
  $("struct").innerHTML = `<p><b>Что переписать при догенерации</b></p><div class="picks">${box("all", "Всё сразу")}${box("summary", "О себе и должность")}${box("skills", "Навыки")}${box("education", "Образование")}${box("extras", "Дополнительно")}</div><button data-regen>↻ Догенерировать отмеченное</button><div class="grid">${fld("name", "Имя", ST.name)}${fld("title", "Должность", ST.title)}</div>`
    + fld("contacts", "Контакты (через ·)", ST.contacts) + fld("summary", "О себе", ST.summary, 4)
    + list("skills", "Навыки") + list("experience", "Опыт") + list("education", "Образование")
    + fld("extras", "Дополнительно", ST.extras, 3);
}

let parseSeq = 0;
async function parseStruct(md) {
  const d = await J("/parse", "POST", { md });
  return {
    name: d.name, title: d.title, contacts: Object.values(d.contacts).join(" · "), summary: d.summary,
    skills: d.skills.map((s) => ({ group: s.group, items: s.items.join(", ") })),
    experience: d.experience.map((e) => ({ ...e, bullets: e.bullets.join("\n") })),
    education: d.education, extras: d.extras.join("\n"), rest: d.rest,
  };
}
async function loadStruct() {
  const seq = ++parseSeq, md = $("md").value;
  const next = md.trim() ? await parseStruct(md) : null;
  if (seq !== parseSeq) return; // пришёл устаревший ответ
  ST = next;
  drawStruct();
}

// Ответ ИИ + старая структура: берём только отмеченное, закреплённое не трогаем
function merge(old, neu, all) {
  if (!old) return neu;
  const take = (k) => all || on(k);
  const res = { ...old };
  if (take("summary")) Object.assign(res, { title: neu.title, summary: neu.summary });
  for (const k of ["skills", "education", "extras"]) if (take(k)) res[k] = neu[k];
  res.experience = old.experience.map((o, i) => {
    const n = neu.experience[i];
    if (!n) return o;
    const e = { ...(take("re" + i) ? n : o) };
    if (on("lock" + i)) for (const f of ["role", "company", "period", "location"]) e[f] = o[f];
    return e;
  });
  if (all) res.experience.push(...neu.experience.slice(old.experience.length));
  return res;
}
async function applyAi(old, md, all) {
  parseSeq++;
  ST = merge(old, await parseStruct(md.replace(/^>.*$/gm, "")), all);
  $("md").value = toMd(ST, effLang());
  drawStruct();
}

$("struct").addEventListener("change", (e) => {
  const k = e.target.dataset.f;
  if (!k) return;
  FLAGS[k] = e.target.checked;
  if (k === "all") {
    for (const x of ["summary", "skills", "education", "extras", ...ST.experience.map((_, i) => "re" + i)]) FLAGS[x] = e.target.checked;
    drawStruct();
  }
  try { localStorage.setItem("careerpr.flags", JSON.stringify(FLAGS)); } catch (_) {}
});
$("struct").addEventListener("input", (e) => {
  const path = e.target.dataset.p;
  if (!path || !ST) return;
  const keys = path.split("."), last = keys.pop();
  keys.reduce((o, k) => o[k], ST)[last] = e.target.value;
  parseSeq++;
  $("md").value = toMd(ST, effLang());
  mdChanged(false);
});
$("struct").addEventListener("click", (e) => {
  if (e.target.hasAttribute("data-regen")) return refine(true);
  const key = e.target.dataset.add;
  if (!key) return;
  ST[key].push(Object.fromEntries([...FIELDS[key].map(([f]) => [f, ""]), ...(key === "experience" ? [["bullets", ""]] : [])]));
  drawStruct();
});
