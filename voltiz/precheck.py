"""T19-a: yeni datasetin ön yoxlaması və sütun xəritəsi (təhvil boru kəmərinin 1-ci addımı).

`scripts/dataset_yoxla.py` və `scripts/teslim.py` bunu çağırır. Aşkarlama mühərrikinə toxunmur: yalnız faylı oxuyur,
keyfiyyəti ölçür və hər bina üçün mühərrikin oxuyacağı girişi hazırlayır.

  * vərəqlər, başlıq sətri, sütunlar (az/en, hərf/boşluq tolerant — `ingest.norm_text` + `ingest.COL_PATTERNS`);
  * vahid: kVt·s / Vt·s (addan; ad susursa — böyüklük yoxlaması, yalnız xəbərdarlıq);
  * dövr, saat addımı, boşluqlar, dublikatlar, DST izi, NaN/mənfi dəyərlər, iş günü dəyərləri;
  * bina sayı: bir neçə vərəq, «Bina» sütunu və ya bir neçə sərfiyyat sütunu (geniş format);
  * bayram təqvimi (`data/teqvim/bayramlar.csv`) datasetin bütün illərini əhatə edirmi.

Sütun xəritəsi `data/teslim/sutun_xeritesi.json`-a yazılır. Əl ilə düzəltmək: faylda dəyişiklik et və `"el_ile": true`
yaz — eyni dataset (sha1) üçün növbəti qaçış onu işlədir (yoxlanaraq).

Birbaşa yol: bir bina, kVt·s, xəritə ingest-in öz seçimi ilə eynidirsə — mühərrik orijinal faylı oxuyur (cli.py ilə
bit-bit eyni). Əks halda hər bina üçün kanonik CSV yazılır (yalnız sütun adları, vahid ×0.001 və sətir filtri dəyişir).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd

from . import deyer_yoxla, ingest, teqvim

ROOT = Path(__file__).resolve().parent.parent
MAP_FILE = ROOT / "data" / "teslim" / "sutun_xeritesi.json"

ROLES = ("ts", "date", "hour", "kwh", "temp", "occ", "work")
ROLE_AZ = {"ts": "Tarix-vaxt (bir sütun)", "date": "Tarix", "hour": "Saat", "kwh": "Elektrik sərfiyyatı",
           "temp": "Xarici temperatur", "occ": "İnsan sayı", "work": "İş / qeyri-iş günü"}
CANON = {"ts": "Timestamp", "date": "Tarix", "hour": "Saat", "kwh": "Elektrik enerjisi sərfiyyatı (kVt·saat)",
         "temp": "Xarici temperatur (°C)", "occ": "İşçi / istifadəçi sayı (mövcuddursa)", "work": "İş / qeyri-iş günü"}
BUILDING_COL_PATTERNS = [r"^bina", r"^obyekt", r"^building", r"^site$", r"^korpus", r"^object"]
VT_MEDIAN_SUSPECT = 20_000.0  # saatlıq median > 20 MVt·s — inzibati bina üçün real deyil → çox güman Vt·s

OK, WARN, ERR = "OK", "XƏBƏRDARLIQ", "XƏTA"
FAYL_YERI = "<fayl>"  # T22: «Nə etməli» əmr nümunəsində faylın adı ilə əvəz olunur (run)
INFO = "MƏLUMAT"  # status-a təsir etmir (yalnız ERR/WARN sayılır)
SIFIR_ROWS_MAX = 60  # T31b: «Dataset keyfiyyəti»ndə sıfır/mənfi dövr sətirləri
_HG = ["B.e.", "Ç.a.", "Ç.", "C.a.", "C.", "Ş.", "B."]


def _n(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def file_sha1(path: str | Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------------------------------------ oxuma
def _header_row(raw: pd.DataFrame) -> int | None:
    """İlk 40 sətirdə tarix/vaxt + sərfiyyat sütunu olan sətir (CSV oxuyucusu ilə eyni qayda)."""
    for i in range(min(40, len(raw))):
        cells = [str(v) for v in raw.iloc[i].tolist() if pd.notna(v)]
        if len(cells) >= 3 and (ingest._match_col(cells, ingest.COL_PATTERNS["date"]) or ingest._match_col(cells, ingest.COL_PATTERNS["ts"])) \
                and ingest._match_col(cells, ingest.COL_PATTERNS["kwh"]):
            return i
    return None


def read_sheets(path: Path) -> list[dict[str, Any]]:
    """Hər vərəq: {sheet, index, header_row, df, meta, rows, usable}. CSV — bir "vərəq"."""
    out: list[dict[str, Any]] = []
    if path.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
        xf = pd.ExcelFile(path)
        for idx, name in enumerate(xf.sheet_names):
            raw_top = pd.read_excel(xf, sheet_name=name, header=None, nrows=40)
            hdr = _header_row(raw_top)
            item = {"sheet": str(name), "index": idx, "header_row": hdr, "df": None, "rows": 0, "usable": False,
                    "meta": ingest._extract_excel_metadata(raw_top) if len(raw_top) else {}}
            if hdr is not None:
                df = pd.read_excel(xf, sheet_name=name, header=hdr)
                df.columns = [str(c) for c in df.columns]
                df = df.dropna(how="all")
                item.update(df=df, rows=int(len(df)), usable=True)
            out.append(item)
    else:
        df = ingest._read_csv_table(path)
        df.columns = [str(c) for c in df.columns]
        df = df.dropna(how="all")
        ok = ingest._match_col(list(df.columns), ingest.COL_PATTERNS["kwh"]) is not None
        out.append({"sheet": "(CSV)", "index": 0, "header_row": None, "df": df, "rows": int(len(df)), "usable": ok, "meta": {}})
    return out


# ------------------------------------------------------------------------------------------------ sütunlar
def auto_columns(cols: list[str]) -> dict[str, str | None]:
    m = {r: ingest._match_col(cols, ingest.COL_PATTERNS[r]) for r in ROLES if r not in ("work", "kwh")}
    m["kwh"] = ingest._match_kwh_col(cols)
    m["work"] = ingest._match_work_col(cols)
    m = {r: m[r] for r in ROLES}
    return m


def kwh_candidates(cols: list[str], m: dict[str, str | None]) -> list[str]:
    """Geniş format üçün: sərfiyyat nümunəsinə uyan, başqa rola düşməyən bütün sütunlar."""
    others = {v for k, v in m.items() if k != "kwh" and v}
    return [c for c in cols if c not in others and not ingest._REACTIVE.search(ingest.norm_text(c))
            and ingest._match_col([c], ingest.KWH_STRONG)]


def building_column(cols: list[str], m: dict[str, str | None]) -> str | None:
    used = {v for v in m.values() if v}
    return ingest._match_col([c for c in cols if c not in used], BUILDING_COL_PATTERNS)


def unit_from_name(name: str) -> str | None:
    return ingest.kwh_unit_from_name(name)


UNIT_FACTOR = ingest.KWH_UNIT_FACTOR
# T29: sahə yoxdursa ingest A binasının sahəsini (18 600 m²) götürür — nəyə təsir etdiyi dürüst deyilir
SAHE_YOX_METN = ("Sahə tapılmadı — kVt·s/m² və BES sinfi hesablanmır («—»); yalnız 3D üçün şərti 18 600 m² (A binası) götürüldü: "
                 "tapıntılara və kVt·s-ə təsir etmir.")
SAHE_YOX_NE_ETMELI = "Brifinqdə sahə varsa data\\teslim\\sutun_xeritesi.json-da sahe_m2 yaz."


# ------------------------------------------------------------------------------------------------ binalar
def detect_buildings(sheets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bina spesifikasiyaları: {ad, vereq, basliq_setri, filtr, sutunlar, kwh_vahid, vahid_menbe, sahe_m2, meta_ad}."""
    usable = [s for s in sheets if s["usable"]]
    specs: list[dict[str, Any]] = []
    for s in usable:
        cols = list(s["df"].columns)
        m = auto_columns(cols)
        bcol = building_column(cols, m)
        kc = kwh_candidates(cols, m)
        meta = s.get("meta") or {}
        base = {"vereq": s["sheet"], "vereq_index": s["index"], "basliq_setri": s["header_row"], "filtr": None,
                "sutunlar": m, "sahe_m2": meta.get("area_m2"), "meta_ad": meta.get("building_name")}
        if bcol is not None and s["df"][bcol].nunique(dropna=True) > 1:
            for val in sorted(s["df"][bcol].dropna().astype(str).unique()):
                specs.append({**base, "ad": val, "filtr": {"sutun": bcol, "deyer": val}, "sutunlar": dict(m)})
        elif len(kc) > 1:
            for c in kc:
                specs.append({**base, "ad": re.sub(r"\s*\(.*?\)\s*", " ", c).strip() or c, "sutunlar": {**m, "kwh": c}})
        else:
            specs.append({**base, "ad": meta.get("building_name") or (s["sheet"] if len(usable) > 1 else None)})
    for i, sp in enumerate(specs, start=1):
        sp["no"] = i
        if not sp.get("ad"):
            sp["ad"] = sp.get("meta_ad") or f"Bina {i}"  # T32 Q4: «A binası» defoltu yox (tək binada run fayl adını qoyur)
        kc = sp["sutunlar"].get("kwh")
        u = unit_from_name(kc) if kc else None
        sp["kwh_vahid"], sp["vahid_menbe"] = (u, "sütun adı") if u else ("kVt", "fərz (adda vahid yoxdur)")
    return specs


