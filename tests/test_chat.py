"""T33-lite: «Voltİz-dən soruş» (voltiz/chat.py, POST /api/sual, static/chat.js).
4 oflayn sual (şablon cavab Excel-dən); açar yoxdur → şəbəkə cəhdi yoxdur; Gemini timeout (mock) → oflayn; Gemini cavabında
kontekstdə olmayan rəqəm → oflayn; cavabdakı hər rəqəm Excel-də var; kontekst ≤ 25 sətir, xam saatlıq data yoxdur;
açar paket skanına və repoya düşmür."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voltiz import chat, teslim  # noqa: E402

FAKE_KEY = "AIza" + "Sy" + "x" * 33  # birləşdirilir ki, bu fayl özü skanerə düşməsin (AIza + 35 simvol)
HOURLY_KEYS = {"kwh", "temp", "occ", "ts", "hourly"}


def _make_xlsx(path: Path, n_find: int = 4, header: list[str] | None = None) -> None:
    """TESLIM formatında kiçik Excel (başlıq teslim.OUT_COLS — T36 faylındakı kimi; header=teslim.COLS → köhnə başlıqlar)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tapıntılar"
    ws.append(header or teslim.OUT_COLS)
    data = [
        (1, "2025-01-21", "2025-01-31", "iş saatları", 5360, "HEATER", "Soyuqda fərdi qızdırıcılar (fərziyyə)", "Fərdi qızdırıcılar", 670.0,
         "İnzibati-təsərrüfat şöbəsi", "Qızdırıcıları aşkarlayın"),
        (2, "2025-04-08", "2025-05-06", "iş saatları", 13580, "SIMUL_HC", "İsitmə və soyutma eyni anda (fərziyyə)", "İsitmə və soyutma eyni anda",
         1697.5, "BMS operatoru", "Mövsüm keçidində isitmə/soyutma kilidi qoyun"),
        (3, "2025-06-23", "2025-07-16", "iş saatları", 22560, "CHILLER_DEGRADE", "Çillerin səmərəliliyi düşür (fərziyyə)", "Çillerin səmərəliliyi",
         2820.0, "Baş energetik", "Çillerin texniki baxışı"),
        (4, "2025-11-12", "2025-11-28", "iş saatları", 8600, "OVERHEAT", "Həddən artıq isitmə (fərziyyə)", "Artıq isitmə", 1075.0,
         "BMS operatoru", "İsitmə setpointini endirin"),
    ][:n_find]
    for r in data:
        row = {c: "—" for c in teslim.COLS}
        row.update({"№": r[0], "Başlanğıc": r[1], "Son": r[2], "Günün hissəsi": r[3], "Artıq kVt·s": r[4], "Orta / maks artıq kVt": "12.5 / 30.1",
                    "Ehtimal olunan səbəb": r[6], "Tip": r[7], "AZN": r[8], "CO2 t": round(r[4] * 0.384 / 1000, 3), "Bina": "X binası",
                    "Kimə": r[9], "İlk addım": r[10], "Əminlik": "yüksək"})
        ws.append([row[c] for c in teslim.COLS])
    kwh = sum(r[4] for r in data)
    q = wb.create_sheet("Qənaət")
    q.append(["№", "Tip", "İtki, kVt·s", "Qənaət aşağı, kVt·s", "Qənaət mərkəz, kVt·s", "Qənaət yuxarı, kVt·s", "AZN aşağı", "AZN mərkəz", "AZN yuxarı"])
    for r in data:
        q.append([r[0], r[7], r[4], r[4] * 0.4, r[4] * 0.5, r[4] * 0.6, round(r[4] * 0.05, 2), round(r[4] * 0.0625, 2), round(r[4] * 0.075, 2)])
    q.append(["—", "CƏM", kwh, kwh * 0.4, kwh * 0.5, kwh * 0.6, round(kwh * 0.05, 2), round(kwh * 0.0625, 2), round(kwh * 0.075, 2)])
    q.append([])
    q.append(["Aşağı/yuxarı = M&V ssenariləri; tarif 12.5 qəpik/kVt·s, CO2 0.384 kq/kVt·s."])
    x = wb.create_sheet("Xülasə")
    x.append(["Xülasə — X binası"])
    x.append([])
    x.append(["Tapıntı sayı", len(data)])
    x.append(["İtki, kVt·s", kwh])
    x.append(["İtki, illik sərfiyyatın %-i", 3.12])
    x.append(["İtki, AZN (tarif 0.125)", round(kwh * 0.125, 2)])
    x.append(["CO₂, t (əmsal 0.384 kq/kVt·s)", round(kwh * 0.384 / 1000, 2)])
    wb.create_sheet("Metod").append(["Bənd", "Dəyər"])
    d = wb.create_sheet("Dataset keyfiyyəti")
    d.append(["Bina", "Mövzu", "Səviyyə", "Nə tapıldı", "Nə etməli"])
    d.append(["X binası", "Qısa sıçrayışlar", "MƏLUMAT", "qısa sıçrayışlar (hədddən aşağı): 2 bir günlük sətir, Σ 269 kVt·s", "—"])
    wb.save(path)


