"""F1: canlı sayğac axını — validasiya, təmiz axın, nasazlıq aşkarlanması, insident, Telegram (token yoxdursa cəhd yox), POST sürəti.

Testlər real data/voltiz.db-yə toxunmur: hər test öz müvəqqəti bazasını işlədir.
"""
from __future__ import annotations

import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import requests

import server
from voltiz import live, storage, telegram_gateway

WS = "a_binasi_2025"
CLEAN_START = "2025-10-15"   # A-da tapıntısız 14 günlük pəncərə (bütün il üzrə yanlış xəbərdarlıq tezliyi HESABAT F1-də)
FAULT_START = "2025-02-26"   # tapıntısız pəncərə; nasazlıq 3-cü gündən


def _rows(h, start: str, days: int, add=None) -> list[dict]:
    sel = h[(h["ts"] >= start)].head(24 * days)
    out = []
    for j, r in enumerate(sel.itertuples()):
        out.append({"ts": f"{r.ts:%Y-%m-%d %H}:00", "kwh": float(r.kwh) + (add(j, r) if add else 0.0),
                    "temp": float(r.temp), "occ": float(r.occ), "work": bool(r.work)})
    return out


class TestLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ctx = server._get_analyzed_workspace(WS)
        cls.h = cls.ctx["bundle"].hourly
        cls.sig = live.sigma_by_regime(cls.h)

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.store = storage.OperationalStore(Path(self.tmp.name) / "t.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _stream(self, rows, on_alert=None) -> list[dict]:
        alerts = []
        for r in rows:  # bir-bir, simulyator kimi
            res = live.process(self.store, WS, self.ctx["model"], self.sig, live.validate(r), on_alert=on_alert)
            alerts += [dict(a, _i=len(alerts)) for a in res["alerts"]]
        return alerts

    def test_01_validation(self) -> None:
        ok = {"ts": "2025-07-01 14:00", "kwh": 500.0, "temp": 33.0, "occ": 1100, "work": True}
        self.assertEqual(len(live.validate(ok)), 1)
        self.assertEqual(len(live.validate([ok, dict(ok, ts="2025-07-01 15:00")])), 2)
        bad = [
            dict(ok, ts="2025-07-01 14:30"), dict(ok, ts="01.07.2025 14:00"), dict(ok, ts=20250701),
            dict(ok, kwh="500"), dict(ok, kwh=-1), dict(ok, kwh=float("nan")), dict(ok, temp=99),
            dict(ok, work="true"), dict(ok, work=1), {k: v for k, v in ok.items() if k != "occ"},
            [], [ok, ok], "salam", [ok] * (live.MAX_ROWS_PER_POST + 1),
        ]
        for b in bad:
            with self.assertRaises(live.LiveError, msg=repr(b)[:80]):
                live.validate(b)
        # son qəbul edilmiş saatdan əvvəlki saat — rədd
        live.process(self.store, WS, self.ctx["model"], self.sig, live.validate(ok))
        with self.assertRaises(live.LiveError):
            live.process(self.store, WS, self.ctx["model"], self.sig, live.validate(ok))

    def test_02_clean_14_days_no_alert(self) -> None:
        alerts = self._stream(_rows(self.h, CLEAN_START, 14))
        self.assertEqual(alerts, [])
        snap = live.snapshot(self.store, WS, 72, self.sig, False)
        self.assertEqual(len(snap["t"]), 72)
        self.assertTrue(all(c <= live.CUSUM_H_SIGMA for c in snap["cusum"]))

    def test_03_night_ac_detected_incident_created(self) -> None:
        f0 = 48

        def add(j, r):
            return 25.0 if (j >= f0 and r.h in live.NIGHT_HOURS) else 0.0

        rows = _rows(self.h, FAULT_START, 14, add)
        first_fault = next(j for j, r in enumerate(rows) if j >= f0 and int(r["ts"][11:13]) in live.NIGHT_HOURS)
        incidents = []

        def on_alert(a):
            no = self.store.create_live_incident(WS, f"Canlı xəbərdarlıq: {a['kind']}", f"{a['run_start']} → {a['ts']}",
                                                 "canlı axın", a["excess_kwh"], "Növbətçi energetik")
            incidents.append(no)
            return {"incident_no": no, "telegram": "Telegram qoşulmayıb"}

        alerts = []
        for j, r in enumerate(rows):
            res = live.process(self.store, WS, self.ctx["model"], self.sig, live.validate(r), on_alert=on_alert)
            alerts += [(j, a) for a in res["alerts"]]
        night = [(j, a) for j, a in alerts if j >= first_fault and "gecə" in a["kind"]]
        self.assertTrue(night, alerts)
        self.assertLessEqual(night[0][0] - first_fault, 48)   # ≤ 48 sim-saat
        self.assertGreaterEqual(night[0][1]["excess_kw"], 10)
        # İnsident yaranıb (№ ≥ 1000), hər gecə yeni insident açılmır — eyni epizod birləşir
        self.assertTrue(incidents and all(n > storage.LIVE_NO_BASE for n in incidents))
        night_incidents = {a["incident_no"] for _, a in night}
        self.assertLessEqual(len(night_incidents), 3, night_incidents)
        with self.store._conn() as con:
            rows_db = con.execute("SELECT finding_no, code FROM incidents WHERE ws_id=? AND finding_no>=?", (WS, storage.LIVE_NO_BASE)).fetchall()
        self.assertEqual({r["finding_no"] for r in rows_db}, set(incidents))
        # sync_incidents canlı insidentləri silmir
        self.store.sync_incidents(WS, self.ctx["bundle"])
        with self.store._conn() as con:
            n_live = con.execute("SELECT COUNT(*) FROM incidents WHERE ws_id=? AND finding_no>=?", (WS, storage.LIVE_NO_BASE)).fetchone()[0]
        self.assertEqual(n_live, len(incidents))

    def test_04_no_token_no_telegram_attempt(self) -> None:
        a = {"ts": "2025-03-01 02:00", "run_start": "2025-03-01 00:00", "run_hours": 3, "excess_kw": 25.0, "excess_kwh": 75.0,
             "kind": "gecə yükü — kondisioner/işıq söndürülmür? (fərziyyə)"}
        old = server.STORE
        server.STORE = self.store
        try:
            with mock.patch.object(telegram_gateway, "load_bot_token", return_value=None), \
                 mock.patch.object(telegram_gateway, "tg_api_call", side_effect=AssertionError("göndərmə cəhdi olmamalıdır")) as tg:
                out = server._live_on_alert(WS, self.ctx)(a)
            tg.assert_not_called()
        finally:
            server.STORE = old
        self.assertEqual(out["telegram"], "Telegram qoşulmayıb")
        self.assertGreater(out["incident_no"], storage.LIVE_NO_BASE)


class TestLiveApi(unittest.TestCase):
    def test_api_post_get_speed(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        old = server.STORE
        server.STORE = storage.OperationalStore(Path(tmp.name) / "api.db")
        server.STORE.upsert_workspace(**{k: old.get_workspace(WS)[k] for k in ("ws_id", "name", "data_path", "equip_path", "area_m2", "floors", "rooms_per_floor")})
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        import uvicorn

        uv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="error"))
        th = threading.Thread(target=uv.run, daemon=True)
        th.start()
        try:
            for _ in range(200):
                if uv.started:
                    break
                time.sleep(0.05)
            url = f"http://127.0.0.1:{port}/api/workspaces/{WS}/live"
            requests.get(url, timeout=600).raise_for_status()  # təhlil hazır olsun
            r = requests.post(url, json={"ts": "2025-07-01 14:30", "kwh": 1, "temp": 1, "occ": 1, "work": True}, timeout=30)
            self.assertEqual(r.status_code, 400)
            self.assertIn("YYYY-MM-DD HH:00", r.json()["error"])
            self.assertEqual(requests.post(url, data="x", timeout=30).status_code, 400)
            self.assertEqual(requests.get(url, params={"hours": 0}, timeout=30).status_code, 400)
            times = []
            with mock.patch.object(telegram_gateway, "load_bot_token", return_value=None):
                for i in range(24):
                    body = {"ts": f"2025-10-15 {i:02d}:00", "kwh": 60.0 + i, "temp": 18.0, "occ": 5.0, "work": True}
                    t0 = time.perf_counter()
                    rr = requests.post(url + ("?reset=1" if i == 0 else ""), json=body, timeout=30)
                    times.append(time.perf_counter() - t0)
                    self.assertEqual(rr.status_code, 200, rr.text)
            self.assertLess(float(np.median(times)), 0.2)
            self.assertLess(max(times), 0.2)
            g = requests.get(url, params={"hours": 72}, timeout=30).json()
            self.assertEqual(len(g["t"]), 24)
            self.assertTrue(g["live"])
            self.assertIn("Modbus/BACnet", g["source"])
            self.assertEqual(g["params"]["k_sigma"], 0.5)
            self.assertEqual(g["params"]["h_sigma"], 5.0)
        finally:
            uv.should_exit = True
            th.join(timeout=10)
            server.STORE = old
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
