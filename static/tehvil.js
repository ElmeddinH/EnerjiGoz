/* demo-11 (gizli rejim: yalnız ?tehvil=1) — İş Masasında «Münsiflərə təhvil verilmiş tapıntılar» paneli (audit modulu, enerjigoz_v3).
   GET /api/tehvil → 25 sətir və cəm; rəqəmlər fayldan olduğu kimi (hesablama yoxdur). app.js-dən asılı deyil; öz CSS-i bu faylda.
   Mətn textContent ilə yazılır (HTML inyeksiyası yoxdur). */
(function () {
  "use strict";
  var panel = document.getElementById("wbTehvilPanel");
  if (!panel) return;
  // Nümayişdə gizli: panel yalnız ?tehvil=1 ilə açılır (məs. http://127.0.0.1:8090/?tehvil=1). Kod və /api/tehvil qalır.
  if (!/[?&]tehvil=1\b/.test(location.search)) return;

  var css = document.createElement("style");
  css.textContent =
    ".tehvil-panel{border:2px solid #CDF26B}" +
    ".tehvil-badge{display:inline-block;margin-left:8px;padding:3px 10px;border-radius:999px;background:#CDF26B;color:#0F2A1C;font-size:11px;font-weight:700;letter-spacing:.06em;vertical-align:middle}" +
    ".tehvil-kpis{display:flex;gap:10px;flex-wrap:wrap}" +
    ".tehvil-kpi{background:#0F2A1C;color:#fff;border-radius:16px;padding:10px 16px;min-width:120px}" +
    ".tehvil-kpi b{display:block;font-size:24px;color:#CDF26B;line-height:1.1}" +
    ".tehvil-kpi span{font-size:12px;opacity:.8}" +
    ".tehvil-parts{display:flex;flex-wrap:wrap;gap:8px;margin:4px 0 12px}" +
    ".tehvil-part{border:1px solid #D5E0D2;border-radius:999px;padding:4px 12px;font-size:13px;background:#fff;cursor:pointer;color:#12261A}" +
    ".tehvil-part.on{background:#143A27;color:#CDF26B;border-color:#143A27}" +
    ".tehvil-wrap{max-height:460px;overflow:auto}" +
    "#wbTehvilTable td{vertical-align:top}" +
    "#wbTehvilTable td.num{text-align:right;white-space:nowrap;font-weight:600}" +
    "#wbTehvilTable td.ev{font-size:12px;color:#5A6B60;max-width:380px}" +
    ".tehvil-note{font-size:12px;color:#6F8275;margin-top:10px}";
  document.head.appendChild(css);

  function fmt(n) {
    if (typeof n !== "number") return String(n == null ? "—" : n);
    return Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  }
  function d(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || ""));
    return m ? m[3] + "." + m[2] + "." + m[1] : String(s || "—");
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  var data = null, filter = null;

  function renderTable() {
    var tb = panel.querySelector("#wbTehvilTable tbody");
    tb.textContent = "";
    var K = "Artıq istehlak, kVt·saat";
    data["sətirlər"].forEach(function (r) {
      if (filter && r["Günün hissəsi"] !== filter) return;
      var tr = document.createElement("tr");
      tr.appendChild(el("td", null, String(r["№"])));
      var a = d(r["Başlanğıc tarixi"]), b = d(r["Son tarix"]);
      tr.appendChild(el("td", null, a === b ? a : a + " – " + b));
      tr.appendChild(el("td", null, r["Günün hissəsi"] || "—"));
      tr.appendChild(el("td", "num", fmt(r[K])));
      tr.appendChild(el("td", null, r["Ehtimal olunan səbəb"] || "—"));
      tr.appendChild(el("td", "ev", r["Sübut (qısa)"] || "—"));
      tb.appendChild(tr);
    });
  }

  function render() {
    var k = panel.querySelector("#wbTehvilKpis");
    k.textContent = "";
    [[fmt(data["say"]), "tapıntı"], [fmt(data["cəm_kvts"]), "kVt·saat artıq"], ["≈" + fmt(data["azn"]), "AZN (" + String(data["tarif"]).replace(".", ",") + " AZN/kVt·s)"]]
      .forEach(function (p) {
        var c = el("div", "tehvil-kpi");
        c.appendChild(el("b", null, p[0]));
        c.appendChild(el("span", null, p[1]));
        k.appendChild(c);
      });
    var parts = panel.querySelector("#wbTehvilParts");
    parts.textContent = "";
    var all = el("button", "tehvil-part on", "Hamısı (" + data["say"] + ")");
    all.type = "button";
    parts.appendChild(all);
    var btns = [all];
    Object.keys(data["hissələr"] || {}).forEach(function (h) {
      var b = el("button", "tehvil-part", h + " · " + fmt(data["hissələr"][h]) + " kVt·s");
      b.type = "button";
      b.setAttribute("data-h", h);
      parts.appendChild(b);
      btns.push(b);
    });
    btns.forEach(function (b) {
      b.addEventListener("click", function () {
        filter = b.getAttribute("data-h");
        btns.forEach(function (x) { x.classList.toggle("on", x === b); });
        renderTable();
      });
    });
    renderTable();
    panel.hidden = false;
  }

  fetch("/api/tehvil")
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (j) { if (j && j["mövcud"] && (j["sətirlər"] || []).length) { data = j; render(); } })
    .catch(function () { /* panel gizli qalır */ });
})();
