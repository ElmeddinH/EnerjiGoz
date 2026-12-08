"""SQLite Əməliyyat Verilənlər Bazası — İş Mühitləri, İnsident Biletləri, Analitik Qeydləri və Audit Jurnalı."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Any

from .forensics import ForensicsBundle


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
            """)

    def upsert_workspace(
        self, ws_id: str, name: str, data_path: str, equip_path: str | None,
        area_m2: float, floors: int, rooms_per_floor: int
    ) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conn() as con:
            con.execute("""
                INSERT INTO workspaces (ws_id, name, data_path, equip_path, area_m2, floors, rooms_per_floor, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ws_id) DO UPDATE SET
                    name=excluded.name, data_path=excluded.data_path, equip_path=excluded.equip_path,
                    area_m2=excluded.area_m2, floors=excluded.floors, rooms_per_floor=excluded.rooms_per_floor
            """, (ws_id, name, data_path, equip_path, area_m2, floors, rooms_per_floor, now))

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
            for old_no in set(existing.keys()) - active_nos:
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
                "SELECT finding_no, intervention_date, actor, status FROM incidents WHERE ws_id=? AND status='fixed'",
                (ws_id,),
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
