#!/usr/bin/env python3
"""Nümayiş üçün təmiz baza: data/voltiz.db arxivlənir, yenisi qurulur, demo hekayəsi yazılır (T2-b).

  .venv\\Scripts\\python scripts/demo_hazirla.py        (və ya DEMO_HAZIRLA.bat)

Addımlar:
  1. Server işləyirsə (127.0.0.1:8090) dayanır — əvvəl serveri bağla.
  2. data/voltiz.db → data/_arxiv/voltiz_<tarix-saat>.db (sqlite backup API ilə).
  3. Təmiz baza: default iş mühitləri (A, B) qurulur və təhlil olunur, insidentlər tapıntılardan yaranır.
     Telegram abunəçiləri və Telegram offseti (kv_meta) köhnə bazadan köçürülür — köhnə düymə basışları təkrar oxunmasın.
  4. Demo hekayəsi (A binası): №3 və №4 "Tədbir görüldü" + tarix + icraçı + qeyd; qalanları açıq.
     Tapıntı kodu gözlənilən deyilsə, skript heç nə yazmadan dayanır.
  5. Audit jurnalında yalnız bu iki hadisə qalır.

Testlər bu bazaya toxunmur (öz müvəqqəti bazalarını yaradırlar).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import socket
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB = DATA / "voltiz.db"
ARXIV = DATA / "_arxiv"
WS_DEMO = "a_binasi_2025"

# (tapıntı №, gözlənilən kod, tədbir tarixi, icraçı, qeyd) — xronoloji sıra ilə
DEMO_STORY = [
    (3, "SIMUL_HC", "2025-05-06", "Baş energetik", "BMS-də isitmə/soyutma ölü zonası 2°C qoyuldu"),
    (4, "CHILLER_DEGRADE", "2025-07-17", "Soyutma servis podratçısı", "Kondensator təmizləndi, freon dolduruldu"),
]


def _server_running(port: int = 8090) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _archive() -> tuple[Path | None, list[tuple], list[tuple]]:
    """Köhnə bazanı arxivləyir; Telegram abunəçilərini və meta açarları qaytarır."""
    if not DB.exists():
        return None, [], []
    ARXIV.mkdir(parents=True, exist_ok=True)
    dst = ARXIV / f"voltiz_{datetime.now():%Y%m%d_%H%M%S}.db"
    src = sqlite3.connect(DB)
    try:
        out = sqlite3.connect(dst)
        with out:
            src.backup(out)
        out.close()
        chats = meta = []
        try:
            chats = src.execute("SELECT chat_id, name, joined_at FROM telegram_chats").fetchall()
            meta = src.execute("SELECT k, v FROM kv_meta").fetchall()
        except sqlite3.OperationalError:
            pass
    finally:
        src.close()
    for p in (DB, DB.with_name(DB.name + "-wal"), DB.with_name(DB.name + "-shm")):
        if p.exists():
            p.unlink()
    return dst, chats, meta


def main() -> int:
    if _server_running():
        print("✗ Server işləyir (127.0.0.1:8090). Əvvəl serveri bağla, sonra bu skripti yenidən işlət.")
        return 2

    dst, chats, meta = _archive()
    print(f"  arxiv: {dst if dst else 'köhnə baza yox idi'}")

    sys.path.insert(0, str(ROOT))
    import server  # data/voltiz.db-ni (indi yoxdur) təmiz yaradır

    store = server.STORE
    with store._conn() as con:
        con.executemany("INSERT OR REPLACE INTO telegram_chats (chat_id, name, joined_at) VALUES (?, ?, ?)", chats)
        con.executemany("INSERT OR REPLACE INTO kv_meta (k, v) VALUES (?, ?)", meta)
    print(f"  Telegram: {len(chats)} abunəçi, {len(meta)} meta açar köçürüldü")

    server._bootstrap_default_workspaces()
    for ws in server.DEFAULT_WS_IDS:
        ctx = server._get_analyzed_workspace(ws)
        print(f"  təhlil: {ws} — {len(ctx['bundle'].findings)} tapıntı")

    codes = {f.no: f.code for f in server._get_analyzed_workspace(WS_DEMO)["bundle"].findings}
    for no, code, *_ in DEMO_STORY:
        if codes.get(no) != code:
            print(f"✗ {WS_DEMO} №{no}: gözlənilən {code}, tapılan {codes.get(no)} — demo hekayəsi yazılmadı.")
            return 1

    with store._conn() as con:
        con.execute("DELETE FROM audit_log")
    for no, _code, iv_date, actor, note in DEMO_STORY:
        store.update_incident(WS_DEMO, no, "fixed", intervention_date=iv_date, actor=actor, notes=note)
        print(f"  №{no}: fixed · {iv_date} · {actor}")

    from voltiz import mv_esco
    ctx = server._get_analyzed_workspace(WS_DEMO)
    mv = mv_esco.compute_mv_and_passport(ctx["bds"], ctx["model"], ctx["bundle"], interventions=store.interventions_map(WS_DEMO))
    sm = mv["acts_summary"]
    print(f"  M&V ({WS_DEMO}): {sm['total']} epizoddan {sm['confirmed']}-də sayğac normala qayıtdı · "
          f"{sm['verified']}-i tədbirlə təsdiqli · tədbirlə təsdiqlənmiş qənaət {sm['verified_savings_kwh']} kVt·s")
    for a in mv["acts"]:
        print(f"    №{a['no']} {a['code']}: {a['status']}")
    print(f"  canlı insident: {store.count_live_incidents()}")  # T17-0d: təmiz bazada 0 (canlı axın № ≥ 1001)
    print("✓ Demo bazası hazırdır. Serveri işə sal (VoltIz_BASLAT.bat), brauzerdə Ctrl+F5.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
