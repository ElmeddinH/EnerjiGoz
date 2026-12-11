/* Voltİz Enterprise — Analitik Enerji İş Masası & IPMVP M&V SPA Mühərriki (100% Oflayn) */
(function () {
  "use strict";

  const AZ_MONTHS = ["Yan", "Fev", "Mar", "Apr", "May", "İyn", "İyl", "Avq", "Sen", "Okt", "Noy", "Dek"];
  // T28: modebar yalnız hover-də; düymələr: zoom, reset, PNG
  const PLOT_CFG = {
    responsive: true,
    displaylogo: false,
    displayModeBar: "hover",
    modeBarButtons: [["zoom2d", "resetScale2d", "toImage"]],
    toImageButtonOptions: { format: "png", filename: "voltiz_qrafik", scale: 2 },
  };
  // T28b: Plotly 4 sətir şəklində "title" qəbul etmir (ox başlıqları görünmürdü) → { text }; başlıqlı oxda automargin
  function plotNormTitles(layout, inScene) {
    if (!layout || typeof layout !== "object") return;
    if (typeof layout.title === "string") layout.title = { text: layout.title };
    Object.keys(layout).forEach((k) => {
      const v = layout[k];
      if (!v || typeof v !== "object") return;
      if (/^scene\d*$/.test(k)) plotNormTitles(v, true);
      else if (/^[xyz]axis\d*$/.test(k)) {
        if (typeof v.title === "string") v.title = { text: v.title };
        if (!inScene && v.title && v.title.text && v.automargin === undefined) v.automargin = true;
      }
    });
  }
  function plotNormTrace(t) {
    if (!t || typeof t !== "object") return;
    [t.colorbar, t.marker && t.marker.colorbar].forEach((cb) => {
      if (cb && typeof cb.title === "string") cb.title = { text: cb.title };
    });
  }
  if (window.Plotly && !window.Plotly.__t28b) {
    ["react", "newPlot"].forEach((fn) => {
      const orig = window.Plotly[fn];
      window.Plotly[fn] = function (gd, data, layout, cfg) {
        if (Array.isArray(data)) data.forEach(plotNormTrace);
        plotNormTitles(layout, false);
        return orig.call(this, gd, data, layout, cfg);
      };
    });
    window.Plotly.__t28b = true;
  }
  const BASE_FONT = { family: '"Segoe UI Variable Text","Segoe UI",system-ui,Arial,sans-serif', color: "#12261A" };

  // Kodları insan dilinə çevirən lüğət (münsif və operator üçün)
  const CODE_INFO = {
    WEEKEND: { label: "Həftəsonu və bayram günləri rejimi", short: "Həftəsonu və bayram günləri rejimi" },
    HEATER: { label: "Fərdi elektrik qızdırıcıları", short: "Fərdi qızdırıcılar" },
    SIMUL_HC: { label: "Eyni anda isitmə və soyutma", short: "İsitmə + soyutma" },
    CHILLER_DEGRADE: { label: "Çillerin səmərəliliyi düşür", short: "Çiller zəifləyir" },
    COOL_SETPOINT: { label: "Soyutma həddən aşağı qurulub", short: "Aşağı soyutma həddi" },
    OVERHEAT: { label: "Həddən artıq isitmə", short: "Artıq isitmə" },
    NIGHT_AC: { label: "İş vaxtından sonra kondisioner açıq qalır", short: "Gecə/axşam kondisioner" },
    NIGHT_HEAT: { label: "İş vaxtından sonra isitmə açıq qalır", short: "Gecə/axşam isitmə" },
    NIGHT_SCHED: { label: "İş vaxtından sonra işıq/AHU sönmür", short: "Gecə/axşam qrafiki" },
    CYCLING: { label: "Dövri qoşulan cihaz (boyler/kompressor)", short: "Dövri yük" },
    CONSTANT: { label: "Söndürülməyən daimi yük", short: "Daimi yük" },
    EARLY_START: { label: "Sistem səhər çox tez işə düşür", short: "Erkən start" },
    // T11: EnerjiGöz mühərrikinin əlavə kodları
    LOW_OCC: { label: "Adam az, sərfiyyat azalmır", short: "Az adam" },
    UNEXPLAINED: { label: "İzahsız artım (insan sayı və hava ilə izah olunmur)", short: "İzahsız artım" },
    SPIKE: { label: "Qısa müddətli sıçrayış", short: "Sıçrayış" },
    CHRONIC_SCHED: { label: "HVAC cədvəli iş saatından kənar işləyir (xronik)", short: "Xronik cədvəl" },
  };
  // WEEKEND il boyu ola bilər (hər həftəsonu) və ya bir neçə ay (EnerjiGöz mühərriki dövrü özü tapır)
  const isAllYearWeekend = (f) => f.code === "WEEKEND" && daysSpan(f.start, f.end) >= 300;
  const durationText = (f) => (isAllYearWeekend(f) ? "hər həftəsonu və bayram" : f.code === "WEEKEND" ? `${daysSpan(f.start, f.end)} gün (qeyri-iş günləri)` : `${daysSpan(f.start, f.end)} gün`);
  const codeLabel = (c) => (CODE_INFO[c] && CODE_INFO[c].label) || c;
  const codeShort = (c) => (CODE_INFO[c] && CODE_INFO[c].short) || c;
  const stripHyp = (t) => String(t || "").replace(/\s*\(fərziyyə\)\s*$/i, "");

  // Texniki terminlərin sadə izahı (ⓘ ipucları)
  const GLOSSARY = {
    eui: "EUI — 1 m² sahəyə düşən illik enerji. Binaları ölçüsündən asılı olmadan müqayisə etməyə imkan verir.",
    ipmvp: "IPMVP Seçim C — beynəlxalq qənaət ölçmə protokolu. Tədbirdən sonra əsas sayğacla real qənaəti ölçür, təxmin etmir.",
    nmbe: "Modelin sistematik meyli (NMBE): il ərzində proqnoz faktikidən orta hesabla nə qədər çox və ya az göstərir. 0-a yaxın olmalıdır.",
    cvrmse: "Modelin orta xətası (CV(RMSE)). ASHRAE Guideline 14 saatlıq model üçün ≤30% tələb edir — nə qədər aşağıdırsa, model o qədər dəqiqdir.",
    bes: "BES — binanın enerji sinfi (A ən yaxşı, G ən pis). 1 m²-yə düşən illik sərfiyyata görə təyin olunur.",
    pfconf: "Əminlik bütün obyektlərdə eyni formula ilə hesablanır: hər tapıntının etibarlılıq səviyyəsi (yüksək / orta / aşağı) onun israfına görə çəkilib orta götürülür.",
    normal: "Normallaşdı — epizod bitəndən sonra sayğac normala qayıdıb (ölçülüb), amma kimin hansı tədbiri gördüyü qeydə alınmayıb. Tədbirlə təsdiq — İnsident bölməsində tədbir tarixi və icraçı yazılıb, ölçmə həmin tarixdən aparılıb.",
    kt_found: "Yerləşdirilmiş nasazlığın dövrü ilə kəsişən, ondan ≤2 dəfə uzun və günün hissəsi düz olan sətir varsa — tapılıb (rəsmi qayda).",
    kt_kwh: "Tapılan kVt·s yerləşdirilmiş həqiqi həcmdən ən çox 30% fərqlənirsə — düz sayılır.",
    kt_fp: "Heç bir həqiqi nasazlıqla üst-üstə düşməyən sətir — yanlış həyəcan.",
    kt_class: "Tapılan sətrin səbəb kodu yerləşdirilən nasazlıq tipinə uyğundurmu (məs. gecə kondisioneri → «gecə kondisioner»).",
    kt_weak: "Nasazlığın gücü həmin saatların normal küyünün 0.5, 1 və 2 qatı olanda neçə faizi tapılır.",
    scen: "Ehtiyatlı: tədbir gec görülür və 70% effekt verir. Gözlənilən: standart reaksiya, problem tam aradan qalxır. Yuxarı hədd: bütün epizodlar hər il təkrarlansa və hamısı aradan qaldırılsa.",
  };
  const tip = (key) => `<span class="tip" tabindex="0" data-tip="${esc(GLOSSARY[key] || key)}">i</span>`;

  // Tarix oxlarında "Jan 2025" əvəzinə "Yan", "Fev"…
  function azMonthAxis(extra = {}) {
    const b = (state.dashboard && state.dashboard.building) || {};
    const y0 = Number(String(b.date_start || "2025").slice(0, 4)) || 2025;
    const y1 = Number(String(b.date_end || y0).slice(0, 4)) || y0;
    const vals = [];
    const text = [];
    for (let y = y0; y <= y1 + 1; y += 1) {
      for (let m = 0; m < 12; m += 1) {
        vals.push(`${y}-${String(m + 1).padStart(2, "0")}-01`);
        text.push(m === 0 && y !== y0 ? `${AZ_MONTHS[m]} ${y}` : AZ_MONTHS[m]);
      }
    }
    return Object.assign({ type: "date", tickmode: "array", tickvals: vals, ticktext: text, gridcolor: "#EDF2EA" }, extra);
  }

  function fmtDay(iso) {
    if (!iso) return "—";
    const parts = String(iso).split("-");
    return `${Number(parts[2])} ${AZ_MONTHS[Number(parts[1]) - 1] || parts[1]}`;
  }
  // T21 UI-1: dövr etiketi — illər eynidirsə "1 Yan – 31 Dek 2025", fərqlidirsə "31 Dek 2025 – 30 Dek 2026"
  function fmtPeriod(startIso, endIso) {
    const y0 = String(startIso || "").slice(0, 4);
    const y1 = String(endIso || "").slice(0, 4);
    if (y0 && y1 && y0 !== y1) return `${fmtDay(startIso)} ${y0} – ${fmtDay(endIso)} ${y1}`;
    return `${fmtDay(startIso)} – ${fmtDay(endIso)}${y1 ? ` ${y1}` : ""}`;
  }
  // GG.AA.İİİİ ↔ API-nin İİİİ-AA-GG formatı (API dəyişmir)
  function isoToAz(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    return m ? `${m[3]}.${m[2]}.${m[1]}` : "";
  }
  function azToIso(txt) {
    const t = String(txt || "").trim();
    if (!t) return null;
    const m = /^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$/.exec(t);
    if (!m) return undefined;
    const iso = `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}`;
    const d = new Date(iso + "T00:00:00");
    return Number.isNaN(d.getTime()) || d.getDate() !== Number(m[1]) ? undefined : iso;
  }
  function fmtStamp(ts) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(String(ts || ""));
    return m ? `${m[3]}.${m[2]}.${m[1]} ${m[4]}:${m[5]}` : String(ts || "");
  }
  // Eyni kodlu tapıntı daha əvvəl də varsa (məs. №5 və №6) — "təkrarlanıb"
  function isRepeat(f, list) {
    return (list || []).some((o) => o.code === f.code && o.no < f.no);
  }
  const LIVE_NO_BASE = 1000; // F1: canlı insidentlər № ≥ 1001 (storage.LIVE_NO_BASE)
  const INC_STATUS_AZ = { open: "Açıq", dispatched: "Məsula bildirildi", fixed: "Tədbir görüldü", escalated: "Eskalasiya", muted: "Səssiz" };
  const AUDIT_EVENT_AZ = { incident_update: "Status dəyişdi", stress_test: "Canlı sınaq", telegram_dispatch: "Telegram göndərildi", telegram_sync: "Telegram yeniləndi", workspace_upload: "Dataset yükləndi" };

  function daysSpan(a, b) {
    const ms = new Date(b) - new Date(a);
    return Number.isFinite(ms) ? Math.round(ms / 86400000) + 1 : 0;
  }
  function confPill(c) {
    if (c === "yüksək") return `<span class="pill pill-green">Yüksək</span>`;
    if (c === "orta") return `<span class="pill pill-amber">Orta</span>`;
    if (c === "aşağı") return `<span class="pill pill-gray" title="Tip qəti deyil — Sübut-da alternativ tip göstərilib">Aşağı</span>`;
    return `<span class="pill pill-gray">${esc(c || "—")}</span>`;
  }

  const state = {
    wsId: null,
    workspaces: [],
    telegram: { configured: false, masked_token: "", subscribers: [] },
    dashboard: null,
    forensics: null,
    twin: null,
    incidents: null,
    mv: null,
    activeView: "workbench",
    tsMode: "weekly",
    auxMode: "acf",
    selectedFindingNo: 1,
    selectedActNo: 1,
    floorLoad: null, // /floor_load — mərtəbə və avadanlıq yükü (simulyasiya)
    bina: null, // /bina.json — parametrik binanın təsviri
    twin3d: null, // three.js görünüşü (static/twin3d.js)
    twin3dWs: null,
    twin3dFailed: false,
    twin3dXray: new URLSearchParams(location.search).get("gorunus") === "daxili", // default: Fasad; tapıntı fokusunda Daxili
    twinFocusSystems: null, // Forensika → 3D: vurğulanan sistemlər (FINDING_SYSTEMS və ya tapıntının "system" sahəsi)
    twinFocusFinding: null,
    twinFocusPending: false,
  };

  function $(sel) {
    return document.querySelector(sel);
  }

  function esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtNum(val, digits = 0) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    const fixed = Number(val).toFixed(digits);
    const parts = fixed.split(".");
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, "\u202F");
    return parts.join(".");
  }

  let toastTimer = null;
  function showToast(msg, isError = false) {
    const el = $("#toastBanner");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("error", !!isError);
    el.style.display = "block";
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.style.display = "none";
    }, 3600);
  }

  // Brauzer xətalarını serverə (logs/client_errors.log) göndərir — Claude Code / mühəndis oxuya bilsin
  let clientLogCount = 0;
  function reportClientError(payload) {
    if (clientLogCount > 50) return;
    clientLogCount += 1;
    try {
      const body = JSON.stringify(Object.assign({ view: state.activeView, url: location.pathname }, payload));
      if (navigator.sendBeacon) {
        navigator.sendBeacon("/api/client-log", new Blob([body], { type: "application/json" }));
      } else {
        fetch("/api/client-log", { method: "POST", headers: { "Content-Type": "application/json" }, body }).catch(() => {});
      }
    } catch (_e) {}
  }
  window.addEventListener("error", (e) => {
    reportClientError({
      type: "js-error",
      message: e.message,
      source: e.filename,
      line: e.lineno,
      col: e.colno,
      stack: e.error && e.error.stack,
    });
  });
  window.addEventListener("unhandledrejection", (e) => {
    const r = e.reason || {};
    reportClientError({ type: "promise", message: r.message || String(r), stack: r.stack });
  });

  async function apiFetch(url, opts = {}) {
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      reportClientError({ type: "api", message: `${res.status} ${(opts.method || "GET")} ${url}: ${data.error || ""}` });
      throw new Error(data.error || `HTTP xətası (${res.status})`);
    }
    return data;
  }

  function hasWebGL() {
    try {
      const canvas = document.createElement("canvas");
      return !!(window.WebGLRenderingContext && (canvas.getContext("webgl") || canvas.getContext("experimental-webgl")));
    } catch (_e) {
      return false;
    }
  }
  const WEBGL_OK = hasWebGL();

  // ---------------- NAVİQASİYA & İŞ MÜHİTİ YÜKLƏNMƏSİ ----------------

  function switchView(viewName) {
    state.activeView = viewName;
    window.scrollTo(0, 0); // bölmə dəyişəndə yuxarıdan; konkret sətrə keçid çağıran özü sonra sürüşdürür
    document.querySelectorAll("#mainNav .nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    });
    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `view-${viewName}`);
    });

    // Görünən bölmədəki qrafikləri yenidən ölçüləndir və ya çək
    requestAnimationFrame(() => {
      if (viewName === "workbench" && state.dashboard) {
        renderMainTs();
        renderMonthlyAndHeatmap();
      } else if (viewName === "forensics" && state.forensics) {
        renderForensicsDetail();
        renderForensicsAuxCharts();
      } else if (viewName === "twin" && state.twin) {
        renderTwin3d();
        renderTwinProfile();
      } else if (viewName === "mv" && state.mv) {
        renderCusumChart();
        renderActsBars();
      } else if (viewName === "portfolio") {
        renderPortfolioView();
      }
      if (window.Plotly) {
        document.querySelectorAll(`#view-${viewName} .js-plotly-plot`).forEach((gd) => {
          try { window.Plotly.Plots.resize(gd); } catch (_e) {}
        });
      }
    });
  }

  function updateExportLinks(wsId) {
    const offUrl = `/api/workspaces/${encodeURIComponent(wsId)}/export/official.xlsx`;
    const fullUrl = `/api/workspaces/${encodeURIComponent(wsId)}/export/full.xlsx`;
    ["#btnExportOfficial", "#btnExportOfficial2"].forEach((id) => {
      const a = $(id);
      if (a) a.href = offUrl;
    });
    const af = $("#btnExportFull");
    if (af) af.href = fullUrl;
  }

  function updateRailStatus() {
    const ashEl = $("#railAshraeInfo");
    if (ashEl && state.dashboard && state.dashboard.model_validation) {
      const wh = state.dashboard.model_validation.WH || state.dashboard.model_validation.overall || {};
      const pass = wh.ashrae_pass ? "PASS" : "YOXLA";
      ashEl.textContent = `G14 ${pass} · CV ${wh.cvrmse_pct ?? "—"}%`;
      ashEl.title = `ASHRAE Guideline 14: ${pass} (CV(RMSE) ${wh.cvrmse_pct ?? "—"}%, ${state.dashboard.model_validation.WH ? "iş saatları" : "bütün saatlar"})`;
      ashEl.classList.toggle("warn", !wh.ashrae_pass);
    }
    const tgEl = $("#railTgInfo");
    if (tgEl) {
      if (state.telegram && state.telegram.configured) {
        const subs = (state.telegram.subscribers || []).length;
        tgEl.textContent = `Telegram · ${subs} abunəçi`;
        tgEl.title = `Telegram bot aktivdir: ${subs} abunəçi`;
        tgEl.classList.remove("warn");
      } else {
        tgEl.textContent = "Telegram qoşulmayıb";
        tgEl.title = "Telegram qoşulmayıb (administrator tokeni təyin etməlidir)";
        tgEl.classList.add("warn");
      }
      tgEl.hidden = !(state.telegram && state.telegram.configured); // T28: qoşulmayıbsa çip gizli
    }
    // T10-5: Telegram qoşulmayıbsa düymələr deaktiv + izah
    const tgOn = !!(state.telegram && state.telegram.configured);
    const syncBtn = $("#btnSyncTg");
    if (syncBtn) {
      syncBtn.disabled = !tgOn;
      syncBtn.hidden = !tgOn;
      syncBtn.title = tgOn ? "Telegram sinxron: bot cavablarını və abunəçiləri yenilə" : "Telegram qoşulmayıb (administrator tokeni təyin etməlidir)";
    }
  }

  async function initWorkspaces(preferredWsId = null) {
    try {
      const data = await apiFetch("/api/workspaces");
      state.workspaces = data.workspaces || [];
      state.telegram = data.telegram || { configured: false, subscribers: [] };

      const sel = $("#wsSelect");
      sel.innerHTML = state.workspaces
        .map((w) => `<option value="${esc(w.ws_id)}">${esc(w.name)} (${fmtNum(w.area_m2)} m²)</option>`)
        .join("");

      const target = preferredWsId || (state.workspaces[0] && state.workspaces[0].ws_id);
      if (target) {
        sel.value = target;
        await loadWorkspace(target);
      }
    } catch (err) {
      showToast(`İş mühitləri yüklənmədi: ${err.message}`, true);
    } finally {
      hideBoot();
    }
  }

  function hideBoot() {
    const ov = $("#bootOverlay");
    if (ov) ov.classList.add("hidden");
  }

  // ---------------- KOMANDA PALİTRASI (Ctrl+K) ----------------
  const cmd = { items: [], idx: 0 };

  function cmdBuildItems(q) {
    const query = (q || "").trim().toLowerCase();
    const views = Array.from(document.querySelectorAll("#mainNav .nav-btn")).map((b) => ({
      kind: "view",
      view: b.dataset.view,
      label: (b.querySelector(".nav-label") || b).textContent.trim(),
    }));
    const finds = ((state.dashboard && state.dashboard.findings_brief) || []).map((f) => ({
      kind: "finding",
      no: f.no,
      label: `№${f.no} · ${f.start} → ${f.end} · ${f.part}`,
      tag: `${fmtNum(f.waste_kwh)} kVt·s · ${f.cause || ""}`,
    }));
    const numQ = query.replace(/^(№|#|n)/, "");
    if (/^\d+$/.test(numQ)) {
      const exact = finds.filter((f) => String(f.no) === numQ);
      if (exact.length) return { views: [], finds: exact };
    }
    const match = (it) => !query || `${it.label} ${it.tag || ""}`.toLowerCase().includes(query);
    return { views: views.filter(match), finds: finds.filter(match) };
  }

  function cmdRender() {
    const box = $("#cmdResults");
    const { views, finds } = cmdBuildItems($("#cmdInput").value);
    cmd.items = [...views, ...finds];
    if (cmd.idx >= cmd.items.length) cmd.idx = Math.max(0, cmd.items.length - 1);
    if (!cmd.items.length) {
      box.innerHTML = `<div class="cmd-empty">Nəticə tapılmadı</div>`;
      return;
    }
    let i = 0;
    const row = (it) => {
      const n = i++;
      const ico = it.kind === "view" ? "▣" : "⚑";
      return `<div class="cmd-item ${n === cmd.idx ? "active" : ""}" data-i="${n}"><span class="cmd-ico">${ico}</span><span class="cmd-main"><span class="cmd-label">${esc(
        it.label
      )}</span>${it.tag ? `<span class="cmd-tag">${esc(it.tag)}</span>` : ""}</span><span class="cmd-enter">↵</span></div>`;
    };
    box.innerHTML =
      (views.length ? `<div class="cmd-group">Bölmələr</div>` + views.map(row).join("") : "") +
      (finds.length ? `<div class="cmd-group">Tapıntılar</div>` + finds.map(row).join("") : "");
    box.querySelectorAll(".cmd-item").forEach((el) => {
      el.addEventListener("click", () => cmdPick(Number(el.dataset.i)));
      el.addEventListener("mousemove", () => {
        if (cmd.idx !== Number(el.dataset.i)) {
          cmd.idx = Number(el.dataset.i);
          box.querySelectorAll(".cmd-item").forEach((x) => x.classList.toggle("active", Number(x.dataset.i) === cmd.idx));
        }
      });
    });
    const act = box.querySelector(".cmd-item.active");
    if (act) act.scrollIntoView({ block: "nearest" });
  }

  function cmdOpen() {
    const pal = $("#cmdPalette");
    if (!pal) return;
    pal.classList.add("open");
    const inp = $("#cmdInput");
    inp.value = "";
    cmd.idx = 0;
    cmdRender();
    setTimeout(() => inp.focus(), 10);
  }

  function cmdClose() {
    const pal = $("#cmdPalette");
    if (pal) pal.classList.remove("open");
  }

  function cmdPick(i) {
    const it = cmd.items[i];
    if (!it) return;
    cmdClose();
    if (it.kind === "view") {
      switchView(it.view);
    } else {
      state.selectedFindingNo = it.no;
      renderForensicsView();
      switchView("forensics");
    }
  }

  function bindCommandPalette() {
    const pal = $("#cmdPalette");
    if (!pal) return;
    const pill = $("#cmdSearchPill");
    if (pill) pill.addEventListener("click", cmdOpen);
    pal.addEventListener("click", (e) => {
      if (e.target === pal) cmdClose();
    });
    $("#cmdInput").addEventListener("input", () => {
      cmd.idx = 0;
      cmdRender();
    });
    $("#cmdInput").addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        cmd.idx = Math.min(cmd.items.length - 1, cmd.idx + 1);
        cmdRender();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        cmd.idx = Math.max(0, cmd.idx - 1);
        cmdRender();
      } else if (e.key === "Enter") {
        e.preventDefault();
        cmdPick(cmd.idx);
      }
    });
    document.addEventListener("keydown", (e) => {
      const tag = (document.activeElement && document.activeElement.tagName) || "";
      const typing = /INPUT|TEXTAREA|SELECT/.test(tag) && document.activeElement.id !== "cmdSearch";
      if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) {
        e.preventDefault();
        pal.classList.contains("open") ? cmdClose() : cmdOpen();
      } else if (e.key === "/" && !typing && !pal.classList.contains("open")) {
        e.preventDefault();
        cmdOpen();
      } else if (e.key === "Escape" && pal.classList.contains("open")) {
        cmdClose();
      }
    });
  }

  // Təhlilin gedişi: server ilk təhlil zamanı /api/health → analysis[wsId] mərhələsini verir
  // (növbədə / data oxunur / baza modeli qurulur …); gözləyərkən açılış ekranında və hero-da göstərilir.
  function watchAnalysis(wsId) {
    let stopped = false;
    let timer = null;
    const show = (msg) => {
      const boot = $("#bootStatus");
      if (boot) boot.textContent = msg;
      $("#wbVerdictText").textContent = msg;
    };
    const tick = async () => {
      if (stopped) return;
      try {
        const r = await fetch("/api/health", { cache: "no-store" });
        const h = r.ok ? await r.json() : null;
        const st = h && h.analysis && h.analysis[wsId];
        if (!stopped && st && st.stage === "queued") show("Təhlil növbədədir…");
        else if (!stopped && st && st.stage === "running") {
          show(`${st.step || "Hesablanır"}… · ${Math.round(st.elapsed_s || 0)} san`);
        }
      } catch (_) {
        /* server məşğuldur — növbəti dövrdə yenə soruşulur */
      }
      if (!stopped) timer = setTimeout(tick, 1000);
    };
    timer = setTimeout(tick, 300);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }

  async function loadWorkspace(wsId) {
    state.wsId = wsId;
    updateExportLinks(wsId);
    $("#wbVerdictText").textContent = "Fiziki baza modeli və 6-detektorlu forensika hesablanır…";
    const stopWatch = watchAnalysis(wsId);

    try {
      const [dash, foren, twin, inc, mv] = await Promise.all([
        apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/dashboard`),
        apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/forensics`),
        apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/twin`),
        apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/incidents`),
        fetchMvWithFormParams(wsId), // T8-3: simulyator sahələri ilə (orta israf fərziyyəsi default 5%)
      ]).finally(stopWatch);

      state.dashboard = dash;
      state.forensics = foren;
      state.twin = twin;
      state.incidents = inc;
      state.mv = mv;
      state.telegram = inc.telegram || state.telegram;

      const findings = foren.findings || [];
      state.selectedFindingNo = findings.length ? findings[0].no : null;
      const acts = mv.acts || [];
      const firstConfirmed = acts.find((a) => a.status === "təsdiqləndi") || acts.find((a) => a.status === "normallaşdı") || acts[0];
      state.selectedActNo = firstConfirmed ? firstConfirmed.no : null;

      $("#navFindingsCount").textContent = String(findings.length);
      updateRailStatus();

      state.floorLoad = null;
      apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/floor_load`)
        .then((fl) => {
          if (state.wsId !== wsId) return;
          state.floorLoad = fl;
          if (state.activeView === "twin") renderTwin3d();
        })
        .catch(() => {});

      exitReplayData();
      state.tovsiye = null;
      state.komanda = null;
      apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/tovsiye`)
        .then((tv) => {
          if (state.wsId !== wsId) return;
          state.tovsiye = tv;
          if (state.forensics) renderForensicsDetail();
          if (state.incidents) renderIncidentsView();
        })
        .catch(() => {});
      state.whatif = null;
      apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/komanda`)
        .then((km) => {
          if (state.wsId !== wsId) return;
          state.komanda = km;
          renderSensorPlan();
          renderNormPanel();
          return apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/whatif`);
        })
        .then((wi) => {
          if (!wi || state.wsId !== wsId) return;
          state.whatif = wi;
          renderWhatif();
        })
        .catch(() => {});

      renderWorkbench();
      renderForensicsView();
      renderTwinView();
      renderIncidentsView();
      renderMvView();
      renderPassportView();
      renderOfficialPreview();
      renderKorTestCard();
    } catch (err) {
      showToast(`Təhlil xətası: ${err.message}`, true);
    }
  }

  // ---------------- 1. ANALİTİK İŞ MASASI ----------------

  function severityPill(sev) {
    if (sev === "kritik") return `<span class="pill pill-red">Kritik</span>`;
    if (sev === "yüksək") return `<span class="pill pill-amber">Yüksək</span>`;
    return `<span class="pill pill-blue">Orta</span>`;
  }

  function renderWorkbench() {
    const d = state.dashboard;
    if (!d) return;
    const b = d.building;
    const k = d.kpis;
    const wh = (d.model_validation && (d.model_validation.WH || d.model_validation.overall)) || {};
    const ov = (d.model_validation && d.model_validation.overall) || {};

    const g14Limit = 30;
    $("#wbKpiGrid").innerHTML = `
      <div class="kpi-tile info">
        <div class="kpi-label">Bina il ərzində nə qədər işlətdi?</div>
        <div class="kpi-val">${fmtNum(b.annual_kwh)} <span class="kpi-unit">kVt·s</span></div>
        <div class="kpi-sub">${fmtNum(b.eui_kwh_m2, 1)} kVt·s/m² ${tip("eui")} · BES sinfi <b>${esc(k.bes_current_grade)}</b> ${tip("bes")}</div>
      </div>
      <div class="kpi-tile waste">
        <div class="kpi-label">Nə qədəri israf oldu?</div>
        <div class="kpi-val red">${fmtNum(k.detected_waste_kwh)} <span class="kpi-unit">kVt·s</span></div>
        <div class="kpi-sub">Hər 100 kVt·s-dən <b>${fmtNum(k.detected_waste_pct, 1)}</b>-i boşa · ≈ ${fmtNum(k.detected_waste_azn)} AZN</div>
      </div>
      <div class="kpi-tile save">
        <div class="kpi-label">Real nə qədər qənaət olar?</div>
        <div class="kpi-val green">${fmtNum(k.conservative_savings_azn)}–${fmtNum(k.base_savings_azn)} <span class="kpi-unit">AZN/il</span></div>
        <div class="kpi-sub">Ehtiyatlı – gözlənilən ssenari ${tip("scen")}</div>
      </div>
      <div class="kpi-tile save">
        <div class="kpi-label">Problem aradan qalxdımı?</div>
        <div class="kpi-val green">${fmtNum(k.confirmed_acts || 0)} / ${fmtNum(k.total_acts || 0)} <span class="kpi-unit">epizod</span></div>
        <div class="kpi-sub"><span class="only-full">${actsSentence(k)}</span><span class="only-sade">${fmtNum(k.confirmed_acts || 0)}-də sayğac normala qayıtdı</span> ${tip("normal")}</div>
      </div>
      <div class="kpi-tile info">
        <div class="kpi-label">Modelə güvənmək olar?</div>
        <div class="kpi-val">${wh.ashrae_pass ? "Bəli ✓" : "Yoxlanmalı"}</div>
        <div class="kpi-sub">Xəta ${wh.cvrmse_pct ?? "—"}% <span class="only-full">(${d.model_validation && d.model_validation.WH ? "iş saatları" : "bütün saatlar"}; icazə: ≤${g14Limit}%)</span><span class="only-sade">(icazə ≤${g14Limit}%)</span> ${tip("cvrmse")}</div>
      </div>
    `;

    // Data xəbərdarlıqları (məs. iş günü sütunu yoxdur → təqvimdən); mətn API-dən gəlir
    const warnEl = $("#wbDataWarnings");
    const warns = d.data_warnings || [];
    warnEl.innerHTML = warns.map((w) => `<div class="data-warn">${esc(w.text)}</div>`).join("");
    warnEl.hidden = !warns.length;

    const vEl = $("#wbVerdictText");
    if ((k.findings_count || 0) > 0) {
      vEl.innerHTML = `<b>${k.findings_count} problem</b> tapıldı → <b>${fmtNum(k.detected_waste_kwh)} kVt·s</b> artıq sərfiyyat
        (illik yükün <b>${fmtNum(k.detected_waste_pct, 1)}%</b>-i, ≈ <b>${fmtNum(k.detected_waste_azn)} AZN</b>)
        <span class="verdict-chip">${esc(b.name)} · ${fmtNum(b.area_m2)} m² · ${b.floors} mərtəbə · ${fmtPeriod(b.date_start, b.date_end)} · ${fmtNum(b.total_hours)} saat</span>`;
    } else {
      vEl.innerHTML = `${esc(k.verdict)} <span class="verdict-chip">${esc(b.name)} · ${fmtNum(b.total_hours)} saat</span>`;
    }

    const tbody = $("#wbFindingsTable tbody");
    const rows = d.findings_brief || [];
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;padding:18px;color:#2E7D4F;font-weight:700;">✓ ${esc(k.verdict)}</td></tr>`;
    } else {
      const total = rows.reduce((a, f) => a + (f.waste_kwh || 0), 0) || 1;
      const maxW = Math.max(...rows.map((f) => f.waste_kwh || 0), 1);
      tbody.innerHTML = rows
        .map((f) => {
          const share = (100 * (f.waste_kwh || 0)) / total;
          return `
        <tr class="clickable-row ${state.selectedFindingNo === f.no ? "selected-row" : ""}" data-fno="${f.no}">
          <td><span class="no-badge">${f.no}</span></td>
          <td><div class="prob-title">${esc(codeLabel(f.code))}</div><div class="prob-sub">${isRepeat(f, rows) ? "<b>təkrarlanıb</b> · " : ""}${esc(stripHyp(f.cause))}</div></td>
          <td style="white-space:nowrap;"><div class="prob-title">${fmtDay(f.start)} – ${fmtDay(f.end)}</div><div class="prob-sub">${durationText(f)} · ${esc(f.part)}</div></td>
          <td style="min-width:170px;"><div class="share-row"><b>${fmtNum(f.waste_kwh)}</b><span class="prob-sub">${fmtNum(share, 1)}%</span></div><div class="share-bar"><span style="width:${((100 * (f.waste_kwh || 0)) / maxW).toFixed(1)}%"></span></div></td>
          <td style="font-weight:700;white-space:nowrap;">${fmtNum(f.waste_azn)} AZN</td>
          <td>${confPill(f.confidence)}</td>
          <td><button class="btn btn-sm" data-open-forensic="${f.no}">Bax →</button></td>
        </tr>`;
        })
        .join("");

      tbody.querySelectorAll("tr[data-fno]").forEach((tr) => {
        tr.addEventListener("click", () => {
          state.selectedFindingNo = Number(tr.dataset.fno);
          switchView("forensics");
        });
      });
    }

    if (state.activeView === "workbench") {
      renderMainTs();
      renderMonthlyAndHeatmap();
    }
    renderLoopSteps();
    startLivePolling();
  }

  // "7 epizoddan 5-də sayğac normala qayıtdı · 1-i tədbirlə təsdiqli" — hamısı API-dən
  function actsSentence(k) {
    return `${fmtNum(k.total_acts || 0)} epizoddan ${fmtNum(k.confirmed_acts || 0)}-də sayğac normala qayıtdı · ${fmtNum(k.verified_acts || 0)}-i tədbirlə təsdiqli`;
  }

  // Qapalı dövrə: israf tapıldı → məsula getdi → qənaət ölçüldü (hamısı sayğac datasından)
  function renderLoopSteps() {
    const box = $("#wbLoopSteps");
    const d = state.dashboard;
    if (!box || !d) return;
    const k = d.kpis || {};
    // T28: 2-ci addım — /incidents-dən məsulu təyin olunmuş insidentlərin sayı (Telegram mətni yox)
    const incs = (state.incidents && state.incidents.incidents) || [];
    const assigned = incs.filter((it) => String(it.owner || "").trim()).length;
    const steps = [
      {
        view: "forensics",
        done: (k.findings_count || 0) > 0,
        title: "İsraf tapıldı",
        sub: `${fmtNum(k.findings_count || 0)} epizod · ${fmtNum(k.detected_waste_kwh || 0)} kVt·s`,
      },
      {
        view: "incidents",
        done: assigned > 0,
        title: "Məsul müəyyən edildi",
        sub: assigned > 0 ? `${fmtNum(assigned)} insident üçün məsul müəyyən edilib (kataloqdan)` : "Gözləyir",
      },
      {
        view: "mv",
        done: (k.confirmed_acts || 0) > 0,
        title: "Qənaət ölçüldü",
        sub: actsSentence(k),
      },
    ];
    box.innerHTML = steps
      .map(
        (st, i) => `
      <div class="loop-step ${st.done ? "done" : ""}" data-go="${st.view}" role="button" tabindex="0">
        <div class="loop-num">${st.done ? "✓" : i + 1}</div>
        <div><div class="loop-title">${esc(st.title)}</div><div class="loop-sub">${esc(st.sub)}</div></div>
        <span class="loop-arrow">→</span>
      </div>`
      )
      .join("");
    box.querySelectorAll(".loop-step").forEach((el) => {
      el.addEventListener("click", () => switchView(el.dataset.go));
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter") switchView(el.dataset.go);
      });
    });
  }


  // T10-7: "Saatlıq" — defolt ən böyük tapıntının ilk 14 günü; ≥31 gün görünəndə gündəlik maks/min zərf, qısa aralıqda saatlıq.
  // Bütün rəqəmlər /dashboard → hourly_series-dən; brauzer yalnız günlərə qruplaşdırır.
  const HOURLY_ENVELOPE_DAYS = 31;
  function hourlyDefaultRange(d) {
    const fb = (d.findings_brief || []).filter((f) => f.code !== "WEEKEND");
    const pool = fb.length ? fb : d.findings_brief || [];
    const top = pool.slice().sort((a, b) => b.waste_kwh - a.waste_kwh)[0];
    const t0 = top ? new Date(`${top.start}T00:00:00Z`) : new Date(`${d.hourly_series.ts[0].slice(0, 10)}T00:00:00Z`);
    const t1 = new Date(t0.getTime() + 14 * 86400000);
    const iso = (t) => t.toISOString().slice(0, 16).replace("T", " ");
    return [iso(t0), iso(t1)];
  }
  function hourlyEnvelope(hs) {
    if (hs._env) return hs._env;
    const m = new Map();
    hs.ts.forEach((t, i) => {
      const k = t.slice(0, 10);
      const r = m.get(k) || { amax: -Infinity, amin: Infinity, bmax: -Infinity, bmin: Infinity };
      const a = hs.actual_kw[i];
      const b = hs.baseline_kw[i];
      if (a !== null && a !== undefined) { r.amax = Math.max(r.amax, a); r.amin = Math.min(r.amin, a); }
      if (b !== null && b !== undefined) { r.bmax = Math.max(r.bmax, b); r.bmin = Math.min(r.bmin, b); }
      m.set(k, r);
    });
    const days = Array.from(m.keys()).sort();
    const fin = (v) => (Number.isFinite(v) ? Math.round(v * 10) / 10 : null);
    hs._env = {
      days: days.map((k) => `${k} 12:00`),
      amax: days.map((k) => fin(m.get(k).amax)),
      amin: days.map((k) => fin(m.get(k).amin)),
      bmax: days.map((k) => fin(m.get(k).bmax)),
      bmin: days.map((k) => fin(m.get(k).bmin)),
    };
    return hs._env;
  }
  function hourlyTraces(hs, envelope) {
    if (envelope) {
      const e = hourlyEnvelope(hs);
      return [
        { x: e.days, y: e.amin, type: "scatter", mode: "lines", line: { width: 0, color: "#12261A" }, showlegend: false, hoverinfo: "skip" },
        { x: e.days, y: e.amax, type: "scatter", mode: "lines", name: "Faktiki: gündəlik maks–min", line: { width: 1, color: "#12261A" }, fill: "tonexty", fillcolor: "rgba(18, 38, 26, 0.22)", hovertemplate: "Faktiki maks: %{y:,.0f} kVt<extra></extra>" },
        { x: e.days, y: e.bmax, type: "scatter", mode: "lines", name: "Gözlənilən: gündəlik maks / min", line: { color: "#5F7A99", width: 1.6, dash: "dot" }, hovertemplate: "Gözlənilən maks: %{y:,.0f} kVt<extra></extra>" },
        { x: e.days, y: e.bmin, type: "scatter", mode: "lines", showlegend: false, line: { color: "#5F7A99", width: 1.6, dash: "dot" }, hovertemplate: "Gözlənilən min: %{y:,.0f} kVt<extra></extra>" },
      ];
    }
    if (!hs._wasteTop) {
      hs._wasteTop = hs.actual_kw.map((a, i) => {
        const b = hs.baseline_kw[i];
        return a === null || b === null || a === undefined || b === undefined ? b : Math.max(a, b);
      });
    }
    return [
      { x: hs.ts, y: hs.baseline_kw, type: "scatter", mode: "lines", line: { width: 0, color: "#5F7A99" }, showlegend: false, hoverinfo: "skip" },
      { x: hs.ts, y: hs._wasteTop, type: "scatter", mode: "lines", name: "Saatlıq israf", line: { width: 0, color: "#B8502F" }, fill: "tonexty", fillcolor: "rgba(184, 80, 47, 0.25)", hoverinfo: "skip" },
      { x: hs.ts, y: hs.actual_kw, type: "scatter", mode: "lines", name: "Faktiki, kVt", line: { color: "#12261A", width: 1.2 }, hovertemplate: "Faktiki: %{y:,.1f} kVt<extra></extra>" },
      { x: hs.ts, y: hs.baseline_kw, type: "scatter", mode: "lines", name: "Gözlənilən (model), kVt", line: { color: "#5F7A99", width: 1.6, dash: "dot" }, hovertemplate: "Gözlənilən: %{y:,.1f} kVt<extra></extra>" },
    ];
  }
  function renderHourlyTs(el, d, shapes, bandLabels) {
    const hs = d.hourly_series;
    const span = (r) => (new Date(String(r[1]).replace(" ", "T")) - new Date(String(r[0]).replace(" ", "T"))) / 86400000;
    if (!state.hourlyRange || state.hourlyRangeWs !== state.wsId) {
      state.hourlyRange = hourlyDefaultRange(d);
      state.hourlyRangeWs = state.wsId;
    }
    // Saatlıq rejimdə gün işarələri (AZ ay adı); addım görünən aralığa görə — dəyişəndə yenidən çəkilir
    const tickKey = (range) => {
      const sp = span(range);
      return sp >= HOURLY_ENVELOPE_DAYS ? 0 : sp <= 10 ? 1 : sp <= 20 ? 2 : 4;
    };
    const dayTicks = (step) => {
      const vals = [];
      const text = [];
      const t0 = new Date(`${hs.ts[0].slice(0, 10)}T00:00:00Z`);
      const t1 = new Date(`${hs.ts[hs.ts.length - 1].slice(0, 10)}T00:00:00Z`);
      for (let t = t0, i = 0; t <= t1; t = new Date(t.getTime() + 86400000), i += 1) {
        if (i % step) continue;
        vals.push(`${t.toISOString().slice(0, 10)} 00:00`);
        text.push(`${t.getUTCDate()} ${AZ_MONTHS[t.getUTCMonth()]}`);
      }
      return { tickmode: "array", tickvals: vals, ticktext: text };
    };
    const draw = (range) => {
      const tk = tickKey(range);
      const env = tk === 0;
      el._hourlyKey = tk;
      window.Plotly.react(
        el,
        hourlyTraces(hs, env),
        {
          font: BASE_FONT,
          separators: ". ",
          margin: { l: 54, r: 18, t: 58, b: 36 },
          paper_bgcolor: "#FFFFFF",
          plot_bgcolor: "#FFFFFF",
          legend: { orientation: "h", y: 1.1, yanchor: "bottom", x: 1, xanchor: "right", font: { size: 12 } },
          xaxis: azMonthAxis(Object.assign(env ? {} : dayTicks(tk), {
            hoverformat: env ? "%d.%m.%Y" : "%d.%m.%Y %H:00",
            range,
            rangeslider: { visible: true, thickness: 0.07 },
            rangeselector: {
              x: 0, y: 1.1, yanchor: "bottom", bgcolor: "#EEF3EC", activecolor: "#CDF26B", font: { size: 11.5 },
              buttons: [
                { step: "day", stepmode: "backward", count: 7, label: "1 həftə" },
                { step: "day", stepmode: "backward", count: 14, label: "2 həftə" },
                { step: "month", stepmode: "backward", count: 1, label: "1 ay" },
                { step: "all", label: "Bütün il" },
              ],
            },
          })),
          yaxis: { title: env ? "Gündəlik maks/min, kVt" : "Saatlıq güc, kVt", gridcolor: "#E3EAE0", rangemode: "tozero" },
          shapes,
          annotations: bandLabels,
          hovermode: "x unified",
        },
        PLOT_CFG
      );
    };
    draw(state.hourlyRange);
    if (!el._hourlyBound) {
      el._hourlyBound = true;
      el.on("plotly_relayout", (ev) => {
        if (state.tsMode !== "hourly" || !state.dashboard) return;
        let r = null;
        if (ev["xaxis.range"]) r = ev["xaxis.range"];
        else if (ev["xaxis.range[0]"] !== undefined) r = [ev["xaxis.range[0]"], ev["xaxis.range[1]"]];
        else if (ev["xaxis.autorange"]) r = [state.dashboard.hourly_series.ts[0], state.dashboard.hourly_series.ts.slice(-1)[0]];
        if (!r) return;
        state.hourlyRange = r;
        if (tickKey(r) !== el._hourlyKey) renderMainTs();
      });
    }
  }

  function renderMainTs() {
    if (!window.Plotly || !state.dashboard) return;
    const d = state.dashboard;
    const el = $("#chartMainTs");
    // T28: izah mətni rejimə uyğun ("Yalnız fərq" — gündəlik sütunlar)
    const tsSub = el.closest(".panel") && el.closest(".panel").querySelector(".panel-header .panel-subtitle");
    if (tsSub) {
      if (tsSub.dataset.orig === undefined) tsSub.dataset.orig = tsSub.innerHTML;
      tsSub.innerHTML = state.tsMode === "residual"
        ? `Hər sütun = 1 gün. <b class="lg-terra">Qırmızı</b> — gözləniləndən artıq işlənən kVt·s (israf), <b>boz</b> — az. Zolaqlar (№) tapılmış problemlərdir. Saatlıq fərq — ⤢ tam ekranda.`
        : tsSub.dataset.orig;
    }
    const shapes = (d.findings_brief || [])
      .filter((f) => f.code !== "WEEKEND")
      .map((f) => ({
        type: "rect",
        xref: "x",
        yref: "paper",
        x0: f.start,
        x1: f.end,
        y0: 0,
        y1: 1,
        fillcolor: "rgba(184, 80, 47, 0.08)",
        line: { width: 0 },
      }));
    const bandLabels = (d.findings_brief || [])
      .filter((f) => f.code !== "WEEKEND")
      .map((f) => {
        const mid = new Date((new Date(f.start).getTime() + new Date(f.end).getTime()) / 2).toISOString().slice(0, 10);
        return {
          x: mid,
          y: 1,
          xref: "x",
          yref: "paper",
          yanchor: "bottom",
          text: `№${f.no}`,
          showarrow: false,
          font: { size: 11, color: "#B8502F" },
          hovertext: codeLabel(f.code),
        };
      });
    const tsLayout = (ytitle, extra = {}) =>
      Object.assign(
        {
          font: BASE_FONT,
          separators: ". ",
          margin: { l: 62, r: 18, t: 28, b: 36 },
          paper_bgcolor: "#FFFFFF",
          plot_bgcolor: "#FFFFFF",
          legend: { orientation: "h", y: -0.12, x: 0, font: { size: 12 } },
          xaxis: azMonthAxis(),
          yaxis: { title: ytitle, gridcolor: "#E3EAE0", rangemode: "tozero" },
          shapes,
          annotations: bandLabels,
          hovermode: "x unified",
        },
        extra
      );

    if (state.tsMode === "weekly") {
      const ds = d.daily_series;
      const wk = new Map();
      ds.dates.forEach((dt, i) => {
        const dd = new Date(dt + "T00:00:00Z");
        const dow = (dd.getUTCDay() + 6) % 7;
        const key = new Date(dd.getTime() - dow * 86400000).toISOString().slice(0, 10);
        const r = wk.get(key) || { a: 0, b: 0, e: 0, n: 0 };
        r.n += 1;
        r.a += ds.actual_kwh[i] || 0;
        r.b += ds.baseline_kwh[i] || 0;
        r.e += Math.max(0, ds.excess_kwh[i] || 0);
        wk.set(key, r);
      });
      const keys = Array.from(wk.keys())
        .sort()
        .filter((x) => wk.get(x).n === 7);
      const vals = keys.map((x) => wk.get(x));
      window.Plotly.react(
        el,
        [
          {
            x: keys,
            y: vals.map((v) => v.e),
            type: "bar",
            name: "İsraf (həftəlik)",
            marker: { color: "rgba(184, 80, 47, 0.75)" },
            hovertemplate: "İsraf: +%{y:,.0f} kVt·s<extra></extra>",
          },
          {
            x: keys,
            y: vals.map((v) => v.b),
            type: "scatter",
            mode: "lines",
            name: "Gözlənilən (model)",
            line: { color: "#5F7A99", width: 2, dash: "dot" },
            hovertemplate: "Gözlənilən: %{y:,.0f} kVt·s<extra></extra>",
          },
          {
            x: keys,
            y: vals.map((v) => v.a),
            type: "scatter",
            mode: "lines",
            name: "Faktiki",
            line: { color: "#12261A", width: 2.4 },
            hovertemplate: "Faktiki: %{y:,.0f} kVt·s<extra></extra>",
          },
        ],
        tsLayout("kVt·s / həftə"),
        PLOT_CFG
      );
    } else if (state.tsMode === "daily") {
      const ds = d.daily_series;
      const posEx = ds.excess_kwh.map((v) => Math.max(0, v));
      const traces = [
        {
          x: ds.dates,
          y: posEx,
          type: "bar",
          name: "İsraf (gündəlik)",
          marker: { color: "rgba(184, 80, 47, 0.42)" },
          hovertemplate: "%{x}<br>Artıq: +%{y:.0f} kVt·s<extra></extra>",
        },
        {
          x: ds.dates,
          y: ds.baseline_kwh,
          type: "scatter",
          mode: "lines",
          name: "Gözlənilən (model)",
          line: { color: "#5F7A99", width: 1.8, dash: "dot" },
          hovertemplate: "%{x}<br>Baza: %{y:.0f} kVt·s<extra></extra>",
        },
        {
          x: ds.dates,
          y: ds.actual_kwh,
          type: "scatter",
          mode: "lines",
          name: "Faktiki",
          line: { color: "#12261A", width: 1.9 },
          hovertemplate: "%{x}<br>Faktiki: %{y:.0f} kVt·s<extra></extra>",
        },
      ];
      window.Plotly.react(
        el,
        traces,
        tsLayout("kVt·s / gün"),
        PLOT_CFG
      );
    } else if (state.tsMode === "hourly") {
      renderHourlyTs(el, d, shapes, bandLabels);
    } else {
      // T28: "Yalnız fərq" — GÜNDƏLİK sütunlar (daily_series.excess_kwh = faktiki − gözlənilən, API-dən).
      // Saatlıq fərq tam ekran overlay-də ("Saatlıq fərq" düyməsi) zoom ilə qalır.
      const ds = d.daily_series;
      const pos = ds.excess_kwh.map((v) => (v > 0 ? v : null));
      const neg = ds.excess_kwh.map((v) => (v !== null && v <= 0 ? v : null));
      const DAY = 86400000;
      window.Plotly.react(
        el,
        [
          {
            x: ds.dates,
            y: pos,
            type: "bar",
            name: "Artıq (israf), kVt·s/gün",
            width: ds.dates.map(() => 0.8 * DAY),
            marker: { color: "#B8502F" },
            hovertemplate: "%{x|%d.%m.%Y}<br>+%{y:,.0f} kVt·s<extra></extra>",
          },
          {
            x: ds.dates,
            y: neg,
            type: "bar",
            name: "Gözləniləndən az",
            width: ds.dates.map(() => 0.35 * DAY),
            marker: { color: "#A3AFA6" },
            hovertemplate: "%{x|%d.%m.%Y}<br>%{y:,.0f} kVt·s<extra></extra>",
          },
        ],
        tsLayout("Fərq, kVt·s / gün", {
          barmode: "overlay",
          hovermode: "closest",
          yaxis: { title: "Fərq, kVt·s / gün", gridcolor: "#E3EAE0", zeroline: true, zerolinecolor: "#12261A", zerolinewidth: 1 },
        }),
        PLOT_CFG
      );
    }
  }

  // T28: tam ekranda "Saatlıq fərq" — hourly_series.residual_kw (API), zolaqlar və № eyni
  function residualHourlyFigure(baseLayout) {
    const hs = state.dashboard.hourly_series;
    const layout = Object.assign({}, baseLayout, {
      hovermode: "x unified",
      barmode: undefined,
      yaxis: { title: "Fərq, kVt (saatlıq)", zeroline: true, zerolinecolor: "#12261A", gridcolor: "#E3EAE0" },
      xaxis: azMonthAxis({ hoverformat: "%d.%m.%Y %H:00", rangeslider: { visible: true, thickness: 0.07 } }),
    });
    return {
      data: [
        {
          x: hs.ts,
          y: hs.residual_kw,
          type: "scatter",
          mode: "lines",
          name: "Fərq: faktiki − gözlənilən (kVt)",
          line: { color: "#B8502F", width: 1.0 },
          hovertemplate: "%{y:,.1f} kVt<extra></extra>",
        },
      ],
      layout,
    };
  }

  function renderMonthlyAndHeatmap() {
    if (!window.Plotly || !state.dashboard) return;
    const mb = state.dashboard.monthly_breakdown;
    const mNames = mb.months.map((m) => AZ_MONTHS[(m - 1) % 12] || String(m));

    window.Plotly.react(
      $("#chartMonthly"),
      [
        {
          x: mNames,
          y: mb.normal_kwh,
          name: "Normal sərfiyyat",
          type: "bar",
          marker: { color: "#C9D6CC" },
          hovertemplate: "%{x}: normal %{y:,.0f} kVt·s<extra></extra>",
        },
        {
          x: mNames,
          y: mb.waste_kwh,
          name: "İsraf",
          type: "bar",
          marker: { color: "#B8502F" },
          hovertemplate: "%{x}: israf %{y:,.0f} kVt·s<extra></extra>",
        },
      ],
      {
        font: BASE_FONT,
        barmode: "stack",
        separators: ". ",
        margin: { l: 62, r: 14, t: 26, b: 34 },
        legend: { orientation: "h", y: -0.14, x: 0 },
        yaxis: { title: "kVt·s / ay", gridcolor: "#E3EAE0" },
        annotations: mNames.map((m, i) => {
          const tot = (mb.normal_kwh[i] || 0) + (mb.waste_kwh[i] || 0);
          const pct = tot ? (100 * (mb.waste_kwh[i] || 0)) / tot : 0;
          return {
            x: m,
            y: tot,
            text: pct >= 0.5 ? `${pct.toFixed(1)}%` : "",
            showarrow: false,
            yanchor: "bottom",
            font: { size: 10.5, color: "#B8502F" },
          };
        }),
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
      },
      PLOT_CFG
    );

    const hm = state.dashboard.heatmap;
    window.Plotly.react(
      $("#chartHeatmap"),
      [
        {
          x: hm.dates,
          y: hm.hours.map((h) => `${String(h).padStart(2, "0")}:00`),
          z: hm.z,
          type: "heatmap",
          zmid: 0,
          zmin: -30,
          zmax: 110,
          colorscale: [
            [0.0, "#5E8C6A"],
            [0.21, "#F6F9F4"],
            [0.42, "#FBE3D6"],
            [0.7, "#E07A5F"],
            [1.0, "#8C2F1B"],
          ],
          colorbar: { title: { text: "Artıq kVt", side: "right" }, thickness: 12 },
          hovertemplate: "%{x}, saat %{y}<br>Gözləniləndən: %{z:+.1f} kVt<extra></extra>",
        },
      ],
      {
        font: BASE_FONT,
        margin: { l: 52, r: 16, t: 10, b: 34 },
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
        xaxis: azMonthAxis({ showgrid: false }),
      },
      PLOT_CFG
    );
    renderParetoAndTimeline();
  }

  // "İsraf haradan gəlir?" (Pareto) və "Nə vaxt baş verdi?" (təqvim)
  function renderParetoAndTimeline() {
    if (!window.Plotly || !state.dashboard) return;
    const rows = (state.dashboard.findings_brief || []).slice();
    const elP = $("#chartPareto");
    const elT = $("#chartTimeline");
    if (!elP || !elT) return;
    if (!rows.length) {
      const empty = {
        font: BASE_FONT,
        annotations: [{ text: "İsraf aşkarlanmadı ✓", showarrow: false, font: { size: 15, color: "#2E7D4F" } }],
        xaxis: { visible: false },
        yaxis: { visible: false },
      };
      window.Plotly.react(elP, [], empty, PLOT_CFG);
      window.Plotly.react(elT, [], empty, PLOT_CFG);
      $("#paretoInsight").textContent = "Bina normal rejimdə işləyir.";
      return;
    }
    const total = rows.reduce((a, f) => a + (f.waste_kwh || 0), 0) || 1;
    const sorted = rows.sort((a, b) => b.waste_kwh - a.waste_kwh);
    const topN = Math.min(3, sorted.length); // mesaj həmişə ilk 3 problem haqqındadır
    const topShare = (100 * sorted.slice(0, topN).reduce((a, f) => a + f.waste_kwh, 0)) / total;
    const topAzn = sorted.slice(0, topN).reduce((a, f) => a + (f.waste_azn || 0), 0);
    $("#paretoInsight").innerHTML = `Ən böyük <b>${topN}</b> problem israfın <b>${topShare.toFixed(0)}%</b>-ni verir (≈ ${fmtNum(topAzn)} AZN)`;

    const rev = sorted.slice().reverse();
    // T28: uzun adlar kəsilməsin — 2 sətrə bölünür, sol kənar ən uzun sətrə görə
    const wrapLbl = (txt, n = 24) => {
      const words = String(txt).split(" ");
      const lines = [""];
      words.forEach((w) => {
        const cur = lines[lines.length - 1];
        if (cur && (cur + " " + w).length > n) lines.push(w);
        else lines[lines.length - 1] = cur ? `${cur} ${w}` : w;
      });
      return lines.join("<br>");
    };
    const lblOf = (f) => wrapLbl(`№${f.no} · ${codeShort(f.code)}`);
    const lblMargin = (labels) => Math.min(250, 26 + 6.6 * Math.max(...labels.map((l) => Math.max(...l.split("<br>").map((x) => x.length)))));
    const pLabels = rev.map(lblOf);
    window.Plotly.react(
      elP,
      [
        {
          type: "bar",
          orientation: "h",
          y: pLabels,
          x: rev.map((f) => f.waste_kwh),
          text: rev.map((f) => `${fmtNum(f.waste_kwh)} · ${((100 * f.waste_kwh) / total).toFixed(0)}%`),
          textposition: "outside",
          cliponaxis: false,
          marker: { color: rev.map((f, i) => (i >= rev.length - topN ? "#B8502F" : "#E3B8A6")) },
          hovertemplate: "%{y}<br>%{x:,.0f} kVt·s<extra></extra>",
        },
      ],
      {
        font: BASE_FONT,
        separators: ". ",
        margin: { l: lblMargin(pLabels), r: 96, t: 6, b: 40 },
        xaxis: { title: "Artıq, kVt·s", gridcolor: "#EDF2EA", rangemode: "tozero" },
        yaxis: { automargin: true, tickfont: { size: 11.5 }, ticksuffix: "  " },
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
        bargap: 0.35,
      },
      PLOT_CFG
    );

    const byStart = rows.slice().sort((a, b) => (a.start < b.start ? 1 : -1));
    const gb = (state.dashboard && state.dashboard.building) || {};
    const maxW = Math.max(...rows.map((f) => f.waste_kwh), 1);
    window.Plotly.react(
      elT,
      [
        {
          type: "bar",
          orientation: "h",
          base: byStart.map((f) => f.start),
          x: byStart.map((f) => new Date(f.end) - new Date(f.start) + 86400000),
          y: byStart.map(lblOf),
          marker: {
            color: byStart.map((f) =>
              f.code === "WEEKEND" ? "rgba(184,80,47,0.22)" : `rgba(184,80,47,${(0.45 + 0.55 * (f.waste_kwh / maxW)).toFixed(2)})`
            ),
          },
          customdata: byStart.map((f) => [
            fmtDay(f.start),
            fmtDay(f.end),
            fmtNum(f.waste_kwh),
            durationText(f),
          ]),
          hovertemplate: "%{y}<br>%{customdata[0]} – %{customdata[1]} (%{customdata[3]})<br>%{customdata[2]} kVt·s<extra></extra>",
        },
      ],
      {
        font: BASE_FONT,
        margin: { l: lblMargin(byStart.map(lblOf)), r: 16, t: 6, b: 40 },
        // T10-6: ox datanın dövrü ilə bitir — son zolağın +1 günü "Yan 2026" işarəsini "Dek"-in yanına gətirirdi
        xaxis: azMonthAxis(gb.date_start && gb.date_end ? { range: [gb.date_start, `${gb.date_end} 23:59`] } : {}),
        yaxis: { automargin: true, tickfont: { size: 11.5 }, ticksuffix: "  " },
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
        bargap: 0.35,
      },
      PLOT_CFG
    );
  }

  // ---------------- 1b. CANLI SAYĞAC AXINI (F1) ----------------
  // GET /live hər 2 san (yalnız İş Masası görünəndə). Bütün rəqəmlər API-dən; növ — fərziyyə.
  const liveState = { key: null, timer: null, busy: false };

  async function pollLive() {
    if (liveState.busy || !state.wsId || !state.dashboard) return;
    if (state.activeView !== "workbench" || document.visibilityState !== "visible") return;
    liveState.busy = true;
    const wsId = state.wsId;
    try {
      const d = await apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/live?hours=72`);
      if (state.wsId === wsId) renderLive(d);
    } catch (_e) {
      // server yenidən başlayır və s. — növbəti dövrdə yenə cəhd
    } finally {
      liveState.busy = false;
    }
  }

  // "2025-10-17 00:00" → "17.10 00:00"
  const fmtLiveTs = (s) => (s ? `${String(s).slice(8, 10)}.${String(s).slice(5, 7)} ${String(s).slice(11, 16)}` : "—");

  function renderLive(d) {
    const badge = $("#wbLiveBadge");
    if (badge) badge.hidden = !d.live;
    const has = (d.t || []).length > 0;
    $("#wbLiveEmpty").hidden = has;
    $("#wbLivePanel").classList.toggle("live-has-data", has);
    $("#wbLiveSource").textContent = d.source || "";
    const p = d.params || {};
    const sg = p.sigma_kw || {};
    const lbl = p.sigma_label || {};
    const info = p.info || {};
    $("#wbLiveMeta").innerHTML = `
      <span class="pill pill-gray">k = ${fmtNum(p.k_sigma, 1)}σ ${tip(info.k)}</span>
      <span class="pill pill-gray">h = ${fmtNum(p.h_sigma, 0)}σ ${tip(info.h)}</span>
      <span class="pill pill-gray" title="${esc(Object.keys(sg).map((r) => `${lbl[r] || r}: ${fmtNum(sg[r], 1)} kVt`).join(" · "))}">σ ${Object.keys(sg).map((r) => fmtNum(sg[r], 1)).join(" / ")} kVt ${tip(info.sigma)}</span>
      ${d.last_received_at ? `<span class="live-last">son data: ${esc(String(d.last_received_at).slice(11, 19))}</span>` : ""}`;

    // Xəbərdarlıq lenti
    const alerts = d.alerts || [];
    $("#wbLiveAlerts").innerHTML = alerts.length
      ? alerts
          .map(
            (a) => `
        <div class="live-alert">
          <div class="live-alert-top"><b>${esc(fmtLiveTs(a.run_start))} → ${esc(fmtLiveTs(a.ts))}</b>${a.incident_no ? `<span class="pill pill-gray">İnsident №${a.incident_no}</span>` : ""}</div>
          <div class="live-alert-kind">${esc(stripHyp(a.kind))} <span class="pill pill-amber">fərziyyə</span></div>
          <div class="prob-sub">+${fmtNum(a.excess_kw, 1)} kVt artıq (orta) · ${fmtNum(a.run_hours)} saat · ${fmtNum(a.excess_kwh)} kVt·s${a.repeats ? ` · ${fmtNum(a.repeats)} dəfə təkrarlanıb` : ""}</div>
          <div class="prob-sub live-tg">${esc(a.telegram || "")}</div>
        </div>`
          )
          .join("")
      : `<div class="prob-sub">Xəbərdarlıq yoxdur.</div>`;

    // Qrafik: yalnız data dəyişəndə yenidən çəkilir
    const key = `${state.wsId}|${(d.t || []).length}|${(d.t || []).slice(-1)[0] || ""}|${alerts.length}`;
    const el = $("#chartLive");
    if (!window.Plotly || !el || key === liveState.key) return;
    liveState.key = key;
    if (!has) {
      window.Plotly.purge(el);
      return;
    }
    const t = d.t;
    const h = d.h_sigma;
    const at = t.filter((_x, i) => d.alert[i]);
    const ac = d.cusum.filter((_x, i) => d.alert[i]);
    window.Plotly.react(
      el,
      [
        { x: t, y: d.expected_kw, name: "Gözlənilən (model)", mode: "lines", line: { color: "#5F7A99", width: 2, dash: "dot" }, hovertemplate: "%{y:.1f} kVt<extra>gözlənilən</extra>" },
        { x: t, y: d.actual_kw, name: "Faktiki", mode: "lines", line: { color: "#12261A", width: 2 }, hovertemplate: "%{y:.1f} kVt<extra>faktiki</extra>" },
        { x: t, y: d.cusum, name: "CUSUM (σ)", yaxis: "y2", mode: "lines", fill: "tozeroy", fillcolor: "rgba(184,80,47,0.15)", line: { color: "#B8502F", width: 1.5 }, hovertemplate: "%{y:.2f}σ<extra>CUSUM</extra>" },
        { x: at, y: ac, name: "Xəbərdarlıq", yaxis: "y2", mode: "markers", marker: { color: "#B8502F", size: 10, symbol: "triangle-up" }, hovertemplate: "xəbərdarlıq<extra></extra>" },
      ],
      {
        font: BASE_FONT,
        separators: ". ",
        margin: { l: 54, r: 18, t: 30, b: 36 },
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
        legend: { orientation: "h", y: 1.02, yanchor: "bottom", x: 1, xanchor: "right", font: { size: 12 } },
        xaxis: { type: "date", hoverformat: "%d.%m.%Y %H:00", tickformat: "%H:00\n%d.%m", gridcolor: "#EDF2EA", anchor: "y2" },
        yaxis: { title: "kVt", domain: [0.38, 1], gridcolor: "#E3EAE0", rangemode: "tozero" },
        yaxis2: { title: "CUSUM, σ", domain: [0, 0.28], gridcolor: "#E3EAE0", range: [0, Math.max(h * 1.25, ...d.cusum) ] },
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, yref: "y2", y0: h, y1: h, line: { color: "#B8502F", width: 1.2, dash: "dash" } }],
        annotations: [{ xref: "paper", x: 1, xanchor: "right", yref: "y2", y: h, yanchor: "bottom", bgcolor: "rgba(255,255,255,0.85)", text: `h = ${h}σ — həddi keçəndə xəbərdarlıq`, showarrow: false, font: { size: 11, color: "#B8502F" } }],
        hovermode: "x unified",
      },
      PLOT_CFG
    );
  }

  function startLivePolling() {
    if (liveState.timer) return;
    liveState.timer = setInterval(pollLive, 2000);
    pollLive();
  }

  // ---------------- 2. FORENSİKA LABORATORİYASI ----------------

  function renderForensicsView() {
    const fData = state.forensics;
    if (!fData) return;
    const list = fData.findings || [];
    const tbody = $("#forListTable tbody");

    if (!list.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="padding:14px;color:#2E7D4F;font-weight:700;">Anomaliya aşkarlanmadı</td></tr>`;
      $("#fdTitle").textContent = "Təmiz Bina Rejimi";
      $("#fdMeta").textContent = fData.verdict;
      $("#fdPhysBanner").textContent = "Bütün saatlıq qalıqlar ASHRAE G14 statistik küy zolağı daxilindədir.";
      $("#fdChecklistBox").innerHTML = "";
    } else {
      if (!list.some((x) => x.no === state.selectedFindingNo)) {
        state.selectedFindingNo = list[0].no;
      }
      tbody.innerHTML = list
        .map(
          (f) => `
        <tr class="clickable-row ${f.no === state.selectedFindingNo ? "selected-row" : ""}" data-fno="${f.no}">
          <td><strong>№${f.no}</strong></td>
          <td style="white-space:nowrap;font-size:12.5px;">${fmtDay(f.start)} – ${fmtDay(f.end)}<br/><span style="color:#6F8275;">${esc(f.part)}</span></td>
          <td style="font-weight:800;color:#B8502F;white-space:nowrap;">${fmtNum(f.waste_kwh)}</td>
          <td><span class="pill pill-blue">${esc(codeShort(f.code))}</span>${isRepeat(f, list) ? `<div class="prob-sub">təkrarlanıb</div>` : ""}</td>
        </tr>`
        )
        .join("");

      tbody.querySelectorAll("tr[data-fno]").forEach((tr) => {
        tr.addEventListener("click", () => {
          state.selectedFindingNo = Number(tr.dataset.fno);
          renderForensicsView();
        });
      });
    }

    if (state.activeView === "forensics") {
      renderForensicsDetail();
      renderForensicsAuxCharts();
    }
  }

  function renderForensicsDetail() {
    if (!state.forensics) return;
    const list = state.forensics.findings || [];
    const f = list.find((x) => x.no === state.selectedFindingNo);
    if (!f) return;

    $("#fdTitle").textContent = `№${f.no} · ${codeLabel(f.code)}`;
    $("#fdMeta").textContent = `Ehtimal olunan səbəb: ${stripHyp(f.cause_text)} (fərziyyə — sahədə yoxlanmalı)`;
    const fdStats = $("#fdStats");
    if (fdStats) {
      fdStats.innerHTML = `
        <div class="mini-stat waste"><span>Artıq sərfiyyat</span><b>${fmtNum(f.waste_kwh)} kVt·s</b></div>
        <div class="mini-stat waste"><span>Dəyəri</span><b>≈ ${fmtNum(f.waste_azn)} AZN</b></div>
        <div class="mini-stat"><span>Müddət</span><b>${isAllYearWeekend(f) ? "Hər həftəsonu və bayram" : durationText(f)}</b><small>${fmtDay(f.start)} – ${fmtDay(f.end)}</small></div>
        <div class="mini-stat"><span>Orta artıq güc</span><b>+${fmtNum(f.mean_excess_kw, 1)} kVt</b></div>
        <div class="mini-stat"><span>Əminlik</span><b>${confPill(f.confidence)}</b></div>
        <div class="mini-stat"><span>Məsul</span><b class="owner">${esc(displayOwner(f.no, f.owner))}</b></div>`;
    }
    $("#fdPhysBanner").innerHTML = `
      <div class="fact-row fr-evid"><span class="fact-tag">Sübut</span><span>${esc(f.evidence_text)}</span></div>
      ${(f.related || []).filter((r) => r.merged_kwh != null).length ? `<div class="fact-row fr-adv"><span class="fact-tag">Daxil edilən kiçik tapıntı</span><span>${f.related.filter((r) => r.merged_kwh != null).map((r) => `${esc(codeLabel(r.code))} (${fmtDay(r.start)} – ${fmtDay(r.end)}), ${fmtNum(r.merged_kwh)} kVt·s — saatlarının ${fmtNum(r.cover_pct)}%-i bu tapıntının içindədir`).join("; ")}; kVt·s buraya əlavə edildi, ayrıca sətir deyil</span></div>` : ""}
      ${(f.related || []).filter((r) => !r.overlap_hours && r.merged_kwh == null).length ? `<div class="fact-row fr-adv"><span class="fact-tag">Əlaqəli səbəb</span><span>${f.related.filter((r) => !r.overlap_hours && r.merged_kwh == null).map((r) => `${esc(codeLabel(r.code))} (${fmtDay(r.start)} – ${fmtDay(r.end)})`).join("; ")} — eyni epizodu başqa detektor da tutub; kVt·s burada bir dəfə sayılıb</span></div>` : ""}
      ${(f.related || []).filter((r) => r.overlap_hours).length ? `<div class="fact-row fr-adv"><span class="fact-tag">Üst-üstə düşən saatlar</span><span>${f.related.filter((r) => r.overlap_hours).map((r) => `${fmtNum(r.overlap_hours)} saat (${fmtNum(r.overlap_kwh)} kVt·s) — ${esc(codeLabel(r.code))} (${fmtDay(r.start)} – ${fmtDay(r.end)})${r.kept_kwh ? `; ${fmtNum(r.kept_kwh)} kVt·s burada qaldı (ölçülən artıq o tapıntının payından çoxdur)` : ""}`).join("; ")} tapıntısında sayılıb, buradan çıxıldı (saatın cəmi ölçülən artıqdan çox deyil)</span></div>` : ""}
      <div class="fact-row fr-adv"><span class="fact-tag">Miqyas</span><span>${esc(f.physical_equiv)}</span></div>
      <div class="fact-row fr-adv"><span class="fact-tag fix">Nə etməli</span><span>${esc(f.guardrail)}</span></div>
    `;
    renderTovsiye(f);

    // Yoxlama siyahısı (SQLite ilə sinxron)
    const incRec = ((state.incidents && state.incidents.incidents) || []).find((i) => i.finding_no === f.no);
    const doneSet = new Set((incRec && incRec.checklist_done) || []);
    const box = $("#fdChecklistBox");
    box.innerHTML = displayChecklist(f.no, f.checklist)
      .map(
        (item, idx) => `
      <label class="chk-item">
        <input type="checkbox" data-chk-idx="${idx}" ${doneSet.has(idx) ? "checked" : ""} style="margin-top:3px;" />
        <span>${esc(item)}</span>
      </label>`
      )
      .join("");

    box.querySelectorAll("input[data-chk-idx]").forEach((cb) => {
      cb.addEventListener("change", async () => {
        const checked = Array.from(box.querySelectorAll("input[data-chk-idx]:checked")).map((el) =>
          Number(el.dataset.chkIdx)
        );
        try {
          const curStatus = (incRec && incRec.status) || "open";
          const res = await apiFetch(
            `/api/workspaces/${encodeURIComponent(state.wsId)}/incidents/${f.no}/action`,
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "update", status: curStatus, checklist_done: checked }),
            }
          );
          if (incRec && res.incident) {
            incRec.checklist_done = res.incident.checklist_done;
          }
          showToast(`Tapıntı №${f.no} üzrə mühəndis yoxlama siyahısı saxlanıldı.`);
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });

    if (!window.Plotly) return;
    const hp = f.hourly_profile;
    const hourlyCap = $("#chartFdHourly").previousElementSibling;
    const nc = hp.night_compare;
    if (f.code === "WEEKEND" && nc && (nc.hours || []).length) {
      // T10-2: həftəsonu sübutu — eyni insan sayı və temperaturda qeyri-iş günü gecəsi vs iş günü gecəsi (API: night_compare)
      const band = [nc.occ_band ? `${fmtNum(nc.occ_band[0])}–${fmtNum(nc.occ_band[1])} nəfər` : null, nc.temp_band_c ? `${fmtNum(nc.temp_band_c[0], 1)}…${fmtNum(nc.temp_band_c[1], 1)}°C` : null].filter(Boolean).join(", ");
      const sgn = (v) => `${v >= 0 ? "+" : "−"}${fmtNum(Math.abs(v), 1)} kVt`;
      // T13-0: "Fərq" — yalnız mühərrikin həftə-həftə cütlənmiş rəqəmi (sübut mətni ilə eyni); qrafikin sadə orta fərqi öz adı ilə
      const engineGap = nc.engine_gap_kw === null || nc.engine_gap_kw === undefined ? null : nc.engine_gap_kw;
      if (hourlyCap) hourlyCap.innerHTML = `<b>Gecə 00–04: qeyri-iş günü vs iş günü</b><span>Eyni şərait (${esc(band)}): ${fmtNum(nc.nonwork_nights)} qeyri-iş, ${fmtNum(nc.work_nights)} iş günü gecəsi. Terra zolaq — iki orta arasındakı sadə fərq: ${sgn(nc.mean_diff_kw)}${engineGap === null ? "" : `. Hesablamada istifadə olunan fərq — həftə-həftə cütlənmiş (eyni həftə, eyni hava): ${sgn(engineGap)}`}</span>`;
      addFsButtons(); // T28: innerHTML ⤢ düyməsini silir
      const xs = nc.hours.map((h) => `${String(h).padStart(2, "0")}:00`);
      const headTxt = engineGap === null ? `Sadə orta fərq: ${sgn(nc.mean_diff_kw)}` : `Həftə-həftə cütlənmiş fərq: ${sgn(engineGap)}`;
      window.Plotly.react(
        $("#chartFdHourly"),
        [
          { x: xs, y: nc.work_kw, name: "İş günü gecəsi", type: "scatter", mode: "lines+markers", marker: { size: 4 }, line: { color: "#5F7A99", width: 2 } },
          { x: xs, y: nc.nonwork_kw, name: "Qeyri-iş günü gecəsi", type: "scatter", mode: "lines+markers", marker: { size: 5 }, line: { color: "#B8502F", width: 2.3 }, fill: "tonexty", fillcolor: "rgba(184, 80, 47, 0.25)" },
        ],
        {
          font: BASE_FONT,
          margin: { l: 46, r: 12, t: 26, b: 34 },
          legend: { orientation: "h", y: -0.32, x: 0, font: { size: 11 } },
          xaxis: { title: "", type: "category", gridcolor: "#EDF2EA" },
          yaxis: { title: "kVt", gridcolor: "#E3EAE0", rangemode: "tozero" },
          annotations: [{ xref: "paper", yref: "paper", x: 1, y: 1.12, xanchor: "right", showarrow: false, text: `<b>${headTxt}</b>`, font: { color: "#B8502F", size: 13 } }],
          paper_bgcolor: "#FFFFFF",
          plot_bgcolor: "#FFFFFF",
        },
        PLOT_CFG
      );
    } else {
      if (hourlyCap) hourlyCap.innerHTML = `<b>Gün ərzində yük</b><span>Qırmızı xətt nöqtəli həddi keçirsə — həmin saatlarda israf var</span>`;
      addFsButtons(); // T28: innerHTML ⤢ düyməsini silir
    window.Plotly.react(
      $("#chartFdHourly"),
      [
        {
          x: hp.hours,
          y: hp.upper_2sigma_kw,
          name: "Normal hədd (yuxarı sərhəd)",
          type: "scatter",
          mode: "lines",
          line: { color: "#A8B8AC", width: 1.3, dash: "dot" },
        },
        {
          x: hp.hours,
          y: hp.baseline_kw,
          name: "Gözlənilən",
          type: "scatter",
          mode: "lines",
          line: { color: "#5F7A99", width: 2.1 },
        },
        {
          x: hp.hours,
          y: hp.actual_kw,
          name: "Problem dövründə faktiki",
          type: "scatter",
          mode: "lines+markers",
          marker: { size: 5 },
          line: { color: "#B8502F", width: 2.3 },
        },
      ],
      {
        font: BASE_FONT,
        margin: { l: 46, r: 12, t: 8, b: 34 },
        legend: { orientation: "h", y: -0.32, x: 0, font: { size: 11 } },
        xaxis: { title: "", dtick: 4, gridcolor: "#EDF2EA", ticksuffix: ":00" },
        yaxis: { title: "kVt", gridcolor: "#E3EAE0" },
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
      },
      PLOT_CFG
    );
    }

    const sc = f.temp_scatter;
    window.Plotly.react(
      $("#chartFdScatter"),
      [
        {
          x: sc.clean_temp,
          y: sc.clean_kwh,
          name: "Normal saatlar",
          type: "scatter",
          mode: "markers",
          marker: { color: "rgba(111, 130, 117, 0.42)", size: 5 },
        },
        {
          x: sc.episode_temp,
          y: sc.episode_kwh,
          name: "Problem saatları",
          type: "scatter",
          mode: "markers",
          marker: { color: "#B8502F", size: 6.5, line: { color: "#7A2E17", width: 0.6 } },
        },
      ],
      {
        font: BASE_FONT,
        margin: { l: 46, r: 12, t: 8, b: 34 },
        legend: { orientation: "h", y: -0.32, x: 0, font: { size: 11 } },
        xaxis: { title: "", gridcolor: "#EDF2EA", ticksuffix: "°C" },
        yaxis: { title: "kVt", gridcolor: "#E3EAE0" },
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
      },
      PLOT_CFG
    );
  }

  function renderForensicsAuxCharts() {
    if (!window.Plotly || !state.forensics) return;
    const cd = state.forensics.cooling_drift || [];
    const elCd = $("#chartCoolingDrift");
    if (cd.length) {
      window.Plotly.react(
        elCd,
        [
          {
            x: cd.map((r) => r.week),
            y: cd.map((r) => r.baseline_slope_kw_per_c),
            name: "Normal (sağlam çiller)",
            type: "scatter",
            mode: "lines",
            line: { color: "#2E7D4F", width: 1.8, dash: "dash" },
          },
          {
            x: cd.map((r) => r.week),
            y: cd.map((r) => r.slope_kw_per_c),
            name: "Faktiki: hər 1°C üçün kVt",
            type: "scatter",
            mode: "lines+markers",
            line: { color: "#B8502F", width: 2.2 },
          },
        ],
        {
          font: BASE_FONT,
          margin: { l: 54, r: 16, t: 12, b: 34 },
          legend: { orientation: "h", y: -0.18, x: 0, font: { size: 11.5 } },
          xaxis: azMonthAxis(),
          yaxis: { title: "kVt / 1°C", gridcolor: "#E3EAE0" },
          paper_bgcolor: "#FFFFFF",
          plot_bgcolor: "#FFFFFF",
        },
        PLOT_CFG
      );
    } else {
      window.Plotly.react(
        elCd,
        [],
        {
          font: BASE_FONT,
          annotations: [{ text: "Soyutma mövsümü həftələri kifayət qədər deyil", showarrow: false }],
        },
        PLOT_CFG
      );
    }

    const elAux = $("#chartAuxDiag");
    if (state.auxMode === "acf") {
      const acf = state.forensics.offhour_acf || [];
      const lags = acf.map((r) => `${r.lag_h}s`);
      const traces = [
        {
          x: lags,
          y: acf.map((r) => r.acf),
          name: "Bütün il",
          type: "bar",
          marker: { color: "#5F7A99" },
        },
      ];
      if (acf.length && acf[0].peak_window_acf !== undefined) {
        traces.push({
          x: lags,
          y: acf.map((r) => r.peak_window_acf),
          name: "Ən pis 14 gün",
          type: "scatter",
          mode: "lines+markers",
          line: { color: "#B8502F", width: 2 },
        });
      }
      if (acf.length) {
        traces.push({
          x: lags,
          y: acf.map((r) => r.threshold_95),
          name: "Təsadüfi küy həddi",
          type: "scatter",
          mode: "lines",
          line: { color: "#6F8275", dash: "dot", width: 1.6 },
        });
      }
      window.Plotly.react(
        elAux,
        traces,
        {
          font: BASE_FONT,
          margin: { l: 48, r: 16, t: 12, b: 34 },
          legend: { orientation: "h", y: 1.16, x: 0, font: { size: 11 } },
          xaxis: { title: "Neçə saatdan bir təkrarlanır" },
          yaxis: { title: "Təkrarlanma gücü", gridcolor: "#E3EAE0" },
          paper_bgcolor: "#FFFFFF",
          plot_bgcolor: "#FFFFFF",
        },
        PLOT_CFG
      );
    } else {
      const nc = state.forensics.night_cusum || [];
      window.Plotly.react(
        elAux,
        [
          {
            x: nc.map((r) => r.date),
            y: nc.map((r) => r.cusum_kw),
            name: "Yığılan gecə artığı (kVt)",
            type: "scatter",
            mode: "lines",
            fill: "tozeroy",
            fillcolor: "rgba(184, 80, 47, 0.14)",
            line: { color: "#B8502F", width: 2.0 },
          },
          {
            x: nc.map((r) => r.date),
            y: nc.map((r) => r.alarm_limit_kw),
            name: "Həyəcan həddi",
            type: "scatter",
            mode: "lines",
            line: { color: "#12261A", width: 1.5, dash: "dash" },
          },
        ],
        {
          font: BASE_FONT,
          margin: { l: 48, r: 16, t: 12, b: 34 },
          legend: { orientation: "h", y: 1.16, x: 0, font: { size: 11 } },
          xaxis: azMonthAxis(),
          yaxis: { title: "Yığılan artıq, kVt", gridcolor: "#E3EAE0" },
          paper_bgcolor: "#FFFFFF",
          plot_bgcolor: "#FFFFFF",
        },
        PLOT_CFG
      );
    }
  }

  // ---------------- 3. 3D RƏQƏMSAL ƏKİZ & AVADANLIQ SİMULYASİYASI ----------------

  function renderTwinView() {
    const t = state.twin;
    if (!t) return;
    $("#twinDisclaimerText").textContent = t.disclaimer;
    setTwinMetaSub();
    renderProvLegend();
    const rs = $("#replayStart");
    if (rs && !rs.value) {
      const st = replayDefaultStart();
      if (st) rs.value = st;
    }
    replaySyncEnd(false);

    const tbody = $("#twinEquipTable tbody");
    tbody.innerHTML = (t.equipment_table || [])
      .map(
        (r) => `
      <tr>
        <td><strong>${esc(r.label)}</strong></td>
        <td>${fmtNum(r.annual_kwh)}</td>
        <td>${fmtNum(r.share_pct, 1)}%${(() => {
          const sf = (t.building_meta.share_fit || []).find((x) => x.system === r.system_key);
          return sf ? `<br><small class="muted">simulyasiyada ${fmtNum(sf.sim_share_pct, 1)}% (${sf.diff_pp > 0 ? "+" : ""}${fmtNum(sf.diff_pp, 1)} f.b.)</small>` : "";
        })()}</td>
        <td style="font-weight:700;color:${r.attributed_waste_kwh > 0 ? "#B8502F" : "#3D5245"};">
          ${fmtNum(r.attributed_waste_kwh)} (${fmtNum(r.waste_within_group_pct, 1)}%)
        </td>
      </tr>`
      )
      .join("");

    if (state.activeView === "twin") {
      renderTwin3d();
      renderTwinProfile();
    }
  }

  function setTwinMetaSub() {
    const t = state.twin;
    if (!t) return;
    const m = t.building_meta;
    let txt = `${m.floors} mərtəbə × ${m.rooms_per_floor} otaq = ${fmtNum(m.total_rooms)} otaq (${fmtNum(m.area_m2)} m²) · Simulyasiya hər saat baza modelinə uzlaşdırılıb; illik paylar alt-sayğacdan ən çox ${fmtNum(m.share_fit_max_abs_pp, 1)} faiz bəndi fərqlənir · Mənbə: ${m.equip_source}`;
    const b = state.bina;
    if (b && state.twin3dWs === state.wsId) {
      txt += ` · 3D: ${fmtNum(b.olculer.uzunluq_m, 0)} × ${fmtNum(b.olculer.derinlik_m, 0)} m, ${b.olculer.forma} (parametrik${b.sertli ? ", şərti model" : ""})`;
      if (b.giris_qeydleri && b.giris_qeydleri.length) txt += ` · Giriş düzəldildi: ${b.giris_qeydleri.join("; ")}`;
    }
    $("#twinMetaSub").textContent = txt;
  }

  // ---- three.js 3D bina (parametrik, simulyasiya yükü). Rəqəmlər /floor_load-dan gəlir. ----
  const TWIN_HOUR = 14; // saat sürgüsü sonraya qalır
  const EQUIP_NODE_LABEL = {
    chiller_vrf__dam: "Çiller + VRF · dam",
    ahu_vav__dam: "Mərkəzi AHU · dam",
    boiler_pumps__zirzemi: "Qazanxana · zirzəmi",
    server_ac__mertebe_01: "Server otağı · 1-ci mərtəbə",
    ahu_vav__mertebeler: "Mərtəbə AHU-ları",
    lighting_it__qalxanlar: "Elektrik qalxanları + lift",
  };
  let twin3dPending = null;

  function sysLabel(sys) {
    const slug = $("#twinProfileSelect").value || "summer_workday";
    const prof = state.twin && state.twin.typical_profiles && state.twin.typical_profiles[slug];
    return (prof && prof.series[sys] && prof.series[sys].label) || sys;
  }

  function ensureTwin3d() {
    if (!WEBGL_OK || state.twin3dFailed === state.wsId || !state.wsId) return Promise.resolve(null);
    const wsId = state.wsId;
    if (state.twin3d && state.twin3dWs === wsId) return Promise.resolve(state.twin3d);
    if (twin3dPending && twin3dPending.ws === wsId) return twin3dPending.p;
    const host = $("#twin3dHost");
    const enc = encodeURIComponent(wsId);
    const p = (async () => {
      try {
        const mod = await import("/static/twin3d.js?v=10");
        if (state.twin3d) {
          state.twin3d.dispose();
          state.twin3d = null;
          host.querySelectorAll(".twin3d-canvas, .twin3d-labels").forEach((el) => el.remove());
        }
        host.hidden = false;
        host.dataset.loaded = "false";
        $("#chartTwin3d").style.display = "none";
        const ctl = mod.createTwin3D(host, { onHover: twin3dHover, onPick: twin3dPick });
        const bina = await apiFetch(`/api/workspaces/${enc}/bina.json`);
        await ctl.load(`/api/workspaces/${enc}/model.glb`, bina);
        if (state.wsId !== wsId) {
          ctl.dispose();
          return null;
        }
        ctl.setXray(state.twin3dXray);
        if ($("#twin3dSimple").getAttribute("aria-pressed") === "true") ctl.setSimple(true);
        state.twin3d = ctl;
        state.twin3dWs = wsId;
        state.bina = bina;
        setTwinMetaSub();
        return ctl;
      } catch (err) {
        state.twin3dFailed = wsId; // T34: yalnız bu bina üçün; başqa binada 3D yenə cəhd olunur
        reportClientError({ type: "js-error", message: `3D əkiz yüklənmədi: ${err.message}`, stack: err.stack });
        showToast("3D modeli qurula bilmədi — sadə görünüş göstərilir", true);
        host.hidden = true;
        $("#chartTwin3d").style.display = "";
        renderTwin3d(); // Plotly ehtiyat görünüşü
        return null;
      } finally {
        twin3dPending = null;
      }
    })();
    twin3dPending = { ws: wsId, p };
    return p;
  }

  async function renderTwin3dThree() {
    const ctl = await ensureTwin3d();
    if (!ctl) return;
    const sys = $("#twinSysFilter").value || "all";
    const slug = $("#twinProfileSelect").value || "summer_workday";
    const fl = state.floorLoad;
    const legend = $("#twin3dLegend");
    ctl.setFilter(sys);
    if (!fl || !fl.profiles || !fl.profiles[slug]) {
      legend.innerHTML = "<b>Simulyasiya yükü hazırlanır…</b>";
      return;
    }
    if (state.replay && state.replay.on && state.replay.data) {
      renderReplayFrame();
      return;
    }
    ctl.setPulse(null);
    const prof = fl.profiles[slug];
    const h = TWIN_HOUR;
    if (state.twinFocusSystems && sys !== "all" && !state.twinFocusSystems.includes(sys)) {
      state.twinFocusSystems = null; // istifadəçi filtri əl ilə dəyişdi
      state.twinFocusFinding = null;
    }
    let floors;
    let peak;
    let note = "";
    if (sys === "all") {
      floors = prof.floors.map((f) => ({ floor: f.floor, kw: f.total_kw[h] }));
      peak = prof.peak_floor_kw;
    } else if (prof.floors.some((f) => f.systems[sys])) {
      floors = prof.floors.map((f) => ({ floor: f.floor, kw: f.systems[sys] ? f.systems[sys][h] : null }));
      peak = Math.max(...prof.floors.filter((f) => f.systems[sys]).map((f) => Math.max(...f.systems[sys])));
    } else {
      floors = prof.floors.map((f) => ({ floor: f.floor, kw: null }));
      peak = 0;
      const eq = prof.equipment.find((e) => e.system === sys);
      note = `${esc(sysLabel(sys))} mərtəbələrdə deyil — yeri: ${esc(eq ? eq.location : "—")}`;
    }
    ctl.setLoads({
      floors,
      peak,
      equipment: prof.equipment.map((e) => ({ id: e.id, kw: e.kw[h], peak: Math.max(...e.kw) })),
    });
    ctl.setLabels(
      prof.equipment.map((e) => ({
        id: e.id,
        system: e.system,
        text: `${EQUIP_NODE_LABEL[e.id] || e.id} · ${fmtNum(e.kw[h], 1)} kVt`,
        cls: state.twinFocusSystems && state.twinFocusSystems.includes(e.system) ? "focus" : "",
      }))
    );
    if (state.twinFocusSystems) {
      if (state.twinFocusPending) {
        state.twinFocusPending = false;
        ctl.focusSystem(state.twinFocusSystems);
      }
    } else {
      ctl.clearFocus();
    }
    renderTwinFocusBanner(prof);
    renderTwinWhere(prof);
    const what = sys === "all" ? "bütün sistemlər" : esc(sysLabel(sys));
    legend.innerHTML = `
      <b>${esc(prof.label)} · saat ${String(h).padStart(2, "0")}:00</b> — mərtəbə rəngi: ${what}, simulyasiya yükü
      ${peak > 0 ? `<div class="scale"></div><div class="scale-row"><span>0 kVt</span><span>${fmtNum(peak, 1)} kVt (gün ərzində mərtəbə maksimumu)</span></div>` : ""}
      ${note ? `<div class="note">${note}</div>` : ""}
      <div class="note">Mərtəbə yükü sahəyə görə bərabər bölünüb (fərziyyə) — ona görə mərtəbələr eyni rəngdədir. Qabarcıq ölçüsü — qurğunun bu saatdakı yükü.</div>
      <div class="note">Bina sahə, mərtəbə və otaq sayından avtomatik qurulub — real kontur deyil. Yük bölgüsü fərziyyədir.</div>`;
  }

  // Tapıntı → 3D sistem(lər) xəritəsi: əksər tapıntı öz "system" sahəsinə; bəziləri bir neçə sistemə
  const FINDING_SYSTEMS = {
    SIMUL_HC: { systems: ["chiller_vrf", "boiler_pumps"], note: "isitmə və soyutma eyni anda" },
    LOW_OCC: { systems: ["lighting_it", "ahu_vav"], note: "boş zonalarda işıq və AHU sönmür (fərziyyə)" },
    UNEXPLAINED: { systems: ["lighting_it"], note: "avadanlıq məlum deyil — elektrik qalxanlarından başlayın" },
    SPIKE: { systems: ["lighting_it"], note: "qısa sıçrayış — panel və sayğac yoxlaması" },
    CONSTANT: { systems: ["lighting_it", "heaters_plugs"], note: "sutka boyu qoşulu qalan yük — panellər, rozetka xətləri" },
  };
  function findingSystems(f) {
    return (FINDING_SYSTEMS[f.code] && FINDING_SYSTEMS[f.code].systems) || (f.system ? [f.system] : []);
  }
  // Gün tipi tapıntının dövründən: noy–mar qış, iyn–sen yay; keçid ayları ən yaxın mövsümə (apr → qış, may/okt → yay)
  function profileForFinding(f) {
    if (f.code === "WEEKEND" || f.part === "qeyri-iş günü") return "non_workday";
    const a = new Date(f.start), b = new Date(f.end);
    const mid = new Date((a.getTime() + b.getTime()) / 2);
    const m = mid.getMonth() + 1;
    return [11, 12, 1, 2, 3, 4].includes(m) ? "winter_workday" : "summer_workday";
  }

  function renderTwinFocusBanner(prof) {
    const box = $("#twin3dFocus");
    const systems = state.twinFocusSystems;
    const f = systems && state.forensics && (state.forensics.findings || []).find((x) => x.no === state.twinFocusFinding);
    if (!systems || !f) {
      box.hidden = true;
      return;
    }
    const nodes = prof.equipment.filter((e) => systems.includes(e.system));
    const where = nodes.length
      ? nodes.map((e) => `${esc(EQUIP_NODE_LABEL[e.id] || e.id)}`).join(", ")
      : "mərtəbələr üzrə paylanmış";
    const extra = FINDING_SYSTEMS[f.code] ? ` · <b>${esc(FINDING_SYSTEMS[f.code].note)}</b>` : "";
    const days = durationText(f);
    const todo = (f.checklist || [])[0];
    $("#twin3dFocusText").innerHTML = `<b>№${f.no} · ${esc(codeLabel(f.code))}</b>${extra} → ${where}<br>
      <span class="tf-nums">+${fmtNum(f.mean_excess_kw, 1)} kVt orta · ${days} · ${fmtNum(f.waste_kwh)} kVt·s · ≈ ${fmtNum(f.waste_azn)} AZN</span>
      ${todo ? `<br><span class="tf-todo">Nə etməli: ${esc(todo)}</span>` : ""}`;
    box.hidden = false;
  }

  // "Enerji haradadır": Dam / Mərtəbələr / Zirzəmi / Server — /floor_load-dan, seçilmiş profil və saatda (cəm = bina yükü).
  // T13-0: başlıqda "indi" yoxdur — bu tipik gün simulyasiyasıdır, canlı ölçmə deyil.
  function renderTwinWhere(prof) {
    const box = $("#twin3dWhere");
    if (!box) return;
    const h = TWIN_HOUR;
    const eqKw = (pred) => prof.equipment.filter(pred).reduce((a, e) => a + (e.kw[h] || 0), 0);
    const server = prof.floors.reduce((a, f) => a + ((f.systems.server_ac && f.systems.server_ac[h]) || 0), 0);
    const floorsAll = prof.floors.reduce((a, f) => a + (f.total_kw[h] || 0), 0);
    const groups = [
      { k: "Dam", kw: eqKw((e) => e.id.endsWith("__dam")) },
      { k: "Mərtəbələr", kw: floorsAll - server },
      { k: "Zirzəmi", kw: eqKw((e) => e.id.endsWith("__zirzemi")) },
      { k: "Server", kw: server },
    ];
    renderWhereGroups(groups, `Tipik ${String(prof.label || "").replace(/^./, (c) => c.toLocaleLowerCase("az"))} · ${String(h).padStart(2, "0")}:00 — simulyasiya`);
  }
  function renderWhereGroups(groups, title) {
    const box = $("#twin3dWhere");
    if (!box) return;
    const tot = groups.reduce((a, g) => a + g.kw, 0) || 1;
    box.innerHTML = `<b>Enerji haradadır?</b> <small>${esc(title)} · ${fmtNum(tot, 0)} kVt</small>` +
      groups.map((g) => `<div class="tw-row"><span>${g.k}</span><div class="tw-bar"><i style="width:${((100 * g.kw) / tot).toFixed(1)}%"></i></div><b>${fmtNum((100 * g.kw) / tot, 0)}%</b></div>`).join("") +
      `<small>Simulyasiya · bölgü fərziyyədir</small>`;
  }

  function focusFindingIn3d() {
    const f = ((state.forensics && state.forensics.findings) || []).find((x) => x.no === state.selectedFindingNo);
    if (!f) return;
    const systems = findingSystems(f);
    if (!systems.length) return;
    state.twinFocusSystems = systems;
    state.twinFocusFinding = f.no;
    state.twinFocusPending = true;
    const sel = $("#twinSysFilter");
    sel.value = systems.length === 1 && Array.from(sel.options).some((o) => o.value === systems[0]) ? systems[0] : "all";
    const ps = $("#twinProfileSelect");
    const slug = profileForFinding(f);
    if (Array.from(ps.options).some((o) => o.value === slug) && ps.value !== slug) {
      ps.value = slug;
      renderTwinProfile();
    }
    setTwinXray(true); // fokusda Daxili görünüş
    switchView("twin");
  }

  function setTwinXray(on) {
    state.twin3dXray = !!on;
    document.querySelectorAll("#twin3dViewGroup .seg-btn").forEach((b) => b.classList.toggle("active", (b.dataset.view3d === "xray") === state.twin3dXray));
    if (state.twin3d) state.twin3d.setXray(state.twin3dXray);
  }

  function twin3dHover(info, x, y) {
    const tip = $("#twin3dTip");
    const fl = state.floorLoad;
    const slug = $("#twinProfileSelect").value || "summer_workday";
    const prof = fl && fl.profiles && fl.profiles[slug];
    if (!info || !prof) {
      tip.hidden = true;
      return;
    }
    const h = TWIN_HOUR;
    let html = "";
    const rp = state.replay;
    if (rp && rp.on && rp.data) {
      const d = rp.data;
      const i = rp.i;
      const id = info.kind === "floor" ? `mertebe_${String(info.floor).padStart(2, "0")}` : info.id;
      const src = info.kind === "floor" ? d.floors.find((f) => f.id === id) : d.equipment.find((e) => e.id === id);
      if (!src) return;
      tip.innerHTML = `${esc(nodeTitle(id))} · <b>${fmtNum(src.kw[i], 1)} kVt</b> (${fmtHourTs(d.t[i])})<br>israf: ${fmtNum(src.waste_kw[i], 1)} kVt<br><small>Simulyasiya · kliklə — necə alındı?</small>`;
      tip.hidden = false;
      tip.style.left = `${x + 14}px`;
      tip.style.top = `${y + 14}px`;
      return;
    }
    if (info.kind === "floor") {
      const f = prof.floors.find((r) => r.floor === info.floor);
      if (!f) return;
      const parts = Object.keys(f.systems)
        .map((k) => `${esc(sysLabel(k))}: ${fmtNum(f.systems[k][h], 1)} kVt`)
        .join("<br>");
      html = `Mərtəbə ${f.floor} · <b>${fmtNum(f.total_kw[h], 1)} kVt</b> (${String(h).padStart(2, "0")}:00)<br>${parts}<br><small>Simulyasiya · ${esc(prof.label)}</small>`;
    } else {
      const e = prof.equipment.find((r) => r.id === info.id);
      if (!e) return;
      html = `${esc(EQUIP_NODE_LABEL[e.id] || e.id)} · <b>${fmtNum(e.kw[h], 1)} kVt</b><br>${esc(sysLabel(e.system))}<br><small>Simulyasiya · yeri fərziyyədir</small>`;
    }
    tip.innerHTML = html;
    tip.hidden = false;
    tip.style.left = `${x + 14}px`;
    tip.style.top = `${y + 14}px`;
  }

  // ---- T13: şəffaflıq qatı, canlı təkrar, tövsiyə kartı. Bütün rəqəmlər API-dən; burada yalnız mətn şablonları. ----
  const PROV_ORDER = ["olculub", "model", "pay", "ferziyye", "norma", "giris"];
  function provChips(list) {
    const P = (state.twin && state.twin.provenance) || {};
    return (list || []).map((k) => `<span class="prov prov-${k}" title="${esc((P[k] && P[k].text) || k)}">${esc((P[k] && P[k].label) || k)}</span>`).join("");
  }
  function renderProvLegend() {
    const box = $("#twinProvLegend");
    if (!box) return;
    const P = (state.twin && state.twin.provenance) || {};
    box.innerHTML = `<b>Rəqəm haradan gəlir?</b> ` +
      PROV_ORDER.filter((k) => P[k]).map((k) => `<span class="prov-item">${provChips([k])}<small>${esc(P[k].text)}</small></span>`).join("") +
      `<small class="prov-note">Hər rəqəmin yanında zəncir: ən sağdakı nişan ən zəif halqadır. Otaq səviyyəsi göstərilmir — bunun üçün sensor lazımdır.</small>`;
  }
  const SYS_SHORT = { chiller_vrf: "Çiller", boiler_pumps: "Qazanxana", ahu_vav: "AHU", lighting_it: "İşıq/İT", server_ac: "Server", heaters_plugs: "Qızdırıcılar" };
  const NODE_PLACE = { chiller_vrf__dam: "Dam", ahu_vav__dam: "Dam", boiler_pumps__zirzemi: "Zirzəmi", ahu_vav__mertebeler: "Mərtəbələr", lighting_it__qalxanlar: "Mərtəbələr", server_ac__mertebe_01: "1-ci mərtəbə" };
  function nodeTitle(id) {
    if (!id) return "Bütün mərtəbələr";
    if (id.startsWith("mertebe_")) return `Mərtəbə ${Number(id.slice(8))}`;
    return EQUIP_NODE_LABEL[id] || id;
  }
  function fmtHourTs(t) {
    // "2025-06-23 14" → "23.06 14:00"
    return `${t.slice(8, 10)}.${t.slice(5, 7)} ${t.slice(11, 13)}:00`;
  }
  function openFindingInForensics(no) {
    if (!state.forensics || !(state.forensics.findings || []).some((f) => f.no === no)) return;
    stopReplay();
    state.selectedFindingNo = no;
    switchView("forensics");
    renderForensicsView();
  }
  function findingLink(no) {
    return `<a href="?bolme=forensics&tapinti=${no}" class="js-open-finding" data-fno="${no}">Forensika-da aç →</a>`;
  }
  document.addEventListener("click", (ev) => {
    const a = ev.target.closest && ev.target.closest(".js-open-finding");
    if (!a) return;
    ev.preventDefault();
    openFindingInForensics(Number(a.dataset.fno));
  });

  // "Bu rəqəm necə alındı?" — mərtəbə və ya avadanlıq node-u (waste_map, /twin)
  function renderTwinExplain(info) {
    const body = $("#twinExplainBody");
    if (!body) return;
    const wm = state.twin && state.twin.waste_map;
    if (!info || !wm) {
      body.innerHTML = `<span class="muted">Boş yerə klikləndi. Daxili görünüşdə mərtəbəyə və ya avadanlığa klikləyin.</span>`;
      return;
    }
    const id = info.kind === "floor" ? `mertebe_${String(info.floor).padStart(2, "0")}` : info.id;
    const nd = (wm.nodes || []).find((n) => n.id === id);
    if (!nd) {
      body.innerHTML = `<span class="muted">${esc(nodeTitle(id))}: bu hissə üçün hesablanmış rəqəm yoxdur.</span>`;
      return;
    }
    state.twinExplainId = id;
    const rules = wm.rules || {};
    const pct = (x) => `${fmtNum(100 * x, x < 0.1 ? 1 : 0)}%`;
    const contrib = (nd.contributions || []).map((c) => {
      const split = c.system_share < 1 ? ` × ${pct(c.system_share)} ${provChips(["ferziyye"])} <small>soyutma və isitmə yarı-yarı</small>` : ` ${provChips(["ferziyye"])} <small>səbəb kataloqu</small>`;
      return `<li><div class="ch-step"><b>№${c.no} · ${esc(codeLabel(c.code))}</b>: ${fmtNum(c.finding_kwh)} kVt·s ${provChips(["olculub"])} <small>faktiki − baza modeli, tapıntının saatlarında</small></div>
        <div class="ch-step">→ sistem: ${esc(sysLabel(c.system))}${split}</div>
        <div class="ch-step">→ bu hissəyə ${pct(c.node_share)} ${provChips(["ferziyye"])} <small>bina.json: ${esc(rules[c.system] || "—")}</small></div>
        <div class="ch-step ch-res">= <b>${fmtNum(c.kwh)} kVt·s</b> ${provChips(c.prov.kwh)} · ${findingLink(c.no)}</div></li>`;
    }).join("");
    const shareFit = new Map((((state.twin && state.twin.building_meta) || {}).share_fit || []).map((r) => [r.system, r]));
    const expParts = (nd.expected_parts || []).map((p) => {
      const sf = shareFit.get(p.system);
      const shareTxt = sf ? ` (illik pay: simulyasiyada ${fmtNum(sf.sim_share_pct, 1)}%, alt-sayğacda ${fmtNum(sf.submeter_share_pct, 1)}%)` : "";
      return `<li>${esc(sysLabel(p.system))}: ${fmtNum(p.system_kwh)} kVt·s ${provChips(p.prov.system_kwh)} <small>baza modeli hər saat sistemlərə bölünüb${shareTxt}</small> → ${pct(p.node_share)} ${provChips(["ferziyye"])} = ${fmtNum(p.kwh)} kVt·s</li>`;
    }).join("");
    let now = "";
    const rp = state.replay;
    if (rp && rp.on && rp.data) {
      const i = rp.i;
      const src = id.startsWith("mertebe_") ? rp.data.floors.find((f) => f.id === id) : rp.data.equipment.find((e) => e.id === id);
      if (src) now = `<div class="ex-now">Bu saat (${fmtHourTs(rp.data.t[i])}): yük <b>${fmtNum(src.kw[i], 1)} kVt</b>, o cümlədən tapıntılara aid israf <b>${fmtNum(src.waste_kw[i], 1)} kVt</b> ${provChips(["model", "pay", "olculub", "ferziyye"])}</div>`;
    }
    // T14-1 (P15): seçilmiş saat üçün baza modelinin meyli (sayğac ortasına nisbətən)
    let biasHtml = "";
    if (!(rp && rp.on)) {
      const slug = ($("#twinProfileSelect") && $("#twinProfileSelect").value) || "summer_workday";
      const prof = ((state.twin && state.twin.typical_profiles) || {})[slug];
      const mb = prof && prof.model_bias;
      const b = mb ? mb.bias_pct[TWIN_HOUR] : null;
      if (b !== null && b !== undefined) {
        const warn = Math.abs(b) > (mb.warn_abs_pct || 5);
        const dir = b >= 0 ? "yüksəkdir" : "aşağıdır";
        biasHtml = `<div class="ex-bias${warn ? " warn" : ""}">${warn ? `<span class="pill pill-amber">model meyli</span> ` : ""}Model bu saatda (${esc(String(prof.label || "").replace(/ \(.*\)$/, "").toLocaleLowerCase("az"))}, ${String(TWIN_HOUR).padStart(2, "0")}:00) sayğac ortasından <b>${fmtNum(Math.abs(b), 1)}% ${dir}</b> ${provChips(mb.prov)} <small>baza modeli ÷ sayğac − 1, tapıntısız saatlarda (n=${fmtNum(mb.n_hours[TWIN_HOUR])}): ${fmtNum(mb.base_kw[TWIN_HOUR], 1)} ÷ ${fmtNum(mb.meter_kw[TWIN_HOUR], 1)} kVt</small></div>`;
      }
    }
    const sys = nd.system;
    const norms = sys ? ((state.komanda && state.komanda.norms) || []).filter((n) => n.sistem_key === sys) : [];
    const normHtml = !sys ? "" : norms.length
      ? norms.map((n) => `<div class="ex-norm">${esc(n.gosterici)}: Simulyasiya ${n.sim_value === null ? "hesablanmır" : `<b>${fmtNum(n.sim_value, 1)}</b> ${provChips(n.prov.sim_value)}`} · Norma ${n.norma_deyeri === null ? `<b>tapılmadı</b> <small>(${esc(n.qeyd || n.menbe)})</small>` : `<b>${fmtNum(n.norma_deyeri, 1)} ${esc(n.vahid)}</b> ${provChips(["norma"])} <small>(${esc(n.menbe)})</small>`}${n.diff_pct === null ? "" : ` · Fərq: <b>${n.diff_pct > 0 ? "+" : ""}${fmtNum(n.diff_pct, 1)}%</b>`}</div>`).join("")
      : `<div class="ex-norm muted">Norma: komanda faylı gözlənilir (data/norma/cihaz_normalari.csv)</div>`;
    body.innerHTML = `
      <div class="ex-head"><b>${esc(nodeTitle(id))}</b>${nd.in_sum ? "" : ` <small>(mərtəbələrdəki payların cəmi — ayrıca sayılmır)</small>`}</div>
      <div class="ex-kpis">
        <div><span>Gözlənilən, il</span><b>${fmtNum(nd.expected_kwh)} kVt·s</b>${provChips(nd.prov.expected_kwh)}</div>
        <div><span>İsraf, il</span><b>${fmtNum(nd.waste_kwh)} kVt·s</b>${provChips(nd.prov.waste_kwh)}</div>
        <div><span>İsraf indeksi</span><b>${fmtNum(nd.index_pct, 1)}%</b><small>israf ÷ gözlənilən</small></div>
      </div>
      ${now}
      ${biasHtml}
      <div class="ex-sec">İsraf zənciri</div>
      ${contrib ? `<ol class="ex-chain">${contrib}</ol>` : `<div class="muted">Bu hissəyə düşən tapıntı yoxdur — indeks 0 (uydurulmur).</div>`}
      <div class="ex-sec">Gözlənilən istehlak</div>
      <ul class="ex-exp">${expParts || "<li>—</li>"}</ul>
      ${normHtml}
      <div class="ex-room">Otaq səviyyəsi göstərilmir — bunun üçün otaq/zona sensorları lazımdır (aşağıda Sensor planı).</div>`;
  }
  function twin3dPick(info) {
    renderTwinExplain(info);
  }

  // ---- Canlı təkrar (T13-2): /replay?start&days ----
  state.replay = { on: false, playing: false, data: null, i: 0, acc: 0, last: 0, raf: 0, start: null, loading: false };
  function replayDefaultStart() {
    const d = state.dashboard;
    if (!d || !d.hourly_series) return null;
    return hourlyDefaultRange(d)[0].slice(0, 10);
  }
  // demo-11: aralıq seçimi — «başlanğıc → son» (ən çox 31 gün, API limiti); son boşdursa 14 gün
  const REPLAY_DEFAULT_DAYS = 14, REPLAY_MAX_DAYS = 31;
  function isoAddDays(iso, n) {
    const d = new Date(iso + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  }
  function replayDays(start) {
    const end = ($("#replayEnd") && $("#replayEnd").value) || "";
    if (!start || !end) return REPLAY_DEFAULT_DAYS;
    const n = Math.round((Date.parse(end + "T00:00:00Z") - Date.parse(start + "T00:00:00Z")) / 86400000) + 1;
    return Math.max(1, Math.min(REPLAY_MAX_DAYS, n || REPLAY_DEFAULT_DAYS));
  }
  // Son tarixi başlanğıca uyğunlaşdırır: boşdursa start+13, start-dan əvvəldirsə start, 31 gündən uzundursa kəsir
  function replaySyncEnd(notify) {
    const rs = $("#replayStart"), re = $("#replayEnd");
    if (!rs || !re || !rs.value) return;
    re.min = rs.value;
    re.max = isoAddDays(rs.value, REPLAY_MAX_DAYS - 1);
    if (!re.value) re.value = isoAddDays(rs.value, REPLAY_DEFAULT_DAYS - 1);
    else if (re.value < rs.value) re.value = rs.value;
    else if (re.value > re.max) {
      re.value = re.max;
      if (notify) showToast(`Aralıq ən çox ${REPLAY_MAX_DAYS} gün ola bilər — son tarix ${isoToAz(re.max)} edildi.`);
    }
  }
  async function loadReplay(start) {
    const rp = state.replay;
    if (!state.wsId || rp.loading) return null;
    rp.loading = true;
    try {
      const days = replayDays(start);
      const data = await apiFetch(`/api/workspaces/${encodeURIComponent(state.wsId)}/replay?start=${encodeURIComponent(start)}&days=${days}`);
      rp.data = data;
      rp.start = start;
      rp.key = `${start}|${days}`;
      rp.i = 0;
      rp.acc = 0;
      rp.shownEvents = 0;
      const sl = $("#replaySlider");
      sl.max = String(data.hours - 1);
      sl.value = "0";
      return data;
    } finally {
      rp.loading = false;
    }
  }
  // Yeni iş mühiti: təkrar datası atılır, pəncərə yenidən ən böyük tapıntıdan
  function exitReplayData() {
    stopReplay();
    const rp = state.replay;
    rp.on = false;
    rp.data = null;
    rp.start = null;
    rp.i = 0;
    state.twinExplainId = null;
    const rs = $("#replayStart");
    if (rs) rs.value = "";
    const re = $("#replayEnd");
    if (re) re.value = "";
    rp.key = null;
    const ex = $("#replayExit");
    if (ex) ex.hidden = true;
    const nw = $("#replayNow");
    if (nw) nw.innerHTML = "";
    const fd = $("#replayFeed");
    if (fd) fd.innerHTML = `<div class="muted">▶ düyməsini basın — hadisələr burada görünəcək.</div>`;
    const eb = $("#twinExplainBody");
    if (eb) eb.innerHTML = "Hələ heç nə seçilməyib.";
    if (state.twin3d) state.twin3d.setPulse(null);
  }
  function stopReplay() {
    const rp = state.replay;
    rp.playing = false;
    if (rp.raf) cancelAnimationFrame(rp.raf);
    rp.raf = 0;
    const b = $("#replayPlay");
    if (b) b.textContent = "▶ Saat-saat təkrar";
  }
  function exitReplay() {
    stopReplay();
    const rp = state.replay;
    rp.on = false;
    $("#replayExit").hidden = true;
    $("#replayNow").innerHTML = "";
    if (state.twin3d) state.twin3d.setPulse(null);
    renderTwin3d();
  }
  async function toggleReplay() {
    const rp = state.replay;
    if (rp.playing) {
      stopReplay();
      return;
    }
    const start = $("#replayStart").value || replayDefaultStart();
    if (!start) return;
    try {
      if (!rp.data || rp.key !== `${start}|${replayDays(start)}`) await loadReplay(start);
    } catch (err) {
      showToast(err.message, true);
      return;
    }
    if (rp.i >= rp.data.hours - 1) {
      rp.i = 0;
      rp.shownEvents = 0;
    }
    rp.on = true;
    rp.playing = true;
    rp.last = performance.now();
    $("#replayExit").hidden = false;
    $("#replayPlay").textContent = "⏸ Dayandır";
    const step = (now) => {
      if (!rp.playing) return;
      const speed = Number($("#replaySpeed").value) || 24; // saat / san
      rp.acc += ((now - rp.last) / 1000) * speed;
      rp.last = now;
      if (rp.acc >= 1) {
        const adv = Math.floor(rp.acc);
        rp.acc -= adv;
        rp.i = Math.min(rp.data.hours - 1, rp.i + adv);
        $("#replaySlider").value = String(rp.i);
        renderReplayFrame();
        if (rp.i >= rp.data.hours - 1) {
          stopReplay();
          return;
        }
      }
      rp.raf = requestAnimationFrame(step);
    };
    renderReplayFrame();
    rp.raf = requestAnimationFrame(step);
  }
  async function seekReplay(i) {
    const rp = state.replay;
    if (!rp.data) {
      const start = $("#replayStart").value || replayDefaultStart();
      if (!start) return;
      await loadReplay(start);
    }
    rp.on = true;
    rp.i = Math.max(0, Math.min(rp.data.hours - 1, i));
    $("#replayExit").hidden = false;
    renderReplayFrame();
  }

  function renderReplayFrame() {
    const rp = state.replay;
    const d = rp.data;
    if (!d || !rp.on) return;
    const i = rp.i;
    $("#replayTime").textContent = `${d.t[i].slice(8, 10)}.${d.t[i].slice(5, 7)}.${d.t[i].slice(0, 4)} ${d.t[i].slice(11, 13)}:00 · ${i + 1}/${d.hours} saat`;
    const act = d.active[i] || [];
    const ex = d.excess_kw[i];
    $("#replayNow").innerHTML = `
      <span>Faktiki <b>${fmtNum(d.actual_kw[i], 0)} kVt</b> ${provChips(d.prov.actual_kw)}</span>
      <span>Gözlənilən <b>${fmtNum(d.model_kw[i], 0)} kVt</b> ${provChips(d.prov.model_kw)}</span>
      <span>Fərq <b>${ex >= 0 ? "+" : ""}${fmtNum(ex, 0)} kVt</b> ${provChips(d.prov.excess_kw)}</span>
      <span>Tapıntılara aid israf <b>${fmtNum(d.waste_kw[i], 1)} kVt</b> ${provChips(d.prov.waste_kw)}${
        // T14-3: israf bu saatın ölçülən fərqindən böyükdürsə — tapıntının kVt·s-i epizodun saatlarına paylanıb, bu saatın ölçüsü deyil
        d.waste_kw[i] > Math.max(ex, 0) * 1.01 + 0.1
          ? ` <span class="pill pill-amber" title="Tapıntının kVt·s-i (mühərrikin hesabı) epizodun bütün saatlarına ölçülən artığa mütənasib paylanıb; bu saatda paylanan pay ölçülən fərqdən böyükdür">epizod üzrə paylanma</span>`
          : ""}</span>
      <span>Aktiv: ${act.length ? act.map((n) => `<a href="?bolme=forensics&tapinti=${n}" class="js-open-finding" data-fno="${n}">№${n}</a>`).join(", ") : "—"}</span>`;
    // 3D
    const ctl = state.twin3d;
    if (ctl) {
      ctl.setFilter($("#twinSysFilter").value || "all");
      ctl.setLoads({
        floors: d.floors.map((f) => ({ floor: f.floor, kw: f.kw[i] })),
        peak: d.floor_peak_kw,
        equipment: d.equipment.map((e) => ({ id: e.id, system: e.system, kw: e.kw[i] })),
      });
      ctl.setLabels(d.equipment.map((e) => ({
        id: e.id,
        system: e.system,
        text: `${EQUIP_NODE_LABEL[e.id] || e.id} · ${fmtNum(e.kw[i], 1)} kVt${e.waste_kw[i] > 0.05 ? ` (israf ${fmtNum(e.waste_kw[i], 1)})` : ""}`,
        cls: e.waste_kw[i] > 0.05 ? "focus" : "",
      })));
      const sysOn = new Set();
      act.forEach((no) => {
        const f = d.findings.find((x) => x.no === no);
        if (f) f.systems.forEach((s) => sysOn.add(s));
      });
      ctl.setPulse(Array.from(sysOn));
      const dam = d.equipment.filter((e) => e.in_sum && e.id.endsWith("__dam")).reduce((a, e) => a + e.kw[i], 0);
      const zir = d.equipment.filter((e) => e.in_sum && e.id.endsWith("__zirzemi")).reduce((a, e) => a + e.kw[i], 0);
      const srv = (d.equipment.find((e) => e.id === "server_ac__mertebe_01") || { kw: [] }).kw[i] || 0;
      const fl = d.floors.reduce((a, f) => a + f.kw[i], 0);
      renderWhereGroups([{ k: "Dam", kw: dam }, { k: "Mərtəbələr", kw: fl - srv }, { k: "Zirzəmi", kw: zir }, { k: "Server", kw: srv }], `2025 datasının təkrarı · ${fmtHourTs(d.t[i])} — simulyasiya`);
      $("#twin3dLegend").innerHTML = `
        <b>Təkrar (2025 datası) · ${fmtHourTs(d.t[i])}</b> — mərtəbə rəngi: gözlənilən yük + tapıntılara aid israf
        <div class="scale"></div><div class="scale-row"><span>0 kVt</span><span>${fmtNum(d.floor_peak_kw, 1)} kVt (pəncərədə mərtəbə maksimumu)</span></div>
        <div class="note">Terrakota parıltı — həmin saatda aktiv tapıntının sistemi. ${provChips(d.prov["floors.kw"])}</div>`;
    }
    renderReplayFeed();
    if (state.twinExplainId) renderTwinExplain(state.twinExplainId.startsWith("mertebe_") ? { kind: "floor", floor: Number(state.twinExplainId.slice(8)) } : { kind: "equipment", id: state.twinExplainId });
  }

  function renderReplayFeed() {
    const rp = state.replay;
    const d = rp.data;
    const box = $("#replayFeed");
    if (!d || !box) return;
    const cards = new Map(((state.tovsiye && state.tovsiye.cards) || []).map((c) => [c.no, c]));
    const evs = d.events.filter((e) => e.i <= rp.i);
    if (evs.length === rp.shownEvents && box.dataset.ws === state.wsId) return;
    rp.shownEvents = evs.length;
    box.dataset.ws = state.wsId;
    const KIND = { start: "başladı", peak: "günün zirvəsi", end: "son gün", first_seen: "pəncərədə ilk görünmə", last_seen: "pəncərədə son görünmə" };
    box.innerHTML = evs.length
      ? evs.slice(-40).reverse().map((e) => {
          const c = cards.get(e.no);
          const todo = c && c.ne_etmeli && c.ne_etmeli[0];
          const pctTxt = e.pct_vs_expected === null ? "" : `: gözləniləndən <b>+${fmtNum(e.pct_vs_expected, 0)}%</b> ${provChips(e.prov.pct_vs_expected)}`;
          return `<div class="feed-row kind-${e.kind}" data-fno="${e.no}">
            <span class="feed-t">${fmtHourTs(d.t[e.i])}</span>
            <span>${esc(NODE_PLACE[e.node] || "Bütün mərtəbələr")} · ${esc(SYS_SHORT[e.system] || sysLabel(e.system))}${pctTxt} · <a href="?bolme=forensics&tapinti=${e.no}" class="js-open-finding" data-fno="${e.no}">№${e.no}</a> ${KIND[e.kind] || ""}
            ${todo ? `<br><small class="feed-todo">Tövsiyə: ${esc(todo)}</small>` : ""}</span></div>`;
        }).join("")
      : `<div class="muted">Bu ana qədər hadisə yoxdur.</div>`;
  }

  // Sensor planı + komanda faylları (/komanda)
  const TEAM_FILE_LABEL = { cihaz_normalari: "Cihaz normaları", sensorlar: "Sensor planı", ferziyye: "What-if diapazonları", katalog: "Tövsiyə kataloqu" };
  const TEAM_STATUS = { oxundu: ["pill-green", "oxundu"], gozlenilir: ["pill-gray", "komanda faylı gözlənilir"], sablon: ["pill-amber", "şablon — mənbə gözlənilir"], xeta: ["pill-red", "qüsurlu — xəbərdarlığa bax"] };
  function renderSensorPlan() {
    const k = state.komanda;
    const body = $("#sensorPlanBody");
    const st = $("#teamFilesStatus");
    if (!body || !st) return;
    if (!k) {
      body.innerHTML = `<span class="muted">Komanda faylları oxunmadı.</span>`;
      st.innerHTML = "";
      return;
    }
    const sens = k.sensors || [];
    body.innerHTML = sens.length
      ? `<table class="data-table"><thead><tr><th>İsraf</th><th>Sensor</th><th>Nəyi ölçür</th><th>Harada</th><th>Təxmini qiymət</th><th>Mənbə</th></tr></thead><tbody>${sens.map((s) => `<tr><td>${esc(codeLabel(s.israf_kodu))}</td><td>${esc(s.sensor)}</td><td>${esc(s.olcdu)}</td><td>${esc(s.yerlesme)}</td><td>${s.texmini_qiymet_azn === null ? "—" : `${fmtNum(s.texmini_qiymet_azn)} AZN ${provChips(["norma"])}`}</td><td><small>${esc(s.menbe)}</small></td></tr>`).join("")}</tbody></table>`
      : `<div class="muted">Komanda faylı gözlənilir: <code>data/norma/sensorlar.csv</code> — Voltİz sensor siyahısı uydurmur.</div>`;
    st.innerHTML = Object.entries(k.files || {}).map(([key, f]) => {
      const [cls, txt] = TEAM_STATUS[f.status] || ["pill-gray", f.status];
      const warn = (f.warnings || []).length ? `<div class="tf-warn">${f.warnings.slice(0, 4).map(esc).join("<br>")}</div>` : "";
      return `<div class="tf-row"><span>${esc(TEAM_FILE_LABEL[key] || key)}</span><code>${esc(f.file)}</code><span class="pill ${cls}">${esc(txt)}${f.status === "oxundu" ? ` · ${f.rows} sətir` : ""}</span>${warn}</div>`;
    }).join("") + `<small class="muted">Sxem: docs/KOMANDA_FAYLLARI.md · fayl yoxdursa heç nə uydurulmur</small>`;
  }

  // T17-2: Norma ilə müqayisə (/komanda → norm_panel). Rəqəmlər API-dən; orta_vt_m2 normaları yalnız mətnlə.
  const SYS_AZ = { chiller_vrf: "Çiller/VRF", ahu_vav: "AHU/VAV", boiler_pumps: "İsitmə nasosları", heaters_plugs: "Qızdırıcılar/rozetkalar", lighting_it: "İşıq/İT", server_ac: "Server soyutması" };
  function renderNormPanel() {
    const body = $("#normPanelBody");
    const ttl = $("#normPanelTitle");
    if (!body) return;
    const np = state.komanda && state.komanda.norm_panel;
    if (!np || !(np.groups || []).length) {
      body.innerHTML = `<div class="muted">Norma: komanda faylı gözlənilir (data/norma/cihaz_normalari.csv) — Voltİz norma uydurmur.</div>`;
      return;
    }
    if (ttl && np.title) ttl.innerHTML = `<b>${esc(np.title)}</b>`;
    const lvl = (l) => (l ? `<small class="muted">${esc(l)}</small>` : "");
    const groups = np.groups.map((g) => {
      const maxV = Math.max(g.sim_value, ...g.norms.map((n) => n.value)) * 1.08 || 1;
      const marks = g.norms.map((n) => `<span class="nm-mark" style="left:${((100 * n.value) / maxV).toFixed(1)}%" title="${esc(`${n.level}: ${n.value} — ${n.menbe}`)}"><i></i><em>${fmtNum(n.value, 0)}</em></span>`).join("");
      return `<div class="nm-group">
        <div class="nm-head"><b>${esc(g.label)}</b> <small class="muted">${g.systems.map((x) => esc(SYS_AZ[x] || x)).join(" + ")}</small></div>
        <div class="nm-bar"><span class="nm-fill ${g.below_typical ? "ok" : "high"}" style="width:${((100 * g.sim_value) / maxV).toFixed(1)}%"></span>${marks}</div>
        <div class="nm-legend">Bizdə: <b>${fmtNum(g.sim_value, 1)} ${esc(g.unit)}</b> ${provChips(g.prov.sim_value)} · Norma: ${g.norms.map((n) => `<b>${fmtNum(n.value, 0)}</b> ${lvl(n.level)}`).join(" / ")} ${provChips(["norma"])}</div>
        ${g.note ? `<div class="nm-note">${esc(g.note)}</div>` : ""}
        <div class="nm-src">Mənbə: ${esc([...new Set(g.norms.map((n) => n.menbe))].join("; "))}</div>
      </div>`;
    }).join("");
    const txt = (np.text_only || []).map((t) => `<li><b>${esc(SYS_AZ[t.sistem_key] || t.sistem_key)}</b>: ${fmtNum(t.value, 2)} ${esc(t.vahid)} ${lvl(t.level)} — <small>${esc(t.qeyd)}</small> <small class="muted">(${esc(t.menbe)})</small></li>`).join("");
    const nf = (np.not_found || []).map((t) => `<li><b>${esc(SYS_AZ[t.sistem_key] || t.sistem_key)}</b>: norma tapılmadı${t.in_group ? " (yuxarıdakı qrupa daxildir)" : ""} — <small>${esc(t.qeyd)}</small></li>`).join("");
    body.innerHTML = `<div class="nm-grid">${groups}</div>
      ${txt ? `<div class="nm-sub"><b>Güc sıxlığı normaları</b> <small class="muted">(Vt/m² — illiyə çevrilmir, yalnız məlumat üçün)</small><ul>${txt}</ul></div>` : ""}
      ${nf ? `<div class="nm-sub"><b>Norması tapılmayan qruplar</b><ul>${nf}</ul></div>` : ""}
      <p class="muted" style="font-size:12px;margin:8px 0 0">${esc(np.note)}</p>`;
  }

  // Tövsiyə kartı (T13-3): /tovsiye
  // T18: məsul və yoxlama siyahısı YALNIZ göstərmə qatında komanda kataloqundan (data/tovsiye/katalog.json);
  // insident qeydi (SQLite) və qızıl nüsxə dəyişmir. Katalog yoxdursa — tapıntının/insidentin öz mətni.
  function catalogCard(no) {
    const tv = state.tovsiye;
    const c = tv && (tv.cards || []).find((x) => x.no === no);
    return c && c.source ? c : null;
  }
  function displayOwner(no, fallback) {
    const c = catalogCard(no);
    return c && c.source.kime === "komanda faylı" && c.kime ? c.kime : fallback;
  }
  function displayChecklist(no, fallback) {
    const c = catalogCard(no);
    return c && c.source.ne_etmeli === "komanda faylı" && (c.ne_etmeli || []).length ? c.ne_etmeli : fallback || [];
  }

  function renderTovsiye(f) {
    const box = $("#fdTovsiye");
    if (!box) return;
    const tv = state.tovsiye;
    const c = tv && (tv.cards || []).find((x) => x.no === f.no);
    if (!c) {
      box.innerHTML = `<div class="muted">Tövsiyə kartı yüklənir…</div>`;
      return;
    }
    const src = (k) => `<small class="tv-src">${esc(c.source[k])}</small>`;
    const sv = c.saving;
    const tgOn = !!tv.telegram_configured;
    const todo = c.ne_etmeli || [];
    const sens = c.sensors || [];
    const qz = c.qaz;
    const qzTip = qz ? [`Tarif: ${qz.menbe.tarif}`, `Səmərəlilik: ${qz.menbe.seb}`, `kVt·s/m³: ${qz.menbe.kvts}`].join(" | ") : "";
    box.innerHTML = `<div class="tv-card">
      <div class="tv-row"><span class="tv-k">Kimə</span><span><b>${esc(c.kime)}</b> ${src("kime")}</span></div>
      <div class="tv-row"><span class="tv-k">Nə vaxt</span><span>${esc(c.ne_vaxt || "—")} ${src("ne_vaxt")}</span></div>
      <div class="tv-row"><span class="tv-k">İlk addım</span><span><span class="tv-clamp">${esc(todo[0] || "—")}</span> ${src("ne_etmeli")}</span></div>
      <details class="tv-more"><summary>ətraflı</summary>
        ${todo.length > 1 ? `<div class="tv-row"><span class="tv-k">Sonrakı addımlar</span><span><ol start="2">${todo.slice(1).map((x) => `<li>${esc(x)}</li>`).join("")}</ol></span></div>` : ""}
        <div class="tv-row"><span class="tv-k">Necə yoxlanır</span><span>${esc(c.nece_yoxlanir)} ${src("nece_yoxlanir")}</span></div>
        <div class="tv-row"><span class="tv-k">Mənbə</span><span><small>${c.menbe ? esc(c.menbe) : "komanda faylı gözlənilir (data/tovsiye/katalog.json → menbe)"}</small></span></div>
      </details>
      ${sens.length ? `<div class="tv-row tv-adv"><span class="tv-k">Bunu birbaşa ölçən sensor</span><span>${sens.map((x) => `<div class="tv-sensor"><b>${esc(x.sensor)}</b> — ${esc(x.olcdu)}<br><small>${esc(x.yerlesme)}</small> · <b>${esc(x.price_text)}</b> ${x.texmini_qiymet_azn === null ? "" : provChips(["norma"])}</div>`).join("")}</span></div>` : ""}
      ${qz ? `<div class="tv-row tv-gas tv-adv"><span class="tv-k">Qazla müqayisə</span><span><span class="prov prov-ferziyye" tabindex="0" title="${esc(qzTip)}">fərziyyə</span> ${esc(qz.text)}.<br>
        Qızdırıcılar söndürülsə otaq yenə qazanxana ilə isidilir — <b>xalis qənaət ≈ ${fmtNum(qz.net_low_azn)}–${fmtNum(qz.net_high_azn)} AZN</b> <small class="muted">(${fmtNum(qz.x_kwh)} kVt·s israf üzrə; alt həd — qazanxana istiliyi çıxılır)</small> ${tip(qzTip)}</span></div>` : ""}
      <div class="tv-row"><span class="tv-k">Tədbir görülsə</span><span>${sv ? `gözlənilən qənaət (proqnoz): <b>${fmtNum(sv.cons_kwh)}–${fmtNum(sv.base_kwh)} kVt·s</b> · ≈ ${fmtNum(sv.cons_azn)}–${fmtNum(sv.base_azn)} AZN <span class="tv-adv">${provChips(["olculub", "model"])}</span> <small class="tv-adv">M&V ssenariləri: ehtiyatlı–gözlənilən; ölçülmüş qənaət deyil</small>` : "—"}</span></div>
      <div class="tv-foot tv-adv"><button class="btn btn-sm btn-tg-card" data-fno="${c.no}" ${tgOn ? "" : 'disabled title="Telegram qoşulmayıb (administrator tokeni təyin etməlidir)"'}>Telegram-a göndər</button>
      <small class="muted">${esc(c.source.ne_etmeli)}</small></div>
    </div>`;
    const btn = box.querySelector(".btn-tg-card");
    if (btn && tgOn) {
      btn.addEventListener("click", async () => {
        try {
          const res = await apiFetch(`/api/workspaces/${encodeURIComponent(state.wsId)}/incidents/${c.no}/action`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "dispatch_telegram" }),
          });
          showToast(`Tapıntı №${c.no} Telegram ilə ${res.telegram_result.sent_count} abunəçiyə göndərildi.`);
        } catch (err) {
          showToast(err.message, true);
        }
      });
    }
  }

  // T13-5: what-if (yalnız baza modelinin proqnozu) və ASHRAE G14 kartı — /whatif
  const REGIME_AZ = { WH: "İş saatları", WO: "İş günü, iş vaxtından kənar", NW: "Qeyri-iş günü", overall: "Bütün saatlar" };
  function renderWhatif() {
    const w = state.whatif;
    const box = $("#whatifBody");
    const g = $("#g14Body");
    if (!box || !g) return;
    if (!w) {
      box.innerHTML = `<span class="muted">Hesablanır…</span>`;
      g.innerHTML = "";
      return;
    }
    const rows = w.rows.map((r) => `<tr><td>${esc(r.label)} ${r.delta_c > 0 ? "+" : "−"}${fmtNum(Math.abs(r.delta_c), 1)} °C <small class="muted">(xarici temperatur)</small>${r.from_team_file ? ` ${provChips(["norma"])}` : ""}</td>
      <td style="font-weight:700;color:${r.delta_kwh < 0 ? "#2E7D4F" : "#B8502F"}">${r.delta_kwh > 0 ? "+" : "−"}${fmtNum(Math.abs(r.delta_kwh))} kVt·s/il</td>
      <td>${r.delta_azn > 0 ? "+" : "−"}${fmtNum(Math.abs(r.delta_azn))} AZN/il</td><td>${r.delta_pct > 0 ? "+" : "−"}${fmtNum(Math.abs(r.delta_pct), 2)}%</td><td>${provChips(r.prov.delta_kwh)}</td></tr>`).join("");
    const sl = Object.entries(w.slider || {});
    const fmtD = (v, digits = 0) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${fmtNum(Math.abs(v), digits)}`;
    const sliderHtml = sl.map(([key, x]) => {
      const i0 = x.values.findIndex((v) => v.delta_c === 0);
      return `<div class="wi-slider" data-key="${esc(key)}">
        <div class="wi-sl-head"><b>${esc(x.label)}</b> <span class="wi-sl-val"></span> <small class="muted">(xarici temperatur)</small></div>
        <input type="range" min="0" max="${x.values.length - 1}" step="1" value="${i0 < 0 ? 0 : i0}" aria-label="${esc(x.label)}">
        <div class="wi-sl-scale"><span>${fmtD(x.min, 1)} °C</span><span>hədlər: komanda faylı ${provChips(x.prov.range)}</span><span>${fmtD(x.max, 1)} °C</span></div>
        <div class="wi-sl-out"></div></div>`;
    }).join("");
    box.innerHTML = `<div class="whatif-badge">MODEL PROQNOZU — ÖLÇÜLMƏYİB</div>
      ${w.thermostat_note ? `<p class="whatif-thermo"><span class="prov prov-ferziyye">fərziyyə</span> ${esc(w.thermostat_note)}</p>` : ""}
      ${sl.length ? `${sliderHtml}<p class="whatif-thermo"><span class="prov prov-ferziyye">fərziyyə</span> ${esc(w.slider_note)}</p>`
        : `<table class="data-table"><thead><tr><th>Dəyişiklik</th><th>İllik istehlak dəyişir</th><th>Dəyəri</th><th>Faiz</th><th>Mənşə</th></tr></thead><tbody>${rows}</tbody></table>`}
      <p class="muted" style="font-size:12px;margin:8px 0 0">${esc(w.note)} Baza: ${fmtNum(w.base_kwh)} kVt·s/il ${provChips(w.prov.base_kwh)}. ${esc(w.schedule_note)}
      ${state.komanda && state.komanda.ferziyye && Object.keys(state.komanda.ferziyye).length ? "" : " Komandanın diapazon faylı gözlənilir (data/kalibrasiya/ferziyye.json)."}</p>`;
    box.querySelectorAll(".wi-slider").forEach((el) => {
      const x = w.slider[el.dataset.key];
      const inp = el.querySelector("input");
      const upd = () => {
        const v = x.values[Number(inp.value)];
        el.querySelector(".wi-sl-val").textContent = `${fmtD(v.delta_c, 1)} °C`;
        el.querySelector(".wi-sl-out").innerHTML = v.delta_c === 0 ? `<span class="muted">Dəyişiklik yoxdur — baza ${fmtNum(w.base_kwh)} kVt·s/il</span>`
          : `İllik istehlak: <b style="color:${v.delta_kwh < 0 ? "#2E7D4F" : "#B8502F"}">${fmtD(v.delta_kwh)} kVt·s/il</b> · ${fmtD(v.delta_azn)} AZN/il · ${fmtD(v.delta_pct, 2)}% ${provChips(x.prov.delta_kwh)}`;
      };
      inp.addEventListener("input", upd);
      upd();
    });
    const lim = w.g14.limits;
    const regs = Object.entries(w.g14.regimes || {});
    g.innerHTML = `<table class="data-table"><thead><tr><th>Rejim</th><th>CV(RMSE) ${tip("cvrmse")}</th><th>NMBE ${tip("nmbe")}</th><th>R²</th><th>Saat</th><th>G14</th></tr></thead><tbody>
      ${regs.map(([k, v]) => `<tr><td>${esc(REGIME_AZ[k] || k)}</td><td>${fmtNum(v.cvrmse_pct, 2)}%</td><td>${fmtNum(v.nmbe_pct, 3)}%</td><td>${fmtNum(v.r2, 3)}</td><td>${fmtNum(v.hours)}</td>
        <td>${v.ashrae_pass ? '<span class="pill pill-green">keçir</span>' : '<span class="pill pill-red">keçmir</span>'}</td></tr>`).join("")}</tbody></table>
      <p class="muted" style="font-size:12px;margin:8px 0 0">ASHRAE Guideline 14, saatlıq: CV(RMSE) ≤ ${fmtNum(lim.cvrmse_pct_max)}%, |NMBE| ≤ ${fmtNum(lim.nmbe_pct_abs_max)}% ${provChips(w.g14.prov)} — dəyərlər baza modelinin öz yoxlamasıdır (təmiz günlərdə).</p>`;
  }

  function renderTwin3d() {
    if (WEBGL_OK && state.twin3dFailed !== state.wsId) {
      renderTwin3dThree();
      return;
    }
    if (!window.Plotly || !state.twin) return;
    const voxels = state.twin.voxels || [];
    const sysFilter = $("#twinSysFilter").value || "all";
    const active = sysFilter === "all" ? voxels : voxels.filter((v) => v.dominant_system === sysFilter);
    const muted = sysFilter === "all" ? [] : voxels.filter((v) => v.dominant_system !== sysFilter);
    const el = $("#chartTwin3d");

    if (WEBGL_OK) {
      const traces = [];
      if (muted.length) {
        traces.push({
          type: "scatter3d",
          mode: "markers",
          name: "Digər zonalar",
          x: muted.map((v) => v.x),
          y: muted.map((v) => v.y),
          z: muted.map((v) => v.z),
          marker: { size: 11, symbol: "square", color: "#CFDACB", opacity: 0.32 },
          hoverinfo: "skip",
        });
      }
      traces.push({
        type: "scatter3d",
        mode: "markers",
        name: "Mərtəbə-Fasad Zonaları",
        x: active.map((v) => v.x),
        y: active.map((v) => v.y),
        z: active.map((v) => v.z),
        text: active.map(
          (v) =>
            `Mərtəbə ${v.floor} — ${v.wing}<br>${v.rooms} otaq · Dominant: ${v.dominant_label}<br>Güc sıxlığı: ${v.sim_power_w_m2} Vt/m² (fərziyyə)<br>İsraf indeksi: ${v.anomaly_index}% (mərtəbə: israf ÷ gözlənilən)`
        ),
        hovertemplate: "%{text}<extra></extra>",
        marker: {
          size: 15,
          symbol: "square",
          color: active.map((v) => v.anomaly_index),
          cmin: 0,
          cmax: Math.max(1, ...voxels.map((v) => v.anomaly_index)),
          colorscale: [
            [0.0, "#2E7D4F"],
            [0.35, "#9CCB6A"],
            [0.65, "#E3B341"],
            [1.0, "#C0512F"],
          ],
          colorbar: { title: "İsraf ÷ gözlənilən, %", thickness: 12 },
          opacity: 0.94,
          line: { color: "#12261A", width: 1 },
        },
      });

      window.Plotly.react(
        el,
        traces,
        {
          font: BASE_FONT,
          margin: { l: 0, r: 0, t: 10, b: 0 },
          scene: {
            xaxis: { title: "Şimal ↔ Cənub", tickvals: [0, 1], ticktext: ["Şimal", "Cənub"] },
            yaxis: { title: "Fasad Qanadı", tickvals: [0, 1], ticktext: ["Əsas", "Şərq/Texniki"] },
            zaxis: { title: "Mərtəbə", dtick: 2 },
            camera: { eye: { x: 1.55, y: 1.45, z: 0.95 } },
          },
          showlegend: false,
          paper_bgcolor: "#FFFFFF",
        },
        PLOT_CFG
      );
    } else {
      // WebGL olmayan mühitlər üçün avtomatik 2D Mərtəbə × Fasad Matrisi ehtiyat rejimi
      const wings = ["Şimal Fasad", "Cənub Fasad", "Şərq Qanad", "Qərb & Server/Texniki"];
      const floors = Array.from(new Set(voxels.map((v) => v.floor))).sort((a, b) => a - b);
      const zMat = floors.map((fl) =>
        wings.map((w) => {
          const rec = voxels.find((v) => v.floor === fl && v.wing === w);
          if (!rec) return 0;
          if (sysFilter !== "all" && rec.dominant_system !== sysFilter) return 5;
          return rec.anomaly_index;
        })
      );
      window.Plotly.react(
        el,
        [
          {
            type: "heatmap",
            x: wings,
            y: floors.map((f) => `Mərtəbə ${f}`),
            z: zMat,
            zmin: 0,
            zmax: Math.max(1, ...voxels.map((v) => v.anomaly_index)),
            colorscale: [[0, "#F4F8F1"], [0.5, "#E8B04A"], [1, "#A63A1F"]],
          },
        ],
        { font: BASE_FONT, margin: { l: 80, r: 20, t: 16, b: 40 } },
        PLOT_CFG
      );
    }
  }

  function renderTwinProfile() {
    if (!window.Plotly || !state.twin) return;
    const key = $("#twinProfileSelect").value || "summer_workday";
    const prof = (state.twin.typical_profiles && state.twin.typical_profiles[key]) || null;
    if (!prof) return;
    const colors = {
      server_ac: "#12261A",
      lighting_it: "#9CCB6A",
      ahu_vav: "#2A6044",
      chiller_vrf: "#5F7A99",
      boiler_pumps: "#E3B341",
      heaters_plugs: "#B8502F",
    };
    const traces = Object.keys(prof.series).map((sysKey) => ({
      x: prof.hours,
      y: prof.series[sysKey].kw,
      name: prof.series[sysKey].label,
      type: "scatter",
      mode: "lines",
      stackgroup: "one",
      line: { width: 1.2, color: colors[sysKey] || "#6F8275" },
    }));

    window.Plotly.react(
      $("#chartTwinProfile"),
      traces,
      {
        font: BASE_FONT,
        margin: { l: 48, r: 12, t: 10, b: 32 },
        legend: { orientation: "h", y: 1.24, x: 0, font: { size: 10.5 } },
        xaxis: { title: "Saat (0–23)", dtick: 4 },
        yaxis: { title: "Simulyasiya gücü, kVt", gridcolor: "#E3EAE0" },
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
      },
      PLOT_CFG
    );
  }

  // ---------------- 4. İNSİDENT & İŞ SİFARİŞLƏRİ ----------------

  // Audit təfərrüatında status kodları və ISO tarixlər Azərbaycanca
  function auditDetailAz(t) {
    return String(t || "")
      .replace(/→ (open|dispatched|fixed|escalated|muted)\b/g, (_m, s) => `→ ${INC_STATUS_AZ[s]}`)
      .replace(/(\d{4})-(\d{2})-(\d{2})/g, "$3.$2.$1");
  }

  function renderIncidentsView() {
    const incData = state.incidents;
    if (!incData) return;

    const tg = incData.telegram || {};
    const pillBox = $("#incTgStatusPill");
    if (tg.configured) {
      pillBox.innerHTML = `<span class="pill pill-green">● Telegram Aktiv (${esc(tg.masked_token)} · ${(tg.subscribers || []).length} abunəçi)</span>`;
    } else {
      pillBox.innerHTML = `<span class="pill pill-amber">○ Telegram qoşulmayıb (administrator tokeni təyin etməlidir)</span>`;
    }
    pillBox.hidden = !tg.configured; // T28c: token yoxdursa nişan gizli (kod qalır)

    const list = incData.incidents || [];
    const tbody = $("#incTable tbody");
    if (!list.length) {
      tbody.innerHTML = `<tr><td colspan="10" style="padding:14px;text-align:center;">Aktiv insident yoxdur.</td></tr>`;
    } else {
      tbody.innerHTML = list
        .map((it) => {
          const endDate = (it.period || "").split("→")[1] ? it.period.split("→")[1].trim() : "";
          return `
          <tr id="inc-row-${it.finding_no}">
            <td><strong>№${it.finding_no}</strong></td>
            <td style="white-space:nowrap;font-size:12.5px;">${esc(it.period)}<br/><span class="pill pill-gray">${esc(it.part)}</span></td>
            <td>${esc(it.title)}</td>
            <td style="font-weight:800;color:#B8502F;white-space:nowrap;">${fmtNum(it.waste_kwh)}</td>
            <td>${esc(it.finding_no < LIVE_NO_BASE ? displayOwner(it.finding_no, it.owner) : it.owner)}</td>
            <td>
              <select class="inc-status-sel inp-sm" data-fno="${it.finding_no}" data-end="${esc(endDate)}" style="font-weight:700;min-width:138px;">
                ${Object.entries(INC_STATUS_AZ).map(([v, t]) => `<option value="${v}" ${it.status === v ? "selected" : ""}>${t}</option>`).join("")}
              </select>
            </td>
            <td>
              <input type="text" inputmode="numeric" class="inc-date-inp inp-sm" data-fno="${it.finding_no}" value="${esc(isoToAz(it.intervention_date))}" placeholder="GG.AA.İİİİ" style="width:108px;" />
            </td>
            <td>
              <input type="text" class="inc-actor-inp inp-sm" id="inc-actor-${it.finding_no}" data-fno="${it.finding_no}" value="${esc(it.actor || "")}" placeholder="Kim gördü?" style="min-width:130px;" />
              <div class="inc-actor-hint" data-fno="${it.finding_no}" ${it.status === "fixed" && !it.actor ? "" : "hidden"}>İcraçı yazılmasa, akt yalnız "normallaşdı" olacaq</div>
            </td>
            <td>
              <input type="text" class="inc-note-inp inp-sm" data-fno="${it.finding_no}" value="${esc(it.notes || "")}" placeholder="Mühəndis qeydi…" style="min-width:150px;" />
            </td>
            <td style="white-space:nowrap;">
              <button class="btn btn-primary btn-save-inc" data-fno="${it.finding_no}" style="padding:5px 9px;font-size:12px;">Yadda Saxla</button>
              <button class="btn btn-tg-inc" data-fno="${it.finding_no}" style="padding:5px 9px;font-size:12px;" ${tg.configured ? "" : 'disabled hidden title="Telegram qoşulmayıb (administrator tokeni təyin etməlidir)"'}>Telegram</button>
            </td>
          </tr>`;
        })
        .join("");

      tbody.querySelectorAll(".inc-status-sel").forEach((sel) => {
        sel.addEventListener("change", () => {
          const fno = sel.dataset.fno;
          const dateInp = tbody.querySelector(`.inc-date-inp[data-fno="${fno}"]`);
          if (sel.value === "fixed" && dateInp && !dateInp.value) {
            dateInp.value = isoToAz(sel.dataset.end);
          }
          syncActorHint(fno);
        });
      });
      tbody.querySelectorAll(".inc-actor-inp").forEach((inp) => inp.addEventListener("input", () => syncActorHint(inp.dataset.fno)));
      function syncActorHint(fno) {
        const st = tbody.querySelector(`.inc-status-sel[data-fno="${fno}"]`).value;
        const actor = tbody.querySelector(`.inc-actor-inp[data-fno="${fno}"]`).value.trim();
        tbody.querySelector(`.inc-actor-hint[data-fno="${fno}"]`).hidden = !(st === "fixed" && !actor);
      }

      tbody.querySelectorAll(".btn-save-inc").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const fno = Number(btn.dataset.fno);
          const status = tbody.querySelector(`.inc-status-sel[data-fno="${fno}"]`).value;
          const ivDate = azToIso(tbody.querySelector(`.inc-date-inp[data-fno="${fno}"]`).value);
          if (ivDate === undefined) {
            showToast("Tarixi GG.AA.İİİİ formatında yazın (məs. gün.ay.il).", true);
            return;
          }
          const notes = tbody.querySelector(`.inc-note-inp[data-fno="${fno}"]`).value;
          const actor = tbody.querySelector(`.inc-actor-inp[data-fno="${fno}"]`).value.trim();
          try {
            await apiFetch(`/api/workspaces/${encodeURIComponent(state.wsId)}/incidents/${fno}/action`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                action: "update",
                status,
                intervention_date: ivDate,
                notes,
                actor,
              }),
            });
            // İnsident cədvəlini, M&V aktlarını və İş Masası KPI-larını yenilə
            const [incNew, mvNew, dashNew] = await Promise.all([
              apiFetch(`/api/workspaces/${encodeURIComponent(state.wsId)}/incidents`),
              fetchMvWithFormParams(),
              apiFetch(`/api/workspaces/${encodeURIComponent(state.wsId)}/dashboard`),
            ]);
            state.incidents = incNew;
            state.mv = mvNew;
            state.dashboard = dashNew;
            renderIncidentsView();
            renderMvView();
            renderWorkbench();
            showToast(`İnsident №${fno} yeniləndi → IPMVP Qənaət Aktı yenidən hesablandı.`);
          } catch (err) {
            showToast(err.message, true);
          }
        });
      });

      tbody.querySelectorAll(".btn-tg-inc").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const fno = Number(btn.dataset.fno);
          try {
            const res = await apiFetch(
              `/api/workspaces/${encodeURIComponent(state.wsId)}/incidents/${fno}/action`,
              {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: "dispatch_telegram" }),
              }
            );
            const incNew = await apiFetch(`/api/workspaces/${encodeURIComponent(state.wsId)}/incidents`);
            state.incidents = incNew;
            renderIncidentsView();
            showToast(`Tapıntı №${fno} Telegram ilə ${res.telegram_result.sent_count} abunəçiyə göndərildi!`);
          } catch (err) {
            showToast(err.message, true);
          }
        });
      });
    }

    const logBody = $("#auditLogTable tbody");
    const logs = incData.audit_log || [];
    logBody.innerHTML = logs.length
      ? logs
          .map(
            (l) => `<tr><td style="white-space:nowrap;">${esc(fmtStamp(l.created_at))}</td><td><span class="pill pill-blue">${esc(AUDIT_EVENT_AZ[l.event_type] || l.event_type)}</span></td><td>${esc(auditDetailAz(l.detail))}</td></tr>`
          )
          .join("")
      : `<tr><td colspan="3" style="color:#6F8275;">Hələ əməliyyat qeydi yoxdur.</td></tr>`;
  }

  // ---------------- 5. IPMVP M&V & WHAT-IF SİMULYATOR ----------------

  async function fetchMvWithFormParams(wsId = state.wsId) {
    const payload = {
      tariff_azn: Number($("#wiTariff").value || 0.125),
      lag_multiplier: Number($("#wiLag").value || 1.0),
      guardrails_active: $("#wiGuards").value === "true",
      include_gas_bonus: $("#wiGas").value === "true",
      portfolio_buildings: Number($("#wiBuildings").value || 100),
      portfolio_waste_pct: Number($("#wiWastePct").value || 5),
      capex_azn: Number($("#wiCapex").value || 4000),
    };
    const res = await apiFetch(`/api/workspaces/${encodeURIComponent(wsId)}/mv`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    res._capex_sent = payload.capex_azn; // T28b: geri ödəmə qeydi üçün (sorğuya göndərilən dəyər)
    return res;
  }

  function actStatusPill(st) {
    if (st === "təsdiqləndi") return `<span class="pill pill-green">✓ Tədbirlə təsdiqləndi</span>`;
    if (st === "normallaşdı") return `<span class="pill pill-sage">Normallaşdı (ölçülüb)</span>`;
    if (st === "qismən") return `<span class="pill pill-amber">◐ Qismən</span>`;
    if (st === "davam edir") return `<span class="pill pill-blue">● Davam edir</span>`;
    if (st === "təsdiqlənmədi") return `<span class="pill pill-red">✕ Təsdiqlənmədi</span>`;
    return `<span class="pill pill-gray">… Gözlənilir</span>`;
  }

  // T8-3: "100 binaya" fərziyyəsi üçün istinadlar — rəqəmlər /api/portfolio-dan (A — real, demo portfel — sintetik)
  function mvRefsText() {
    const objs = (pf.data && pf.data.objects) || [];
    const a = objs.find((o) => o.source === "real" && o.ws_id === "a_binasi_2025");
    const aPct = a ? a.waste_pct : state.wsId === "a_binasi_2025" && state.dashboard ? (state.dashboard.kpis || {}).detected_waste_pct : null;
    const syn = objs.filter((o) => o.source === "sintetik" && o.connected && o.annual_kwh);
    const tot = syn.reduce((s, o) => s + o.annual_kwh, 0);
    const synPct = tot > 0 ? (100 * syn.reduce((s, o) => s + (o.waste_kwh || 0), 0)) / tot : null;
    const parts = [];
    if (aPct !== null && aPct !== undefined) parts.push(`A binası ${fmtNum(aPct, 1)}% (ölçülüb)`);
    if (synPct !== null) parts.push(`demo portfel ${fmtNum(synPct, 1)}% (sintetik)`);
    return parts.length ? `İstinad: ${parts.join(" · ")}` : "";
  }

  function renderMvView() {
    const mv = state.mv;
    if (!mv) return;
    const scens = mv.scenarios || [];
    const port = mv.portfolio || {};

    const cardsHtml = scens
      .map((s) => {
        const cls = s.key === "tavan" ? "waste" : "save";
        const gasNote =
          s.gas_bonus_azn > 0 ? ` (+${fmtNum(s.gas_bonus_azn)} AZN qaz sinerjisi)` : "";
        const pb = s.payback_months ? `Geri ödəmə: ${s.payback_months} ay` : "Geri ödəmə: —";
        // T28b: geri ödəmənin əsası — API-də capex_qeyd varsa o, yoxdursa sorğuya göndərilən investisiya
        const capexNote = mv.capex_qeyd ? String(mv.capex_qeyd) : `fərziyyə: nümunə investisiya ${fmtNum(mv._capex_sent ?? 4000)} AZN`;
        const nice = { konservativ: "Ehtiyatlı ssenari", baza: "Gözlənilən ssenari", tavan: "Yuxarı hədd" }[s.key] || s.label;
        const hint = s.key === "tavan"
          ? "bütün epizodlar hər il təkrarlansa"
          : String(s.label || "").includes("(") ? String(s.label).slice(String(s.label).indexOf("(")) : "";
        return `
        <div class="kpi-tile ${cls}">
          <div class="kpi-label">${esc(nice)}</div>
          <div class="kpi-hint">${esc(hint)}</div>
          <div class="kpi-val ${s.key === "tavan" ? "red" : "green"}">${fmtNum(s.total_azn)} <span style="font-size:14px;">AZN/il</span></div>
          <div class="kpi-sub">${fmtNum(s.kwh)} kVt·s (${fmtNum(s.share_of_annual_pct, 1)}%)${esc(gasNote)}</div>
          <div class="kpi-sub">${pb} · ${fmtNum(s.co2_tonnes, 1)} t CO₂</div>
          <div class="kpi-sub capex-note">${esc(capexNote)}</div>
        </div>`;
      })
      .join("");

    const portCard = `
      <div class="kpi-tile info">
        <div class="kpi-label">${fmtNum(port.buildings)} binaya tətbiq etsək</div>
        <div class="kpi-hint"><span class="pill pill-amber">fərziyyə</span> hər binada ${fmtNum(port.assumed_waste_pct, 1)}% israf</div>
        <div class="kpi-val">${fmtNum(port.saved_azn_yr)} <span style="font-size:14px;">AZN/il</span></div>
        <div class="kpi-sub">${fmtNum(port.saved_mwh_yr, 1)} MVt·s/il · Tutma əmsalı ${port.capture_ratio_pct}%</div>
        <div class="kpi-sub">Karbon azalması: ${fmtNum(port.saved_co2_t_yr, 0)} t CO₂/il</div>
        <div class="kpi-sub mv-port-refs" style="color:#6F8275;">${mvRefsText()}</div>
      </div>`;

    $("#mvScenarioCards").innerHTML = cardsHtml + portCard;
    if (!pf.data) {
      loadPortfolio()
        .then(() => { const el = $(".mv-port-refs"); if (el) el.textContent = mvRefsText(); })
        .catch(() => {});
    }

    const sm = mv.acts_summary || {};
    $("#mvMeasuredSplit").innerHTML = `
      <div class="mini-stat"><span>Tədbirlə təsdiqlənmiş qənaət ${tip("normal")}</span><b>${fmtNum(sm.verified_savings_kwh || 0)} kVt·s</b><small>≈ ${fmtNum(sm.verified_savings_azn || 0)} AZN · ${fmtNum(sm.verified || 0)} akt</small></div>
      <div class="mini-stat"><span>Özü normallaşan (ölçülüb)</span><b>${fmtNum(sm.normalized_kwh || 0)} kVt·s</b><small>≈ ${fmtNum(sm.normalized_azn || 0)} AZN · tədbir qeydi yoxdur</small></div>`;

    const acts = mv.acts || [];
    const tbody = $("#mvActsTable tbody");
    if (!acts.length) {
      tbody.innerHTML = `<tr><td colspan="6">Ölçüləcək tapıntı yoxdur.</td></tr>`;
      $("#actCertText").textContent = "Anomaliya aşkarlanmadığı üçün IPMVP Qənaət Aktı tələb olunmur.";
    } else {
      if (!acts.some((a) => a.no === state.selectedActNo)) {
        state.selectedActNo = acts[0].no;
      }
      tbody.innerHTML = acts
        .map(
          (a) => `
        <tr class="clickable-row ${a.no === state.selectedActNo ? "selected-row" : ""}" data-ano="${a.no}">
          <td><strong>№${a.no}</strong></td>
          <td style="white-space:nowrap;font-size:12.5px;"><b>${esc(codeShort(a.code))}</b><br/><span style="color:#6F8275;">${fmtDay(a.start)} – ${fmtDay(a.end)}</span></td>
          <td>${fmtNum(a.pre_daily_kwh, 0)}</td>
          <td>${a.post_daily_kwh !== null ? fmtNum(a.post_daily_kwh, 1) : "—"}</td>
          <td>${actStatusPill(a.status)}</td>
          <td style="font-weight:800;color:#2E7D4F;white-space:nowrap;">${fmtNum(a.avoided_measured_kwh)}</td>
        </tr>`
        )
        .join("");

      tbody.querySelectorAll("tr[data-ano]").forEach((tr) => {
        tr.addEventListener("click", () => {
          state.selectedActNo = Number(tr.dataset.ano);
          renderMvView();
        });
      });
    }

    if (state.activeView === "mv") {
      renderCusumChart();
      renderActsBars();
    } else {
      const selAct = (mv.acts || []).find((a) => a.no === state.selectedActNo);
      if (selAct) $("#actCertText").textContent = selAct.certificate_text;
    }
  }

  // Hər problem: aşkarlanan israf vs tədbirdən sonra ölçülmüş qənaət
  function renderActsBars() {
    const el = $("#chartActsBars");
    if (!window.Plotly || !el || !state.mv) return;
    const acts = (state.mv.acts || []).slice().reverse();
    const lbl = acts.map((a) => `№${a.no} · ${codeShort(a.code)}`);
    const post = acts.map((a) => (a.post_daily_kwh === null || a.post_daily_kwh === undefined ? null : a.post_daily_kwh));
    // Sətrin sonunda iri mətn: "əvvəl → sonra kVt·s/gün · −N%" (hamısı API-dən) və altında status
    // demo-11: çox sətir (v3: 25) — hündürlük sətir sayı ilə artır, sağdakı mətn bir sətirdə (üst-üstə düşməsin)
    const compact = acts.length > 8;
    const plotH = Math.max(330, 80 + acts.length * (compact ? 30 : 44));
    el.style.height = plotH + "px";
    const endText = acts.map((a, i) => {
      if (a.status === "davam edir") return "<b>tədbir hələ görülməyib</b>";
      if (post[i] === null || !a.pre_daily_kwh) return "<b>ölçmə gözlənilir</b>";
      const after = Math.max(0, post[i]);
      const drop = Math.max(0, Math.min(100, 100 * (1 - after / a.pre_daily_kwh)));
      const st = a.status === "təsdiqləndi" ? "✓ tədbirlə təsdiq" : a.status;
      // T13-0 P4: faiz həmişə faktiki dəyərdir (569 → 26 = −95%); sonrakı artıq statistik küy həddindədirsə
      // (API: noise_band_kwh) "normal həddə" ayrıca nişandır, faizi əvəz etmir
      const inNoise = a.noise_band_kwh > 0 && post[i] <= a.noise_band_kwh;
      const dropTxt = `−${drop.toFixed(0)}%`;
      if (compact) {
        return `<b>${fmtNum(a.pre_daily_kwh, 0)} → ${fmtNum(after, 0)}</b> · <b>${dropTxt}</b>${inNoise ? " ✓" : ""}${a.status === "təsdiqləndi" ? " · tədbirlə təsdiq" : ""}`;
      }
      return `<b>${fmtNum(a.pre_daily_kwh, 0)} → ${fmtNum(after, 0)}</b> kVt·s/gün · <b>${dropTxt}</b><br><span style="font-size:11px;color:#6F8275">${inNoise ? '<span style="color:#2E7D4F;font-weight:700">✓ normal həddə</span> · ' : ""}${esc(st)}</span>`;
    });
    window.Plotly.react(
      el,
      [
        {
          type: "bar",
          orientation: "h",
          name: "Tədbirdən əvvəl",
          y: lbl,
          x: acts.map((a) => a.pre_daily_kwh || 0),
          marker: { color: "#E3B8A6" },
          hovertemplate: "%{y}<br>Əvvəl: %{x:,.0f} kVt·s/gün artıq<extra></extra>",
        },
        {
          type: "bar",
          orientation: "h",
          name: "Tədbirdən sonra",
          y: lbl,
          x: post.map((v) => (v === null ? 0 : Math.max(0, v))),
          customdata: post.map((v) => (v === null ? "—" : v.toFixed(1))),
          marker: { color: "#2E7D4F" },
          hovertemplate: "%{y}<br>Sonra: %{customdata} kVt·s/gün artıq<extra></extra>",
        },
      ],
      {
        font: BASE_FONT,
        separators: ". ",
        barmode: "group",
        height: plotH,
        margin: { l: 10, r: compact ? 200 : 230, t: 6, b: compact ? 90 : 40 },
        annotations: lbl.map((y, i) => ({
          xref: "paper", x: 1.01, xanchor: "left", y, yref: "y", text: endText[i], showarrow: false, align: "left",
          font: { size: compact ? 12 : 14, color: acts[i].status === "davam edir" ? "#6F8275" : "#2E7D4F" },
        })),
        legend: { orientation: "h", y: compact ? -64 / (plotH - 96) : -0.2, x: 0, traceorder: "normal" },
        xaxis: { title: "Gündəlik artıq sərfiyyat, kVt·s/gün", gridcolor: "#EDF2EA", rangemode: "tozero" },
        yaxis: { automargin: true },
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
        bargap: 0.28,
      },
      PLOT_CFG
    );
  }

  function renderCusumChart() {
    if (!window.Plotly || !state.mv) return;
    const acts = state.mv.acts || [];
    const act = acts.find((a) => a.no === state.selectedActNo);
    if (!act) return;

    $("#cusumTitle").textContent = `№${act.no} · ${codeShort(act.code)}: qənaət əyrisi (${fmtDay(act.start)} – ${fmtDay(act.end)})`;
    $("#actCertText").textContent = act.certificate_text;

    const cc = act.cusum_chart;
    const traces = [
      {
        x: cc.dates,
        y: cc.actual_cum_kwh,
        name: "Faktiki yığılan artıq (kVt·s)",
        type: "scatter",
        mode: "lines",
        line: { color: "#12261A", width: 2.5 },
      },
    ];

    if (cc.proj_dates && cc.proj_dates.length) {
      // Faktiki post-dövr hissəsi ilə proyeksiya arasında yaşıl sahə
      const postActualMap = {};
      cc.dates.forEach((dt, idx) => {
        postActualMap[dt] = cc.actual_cum_kwh[idx];
      });
      const postActualAligned = cc.proj_dates.map((dt) => postActualMap[dt] ?? null);

      traces.push({
        x: cc.proj_dates,
        y: postActualAligned,
        name: "Post-müdaxilə bazası",
        type: "scatter",
        mode: "lines",
        line: { width: 0 },
        showlegend: false,
        hoverinfo: "skip",
      });
      traces.push({
        x: cc.proj_dates,
        y: cc.proj_cum_kwh,
        name: "Tədbir görülməsəydi proyeksiya",
        type: "scatter",
        mode: "lines",
        fill: "tonexty",
        fillcolor: "rgba(182, 224, 74, 0.38)",
        line: { color: "#B8502F", width: 2.0, dash: "dash" },
      });
    }

    window.Plotly.react(
      $("#chartCusum"),
      traces,
      {
        font: BASE_FONT,
        margin: { l: 58, r: 16, t: 22, b: 34 },
        legend: { orientation: "h", y: -0.2, x: 0, font: { size: 11 } },
        xaxis: { tickformat: "%d.%m", gridcolor: "#EDF2EA" },
        yaxis: { title: "Yığılan artıq, kVt·s", gridcolor: "#E3EAE0" },
        shapes: [
          {
            type: "line",
            xref: "x",
            yref: "paper",
            x0: cc.anchor_date,
            x1: cc.anchor_date,
            y0: 0,
            y1: 1,
            line: { color: "#2E7D4F", width: 2, dash: "dot" },
          },
        ],
        annotations: [
          {
            x: cc.anchor_date,
            y: 1,
            xref: "x",
            yref: "paper",
            text: cc.anchor_label,
            showarrow: false,
            yanchor: "bottom",
            font: { size: 11, color: "#2E7D4F" },
          },
        ],
        paper_bgcolor: "#FFFFFF",
        plot_bgcolor: "#FFFFFF",
      },
      PLOT_CFG
    );
  }

  // ---------------- 6. EEİS & BES ENERJİ PASPORTU ----------------

  function renderPassportView() {
    if (!state.mv || !state.mv.passport) return;
    const p = state.mv.passport;
    const grades = [
      { g: "A", range: "≤ 45 kVt·s/m²·il", color: "#2E7D4F", width: "44%" },
      { g: "B", range: "46 – 58 kVt·s/m²·il", color: "#6BAA5A", width: "53%" },
      { g: "C", range: "59 – 72 kVt·s/m²·il", color: "#B6C940", width: "62%" },
      { g: "D", range: "73 – 90 kVt·s/m²·il", color: "#E3B341", width: "71%" },
      { g: "E", range: "91 – 110 kVt·s/m²·il", color: "#D9822B", width: "80%" },
      { g: "F", range: "111 – 135 kVt·s/m²·il", color: "#B8502F", width: "90%" },
      { g: "G", range: "> 135 kVt·s/m²·il", color: "#7A2E17", width: "100%" },
    ];

    $("#besLadderBox").innerHTML = grades
      .map((item) => {
        const tags = [];
        if (p.current_grade === item.g) tags.push(`CARİ: ${p.current_eui} kVt·s/m²`);
        if (p.optimized_grade === item.g) tags.push(`HƏDƏF: ${p.optimized_eui} kVt·s/m²`);
        const markerHtml = tags.length ? `<span class="bes-marker">${esc(tags.join(" · "))}</span>` : "";
        return `
        <div style="display:flex;align-items:center;gap:10px;">
          <div class="bes-bar" style="background:${item.color};width:${item.width};">
            <span>Sinif ${item.g}</span>
            <span style="font-size:12px;font-weight:600;opacity:0.92;">${item.range}</span>
          </div>
          ${markerHtml}
        </div>`;
      })
      .join("");

    const eef = p.eef_20pct_analysis;
    // T28c: sahə yükləmə formasının defoltu (18 600 m²) ilə üst-üstə düşürsə — qeyd sarı
    const areaM2 = Number(state.dashboard && state.dashboard.building && state.dashboard.building.area_m2);
    // T28b: A və B binalarında sahə məlumdur — qeyd göstərilmir; digərlərində 18 600 m² (forma defoltu) → sarı
    const areaKnownWs = ["a_binasi_2025", "b_binasi_demo"].includes(state.wsId);
    const areaDefault = !areaKnownWs && Math.round(areaM2) === 18600;
    $("#passportComplianceBox").innerHTML = `
      <div class="chk-item" style="display:block;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>Qanun №359-VIQ — Enerji Resurslarından Səmərəli İstifadə</strong>
          <span class="pill ${p.law_359_mandatory_manager ? "pill-amber" : "pill-blue"}">
            ${p.law_359_mandatory_manager ? "Məcburi Enerji İdarəçisi Obyekti" : "Könüllü / Portfel Obyekti"}
          </span>
        </div>
        <div style="margin-top:4px;color:#3D5245;">
          ${esc(p.law_359_reason)} · İllik ekvivalent: <strong>${fmtNum(p.ton_oil_equiv, 1)} ton n.e.</strong> (250 t n.e. həddi ilə müqayisə).
        </div>
        ${areaKnownWs ? "" : areaDefault
          ? `<div class="area-note area-note-warn">Sahə forma defoltu ilə eynidir (${fmtNum(areaM2)} m²) — datasetdən və ya əl ilə dəqiqləşdirin.</div>`
          : `<div class="area-note">Sahə datasetdən və ya əl ilə daxil edilib.</div>`}
      </div>

      <div class="chk-item" style="display:block;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>NK Qərar №168 — Enerji effektivliyi informasiya sisteminin (EEİS) Əsasnaməsi</strong>
          <span class="pill pill-blue">Məlumat hazırlığı</span>
        </div>
        <div style="margin-top:4px;color:#3D5245;">
          Saatlıq sayğac balansı, ASHRAE G14 normallaşdırılmış baza və IPMVP Seçim C qənaət aktları Excel-ə ixrac olunur — EEİS-ə məlumat təqdim etmək üçün hazırlıq.
        </div>
      </div>

      <div class="chk-item" style="display:block;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>Qanun №998-IIIQ — Fərdi Məlumatların Mühafizəsi &amp; OT Kiber-Təhlükəsizlik</strong>
        </div>
        <div class="design-note">Dizayn prinsipi: analiz bina serverində (on-prem), fərdi məlumat emal olunmur — sertifikat deyil</div>
        <div style="margin-top:4px;color:#3D5245;">
          100% lokal mühərrik (xarici bulud/CDN yoxdur), yalnız aqreqasiya olunmuş bina doluluğu və yalnız-oxunan (read-only) sayğac telemetriyası.
        </div>
      </div>

      <div class="chk-item" style="display:block;background:#F0FAD6;border-color:#DCEFB0;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong style="color:#143A27;">Maliyyələşmə imkanları (şərtlər yoxlanmalıdır)</strong>
          <span class="pill pill-blue">Proqram effekti: ${eef.software_only_reduction_pct}%</span>
        </div>
        <div style="margin-top:5px;color:#143A27;">${esc(eef.recommendation)}</div>
      </div>
    `;
  }

  // ---------------- 8. NAZİRLİK PORTFELİ (T6) ----------------
  // Bütün rəqəmlər /api/portfolio-dan (scripts/portfel_qur.py əvvəlcədən hesablayır); burada yalnız cəmlənir və süzülür.
  const BES_COLORS = { A: "#2E7D4F", B: "#6BAA5A", C: "#B6C940", D: "#E3B341", E: "#D9822B", F: "#B8502F", G: "#7A2E17" };
  const pf = { data: null, geo: null, filter: { city: "all", kind: "all", grade: "all" }, color: "waste", sel: null, loading: null };

  async function loadPortfolio() {
    if (pf.data) return;
    if (!pf.loading) {
      pf.loading = Promise.all([
        apiFetch("/api/portfolio"),
        fetch("/static/vendor/geo/azerbaijan.geojson").then((r) => (r.ok ? r.json() : null)),
      ]).then(([d, g]) => {
        pf.data = d;
        pf.geo = g;
        const w = d.conf_weights || {};
        const real = (d.objects || []).filter((o) => o.source === "real" && o.connected);
        const synth = (d.objects || []).filter((o) => o.source === "sintetik" && o.findings_count);
        const sMin = synth.length ? Math.min(...synth.map((o) => o.confidence)) : null;
        const cvs = (d.objects || []).filter((o) => o.source === "sintetik" && o.connected).map((o) => o.cv_wh_pct).filter((v) => v !== null && v !== undefined);
        const confs = synth.map((o) => o.confidence);
        GLOSSARY.pfconf = GLOSSARY.pfconf.split(" Sintetik")[0].split(" Model xətası")[0] +
          (sMin !== null ? ` Sintetik obyektlərdə yerləşdirilmiş nasazlıqlar aydın görünür, detektorlar onları adətən "yüksək" qiymətləndirir → əminlik ${fmtNum(Math.min(...confs), 2)}–${fmtNum(Math.max(...confs), 2)}.` : "") +
          real.map((o) => ` ${o.id}: ${fmtNum(o.confidence, 2)}${(o.findings || []).some((f) => f.confidence !== "yüksək") ? ` — ${(o.findings || []).filter((f) => f.confidence !== "yüksək").map((f) => `${codeShort(f.code)} "${f.confidence}"`).join(", ")}` : ""}.`).join("") +
          ` Model xətası — CV(RMSE), iş saatları (əminliyə daxil deyil): ${real.filter((o) => o.cv_wh_pct != null).map((o) => `${o.id} ${fmtNum(o.cv_wh_pct, 1)}%`).join(", ")}${cvs.length ? `${real.length ? ", " : ""}sintetiklər ${fmtNum(Math.min(...cvs), 1)}–${fmtNum(Math.max(...cvs), 1)}%` : ""}.`;
        GLOSSARY.prioritet = `Auditor prioriteti = israf (AZN) × əminlik. Əminlik — tapıntıların israfa görə çəkili orta etibarlılığı: ${Object.entries(w).map(([k, v]) => `${k} ${v}`).join(", ")}. Çox israf + yüksək əminlik = auditor ilk ora getməlidir.`;
      });
    }
    await pf.loading;
  }

  function pfFiltered() {
    const f = pf.filter;
    return (pf.data.objects || []).filter(
      (o) => (f.city === "all" || o.city === f.city) && (f.kind === "all" || o.kind === f.kind) && (f.grade === "all" || o.bes_grade === f.grade)
    );
  }

  async function renderPortfolioView() {
    try {
      await loadPortfolio();
    } catch (err) {
      $("#pfBadge").textContent = `Portfel yüklənmədi: ${err.message}`;
      return;
    }
    const d = pf.data;
    $("#pfBadge").textContent = d.badge || "DEMO PORTFEL";
    if (!d.ready) {
      $("#pfKpis").innerHTML = `<div class="kpi-tile info" style="grid-column:1/-1;"><div class="kpi-label">Portfel hazır deyil</div><div class="kpi-sub">${esc(d.hint || "")}</div></div>`;
      return;
    }
    $("#pfPrioTip").innerHTML = tip("prioritet");
    $("#pfConfTip").innerHTML = tip("pfconf");
    renderPfFilters();
    const objs = pfFiltered();
    const conn = objs.filter((o) => o.connected);
    const off = objs.filter((o) => !o.connected);
    const sum = (arr, k) => arr.reduce((a, o) => a + (Number(o[k]) || 0), 0);
    const grades = Object.keys(BES_COLORS);
    const gCount = Object.fromEntries(grades.map((g) => [g, conn.filter((o) => o.bes_grade === g).length]));
    const gMax = Math.max(1, ...Object.values(gCount));
    const top = conn.slice().sort((a, b) => b.priority - a.priority)[0];
    $("#pfKpis").innerHTML = `
      <div class="kpi-tile info"><div class="kpi-label">Neçə obyekt?</div><div class="kpi-val">${fmtNum(objs.length)}</div>
        <div class="kpi-sub">${fmtNum(conn.length)} təhlil olunub · ${fmtNum(off.length)} qoşulmayıb · ${fmtNum(conn.filter((o) => o.source === "real").length)} real dataset</div></div>
      <div class="kpi-tile waste"><div class="kpi-label">Cəmi israf</div><div class="kpi-val red">${fmtNum(sum(conn, "waste_kwh") / 1000, 1)} <span class="kpi-unit">MVt·s</span></div>
        <div class="kpi-sub">≈ ${fmtNum(sum(conn, "waste_azn"))} AZN · ${fmtNum(sum(conn, "findings_count"))} tapıntı</div></div>
      <div class="kpi-tile save"><div class="kpi-label">Qənaət potensialı</div><div class="kpi-val green">${fmtNum(sum(conn, "savings_cons_azn"))}–${fmtNum(sum(conn, "savings_base_azn"))} <span class="kpi-unit">AZN/il</span></div>
        <div class="kpi-sub">Ehtiyatlı – gözlənilən ssenari ${tip("scen")}</div></div>
      <div class="kpi-tile info"><div class="kpi-label">BES sinfi paylanması ${tip("bes")}</div>
        <div class="pf-bes-dist">${grades.map((g) => `<div title="${g}: ${gCount[g]} obyekt"><span>${gCount[g] || ""}</span><i style="height:${(22 * gCount[g]) / gMax}px;background:${BES_COLORS[g]}"></i>${g}</div>`).join("")}</div></div>
      <div class="kpi-tile waste"><div class="kpi-label">Auditor ilk hara?</div><div class="kpi-val" style="font-size:18px;">${top ? esc(top.id) : "—"}</div>
        <div class="kpi-sub">${top ? `${esc(top.city || "ünvansız")} · ≈ ${fmtNum(top.waste_azn)} AZN israf` : "—"}</div></div>`;
    if (!pf.sel || !objs.some((o) => o.id === pf.sel)) pf.sel = top ? top.id : objs[0] && objs[0].id;
    renderPfMap(objs);
    renderPfCard();
    renderPfRank(objs);
    renderPfProblems(conn);
  }

  function renderPfFilters() {
    const all = pf.data.objects || [];
    const uniq = (k) => Array.from(new Set(all.map((o) => o[k]).filter(Boolean))).sort((a, b) => String(a).localeCompare(String(b), "az"));
    const group = (key, label, values) =>
      `<div class="pf-filter-group"><span>${label}</span>${["all", ...values]
        .map((v) => `<button class="chip ${pf.filter[key] === v ? "active" : ""}" data-k="${key}" data-v="${esc(v)}">${v === "all" ? "Hamısı" : esc(v)}</button>`)
        .join("")}</div>`;
    const box = $("#pfFilters");
    box.innerHTML = group("city", "Şəhər", uniq("city")) + group("kind", "Tip", uniq("kind")) + group("grade", "Sinif", uniq("bes_grade"));
    box.querySelectorAll(".chip").forEach((b) =>
      b.addEventListener("click", () => {
        pf.filter[b.dataset.k] = b.dataset.v;
        renderPortfolioView();
      })
    );
  }

  function renderPfMap(objs) {
    const el = $("#pfMap");
    if (!window.Plotly || !el) return;
    const traces = [];
    if (pf.geo) {
      const xs = [], ys = [];
      pf.geo.features.forEach((ft) => {
        const g = ft.geometry;
        const polys = g.type === "MultiPolygon" ? g.coordinates : [g.coordinates];
        polys.forEach((p) => {
          p[0].forEach(([x, y]) => { xs.push(x); ys.push(y); });
          xs.push(null); ys.push(null);
        });
      });
      traces.push({ type: "scatter", mode: "lines", x: xs, y: ys, fill: "toself", fillcolor: "#E6EDE3", line: { color: "#8FA596", width: 1 }, hoverinfo: "skip", showlegend: false });
    }
    const placed = objs.filter((o) => o.lon != null && o.lat != null);
    const conn = placed.filter((o) => o.connected);
    const maxA = Math.max(1, ...conn.map((o) => o.annual_kwh || 0));
    const size = (o) => 9 + 24 * Math.sqrt((o.annual_kwh || 0) / maxA);
    const maxPct = Math.max(0.1, ...conn.map((o) => o.waste_pct || 0)); // sintetik və real eyni şkalada
    const hover = (o) =>
      `<b>${esc(o.name)}</b><br>${esc(o.city || "")} · ${esc(o.kind)}<br>İsraf: ${fmtNum(o.waste_kwh)} kVt·s (${fmtNum(o.waste_pct, 2)}%) · ≈ ${fmtNum(o.waste_azn)} AZN<br>BES sinfi: ${esc(o.bes_grade)} · tapıntı: ${o.findings_count}${o.location_note ? `<br><i>${esc(o.location_note)}</i>` : ""}`;
    const colorOf = (arr) =>
      pf.color === "bes"
        ? { color: arr.map((o) => BES_COLORS[o.bes_grade] || "#999") }
        : { color: arr.map((o) => o.waste_pct || 0), colorscale: [[0, "#2E7D4F"], [0.5, "#E3B341"], [1, "#B8502F"]], cmin: 0, cmax: maxPct, showscale: true,
            colorbar: { title: { text: "İsraf %", side: "right" }, thickness: 10, len: 0.6, x: 1.0 } };
    [["sintetik", "circle"], ["real", "star"]].forEach(([src, sym]) => {
      const arr = conn.filter((o) => o.source === src);
      if (!arr.length) return;
      traces.push({
        type: "scatter", mode: "markers", x: arr.map((o) => o.lon), y: arr.map((o) => o.lat),
        customdata: arr.map((o) => o.id), hovertext: arr.map(hover), hoverinfo: "text", showlegend: false,
        marker: Object.assign({ size: arr.map((o) => (src === "real" ? size(o) + 6 : size(o))), symbol: sym, line: { color: "#12261A", width: arr.map((o) => (o.id === pf.sel ? 2.5 : 0.6)) }, opacity: 0.9 },
          colorOf(arr), src === "real" ? { showscale: false } : {}),
      });
    });
    const offs = placed.filter((o) => !o.connected);
    if (offs.length) {
      traces.push({ type: "scatter", mode: "markers", x: offs.map((o) => o.lon), y: offs.map((o) => o.lat), customdata: offs.map((o) => o.id),
        hovertext: offs.map((o) => `<b>${esc(o.name)}</b><br>${esc(o.note || "")}`), hoverinfo: "text", showlegend: false,
        marker: { size: 12, symbol: "square", color: "#B9C2BB", line: { color: "#6F8275", width: 1 } } });
    }
    const latMid = 40.2;
    window.Plotly.react(el, traces, {
      font: BASE_FONT, margin: { l: 4, r: 4, t: 4, b: 4 }, paper_bgcolor: "#FFFFFF", plot_bgcolor: "#F5F8F3", hovermode: "closest",
      xaxis: { visible: false, range: [44.6, 50.7], fixedrange: false },
      yaxis: { visible: false, range: [38.3, 42.0], scaleanchor: "x", scaleratio: 1 / Math.cos((latMid * Math.PI) / 180) },
      annotations: [{ xref: "paper", yref: "paper", x: 0.01, y: 0.02, xanchor: "left", yanchor: "bottom", showarrow: false,
        text: esc(pf.data.badge || ""), font: { size: 10.5, color: "#6F8275" } },
        // T7-6: real obyektin etiketi markerlərin üstündə oxunsun — ağ fon, kənar xətt, oxla kənara çəkilib
        ...conn.filter((o) => o.source === "real").map((o) => ({ x: o.lon, y: o.lat, xref: "x", yref: "y", text: `<b>${esc(o.id)}</b> (real)`,
          showarrow: true, arrowhead: 0, arrowwidth: 1, arrowcolor: "#12261A", ax: -70, ay: -46, bgcolor: "rgba(255,255,255,0.95)",
          bordercolor: "#12261A", borderwidth: 1, borderpad: 4, font: { size: 11.5, color: "#12261A" } }))],
    }, PLOT_CFG);
    if (!el.dataset.pfBound) {
      el.dataset.pfBound = "1";
      el.on("plotly_click", (ev) => {
        const id = ev && ev.points && ev.points[0] && ev.points[0].customdata;
        if (id) { pf.sel = id; renderPfMap(pfFiltered()); renderPfCard(); }
      });
    }
  }

  function renderPfCard() {
    const box = $("#pfCard");
    const o = (pf.data.objects || []).find((x) => x.id === pf.sel);
    if (!o) { box.innerHTML = `<p class="panel-subtitle">Obyekt seçin.</p>`; return; }
    const head = `<span class="pill ${o.source === "real" ? "pill-dark" : "pill-gray"}">${o.source === "real" ? "Real dataset" : "Sintetik obyekt"}</span>
      <h3>${esc(o.name)}</h3><div class="pf-meta">${esc(o.city || "Ünvan datada yoxdur")} · ${esc(o.kind)} · ${fmtNum(o.area_m2)} m²</div>`;
    if (!o.connected) {
      box.innerHTML = head + `<div class="pf-note"><b>${esc(o.note || "")}</b><br>Sənaye obyektində baza modeli istehsal həcmini tələb edir — nəticə göstərilmir, uydurulmur.</div>`;
      return;
    }
    const finds = (o.findings || []).slice().sort((a, b) => b.waste_kwh - a.waste_kwh);
    box.innerHTML = head + `
      <div class="mini-stats mini-stats-2">
        <div class="mini-stat"><span>İsraf</span><b>${fmtNum(o.waste_kwh)} kVt·s</b><small>${fmtNum(o.waste_pct, 2)}% · ≈ ${fmtNum(o.waste_azn)} AZN</small></div>
        <div class="mini-stat"><span>Prioritet ${tip("prioritet")}</span><b>${fmtNum(o.priority)}</b><small>əminlik ${fmtNum(o.confidence, 2)}${o.cv_wh_pct != null ? ` · xəta ${fmtNum(o.cv_wh_pct, 1)}%` : ""} ${tip("pfconf")}</small></div>
        <div class="mini-stat"><span>BES sinfi</span><b><span class="pf-grade" style="background:${BES_COLORS[o.bes_grade] || "#999"}">${esc(o.bes_grade)}</span></b><small>${fmtNum(o.eui_kwh_m2, 1)} kVt·s/m²</small></div>
        <div class="mini-stat"><span>Qənaət potensialı</span><b>${fmtNum(o.savings_cons_azn)}–${fmtNum(o.savings_base_azn)}</b><small>AZN/il</small></div>
      </div>
      ${finds.length ? finds.slice(0, 4).map((f) => `<div class="pf-find"><span>${esc(codeLabel(f.code))}<br><small style="color:#6F8275">${fmtDay(f.start)} – ${fmtDay(f.end)} · ${esc(f.part)}${(f.related || []).length ? ` · əlaqəli: ${f.related.map((c) => esc(codeShort(c))).join(", ")}` : ""}</small></span><b>${fmtNum(f.waste_kwh)} kVt·s</b></div>`).join("") +
          (finds.length > 4 ? `<div class="pf-more">+ ${finds.length - 4} tapıntı daha (${fmtNum(finds.slice(4).reduce((s, f) => s + f.waste_kwh, 0))} kVt·s) — İş Masasında</div>` : "")
        : `<div class="pf-find"><span>✓ Problem tapılmadı</span></div>`}
      ${o.source === "sintetik" && o.injected ? `<div class="pf-note">${o.injected.length ? `Sınaq üçün yerləşdirilmiş nasazlıq: ${o.injected.map((i) => esc(i.desc)).join("; ")}.` : "Təmiz obyekt — heç bir nasazlıq yerləşdirilməyib."} Mühərrik bunu bilmir, datadan özü tapır.</div>` : ""}
      ${o.location_note ? `<div class="pf-note">${esc(o.location_note)}</div>` : ""}
      <button class="btn btn-primary pf-open-btn" style="margin-top:12px;width:100%;">İş Masasında aç →</button>`;
    box.querySelector(".pf-open-btn").addEventListener("click", () => openPortfolioObject(o.id));
  }

  function renderPfRank(objs) {
    const tbody = $("#pfRankTable tbody");
    const conn = objs.filter((o) => o.connected).sort((a, b) => b.priority - a.priority);
    const off = objs.filter((o) => !o.connected);
    tbody.innerHTML =
      conn.map((o, i) => `
      <tr class="clickable-row ${o.id === pf.sel ? "selected-row" : ""}" data-oid="${esc(o.id)}">
        <td><span class="no-badge">${i + 1}</span></td>
        <td><div class="prob-title">${esc(o.id)}${o.source === "real" ? ` <span class="pill pill-dark">real</span>` : ""}</div><div class="prob-sub">${esc(o.kind)}${o.findings_count ? ` · ${o.findings_count} tapıntı` : " · problem yoxdur"}</div></td>
        <td>${esc(o.city || "—")}</td>
        <td>${fmtNum(o.area_m2)}</td>
        <td style="white-space:nowrap;"><b>${fmtNum(o.waste_kwh)}</b> <span class="prob-sub">${fmtNum(o.waste_pct, 2)}%</span></td>
        <td style="font-weight:700;white-space:nowrap;">${fmtNum(o.waste_azn)}</td>
        <td>${fmtNum(o.confidence, 2)}</td>
        <td style="font-weight:800;color:#B8502F;">${fmtNum(o.priority)}</td>
        <td><span class="pf-grade" style="background:${BES_COLORS[o.bes_grade] || "#999"}">${esc(o.bes_grade)}</span></td>
        <td><button class="btn btn-sm">Aç →</button></td>
      </tr>`).join("") +
      off.map((o) => `
      <tr class="pf-off"><td>—</td><td><div class="prob-title">${esc(o.id)}</div><div class="prob-sub">${esc(o.kind)}</div></td><td>${esc(o.city || "—")}</td><td>${fmtNum(o.area_m2)}</td>
        <td colspan="6"><span class="pill pill-gray">${esc(o.note || "")}</span></td></tr>`).join("");
    tbody.querySelectorAll("tr[data-oid]").forEach((tr) => tr.addEventListener("click", () => openPortfolioObject(tr.dataset.oid)));
  }

  function renderPfProblems(conn) {
    const by = {};
    conn.forEach((o) => (o.findings || []).forEach((f) => {
      const r = (by[f.code] = by[f.code] || { code: f.code, objs: new Set(), azn: 0 });
      r.objs.add(o.id);
      r.azn += f.waste_azn || 0;
    }));
    const rows = Object.values(by).sort((a, b) => b.objs.size - a.objs.size || b.azn - a.azn);
    const maxN = Math.max(1, ...rows.map((r) => r.objs.size));
    $("#pfProblems").innerHTML = rows.length
      ? rows.map((r) => `<div class="pf-prob"><div><b>${esc(codeLabel(r.code))}</b><div class="share-bar"><span style="width:${((100 * r.objs.size) / maxN).toFixed(1)}%"></span></div></div>
          <div><b>${fmtNum(r.objs.size)}</b> obyekt</div><div>≈ <b>${fmtNum(r.azn)}</b> AZN</div></div>`).join("")
      : `<p class="panel-subtitle">Seçilmiş obyektlərdə problem tapılmayıb.</p>`;
  }

  async function openPortfolioObject(id) {
    try {
      showToast("Obyekt İş Masasında açılır…");
      const res = await apiFetch(`/api/portfolio/${encodeURIComponent(id)}/open`, { method: "POST" });
      await initWorkspaces(res.ws_id);
      switchView("workbench");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  // ---------------- 7. CANLI SINAQ & RƏSMİ HAKATON CƏDVƏLİ ----------------

  // T12: kor test kartı — bütün rəqəmlər /api/kor-test-dən (data/kor_test.json); fayl yoxdursa kart gizli qalır
  async function renderKorTestCard() {
    const card = $("#korTestCard");
    if (!card) return;
    let k;
    try {
      const r = await fetch("/api/kor-test");
      if (!r.ok) { card.hidden = true; return; }
      k = await r.json();
    } catch (_e) { card.hidden = true; return; }
    const pct = (v) => (v === null || v === undefined ? "—" : `${fmtNum(v, 1)}%`);
    const w = k.weak_recall_pct || {};
    const lv = Object.keys(w).sort((a, b) => Number(a) - Number(b));
    $("#korTestSub").textContent = `${fmtNum(k.scenarios)} təsadüfi ssenari, mühərrik cavabı bilmir · ${fmtNum(k.anomalies)} yerləşdirilmiş nasazlıq · rəsmi qiymətləndirmə qaydaları`;
    $("#korTestTiles").innerHTML = `
      <div class="kpi-tile save"><div class="kpi-label">Tapılıb ${tip("kt_found")}</div><div class="kpi-val green">${pct(k.recall_pct)}</div><div class="kpi-sub">${fmtNum(k.anomalies)} nasazlıqdan</div></div>
      <div class="kpi-tile save"><div class="kpi-label">kVt·s ±30% ${tip("kt_kwh")}</div><div class="kpi-val green">${pct(k.kwh30_pct)}</div><div class="kpi-sub">həcm düz ölçülüb</div></div>
      <div class="kpi-tile waste"><div class="kpi-label">Yanlış sətir ${tip("kt_fp")}</div><div class="kpi-val">${fmtNum(k.fp_per_scenario, 2)}</div><div class="kpi-sub">ssenari başına · anomaliyasız ${fmtNum(k.zero_scenarios)} ssenaridə ${fmtNum(k.fp_zero, 2)}</div></div>
      <div class="kpi-tile info"><div class="kpi-label">Səbəb düz ${tip("kt_class")}</div><div class="kpi-val">${pct(k.class_pct)}</div><div class="kpi-sub">${fmtNum(k.class_n)} tapılmış nasazlıqda</div></div>
      <div class="kpi-tile info"><div class="kpi-label">Zəif nasazlıq ${tip("kt_weak")}</div><div class="kpi-val kt-weak">${lv.map((x) => pct(w[x])).join(" · ")}</div><div class="kpi-sub">${lv.map((x) => `${fmtNum(Number(x), 1)}×`).join(" / ")} küy gücündə</div></div>`;
    card.hidden = false;
  }

  function renderOfficialPreview() {
    if (!state.forensics) return;
    const rows = state.forensics.official_table || [];
    const tbody = $("#officialPreviewTable tbody");
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:16px;color:#2E7D4F;font-weight:700;">${esc(state.forensics.verdict)}</td></tr>`;
      return;
    }
    tbody.innerHTML = rows
      .map(
        (r) => `
      <tr>
        <td><strong>${esc(r["№"])}</strong></td>
        <td style="white-space:nowrap;">${esc(r["Başlanğıc tarixi"])}</td>
        <td style="white-space:nowrap;">${esc(r["Son tarix"])}</td>
        <td><span class="pill pill-gray">${esc(r["Günün hissəsi"])}</span></td>
        <td style="font-weight:800;color:#B8502F;">${fmtNum(r["Artıq istehlak, kVt·saat"])}</td>
        <td>${esc(r["Ehtimal olunan səbəb"])}</td>
        <td style="font-size:12.5px;color:#3D5245;">${esc(r["Sübut (qısa)"])}</td>
      </tr>`
      )
      .join("");
  }

  async function runStressTest() {
    const btn = $("#btnRunStressTest");
    const box = $("#stressTestResultBox");
    const faultType = $("#stFaultSelect").value;
    btn.disabled = true;
    btn.textContent = "⏳ Sintetik model öyrədilir və yoxlanılır…";
    box.innerHTML = `<div style="padding:12px;background:#F5F8F3;border:1px solid #CFDACB;border-radius:8px;">8 760 saatlıq təmiz baza üzərinə nasazlıq yerləşdirilir və kor rejimin cavabı hesablanır…</div>`;

    try {
      const r = await apiFetch(`/api/workspaces/${encodeURIComponent(state.wsId)}/stresstest`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fault_type: faultType, seed: 42 }),
      });
      const rb = r.rubric;
      const badge = (ok, label) =>
        `<span class="pill ${ok ? "pill-green" : "pill-red"}">${ok ? "✓" : "✕"} ${esc(label)}</span>`;

      box.innerHTML = `
        <div style="background:${rb.all_pass ? "#E5F3E3" : "#FDF1DD"};border:1px solid ${rb.all_pass ? "#BFE0BE" : "#F1D9A6"};border-radius:9px;padding:14px 16px;">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
            <strong style="font-size:15px;">${esc(r.description)}</strong>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              ${badge(rb.overlap_pass, "Tarix kəsişməsi")}
              ${badge(rb.duration_le_2x_pass, "Müddət ≤ 2×")}
              ${badge(rb.day_part_pass, "Günün hissəsi")}
              ${badge(rb.kwh_within_30pct_pass, "Həcm ±30% bonus")}
            </div>
          </div>
          <div style="font-size:13.5px;color:#12261A;">
            <strong>Yerləşdirilən həqiqət:</strong> ${esc(r.injected_period)} (${esc(r.injected_part)}) — <strong>${fmtNum(r.injected_kwh)} kVt·s</strong><br/>
            <strong>Voltİz kor aşkarlaması:</strong> ${esc(r.detected_period)} (${esc(r.detected_part)}, kod: <code>${esc(r.detected_code)}</code>) — <strong>${fmtNum(r.detected_kwh)} kVt·s</strong> (Xəta: ${r.error_pct}% · Əlavə yalançı sətir: ${r.false_extra_rows})
          </div>
        </div>
      `;
    } catch (err) {
      box.innerHTML = `<div style="color:#B8502F;font-weight:700;">Sınaq xətası: ${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false;
      btn.textContent = "▶ Canlı İnyeksiya Sınağını Başlat";
    }
  }

  // ---------------- T28: SADƏ / ƏTRAFLI REJİM ----------------
  // Sadə (defolt): izah mətnləri ⓘ balonunda, texniki sətirlər gizli, menyuda 5 bölmə.
  // Heç nə silinmir — yalnız CSS ilə gizlənir (body.mode-sade / body.mode-etrafli).
  const UI_MODE_KEY = "voltiz_ui_mode";
  const SADE_HIDDEN_VIEWS = ["incidents", "passport", "stresstest"];
  function readUiMode() {
    try {
      return localStorage.getItem(UI_MODE_KEY) === "etrafli" ? "etrafli" : "sade";
    } catch (_e) {
      return "sade";
    }
  }
  function applyUiMode(mode, persist) {
    const m = mode === "etrafli" ? "etrafli" : "sade";
    document.body.classList.toggle("mode-sade", m === "sade");
    document.body.classList.toggle("mode-etrafli", m === "etrafli");
    document.querySelectorAll("#uiModeGroup .seg-btn").forEach((b) => {
      const on = b.dataset.uimode === m;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    });
    if (persist) {
      try {
        localStorage.setItem(UI_MODE_KEY, m);
      } catch (_e) {}
    }
    hideHowto();
    // Sadədə menyuda olmayan bölmə açıqdırsa — İş Masasına qayıt (bölmə özü silinmir: ?bolme= ilə açılır)
    if (persist && m === "sade" && SADE_HIDDEN_VIEWS.includes(state.activeView)) switchView("workbench");
    // Görünən qrafiklər yeni ölçüyə uyğunlaşsın (izah mətnləri gizlənəndə hündürlük dəyişir)
    if (persist && window.Plotly) {
      requestAnimationFrame(() =>
        document.querySelectorAll(".view-section.active .js-plotly-plot").forEach((gd) => {
          try { window.Plotly.Plots.resize(gd); } catch (_e) {}
        })
      );
    }
  }

  // "Necə oxumalı?" — panel alt-başlığı (izah) başlığın yanındakı ⓘ balonunda
  function titleText(titleEl) {
    if (!titleEl) return "";
    const c = titleEl.cloneNode(true);
    c.querySelectorAll(".howto-btn, .live-badge, .tip, span[id]").forEach((x) => x.remove());
    return c.textContent.replace(/\s+/g, " ").trim();
  }
  let howtoOwner = null;
  function hideHowto() {
    const pop = $("#howtoPop");
    if (pop) pop.hidden = true;
    if (howtoOwner) howtoOwner.setAttribute("aria-expanded", "false");
    howtoOwner = null;
  }
  function showHowto(btn) {
    const pop = $("#howtoPop");
    const sub = btn._sub;
    if (!pop || !sub) return;
    if (howtoOwner === btn) {
      hideHowto();
      return;
    }
    $("#howtoPopBody").innerHTML = sub.innerHTML; // öz HTML-imizdən (statik izah)
    pop.hidden = false;
    const r = btn.getBoundingClientRect();
    const W = document.documentElement.clientWidth;
    const pw = Math.min(380, W - 24);
    pop.style.width = `${pw}px`;
    pop.style.left = `${Math.max(12, Math.min(r.left - 12, W - pw - 12))}px`;
    pop.style.top = `${r.bottom + 8}px`;
    howtoOwner = btn;
    btn.setAttribute("aria-expanded", "true");
  }
  function setupHowto() {
    const subs = Array.from(document.querySelectorAll(".panel-header .panel-subtitle:not([id]), #wbLiveSub"));
    subs.forEach((sub) => {
      const title = sub.parentElement && sub.parentElement.querySelector(".panel-title");
      if (!title || title.querySelector(".howto-btn")) return;
      sub.classList.add("sub-explain");
      const b = document.createElement("button");
      b.type = "button";
      b.className = "howto-btn";
      b.textContent = "i";
      b.title = "Necə oxumalı?";
      b.setAttribute("aria-label", "Necə oxumalı?");
      b.setAttribute("aria-expanded", "false");
      b._sub = sub;
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        showHowto(b);
      });
      title.appendChild(b);
    });
    document.addEventListener("click", (e) => {
      if (howtoOwner && !e.target.closest("#howtoPop")) hideHowto();
    });
    window.addEventListener("scroll", hideHowto, { passive: true });
    window.addEventListener("resize", hideHowto);
  }

  // ---------------- T28: TAM EKRAN QRAFİK (proqram daxilində overlay) ----------------
  // Eyni trace/layout overlay-də yenidən çəkilir (Plotly.newPlot + resize); bağlananda Plotly.purge.
  const fsState = { src: null, alt: false, opener: null, title: "" };
  const FS_SKIP = new Set(["chartTwin3d"]); // 3D panelin öz tam görünüşü var (three.js)
  function fsClone(o) {
    try {
      return JSON.parse(JSON.stringify(o));
    } catch (_e) {
      return o;
    }
  }
  function fsDraw() {
    const el = $("#fsChart");
    const gd = fsState.src;
    if (!el || !gd || !window.Plotly) return;
    let data;
    let layout = fsClone(gd.layout || {});
    if (fsState.alt) {
      const fig = residualHourlyFigure(layout);
      data = fig.data;
      layout = fig.layout;
    } else {
      data = fsClone(gd.data || []);
    }
    delete layout.width;
    delete layout.height;
    layout.autosize = true;
    window.Plotly.purge(el);
    window.Plotly.newPlot(el, data, layout, PLOT_CFG).then(() => {
      try { window.Plotly.Plots.resize(el); } catch (_e) {}
    });
    if (gd.id === "chartMainTs") {
      const TS_FS_TITLE = {
        weekly: "Həftəlik sərfiyyat: faktiki və gözlənilən, kVt·s/həftə",
        daily: "Gündəlik sərfiyyat: faktiki və gözlənilən, kVt·s/gün",
        hourly: "Saatlıq güc: faktiki və gözlənilən, kVt",
        residual: "Gündəlik artıq və qıtlıq, kVt·s/gün",
      };
      $("#fsTitle").textContent = fsState.alt ? "Saatlıq fərq: faktiki − gözlənilən, kVt" : TS_FS_TITLE[state.tsMode] || fsState.title;
    }
    const alt = $("#fsAltBtn");
    if (alt && !alt.hidden) alt.textContent = fsState.alt ? "Gündəlik fərq" : "Saatlıq fərq (zoom)";
  }
  function fsOpen(chartId, opener, title) {
    const gd = document.getElementById(chartId);
    if (!window.Plotly || !gd || !gd.data || !gd.data.length) {
      showToast("Qrafik hələ çəkilməyib — bir az gözləyin.", true);
      return;
    }
    hideHowto();
    fsState.src = gd;
    fsState.alt = false;
    fsState.opener = opener || null;
    fsState.title = title || "";
    $("#fsTitle").textContent = fsState.title;
    $("#fsAltBtn").hidden = !(chartId === "chartMainTs" && state.tsMode === "residual" && state.dashboard);
    $("#fsOverlay").classList.add("open");
    document.documentElement.classList.add("fs-lock");
    document.body.classList.add("fs-lock");
    fsDraw();
    $("#fsClose").focus();
  }
  function fsClose() {
    const ov = $("#fsOverlay");
    if (!ov || !ov.classList.contains("open")) return;
    ov.classList.remove("open");
    document.documentElement.classList.remove("fs-lock");
    document.body.classList.remove("fs-lock");
    if (window.Plotly) window.Plotly.purge($("#fsChart"));
    fsState.src = null;
    if (fsState.opener) {
      try { fsState.opener.focus(); } catch (_e) {}
    }
    fsState.opener = null;
  }
  // Idempotent: başlığı yenidən yazılan qrafiklər üçün (məs. Forensika "Gün ərzində yük") təkrar çağırılır
  function addFsButtons() {
    const charts = Array.from(document.querySelectorAll('div[id^="chart"], #pfMap')).filter((el) => !FS_SKIP.has(el.id) && el.id !== "chartFsDummy");
    charts.forEach((el) => {
      const cap = el.previousElementSibling && el.previousElementSibling.classList.contains("chart-cap") ? el.previousElementSibling : null;
      let host = cap;
      let getTitle = () => (cap ? (cap.querySelector("b") || cap).textContent.trim() : "");
      if (!cap) {
        const panel = el.closest(".panel");
        const head = panel && panel.querySelector(".panel-header");
        if (!head) return;
        host = head;
        getTitle = () => titleText(head.querySelector(".panel-title"));
      }
      if (host.querySelector(`.fs-btn[data-fs="${el.id}"]`)) return;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "fs-btn";
      b.dataset.fs = el.id;
      b.textContent = "⤢";
      b.title = "Tam ekran";
      b.setAttribute("aria-label", "Qrafiki tam ekranda aç");
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        fsOpen(el.id, b, getTitle());
      });
      host.appendChild(b);
    });
  }
  function setupFullscreen() {
    addFsButtons();
    $("#fsClose").addEventListener("click", fsClose);
    $("#fsOverlay").addEventListener("click", (e) => {
      if (e.target.id === "fsOverlay") fsClose();
    });
    $("#fsAltBtn").addEventListener("click", () => {
      fsState.alt = !fsState.alt;
      fsDraw();
    });
    document.addEventListener(
      "keydown",
      (e) => {
        if (e.key !== "Escape") return;
        if ($("#fsOverlay").classList.contains("open")) {
          e.stopPropagation();
          fsClose();
        } else if (howtoOwner) {
          hideHowto();
        }
      },
      true
    );
  }

  applyUiMode(readUiMode(), false);

  // ---------------- HADİSƏ DİNLƏYİCİLƏRİ (EVENT BINDINGS) ----------------

  document.addEventListener("DOMContentLoaded", () => {
    // T7-4: ⓘ balonu ekran kənarına yaxındırsa içəri çevrilir (balonun eni 260px, mərkəzə görə 130px)
    const placeTip = (e) => {
      const t = e.target.closest && e.target.closest(".tip");
      if (!t) return;
      const r = t.getBoundingClientRect();
      const W = document.documentElement.clientWidth;
      t.classList.toggle("tip-r", r.left + r.width / 2 + 138 > W);
      t.classList.toggle("tip-l", r.left + r.width / 2 - 138 < 0);
    };
    document.addEventListener("mouseover", placeTip);
    document.addEventListener("focusin", placeTip);
    // T28: Sadə / Ətraflı keçidi, "Necə oxumalı?" balonları, tam ekran düymələri
    document.querySelectorAll("#uiModeGroup .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => applyUiMode(btn.dataset.uimode, true));
    });
    applyUiMode(readUiMode(), false);
    setupHowto();
    setupFullscreen();
    // Sol menyu naviqasiyası
    document.querySelectorAll("#mainNav .nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        btn.classList.add("tip-hide"); // klikdən sonra rels ipucu məzmunu örtməsin
        switchView(btn.dataset.view);
      });
      btn.addEventListener("mouseleave", () => btn.classList.remove("tip-hide"));
    });

    // Obyekt seçimi
    $("#wsSelect").addEventListener("change", (e) => {
      if (e.target.value) loadWorkspace(e.target.value);
    });

    // Portfel: xəritənin rəng rejimi
    document.querySelectorAll("#pfColorMode .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#pfColorMode .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        pf.color = btn.dataset.mode;
        if (pf.data) renderPfMap(pfFiltered());
      });
    });

    // Zaman sırası rejim düymələri
    document.querySelectorAll("#tsModeGroup .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#tsModeGroup .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.tsMode = btn.dataset.mode;
        renderMainTs();
      });
    });

    // Forensika ACF / CUSUM keçidi
    document.querySelectorAll("#auxDiagToggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#auxDiagToggle .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.auxMode = btn.dataset.aux;
        renderForensicsAuxCharts();
      });
    });

    // Forensikadan 3D binaya keçid: tapıntının sistemi vurğulanır
    $("#btnJumpTwin3d").addEventListener("click", focusFindingIn3d);
    $("#twin3dFocusClear").addEventListener("click", () => {
      state.twinFocusSystems = null;
      state.twinFocusFinding = null;
      $("#twinSysFilter").value = "all";
      renderTwin3d();
    });

    // Forensikadan İnsidentə keçid
    $("#btnJumpIncident").addEventListener("click", () => {
      switchView("incidents");
      const row = document.getElementById(`inc-row-${state.selectedFindingNo}`);
      if (row) row.scrollIntoView({ behavior: "smooth", block: "center" });
    });

    // T13-2: canlı təkrar
    $("#replayPlay").addEventListener("click", toggleReplay);
    $("#replayExit").addEventListener("click", exitReplay);
    $("#replaySlider").addEventListener("input", (e) => {
      stopReplay();
      seekReplay(Number(e.target.value)).catch((err) => showToast(err.message, true));
    });
    const onReplayRange = () => {
      stopReplay();
      replaySyncEnd(true);
      const st = $("#replayStart").value;
      if (!st) return;
      loadReplay(st)
        .then(() => {
          if (state.replay.on) renderReplayFrame();
        })
        .catch((err) => showToast(err.message, true));
    };
    if ($("#replayEnd")) $("#replayEnd").addEventListener("change", onReplayRange);
    $("#replayStart").addEventListener("change", () => {
      stopReplay();
      replaySyncEnd(true);
      const st = $("#replayStart").value;
      if (!st) return;
      loadReplay(st)
        .then(() => {
          if (state.replay.on) renderReplayFrame();
        })
        .catch((err) => showToast(err.message, true));
    });

    // 3D Əkiz filtrləri
    $("#twinSysFilter").addEventListener("change", renderTwin3d);
    $("#twinProfileSelect").addEventListener("change", () => {
      renderTwinProfile();
      renderTwin3d();
    });
    document.querySelectorAll("#twin3dViewGroup .seg-btn").forEach((btn) => {
      btn.classList.toggle("active", (btn.dataset.view3d === "xray") === state.twin3dXray);
      btn.addEventListener("click", () => {
        document.querySelectorAll("#twin3dViewGroup .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        state.twin3dXray = btn.dataset.view3d === "xray";
        if (state.twin3d) {
          state.twin3d.setXray(state.twin3dXray);
          renderTwin3d();
        }
      });
    });
    $("#twin3dHome").addEventListener("click", () => state.twin3d && state.twin3d.home());
    $("#twin3dSimple").addEventListener("click", (e) => {
      const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
      e.currentTarget.setAttribute("aria-pressed", String(on));
      if (state.twin3d) state.twin3d.setSimple(on);
    });

    // What-If Simulyator yenilənməsi
    const triggerWhatIf = async () => {
      try {
        state.mv = await fetchMvWithFormParams();
        renderMvView();
        renderPassportView();
        showToast("What-If və Portfel ROI ssenariləri yeniləndi.");
      } catch (err) {
        showToast(err.message, true);
      }
    };
    $("#btnRunWhatIf").addEventListener("click", triggerWhatIf);
    ["#wiTariff", "#wiLag", "#wiGuards", "#wiGas"].forEach((id) => {
      $(id).addEventListener("change", triggerWhatIf);
    });

    // Canlı İnyeksiya Sınağı
    $("#btnRunStressTest").addEventListener("click", runStressTest);

    // Telegram sinxronizasiya
    $("#btnSyncTg").addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/telegram/sync", { method: "POST" });
        const incNew = await apiFetch(`/api/workspaces/${encodeURIComponent(state.wsId)}/incidents`);
        state.incidents = incNew;
        state.telegram = incNew.telegram || state.telegram;
        updateRailStatus();
        renderIncidentsView();
        renderLoopSteps();
        showToast(`Telegram yeniləndi: ${(res.subscribers || []).length} abunəçi, ${(res.applied_fixes || []).length} yeni təsdiq.`);
      } catch (err) {
        showToast(err.message, true);
      }
    });

    // Yeni dataset yükləmə modalı
    const modal = $("#uploadModal");
    $("#btnOpenUpload").addEventListener("click", () => modal.classList.add("open"));
    $("#btnCloseUpload").addEventListener("click", () => modal.classList.remove("open"));
    modal.addEventListener("click", (e) => {
      if (e.target === modal) modal.classList.remove("open");
    });

    $("#uploadForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const submitBtn = $("#btnSubmitUpload");
      submitBtn.disabled = true;
      submitBtn.textContent = "Təhlil edilir…";
      try {
        const fd = new FormData(e.target);
        const res = await apiFetch("/api/workspaces/upload", { method: "POST", body: fd });
        modal.classList.remove("open");
        e.target.reset();
        await initWorkspaces(res.ws_id);
        showToast(`Yeni obyekt yükləndi: ${res.name}`);
      } catch (err) {
        showToast(err.message, true);
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = "Təhlil Et və Aç";
      }
    });

    bindCommandPalette();
    setTimeout(hideBoot, 90000); // ehtiyat: server cavab verməsə belə overlay ilişməsin
    // ?bolme=twin — bölməni birbaşa açır (nümayiş linki və ekran görüntüsü üçün)
    // ?tapinti=4 — həmin tapıntının avadanlığını 3D binada vurğulayır; ?bolme=forensics&tapinti=4 — Forensika-da açır (T10-4)
    const qs = new URLSearchParams(location.search);
    const startView = qs.get("bolme");
    const startFinding = Number(qs.get("tapinti"));
    initWorkspaces().then(() => {
      if (startFinding && state.forensics && (state.forensics.findings || []).some((f) => f.no === startFinding)) {
        state.selectedFindingNo = startFinding;
        if (startView && startView !== "twin" && document.getElementById(`view-${startView}`)) {
          switchView(startView);
          renderForensicsView();
        } else {
          renderForensicsView();
          focusFindingIn3d();
        }
      } else if (startView && document.getElementById(`view-${startView}`)) {
        switchView(startView);
      }
    });
  });
})();
