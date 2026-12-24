"use strict";
// Доработка выбранных блоков и сопроводительное письмо
const BLOCKS = () => [
  ["summary", "О себе"], ["skills", "Навыки"],
  ...ST.experience.map((e, i) => [`job${i}`, `${e.role} — ${e.company}`]), ["extras", "Дополнительно"],
].map(([id, label]) => ({ id, label, text:
  id === "skills" ? ST.skills.map((s) => `${s.group}: ${s.items}`).join("\n")
  : id.startsWith("job") ? ST.experience[+id.slice(3)].bullets : ST[id] })).filter((b) => b.text);

function setBlock(id, text) {
  if (id === "skills") ST.skills = text.split("\n").filter(Boolean).map((l) => {
    const [g, ...r] = l.split(":");
    return r.length ? { group: g.trim(), items: r.join(":").trim() } : { group: "Skills", items: l };
  });
  else if (id.startsWith("job")) ST.experience[+id.slice(3)].bullets = text;
  else ST[id] = text;
}

async function aiCall(info, url, body) {
  const jd = $("jd").value.trim();
  if (jd.length < 20) throw new Error("Нужен текст вакансии");
  const t0 = Date.now();
  const tick = setInterval(() => ($(info).textContent = `ИИ работает… ${Math.round((Date.now() - t0) / 1000)} с`), 500);
  document.querySelectorAll("dialog.wide button:not([data-close])").forEach((b) => (b.disabled = true));
  try { const r = await J(url, "POST", { ...body, jd, llm: llm() }); $(info).textContent = "Готово"; return r; }
  catch (e) { $(info).textContent = "Ошибка: " + e.message; throw e; }
  finally {
    clearInterval(tick);
    document.querySelectorAll("dialog.wide button").forEach((b) => (b.disabled = false));
  }
}

const rows = () => [...$("blockList").querySelectorAll("fieldset")];
$("blocksBtn").addEventListener("click", () => {
  if (!ST) return toast("Сначала сгенерируйте резюме", true);
  $("blockList").innerHTML = BLOCKS().map((b) => `<fieldset data-id="${b.id}"><label class="check"><input type="checkbox">${esc(b.label)}</label><textarea rows="4">${esc(b.text)}</textarea></fieldset>`).join("");
  $("blockInfo").textContent = "";
  $("blocksDlg").showModal();
});
const picked = () => rows().filter((f) => f.querySelector("input").checked)
  .map((f) => ({ id: f.dataset.id, text: f.querySelector("textarea").value }));
$("blockSend").addEventListener("click", async () => {
  const blocks = picked();
  if (!blocks.length) return ($("blockInfo").textContent = "Отметьте блоки галочками");
  const r = await aiCall("blockInfo", "/blocks", { blocks, wishes: $("blockWish").value });
  for (const b of r.items) {
    const f = rows().find((x) => x.dataset.id === b.id);
    if (f) f.querySelector("textarea").value = b.text;
  }
  $("blockInfo").textContent = "Проверьте ответ: можно поправить, отправить ещё раз или применить";
});
$("blockApply").addEventListener("click", () => {
  const blocks = picked();
  if (!blocks.length) return ($("blockInfo").textContent = "Отметьте блоки галочками");
  blocks.forEach((b) => setBlock(b.id, b.text));
  $("md").value = toMd(ST, effLang()); drawStruct(); mdChanged(false);
  $("blocksDlg").close();
});

$("letterBtn").addEventListener("click", () => $("letterDlg").showModal());
$("letterSend").addEventListener("click", async () => {
  const r = await aiCall("letterInfo", "/letter", { md: $("md").value, draft: $("letterText").value, wishes: $("letterWish").value });
  $("letterText").value = r.text;
});
$("letterPdf").addEventListener("click", async () => {
  if (!$("letterText").value.trim()) return ($("letterInfo").textContent = "Сначала напишите письмо");
  const res = await fetch("/api/letter/pdf", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ md: $("md").value, text: $("letterText").value, template: S.template }) });
  if (!res.ok) return ($("letterInfo").textContent = "Не удалось сделать PDF");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob()); a.download = "cover-letter.pdf"; a.click();
});
document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
document.querySelectorAll("[data-open]").forEach((b) => b.addEventListener("click", () => $(b.dataset.open).click()));