def _workbook_numbers(path: Path) -> set[float]:
    """Excel-dəki bütün rəqəmlər (xana qiymətləri + mətn xanalarındakı rəqəmlər) — chat modulundan MÜSTƏQİL oxunur."""
    out: set[float] = set()
    wb = openpyxl.load_workbook(path, data_only=True)
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            for c in row:
                if isinstance(c, (int, float)) and not isinstance(c, bool):
                    out.add(abs(float(c)))
                elif isinstance(c, str):
                    out.update(abs(x) for x in chat.numbers_in(c))
    return out


class ChatBase(unittest.TestCase):
    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp = Path(self.td.name)
        self.tdir = self.tmp / "teslim" / "20261210_120000"
        self.tdir.mkdir(parents=True)
        self.xlsx = self.tdir / chat.XLSX_NAME
        _make_xlsx(self.xlsx)
        self.ctx = chat.load_context(self.tdir)

    def tearDown(self) -> None:
        self.td.cleanup()


class TestOflayn(ChatBase):
    QUESTIONS = ["Neçə tapıntı var?", "Ən böyük israf hansıdır?", "Kim nə etməli?", "Neçə manat itirilir?"]

    def test_kohne_ve_t36_basliqlari_eyni(self) -> None:
        """T36 başlıqları («Başlanğıc tarixi», «Artıq istehlak, kVt·saat» …) və köhnə başlıqlar eyni kontekst verir."""
        old = self.tmp / "kohne"
        old.mkdir()
        _make_xlsx(old / chat.XLSX_NAME, header=teslim.COLS)
        ctx_old = chat.load_context(old)
        self.assertEqual(ctx_old["Tapıntılar"], self.ctx["Tapıntılar"])
        self.assertEqual(self.ctx["Tapıntılar"][0]["Artıq kVt·s"], 5360)
        for q in self.QUESTIONS:
            self.assertEqual(chat.ask(q, ctx_old, key="")["cavab"], chat.ask(q, self.ctx, key="")["cavab"])

    def test_dord_sual(self) -> None:
        a = {q: chat.ask(q, self.ctx, key="") for q in self.QUESTIONS}
        for r in a.values():
            self.assertEqual(r["rejim"], "oflayn")
        self.assertIn("4 tapıntı", a[self.QUESTIONS[0]]["cavab"])
        self.assertIn("50 100 kVt·s", a[self.QUESTIONS[0]]["cavab"])  # 5360+13580+22560+8600 = 50 100
        top = a[self.QUESTIONS[1]]["cavab"]
        self.assertIn("№3", top)
        self.assertIn("22 560 kVt·s", top)
        self.assertIn("(fərziyyə)", top)
        who = a[self.QUESTIONS[2]]["cavab"]
        self.assertIn("Baş energetik", who)
        self.assertIn("Çillerin texniki baxışı", who)
        money = a[self.QUESTIONS[3]]["cavab"]
        self.assertIn("6 262 AZN", money)  # 50100 × 0.125 = 6262.5 → _n yuvarlaqlaşdırır
        self.assertIn("aşağı", money)

    def test_taninmayan_sual(self) -> None:
        r = chat.ask("Sabah hava necə olacaq?", self.ctx, key="")
        self.assertEqual((r["cavab"], r["rejim"]), (chat.UNKNOWN, "oflayn"))

    def test_her_reqem_excelde_var(self) -> None:
        allowed = _workbook_numbers(self.xlsx)
        for q in self.QUESTIONS + ["Sabah hava necə olacaq?", "Neçə tapıntı?", "kimə məsuliyyət verim"]:
            ans = chat.ask(q, self.ctx, key="")["cavab"]
            for x in chat.numbers_in(ans):
                self.assertTrue(chat.number_ok(x, allowed), f"{q!r}: {x} Excel-də yoxdur — {ans}")

    def test_tapinti_yoxdur(self) -> None:
        p = self.tmp / "bos"
        p.mkdir()
        _make_xlsx(p / chat.XLSX_NAME, n_find=0)
        ctx = chat.load_context(p)
        for q in self.QUESTIONS[:3]:
            self.assertIn("yoxdur", chat.ask(q, ctx, key="")["cavab"].lower())


