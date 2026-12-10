"""T34-A: başqa kompüterdə işləmə — fayl yolu (boşluq, ə/ş/ı, mötərizə), fərqli cwd, .venv-siz Python, kodlaşma.

Real sınaq (PAKET zip → C:\\Temp\\Volt Iz test, Elməddin Şəkili, 207 simvolluq yol, iç-içə Downloads,
sistem Python) əl ilə aparılıb; burada avtomatlaşdırıla bilən hissə: .bat qaydaları, python_tap.bat,
TESLIM.bat unicode yolda başqa cwd-dən, cli.py --out defoltu, mətn I/O-da encoding.
"""
from __future__ import annotations

import ast
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
DATA_A = ROOT / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx"
WINDOWS = os.name == "nt"
# Python işə salan .bat-lar ortaq seçicidən keçməlidir (QURASDIRMA_OFLAYN .venv-i özü yaradır)
PY_BATS = ("VoltIz_BASLAT.bat", "TESLIM.bat", "NUMAYIS_BASLAT.bat", "PAKET.bat", "DEMO_HAZIRLA.bat",
           "YOXLA.bat", "CANLI_SAYQAC.bat", "FINAL_MESQ.bat")
UNI_DIR = "Volt İz Elməddin Şəkili (yekun)"


def _copy_project(dst: Path) -> Path:
    """TESLIM/cli üçün lazım olan hissə (keş, baza, jurnal, .venv olmadan)."""
    skip = shutil.ignore_patterns("model_cache", "uploads", "bina_cache", "portfel", "voltiz.db*", "_arxiv", "__pycache__", "teslim")
    for d in ("voltiz", "scripts", "data"):
        shutil.copytree(ROOT / d, dst / d, ignore=skip)
    for f in ("cli.py", "server.py", "TESLIM.bat", "requirements.txt"):
        shutil.copy2(ROOT / f, dst / f)
    return dst


def _run_bat(args: list[str], cwd: Path, env_extra: dict[str, str], timeout: int = 300) -> subprocess.CompletedProcess:
    env = dict(os.environ, VOLTIZ_NOPAUSE="1", **env_extra)
    # cmd /c "a b.bat" "c d" xarici dırnaqları atır → bütün sətir bir cüt dırnaq içində (Explorer/qısayol kimi)
    line = " ".join(f'"{a}"' for a in args)
    return subprocess.run(f'cmd /d /c "{line}"', cwd=str(cwd), env=env, capture_output=True, timeout=timeout)


def _out(cp: subprocess.CompletedProcess) -> str:
    return (cp.stdout + cp.stderr).decode("utf-8", "replace")


class TestBatQaydalari(unittest.TestCase):
    def test_01_bats_use_selector_and_crlf(self) -> None:
        attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("*.bat text eol=crlf", attrs)
        for name in PY_BATS:
            with self.subTest(name):
                raw = (ROOT / name).read_bytes()
                txt = raw.decode("utf-8")
                self.assertIn('pushd "%~dp0"', txt)
                self.assertIn("scripts\\python_tap.bat", txt)
                self.assertNotIn(".venv\\Scripts\\python.exe", txt, "birbaşa .venv çağırışı → .venv-siz kompüterdə xəta")
                self.assertIn('"%VOLTIZ_PY%"', txt)
                if WINDOWS:  # git eol=crlf → işçi nüsxədə CRLF (LF ilə cmd label/goto xətaları)
                    self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), "LF sətir sonu")
        tap = (ROOT / "scripts" / "python_tap.bat").read_text(encoding="utf-8")
        for need in ("PYTHONUTF8=1", "VOLTIZ_PYTHON", ".venv\\Scripts\\python.exe", "py -3.12", "exit /b 9"):
            self.assertIn(need, tap)

    def test_02_text_io_has_encoding(self) -> None:
        """open()/read_text()/write_text() mətn rejimində encoding ilə (başqa kompüterdə cp1252 olmasın)."""
        files = [ROOT / "server.py", ROOT / "cli.py", *sorted((ROOT / "voltiz").rglob("*.py")), *sorted((ROOT / "scripts").glob("*.py"))]
        bad = []
        for f in files:
            if "engine_eg" in f.parts:  # main-in dəyişdirilməmiş kopyası — redaktə edilmir
                continue
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if not isinstance(n, ast.Call):
                    continue
                name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                kws = {k.arg for k in n.keywords}
                if name in ("read_text", "write_text") and "encoding" not in kws:
                    bad.append(f"{f.relative_to(ROOT)}:{n.lineno}")
                if name == "open" and isinstance(n.func, ast.Name) and "encoding" not in kws:
                    mode = n.args[1].value if len(n.args) > 1 and isinstance(n.args[1], ast.Constant) else "r"
                    if "b" not in str(mode):
                        bad.append(f"{f.relative_to(ROOT)}:{n.lineno}")
                if name == "run" and any(k.arg == "text" for k in n.keywords) and "encoding" not in kws:
                    bad.append(f"{f.relative_to(ROOT)}:{n.lineno} subprocess text=True encoding-siz")
        self.assertEqual(bad, [])


