"use strict";
// Окно «что сейчас происходит»
const Progress = (() => {
  const el = (id) => document.getElementById(id);
  let timer, ctl;
  function log(msg) {
    const li = document.createElement("li");
    li.textContent = `${el("progTime").textContent} с · ${msg}`;
    el("progLog").append(li);
    li.scrollIntoView({ block: "nearest" });
  }
  function start(title) {
    ctl = new AbortController();
    el("progTitle").textContent = title; el("progLog").innerHTML = ""; el("progTime").textContent = "0";
    el("spin").hidden = false; el("progCancel").textContent = "Отменить";
    const t0 = Date.now();
    clearInterval(timer);
    timer = setInterval(() => (el("progTime").textContent = Math.round((Date.now() - t0) / 1000)), 500);
    el("progDlg").showModal();
    return ctl.signal;
  }
  function stop() { clearInterval(timer); el("progDlg").close(); }
  function fail(msg) { clearInterval(timer); log("Ошибка: " + msg); el("spin").hidden = true; el("progCancel").textContent = "Закрыть"; }
  async function stream(url, body) {
    const signal = start("Генерирую резюме");
    log("Отправил вакансию на сервер");
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) throw new Error("Сервер прервал ответ");
      buf += dec.decode(value, { stream: true });
      const parts = buf.split("\n"); buf = parts.pop();
      for (const p of parts) {
        const ev = JSON.parse(p);
        if (ev.error) throw new Error(ev.error);
        if (ev.result) return ev.result;
        log(ev.msg);
      }
    }
  }
  el("progCancel").addEventListener("click", () => { ctl.abort(); stop(); });
  el("progDlg").addEventListener("cancel", () => { ctl.abort(); clearInterval(timer); });
  return { start, stop, fail, stream };
})();
