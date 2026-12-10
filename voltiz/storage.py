"""SQLite Əməliyyat Verilənlər Bazası — İş Mühitləri, İnsident Biletləri, Analitik Qeydləri və Audit Jurnalı."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Any

from .forensics import ForensicsBundle


LIVE_NO_BASE = 1000  # F1: canlı xəbərdarlıq insidentləri №1001, №1002, … (tapıntı nömrələri ilə qarışmır)


class OperationalStore:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        with self._conn() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS workspaces (
                    ws_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    data_path TEXT NOT NULL,
                    equip_path TEXT,
                    area_m2 REAL NOT NULL,
                    floors INTEGER NOT NULL,
                    rooms_per_floor INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS incidents (
                    ws_id TEXT NOT NULL,
                    finding_no INTEGER NOT NULL,
                    code TEXT NOT NULL,
                    title TEXT NOT NULL,
                    period TEXT NOT NULL,
                    part TEXT NOT NULL,
                    waste_kwh REAL NOT NULL,
                    owner TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    intervention_date TEXT,
                    actor TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    checklist_done TEXT DEFAULT '[]',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (ws_id, finding_no)
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ws_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS telegram_chats (
                    chat_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    joined_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kv_meta (
                    k TEXT PRIMARY KEY,
                    v TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS live_readings (
                    ws_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    kwh REAL NOT NULL,
                    temp REAL NOT NULL,
                    occ REAL NOT NULL,
                    work INTEGER NOT NULL,
                    expected REAL NOT NULL,
                    resid REAL NOT NULL,
                    sigma REAL NOT NULL,
                    cusum REAL NOT NULL,
                    state REAL NOT NULL,
                    run_start TEXT,
                    alert INTEGER NOT NULL DEFAULT 0,
                    received_at TEXT NOT NULL,
                    PRIMARY KEY (ws_id, ts)
                );
                CREATE TABLE IF NOT EXISTS live_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ws_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    run_start TEXT NOT NULL,
                    run_hours INTEGER NOT NULL,
                    excess_kw REAL NOT NULL,
                    excess_kwh REAL NOT NULL,
                    kind TEXT NOT NULL,
                    incident_no INTEGER,
                    telegram TEXT NOT NULL,
                    repeats INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
            """)
            # F1 miqrasiya: köhnə live_alerts cədvəlində repeats sütunu olmaya bilər
            cols = {r["name"] for r in con.execute("PRAGMA table_info(live_alerts)").fetchall()}
            if "repeats" not in cols:
                con.execute("ALTER TABLE live_alerts ADD COLUMN repeats INTEGER NOT NULL DEFAULT 0")
            # T34 miqrasiya: 3D bina girişinin mənşəyi (JSON: sertli, qeydler) — köhnə bazada yoxdur
            cols = {r["name"] for r in con.execute("PRAGMA table_info(workspaces)").fetchall()}
            if "bina_info" not in cols:
                con.execute("ALTER TABLE workspaces ADD COLUMN bina_info TEXT")

    def upsert_workspace(
        self, ws_id: str, name: str, data_path: str, equip_path: str | None,
        area_m2: float, floors: int, rooms_per_floor: int, bina_info: str | None = None
    ) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as con:
            con.execute("""
                INSERT INTO workspaces (ws_id, name, data_path, equip_path, area_m2, floors, rooms_per_floor, created_at, bina_info)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ws_id) DO UPDATE SET
                    name=excluded.name, data_path=excluded.data_path, equip_path=excluded.equip_path,
                    area_m2=excluded.area_m2, floors=excluded.floors, rooms_per_floor=excluded.rooms_per_floor,
                    bina_info=excluded.bina_info
            """, (ws_id, name, data_path, equip_path, area_m2, floors, rooms_per_floor, now, bina_info))

    def list_workspaces(self) -> list[dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute("SELECT * FROM workspaces ORDER BY created_at ASC").fetchall()
            return [dict(r) for r in rows]

    def get_workspace(self, ws_id: str) -> dict[str, Any] | None:
        with self._conn() as con:
            r = con.execute("SELECT * FROM workspaces WHERE ws_id = ?", (ws_id,)).fetchone()
            return dict(r) if r else None

    def sync_incidents(self, ws_id: str, bundle: ForensicsBundle) -> list[dict[str, Any]]:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as con:
            existing = {
                int(r["finding_no"]): dict(r)
                for r in con.execute("SELECT * FROM incidents WHERE ws_id = ?", (ws_id,)).fetchall()
            }
            active_nos = {f.no for f in bundle.findings}
            # F1: canlı axının insidentləri (№ ≥ LIVE_NO_BASE) tapıntılardan gəlmir — silinmir
            for old_no in {no for no in existing if no < LIVE_NO_BASE} - active_nos:
                con.execute("DELETE FROM incidents WHERE ws_id = ? AND finding_no = ?", (ws_id, old_no))

            for f in bundle.findings:
                period = f"{f.start:%Y-%m-%d} → {f.end:%Y-%m-%d}"
                if f.no in existing:
                    con.execute("""
                        UPDATE incidents SET code=?, title=?, period=?, part=?, waste_kwh=?, owner=?
                        WHERE ws_id=? AND finding_no=?
                    """, (f.code, f.cause_text, period, f.part, f.waste_kwh, f.owner, ws_id, f.no))
                else:
                    con.execute("""
                        INSERT INTO incidents (ws_id, finding_no, code, title, period, part, waste_kwh, owner, status, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                    """, (ws_id, f.no, f.code, f.cause_text, period, f.part, f.waste_kwh, f.owner, now))

            rows = con.execute("SELECT * FROM incidents WHERE ws_id = ? ORDER BY finding_no ASC", (ws_id,)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["checklist_done"] = json.loads(d.get("checklist_done") or "[]")
                except ValueError:
                    d["checklist_done"] = []
                out.append(d)
            return out

    def update_incident(
        self,
        ws_id: str,
        finding_no: int,
        status: str,
        intervention_date: str | None = None,
        actor: str = "",
        notes: str | None = None,
        checklist_done: list[int] | None = None,
    ) -> dict[str, Any] | None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as con:
            cur = con.execute("SELECT * FROM incidents WHERE ws_id=? AND finding_no=?", (ws_id, finding_no)).fetchone()
            if not cur:
                return None
            new_notes = notes if notes is not None else cur["notes"]
            new_chk = json.dumps(checklist_done) if checklist_done is not None else cur["checklist_done"]
            new_iv = intervention_date if intervention_date is not None else cur["intervention_date"]
            if status == "open":
                new_iv = None
            con.execute("""
                UPDATE incidents
                SET status=?, intervention_date=?, actor=?, notes=?, checklist_done=?, updated_at=?
                WHERE ws_id=? AND finding_no=?
            """, (status, new_iv, actor, new_notes, new_chk, now, ws_id, finding_no))
            con.execute("""
                INSERT INTO audit_log (ws_id, event_type, detail, created_at)
                VALUES (?, 'incident_update', ?, ?)
            """, (ws_id, f"Tapıntı №{finding_no} → {status} ({actor or 'icraçı yazılmayıb'})" + (f" [tarix: {new_iv}]" if new_iv else ""), now))
            updated = dict(con.execute("SELECT * FROM incidents WHERE ws_id=? AND finding_no=?", (ws_id, finding_no)).fetchone())
            updated["checklist_done"] = json.loads(updated.get("checklist_done") or "[]")
            return updated

    def interventions_map(self, ws_id: str) -> dict[int, dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute(
                # T17-0a: canlı insidentlər (№ ≥ LIVE_NO_BASE) M&V aktlarına və sayğaclara düşmür
                "SELECT finding_no, intervention_date, actor, status FROM incidents WHERE ws_id=? AND status='fixed' AND finding_no < ?",
                (ws_id, LIVE_NO_BASE),
            ).fetchall()
            out = {}
            for r in rows:
                if r["intervention_date"]:
                    out[int(r["finding_no"])] = {
                        "intervention_date": r["intervention_date"],
                        "actor": r["actor"] or "",  # boşdursa boş: "tədbirlə təsdiq" üçün icraçı lazımdır (T2)
                        "status": r["status"],
                    }
            return out

    def get_audit_log(self, ws_id: str, limit: int = 25) -> list[dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute(
                "SELECT * FROM audit_log WHERE ws_id=? ORDER BY id DESC LIMIT ?",
                (ws_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def log_event(self, ws_id: str, event_type: str, detail: str) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as con:
            con.execute("INSERT INTO audit_log (ws_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
                        (ws_id, event_type, detail, now))

    # Telegram subscribers & offset
    def list_tg_chats(self) -> list[dict[str, Any]]:
        with self._conn() as con:
            return [dict(r) for r in con.execute("SELECT * FROM telegram_chats ORDER BY joined_at ASC").fetchall()]

    def add_tg_chat(self, chat_id: str, name: str) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as con:
            con.execute(
                "INSERT INTO telegram_chats (chat_id, name, joined_at) VALUES (?, ?, ?) ON CONFLICT(chat_id) DO UPDATE SET name=excluded.name",
                (str(chat_id), name, now),
            )

    def remove_tg_chat(self, chat_id: str) -> None:
        with self._conn() as con:
            con.execute("DELETE FROM telegram_chats WHERE chat_id=?", (str(chat_id),))

    def get_meta(self, key: str, default: str = "") -> str:
        with self._conn() as con:
            r = con.execute("SELECT v FROM kv_meta WHERE k=?", (key,)).fetchone()
            return str(r["v"]) if r else default

    def set_meta(self, key: str, val: str) -> None:
        with self._conn() as con:
            con.execute("INSERT INTO kv_meta (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, str(val)))

    # ------------------------------------------------------------------ F1: canlı sayğac axını
    def live_reset(self, ws_id: str) -> None:
        with self._conn() as con:
            con.execute("DELETE FROM live_readings WHERE ws_id = ?", (ws_id,))
            con.execute("DELETE FROM live_alerts WHERE ws_id = ?", (ws_id,))

    def live_last(self, ws_id: str) -> dict[str, Any] | None:
        with self._conn() as con:
            r = con.execute("SELECT * FROM live_readings WHERE ws_id = ? ORDER BY ts DESC LIMIT 1", (ws_id,)).fetchone()
            return dict(r) if r else None

    def live_insert(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        cols = list(rows[0].keys())
        with self._conn() as con:
            con.executemany(f"INSERT INTO live_readings ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                            [tuple(r[c] for c in cols) for r in rows])

    def live_recent(self, ws_id: str, hours: int) -> list[dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute("SELECT * FROM live_readings WHERE ws_id = ? ORDER BY ts DESC LIMIT ?", (ws_id, int(hours))).fetchall()
            return [dict(r) for r in reversed(rows)]

    def live_add_alert(self, alert: dict[str, Any]) -> int:
        cols = list(alert.keys())
        with self._conn() as con:
            cur = con.execute(f"INSERT INTO live_alerts ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                              tuple(alert[c] for c in cols))
            return int(cur.lastrowid)

    def live_merge_alert(self, alert_id: int, ts: str, add_hours: int, add_kwh: float) -> dict[str, Any]:
        """Davam edən epizod: eyni tipli təkrar xəbərdarlıq mövcud xəbərdarlığa və insidentə birləşir."""
        with self._conn() as con:
            con.execute("UPDATE live_alerts SET ts=?, run_hours=run_hours+?, excess_kwh=ROUND(excess_kwh+?, 1), repeats=repeats+1 WHERE id=?",
                        (ts, int(add_hours), float(add_kwh), int(alert_id)))
            con.execute("UPDATE live_alerts SET excess_kw=ROUND(excess_kwh*1.0/MAX(run_hours, 1), 1) WHERE id=?", (int(alert_id),))
            a = dict(con.execute("SELECT * FROM live_alerts WHERE id=?", (int(alert_id),)).fetchone())
            if a.get("incident_no"):
                con.execute("UPDATE incidents SET period=?, waste_kwh=?, updated_at=? WHERE ws_id=? AND finding_no=?",
                            (f"{a['run_start']} → {ts}", a["excess_kwh"], datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                             a["ws_id"], a["incident_no"]))
            return a

    def live_alerts(self, ws_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute("SELECT * FROM live_alerts WHERE ws_id = ? ORDER BY id DESC LIMIT ?", (ws_id, int(limit))).fetchall()
            return [dict(r) for r in rows]

    def count_live_incidents(self, ws_id: str | None = None) -> int:
        """Canlı axının insidentləri (№ ≥ LIVE_NO_BASE) — rəsmi saylara düşmür; DEMO_HAZIRLA 0 çap edir."""
        with self._conn() as con:
            if ws_id is None:
                r = con.execute("SELECT COUNT(*) FROM incidents WHERE finding_no >= ?", (LIVE_NO_BASE,)).fetchone()
            else:
                r = con.execute("SELECT COUNT(*) FROM incidents WHERE ws_id = ? AND finding_no >= ?", (ws_id, LIVE_NO_BASE)).fetchone()
            return int(r[0])

    def create_live_incident(self, ws_id: str, title: str, period: str, part: str, waste_kwh: float, owner: str) -> int:
        """Canlı xəbərdarlıqdan insident: № = LIVE_NO_BASE + n (sync_incidents onu silmir)."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as con:
            r = con.execute("SELECT MAX(finding_no) AS m FROM incidents WHERE ws_id = ? AND finding_no >= ?", (ws_id, LIVE_NO_BASE)).fetchone()
            no = max(int(r["m"] or LIVE_NO_BASE), LIVE_NO_BASE) + 1
            con.execute("""
                INSERT INTO incidents (ws_id, finding_no, code, title, period, part, waste_kwh, owner, status, updated_at)
                VALUES (?, ?, 'LIVE', ?, ?, ?, ?, ?, 'open', ?)
            """, (ws_id, no, title, period, part, waste_kwh, owner, now))
        self.log_event(ws_id, "live_alert", f"Canlı xəbərdarlıq → İnsident №{no}: {title}")
        return no