def building_frame(sheets: list[dict[str, Any]], sp: dict[str, Any]) -> pd.DataFrame:
    s = next(x for x in sheets if x["sheet"] == sp["vereq"])
    df = s["df"]
    f = sp.get("filtr")
    if f:
        df = df[df[f["sutun"]].astype(str) == str(f["deyer"])]
    return df


def canonical_frame(df: pd.DataFrame, sp: dict[str, Any]) -> pd.DataFrame:
    """Mühərrikin oxuyacağı kanonik cədvəl: yalnız lazımi sütunlar, kanonik adlar, sərfiyyat kVt·s-ə çevrilir."""
    m = sp["sutunlar"]
    out = pd.DataFrame(index=df.index)
    use_ts = m.get("ts") and not (m.get("date") and m.get("hour"))
    order = (["ts"] if use_ts else ["date", "hour"]) + ["kwh", "work", "temp", "occ"]
    for role in order:
        c = m.get(role)
        if not c:
            continue
        out[CANON[role]] = df[c]
    fac = UNIT_FACTOR.get(sp.get("kwh_vahid") or "kVt", 1.0)
    if fac != 1.0:
        out[CANON["kwh"]] = ingest._to_num(df[m["kwh"]]) * fac
    if m.get("kwh") and m.get("temp") and (m.get("ts") or (m.get("date") and m.get("hour"))):
        # T31b: ön yoxlama ilə eyni çevirmələr (kumulyativ fərq, °F → °C, sıfır/mənfi → boşluq); teslim kanonik CSV-ni
        # ingest-ə transforms=False ilə verir (iki dəfə çevrilmir). Heç nə dəyişmirsə sütunlar əvvəlki kimi qalır.
        ts, _, _ = _timestamps(df, m)
        kwh2, temp2, tr = deyer_yoxla.transform(ts, ingest._to_num(df[m["kwh"]]) * fac, ingest._to_num(df[m["temp"]]),
                                                m["temp"], deyer_yoxla.settings())
        if tr["kumulyativ_cevrildi"] or tr["sifir"] or tr.get("sayqac"):
            out[CANON["kwh"]] = kwh2.to_numpy()
        if tr["temp_cevrildi"]:
            out[CANON["temp"]] = temp2.to_numpy()
    return out.reset_index(drop=True)


def _timestamps(df: pd.DataFrame, m: dict[str, str | None]) -> tuple[pd.Series, str, str | None]:
    """ingest ilə eyni qayda və eyni parser (`ingest.parse_datetimes`, T21): ts sütunu, yoxsa Tarix + Saat.
    Dəqiqələr saxlanılır (addım ölçmək üçün). Qaytarır: (vaxt, format açarı, xəbərdarlıq|None)."""
    if m.get("ts") and not (m.get("date") and m.get("hour")):
        return ingest.parse_datetimes(df[m["ts"]], errors="coerce")
    d_full, fmt, warn = ingest.parse_datetimes(df[m["date"]], errors="coerce")
    d = d_full.dt.normalize()
    off, _hour_warn = ingest.hour_offsets(df[m["hour"]])  # T31b-0: 24:00 qaydası ingest ilə eyni
    return d + off, fmt, warn


