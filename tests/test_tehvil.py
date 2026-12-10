"""demo-11: təhvil cədvəli paneli (/api/tehvil) və chatbotun audit mənbəyi — yalnız oxuyur, rəqəmlər fayldandır."""
from __future__ import annotations

import unittest
from pathlib import Path

from voltiz import chat, tehvil

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(tehvil.TEHVIL_XLSX.is_file(), "təhvil cədvəli yoxdur")
class TestTehvil(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tehvil.load()
        cls.ctx = tehvil.chat_context(cls.data)

    def test_01_cedvel(self):
        d = self.data
        self.assertTrue(d["mövcud"])
        self.assertEqual(d["sütunlar"], tehvil.COLS)
        self.assertLessEqual(d["say"], 25)
        self.assertEqual(d["cəm_kvts"], round(sum(r[tehvil.KWH] for r in d["sətirlər"])))
        self.assertEqual(sum(d["hissələr"].values()), d["cəm_kvts"])
        self.assertEqual([r["№"] for r in d["sətirlər"]], list(range(1, d["say"] + 1)))

    def test_02_fayl_yoxdur(self):
        d = tehvil.load(ROOT / "yoxdur.xlsx")
        self.assertFalse(d["mövcud"])
        self.assertEqual(d["say"], 0)

    def test_03_chat_say_ve_boyuk(self):
        a = chat.offline_answer("Neçə tapıntı var?", self.ctx)
        self.assertIn(f"{self.data['say']} tapıntı", a)
        top = max(self.data["sətirlər"], key=lambda r: r[tehvil.KWH])
        self.assertIn(f"№{top['№']}", chat.offline_answer("Ən böyük israf hansıdır?", self.ctx))

    def test_04_chat_hisse(self):
        for q, part in (("Gecə israfı nə qədərdir?", "gecə"), ("Həftə sonu israf?", "qeyri-iş günü"),
                        ("Axşam nə qədər?", "axşam")):
            a = chat.offline_answer(q, self.ctx)
            if part in self.data["hissələr"]:
                self.assertIn(f"«{part}»", a)
                self.assertIn(chat._n(self.data["hissələr"][part]), a)

    def test_05_chat_tarix_ve_sebeb(self):
        r0 = self.data["sətirlər"][0]
        y, m, d = str(r0["Başlanğıc tarixi"])[:10].split("-")
        a = chat.offline_answer(f"{d}.{m} nə olub?", self.ctx)
        self.assertIn(f"№{r0['№']}", a)
        self.assertIn("fərziyyə", chat.offline_answer("Səbəb nədir?", self.ctx))
        self.assertEqual(chat.offline_answer("Hava necədir?", self.ctx), chat.UNKNOWN)

    def test_06_route_ve_ui(self):
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('Route("/api/tehvil", tehvil.api_tehvil, methods=["GET"])', src)
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="wbTehvilPanel"', html)
        self.assertIn("/static/tehvil.js", html)
        self.assertIn("/static/mobil.js", html)
        js = (ROOT / "static" / "mobil.js").read_text(encoding="utf-8")
        self.assertIn("NÜMAYİŞ", js)  # simulyasiya olduğu ekranda yazılır
        self.assertNotIn("innerHTML", js)


@unittest.skipUnless(tehvil.EG_DATASET.is_file(), "v3 dataseti yoxdur")
class TestAuditKomekci(unittest.TestCase):
    """İlkinin oflayn köməkçisi (enerjigoz_v3/enerjigoz/assistant.py) chatbotun birinci mənbəyidir."""

    @classmethod
    def setUpClass(cls):
        tehvil._eg_compute()

    def test_01_hazir_ve_cavab(self):
        self.assertTrue(tehvil.eg_ready(), tehvil._EG.get("err"))
        for q in ("Ən böyük itki hansıdır?", "Mart ayında nə olub?", "Həftə sonu nə qədər itki var?"):
            a = tehvil.eg_answer(q)
            self.assertTrue(a and len(a) > 20, q)

    def test_02_tanimadigi_sual(self):
        self.assertIsNone(tehvil.eg_answer("Hava necədir?"))


if __name__ == "__main__":
    unittest.main()
