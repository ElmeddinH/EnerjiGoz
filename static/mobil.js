/* demo-11 — «Voltİz Mobil»: insidenti məsul energetikin telefonuna anlıq bildiriş kimi göstərən NÜMAYİŞ qatı.
   Oflayn simulyasiyadır: real göndəriş yoxdur (real kanal — mobil tətbiq push / WhatsApp Business API — internet tələb edir).
   Rəqəmlər insident cədvəlindən (API-dən gələn sətirdən) götürülür, burada yeni rəqəm hesablanmır.
   app.js-ə toxunmur: cədvəl yenidən çəkiləndə MutationObserver düymələri yenidən əlavə edir. Mətn textContent ilə yazılır. */
(function () {
  "use strict";

  var css = document.createElement("style");
  css.textContent = [
    ".vm-send{margin-left:6px;padding:5px 10px;font-size:12px;border-radius:999px;border:0;background:#143A27;color:#CDF26B;font-weight:700;cursor:pointer;white-space:nowrap}",
    ".vm-send:hover{background:#0F2A1C}",
    ".vm-badge{display:inline-block;margin-top:4px;padding:2px 8px;border-radius:999px;background:#E3F7C4;color:#1F5130;font-size:11px;font-weight:700}",
    ".vm-pill{display:inline-flex;align-items:center;gap:6px;padding:6px 12px;border-radius:999px;background:#E9F6DA;color:#1F5130;font-size:12.5px;font-weight:700}",
    ".vm-wrap{position:fixed;right:28px;bottom:90px;z-index:9999;display:flex;flex-direction:column;align-items:center;gap:8px;transform:translateY(30px);opacity:0;transition:all .35s ease;pointer-events:none}",
    ".vm-wrap.on{transform:none;opacity:1;pointer-events:auto}",
    ".vm-phone{width:300px;height:600px;border-radius:44px;background:#0B0F0D;padding:12px;box-shadow:0 30px 60px rgba(0,0,0,.35);position:relative}",
    ".vm-screen{width:100%;height:100%;border-radius:34px;overflow:hidden;background:#EEF3EC;display:flex;flex-direction:column;position:relative;font-family:inherit}",
    ".vm-notch{position:absolute;top:10px;left:50%;transform:translateX(-50%);width:90px;height:22px;border-radius:12px;background:#0B0F0D;z-index:3}",
    ".vm-status{display:flex;justify-content:space-between;padding:12px 22px 4px;font-size:12px;font-weight:700;color:#0F2A1C}",
    ".vm-head{display:flex;align-items:center;gap:10px;padding:10px 14px;background:#143A27;color:#fff}",
    ".vm-ava{width:34px;height:34px;border-radius:50%;background:#CDF26B;color:#143A27;display:flex;align-items:center;justify-content:center;font-weight:800}",
    ".vm-head b{display:block;font-size:14px}.vm-head span{font-size:11px;opacity:.8}",
    ".vm-body{flex:1;padding:12px;overflow:auto;display:flex;flex-direction:column;gap:8px}",
    ".vm-msg{background:#fff;border-radius:16px 16px 16px 4px;padding:10px 12px;font-size:12.5px;color:#12261A;box-shadow:0 1px 2px rgba(0,0,0,.08);max-width:92%}",
    ".vm-msg h4{margin:0 0 4px;font-size:13px;color:#B8502F}",
    ".vm-msg .vm-k{font-size:20px;font-weight:800;color:#B8502F;margin:4px 0}",
    ".vm-msg small{display:block;color:#6F8275;margin-top:4px}",
    ".vm-me{align-self:flex-end;background:#CDF26B;border-radius:16px 16px 4px 16px;padding:8px 12px;font-size:12.5px;font-weight:700;color:#143A27}",
    ".vm-time{font-size:10px;color:#6F8275;text-align:right;margin-top:2px}",
    ".vm-acts{display:flex;gap:8px;padding:10px 12px 18px;background:#fff}",
    ".vm-acts button{flex:1;border:0;border-radius:999px;padding:10px 8px;font-weight:800;font-size:12.5px;cursor:pointer}",
    ".vm-ok{background:#143A27;color:#CDF26B}.vm-fix{background:#E9F6DA;color:#143A27}",
    ".vm-acts button:disabled{opacity:.45;cursor:default}",
    ".vm-banner{position:absolute;top:40px;left:10px;right:10px;background:rgba(255,255,255,.97);border-radius:16px;padding:10px 12px;box-shadow:0 8px 20px rgba(0,0,0,.18);font-size:12px;z-index:4;transform:translateY(-140%);transition:transform .4s ease}",
    ".vm-banner.on{transform:none}",
    ".vm-banner b{display:block;font-size:12.5px;color:#0F2A1C}",
    ".vm-cap{font-size:11px;color:#6F8275;background:#fff;border-radius:999px;padding:4px 10px;box-shadow:0 1px 3px rgba(0,0,0,.1)}",
    ".vm-wa{display:flex;flex-direction:column;align-items:center;gap:4px;background:#fff;border-radius:16px;padding:8px 12px;box-shadow:0 2px 8px rgba(0,0,0,.12)}",
    ".vm-wa-btn{border:0;border-radius:999px;padding:9px 16px;background:#1F8A4C;color:#fff;font-weight:800;font-size:13px;cursor:pointer}",
    ".vm-wa-btn:disabled{opacity:.5;cursor:default}",
    ".vm-wa small{font-size:11px;color:#6F8275}.vm-wa a{color:#1F5130;font-weight:700;cursor:pointer;text-decoration:underline}",
    ".vm-x{position:absolute;top:-8px;right:-8px;width:28px;height:28px;border-radius:50%;border:0;background:#fff;color:#0F2A1C;font-weight:800;cursor:pointer;box-shadow:0 2px 6px rgba(0,0,0,.25);z-index:5}"
  ].join("");
  document.head.appendChild(css);

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function hhmm() {
    var d = new Date();
    return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
  }
  function toast(msg) {
    var t = document.getElementById("toastBanner");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("error");
    t.style.display = "block";
    setTimeout(function () { t.style.display = "none"; }, 4500);
  }

  // ---------- telefon ----------
  var wrap = el("div", "vm-wrap");
  var phone = el("div", "vm-phone");
  var x = el("button", "vm-x", "×");
  x.type = "button";
  x.title = "Bağla";
  x.addEventListener("click", function () { wrap.classList.remove("on"); });
  var screen = el("div", "vm-screen");
  screen.appendChild(el("div", "vm-notch"));
  var status = el("div", "vm-status");
  var clock = el("span", null, hhmm());
  status.appendChild(clock);
  status.appendChild(el("span", null, "●●● 5G"));
  screen.appendChild(status);
  var banner = el("div", "vm-banner");
  screen.appendChild(banner);
  var head = el("div", "vm-head");
  var ava = el("div", "vm-ava", "E");
  var hTxt = el("div");
  var hName = el("b", null, "Voltİz Mobil");
  var hSub = el("span", null, "Energetik");
  hTxt.appendChild(hName);
  hTxt.appendChild(hSub);
  head.appendChild(ava);
  head.appendChild(hTxt);
  screen.appendChild(head);
  var body = el("div", "vm-body");
  screen.appendChild(body);
  var acts = el("div", "vm-acts");
  var bOk = el("button", "vm-ok", "Qəbul etdim");
  var bFix = el("button", "vm-fix", "Yerində yoxlayacam");
  bOk.type = bFix.type = "button";
  acts.appendChild(bOk);
  acts.appendChild(bFix);
  screen.appendChild(acts);
  phone.appendChild(x);
  phone.appendChild(screen);
  wrap.appendChild(phone);
  wrap.appendChild(el("div", "vm-cap", "NÜMAYİŞ · Voltİz Mobil tətbiqinin görünüşü (oflayn simulyasiya)"));

  // ---------- real WhatsApp (yarı-avtomatik): hazır mesajla WhatsApp açılır, «Göndər»-i istifadəçi basır ----------
  // Nömrə koda yazılmır: lokal static/mobil_config.json (gitignore) və ya brauzerdə (localStorage) saxlanılır.
  var WA_KEY = "voltiz_wa_phone";
  var waPhone = "";
  try { waPhone = localStorage.getItem(WA_KEY) || ""; } catch (_e) {}
  var wa = el("div", "vm-wa");
  var waBtn = el("button", "vm-wa-btn", "WhatsApp-da real göndər");
  waBtn.type = "button";
  var waInfo = el("small");
  var waNum = el("span");
  var waEdit = el("a", null, "nömrəni dəyiş");
  var waWeb = el("a", null, "WhatsApp Web");
  waInfo.appendChild(waNum);
  waInfo.appendChild(document.createTextNode(" · "));
  waInfo.appendChild(waEdit);
  waInfo.appendChild(document.createTextNode(" · "));
  waInfo.appendChild(waWeb);
  wa.appendChild(waBtn);
  wa.appendChild(waInfo);
  wrap.appendChild(wa);
  document.body.appendChild(wrap);

  function waDigits(v) { return String(v || "").replace(/[^\d]/g, ""); }
  function waShow() {
    var d = waDigits(waPhone);
    waNum.textContent = d ? "+" + d : "nömrə yazılmayıb";
    waBtn.disabled = !d;
  }
  fetch("/static/mobil_config.json", { cache: "no-store" })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (j) { if (j && j.whatsapp && !waPhone) { waPhone = String(j.whatsapp); waShow(); } })
    .catch(function () {});
  waShow();
  waEdit.addEventListener("click", function () {
    var v = window.prompt("Energetikin WhatsApp nömrəsi (məs. +994…):", waPhone ? "+" + waDigits(waPhone) : "+994");
    if (v === null) return;
    waPhone = waDigits(v);
    try { localStorage.setItem(WA_KEY, waPhone); } catch (_e) {}
    waShow();
  });
  function waText(info) {
    return [
      "Voltİz · İsraf aşkarlandı №" + info.no,
      info.title,
      "Artıq istehlak: " + info.kwh + " kVt·s",
      "Dövr: " + info.period + (info.part ? " · " + info.part : ""),
      info.owner ? "Məsul: " + info.owner : "",
      "Səbəb fərziyyədir — yerində yoxlayın. Qəbul etdinizsə «Qəbul» yazın."
    ].filter(Boolean).join("\n");
  }
  function waOpen(web) {
    if (!current) return;
    var d = waDigits(waPhone);
    if (!d) return;
    var t = encodeURIComponent(waText(current));
    if (web) window.open("https://wa.me/" + d + "?text=" + t, "_blank", "noopener");
    else window.location.href = "whatsapp://send?phone=" + d + "&text=" + t;
    markRow(current.no, "WhatsApp-da açıldı · " + hhmm());
    toast("İnsident №" + current.no + " WhatsApp-da hazır mesajla açıldı — «Göndər» basın.");
  }
  waBtn.addEventListener("click", function () { waOpen(false); });
  waWeb.addEventListener("click", function () { waOpen(true); });

  var current = null;

  function reply(text) {
    var m = el("div", "vm-me", text);
    body.appendChild(m);
    body.appendChild(el("div", "vm-time", hhmm() + " ✓✓"));
    body.scrollTop = body.scrollHeight;
  }
  function markRow(no, text) {
    var row = document.getElementById("inc-row-" + no);
    if (!row) return;
    var cell = row.cells[4];
    if (!cell) return;
    var old = cell.querySelector(".vm-badge");
    if (old) old.remove();
    cell.appendChild(document.createElement("br"));
    cell.appendChild(el("span", "vm-badge", text));
  }
  bOk.addEventListener("click", function () {
    if (!current) return;
    reply("Qəbul etdim, baxıram.");
    bOk.disabled = true;
    markRow(current.no, "📱 Qəbul etdi · " + hhmm());
    toast("Energetik №" + current.no + " bildirişini telefonda qəbul etdi (nümayiş).");
  });
  bFix.addEventListener("click", function () {
    if (!current) return;
    reply("Bu gün yerində yoxlayacam, nəticəni yazacam.");
    bFix.disabled = true;
    markRow(current.no, "📱 Yerində yoxlayacaq · " + hhmm());
    toast("Energetik №" + current.no + " üzrə yerində yoxlamanı planlaşdırdı (nümayiş).");
  });

  function send(info) {
    current = info;
    clock.textContent = hhmm();
    var ow = (info.owner || "məsul şəxs").split("(")[0].trim();
    hSub.textContent = "Energetik · " + (ow.length > 34 ? ow.slice(0, 33) + "…" : ow);
    ava.textContent = (info.owner || "E").trim().charAt(0).toUpperCase() || "E";
    body.textContent = "";
    bOk.disabled = bFix.disabled = false;
    banner.textContent = "";
    banner.appendChild(el("b", null, "Voltİz · İsraf aşkarlandı №" + info.no));
    banner.appendChild(document.createTextNode(info.title + " — " + info.kwh + " kVt·s"));
    var msg = el("div", "vm-msg");
    msg.appendChild(el("h4", null, "⚠ İsraf aşkarlandı · №" + info.no));
    msg.appendChild(el("div", null, info.title));
    msg.appendChild(el("div", "vm-k", info.kwh + " kVt·s"));
    msg.appendChild(el("div", null, "Dövr: " + info.period + (info.part ? " · " + info.part : "")));
    msg.appendChild(el("small", null, "Səbəb fərziyyədir — yerində yoxlayın. Tədbirdən sonra Voltİz qənaəti sayğacla ölçəcək."));
    body.appendChild(msg);
    body.appendChild(el("div", "vm-time", hhmm()));
    wrap.classList.add("on");
    setTimeout(function () { banner.classList.add("on"); }, 250);
    setTimeout(function () { banner.classList.remove("on"); }, 3200);
    markRow(info.no, "📱 Göndərildi · " + hhmm());
    toast("İnsident №" + info.no + " energetikin telefonuna göndərildi (Voltİz Mobil, nümayiş).");
    waAuto(info);
  }
  // Açar .env-dədirsə (CALLMEBOT_APIKEY) — eyni mesaj energetikin real WhatsApp-ına avtomatik gedir (internet lazımdır)
  var waCfg = null;
  fetch("/api/mobil/whatsapp").then(function (r) { return r.ok ? r.json() : null; }).then(function (j) { waCfg = j; }).catch(function () {});
  // Avtomatik API qurulmayıbsa: «Mobilə göndər» → 1,5 san sonra WhatsApp öz nömrənizə hazır mesajla açılır (Enter = göndər).
  var WA_OPEN_KEY = "voltiz_wa_autoopen";
  var waAutoOpen = true;
  try { waAutoOpen = localStorage.getItem(WA_OPEN_KEY) !== "0"; } catch (_e) {}
  var waTgl = el("label");
  waTgl.style.cssText = "display:flex;align-items:center;gap:6px;font-size:11px;color:#1F5130;cursor:pointer";
  var waChk = document.createElement("input");
  waChk.type = "checkbox";
  waChk.checked = waAutoOpen;
  waChk.addEventListener("change", function () {
    waAutoOpen = waChk.checked;
    try { localStorage.setItem(WA_OPEN_KEY, waAutoOpen ? "1" : "0"); } catch (_e) {}
  });
  waTgl.appendChild(waChk);
  waTgl.appendChild(document.createTextNode("göndərəndə WhatsApp avtomatik açılsın"));
  wa.appendChild(waTgl);
  function waAuto(info) {
    if (!waCfg || !waCfg.configured) {
      if (waAutoOpen && waDigits(waPhone)) setTimeout(function () { if (current === info) waOpen(false); }, 1500);
      return;
    }
    fetch("/api/mobil/whatsapp", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: waText(info) }) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (j && j.sent) {
          markRow(info.no, "WhatsApp ✓ " + (j.phone || "") + " · " + hhmm());
          toast("İnsident №" + info.no + " energetikin WhatsApp-ına avtomatik göndərildi (" + (j.phone || "") + ").");
        } else {
          toast("WhatsApp avtomatik getmədi (" + ((j && j.reason) || "xəta") + ") — «WhatsApp-da real göndər» düyməsindən istifadə edin.");
        }
      })
      .catch(function () { toast("WhatsApp avtomatik getmədi (şəbəkə) — «WhatsApp-da real göndər» düyməsindən istifadə edin."); });
  }

  // ---------- insident cədvəlinə düymə ----------
  function rowInfo(tr) {
    var c = tr.cells;
    var periodCell = c[1];
    var part = periodCell.querySelector(".pill") ? periodCell.querySelector(".pill").textContent.trim() : "";
    var period = periodCell.childNodes.length ? String(periodCell.childNodes[0].textContent || "").trim() : "";
    return {
      no: (c[0].textContent || "").replace(/[^\d]/g, ""),
      period: period,
      part: part,
      title: (c[2].textContent || "").trim(),
      kwh: (c[3].textContent || "").trim(),
      owner: (c[4].childNodes.length ? String(c[4].childNodes[0].textContent || "") : "").trim()
    };
  }
  function decorate() {
    var tb = document.querySelector("#incTable tbody");
    if (!tb) return;
    tb.querySelectorAll("tr[id^='inc-row-']").forEach(function (tr) {
      var last = tr.cells[tr.cells.length - 1];
      if (!last || last.querySelector(".vm-send")) return;
      var b = el("button", "vm-send", "📱 Mobilə göndər");
      b.type = "button";
      b.title = "Məsul energetikin telefonuna anlıq bildiriş (Voltİz Mobil — nümayiş)";
      b.addEventListener("click", function () { send(rowInfo(tr)); });
      last.appendChild(b);
    });
    var pill = document.getElementById("incTgStatusPill");
    if (pill && !pill.querySelector(".vm-pill") && /qoşulmayıb/.test(pill.textContent || "")) {
      pill.textContent = "";
      pill.appendChild(el("span", "vm-pill", "📱 Energetikə anlıq bildiriş: Voltİz Mobil (nümayiş rejimi)"));
    }
    var rail = document.getElementById("railTgInfo");
    if (rail && /qoşulmayıb/.test(rail.textContent || "")) {
      rail.textContent = "📱 Mobil bildiriş";
      rail.title = "Energetikə anlıq bildiriş — Voltİz Mobil (nümayiş rejimi)";
      rail.classList.remove("warn");
    }
  }
  var pending = false;
  new MutationObserver(function () {
    if (pending) return;
    pending = true;
    setTimeout(function () { pending = false; decorate(); }, 50);
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  decorate();
})();