def _last_sunday(year: int, month: int) -> pd.Timestamp:
    d = pd.Timestamp(year=year, month=month, day=1) + pd.offsets.MonthEnd(0)
    return d - pd.Timedelta(days=(d.day_of_week + 1) % 7)


# ------------------------------------------------------------------------------------------------ yoxlama
def _eyni_flag(flag: str) -> str:
    return f"(eyni flag: python cli.py ... {flag}, scripts/dataset_yoxla.py ... {flag})"


def _t31b_items(add: Any, st: dict[str, Any], tr: dict[str, Any], s: dict[str, Any]) -> None:
    """T31b: səssiz yanlışlar → XƏTA (hazır əmrlə) / XƏBƏRDARLIQ. Mətnlər deyer_yoxla-dadır (cli/ingest ilə eyni)."""
    e = deyer_yoxla.hazir_emr
    if tr["kumulyativ"]:
        add(ERR, "Kumulyativ sayğac", deyer_yoxla.msg_cum(tr["kumulyativ"]) + ".",
            f"Sütun kumulyativdirsə: {e(FAYL_YERI, '--kumulyativ')} — saatlıq sərfiyyat = ardıcıl fərq, mənfi fərq sayğac "
            f"sıfırlanması sayılır (boşluq) {_eyni_flag('--kumulyativ')}. Və ya mənbədən saatlıq sərfiyyat ixracını istə.")
    if tr["kumulyativ_cevrildi"]:
        add(WARN, "Kumulyativ sayğac", deyer_yoxla.msg_cum_done(tr["kumulyativ_cevrildi"]) + ".",
            "Sıfırlanma çoxdursa mənbədə sayğac jurnalını yoxla.")
    if tr["mvt"] is not None:
        add(ERR, "Vahid", deyer_yoxla.msg_mvt(tr["mvt"]) + ".",
            f"Vahidi əl ilə ver: {e(FAYL_YERI, '--vahid mvts')} (MVt·s → ×1000) və ya {e(FAYL_YERI, '--vahid kvts')} "
            f"(həqiqətən kVt·s-dir, olduğu kimi) {_eyni_flag('--vahid mvts')}.")
    if tr["temp_f"]:  # avtomatik çevrildi — XƏBƏRDARLIQ (dövrlər mətndə və «°F dövrü» sətirlərində)
        add(WARN, "Temperatur vahidi", deyer_yoxla.msg_temp_f(tr["temp_f"]) + ".",
            f"Çevirmə səhvdirsə (temperatur həqiqətən °C-dir): {e(FAYL_YERI, '--temperatur-vahidi c')} "
            f"{_eyni_flag('--temperatur-vahidi c')}.")
        st["temp_f_dovrler"] = [{"baslangic": f"{p['baslangic']:%Y-%m-%d %H:%M}", "son": f"{p['son']:%Y-%m-%d %H:%M}", "saat": p["saat"]}
                                for p in tr["temp_f"]["dovrler"]]
    elif tr["temp_cevrildi"]:
        add(OK, "Temperatur vahidi", "Temperatur °F → °C çevrildi (--temperatur-vahidi f): (x − 32) × 5/9.")
    elif s["temp"] == "c":
        add(OK, "Temperatur vahidi", "Temperatur °C kimi götürüldü (--temperatur-vahidi c).")
    if tr["sifir"]:
        add(WARN, "Sıfır/mənfi sərfiyyat", deyer_yoxla.msg_sifir(tr["sifir"]) + ".",
            "Sayğac/ötürmə nasazlığı və ya generasiya ola bilər — mənbədə həmin dövrləri yoxla (söndürmə flag-ı yoxdur).")
        st["sifir_dovrler"] = [{"nov": p["nov"], "baslangic": f"{p['baslangic']:%Y-%m-%d %H:%M}", "son": f"{p['son']:%Y-%m-%d %H:%M}",
                                "saat": p["saat"], "setir": p["setir"]} for p in tr["sifir"]]
    if tr.get("sayqac"):  # T31b-5b/5c
        add(WARN, "Sayğac xətası", deyer_yoxla.msg_sayqac(tr["sayqac"]) + ".",
            f"Mənbədə həmin saatlarda sayğac/ötürmə jurnalını yoxla; düzəliş avtomatikdir. Söndürmək: {e(FAYL_YERI, '--sayqac-xetasi-yox')} "
            f"{_eyni_flag('--sayqac-xetasi-yox')}.")
        st["sayqac_dovrler"] = [{"nov": p["nov"] + (f" ×{p['emsal']:g}" if p["emsal"] else ""), "baslangic": f"{p['baslangic']:%Y-%m-%d %H:%M}",
                                 "son": f"{p['son']:%Y-%m-%d %H:%M}", "saat": p["saat"]} for p in tr["sayqac"]]
    for t in deyer_yoxla.msg_period(tr["dovr_gun"]):
        add(WARN, "Dövr", t + ".", "Tam il (≥ 330 gün) datası varsa onu ver; yoxdursa nəticəni dövr üzrə oxu.")


