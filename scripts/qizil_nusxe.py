#!/usr/bin/env python3
"""Qızıl nüsxə: optimallaşdırmadan əvvəlki API nəticələrini saxla və sonra müqayisə et.

  .venv\\Scripts\\python scripts/qizil_nusxe.py              # tests/golden/*.json yaz (indiki kodla)
  .venv\\Scripts\\python scripts/qizil_nusxe.py --muqayise   # yeni nəticəni qızıl nüsxə ilə müqayisə et

Server prosesi işə salınmır: server.py-nin handler-ləri prosesin içində çağırılır.
Real data/voltiz.db yalnız oxunur (saxlama rejimində insident cədvəli üçün); hesablama həmişə
müvəqqəti, təmiz bazada aparılır. İnsidentlərin vəziyyəti (müdaxilə tarixləri M&V-yə təsir edir)
tests/golden/_ortam.json-da saxlanır, ona görə UI-da sonradan edilən kliklər müqayisəni pozmur.

Müqayisə: kəsr rəqəmlər üçün nisbi tolerantlıq 1e-6; tam ədədlər, mətnlər (kod, tarix), bool,
siyahı uzunluqları və açarlar dəqiq. Dəyişkən sahələr (vaxt damğaları, Telegram bloku) çıxarılır.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden"
REAL_DB = ROOT / "data" / "voltiz.db"
WORKSPACES = ("a_binasi_2025", "b_binasi_demo")
ENDPOINTS = ("dashboard", "forensics", "twin", "incidents", "mv")
VOLATILE_KEYS = {"created_at", "updated_at", "joined_at"}
REL_TOL = 1e-6

sys.path.insert(0, str(ROOT))


def _strip(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in VOLATILE_KEYS}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def _read_real_incidents() -> list[dict[str, Any]]:
    if not REAL_DB.exists():
        return []
    con = sqlite3.connect(f"file:{REAL_DB.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        q = f"SELECT * FROM incidents WHERE ws_id IN ({','.join('?' * len(WORKSPACES))}) ORDER BY ws_id, finding_no"
        return [dict(r) for r in con.execute(q, WORKSPACES).fetchall()]
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def _run(incidents: list[dict[str, Any]], tmp_dir: Path) -> tuple[dict[str, dict[str, Any]], dict[str, float]]:
    import server
    from starlette.requests import Request
    from voltiz import storage

    store = storage.OperationalStore(tmp_dir / "golden.db")
    server.STORE = store
    server.PORTFEL_DIR = tmp_dir / "portfel_yoxdur"  # T7-3: portfolio_real həmişə fərziyyə variantı — lokal portfel keşindən asılı deyil
    server._PORTFEL_CACHE.update(mtime=None, data=None)
    server.WORKSPACE_CACHE.clear()
    server._bootstrap_default_workspaces()
    if incidents:
        cols = list(incidents[0].keys())
        with store._conn() as con:
            con.executemany(
                f"INSERT INTO incidents ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                [tuple(r[c] for c in cols) for r in incidents],
            )

    handlers = {
        "dashboard": server.api_dashboard,
        "forensics": server.api_forensics,
        "twin": server.api_twin,
        "incidents": server.api_incidents,
        "mv": server.api_mv_whatif,
    }
    results: dict[str, dict[str, Any]] = {}
    timings: dict[str, float] = {}
    for ws in WORKSPACES:
        t0 = time.perf_counter()
        server._get_analyzed_workspace(ws)
        timings[ws] = time.perf_counter() - t0
        for ep in ENDPOINTS:
            req = Request({"type": "http", "method": "GET", "path_params": {"ws_id": ws}, "headers": [], "query_string": b""})
            resp = asyncio.run(handlers[ep](req))
            if resp.status_code != 200:
                raise SystemExit(f"{ws}/{ep}: HTTP {resp.status_code} — {resp.body[:300]!r}")
            data = _strip(json.loads(resp.body))
            if ep == "incidents":
                data.pop("telegram", None)  # .env tokeninə bağlıdır, nəticə deyil
            results[f"{ws}__{ep}"] = data
    return results, timings


def _compare(old: Any, new: Any, path: str, diffs: list[str], limit: int = 40) -> None:
    if len(diffs) >= limit:
        return
    if isinstance(old, bool) or isinstance(new, bool):
        if old is not new:
            diffs.append(f"{path}: {old!r} → {new!r}")
        return
    if isinstance(old, (int, float)) and isinstance(new, (int, float)):
        if isinstance(old, int) and isinstance(new, int):
            if old != new:
                diffs.append(f"{path}: {old} → {new}")
        elif not math.isclose(old, new, rel_tol=REL_TOL, abs_tol=1e-12):
            diffs.append(f"{path}: {old!r} → {new!r}")
        return
    if type(old) is not type(new):
        diffs.append(f"{path}: tip {type(old).__name__} → {type(new).__name__}")
        return
    if isinstance(old, dict):
        if list(old.keys()) != list(new.keys()):
            missing, extra = set(old) - set(new), set(new) - set(old)
            diffs.append(f"{path}: açarlar fərqlidir (itən: {sorted(missing)}, əlavə: {sorted(extra)}, sıra: {list(old) != list(new) and not missing and not extra})")
            return
        for k in old:
            _compare(old[k], new[k], f"{path}.{k}", diffs, limit)
        return
    if isinstance(old, list):
        if len(old) != len(new):
            diffs.append(f"{path}: uzunluq {len(old)} → {len(new)}")
            return
        for i, (a, b) in enumerate(zip(old, new)):
            _compare(a, b, f"{path}[{i}]", diffs, limit)
        return
    if old != new:
        diffs.append(f"{path}: {old!r} → {new!r}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--muqayise", action="store_true", help="tests/golden ilə müqayisə et (yazmır)")
    args = ap.parse_args()

    if args.muqayise:
        env_path = GOLDEN / "_ortam.json"
        if not env_path.exists():
            print("Qızıl nüsxə yoxdur: əvvəl parametrsiz işlət.")
            return 2
        incidents = json.loads(env_path.read_text(encoding="utf-8"))["incidents"]
    else:
        incidents = _read_real_incidents()

    # Windows-da sqlite bağlantıları açıq qalır; müvəqqəti qovluğu silə bilməsə, xəta sayılmır
    with tempfile.TemporaryDirectory(prefix="voltiz_golden_", ignore_cleanup_errors=True) as tmp:
        results, timings = _run(incidents, Path(tmp))

    for ws, sec in timings.items():
        print(f"  ilk təhlil {ws}: {sec:.2f} san")

    if not args.muqayise:
        GOLDEN.mkdir(parents=True, exist_ok=True)
        (GOLDEN / "_ortam.json").write_text(
            json.dumps({"incidents": incidents}, ensure_ascii=False, indent=1), encoding="utf-8")
        for name, data in results.items():
            (GOLDEN / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"Qızıl nüsxə yazıldı: {len(results)} fayl → {GOLDEN.relative_to(ROOT)}")
        return 0

    total = 0
    for name, data in results.items():
        path = GOLDEN / f"{name}.json"
        if not path.exists():
            print(f"  ✗ {name}: qızıl fayl yoxdur")
            total += 1
            continue
        diffs: list[str] = []
        _compare(json.loads(path.read_text(encoding="utf-8")), data, name, diffs)
        if diffs:
            total += len(diffs)
            print(f"  ✗ {name}: {len(diffs)}{'+' if len(diffs) >= 40 else ''} fərq")
            for d in diffs[:10]:
                print(f"      {d}")
        else:
            print(f"  ✓ {name}")
    print("NƏTİCƏ: FƏRQ YOX" if total == 0 else f"NƏTİCƏ: FƏRQ VAR ({total})")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