class TestKontekst(ChatBase):
    def test_kontekst_qisa_ve_xam_data_yox(self) -> None:
        self.assertLessEqual(len(self.ctx["Tapıntılar"]), chat.MAX_ROWS)
        self.assertEqual(len(self.ctx["Tapıntılar"]), 4)
        self.assertEqual(len(self.ctx["Qənaət"]), 5)  # 4 + CƏM
        self.assertTrue(self.ctx["Xülasə"])
        self.assertLess(len(json.dumps(self.ctx, ensure_ascii=False)), 20000)
        self.assertFalse(HOURLY_KEYS & set(self.ctx), "kontekstdə xam saatlıq data olmamalıdır")

    def test_25_sətir_limiti(self) -> None:
        wb = openpyxl.load_workbook(self.xlsx)
        ws = wb["Tapıntılar"]
        for i in range(40):
            ws.append([100 + i, "2025-01-01", "2025-01-01", "gecə", 50 + i] + ["—"] * (len(teslim.COLS) - 5))
        wb.save(self.xlsx)
        self.assertEqual(len(chat.load_context(self.tdir)["Tapıntılar"]), 25)

    def test_sistem_prompt_qaydalar(self) -> None:
        sp = chat.system_prompt(self.ctx)
        self.assertIn("uydurma", sp)
        self.assertIn("(fərziyyə)", sp)
        self.assertIn("Azərbaycanca", sp)
        self.assertIn("KONTEKST", sp)
        self.assertIn("Çillerin səmərəliliyi", sp)

    def test_teslim_secimi(self) -> None:
        root = self.tmp / "teslim"
        self.assertEqual(chat.latest_teslim(root), self.tdir)
        self.assertEqual(chat.resolve_teslim("20261210_120000", root), self.tdir)
        self.assertIsNone(chat.resolve_teslim("../../etc", root))  # yol keçidi → yalnız ad, tapılmır
        self.assertIsNone(chat.latest_teslim(self.tmp / "yoxdur"))


class TestGemini(ChatBase):
    def test_acar_yoxdur_seke_yoxdur(self) -> None:
        env = self.tmp / "bosroot"
        env.mkdir()
        (env / ".env").write_text("ENERJIGOZ_TG_TOKEN=\nGEMINI_API_KEY=\n", encoding="utf-8")
        with mock.patch.dict("os.environ", {}, clear=False) as e:
            e.pop(chat.KEY_ENV, None)
            self.assertIsNone(chat.load_api_key(env))
        with mock.patch.object(chat.urllib.request, "urlopen", side_effect=AssertionError("açar yoxdursa şəbəkə çağırılmamalıdır")):
            r = chat.ask("Neçə tapıntı var?", self.ctx, key="")
        self.assertEqual(r["rejim"], "oflayn")
        self.assertNotIn("qeyd", r)

    def test_env_faylindan_oxuyur(self) -> None:
        (self.tmp / ".env").write_text(f'# şərh\nGEMINI_API_KEY="{FAKE_KEY}"\n', encoding="utf-8")
        with mock.patch.dict("os.environ", {}, clear=False) as e:
            e.pop(chat.KEY_ENV, None)
            self.assertEqual(chat.load_api_key(self.tmp), FAKE_KEY)

    def test_timeout_oflayn(self) -> None:
        with mock.patch.object(chat.urllib.request, "urlopen", side_effect=socket.timeout("timed out")) as m, \
                self.assertLogs("voltiz.chat", level="WARNING") as lg:
            r = chat.ask("Ən böyük israf hansıdır?", self.ctx, key=FAKE_KEY)
        self.assertEqual(m.call_args.kwargs.get("timeout"), 15.0)
        self.assertEqual(r["rejim"], "oflayn")
        self.assertIn("oflayn", r["qeyd"])
        self.assertIn("22 560 kVt·s", r["cavab"])  # oflayn şablon cavabı
        blob = json.dumps(r, ensure_ascii=False) + "\n".join(lg.output)
        self.assertNotIn(FAKE_KEY, blob)
        self.assertNotIn("AIza", blob)

    def test_http_xetasi_aciri_sizdirmir(self) -> None:
        import urllib.error
        err = urllib.error.HTTPError("https://x/?key=" + FAKE_KEY, 403, "Forbidden", {}, None)  # type: ignore[arg-type]
        with mock.patch.object(chat.urllib.request, "urlopen", side_effect=err), self.assertLogs("voltiz.chat", level="WARNING") as lg:
            r = chat.ask("Neçə tapıntı var?", self.ctx, key=FAKE_KEY)
        self.assertEqual(r["rejim"], "oflayn")
        self.assertNotIn(FAKE_KEY, json.dumps(r, ensure_ascii=False) + "\n".join(lg.output))

    def test_gemini_ugurlu_ve_acar_basliqda(self) -> None:
        body = json.dumps({"candidates": [{"content": {"parts": [{"text": "Ən böyük israf №3: 22 560 kVt·s (fərziyyə)."}]}}]}).encode()
        resp = mock.MagicMock()
        resp.read.return_value = body
        resp.__enter__.return_value = resp
        with mock.patch.object(chat.urllib.request, "urlopen", return_value=resp) as m:
            r = chat.ask("Ən böyük israf hansıdır?", self.ctx, key=FAKE_KEY)
        self.assertEqual(r["rejim"], "Gemini")
        req = m.call_args.args[0]
        self.assertNotIn(FAKE_KEY, req.full_url)  # açar URL-də yox
        self.assertEqual(req.get_header("X-goog-api-key"), FAKE_KEY)  # başlıqda
        sent = json.loads(req.data.decode("utf-8"))
        self.assertIn("KONTEKST", sent["systemInstruction"]["parts"][0]["text"])
        self.assertNotIn(FAKE_KEY, req.data.decode("utf-8"))

    def test_gemini_uydurma_reqem_oflayn(self) -> None:
        r = chat.ask("Neçə manat?", self.ctx, key=FAKE_KEY, call=lambda *a, **k: "Təxminən 99 999 AZN itirilir.")
        self.assertEqual(r["rejim"], "oflayn")
        self.assertIn("kontekstdə yoxdur", r["qeyd"])
        self.assertNotIn("99 999", r["cavab"])

    def test_gemini_tarix_reqem_sayilmir(self) -> None:
        r = chat.ask("?", self.ctx, key=FAKE_KEY,
                     call=lambda *a, **k: "№2 dövrü 2025-04-08 – 2025-05-06, 13 580 kVt·s (fərziyyə).")
        self.assertEqual(r["rejim"], "Gemini")


