"""demo-11: WhatsApp avtomatik bildiriş (CallMeBot) — şəbəkəsiz test (opener saxtadır), açar heç yerdə görünmür."""
from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from voltiz import whatsapp_gateway as wg


class _Resp(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestWhatsapp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "static").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_acarsiz_gonderilmir(self):
        calls = []
        r = wg.send("salam", self.root, opener=lambda *a, **k: calls.append(a))
        self.assertEqual(r, {"sent": False, "reason": "not_configured"})
        self.assertEqual(calls, [])
        self.assertFalse(wg.status(self.root)["configured"])

    def test_02_acarla_gonderilir_ve_acar_gorunmur(self):
        (self.root / ".env").write_text("CALLMEBOT_APIKEY=abc123\nWHATSAPP_PHONE=+994 50 000 00 00\n", encoding="utf-8")
        seen = []

        def opener(url, timeout):
            seen.append(url)
            return _Resp(b"Message queued. You will receive it in a few seconds.")

        r = wg.send("İsraf №1", self.root, opener=opener)
        self.assertTrue(r["sent"])
        self.assertNotIn("abc123", str(r))
        self.assertIn("phone=%2B994500000000", seen[0])
        st = wg.status(self.root)
        self.assertTrue(st["configured"])
        self.assertNotIn("abc123", str(st))
        self.assertEqual(st["phone"], "+99450•••0000")

    def test_03_xidmet_xetasi_ve_sebeke(self):
        (self.root / ".env").write_text("CALLMEBOT_APIKEY=k\nWHATSAPP_PHONE=+994500000000\n", encoding="utf-8")
        self.assertEqual(wg.send("x", self.root, opener=lambda u, timeout: _Resp(b"APIKey is invalid"))["reason"], "service")

        def boom(u, timeout):
            raise OSError("no net")

        self.assertEqual(wg.send("x", self.root, opener=boom)["reason"], "network")

    def test_04_nomre_mobil_configden(self):
        (self.root / ".env").write_text("CALLMEBOT_APIKEY=k\n", encoding="utf-8")
        (self.root / "static" / "mobil_config.json").write_text('{"whatsapp": "+994 51 111 22 33"}', encoding="utf-8")
        self.assertEqual(wg.config(self.root)[1], "+994511112233")


if __name__ == "__main__":
    unittest.main()
