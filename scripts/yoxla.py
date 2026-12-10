"""Voltİz — bir əmrlik diaqnostika (Claude Code və mühəndis üçün).

İstifadə:
    python scripts/yoxla.py            # mühit + statik yoxlama + API + jurnallar (~30-60 san)
    python scripts/yoxla.py --tests    # üstəlik bütün unittest-lər
    python scripts/yoxla.py --tez      # API-ni keç, yalnız mühit/statik/jurnallar
    python scripts/yoxla.py --temizle  # köhnə jurnalları logs/_arxiv/<tarix>/-ə köçür (nümayişdən əvvəl təmiz jurnal)

Nəticə ekrana və logs/yoxlama_son.md faylına yazılır. Heç bir xarici şəbəkə istifadə olunmur.
Token və .env məzmunu heç vaxt çap edilmir (yalnız "var/yoxdur").
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
for _stream in (sys.stdout, sys.stderr):  # Windows konsolunda ə/ğ/✓ simvolları çökdürməsin
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

ROWS: list[tuple[str, str, str]] = []  # (bölmə, status, detal)


def add(section: str, ok: bool | None, detail: str) -> None:
    status = "OK" if ok is True else ("XƏTA" if ok is False else "XƏBƏRDARLIQ")
    ROWS.append((section, status, detail))
    mark = {"OK": "✓", "XƏTA": "✗", "XƏBƏRDARLIQ": "!"}[status]
    print(f"  {mark} {section}: {detail}")


def check_env() -> None:
    print("\n[1] Mühit")
    v = sys.version_info
    add("Python", v[:2] >= (3, 11), f"{v.major}.{v.minor}.{v.micro} ({sys.executable})")
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    add("venv", in_venv or None, "aktiv" if in_venv else ".venv aktiv deyil — .venv\\Scripts\\python ilə işlədin")
    for mod in ("numpy", "pandas", "openpyxl", "starlette", "uvicorn", "multipart", "requests"):
        try:
            m = importlib.import_module(mod)
            add(f"paket {mod}", True, getattr(m, "__version__", "quraşdırılıb"))
        except Exception as exc:  # noqa: BLE001
            # requests yalnız testlərdə lazımdır
            add(f"paket {mod}", None if mod == "requests" else False, f"yoxdur ({exc.__class__.__name__})")
    env = ROOT / ".env"
    has_token = False
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("ENERJIGOZ_TG_TOKEN=") and line.split("=", 1)[1].strip():
                has_token = True
    add(".env Telegram tokeni", True if has_token else None, "var" if has_token else "boşdur — Telegram oflayn (dövrənin 2-ci addımı ✓ olmayacaq)")
    for f in ("data/Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx", "data/Avadanliqlar_Uzre_Illik_Istehlak_2025_v2.xlsx", "static/vendor/plotly.min.js"):
        add(f"fayl {f}", (ROOT / f).exists(), "var" if (ROOT / f).exists() else "TAPILMADI")


def check_static() -> None:
    print("\n[2] Statik fayllar (oflayn, token, JS sintaksisi)")
    token_re = re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{32,}\b")
    bad_url = re.compile(r"https?://(?!127\.0\.0\.1|localhost)", re.I)
    files = list((ROOT / "static").glob("*.*")) + list(ROOT.glob("*.py")) + list((ROOT / "voltiz").glob("*.py"))
    url_hits, tok_hits = [], []
    for p in files:
        if p.suffix not in (".py", ".js", ".css", ".html"):
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        if token_re.search(txt):
            tok_hits.append(p.name)
        if p.suffix in (".js", ".css", ".html") and bad_url.search(txt):
            url_hits.append(p.name)
    add("token sızması", not tok_hits, "yoxdur" if not tok_hits else f"ŞÜBHƏLİ: {tok_hits}")
    add("xarici URL (static)", not url_hits, "yoxdur" if not url_hits else f"tapıldı: {url_hits}")
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", str(ROOT / "static" / "app.js")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        add("app.js sintaksisi", r.returncode == 0, "OK" if r.returncode == 0 else r.stderr.strip()[:400])
    else:
        add("app.js sintaksisi", None, "node yoxdur — yoxlanmadı (brauzer xətaları logs/client_errors.log-dadır)")
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    ids = re.findall(r'id="([^"]+)"', html)
    dup = sorted({i for i in ids if ids.count(i) > 1})
    add("təkrarlanan DOM id", not dup, "yoxdur" if not dup else ", ".join(dup))
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    used = set(re.findall(r'\$\("#([A-Za-z0-9_-]+)', js))
    missing = sorted(i for i in used if i not in ids)
    add("JS-in istifadə etdiyi id-lər HTML-də", not missing, "hamısı var" if not missing else "YOXDUR: " + ", ".join(missing))


def _get(url: str, timeout: float = 120) -> tuple[int, bytes, float]:
    t0 = time.time()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read(), time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, e.read(), time.time() - t0


def check_api() -> None:
    print("\n[3] API (server müvəqqəti portda işə salınır)")
    import uvicorn  # noqa: PLC0415

    import server  # noqa: PLC0415

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    t0 = time.time()
    server._bootstrap_default_workspaces()
    add("baza modeli + forensika (bootstrap)", True, f"{time.time() - t0:.1f} san")
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                if _get(f"{base}/api/health", 2)[0] == 200:
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        st, body, dt = _get(f"{base}/")
        add("GET /", st == 200 and "Voltİz".encode() in body, f"{st} · {dt:.2f} san")
        st, body, _ = _get(f"{base}/api/workspaces")
        ws_ids = [w["ws_id"] for w in json.loads(body).get("workspaces", [])] if st == 200 else []
        add("iş mühitləri", bool(ws_ids), ", ".join(ws_ids) or f"HTTP {st}")
        for ws in ws_ids:
            for ep in ("dashboard", "forensics", "twin", "incidents", "mv"):
                st, body, dt = _get(f"{base}/api/workspaces/{ws}/{ep}")
                extra = ""
                if st == 200 and ep == "dashboard":
                    k = json.loads(body).get("kpis", {})
                    extra = f" · {k.get('findings_count')} tapıntı, {k.get('detected_waste_kwh')} kVt·s ({k.get('detected_waste_pct')}%)"
                elif st != 200:
                    extra = " · " + body[:200].decode("utf-8", "replace")
                add(f"{ws}/{ep}", st == 200, f"{st} · {dt:.2f} san{extra}")
            st, body, dt = _get(f"{base}/api/workspaces/{ws}/model.glb")
            add(f"{ws}/model.glb (3D bina)", st == 200 and body[:4] == b"glTF", f"{st} · {len(body) // 1024} KB · {dt:.2f} san")
            st, body, dt = _get(f"{base}/api/workspaces/{ws}/bina.json")
            ok = st == 200 and "ferziyyeler" in json.loads(body)
            add(f"{ws}/bina.json", ok, f"{st} · {dt:.2f} san")
            st, body, dt = _get(f"{base}/api/workspaces/{ws}/floor_load")
            add(f"{ws}/floor_load", st == 200, f"{st} · {dt:.2f} san")
            for ex in ("official.xlsx", "full.xlsx"):
                st, body, dt = _get(f"{base}/api/workspaces/{ws}/export/{ex}")
                add(f"{ws}/export/{ex}", st == 200 and body[:2] == b"PK", f"{st} · {len(body) // 1024} KB · {dt:.2f} san")
        # T6: Nazirlik portfeli (data/portfel/ əvvəlcədən hesablanır) və oflayn sərhəd faylı
        st, body, dt = _get(f"{base}/api/portfolio")
        if st != 200:
            add("portfel (T6)", False, f"HTTP {st}")
        else:
            pj = json.loads(body)
            objs = pj.get("objects", [])
            add("portfel (T6)", True if pj.get("ready") else None,
                f"{len(objs)} obyekt, {sum(1 for o in objs if o.get('connected'))} təhlil olunub · {dt:.2f} san" if pj.get("ready")
                else pj.get("hint", "hazır deyil"))
        st, body, dt = _get(f"{base}/static/vendor/geo/azerbaijan.geojson")
        add("sərhəd GeoJSON (oflayn)", st == 200 and b"MultiPolygon" in body, f"{st} · {len(body) // 1024} KB")
    finally:
        srv.should_exit = True
        th.join(timeout=5)


def check_logs() -> None:
    print("\n[4] Jurnallar (logs/)")
    slog = LOG_DIR / "server.log"
    if slog.exists():
        errs = [ln for ln in slog.read_text(encoding="utf-8", errors="replace").splitlines() if " ERROR " in ln]
        add("server.log xətaları", not errs or None, f"{len(errs)} xəta" + (f" · son: {errs[-1][:200]}" if errs else ""))
    else:
        add("server.log", True, "hələ xəta yazılmayıb")
    clog = LOG_DIR / "client_errors.log"
    if clog.exists():
        lines = clog.read_text(encoding="utf-8", errors="replace").splitlines()
        real = [ln for ln in lines if '"type": "api"' not in ln or "500" in ln]
        add("brauzer xətaları", not real or None, f"{len(lines)} qeyd ({len(real)} ciddi)" + (f" · son: {lines[-1][:220]}" if lines else ""))
    else:
        add("brauzer xətaları", True, "qeyd yoxdur")


def run_tests() -> None:
    print("\n[5] Unittest")
    t0 = time.time()
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=ROOT,
                       env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"), capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
    add("testlər", r.returncode == 0, f"{' | '.join(tail)} · {time.time() - t0:.0f} san")


def clean_logs() -> int:
    """Jurnalları arxivləyir: surət logs/_arxiv/<tarix>/-ə, orijinal sıfırlanır (işləyən server append rejimində yazmağa davam edir)."""
    import shutil  # noqa: PLC0415

    dst = LOG_DIR / "_arxiv" / time.strftime("%Y%m%d_%H%M%S")
    moved = []
    for f in sorted(LOG_DIR.glob("*.log*")):
        if not f.is_file():
            continue
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst / f.name)
        try:
            f.unlink()  # server bağlıdırsa
        except OSError:
            f.open("w", encoding="utf-8").close()  # server açıqdırsa: sıfırla
        moved.append(f.name)
    print(f"Jurnallar arxivləndi: {', '.join(moved) or 'yoxdur'}" + (f" → {dst.relative_to(ROOT)}" if moved else ""))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tests", action="store_true")
    ap.add_argument("--tez", action="store_true")
    ap.add_argument("--temizle", action="store_true", help="köhnə jurnalları logs/_arxiv/-ə köçür və çıx")
    a = ap.parse_args()
    os.chdir(ROOT)
    if a.temizle:
        return clean_logs()
    print("Voltİz diaqnostika —", time.strftime("%Y-%m-%d %H:%M"))
    check_env()
    check_static()
    if not a.tez:
        try:
            check_api()
        except Exception as exc:  # noqa: BLE001
            add("API", False, f"{type(exc).__name__}: {exc}")
    check_logs()
    if a.tests:
        run_tests()
    n_err = sum(1 for r in ROWS if r[1] == "XƏTA")
    n_warn = sum(1 for r in ROWS if r[1] == "XƏBƏRDARLIQ")
    md = [f"# Voltİz diaqnostika — {time.strftime('%Y-%m-%d %H:%M')}", "", f"**{n_err} xəta, {n_warn} xəbərdarlıq**", "",
          "| Bölmə | Status | Detal |", "|---|---|---|"]
    md += [f"| {s} | {st} | {d.replace('|', '/')} |" for s, st, d in ROWS]
    (LOG_DIR / "yoxlama_son.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nYEKUN: {n_err} xəta, {n_warn} xəbərdarlıq → logs/yoxlama_son.md")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
