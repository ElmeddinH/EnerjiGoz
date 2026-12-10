#!/usr/bin/env python3
"""T19-c: mənbə kodu paketi — `git archive HEAD` → voltiz_menbe_kodu.zip, sonra sirr skanı (tapsa — DAYAN, zip silinir).

    .venv\\Scripts\\python scripts/paket.py [--out voltiz_menbe_kodu.zip]
    PAKET.bat

Paketə yalnız commit olunmuş fayllar düşür (.gitignore-dakılar — .env, data/voltiz.db, logs/, .venv/, wheels/ — onsuz da yoxdur);
əlavə olaraq tərtibatçı mühiti və iş qeydləri çıxarılır (`DEV_ONLY`: .claude/, .vscode/, CLAUDE.md, docs/HESABAT.md, docs/VEZIYYET.md, docs/KONTEKST.md, docs/NOVBETI_TAPSIRIQLAR.md, GIT_BAGLA.bat, VSCode_AC.bat — T29). T23: zip-ə `voltiz/VERSION` yazılır (commit, commit tarixi,
versiya, branch, paketləmə vaxtı) — .git olmayan nüsxədə run_log `git_commit`-i oradan oxuyur (`teslim.version_info`). Skan: qadağan olunmuş adlar (.env, *.db, server.log, venv, açar faylları)
və məzmunda token/açar nümunələri (Telegram bot tokeni, ENERJIGOZ_TG_TOKEN=<dəyər>, özəl açar, GitHub/AWS/Anthropic açarları).
Çıxış kodu: 0 hazır, 2 DAYAN (sirr və ya qadağan fayl tapıldı), 1 git xətası.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
PREFIX = "voltiz/"
# T29: tərtibatçı/AI agent iş qeydləri paketə düşmür (README.md və README_TESLIM.md qalır)
DEV_ONLY = [".claude", ".vscode", "CLAUDE.md", "docs/HESABAT.md", "docs/VEZIYYET.md", "docs/KONTEKST.md",
            "docs/NOVBETI_TAPSIRIQLAR.md",  # T29-5: agent tapşırıq siyahısı
            "GIT_BAGLA.bat", "VSCode_AC.bat"]
EXCLUDE = [f":(exclude){x}" for x in DEV_ONLY]

FORBIDDEN_NAME = re.compile(r"(^|/)(\.env|\.env\.local|server\.log[\.\d]*|client_errors(\.old)?\.log|id_rsa|id_ed25519)$"
                            r"|\.(db|db-wal|db-shm|sqlite3?|pem|key|pfx|p12)$|(^|/)(\.venv|venv|env|wheels|__pycache__|logs)/", re.I)
SECRET_PATTERNS = [
    ("Telegram bot tokeni", re.compile(rb"(?<![0-9])[0-9]{8,11}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])")),
    ("ENERJIGOZ_TG_TOKEN dəyəri", re.compile(rb"ENERJIGOZ_TG_TOKEN\s*=\s*['\"]?[0-9]{6,}:")),
    ("özəl açar", re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub tokeni", re.compile(rb"gh[pousr]_[A-Za-z0-9]{36}")),
    ("AWS açarı", re.compile(rb"AKIA[0-9A-Z]{16}")),
    ("Anthropic/OpenAI açarı", re.compile(rb"sk-(ant-)?[A-Za-z0-9_-]{32,}")),
    ("Google/Gemini API açarı", re.compile(rb"AIza[0-9A-Za-z_-]{35}")),
    ("GEMINI_API_KEY dəyəri", re.compile(rb"GEMINI_API_KEY[ \t]*=[ \t]*['\"]?[A-Za-z0-9_-]{20,}")),
    ("Slack tokeni", re.compile(rb"xox[baprs]-[A-Za-z0-9-]{10,}")),
]
BINARY_EXT = {".xlsx", ".png", ".jpg", ".glb", ".ico", ".woff", ".woff2", ".zip"}


def _git(*args: str) -> str:
    cp = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return cp.stdout.strip() if cp.returncode == 0 else ""


def version_text(commit: str) -> str:
    """VERSION faylının mətni («açar: dəyər»; oxuyan — voltiz/teslim.py `read_version_file`)."""
    return (f"commit: {commit}\n"
            f"tarix: {_git('show', '-s', '--format=%cI', commit) or '?'}\n"
            f"versiya: {_git('describe', '--tags', '--always', commit) or '?'}\n"
            f"branch: {_git('rev-parse', '--abbrev-ref', 'HEAD') or '?'}\n"
            f"paketlendi: {time.strftime('%Y-%m-%dT%H:%M:%S')}\n")


def scan(zpath: Path) -> tuple[list[str], list[tuple[str, int]]]:
    """(tapıntılar, fayl siyahısı [(ad, ölçü)])."""
    found, files = [], []
    with zipfile.ZipFile(zpath) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename[len(PREFIX):] if info.filename.startswith(PREFIX) else info.filename
            files.append((name, info.file_size))
            if FORBIDDEN_NAME.search(name):
                found.append(f"qadağan fayl: {name}")
                continue
            if Path(name).suffix.lower() in BINARY_EXT:
                continue
            data = zf.read(info)
            for label, pat in SECRET_PATTERNS:
                m = pat.search(data)
                if m:
                    line = data[:m.start()].count(b"\n") + 1
                    found.append(f"{label}: {name}:{line}")
    return found, files


def main() -> int:
    ap = argparse.ArgumentParser(description="Voltİz mənbə kodu paketi (git archive HEAD + sirr skanı)")
    ap.add_argument("--out", default=str(ROOT / "voltiz_menbe_kodu.zip"))
    a = ap.parse_args()
    out = Path(a.out).resolve()
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if head.returncode != 0:
        print("XƏTA: git repozitoriyası tapılmadı", file=sys.stderr)
        return 1
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
    if out.exists():
        out.unlink()
    cp = subprocess.run(["git", "archive", "--format=zip", f"--prefix={PREFIX}", "-o", str(out), "HEAD", "--", ".", *EXCLUDE],
                        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if cp.returncode != 0:
        print(f"XƏTA: git archive: {cp.stderr.strip()}", file=sys.stderr)
        return 1
    commit = head.stdout.strip()
    with zipfile.ZipFile(out, "a", compression=zipfile.ZIP_DEFLATED) as zf:  # T23: versiya faylı
        zf.writestr(f"{PREFIX}VERSION", version_text(commit))
    found, files = scan(out)
    dev = [n for n, _ in files if any(n == x or n.startswith(x + "/") for x in DEV_ONLY)]
    found += [f"tərtibatçı faylı (DEV_ONLY): {n}" for n in dev]  # T29: pathspec işləməsə belə paket getmir
    if found:
        out.unlink(missing_ok=True)
        print("DAYAN: paketdə sirr və ya qadağan fayl tapıldı — zip silindi:", file=sys.stderr)
        for f in found:
            print(f"  ✗ {f}", file=sys.stderr)
        return 2
    total = sum(s for _, s in files)
    tops: dict[str, list[int]] = {}
    for n, s in files:
        top = n.split("/")[0] if "/" in n else "(kök)"
        tops.setdefault(top, [0, 0])
        tops[top][0] += 1
        tops[top][1] += s
    print(f"Paket: {out}")
    print(f"Commit: {commit} (VERSION faylı paketdədir)" + ("  (DİQQƏT: commit olunmamış dəyişikliklər pakete DÜŞMÜR)" if dirty else ""))
    print(f"Fayl: {len(files)} · açılmış ölçü {total / 1024 / 1024:.1f} MB · zip {out.stat().st_size / 1024 / 1024:.1f} MB · sirr skanı: təmiz")
    for top, (n, s) in sorted(tops.items()):
        print(f"  {top:24s} {n:4d} fayl  {s / 1024:9.1f} KB")
    (out.with_suffix(".fayllar.txt")).write_text("\n".join(f"{s:>10}  {n}" for n, s in files) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
