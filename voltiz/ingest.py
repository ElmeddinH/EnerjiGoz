"""Universal enerji sayğacı və bina metadata oxuyucusu (.xlsx / .csv)."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
import io
import logging
import os
from pathlib import Path
import re
from typing import Any
import unicodedata

import numpy as np
import pandas as pd

CANONICAL_EQUIP = [
    ("chiller_vrf", "Mərkəzi çiller və VRF soyutma", 0.326),
    ("ahu_vav", "AHU ventilyasiyası və VAV", 0.218),
    ("boiler_pumps", "Mərkəzi isitmə: qazanxana və nasoslar", 0.143),
    ("heaters_plugs", "Fərdi elektrik qızdırıcıları və rozetkalar", 0.125),
    ("lighting_it", "İşıqlandırma, liftlər və İT avadanlıqları", 0.103),
    ("server_ac", "Server otağının dəqiq kondisionerləri", 0.085),
]

_LOG = logging.getLogger("voltiz")

DEFAULT_SHARES = {k: v for k, _, v in CANONICAL_EQUIP}
EQUIP_LABELS = {k: lbl for k, lbl, _ in CANONICAL_EQUIP}


@dataclass
class BuildingDataset:
    df: pd.DataFrame
    building_name: str = "A binası"
    area_m2: float = 18600.0
    floors: int = 12
    rooms_per_floor: int = 55
    staff_capacity: int = 1600
    equip_shares: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_SHARES))
    equip_source: str = "standart inzibati bina profili"
    source_filename: str = ""
    data_warnings: list[dict[str, str]] = field(default_factory=list)
    # M3: otaq sayı real verilib (fayl metadatası və ya defoltdan fərqli arqument); False → 12×55 = 660 yalnız 3D üçün şərtidir,
    # sübut mətnində «otaq başına … (660 otaq)» yazılmır (engine.run_forensics_eg)
    rooms_given: bool = False
    # T32 Q4: sahə real verilib (arqument və ya fayl metadatası); False → area_m2 yalnız 3D üçün şərti dəyərdir,
    # kVt·s/m² (EUI) ondan hesablanmır — hesabatlarda «—»
    area_given: bool = True


def name_from_file(path: Any) -> str:
    """T32 Q4: bina adı fayl adından — uzantısız, «_» → boşluq («C_binasi_2026» → «C binasi 2026»)."""
    return " ".join(Path(str(path)).stem.replace("_", " ").split()) or "Bina"


def norm_text(value: Any) -> str:
    """Mətn müqayisəsi üçün: NFKD → birləşdirici işarələr atılır → casefold → boşluqlar sıxılır.

    "İş günü", "İŞ GÜNÜ", " iş  günü " → "is gunu". Python-da "İ".lower() "i̇" (i + U+0307) verir,
    ona görə sadə .lower() Azərbaycan böyük hərfləri ilə uyğun gəlmir (VEZIYYET P12).
    """
    return " ".join(_strip_marks(value).casefold().split())


def _strip_marks(value: Any) -> str:
    """NFKD → birləşdirici işarələr atılır ("ş" → "s", "İ" → "I"); registr və boşluqlar toxunulmur."""
    t = unicodedata.normalize("NFKD", str(value))
    return "".join(ch for ch in t if not unicodedata.combining(ch))


# Dəyər iş gününü bildirir (norm_text-dən keçmiş formada); qalan hər şey (qeyri-iş, bayram, …) — qeyri-iş
WORKDAY_VALUES = frozenset(norm_text(v) for v in ("iş günü", "workday", "working", "true", "1", "yes", "bəli"))
WARN_WORKDAY_CALENDAR = "İş günü məlumatı datada tapılmadı — təqvimdən götürüldü"
WARN_OCC_MISSING = "İnsan sayı sütunu tapılmadı — baza modeli yalnız temperatur və iş rejimi ilə qurulub"


class DatasetError(ValueError):
    """İstifadəçiyə göstərilən, aydın Azərbaycanca mesajlı dataset xətası (çökmə yox)."""


# Sütun adı nümunələri (regex, KİÇİK hərflə; _match_col sütun adını norm_text-dən keçirir)
COL_PATTERNS: dict[str, list[str]] = {
    "ts": [r"^ts$", r"^timestamp$", r"^datetime$"],
    "date": [r"^tarix", r"^date$", r"gün.*tarix"],
    "hour": [r"^saat$", r"^hour$", r"^h$"],
    "kwh": [r"elektrik.*sərfiyyat", r"sərfiyyat", r"serfiyyat", r"istehlak", r"kwh", r"kvt", r"electric", r"energy", r"power",
            r"enerji", r"aktiv"],  # T19: «Aktiv enerji (Vt·saat)»; reaktiv sütunlar _match_kwh_col-da çıxarılır
    "temp": [r"temperatur", r"^temp", r"temp_", r"hava.*°c", r"outdoor"],
    "occ": [r"işçi.*say", r"istifadəçi.*say", r"insan", r"^occ", r"people"],
    "work": [r"iş\s*/\s*qeyri-iş", r"^daytype", r"^day[\s_-]*type", r"workday", r"^work", r"is_work", r"gün\s*tipi", r"^iş\s*günü"],
}


def _match_col(cols: list[str], patterns: list[str]) -> str | None:
    # Nümunələrdən yalnız diakritik atılır ("gün\s*tipi" → "gun\s*tipi"); casefold YOX — o, regex siniflərini
    # pozur (\S → \s, \D → \d, \W → \w). Nümunələr kiçik hərflə yazılmalıdır (test_ingest_norm yoxlayır).
    pats = [_strip_marks(pat) for pat in patterns]
    for c in cols:
        low = norm_text(c)
        for pat in pats:
            if re.search(pat, low):
                return c
    return None


def _match_work_col(cols: list[str]) -> str | None:
    """T19: iş GÜNÜ sütunu. «İş / qeyri-iş saatı» da eyni nümunəyə uyur — sütun ardıcıllığı dəyişəndə (saatı əvvəl gəlsə)
    o seçilirdi, dəyərləri ("İş saatı") iş günü kimi tanınmır → hamısı qeyri-iş → səssizcə təqvim. Saat/hour sütunları
    iş günü sayılmır (yalnız onlar varsa — əvvəlki kimi təqvim). A/B-də ilk namizəd onsuz da «günü»dür — nəticə dəyişmir."""
    day_cols = [c for c in cols if not re.search(r"saat|hour", norm_text(c))]
    return _match_col(day_cols, COL_PATTERNS["work"])


# Açıq enerji/sərfiyyat adları (birinci pillə). «Güc (kVt)», «Power (kW)» kimi güc sütunları buraya uymur — onlar yalnız
# başqa namizəd yoxdursa (köhnə nümunələrlə) seçilir və geniş formatda ayrıca bina sayılmır (precheck).
KWH_STRONG = [r"elektrik.*sərfiyyat", r"elektrik.*serfiyyat", r"sərfiyyat", r"serfiyyat", r"istehlak", r"consumption", r"aktiv", r"active", r"kwh", r"\bwh\b",
              r"vt\s*[·.\-]?\s*saat", r"enerji", r"energy"]
_REACTIVE = re.compile(r"reakt|reactive|kvar|\bvar\b|cos\s*phi|cosφ")


def _match_kwh_col(cols: list[str]) -> str | None:
    """T19: aktiv sərfiyyat sütunu. Reaktiv enerji (kVAr·s) "enerji/energy" nümunəsinə uyur və əvvəl gəlsə seçilirdi.
    Əvvəl açıq aktiv/sərfiyyat adları, sonra qalan nümunələr; reaktiv sütunlar heç vaxt (A/B-də bir sütun var — dəyişmir)."""
    act = [c for c in cols if not _REACTIVE.search(norm_text(c))]
    return _match_col(act, KWH_STRONG) or _match_col(act, COL_PATTERNS["kwh"])


def kwh_unit_from_name(name: str) -> str | None:
    """T19: sütun adından vahid — "kVt"/"MVt"/"Vt" və ya None (adda vahid yoxdur)."""
    n = norm_text(name)
    if re.search(r"kvt|kwh|\bkw\b|kilovat", n):
        return "kVt"
    if re.search(r"mvt|mwh|\bmw\b|megavat", n):
        return "MVt"
    if re.search(r"\(\s*vt|\bvt\b|vt\s*[·.\-]?\s*saat|\bwh\b|\(\s*w\s*\)|\bvat\b|\bwatt", n):
        return "Vt"
    return None


KWH_UNIT_FACTOR = {"kVt": 1.0, "Vt": 0.001, "MVt": 1000.0}


def _calendar_workdays(dates: pd.Series) -> tuple[np.ndarray, int, int]:
    """Təqvim ehtiyatı: B.e.–Cümə; `data/teqvim/bayramlar.csv` varsa bayramlar qeyri-iş, köçürülmüş iş günləri iş (T19).
    (iş günü massivi, qeyri-iş edilən həftəiçi gün sayı, iş edilən həftəsonu gün sayı)."""
    from . import teqvim  # dövri import yoxdur; lazım olanda yüklənir
    return teqvim.calendar_flags(dates)


def _extract_excel_metadata(raw_top: pd.DataFrame) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    for r in range(min(10, len(raw_top))):
        row_vals = [str(v).strip() for v in raw_top.iloc[r].tolist() if pd.notna(v)]
        for idx, cell in enumerate(row_vals):
            low = cell.lower()
            nxt = row_vals[idx + 1] if idx + 1 < len(row_vals) else ""
            if "obyektin adı" in low and nxt:
                meta["building_name"] = nxt.split("—")[0].strip() or nxt
            elif "sahəsi" in low and nxt:
                nums = re.findall(r"[\d]+(?:[.,]\d+)?", nxt.replace(" ", ""))
                if nums:
                    meta["area_m2"] = float(nums[0].replace(",", "."))
            elif "işçi sayı" in low and nxt:
                nums = re.findall(r"\d+", nxt.replace(" ", ""))
                if nums:
                    meta["staff_capacity"] = int(nums[0])
            # T34: 3D bina üçün (xam mətn; yoxlama/sıxma bina_qur.sanitize_params-dadır)
            elif ("otaq" in low or "rooms" in low) and nxt:
                per_floor = "mərtəbə" in low or "/" in low or "floor" in low
                meta["rooms_per_floor" if per_floor else "rooms_total"] = nxt
            elif ("mərtəbə" in low or "floors" in low) and nxt:
                meta["floors"] = nxt
    return meta


def read_building_meta(path: str | Path) -> dict[str, Any]:
    """Faylın üst sətirlərindəki metadata (ad, sahə, mərtəbə, otaq) — yalnız Excel; xəta olsa boş dict."""
    p = Path(path)
    if p.suffix.lower() not in (".xlsx", ".xls"):
        return {}
    try:
        return _extract_excel_metadata(pd.read_excel(p, header=None, nrows=18))
    except Exception:  # noqa: BLE001 — metadata məcburi deyil; əsas oxunuş xətanı özü bildirir
        return {}


def _find_header_row(raw: pd.DataFrame) -> int:
    # T21 BUG-3: .lower() "TARİX"-i "tari̇x" (i + U+0307) edirdi → başlıq tapılmırdı; norm_text (NFKD + casefold, P12)
    for i in range(min(20, len(raw))):
        first = norm_text(raw.iloc[i, 0])
        row_join = " | ".join(norm_text(v) for v in raw.iloc[i].tolist() if pd.notna(v))
        if first in ("tarix", "date", "ts", "timestamp", "vaxt") or ("tarix" in row_join and "saat" in row_join):
            return i
    return 0


def _decode(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_csv_table(p: Path) -> pd.DataFrame:
    """T9: CSV — başlıq sətri (ilk 40 sətirdə tarix/vaxt + sərfiyyat sütunu olan sətir), ayırıcı (; , tab) və
    onluq vergül avtomatik tapılır. Tapılmasa — köhnə davranış (başlıq 1-ci sətir, ","). Üstdəki metadata atılır."""
    text = _decode(p)
    lines = text.splitlines()
    hdr, sep = None, ","
    for i, line in enumerate(lines[:40]):
        for cand in (";", ",", "\t"):
            if cand not in line:
                continue
            cells = next(csv.reader([line], delimiter=cand))
            if len(cells) >= 3 and (_match_col(cells, COL_PATTERNS["date"]) or _match_col(cells, COL_PATTERNS["ts"])) \
                    and _match_col(cells, COL_PATTERNS["kwh"]):
                hdr, sep = i, cand
                break
        if hdr is not None:
            break
    if hdr is None:
        hdr = 0
    sample = "\n".join(lines[hdr + 1:hdr + 50])
    decimal = "," if sep != "," and re.search(r"\d,\d", sample) else "."
    try:
        return pd.read_csv(io.StringIO(text), sep=sep, skiprows=hdr, decimal=decimal)
    except (pd.errors.ParserError, ValueError) as exc:
        raise DatasetError(f"CSV faylı oxunmadı ({p.name}): cədvəl formatı tanınmadı — {exc}") from exc


def _to_num(s: pd.Series) -> pd.Series:
    """Rəqəm sütunu; mətn kimi gəlibsə (məs. dırnaq içində "12,5") onluq vergül və boşluqlar düzəldilir."""
    x = pd.to_numeric(s, errors="coerce")
    if not pd.api.types.is_numeric_dtype(s) and x.isna().mean() > 0.5:
        t = s.astype(str).str.replace("\u00a0", "", regex=False).str.replace(" ", "", regex=False).str.replace(",", ".", regex=False)
        x = pd.to_numeric(t, errors="coerce")
    return x


def _gap_warning(ts: pd.Series) -> dict[str, str] | None:
    """T9: saatlıq sırada çatışmayan saatlar (boşluq) — xəbərdarlıq, təhlil davam edir."""
    g = _gap_runs(ts)
    if g is None:
        return None
    missing, runs = g
    s0, s1, n = max(runs, key=lambda r: r[2])
    more = f"; cəmi {len(runs)} boşluq" if len(runs) > 1 else ""
    return {"code": "DATA_GAP", "text": f"Datada {len(missing)} saat çatışmır (ən uzun boşluq: {s0:%d.%m.%Y %H:%M} – {s1:%d.%m.%Y %H:%M}, "
                                        f"{n} saat{more}) — bu saatlar təhlilə daxil edilmədi"}


def _gap_runs(ts: pd.Series) -> tuple[pd.DatetimeIndex, list[tuple[pd.Timestamp, pd.Timestamp, int]]] | None:
    """Çatışmayan saatlar və ardıcıl blokları [(başlanğıc, son, saat)]; boşluq yoxdursa None."""
    full = pd.date_range(ts.min(), ts.max(), freq="h")
    missing = full.difference(pd.DatetimeIndex(ts))
    if len(missing) == 0:
        return None
    runs: list[tuple[pd.Timestamp, pd.Timestamp, int]] = []
    start = prev = missing[0]
    for t in missing[1:]:
        if t - prev != pd.Timedelta(hours=1):
            runs.append((start, prev, int((prev - start) / pd.Timedelta(hours=1)) + 1))
            start = t
        prev = t
    runs.append((start, prev, int((prev - start) / pd.Timedelta(hours=1)) + 1))
    return missing, runs


# T21 BUG-1: TƏK tarix parseri (ingest, precheck, dataset_yoxla hamısı bunu çağırır). Format nümunə dəyərlərdən regex ilə
# aşkarlanır və AÇIQ qurulur: GG.AA.İİİİ / GG/AA/İİİİ / GG-AA-İİİİ [SS:DD[:ss]] → gün birinci; İİİİ-AA-GG → ISO.
# ISO dayfirst=True ilə parse edilmir (dateutil "2025-01-05"-i 1 may oxuya bilər). Tanınmayan → format="mixed" + xəbərdarlıq.
_RE_DMY = re.compile(r"^(\d{1,2})([./-])(\d{1,2})\2(\d{4})(?:[ T]+(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?$")
_RE_YMD = re.compile(r"^(\d{4})([./-])(\d{1,2})\2(\d{1,2})(?:[ T]+(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?$")
DATE_FMT_LABEL = {"datetime": "tarix-vaxt tipi (Excel)", "dmy": "GG.AA.İİİİ (gün birinci)", "iso": "İİİİ-AA-GG (ISO)",
                  "mdy": "AA/GG/İİİİ (ay birinci)", "mixed": "tanınmadı (avtomatik)"}
WARN_DATE_MIXED = ("Tarix formatı tanınmadı (nə GG.AA.İİİİ, nə İİİİ-AA-GG) — avtomatik oxundu; gün/ay yerləri qarışa bilər, "
                   "nəticəni yoxla və ya tarixi GG.AA.İİİİ / İİİİ-AA-GG formatında ver")
# T22: əl ilə override — TESLIM.bat / cli.py / dataset_yoxla.py --tarix-formati auto|dmy|mdy|iso (mühit dəyişəni ilə ötürülür,
# ki ön yoxlama, kanonik CSV və ingest eyni qaydanı görsün). auto = T21 davranışı.
DATE_FORMAT_ENV = "VOLTIZ_TARIX_FORMATI"
DATE_FORMATS = ("auto", "dmy", "mdy", "iso")
_FMT_RX = {"dmy": _RE_DMY, "mdy": _RE_DMY, "iso": _RE_YMD}


def date_format_setting(fmt: str | None = None) -> str:
    """Aktiv tarix formatı: arqument, yoxsa VOLTIZ_TARIX_FORMATI, yoxsa "auto"."""
    f = (fmt or os.environ.get(DATE_FORMAT_ENV) or "auto").strip().lower()
    if f not in DATE_FORMATS:
        raise DatasetError(f"Tarix formatı «{f}» tanınmır — mümkün dəyərlər: {', '.join(DATE_FORMATS)}")
    return f


def _explicit(s: pd.Series, vals: pd.Series, g: pd.DataFrame, key: str, errors: str) -> pd.Series:
    if key == "dmy":
        y, mo, d = g[3], g[2], g[0]
    elif key == "mdy":
        y, mo, d = g[3], g[0], g[2]
    else:
        y, mo, d = g[0], g[2], g[3]
    hh, mi, se = g[4].fillna("0"), g[5].fillna("0"), g[6].fillna("0")
    iso = (y + "-" + mo.str.zfill(2) + "-" + d.str.zfill(2) + " " + hh.str.zfill(2) + ":" + mi.str.zfill(2) + ":" + se.str.zfill(2))
    return pd.to_datetime(iso, format="%Y-%m-%d %H:%M:%S", errors=errors).reindex(s.index)


def parse_datetimes(s: pd.Series, errors: str = "raise", fmt: str | None = None) -> tuple[pd.Series, str, str | None]:
    """Tarix(-vaxt) sütunu → (Timestamp seriyası, format açarı, xəbərdarlıq|None). Format açarı: datetime / dmy / mdy / iso / mixed.

    auto: boş olmayan dəyərlərin hamısı bir regex-ə uyğundursa — açıq format (hər sətir regex qruplarından ISO mətnə yığılır,
    sonra "%Y-%m-%d %H:%M:%S" ilə; mümkün olmayan tarix → errors qaydası). Əks halda — format="mixed" (çoxluq GG.AA
    olsa dayfirst=True) və xəbərdarlıq. dmy / mdy / iso (T22, əl ilə): həmin format məcburidir; uyğun gəlməyən sətir → NaT +
    xəbərdarlıq. Excel tarix-vaxt tipi heç vaxt yenidən parse edilmir."""
    fmt = date_format_setting(fmt)
    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.Series(s), "datetime", None
    txt = s.astype(str).str.strip()
    filled = s.notna() & (txt != "") & (txt.str.lower() != "nan") & (txt.str.lower() != "nat")
    vals = txt[filled]
    if fmt != "auto":
        g = vals.str.extract(_FMT_RX[fmt])
        bad = int(g[0].isna().sum())
        warn = (f"{bad} sətir seçilmiş tarix formatına ({DATE_FMT_LABEL[fmt]}, --tarix-formati {fmt}) uyğun gəlmir — oxunmadı"
                if bad else None)
        return _explicit(s, vals, g, fmt, "coerce" if bad else errors), fmt, warn
    for key, rx in (("dmy", _RE_DMY), ("iso", _RE_YMD)):
        g = vals.str.extract(rx)
        if len(vals) and g[0].notna().all():
            return _explicit(s, vals, g, key, errors), key, None
    dayfirst = bool(len(vals)) and float(vals.str.match(_RE_DMY).mean()) > 0.5
    out = pd.to_datetime(s.where(filled), dayfirst=dayfirst, format="mixed", errors=errors)
    return pd.Series(out, index=s.index), "mixed", WARN_DATE_MIXED


def date_order_problem(ts: pd.Series) -> str | None:
    """Qoruyucu: fayl sırası ilə zaman sırası uyğun gəlmirsə (gün/ay qarışması izi) — mətn, əks halda None.

    Fayl sırasında addımlar: >1% mənfi və ya 1 gündən uzun sıçrayış (GG.AA ↔ AA.GG qarışanda ayda ≈12 sıçrayış olur,
    mənfi addım isə yalnız ≈0.3% — ona görə sıçrayışlar da sayılır), və ya median addım 60 dəqiqəni bölən ölçü deyil
    (60 / 30 / 15 / … dəq). Tərs sıralı fayl (yenidən köhnəyə) normal sayılır."""
    t = pd.Series(ts).dropna()
    t = t[~t.duplicated()]
    if len(t) < 3:
        return None
    d = t.diff().dropna()
    if float((d < pd.Timedelta(0)).mean()) > 0.5:  # tərs sıra
        d = -d
    n = len(d)
    neg = int((d < pd.Timedelta(0)).sum())
    jump = int((d > pd.Timedelta(days=1)).sum())
    med = float(d[d > pd.Timedelta(0)].median() / pd.Timedelta(minutes=1)) if (d > pd.Timedelta(0)).any() else 0.0
    bad_share = (neg + jump) / n
    med_ok = med > 0 and med <= 60 and abs(60 / med - round(60 / med)) < 1e-6
    if bad_share <= 0.01 and med_ok:
        return None
    return (f"fayl sırası ilə zaman sırası uyğun gəlmir: {neg} mənfi addım, {jump} sıçrayış (> 1 gün) — addımların "
            f"{bad_share:.1%}-i; median addım {med:.0f} dəq")


def _parse_dates(s: pd.Series) -> pd.Series:
    return parse_datetimes(s)[0].dt.normalize()


def hour_offsets(s: pd.Series) -> tuple[pd.Series, str | None]:
    """Saat sütunu → gün başından ofset (dəqiqə dəqiqliyi ilə) + xəbərdarlıq|None. T31b-0: 24:00 səssiz 23:00-a sıxılmır.
    Saatlar çoxluğu {1..24}-dür (0 yoxdur) → «saatın sonu» konvensiyası: hamısından 1 saat çıxılır (24:00 → həmin gün 23:00).
    Yalnız bəzi sətirlərdə 24:00 (0 da var) → növbəti günün 00:00. Ön yoxlama və ingest eyni funksiyanı işlədir."""
    if pd.api.types.is_numeric_dtype(s):
        hh = pd.to_numeric(s, errors="coerce").astype(float)
        mm = pd.Series(0.0, index=s.index)
    else:
        parts = s.astype(str).str.strip().str.split(" ").str[-1].str.split(":")
        hh = pd.to_numeric(parts.str[0], errors="coerce")
        mm = pd.to_numeric(parts.str[1], errors="coerce").fillna(0)
    whole = hh.dropna()
    n24 = int((whole >= 24).sum())
    warn = None
    if n24 and whole.min() >= 1:
        hh = hh - 1
        warn = ("Saat sütunu 1–24 aralığındadır (0 yoxdur) — «saatın sonu» qəbul edildi: bütün saatlardan 1 saat çıxıldı "
                f"(24:00 → həmin gün 23:00; {n24} sətir)")
    elif n24:
        warn = f"{n24} sətirdə saat 24:00 — növbəti günün 00:00 kimi oxundu"
    return pd.to_timedelta(hh, unit="h") + pd.to_timedelta(mm, unit="m"), warn


def _t31b_warnings(tr: dict[str, Any]) -> list[dict[str, str]]:
    """T31b: deyer_yoxla.transform nəticəsi → data_warnings. «flag» olanlar bloklayır (deyer_yoxla.BLOCKING; cli exit 2)."""
    from . import deyer_yoxla
    out: list[dict[str, str]] = []
    if tr["kumulyativ"]:
        out.append({"code": "CUMULATIVE_SUSPECT", "flag": "--kumulyativ", "text": deyer_yoxla.msg_cum(tr["kumulyativ"])})
    if tr["kumulyativ_cevrildi"]:
        out.append({"code": "CUMULATIVE_DIFF", "text": deyer_yoxla.msg_cum_done(tr["kumulyativ_cevrildi"])})
    if tr["mvt"] is not None:
        out.append({"code": "KWH_UNIT_SUSPECT", "flag": "--vahid mvts", "alt": "--vahid kvts", "text": deyer_yoxla.msg_mvt(tr["mvt"])})
    if tr["temp_f"]:  # avtomatik çevrilib — bloklamır
        out.append({"code": "TEMP_F_CONVERTED", "text": deyer_yoxla.msg_temp_f(tr["temp_f"]) + " (söndürmək: --temperatur-vahidi c)"})
    elif tr["temp_cevrildi"]:
        out.append({"code": "TEMP_CONVERTED", "text": "Temperatur °F → °C çevrildi (--temperatur-vahidi f)"})
    if tr["sifir"]:
        out.append({"code": "ZERO_NEG", "text": deyer_yoxla.msg_sifir(tr["sifir"])})
    if tr.get("sayqac"):
        out.append({"code": "METER_FIX", "text": deyer_yoxla.msg_sayqac(tr["sayqac"])})
    for t in deyer_yoxla.msg_period(tr["dovr_gun"]):
        out.append({"code": "PERIOD_SHORT", "text": t})
    return out


def parse_equipment_shares(path: str | Path) -> dict[str, float] | None:
    p = Path(path)
    if not p.exists():
        return None
    raw = pd.read_excel(p, header=None)
    shares: dict[str, float] = {}
    for _, row in raw.iterrows():
        vals = [v for v in row.tolist() if pd.notna(v)]
        if len(vals) < 2:
            continue
        name = str(vals[0]).strip().lower()
        if "cəmi" in name or "avadanlıq qrupu" in name or "mənbə" in name:
            continue
        num = pd.to_numeric(vals[1], errors="coerce")
        if pd.isna(num) or float(num) <= 0:
            continue
        if "çiller" in name or "vrf" in name or "soyut" in name:
            shares["chiller_vrf"] = float(num)
        elif "ahu" in name or "ventilyasiya" in name or "vav" in name:
            shares["ahu_vav"] = float(num)
        elif "qazanxana" in name or "mərkəzi isit" in name or "nasos" in name:
            shares["boiler_pumps"] = float(num)
        elif "fərdi" in name or "rozetka" in name or "qızdırıcı" in name:
            shares["heaters_plugs"] = float(num)
        elif "işıq" in name or "lift" in name:
            shares["lighting_it"] = float(num)
        elif "server" in name:
            shares["server_ac"] = float(num)
    tot = sum(shares.values())
    if len(shares) >= 4 and tot > 0:
        out = {k: shares.get(k, 0.0) / tot for k, _, _ in CANONICAL_EQUIP}
        s2 = sum(out.values())
        return {k: v / s2 for k, v in out.items()}
    return None


def load_building_dataset(
    path: str | Path,
    equipment_path: str | Path | None = None,
    building_name: str | None = None,
    area_m2: float | None = None,
    floors: int = 12,
    rooms_per_floor: int = 55,
    transforms: bool = True,
) -> BuildingDataset:
    """transforms=False (T31b): T31b flag-ları və dəyər yoxlamaları tətbiq edilmir — teslim kanonik CSV-ni (ön yoxlama artıq
    çevirib) belə oxuyur, ki iki dəfə çevrilməsin."""
    from . import deyer_yoxla  # dövri import yoxdur
    try:
        ov = deyer_yoxla.settings() if transforms else dict(deyer_yoxla.OFF)
    except ValueError as exc:
        raise DatasetError(str(exc)) from exc
    p = Path(path)
    meta: dict[str, Any] = {}
    if p.suffix.lower() in (".xlsx", ".xls"):
        raw_top = pd.read_excel(p, header=None, nrows=18)
        meta = _extract_excel_metadata(raw_top)
        hdr = _find_header_row(raw_top)
        df_raw = pd.read_excel(p, header=hdr)
    else:
        df_raw = _read_csv_table(p)

    cols = list(map(str, df_raw.columns))
    df_raw.columns = cols

    ts_col = _match_col(cols, COL_PATTERNS["ts"])
    date_col = _match_col(cols, COL_PATTERNS["date"])
    hour_col = _match_col(cols, COL_PATTERNS["hour"])
    kwh_col = _match_kwh_col(cols)
    temp_col = _match_col(cols, COL_PATTERNS["temp"])
    occ_col = _match_col(cols, COL_PATTERNS["occ"])
    work_col = _match_work_col(cols)

    shown = ", ".join(f"«{c.strip()}»" for c in cols[:12]) + (" …" if len(cols) > 12 else "")
    if kwh_col is None:
        raise DatasetError("Elektrik sərfiyyatı sütunu tapılmadı (kVt·saat). Gözlənilən adlar: «Elektrik enerjisi sərfiyyatı (kVt·saat)», "
                           f"«Sərfiyyat», «kWh». Faylda olan sütunlar: {shown}")
    if temp_col is None:
        raise DatasetError("Xarici temperatur sütunu tapılmadı. Baza modeli isitmə və soyutmanın havadan asılılığını hesablamaq üçün "
                           "saatlıq xarici temperatur tələb edir — onsuz israfı ayırmaq olmur. Gözlənilən adlar: «Xarici temperatur (°C)», "
                           f"«Temperatur», «Temp». Faylda olan sütunlar: {shown}")

    hour_warn = None
    if ts_col is not None and (date_col is None or hour_col is None):
        ts_full, _date_fmt, date_warn = parse_datetimes(df_raw[ts_col])
        ts = ts_full.dt.floor("h")
        dates = ts.dt.normalize()
        hours = ts.dt.hour.astype(int)
    else:
        if date_col is None or hour_col is None:
            raise DatasetError(f"Tarix və ya Saat sütunu tapılmadı. Gözlənilən adlar: «Tarix» + «Saat» və ya «Timestamp». "
                               f"Faylda olan sütunlar: {shown}")
        d_full, _date_fmt, date_warn = parse_datetimes(df_raw[date_col])
        off, hour_warn = hour_offsets(df_raw[hour_col])
        ts_full = d_full.dt.normalize() + off
        ts = ts_full.dt.floor("h")
        dates = ts.dt.normalize()
        hours = ts.dt.hour.astype(int)
    ts_fine = ts_full

    kwh = _to_num(df_raw[kwh_col])
    unit = kwh_unit_from_name(kwh_col)
    if ov["vahid"]:  # T31b: --vahid addan üstündür
        unit = deyer_yoxla.VAHID_KEY[ov["vahid"]]
    if unit in ("Vt", "MVt"):  # T19: adda Vt·s/MVt·s yazılıbsa kVt·s-ə çevrilir (əvvəl 1000× səhv oxunurdu)
        kwh = kwh * KWH_UNIT_FACTOR[unit]
    temp = _to_num(df_raw[temp_col])
    occ = _to_num(df_raw[occ_col]).fillna(0.0) if occ_col else pd.Series(0.0, index=df_raw.index)
    tr = None
    if transforms:  # T31b: ön yoxlama ilə eyni funksiya (deyer_yoxla.transform)
        kwh, temp, tr = deyer_yoxla.transform(ts_fine, kwh, temp, temp_col, ov)

    calendar_work, n_hol, n_moved = _calendar_workdays(dates)
    data_warnings: list[dict[str, str]] = []
    if date_warn:  # T21 BUG-1: tanınmayan tarix formatı səssiz keçmir
        data_warnings.append({"code": "DATE_FORMAT", "text": date_warn})
        _LOG.warning("%s: %s", p.name, date_warn)
    if hour_warn:  # T31b-0
        data_warnings.append({"code": "HOUR_24", "text": hour_warn})
    order_prob = date_order_problem(ts_full)
    if order_prob:
        data_warnings.append({"code": "DATE_ORDER", "text": f"Tarix formatı qeyri-müəyyən: {order_prob} — gün/ay yerləri qarışmış ola bilər"})
        _LOG.warning("%s: tarix sırası: %s", p.name, order_prob)
    if unit in ("Vt", "MVt"):
        data_warnings.append({"code": "UNIT_CONVERTED", "text": f"Sərfiyyat sütunu «{kwh_col.strip()}» {unit}·saat-dadır — kVt·saat-a çevrildi (×{KWH_UNIT_FACTOR[unit]:g})"
                              + (f" (--vahid {ov['vahid']})" if ov["vahid"] else "")})
    if tr is not None:
        data_warnings += _t31b_warnings(tr)
    if occ_col is None:
        _LOG.warning("insan sayı sütunu tapılmadı — 0 qəbul edildi: %s", p.name)
        data_warnings.append({"code": "OCC_MISSING", "text": WARN_OCC_MISSING})
    work = None
    if work_col is not None:
        w_raw = df_raw[work_col]
        if w_raw.dtype == bool:
            work = w_raw.to_numpy()
        else:
            w_str = w_raw.astype(str)
            norm_map = {v: norm_text(v) in WORKDAY_VALUES for v in w_str.unique()}
            work = w_str.map(norm_map).to_numpy(dtype=bool)
        # Qoruyucu: bütün saatlar eyni dəyərdədirsə, sütun məlumat vermir (P12: hamısı False idi)
        if len(np.unique(work)) < 2 and len(np.unique(calendar_work)) > 1:
            _LOG.warning("iş günü sütunu (%s) bütün saatlarda eyni dəyərdədir — təqvimdən götürüldü (B.e.–Cümə): %s",
                         work_col, p.name)
            work = None
    else:
        _LOG.warning("iş günü sütunu tapılmadı — təqvimdən götürüldü (B.e.–Cümə): %s", p.name)
    if work is None:
        work = calendar_work
        extra = [f"{n_hol} həftəiçi bayram/istirahət günü qeyri-iş"] if n_hol else []
        extra += [f"{n_moved} köçürülmüş iş günü (həftəsonu) iş"] if n_moved else []
        txt = WARN_WORKDAY_CALENDAR + (f" (bayram təqvimindən: {', '.join(extra)} sayıldı)" if extra else "")
        data_warnings.append({"code": "WORKDAY_CALENDAR", "text": txt})

    clean = pd.DataFrame({
        "ts": ts,
        "date": dates,
        "h": hours.astype(int),
        "kwh": kwh,
        "temp": temp,
        "occ": occ.astype(float),
        "work": np.asarray(work, dtype=bool),
    }).dropna(subset=["ts", "kwh", "temp"]).sort_values("ts")

    # T9: saatdan qısa interval (məs. 15 dəq) — saatlığa yığılır (kVt·s cəm, temperatur/insan orta). Əvvəl yalnız
    # hər saatın ilk sətri qalırdı (kVt·s 4 dəfə az). Saatlıq datada (A, B) bu blok işləmir.
    per_hour = clean.groupby("ts").size()
    if not per_hour.empty and float(per_hour.median()) >= 2:
        n_sub = int(round(float(per_hour.median())))
        partial = int((per_hour < n_sub).sum())
        clean = clean.groupby("ts", sort=True).agg(
            date=("date", "first"), h=("h", "first"), kwh=("kwh", "sum"), temp=("temp", "mean"), occ=("occ", "mean"), work=("work", "first"),
        ).reset_index()
        note = f"; {partial} saat natamamdır" if partial else ""
        data_warnings.append({"code": "INTERVAL_AGG", "text": f"{60 // n_sub} dəqiqəlik data saatlığa yığıldı: kVt·s cəmləndi, "
                                                              f"temperatur və insan sayı ortalandı{note}"})
        _LOG.warning("%s dəqiqəlik data saatlığa yığıldı: %s", 60 // n_sub, p.name)
    clean = clean.drop_duplicates(subset=["ts"]).reset_index(drop=True)

    if clean.empty:
        raise DatasetError("Datasetdə etibarlı saatlıq sətir tapılmadı (tarix, sərfiyyat və temperatur dəyərləri oxunmadı).")
    gap = _gap_warning(clean["ts"])
    if gap:
        data_warnings.append(gap)
        _LOG.warning("%s: %s", p.name, gap["text"])
        n_long = max(r[2] for r in _gap_runs(clean["ts"])[1])
        if transforms and n_long >= 24 * deyer_yoxla.GAP_ERR_DAYS:  # T31b: ≥ 21 gün — cli dayanır, flag ilə XƏBƏRDARLIQ
            if ov["bosluq"]:
                gap["text"] += " (≥ 21 gün — --boslugu-qebul-et ilə qəbul edildi)"
            else:
                data_warnings.append({"code": "DATA_GAP_LONG", "flag": "--boslugu-qebul-et",
                                      "text": f"Ən uzun boşluq {n_long} saatdır (≥ {deyer_yoxla.GAP_ERR_DAYS} gün) — baza modelini zəiflədir"})

    eq_shares = dict(DEFAULT_SHARES)
    eq_src = "standart inzibati bina profili (simulyasiya)"
    if equipment_path:
        parsed_eq = parse_equipment_shares(equipment_path)
        if parsed_eq:
            eq_shares = parsed_eq
            eq_src = f"alt-sayğac illik balansı ({Path(equipment_path).name})"

    b_name = building_name or meta.get("building_name") or name_from_file(p)  # T32 Q4: «A binası» defoltu yox
    area_given = bool(area_m2 and area_m2 > 0) or bool(meta.get("area_m2"))
    b_area = float(area_m2 if area_m2 and area_m2 > 0 else meta.get("area_m2", 18600.0))  # 18 600 — yalnız 3D üçün şərti
    b_staff = int(meta.get("staff_capacity", 1600))

    return BuildingDataset(
        df=clean,
        building_name=b_name,
        area_m2=b_area,
        area_given=area_given,
        rooms_given=bool(meta.get("rooms_per_floor") or meta.get("rooms_total")) or int(floors) != 12 or int(rooms_per_floor) != 55,
        floors=int(floors),
        rooms_per_floor=int(rooms_per_floor),
        staff_capacity=b_staff,
        equip_shares=eq_shares,
        equip_source=eq_src,
        source_filename=p.name,
        data_warnings=data_warnings,
    )