def check_building(df: pd.DataFrame, sp: dict[str, Any]) -> dict[str, Any]:
    """Bir bina üzrə ölçülər və tapıntılar (items: səviyyə, mövzu, mətn, nə etməli)."""
    m = sp["sutunlar"]
    items: list[dict[str, str]] = []

    def add(level: str, topic: str, text: str, todo: str = "") -> None:
        items.append({"seviyye": level, "movzu": topic, "metn": text, "ne_etmeli": todo})

    st: dict[str, Any] = {"bina": sp["ad"], "setir": int(len(df))}
    s = deyer_yoxla.settings()  # T31b flag-ları (--vahid, --kumulyativ, --temperatur-vahidi, --boslugu-qebul-et)
    for role in ("kwh", "temp"):
        if not m.get(role):
            add(ERR, ROLE_AZ[role], f"«{ROLE_AZ[role]}» sütunu tapılmadı.",
                "data/teslim/sutun_xeritesi.json-da bu binanın «sutunlar» bölməsində düzgün sütun adını yaz, \"el_ile\": true et və yenidən işlət.")
    if not (m.get("ts") or (m.get("date") and m.get("hour"))):
        add(ERR, "Tarix/Saat", "Tarix və Saat (və ya bir tarix-vaxt) sütunu tapılmadı.",
            "sutun_xeritesi.json-da «date» + «hour» və ya «ts» sütununu göstər.")
    if any(i["seviyye"] == ERR for i in items):
        st["items"] = items
        return st

    ts, date_fmt, date_warn = _timestamps(df, m)
    st["tarix_formati"] = ingest.DATE_FMT_LABEL.get(date_fmt, date_fmt) + (
        f" — əl ilə (--tarix-formati {date_fmt})" if ingest.date_format_setting() != "auto" and date_fmt != "datetime" else "")
    if date_warn:
        add(WARN, "Tarix formatı", date_warn + ".", "sutun_xeritesi.json-da tarix sütununu yoxla və ya mənbədən GG.AA.İİİİ / İİİİ-AA-GG formatında ixrac istə.")
    order_prob = ingest.date_order_problem(ts)  # T21 BUG-1 qoruyucu: fayl sırası ↔ zaman sırası
    if order_prob:
        alt = {"dmy": "mdy", "mdy": "dmy"}.get(date_fmt)
        cmds = [alt] if alt else ["dmy", "mdy"]
        hint = " və ya ".join(f"TESLIM.bat \"{FAYL_YERI}\" --tarix-formati {c}" for c in cmds)
        add(ERR, "Tarix formatı", f"Tarix formatı qeyri-müəyyən: {order_prob} (tanınan format: {st['tarix_formati']}).",
            f"Gün və ay yerləri qarışmış ola bilər. Formatı əl ilə ver: {hint} "
            f"(eyni flag: python cli.py ... --tarix-formati {cmds[0]}, scripts/dataset_yoxla.py ... --tarix-formati {cmds[0]}). "
            "Və ya mənbədən tarixi GG.AA.İİİİ SS:DD / İİİİ-AA-GG SS:DD formatında ixrac istə; fayl xronoloji sırada olmalıdır.")
    kwh = ingest._to_num(df[m["kwh"]]) * UNIT_FACTOR.get(sp["kwh_vahid"], 1.0)
    temp = ingest._to_num(df[m["temp"]])
    if m.get("date") and m.get("hour"):  # T31b-0: 24:00 səssiz sıxılmır
        _hw = ingest.hour_offsets(df[m["hour"]])[1]
        if _hw:
            add(WARN, "Saat 24:00", _hw + ".", "Mənbədə saat konvensiyasını yoxla; avtomatik düzəldilib (söndürmə flag-ı yoxdur — saatlar ardıcıl qalır).")
    bad_ts = int(ts.isna().sum())
    if bad_ts:
        add(WARN, "Tarix", f"{bad_ts} sətirdə tarix/saat oxunmadı — atılacaq.", "Tarix formatını yoxla (YYYY-MM-DD və ya GG.AA.İİİİ).")
    ok = ts.notna()
    ts, kwh, temp = ts[ok], kwh[ok], temp[ok]
    if ts.empty:
        add(ERR, "Tarix", "Heç bir sətirdə tarix oxunmadı.", "Tarix/Saat sütunlarını sutun_xeritesi.json-da yoxla.")
        st["items"] = items
        return st

    st["baslangic"], st["son"] = ts.min().strftime("%Y-%m-%d %H:%M"), ts.max().strftime("%Y-%m-%d %H:%M")
    st["iller"] = sorted({int(y) for y in ts.dt.year.unique()})
    st["gun"] = int(ts.dt.normalize().nunique())

    # addım
    uniq = pd.Series(np.sort(ts.unique()))
    steps = uniq.diff().dropna()
    step_min = float(steps.median() / pd.Timedelta(minutes=1)) if len(steps) else 60.0
    st["addim_deq"] = round(step_min, 1)
    if abs(step_min - 60) > 0.5:
        add(WARN if step_min < 60 else ERR, "Saat addımı",
            f"Median addım {step_min:.0f} dəqiqədir (saatlıq gözlənilir).",
            "Saatdan qısa data avtomatik saatlığa yığılır (kVt·s cəmlənir). Saatdan uzundursa — saatlıq data tələb et." if step_min < 60
            else "Mühərrik saatlıq data tələb edir: saatlıq ixrac istə.")
    odd = int((steps != pd.Timedelta(minutes=step_min)).sum()) if len(steps) else 0
    st["qeyri_standart_addim"] = odd

    # dublikatlar
    dup_mask = ts.duplicated(keep=False)
    n_dup = int(ts.duplicated().sum())
    st["dublikat"] = n_dup
    if n_dup:
        g = pd.DataFrame({"ts": ts[dup_mask], "kwh": kwh[dup_mask]}).groupby("ts")["kwh"].nunique()
        conflict = int((g > 1).sum())
        st["dublikat_ziddiyyetli"] = conflict
        add(WARN, "Dublikat", f"{n_dup} təkrar vaxt sətri" + (f", {conflict}-də sərfiyyat fərqlidir" if conflict else " (dəyərlər eynidir)")
            + " — hər vaxt üçün ilk sətir saxlanılır.", "Mənbə sistemində ikiqat ixracı yoxla; nəticəyə təsiri: təkrar sətirlər atılır.")

    # boşluqlar (saatlıq tor)
    hours = pd.DatetimeIndex(ts.dt.floor("h").unique())
    full = pd.date_range(hours.min(), hours.max(), freq="h")
    missing = full.difference(hours)
    st["catismayan_saat"] = int(len(missing))
    if len(missing):
        runs, start, prev = [], missing[0], missing[0]
        for t in missing[1:]:
            if t - prev != pd.Timedelta(hours=1):
                runs.append((start, prev))
                start = t
            prev = t
        runs.append((start, prev))
        lng = max(runs, key=lambda r: r[1] - r[0])
        n_long = int((lng[1] - lng[0]) / pd.Timedelta(hours=1)) + 1
        st["en_uzun_bosluq"] = f"{lng[0]:%d.%m.%Y %H:%M} – {lng[1]:%d.%m.%Y %H:%M} ({n_long} saat)"
        st["bosluq_sayi"] = len(runs)
        long_gap = n_long >= 24 * deyer_yoxla.GAP_ERR_DAYS
        lvl = ERR if long_gap and not s["bosluq"] else WARN
        add(lvl, "Boşluq", f"{len(missing)} saat çatışmır ({len(runs)} boşluq; ən uzunu {st['en_uzun_bosluq']})"
            + (" — ≥ 21 gün, --boslugu-qebul-et ilə qəbul edildi." if long_gap and s["bosluq"] else "."),
            "Boşluq saatları təhlilə daxil edilmir; həmin dövrdə tapıntı ola bilməz. " +
            ("3 həftədən uzun boşluq baza modelini zəiflədir — mənbədən tam datanı istə. Boşluqla davam etmək üçün: "
             f"{deyer_yoxla.hazir_emr(FAYL_YERI, '--boslugu-qebul-et')} (XƏBƏRDARLIQ olaraq qalır; eyni flag: python cli.py ... "
             "--boslugu-qebul-et, scripts/dataset_yoxla.py ... --boslugu-qebul-et)." if lvl == ERR
             else ("3 həftədən uzun boşluq baza modelini zəiflədir — nəticəni ehtiyatla işlət." if long_gap else "Hesabatda qeyd olunur.")))

    # DST izi: martın son bazarı 03/04:00 yoxdur, oktyabrın son bazarı bir saat təkrar
    dst = []
    for y in st["iller"]:
        mar, octo = _last_sunday(y, 3), _last_sunday(y, 10)
        for hh in (3, 4):
            t = mar + pd.Timedelta(hours=hh)
            if hours.min() <= t <= hours.max() and t in set(missing):
                around = len([x for x in missing if abs((x - t) / pd.Timedelta(hours=1)) <= 3])
                if around == 1:
                    dst.append(f"{t:%d.%m.%Y %H:%M} çatışmır (yaz vaxtına keçid izi)")
        o = ts[(ts >= octo) & (ts < octo + pd.Timedelta(hours=6))]
        if o.duplicated().any():
            dst.append(f"{octo:%d.%m.%Y} gecə saatı təkrarlanır (qış vaxtına keçid izi)")
    st["dst"] = dst or "yoxdur"
    if dst:
        add(WARN, "DST", "; ".join(dst) + ".", "Azərbaycanda 2016-dan yay vaxtı yoxdur — ixrac sistemi saat qurşağını yoxla; tək saat nəticəyə təsir etmir.")

    # dəyərlər (NaN/mənfi sayı — çevirmədən əvvəl, xam datada)
    st["kwh_nan"] = int(kwh.isna().sum())
    st["temp_nan"] = int(temp.isna().sum())
    st["kwh_menfi"] = int((kwh < 0).sum())
    # T31b: dəyər yoxlamaları — ingest və kanonik CSV ilə eyni funksiya (deyer_yoxla.transform)
    kwh, temp, tr = deyer_yoxla.transform(ts, kwh, temp, m["temp"], s)
    st["dovr_gun"] = tr["dovr_gun"]
    _t31b_items(add, st, tr, s)
    med = float(np.nanmedian(kwh)) if kwh.notna().any() else float("nan")
    st["kwh_median"] = round(med, 2) if np.isfinite(med) else None
    st["kwh_cemi"] = round(float(np.nansum(kwh[~ts.duplicated()])), 1)
    st["temp_min"] = round(float(np.nanmin(temp)), 1) if temp.notna().any() else None
    st["temp_max"] = round(float(np.nanmax(temp)), 1) if temp.notna().any() else None
    if st["kwh_nan"]:
        add(WARN, "Sərfiyyat", f"{st['kwh_nan']} sətirdə sərfiyyat boşdur/rəqəm deyil — atılacaq.", "Mənbədə həmin saatları yoxla.")
    if st["temp_nan"]:
        add(WARN, "Temperatur", f"{st['temp_nan']} sətirdə temperatur boşdur — atılacaq.", "Hava stansiyası datasını tamamla.")
    if st["temp_min"] is not None and not tr["temp_f"] and (st["temp_min"] < -40 or st["temp_max"] > 60):
        add(WARN, "Temperatur", f"Temperatur aralığı qeyri-real: {st['temp_min']}…{st['temp_max']} °C.", "Vahidi yoxla (°F? ×10?).")

    # vahid
    st["kwh_vahid"] = sp["kwh_vahid"]
    if sp["kwh_vahid"] != "kVt":
        add(OK if sp["vahid_menbe"] == "sütun adı" or str(sp["vahid_menbe"]).startswith("əl ilə (--vahid") else WARN, "Vahid",
            f"Sərfiyyat sütunu «{m['kwh']}» {sp['kwh_vahid']}·s-dədir ({sp['vahid_menbe']}) — ×{UNIT_FACTOR[sp['kwh_vahid']]:g} ilə kVt·s-ə çevrilir.")
    if np.isfinite(med) and med > VT_MEDIAN_SUSPECT and sp["kwh_vahid"] == "kVt" and not tr["kumulyativ"] and not s["kumulyativ"] and not s["vahid"]:
        add(WARN, "Vahid", f"Saatlıq median {_n(med)} «kVt·s» — inzibati bina üçün real deyil, çox güman Vt·s-dir.",
            "sutun_xeritesi.json-da bu bina üçün \"kwh_vahid\": \"Vt\" yaz, \"el_ile\": true et və yenidən işlət.")

    # iş günü
    if m.get("work"):
        vals = df[m["work"]].astype(str)
        counts = vals.map(ingest.norm_text).value_counts()
        known_non = re.compile(r"qeyri|non|bayram|holiday|hefte|weekend|false|^0$|^no$|^yox|istirahet|off")
        unk = [v for v in counts.index if v not in ingest.WORKDAY_VALUES and not known_non.search(v)]
        st["is_gunu_deyerleri"] = {str(k): int(v) for k, v in counts.head(6).items()}
        # Datanın iş təqvimi ↔ rəsmi təqvim (məlumat üçün; data əsas götürülür)
        hol = teqvim.load_holidays()
        if hol["status"] == "ok" and counts.size >= 2:
            dd = pd.DataFrame({"d": ts.dt.normalize(), "w": vals[ok].map(lambda v: ingest.norm_text(v) in ingest.WORKDAY_VALUES).to_numpy()})
            day = dd.groupby("d")["w"].first()
            in_cal = day[[x.year in set(hol["years"]) for x in day.index.date]]
            if len(in_cal):
                cal, _, _ = teqvim.calendar_flags(in_cal.index, hol)
                diff = in_cal.index[in_cal.to_numpy() != cal]
                st["teqvim_ferqi_gun"] = int(len(diff))
                if len(diff):
                    shown = ", ".join(f"{x:%d.%m.%Y}" for x in diff[:6]) + (" …" if len(diff) > 6 else "")
                    add(INFO, "İş günü ↔ rəsmi təqvim", f"Datanın iş günü sütunu rəsmi təqvimdən (data/teqvim/bayramlar.csv) {len(diff)} gündə fərqlənir: {shown}. "
                        "Data əsas götürülür (binanın öz iş rejimi).")
                    st["teqvim_ferqi"] = []
                    for x in diff:
                        dw, h = bool(in_cal[x]), hol["dates"].get(x.date(), {})
                        st["teqvim_ferqi"].append({"tarix": f"{x:%Y-%m-%d}", "data": "iş günü" if dw else "qeyri-iş günü",
                                                   "teqvim": "qeyri-iş günü" if dw else "iş günü", "ad": h.get("ad", "")})
                        add(INFO, "İş günü ↔ rəsmi təqvim", f"{x:%d.%m.%Y} ({_HG[x.day_of_week]}): datada {'iş günü' if dw else 'qeyri-iş günü'}, "
                            f"rəsmi təqvimdə {'qeyri-iş günü' if dw else 'iş günü'}" + (f" ({h['ad']})" if h.get("ad") else "") + " — data əsas götürülür")
        if counts.size < 2:
            add(WARN, "İş günü", f"«{m['work']}» sütununda bütün dəyərlər eynidir — təqvim işlədiləcək.", "Mənbədən iş təqvimini istə.")
        if unk:
            add(WARN, "İş günü", f"Tanınmayan dəyərlər: {', '.join(unk[:5])} — qeyri-iş sayılacaq.",
                "İş günü dəyərləri «İş günü»/«Workday»/1/true olmalıdır; lazımdırsa mənbədə düzəlt.")
    else:
        add(WARN, "İş günü", "İş günü sütunu yoxdur — B.e.–Cümə təqvimi (+ bayram faylı varsa) işlədiləcək.",
            "Mənbədən «İş / qeyri-iş günü» sütununu istə; yoxdursa data/teqvim/bayramlar.csv-ni yoxla.")
    if not m.get("occ"):
        add(WARN, "İnsan sayı", "İnsan sayı sütunu yoxdur — baza modeli yalnız temperatur və iş rejimi ilə qurulur.", "Varsa turniket datasını əlavə et.")
    st["items"] = items
    return st


