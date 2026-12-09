#!/usr/bin/env python3
"""F1: canlı sayğac simulyatoru — datasetdən seçilmiş tarixdən saatları ardıcıl POST edir (BMS/IoT gateway əvəzi).

    .venv\\Scripts\\python scripts/canli_sayqac.py                                   # A, ilk tapıntısız 14 günlük pəncərə (avtomatik), 1 saat/san
    .venv\\Scripts\\python scripts/canli_sayqac.py --bina b_binasi_demo                # istənilən bina (yeni dataset də): pəncərə avtomatik
    .venv\\Scripts\\python scripts/canli_sayqac.py --pencere "2025-02-17 00" --saat 336 --suret 4   # pəncərə əl ilə
    .venv\\Scripts\\python scripts/canli_sayqac.py --nasazliq gece_ac --kvt 25 --baslangic "2025-10-17 00"

Nasazlıqlar (yerləşdirilmiş, sayğaca əlavə kVt):
  gece_ac     — 22:00–05:59 hər gün (kondisioner gecə söndürülmür)
  soyutma     — iş günü 10:00–17:59 (soyutma səmərəliliyi pisləşib / setpoint aşağı)
  hefte_sonu  — qeyri-iş günləri bütün gün (həftəsonu rejimi işləmir)
HTTP yalnız urllib (stdlib); dataset ingest ilə oxunur. Server işləməlidir (VoltIz_BASLAT.bat).
İlk sorğu ?reset=1 ilə gedir — əvvəlki canlı axın silinir (--davam ilə saxlanır).
Pəncərə (T17-0b): --pencere verilməyibsə, binanın tapıntıları serverdən (/forensics) alınır və datasetdə heç bir tapıntının
[başlanğıc, son] dövrü ilə kəsişməyən ilk tam --saat/24 günlük ardıcıl pəncərə seçilir. Datasetin ≥ 90%-ni əhatə edən
xroniki tapıntı (məs. A №1 həftəsonu, bütün il) nəzərə alınmır — əks halda heç bir pəncərə qalmır. Tapılmazsa — aydın xəta.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import ingest  # noqa: E402

DEFAULT_DATA = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
NIGHT = {22, 23, 0, 1, 2, 3, 4, 5}
CHRONIC_FRAC = 0.9  # datasetin ≥ 90% gününü əhatə edən tapıntı — xroniki, pəncərə seçimində nəzərə alınmır


def find_clean_window(full_days: list, findings: list[tuple[str, str]], n_days: int):
    """İlk n_days ardıcıl tam gün (24 saat), heç bir tapıntının [start, end] dövrü ilə kəsişmir → başlanğıc günü və ya None.
    full_days — datasetdə 24 saatı olan günlər (date), findings — (start, end) "YYYY-MM-DD"."""
    import datetime as _dt

    days = sorted(set(full_days))
    if not days:
        return None
    span = (days[-1] - days[0]).days + 1
    busy = set()
    for st, en in findings:
        a, b = _dt.date.fromisoformat(str(st)[:10]), _dt.date.fromisoformat(str(en)[:10])
        if (b - a).days + 1 >= CHRONIC_FRAC * span:
            continue
        busy.update(a + _dt.timedelta(days=i) for i in range((b - a).days + 1))
    have = set(days)
    for d0 in days:
        win = [d0 + _dt.timedelta(days=i) for i in range(n_days)]
        if all(d in have and d not in busy for d in win):
            return d0
    return None


def fault_kw(kind: str | None, kvt: float, h: int, work: bool) -> float:
    if not kind:
        return 0.0
    if kind == "gece_ac":
        return kvt if h in NIGHT else 0.0
    if kind == "soyutma":
        return kvt if (work and 10 <= h <= 17) else 0.0
    if kind == "hefte_sonu":
        return kvt if not work else 0.0
    raise ValueError(kind)


def _ts(s: str):
    """ "YYYY-MM-DD HH" | "YYYY-MM-DD_HH" | "YYYY-MM-DDTHH" | "YYYY-MM-DD HH:MM" → Timestamp."""
    import pandas as pd

    s = s.strip().replace("_", " ").replace("T", " ")
    if len(s) == 13:
        s += ":00"
    try:
        return pd.Timestamp(s)
    except ValueError:
        raise SystemExit(f'Tarix oxunmadı: {s!r} — format "YYYY-MM-DD HH"') from None


def full_days(df) -> list:
    cnt = df.groupby(df["ts"].dt.date).size()
    return [d for d, n in cnt.items() if n >= 24]


def build_rows(dataset: Path, start: str, hours: int, kind: str | None, kvt: float, fault_start: str | None, df=None) -> list[dict]:
    if df is None:
        df = ingest.load_building_dataset(dataset).df
    t0 = _ts(start)
    sel = df[df["ts"] >= t0].head(hours)
    if sel.empty:
        raise SystemExit(f"Datasetdə {start}-dən sonra saat yoxdur")
    tf = _ts(fault_start) if fault_start else None
    rows = []
    for r in sel.itertuples():
        add = fault_kw(kind, kvt, int(r.h), bool(r.work)) if (kind and (tf is None or r.ts >= tf)) else 0.0
        rows.append({"ts": f"{r.ts:%Y-%m-%d %H}:00", "kwh": round(float(r.kwh) + add, 2), "temp": round(float(r.temp), 1),
                     "occ": float(r.occ), "work": bool(r.work), "_fault_kw": add})
    return rows


def get_json(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=900) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Server xətası {url}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:300]}") from None
    except urllib.error.URLError as e:
        raise SystemExit(f"Server cavab vermir ({url}): {e.reason} — əvvəl VoltIz_BASLAT.bat") from None


def post(url: str, body) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')}"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Voltİz canlı sayğac simulyatoru (F1)")
    ap.add_argument("--server", default="http://127.0.0.1:8090")
    ap.add_argument("--bina", "--ws", dest="ws", default="a_binasi_2025", help="iş mühiti (bina), məs. b_binasi_demo")
    ap.add_argument("--dataset", default=None, help="dataset faylı (defolt: serverdəki iş mühitinin faylı)")
    ap.add_argument("--pencere", "--tarix", dest="pencere", default=None,
                    help='axının başlanğıcı "YYYY-MM-DD HH" (defolt: avtomatik — ilk tapıntısız pəncərə)')
    ap.add_argument("--saat", type=int, default=24 * 14, help="neçə saat göndərilsin")
    ap.add_argument("--suret", type=float, default=1.0, help="sim-saat / real saniyə (0 — gözləmədən)")
    ap.add_argument("--nasazliq", choices=["gece_ac", "soyutma", "hefte_sonu"], default=None)
    ap.add_argument("--kvt", type=float, default=25.0, help="nasazlığın əlavə yükü, kVt")
    ap.add_argument("--baslangic", default=None, help='nasazlığın başlanğıcı "YYYY-MM-DD HH" (defolt: axının 3-cü günü)')
    ap.add_argument("--davam", action="store_true", help="əvvəlki canlı axını silmə (reset yox)")
    a = ap.parse_args()

    base = f"{a.server}/api/workspaces"
    if a.dataset is None:
        ws = next((w for w in get_json(base).get("workspaces", []) if w.get("ws_id") == a.ws), None)
        if not ws:
            raise SystemExit(f"Bina '{a.ws}' serverdə yoxdur (iş mühitləri: GET {base})")
        a.dataset = ws.get("data_path") or str(DEFAULT_DATA)
    df = ingest.load_building_dataset(Path(a.dataset)).df
    if a.pencere is None:
        fnd = get_json(f"{base}/{a.ws}/forensics").get("findings", [])
        n_days = max(1, -(-a.saat // 24))
        d0 = find_clean_window(full_days(df), [(f["start"], f["end"]) for f in fnd], n_days)
        if d0 is None:
            raise SystemExit(f"'{a.ws}': datasetdə {n_days} günlük tapıntısız ardıcıl pəncərə tapılmadı "
                             f"({len(fnd)} tapıntı). Pəncərəni əl ilə verin: --pencere \"YYYY-MM-DD HH\" və ya --saat azaldın.")
        a.pencere = f"{d0:%Y-%m-%d} 00"
        print(f"Pəncərə avtomatik: {d0:%Y-%m-%d}, {n_days} gün — {len(fnd)} tapıntının heç biri ilə kəsişmir")
    rows = build_rows(Path(a.dataset), a.pencere, a.saat, a.nasazliq, a.kvt, a.baslangic, df=df)
    if a.nasazliq and not a.baslangic:
        first_fault = rows[min(48, len(rows) - 1)]["ts"][:13]
        rows = build_rows(Path(a.dataset), a.pencere, a.saat, a.nasazliq, a.kvt, first_fault, df=df)
    url = f"{base}/{a.ws}/live"
    print(f"Simulyator: {len(rows)} saat → {url} · sürət {a.suret:g} saat/san"
          + (f" · nasazlıq {a.nasazliq} +{a.kvt:g} kVt" if a.nasazliq else " · təmiz axın"))
    fault_on = None
    n_alert = 0
    for i, r in enumerate(rows):
        body = {k: v for k, v in r.items() if not k.startswith("_")}
        res = post(url + ("?reset=1" if i == 0 and not a.davam else ""), body)
        if "error" in res:
            print(f"  XƏTA {r['ts']}: {res['error']}")
            return 1
        if r["_fault_kw"] and fault_on is None:
            fault_on = i
            print(f"  {r['ts']}  ▶ nasazlıq başladı (+{r['_fault_kw']:g} kVt)")
        for al in res.get("alerts", []):
            if al.get("merged"):
                continue  # davam edən epizod — artıq bildirilib
            n_alert += 1
            delay = f" · gecikmə {i - fault_on} sim-saat" if fault_on is not None else ""
            print(f"  {al['ts']}  ⚠ XƏBƏRDARLIQ: {al['kind']} · orta +{al['excess_kw']} kVt, {al['excess_kwh']:.0f} kVt·s"
                  f" · İnsident №{al['incident_no']} · {al['telegram']}{delay}")
        if a.suret > 0:
            time.sleep(1.0 / a.suret)
    print(f"Bitdi: {len(rows)} saat, {n_alert} xəbərdarlıq.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
