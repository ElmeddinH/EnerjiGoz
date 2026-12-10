/* T33-lite — «Voltİz-dən soruş»: sağ-aşağı düymə + kiçik söhbət paneli. app.js-dən asılı deyil; öz CSS-i bu faylda.
   POST /api/sual {sual} → {cavab, rejim: "Gemini"|"oflayn", qeyd?}. Cavab mətni textContent ilə yazılır (HTML yoxdur). */
(function () {
  "use strict";
  var host = document.getElementById("voltizChat");
  if (!host) return;

  var css = document.createElement("style");
  css.textContent =
    "#vcFab{position:fixed;right:22px;bottom:22px;z-index:900;border:0;border-radius:999px;padding:12px 18px;cursor:pointer;" +
    "background:#143A27;color:#CDF26B;font:600 14px/1 inherit;font-family:inherit;box-shadow:0 6px 20px rgba(15,42,28,.35)}" +
    "#vcFab:hover{background:#1D4A33}" +
    "#vcPanel{position:fixed;right:22px;bottom:78px;z-index:900;width:min(380px,calc(100vw - 44px));height:min(480px,70vh);display:none;" +
    "flex-direction:column;background:#fff;border-radius:20px;box-shadow:0 12px 40px rgba(15,42,28,.3);overflow:hidden;font-size:14px;color:#12261A}" +
    "#vcPanel.open{display:flex}" +
    "#vcHead{background:#0F2A1C;color:#fff;padding:12px 16px;font-weight:600;display:flex;justify-content:space-between;align-items:center}" +
    "#vcHead button{background:none;border:0;color:#CDF26B;font-size:18px;cursor:pointer}" +
    "#vcLog{flex:1;overflow:auto;padding:12px;background:#EEF3EC;display:flex;flex-direction:column;gap:8px}" +
    ".vcMsg{max-width:88%;padding:8px 12px;border-radius:14px;white-space:pre-wrap;word-break:break-word;line-height:1.4}" +
    ".vcMsg.u{align-self:flex-end;background:#CDF26B}" +
    ".vcMsg.b{align-self:flex-start;background:#fff}" +
    ".vcMode{display:block;margin-top:4px;font-size:11px;color:#6F8275}" +
    "#vcHints{display:flex;flex-wrap:wrap;gap:6px;padding:8px 12px 0;background:#fff}" +
    "#vcHints button{border:1px solid #D5E0D2;background:#fff;border-radius:999px;padding:4px 10px;font-size:12px;cursor:pointer;color:#12261A}" +
    "#vcHints button:hover{background:#F0FAD6}" +
    "#vcForm{display:flex;gap:8px;padding:10px 12px;background:#fff}" +
    "#vcInput{flex:1;border:1px solid #D5E0D2;border-radius:999px;padding:8px 14px;font:inherit;outline:none}" +
    "#vcForm button{border:0;border-radius:999px;background:#143A27;color:#CDF26B;padding:8px 16px;cursor:pointer;font:inherit;font-weight:600}" +
    "#vcForm button:disabled{opacity:.5;cursor:wait}";
  document.head.appendChild(css);

  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text) e.textContent = text;
    return e;
  }

  var fab = el("button", { id: "vcFab", type: "button", "aria-label": "Voltİz-dən soruş" }, "💬 Voltİz-dən soruş");
  var panel = el("div", { id: "vcPanel", role: "dialog", "aria-label": "Voltİz-dən soruş" });
  var head = el("div", { id: "vcHead" });
  head.appendChild(el("span", null, "Voltİz-dən soruş"));
  var close = el("button", { type: "button", "aria-label": "Bağla" }, "×");
  head.appendChild(close);
  var log = el("div", { id: "vcLog" });
  var hints = el("div", { id: "vcHints" });
  var form = el("form", { id: "vcForm", autocomplete: "off" });
  var input = el("input", { id: "vcInput", type: "text", maxlength: "500", placeholder: "Sualınızı yazın…" });
  var send = el("button", { type: "submit" }, "Soruş");
  form.appendChild(input);
  form.appendChild(send);
  panel.appendChild(head);
  panel.appendChild(log);
  panel.appendChild(hints);
  panel.appendChild(form);
  host.appendChild(fab);
  host.appendChild(panel);

  function add(cls, text, mode, note) {
    var m = el("div", { class: "vcMsg " + cls });
    m.appendChild(document.createTextNode(text));
    if (mode) {
      var s = el("span", { class: "vcMode" }, "Rejim: " + mode + (note ? " · " + note : ""));
      m.appendChild(s);
    }
    log.appendChild(m);
    log.scrollTop = log.scrollHeight;
    return m;
  }

  function ask(q) {
    q = (q || "").trim();
    if (!q) return;
    add("u", q);
    input.value = "";
    send.disabled = true;
    var wait = add("b", "…");
    fetch("/api/sual", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sual: q, menbe: "audit" }) })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        wait.remove();
        if (!x.ok) add("b", x.j.error || "Xəta baş verdi.", "oflayn");
        else add("b", x.j.cavab, x.j.rejim, x.j.qeyd);
      })
      .catch(function () { wait.remove(); add("b", "Server cavab vermədi.", "oflayn"); })
      .then(function () { send.disabled = false; input.focus(); });
  }

  ["Neçə tapıntı var?", "Ən böyük israf hansıdır?", "Gecə israfı nə qədərdir?", "Mart ayında nə olub?", "Neçə manat?"].forEach(function (h) {
    var b = el("button", { type: "button" }, h);
    b.addEventListener("click", function () { ask(h); });
    hints.appendChild(b);
  });
  form.addEventListener("submit", function (e) { e.preventDefault(); ask(input.value); });
  fab.addEventListener("click", function () {
    panel.classList.toggle("open");
    if (panel.classList.contains("open")) {
      if (!log.childNodes.length) add("b", "Salam! Münsiflərə təhvil verilmiş tapıntılar (25 sətir) haqqında soruş: ən böyük israf, gecə/axşam/qeyri-iş günü, tarix (məs. 25.09), səbəb, manat.");
      input.focus();
    }
  });
  close.addEventListener("click", function () { panel.classList.remove("open"); });
})();