def calendar_check(years: list[int]) -> dict[str, str]:
    hol = teqvim.load_holidays()
    cov = teqvim.coverage(years, hol)
    yrs = ", ".join(map(str, years))
    if hol["status"] == "yoxdur":
        return {"seviyye": WARN, "movzu": "Bayram təqvimi",
                "metn": f"data/teqvim/bayramlar.csv yoxdur — iş günü sütunu olmasa bayramlar iş günü sayılar (illər: {yrs}).",
                "ne_etmeli": "Datasetdə iş günü sütunu varsa təsiri yoxdur. Yoxdursa — bayramlar.csv-yə həmin illəri əlavə et (tarix,ad,tip,il,menbe)."}
    if not cov["ok"]:
        return {"seviyye": WARN, "movzu": "Bayram təqvimi",
                "metn": f"Bayram təqvimi {', '.join(map(str, cov['missing']))} ilini əhatə etmir (faylda: {', '.join(map(str, hol['years'])) or '—'}).",
                "ne_etmeli": "Datasetdə iş günü sütunu varsa təsiri yoxdur (data birincidir). Yoxdursa — data/teqvim/bayramlar.csv-yə həmin ilin bayramlarını əlavə et."}
    return {"seviyye": OK, "movzu": "Bayram təqvimi", "metn": f"Bayram təqvimi datasetin bütün illərini əhatə edir ({yrs}).", "ne_etmeli": ""}


