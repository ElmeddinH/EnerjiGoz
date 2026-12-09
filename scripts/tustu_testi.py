#!/usr/bin/env python3
"""T19-e: UI tüstü testi — dataset MÜVƏQQƏTİ ayrı bazada, server test portunda, bütün endpoint-lər.

    .venv\\Scripts\\python scripts/tustu_testi.py yeni.xlsx                     # port 8097, sonda server bağlanır
    .venv\\Scripts\\python scripts/tustu_testi.py yeni.xlsx --port 8091 --keep --yalniz-oxu  # nümayiş: server açıq qalır, baza təmiz
    .venv\\Scripts\\python scripts/tustu_testi.py yeni.xlsx --teslim teslim\\20261210_1215   # TESLIM-in girişləri ilə

data/voltiz.db-yə toxunulmur (sha256 əvvəl/sonra yoxlanır): server VOLTIZ_DB=<iş qovluğu>/tustu.db, VOLTIZ_LOG_DIR,
VOLTIZ_UPLOAD_DIR, VOLTIZ_DEFAULTS=0 ilə qalxır. Giriş: TESLIM manifestindən (bina üzrə orijinal fayl və ya kanonik CSV);
--teslim yoxdursa ön yoxlama qərar verir (eyni qayda).
Yoxlanır: HTTP status, cavabda NaN/Infinity, mətndə "None"/"nan", boş massivlər (qeyd), server.log-da traceback.
Nəticə: <iş qovluğu>/tustu_netice.md (endpoint × status cədvəli) + .json. Çıxış kodu 0 — hamısı keçdi, 1 — xəta var.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from voltiz import ingest, precheck  # noqa: E402

PROD_DB = ROOT / "data" / "voltiz.db"
BAD_TEXT = re.compile(r'(?<![A-Za-z])(None|NaN|nan|Infinity|-Infinity|inf)(?![A-Za-z])')
# Gözlənilən qeyri-200 cavablar (məna daşıyan): Telegram tokeni/abunəçi yoxdur → 400
EXPECTED = {"incident telegram": {400}}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "-"


def _walk(o: Any, path: str, out: dict[str, list[str]]) -> None:
    if isinstance(o, dict):
        for k, v in o.items():
            _walk(v, f"{path}.{k}", out)
    elif isinstance(o, list):
        if not o:
            out["empty"].append(path)
        for i, v in enumerate(o[:400]):
            _walk(v, f"{path}[{i}]", out)
    elif isinstance(o, str):
        if BAD_TEXT.search(o) and len(o) < 400:
            out["bad_text"].append(f"{path}={o[:60]!r}")
    elif isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
        out["nan"].append(path)


def inputs_for(dataset: Path, teslim_dir: Path | None, work: Path) -> list[dict[str, Any]]:
    """Bina üzrə server girişi — TESLIM ilə eyni fayllar (UI rəqəmi = təhvil rəqəmi)."""
    if teslim_dir:
        man = json.loads((teslim_dir / "teslim_manifest.json").read_text(encoding="utf-8"))
        return [{"ad": b["ad"], "path": Path(b["giris"]), "area": b["sahe_m2"]} for b in man["binalar"]]
    rep = precheck.run(dataset, write_map=False)
    if rep.get("status") == precheck.ERR:
        raise SystemExit(f"XƏTA: dataset ön yoxlamadan keçmədi — əvvəl scripts/dataset_yoxla.py {dataset}")
    if rep["birbasa"]:
        b = rep["binalar"][0]["spec"]
        return [{"ad": b["ad"], "path": dataset, "area": b.get("sahe_m2")}]
    sheets = precheck.read_sheets(dataset)
    out = []
    (work / "_giris").mkdir(parents=True, exist_ok=True)
    for b in rep["binalar"]:
        sp = b["spec"]
        p = work / "_giris" / f"bina_{sp['no']}.csv"
        precheck.canonical_frame(precheck.building_frame(sheets, sp), sp).to_csv(p, index=False, encoding="utf-8-sig")
        out.append({"ad": sp["ad"], "path": p, "area": sp.get("sahe_m2")})
    return out


def start_server(port: int, work: Path, detach: bool = False) -> subprocess.Popen:
    env = dict(os.environ, VOLTIZ_DB=str(work / "tustu.db"), VOLTIZ_PORT=str(port), VOLTIZ_LOG_DIR=str(work / "logs"),
               VOLTIZ_UPLOAD_DIR=str(work / "uploads"), VOLTIZ_DEFAULTS="0", PYTHONIOENCODING="utf-8")
    log = open(work / "server_stdout.txt", "w", encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    if detach:  # --keep: skript bitəndən sonra da yaşasın (Windows: konsoldan ayrılmış proses)
        flags |= getattr(subprocess, "DETACHED_PROCESS", 0)
    return subprocess.Popen([sys.executable, str(ROOT / "server.py")], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                            creationflags=flags)


def wait_health(base: str, proc: subprocess.Popen, timeout: float = 60) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            raise SystemExit("XƏTA: server açılmadı (server_stdout.txt-ə bax)")
        try:
            if requests.get(f"{base}/api/health", timeout=2).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.4)
    raise SystemExit(f"XƏTA: server {timeout:.0f} san ərzində cavab vermədi")


def live_rows(path: Path, n: int = 5) -> list[dict[str, Any]]:
    """Canlı axın üçün datasetin ilk n tam saatı (iş günü bayrağı datadan)."""
    bds = ingest.load_building_dataset(path)
    df = bds.df.sort_values("ts").head(n)
    return [{"ts": f"{t:%Y-%m-%d %H}:00", "kwh": round(float(k), 2), "temp": round(float(tp), 1), "occ": float(o), "work": bool(w)}
            for t, k, tp, o, w in zip(df["ts"], df["kwh"], df["temp"], df["occ"], df["work"])]


def run(dataset: Path, port: int, keep: bool, teslim_dir: Path | None, work: Path, readonly: bool = False) -> int:
    work.mkdir(parents=True, exist_ok=True)
    db_before = _sha(PROD_DB)
    targets = inputs_for(dataset, teslim_dir, work)
    base = f"http://127.0.0.1:{port}"
    try:
        if requests.get(f"{base}/api/health", timeout=1).status_code == 200:
            raise SystemExit(f"XƏTA: {port} portunda artıq server işləyir — başqa --port seç və ya onu bağla")
    except requests.RequestException:
        pass
    t0 = time.time()
    proc = start_server(port, work, detach=keep)
    results: list[dict[str, Any]] = []
    try:
        wait_health(base, proc)

        def call(name: str, method: str, path: str, ok: set[int] | None = None, **kw: Any) -> Any:
            ok = ok or EXPECTED.get(name.split(" · ")[-1], {200})
            t = time.perf_counter()
            try:
                r = requests.request(method, base + path, timeout=180, **kw)
            except requests.RequestException as exc:
                results.append({"endpoint": name, "path": path, "status": "ERR", "ms": 0, "ok": False, "qeyd": str(exc)[:120]})
                return None
            ms = (time.perf_counter() - t) * 1000
            notes, ok_flag, body = [], r.status_code in ok, None
            ctype = r.headers.get("content-type", "")
            if "json" in ctype:
                raw = r.text
                if re.search(r"\bNaN\b|\bInfinity\b", raw):
                    notes.append("NaN/Infinity cavabda")
                    ok_flag = False
                try:
                    body = r.json()
                except ValueError:
                    notes.append("JSON pozuq")
                    ok_flag = False
                if body is not None:
                    acc: dict[str, list[str]] = {"empty": [], "bad_text": [], "nan": []}
                    _walk(body, "", acc)
                    if acc["bad_text"]:
                        notes.append("mətndə None/nan: " + "; ".join(acc["bad_text"][:3]))
                        ok_flag = False
                    if acc["empty"]:
                        notes.append("boş massiv: " + ", ".join(sorted({re.sub(r"\[\d+\]", "[]", p) for p in acc["empty"]})[:4]))
                if r.status_code != 200 and body and isinstance(body, dict) and body.get("error"):
                    notes.append(f"mesaj: {str(body['error'])[:80]}")
            else:
                notes.append(f"{ctype.split(';')[0]} · {len(r.content) / 1024:.0f} KB")
            results.append({"endpoint": name, "path": path, "status": r.status_code, "ms": round(ms), "ok": ok_flag, "qeyd": " · ".join(notes)})
            return body

        idx = call("açılış səhifəsi (/)", "GET", "/")
        r = requests.get(base + "/", timeout=10)
        if "Voltİz" not in r.text:
            results.append({"endpoint": "açılış səhifəsi: «Voltİz»", "path": "/", "status": r.status_code, "ms": 0, "ok": False, "qeyd": "title-da Voltİz yoxdur"})
        call("statik app.js", "GET", "/static/app.js")
        call("sağlamlıq", "GET", "/api/health")
        ws_ids = []
        for tg in targets:
            t = time.perf_counter()
            with open(tg["path"], "rb") as fh:
                data = {"name": tg["ad"]}
                if tg.get("area"):
                    data["area_m2"] = str(tg["area"])
                rr = requests.post(base + "/api/workspaces/upload", files={"dataset": (Path(tg["path"]).name, fh)}, data=data, timeout=300)
            ok = rr.status_code == 200
            body = rr.json() if "json" in rr.headers.get("content-type", "") else {}
            results.append({"endpoint": f"{tg['ad']} · yükləmə + təhlil", "path": "/api/workspaces/upload", "status": rr.status_code,
                            "ms": round((time.perf_counter() - t) * 1000), "ok": ok, "qeyd": str(body.get("verdict") or body.get("error") or "")[:110]})
            if ok:
                ws_ids.append((tg, body["ws_id"]))
        call("iş mühitləri", "GET", "/api/workspaces")
        for tg, ws in ws_ids:
            p = f"/api/workspaces/{ws}"
            nm = tg["ad"]
            dash = call(f"{nm} · hero/dashboard", "GET", f"{p}/dashboard") or {}
            k = dash.get("kpis", {})
            if dash:
                results[-1]["qeyd"] = (f"{k.get('findings_count')} tapıntı, {k.get('detected_waste_kwh')} kVt·s · " + results[-1]["qeyd"]).strip(" ·")
            fo = call(f"{nm} · tapıntılar/forensika", "GET", f"{p}/forensics") or {}
            call(f"{nm} · 3D əkiz (twin)", "GET", f"{p}/twin")
            call(f"{nm} · 3D model.glb", "GET", f"{p}/model.glb")
            call(f"{nm} · 3D bina.json", "GET", f"{p}/bina.json")
            call(f"{nm} · 3D floor_load", "GET", f"{p}/floor_load")
            start = (dash.get("building") or {}).get("date_start") or ""
            call(f"{nm} · 3D saat-saat təkrar", "GET", f"{p}/replay?start={start}&days=7")
            call(f"{nm} · tövsiyə/sensor kartları", "GET", f"{p}/tovsiye")
            call(f"{nm} · norma/komanda faylları", "GET", f"{p}/komanda")
            call(f"{nm} · what-if", "GET", f"{p}/whatif")
            call(f"{nm} · M&V/akt (GET)", "GET", f"{p}/mv")
            call(f"{nm} · M&V ssenari (POST)", "POST", f"{p}/mv", json={"tariff_azn": 0.125, "portfolio_waste_pct": 5})
            inc = call(f"{nm} · insident konsolu", "GET", f"{p}/incidents") or {}
            first = (fo.get("findings") or [{}])[0].get("no")
            if not readonly:  # --yalniz-oxu (nümayiş): insident/canlı axın bazası təmiz qalsın — dəyişdirən sorğular göndərilmir
                if first is not None:
                    call(f"{nm} · insident yeniləmə", "POST", f"{p}/incidents/{first}/action", json={"status": "acknowledged", "actor": "", "notes": "tüstü testi"})
                    call(f"{nm} · incident telegram", "POST", f"{p}/incidents/{first}/action", json={"action": "dispatch_telegram"})
                rows = live_rows(Path(tg["path"]))
                call(f"{nm} · canlı axın start (reset)", "POST", f"{p}/live?reset=1", json=rows[:1])
                call(f"{nm} · canlı axın +4 sim-saat", "POST", f"{p}/live", json=rows[1:5])
                call(f"{nm} · canlı sınaq (stresstest)", "POST", f"{p}/stresstest", json={"fault_type": "night_ac", "seed": 42})
            call(f"{nm} · canlı axın vəziyyəti", "GET", f"{p}/live?hours=24")
            call(f"{nm} · rəsmi cədvəl .xlsx", "GET", f"{p}/export/official.xlsx")
            call(f"{nm} · tam hesabat .xlsx", "GET", f"{p}/export/full.xlsx")
            _ = inc
        call("portfel", "GET", "/api/portfolio")
        call("kor test kartı", "GET", "/api/kor-test", ok={200, 404})
        call("sağlamlıq (son)", "GET", "/api/health")
    finally:
        if not keep:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
    secs = time.time() - t0

    log = work / "logs" / "server.log"
    log_txt = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    tb = log_txt.count("Traceback")
    errs = [ln for ln in log_txt.splitlines() if " ERROR " in ln]
    results.append({"endpoint": "server.log", "path": str(log.relative_to(ROOT) if log.is_relative_to(ROOT) else log), "status": "-",
                    "ms": 0, "ok": tb == 0 and not errs, "qeyd": f"traceback {tb}, ERROR {len(errs)}" + (f" · {errs[0][:100]}" if errs else "")})
    db_after = _sha(PROD_DB)
    results.append({"endpoint": "data/voltiz.db toxunulmayıb", "path": "sha256", "status": "-", "ms": 0, "ok": db_before == db_after,
                    "qeyd": "eyni" if db_before == db_after else "DƏYİŞİB!"})

    n_bad = sum(1 for r in results if not r["ok"])
    md = [f"# Tüstü testi — {dataset.name}", "", f"Port {port} · {len(targets)} bina · {len(results)} yoxlama · "
          f"**{'HAMISI KEÇDİ' if not n_bad else f'{n_bad} XƏTA'}** · {secs:.1f} san", "",
          "| Endpoint | Status | ms | Nəticə | Qeyd |", "|---|---|---|---|---|"]
    for r in results:
        md.append(f"| {r['endpoint']} | {r['status']} | {r['ms']} | {'✓' if r['ok'] else '✗'} | {str(r['qeyd']).replace('|', '/')} |")
    (work / "tustu_netice.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (work / "tustu_netice.json").write_text(json.dumps({"dataset": str(dataset), "port": port, "seconds": round(secs, 1), "bad": n_bad,
                                                        "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n".join(md))
    print(f"\nNəticə: {work / 'tustu_netice.md'}")
    if keep:
        print(f"Server AÇIQ qalır: {base}/  (PID {proc.pid}; bağlamaq: taskkill /PID {proc.pid} /T /F)")
        (work / "server.pid").write_text(str(proc.pid), encoding="utf-8")
    return 0 if not n_bad else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Voltİz — UI tüstü testi (ayrı baza, test portu)")
    ap.add_argument("dataset", help="dataset (.xlsx/.csv) və ya TESLIM qovluğu (teslim/<tarix_saat>)")
    ap.add_argument("--port", type=int, default=8097)
    ap.add_argument("--keep", action="store_true", help="server açıq qalsın (nümayiş/vizual yoxlama)")
    ap.add_argument("--yalniz-oxu", action="store_true", help="dəyişdirən POST-lar (insident, canlı axın, canlı sınaq) göndərilmir — nümayiş üçün")
    ap.add_argument("--teslim", default=None, help="TESLIM qovluğu (teslim_manifest.json-dakı girişlər)")
    ap.add_argument("--dir", default=None, help="iş qovluğu (defolt exports/tustu/<tarix_saat>)")
    a = ap.parse_args()
    work = Path(a.dir) if a.dir else ROOT / "exports" / "tustu" / time.strftime("%Y%m%d_%H%M%S")
    ds, tdir = Path(a.dataset).resolve(), Path(a.teslim).resolve() if a.teslim else None
    if ds.is_dir():  # T20: TESLIM qovluğu birbaşa (NUMAYIS_BASLAT.bat) — dataset manifestdən
        man = ds / "teslim_manifest.json"
        if not man.exists():
            raise SystemExit(f"XƏTA: {ds} qovluğunda teslim_manifest.json yoxdur — TESLIM qovluğu və ya .xlsx ver")
        tdir, ds = ds, Path(json.loads(man.read_text(encoding="utf-8"))["dataset"])
    return run(ds, a.port, a.keep, tdir, work.resolve(), a.yalniz_oxu)


if __name__ == "__main__":
    sys.exit(main())
