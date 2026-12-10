"""Hər tapıntı üçün bir Azərbaycanca izah cümləsi (tipə görə şablon; rəqəmlər tapıntıdan gəlir).

`tapinti` — `asdict(FindingRecord)` (API `/forensics` → `findings[]`) və ya `FindingRecord` obyekti.
Qayda: heç vaxt boş/None qaytarmır; naməlum tip və çatışmayan sahələr üçün ümumi cümlə verir.
"""
from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

# Tip → (qısa ad, ehtimal olunan səbəb). Səbəb fərziyyədir (CLAUDE.md qayda 7) — "ehtimal olunan" sözü həmişə işlənir.
SABLON: dict[str, tuple[str, str]] = {
    "WEEKEND": ("Həftəsonu/bayram rejimi", "qeyri-iş günlərində isitmə-soyutma və işıqlandırma gecə rejiminə keçmir"),
    "NIGHT_AC": ("Gecə soyutması", "gecə saatlarında soyutma/kondisioner avadanlığı söndürülmür"),
    "NIGHT_SCHED": ("Gecə avadanlığı", "iş vaxtından kənar nasos, ventilyasiya və ya işıqlandırma sönmür"),
    "NIGHT_HEAT": ("Gecə isitməsi", "elektrik qızdırıcıları iş vaxtından sonra söndürülmür"),
    "HEATER": ("Fərdi qızdırıcılar", "soyuq havada fərdi elektrik qızdırıcıları kütləvi qoşulur"),
    "SIMUL_HC": ("İsitmə və soyutma eyni anda", "keçid mövsümündə isitmə və soyutma sistemləri eyni vaxtda işləyir"),
    "CHILLER_DEGRADE": ("Çillerin səmərəliliyi", "çiller/VRF səmərəliliyi tədricən düşür (freon sızması və ya kondensator çirklənməsi)"),
    "COOL_SETPOINT": ("Soyutma setpointi", "soyutma setpointi aşağı salınıb və ya pultlar əl ilə ötürülüb"),
    "OVERHEAT": ("Artıq isitmə", "mərkəzi isitmə həddən artıq və ya vaxtından əvvəl işləyir"),
    "CYCLING": ("Dövri qoşulan avadanlıq", "boyler, su qızdırıcısı və ya kompressor öz-özünə dövri qoşulur"),
    "CONSTANT": ("Sutkaboyu sabit yük", "izahsız daimi qoşulu qurğu və ya elektrik sızması var"),
    "EARLY_START": ("Erkən işə salınma", "HVAC səhər tezdən lazım olduğundan əvvəl işə düşür"),
    "LOW_OCC": ("Az adamla yüksək yük", "bina az doludur, amma istehlak iş günü səviyyəsində qalır"),
    "UNEXPLAINED": ("İzahsız artım", "əl ilə qoşulmuş avadanlıq və ya idarəetmə xətası ola bilər"),
    "CHRONIC_SCHED": ("Xronik cədvəl israfı", "HVAC/AHU cədvəli hər iş günü iş saatından əvvəl/sonra işləyir, binada isə az adam var"),
    "SPIKE": ("Qısa sıçrayış", "avadanlıq əl ilə işə salınıb, sınaq rejimi və ya sayğac xətası"),
}


def _get(t: Any, key: str, default: Any = None) -> Any:
    if isinstance(t, dict):
        return t.get(key, default)
    return getattr(t, key, default)


def num(x: Any) -> float | None:
    """Sonlu ədəd və ya None (None/NaN/inf/mətn → None)."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def fmt_az(x: Any, nd: int = 0) -> str:
    """12 345 formatı (boşluqlu min ayırıcı); yararsız dəyər → '—'."""
    v = num(x)
    if v is None:
        return "—"
    return f"{v:,.{nd}f}".replace(",", " ")


def fmt_tarix(x: Any) -> str:
    """GG.AA.İİİİ; ISO mətn, date, Timestamp qəbul edir; oxunmursa — ''."""
    if x is None:
        return ""
    if isinstance(x, (date, datetime)) or hasattr(x, "strftime"):
        try:
            return x.strftime("%d.%m.%Y")
        except (ValueError, TypeError):
            return ""
    s = str(x).strip()[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return ""


def tip_adi(kod: Any) -> str:
    """UI-da kod (WEEKEND) göstərilmir — insan adı; naməlum tip üçün 'Naməlum tip'."""
    k = str(kod or "").strip()
    return SABLON[k][0] if k in SABLON else ("Naməlum tip" if not k else f"Naməlum tip ({k})")


def izah_cumlesi(tapinti: Any) -> str:
    kod = str(_get(tapinti, "code", "") or "").strip()
    no = _get(tapinti, "no")
    bas, son = fmt_tarix(_get(tapinti, "start")), fmt_tarix(_get(tapinti, "end"))
    hisse = str(_get(tapinti, "part", "") or "").strip()
    kwh, azn = num(_get(tapinti, "waste_kwh")), num(_get(tapinti, "waste_azn"))

    basliq = f"№{no}" if no not in (None, "") else "Tapıntı"
    if bas and son:
        dovr = f"{bas}–{son}" if bas != son else bas
        if hisse:
            dovr += f" ({hisse})"
        kim = f"{basliq}: {dovr} dövründə"
    else:
        kim = f"{basliq}:"
    if kwh is not None and kwh >= 0:
        miqdar = f"{fmt_az(kwh)} kVt·s artıq istehlak" + (f" (≈{fmt_az(azn)} AZN)" if azn is not None and azn >= 0 else "")
        cumle = f"{kim} {miqdar} qeydə alınıb"
    else:
        cumle = f"{kim} artıq istehlak qeydə alınıb"

    if kod in SABLON:
        return f"{cumle}; ehtimal olunan səbəb: {SABLON[kod][1]}."
    return f"{cumle}; ehtimal olunan səbəb əlavə yoxlama tələb edir (tip tanınmadı)."