# ------------------------------------------------------------------------------------------------ xəritə faylı
def _spec_json(sp: dict[str, Any]) -> dict[str, Any]:
    keys = ("no", "ad", "vereq", "basliq_setri", "filtr", "sutunlar", "kwh_vahid", "vahid_menbe", "sahe_m2")
    return {k: sp.get(k) for k in keys}


def load_or_write_map(path: Path, sha1: str, specs: list[dict[str, Any]], map_file: Path = MAP_FILE) -> tuple[list[dict[str, Any]], str]:
    """Əl ilə düzəldilmiş xəritə (el_ile: true, eyni sha1) varsa — onu götür, əks halda avtomatik xəritəni yaz."""
    if map_file.exists():
        try:
            old = json.loads(map_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        if old.get("el_ile") and old.get("fayl_sha1") == sha1 and old.get("binalar"):
            merged = []
            for b in old["binalar"]:
                base = next((s for s in specs if s.get("vereq") == b.get("vereq") and s.get("filtr") == b.get("filtr")), specs[0] if specs else {})
                merged.append({**base, **{k: v for k, v in b.items() if v is not None or k in ("filtr", "sahe_m2")},
                               "vahid_menbe": "əl ilə (sutun_xeritesi.json)" if b.get("kwh_vahid") else base.get("vahid_menbe")})
            return merged, "əl ilə"
    map_file.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "_izah": ("Avtomatik sütun xəritəsi (dataset_yoxla.py). Düzəltmək üçün: dəyərləri dəyiş, \"el_ile\": true yaz, faylı saxla "
                  "və TESLIM.bat-ı yenidən işlət. Rollar: ts|date|hour|kwh|temp|occ|work (null = yoxdur). kwh_vahid: kVt|Vt|MVt. "
                  "sahe_m2: binanın sahəsi (m²), null = metadatadan və ya 18600."),
        "fayl": path.name, "fayl_sha1": sha1, "el_ile": False,
        "binalar": [_spec_json(s) for s in specs],
    }
    map_file.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return specs, "avtomatik"