@unittest.skipUnless(WINDOWS, "yalnız Windows (.bat)")
class TestYolCwd(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="voltiz yol ")
        cls.tmp = Path(cls._tmp.name)
        cls.proj = _copy_project(cls.tmp / UNI_DIR / "voltiz")
        cls.ds_dir = cls.tmp / "dataset qovluğu"
        cls.ds_dir.mkdir()
        cls.ds = cls.ds_dir / "A binası 2026 (yekun).xlsx"
        shutil.copy2(DATA_A, cls.ds)
        cls.other_cwd = cls.tmp / "başqa cwd"
        cls.other_cwd.mkdir()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_03_python_tap_finds_and_fails_clearly(self) -> None:
        wrap = self.proj / "_py_goster.bat"
        wrap.write_bytes(b'@echo off\r\ncall "%~dp0scripts\\python_tap.bat" || exit /b 9\r\ncall echo PY=%%VOLTIZ_PY%%\r\n')
        ok = _run_bat([str(wrap)], self.other_cwd, {"VOLTIZ_PYTHON": sys.executable}, timeout=60)
        self.assertEqual(ok.returncode, 0, _out(ok))
        self.assertIn(f"PY={sys.executable}", _out(ok))
        # Python yoxdur (.venv yox, PATH-da yalnız System32) → aydın mesaj, exit 9
        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        bad = _run_bat([str(wrap)], self.other_cwd, {"VOLTIZ_PYTHON": str(self.tmp / "yox" / "python.exe"),
                                                     "PATH": sysroot + r"\System32"}, timeout=60)
        self.assertEqual(bad.returncode, 9, _out(bad))
        self.assertIn("XETA: isleyen Python 3.12 tapilmadi", _out(bad))
        self.assertIn("requirements.txt", _out(bad))

    def test_04_teslim_bat_unicode_path_other_cwd(self) -> None:
        cp = _run_bat([str(self.proj / "TESLIM.bat"), str(self.ds)], self.other_cwd, {"VOLTIZ_PYTHON": sys.executable}, timeout=600)
        self.assertEqual(cp.returncode, 0, _out(cp)[-2000:])
        runs = sorted((self.proj / "teslim").iterdir())
        self.assertTrue(runs, "teslim\\<tarix_saat> yaradılmayıb")
        self.assertTrue((runs[-1] / "tapintilar_KhanVision.xlsx").exists())
        with open(runs[-1] / "tapintilar_KhanVision.csv", encoding="utf-8-sig", newline="") as fh:
            self.assertEqual(len(list(csv.DictReader(fh))), 7)
        self.assertIn("7 tapıntı, 93 964 kVt·s", _out(cp))
        self.assertFalse(any(self.other_cwd.iterdir()), "cwd-yə fayl yazılmamalıdır")
        # dataset yoxdur → aydın mesaj
        miss = _run_bat([str(self.proj / "TESLIM.bat"), str(self.ds_dir / "yoxdur.xlsx")], self.other_cwd,
                        {"VOLTIZ_PYTHON": sys.executable}, timeout=60)
        self.assertEqual(miss.returncode, 1)
        self.assertIn("XETA: dataset fayli tapilmadi", _out(miss))

    def test_05_cli_default_out_is_project_exports(self) -> None:
        env = dict(os.environ, PYTHONUTF8="1")
        cp = subprocess.run([sys.executable, str(self.proj / "cli.py"), str(self.ds)], cwd=str(self.other_cwd), env=env,
                            capture_output=True, timeout=600)
        self.assertEqual(cp.returncode, 0, _out(cp)[-2000:])
        self.assertTrue(any((self.proj / "exports").iterdir()), "exports\\ layihə qovluğunda olmalıdır")
        self.assertFalse((self.other_cwd / "exports").exists(), "cwd\\exports yaradılmamalıdır")


if __name__ == "__main__":
    unittest.main()