class TestEndpoint(ChatBase):
    class _Req:
        def __init__(self, body):
            self._b = body

        async def json(self):
            if isinstance(self._b, Exception):
                raise self._b
            return self._b

    def _post(self, body):
        resp = asyncio.run(chat.api_sual(self._Req(body)))
        return resp.status_code, json.loads(resp.body)

    def test_endpoint(self) -> None:
        with mock.patch.object(chat, "TESLIM_DIR", self.tmp / "teslim"), mock.patch.dict("os.environ", {chat.KEY_ENV: ""}):
            code, j = self._post({"sual": "Neçə tapıntı var?"})
            self.assertEqual(code, 200)
            self.assertEqual((j["rejim"], j["teslim"]), ("oflayn", "20261210_120000"))
            self.assertIn("4 tapıntı", j["cavab"])
            self.assertEqual(self._post({"sual": "  "})[0], 400)
            self.assertEqual(self._post(ValueError("x"))[0], 400)
            code, j = self._post({"sual": "Neçə tapıntı?", "teslim": "../../Windows"})
            self.assertEqual(j["cavab"], chat.NO_RESULT)

    def test_nəticə_yoxdur(self) -> None:
        with mock.patch.object(chat, "TESLIM_DIR", self.tmp / "yoxdur"):
            code, j = self._post({"sual": "Neçə tapıntı var?"})
        self.assertEqual((code, j["cavab"]), (200, chat.NO_RESULT))

    def test_route_serverde_ve_index(self) -> None:
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('Route("/api/sual", chat.api_sual, methods=["POST"])', src)
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('id="voltizChat"'), 1)
        self.assertEqual(html.count("/static/chat.js"), 1)
        self.assertTrue((ROOT / "static" / "chat.js").is_file())


class TestSirr(unittest.TestCase):
    def test_paket_skaneri_gemini_acarini_tutur(self) -> None:
        spec = importlib.util.spec_from_file_location("paket_t", ROOT / "scripts" / "paket.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        names = {n for n, rx in mod.SECRET_PATTERNS if rx.search(FAKE_KEY.encode())}
        self.assertIn("Google/Gemini API açarı", names)
        self.assertTrue(any(rx.search(f"GEMINI_API_KEY={FAKE_KEY}".encode()) for _, rx in mod.SECRET_PATTERNS))
        # boş nümunə (.env.example) skanerə düşmür
        ex = (ROOT / ".env.example").read_bytes()
        self.assertFalse([n for n, rx in mod.SECRET_PATTERNS if rx.search(ex)])

    def test_izlenen_fayllarda_acar_yoxdur(self) -> None:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout.splitlines()
        pat = re.compile(rb"AIza[0-9A-Za-z_-]{35}")
        bad = [f for f in out if (ROOT / f).is_file() and (ROOT / f).stat().st_size < 3_000_000 and pat.search((ROOT / f).read_bytes())]
        self.assertEqual(bad, [])

    def test_chat_js_html_yazmir(self) -> None:
        js = (ROOT / "static" / "chat.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", js)  # cavab textContent/createTextNode ilə
        self.assertNotIn("cdn.", js)
        self.assertNotIn("googleapis", js)  # brauzer birbaşa Gemini-yə getmir, açar yalnız serverdədir


if __name__ == "__main__":
    unittest.main()