# ------------------------------------------------------------------------------------------------ əsas
def run(path: str | Path, map_file: Path = MAP_FILE, write_map: bool = True) -> dict[str, Any]:
    """Ön yoxlama: {fayl, sha1, vereqler, binalar (spec + stats), umumi (items), status, xerite, birbasa}."""
    p = Path(path)
    rep: dict[str, Any] = {"fayl": p.name, "yol": str(p.resolve()), "olcu_kb": round(p.stat().st_size / 1024, 1) if p.exists() else 0}
    if not p.exists():
        rep.update(status=ERR, umumi=[{"seviyye": ERR, "movzu": "Fayl", "metn": f"Fayl tapılmadı: {p}", "ne_etmeli": "Yolu yoxla."}],
                   binalar=[], vereqler=[])
        return rep
    rep["sha1"] = file_sha1(p)
    try:
        sheets = read_sheets(p)
    except Exception as exc:  # noqa: BLE001 — istifadəçiyə aydın mesaj
        rep.update(status=ERR, binalar=[], vereqler=[], umumi=[{"seviyye": ERR, "movzu": "Fayl", "metn": f"Fayl oxunmadı: {type(exc).__name__}: {exc}",
                                                              "ne_etmeli": "Faylın .xlsx/.csv olduğunu və açıq olmadığını (Excel-də kilid) yoxla."}])
        return rep
    rep["vereqler"] = [{"vereq": s["sheet"], "setir": s["rows"], "basliq_setri": (s["header_row"] + 1) if s["header_row"] is not None else None,
                        "istifade": "bəli" if s["usable"] else "xeyr (cədvəl başlığı tapılmadı)",
                        "sutunlar": list(s["df"].columns)[:15] if s["df"] is not None else []} for s in sheets]
    umumi: list[dict[str, str]] = []
    specs = detect_buildings(sheets)
    if not specs:
        cols = rep["vereqler"][0]["sutunlar"] if rep["vereqler"] else []
        umumi.append({"seviyye": ERR, "movzu": "Cədvəl", "metn": "Heç bir vərəqdə «Tarix/Saat + Sərfiyyat» başlığı tapılmadı" + (f" (sütunlar: {cols})" if cols else "") + ".",
                      "ne_etmeli": "Başlıq sətrində «Tarix», «Saat», «Elektrik enerjisi sərfiyyatı (kVt·saat)», «Xarici temperatur (°C)» olmalıdır."})
        rep.update(status=ERR, umumi=umumi, binalar=[])
        return rep
    if len(specs) == 1 and not specs[0].get("meta_ad") and not specs[0].get("filtr"):
        specs[0]["ad"] = ingest.name_from_file(p)  # T32 Q4: uzantısız, «_» → boşluq; metadata yoxdur — faylın adı (ingest-in "A binası" defoltu yanıldıcıdır)
    specs, map_src = load_or_write_map(p, rep["sha1"], specs, map_file) if write_map else (specs, "avtomatik (yazılmadı)")
    rep["xerite"] = {"fayl": str(map_file), "menbe": map_src}
    try:
        flags = deyer_yoxla.settings()
    except ValueError as exc:
        rep.update(status=ERR, binalar=[], umumi=[{"seviyye": ERR, "movzu": "Flag", "metn": str(exc), "ne_etmeli": "Flag dəyərini düzəlt."}])
        return rep
    if flags["vahid"]:  # T31b: --vahid ad/xəritədən üstündür
        for sp in specs:
            sp["kwh_vahid"] = deyer_yoxla.VAHID_KEY[flags["vahid"]]
            sp["vahid_menbe"] = f"əl ilə (--vahid {flags['vahid']})"

    years: set[int] = set()
    out_b = []
    for sp in specs:
        df = building_frame(sheets, sp)
        stats = check_building(df, sp)
        for it in stats.get("items", []):  # T22: hazır əmr nümunəsində faylın adı
            it["ne_etmeli"] = it["ne_etmeli"].replace(FAYL_YERI, p.name)
        years.update(stats.get("iller") or [])
        out_b.append({"spec": sp, "stats": stats})
    if len(specs) > 1:
        how = "vərəq" if len({s["vereq"] for s in specs}) > 1 else ("«" + specs[0]["filtr"]["sutun"] + "» sütunu" if specs[0].get("filtr") else "sərfiyyat sütunları")
        umumi.append({"seviyye": WARN, "movzu": "Bina sayı", "metn": f"{len(specs)} bina tapıldı ({how} üzrə): " + ", ".join(s["ad"] for s in specs) + ".",
                      "ne_etmeli": "Hər bina ayrıca təhlil olunur; cədvəldə «bina» sütunu. Səhvdirsə sutun_xeritesi.json-u düzəlt."})
    for sp in specs:  # T29: tək binada da (əvvəl yalnız bir neçə binada idi — tək binada susurdu)
        if not sp.get("sahe_m2"):
            umumi.append({"seviyye": WARN, "movzu": "Sahə",
                          "metn": (f"«{sp['ad']}»: " if len(specs) > 1 else "") + SAHE_YOX_METN,
                          "ne_etmeli": SAHE_YOX_NE_ETMELI})
    if years:
        umumi.append(calendar_check(sorted(years)))
    rep["binalar"] = out_b
    rep["umumi"] = umumi
    levels = [i["seviyye"] for i in umumi] + [i["seviyye"] for b in out_b for i in b["stats"].get("items", [])]
    rep["status"] = ERR if ERR in levels else (WARN if WARN in levels else OK)
    rep["birbasa"] = direct_ok(p, sheets, specs, map_src)
    return rep


def direct_ok(path: Path, sheets: list[dict[str, Any]], specs: list[dict[str, Any]], map_src: str) -> bool:
    """Orijinal faylı mühərrikə birbaşa vermək olarmı (cli.py ilə bit-bit eyni yol)?"""
    if len(specs) != 1 or not map_src.startswith("avtomatik") or specs[0]["kwh_vahid"] != "kVt" or specs[0].get("filtr"):
        return False
    sp = specs[0]
    if path.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
        if sp["vereq_index"] != 0:
            return False
        raw_top = pd.read_excel(path, header=None, nrows=18)
        hdr = ingest._find_header_row(raw_top)
        cols = [str(c) for c in pd.read_excel(path, header=hdr, nrows=2).columns]
    else:
        cols = [str(c) for c in ingest._read_csv_table(path).columns]
    return auto_columns(cols) == sp["sutunlar"]


# ------------------------------------------------------------------------------------------------ hesabat
def as_rows(rep: dict[str, Any]) -> list[dict[str, str]]:
    """"Dataset keyfiyyəti" vərəqi üçün düz cədvəl: bina, mövzu, səviyyə, mətn, nə etməli."""
    rows = [{"bina": "—", "movzu": "Fayl", "seviyye": OK, "metn": f"{rep['fayl']} ({rep.get('olcu_kb', 0)} KB), sha1 {rep.get('sha1', '')[:12]}", "ne_etmeli": ""}]
    for v in rep.get("vereqler", []):
        rows.append({"bina": "—", "movzu": "Vərəq", "seviyye": OK if v["istifade"] == "bəli" else WARN,
                     "metn": f"«{v['vereq']}»: {v['setir']} sətir" + (f", başlıq {v['basliq_setri']}-ci sətirdə" if v['basliq_setri'] else "") + f", istifadə: {v['istifade']}", "ne_etmeli": ""})
    for i in rep.get("umumi", []):
        rows.append({"bina": "—", **i})
    for b in rep.get("binalar", []):
        sp, st = b["spec"], b["stats"]
        m = sp["sutunlar"]
        rows.append({"bina": sp["ad"], "movzu": "Sütunlar", "seviyye": OK,
                     "metn": "; ".join(f"{ROLE_AZ[r]} ← «{m[r]}»" for r in ROLES if m.get(r)), "ne_etmeli": ""})
        if "baslangic" in st:
            rows.append({"bina": sp["ad"], "movzu": "Dövr", "seviyye": OK,
                         "metn": f"{st['baslangic']} – {st['son']} ({st['gun']} gün, {st['setir']} sətir, addım {st['addim_deq']:g} dəq, illər {', '.join(map(str, st['iller']))})",
                         "ne_etmeli": ""})
            rows.append({"bina": sp["ad"], "movzu": "Vahid", "seviyye": OK,
                         "metn": f"{st['kwh_vahid']}·s ({sp['vahid_menbe']}); median {st['kwh_median']} kVt·s/saat, cəmi {_n(st['kwh_cemi'])} kVt·s (kVt·s-ə çevrilmiş)", "ne_etmeli": ""})
            rows.append({"bina": sp["ad"], "movzu": "Boşluq/dublikat/DST", "seviyye": OK if not (st["catismayan_saat"] or st["dublikat"] or st["dst"] != "yoxdur") else WARN,
                         "metn": f"çatışmayan saat {st['catismayan_saat']}, dublikat {st['dublikat']}, DST: {st['dst'] if isinstance(st['dst'], str) else '; '.join(st['dst'])}",
                         "ne_etmeli": ""})
        for i in st.get("items", []):
            rows.append({"bina": sp["ad"], **i})
        for d in st.get("temp_f_dovrler") or []:  # T31b-3: avtomatik °F → °C çevrilən dövrlər
            rows.append({"bina": sp["ad"], "movzu": "°F dövrü", "seviyye": INFO,
                         "metn": f"{d['baslangic']} – {d['son']}: {d['saat']} saat temperatur °F idi — °C-yə çevrildi", "ne_etmeli": ""})
        for d in st.get("sayqac_dovrler") or []:  # T31b-5b/5c
            rows.append({"bina": sp["ad"], "movzu": "Sayğac xətası dövrü", "seviyye": INFO,
                         "metn": f"{d['baslangic']} – {d['son']}: {d['saat']:g} saat, {d['nov']} — düzəldildi", "ne_etmeli": ""})
        dov = st.get("sifir_dovrler") or []  # T31b: dövrlər (başlanğıc, son, saat) — status-a təsir etmir
        for d in dov[:SIFIR_ROWS_MAX]:
            rows.append({"bina": sp["ad"], "movzu": "Sıfır/mənfi dövr", "seviyye": INFO,
                         "metn": f"{d['baslangic']} – {d['son']}: {d['saat']:g} saat, {d['nov']} ({d['setir']} sətir) — boşluq kimi", "ne_etmeli": ""})
        if len(dov) > SIFIR_ROWS_MAX:
            rows.append({"bina": sp["ad"], "movzu": "Sıfır/mənfi dövr", "seviyye": INFO,
                         "metn": f"… və daha {len(dov) - SIFIR_ROWS_MAX} dövr (tam siyahı dataset_yoxlama.json-da)", "ne_etmeli": ""})
    return rows


def to_markdown(rep: dict[str, Any]) -> str:
    lines = [f"# Dataset ön yoxlaması — {rep['fayl']}", "", f"**Status: {rep.get('status')}** · bina sayı: {len(rep.get('binalar', []))}"
             + (f" · xəritə: {rep['xerite']['menbe']} (`{Path(rep['xerite']['fayl']).name}`)" if rep.get("xerite") else ""), "",
             "| Bina | Mövzu | Səviyyə | Nə tapıldı | Nə etməli |", "|---|---|---|---|---|"]
    for r in as_rows(rep):
        cells = [str(r.get(k, "")).replace("|", "/").replace("\n", " ") for k in ("bina", "movzu", "seviyye", "metn", "ne_etmeli")]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def to_json(rep: dict[str, Any]) -> str:
    def conv(o: Any) -> Any:
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, pd.Timestamp):
            return o.isoformat()
        return str(o)
    return json.dumps(rep, ensure_ascii=False, indent=2, default=conv)
