"""T33-lite: «Voltİz-dən soruş» — TESLIM nəticəsi (tapintilar_KhanVision.xlsx) haqqında qısa suallar.

Kontekst = Tapıntılar + Qənaət + Xülasə (+ «data problemi» sətirləri) — JSON, ≤ 25 tapıntı. Xam saatlıq data göndərilmir.
Rejimlər:
  • «Gemini» — .env / mühitdə GEMINI_API_KEY varsa (timeout 15 san). Cavabdakı hər rəqəm kontekstdə olmalıdır, əks halda oflayn.
  • «oflayn» — açar yoxdur / xəta / timeout / yoxlama keçmədi → Excel-dən hazır şablon cavab.
Açar yalnız .env-dən və ya mühitdən oxunur; koda, loga, cavaba yazılmır (HTTP başlığı ilə göndərilir, URL-də yoxdur).
Excel, mühərrik və hədlərə toxunulmur — yalnız oxuyur."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
from typing import Any
import urllib.error
import urllib.request

import openpyxl

from .ingest import norm_text

LOG = logging.getLogger("voltiz.chat")
ROOT = Path(__file__).resolve().parent.parent
TESLIM_DIR = ROOT / "teslim"
XLSX_NAME = "tapintilar_KhanVision.xlsx"
KEY_ENV = "GEMINI_API_KEY"
MODEL_ENV = "GEMINI_MODEL"
DEFAULT_MODEL = "gemini-2.5-flash"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_TIMEOUT = 15.0
MAX_ROWS = 25
MAX_QUESTION = 500
MODE_GEMINI, MODE_OFFLINE = "Gemini", "oflayn"
UNKNOWN = "Bu sualı oflayn rejimdə cavablaya bilmirəm; tapıntılar cədvəlinə baxın."
NO_RESULT = "Nəticə tapılmadı: əvvəlcə TESLIM.bat ilə datasetin təhlilini işlət (teslim\\ qovluğu boşdur)."
NOT_COMPUTED = "Voltİz bunu hesablamır."

# SKILL.md «Qaydalar» bölməsi — fayl (.claude/skills/voltiz/SKILL.md) paketdə olmaya bilər, ona görə eyni mətn sabit saxlanır
RULES_FALLBACK = (
    "- Rəqəm yalnız Excel/run_log-dan; hesablama, təxmin, uydurma YOX. Cavab fayllarda yoxdursa: \"Voltİz bunu hesablamır\".\n"
    "- Səbəb fərziyyədir — sistemin yazdığı kimi \"(fərziyyə)\" ilə ver.\n"
    "- \"Dataset keyfiyyəti\"ndəki \"data problemi\" sətirləri israf deyil, qənaətə qatma.\n"
    "- Excel-i, həddləri, kodu dəyişmə."
)
SYSTEM_HEAD = ("Sən Voltİz-in köməkçisisən: bina elektrik sərfiyyatında enerji israfı tapıntıları haqqında qısa suallara cavab verirsən. "
               "Aşağıdakı JSON kontekstdir (Tapıntılar, Qənaət, Xülasə). Cavab Azərbaycanca və qısa olsun (3–6 cümlə). Qaydalar:\n")


def rules_text() -> str:
    """SKILL.md «Qaydalar:» bölməsi (fayl yoxdursa sabit eyni mətn)."""
    p = ROOT / ".claude" / "skills" / "voltiz" / "SKILL.md"
    try:
        txt = p.read_text(encoding="utf-8")
        i = txt.index("Qaydalar:")
        rules = txt[i + len("Qaydalar:"):].strip()
        if rules:
            return rules
    except (OSError, ValueError):
        pass
    return RULES_FALLBACK


def system_prompt(context: dict[str, Any]) -> str:
    return (SYSTEM_HEAD + rules_text()
            + "\n- Kontekstdə olmayan rəqəm yazma; kontekstdən kənar suala: \"" + NOT_COMPUTED + "\""
            + "\n\nKONTEKST:\n" + json.dumps(context, ensure_ascii=False, separators=(",", ":")))


# ------------------------------------------------------------------------------------------------ kontekst
def latest_teslim(root: Path | None = None) -> Path | None:
    """Ən son teslim qovluğu (içində tapintilar_KhanVision.xlsx olan, dəyişmə tarixinə görə)."""
    root = root or TESLIM_DIR
    try:
        cands = [d for d in Path(root).iterdir() if (d / XLSX_NAME).is_file()]
    except OSError:
        return None
    return max(cands, key=lambda d: (d / XLSX_NAME).stat().st_mtime) if cands else None


def resolve_teslim(name: str | None, root: Path | None = None) -> Path | None:
    """Qovluq adı (yalnız ad — yol keçidi yoxdur) və ya None → ən sonuncu."""
    root = root or TESLIM_DIR
    if name:
        n = Path(str(name)).name
        d = Path(root) / n
        return d if n and (d / XLSX_NAME).is_file() else None
    return latest_teslim(root)


def _clean(v: Any) -> Any:
    if isinstance(v, float):
        return round(v, 2)
    return v


def _rows(ws: Any) -> list[list[Any]]:
    return [[_clean(c) for c in r] for r in ws.iter_rows(values_only=True)]


# T36: Tapıntılar-ın ilk 7 sütunu texniki tapşırığın adları ilə — daxili açarlar köhnə qalır
HDR_ALIAS = {"Başlanğıc tarixi": "Başlanğıc", "Son tarix": "Son", "Artıq istehlak, kVt·saat": "Artıq kVt·s", "Sübut (qısa)": "Sübut"}


def load_context(teslim_dir: Path) -> dict[str, Any]:
    """Excel → JSON konteksti. Tapıntılar ≤ 25 sətir (bütün sütunlar, boş «Analitik qeyd» və s. daxil), Qənaət, Xülasə, data problemi."""
    wb = openpyxl.load_workbook(Path(teslim_dir) / XLSX_NAME, data_only=True, read_only=True)
    try:
        t = _rows(wb["Tapıntılar"])
        hdr = [HDR_ALIAS.get(str(h), str(h)) for h in t[0]]  # T36 başlıqları → köhnə açarlar (hər ikisi qəbul)
        tap = []
        for r in t[1:MAX_ROWS + 1]:
            if all(c in (None, "") for c in r):
                continue
            tap.append({h: v for h, v in zip(hdr, r) if v not in (None, "")})
        q = _rows(wb["Qənaət"])
        qh = [str(h) for h in q[0]]
        qrows, qnote = [], ""
        for r in q[1:]:
            if all(c in (None, "") for c in r):
                continue
            if r[0] is not None and not isinstance(r[0], (int, float)) and str(r[0]) != "—":
                qnote = str(r[0])
                continue
            qrows.append({h: v for h, v in zip(qh, r) if v not in (None, "")})
        xs = [[c for c in r if c is not None] for r in _rows(wb["Xülasə"])]
        xul = [r for r in xs if r]
        dq = _rows(wb["Dataset keyfiyyəti"]) if "Dataset keyfiyyəti" in wb.sheetnames else []
        problems = [{"movzu": r[1], "metn": r[3]} for r in dq[1:] if len(r) > 3 and r[1] in ("Data problemi", "Qısa sıçrayışlar")]
    finally:
        wb.close()
    return {"teslim": Path(teslim_dir).name, "Tapıntılar": tap, "Qənaət": qrows, "Qənaət_qeyd": qnote, "Xülasə": xul,
            "Data_problemi": problems}


# ------------------------------------------------------------------------------------------------ rəqəm yoxlaması
_NUM = re.compile(r"(?<![\w.])\d[\d\s ]*(?:[.,]\d+)?")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\.\d{1,2}\.\d{2,4}\b|\b\d{1,2}:\d{2}\b|\b\d{1,2}\.\d{2}\b(?=\s*[–-]\s*\d{1,2}\.\d{2}\b)")


def numbers_in(text: str) -> list[float]:
    """Mətndəki rəqəmlər (tarix/saat atılır; «1 234,5» və «1234.5» eyni). Mənfi işarə atılır (mütləq qiymət)."""
    t = _DATE.sub(" ", text or "")
    out = []
    for m in _NUM.finditer(t):
        s = m.group(0).replace(" ", "").replace(" ", "").replace(",", ".")
        try:
            out.append(float(s))
        except ValueError:
            continue
    return out


def _flat_numbers(obj: Any, acc: set[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        acc.add(abs(float(obj)))
    elif isinstance(obj, str):
        acc.update(abs(x) for x in numbers_in(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _flat_numbers(v, acc)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _flat_numbers(v, acc)


def allowed_numbers(context: dict[str, Any]) -> set[float]:
    acc: set[float] = set()
    _flat_numbers(context, acc)
    return acc


def number_ok(x: float, allowed: set[float]) -> bool:
    """Rəqəm kontekstdədir (yuvarlaqlaşdırma fərqi: tam / 1 onluq / 10-a qədər — rəsmi cədvəl ≥ 200-də 10-a yuvarlaqlaşdırır)."""
    if x in allowed:
        return True
    return any(abs(a - x) < 1e-9 or abs(round(a) - x) < 1e-9 or abs(round(a, 1) - x) < 1e-9 for a in allowed)


def unknown_numbers(answer: str, context: dict[str, Any]) -> list[float]:
    allowed = allowed_numbers(context)
    return [x for x in numbers_in(answer) if not number_ok(x, allowed)]


# ------------------------------------------------------------------------------------------------ oflayn şablonlar
def _n(x: Any) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    return f"{v:,.0f}".replace(",", " ") if abs(v) >= 100 or v == int(v) else f"{v:,.2f}".replace(",", " ")


def _tap_cem(ctx: dict[str, Any]) -> dict[str, Any]:
    """Xülasə vərəqindən cəm dəyərləri (Tapıntı sayı, İtki kVt·s, AZN …) — ad → dəyər."""
    out: dict[str, Any] = {}
    for r in ctx.get("Xülasə", []):
        if len(r) == 2 and isinstance(r[0], str) and isinstance(r[1], (int, float)):
            out[r[0]] = r[1]
    return out


def _top(ctx: dict[str, Any]) -> dict[str, Any] | None:
    rows = [r for r in ctx.get("Tapıntılar", []) if isinstance(r.get("Artıq kVt·s"), (int, float)) and r.get("Artıq kVt·s", 0) > 0]
    return max(rows, key=lambda r: r["Artıq kVt·s"]) if rows else None


def _label(r: dict[str, Any]) -> str:
    no = r.get("Bina daxili №", r.get("№"))
    return f"№{no}"


def _period(r: dict[str, Any]) -> str:
    a, b = r.get("Başlanğıc"), r.get("Son")
    return str(a) if a == b else f"{a} – {b}"


def answer_count(ctx: dict[str, Any]) -> str:
    rows = [r for r in ctx.get("Tapıntılar", []) if isinstance(r.get("Artıq kVt·s"), (int, float)) and r.get("Artıq kVt·s", 0) > 0]
    if not rows:
        return "Tapıntı yoxdur: əhəmiyyətli israf aşkarlanmadı."
    cem = _tap_cem(ctx)
    say = int(cem.get("Tapıntı sayı", len(rows)))
    kwh = cem.get("İtki, kVt·s", sum(r["Artıq kVt·s"] for r in rows))
    s = f"{say} tapıntı, cəmi {_n(kwh)} kVt·s"
    if "İtki, AZN (tarif 0.125)" in cem:
        s += f" (≈ {_n(cem['İtki, AZN (tarif 0.125)'])} AZN)"
    if len(rows) < say:
        s += f". Cədvəldə ən böyük {len(rows)} sətir var"
    return s + "."


def answer_biggest(ctx: dict[str, Any]) -> str:
    r = _top(ctx)
    if r is None:
        return "Tapıntı yoxdur: əhəmiyyətli israf aşkarlanmadı."
    s = (f"Ən böyük israf {_label(r)} — {r.get('Tip', '—')}: {_period(r)}, {r.get('Günün hissəsi', '—')}, "
         f"{_n(r['Artıq kVt·s'])} kVt·s")
    if isinstance(r.get("AZN"), (int, float)):
        s += f" (≈ {_n(r['AZN'])} AZN)"
    s += "."
    if r.get("Ehtimal olunan səbəb"):
        s += f" Ehtimal olunan səbəb: {r['Ehtimal olunan səbəb']}"
        if "(fərziyyə)" not in str(r["Ehtimal olunan səbəb"]):
            s += " (fərziyyə)"
        s += "."
    return s


def _short(text: Any, n: int = 170) -> str:
    """Uzun «İlk addım» mətni qısaldılır (tam mətn Excel-dədir)."""
    t = str(text)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " … (tam mətn: Excel, «İlk addım»)"


def answer_who(ctx: dict[str, Any]) -> str:
    rows = sorted([r for r in ctx.get("Tapıntılar", []) if isinstance(r.get("Artıq kVt·s"), (int, float)) and r.get("Artıq kVt·s", 0) > 0],
                  key=lambda r: -r["Artıq kVt·s"])[:3]
    if not rows:
        return "Tapıntı yoxdur — görüləcək iş yoxdur."
    lines = [f"{_label(r)} ({r.get('Tip', '—')}, {_n(r['Artıq kVt·s'])} kVt·s): kimə — {r.get('Kimə', '—')}; ilk addım — {_short(r.get('İlk addım', '—'))}"
             for r in rows]
    return "Ən böyük tapıntılar üzrə:\n" + "\n".join(lines)


def answer_money(ctx: dict[str, Any]) -> str:
    cem = _tap_cem(ctx)
    parts = []
    if "İtki, AZN (tarif 0.125)" in cem:
        parts.append(f"Aşkarlanan israfın dəyəri ≈ {_n(cem['İtki, AZN (tarif 0.125)'])} AZN ({_n(cem.get('İtki, kVt·s', 0))} kVt·s)")
    tot = next((r for r in ctx.get("Qənaət", []) if str(r.get("№")) == "—" or str(r.get("Tip")) == "CƏM"), None)
    if tot and all(k in tot for k in ("AZN aşağı", "AZN mərkəz", "AZN yuxarı")):
        parts.append(f"Gözlənilən qənaət (M&V ssenariləri): aşağı {_n(tot['AZN aşağı'])}, mərkəz {_n(tot['AZN mərkəz'])}, "
                     f"yuxarı {_n(tot['AZN yuxarı'])} AZN — əvvəl aşağı həddi de")
    if not parts:
        return f"{NOT_COMPUTED} Qənaət vərəqində AZN cəmi yoxdur."
    return ". ".join(parts) + "."


_FOLD = str.maketrans({"ə": "e", "ı": "i", "ö": "o", "ü": "u", "ç": "c", "ş": "s", "ğ": "g"})


def fold(text: str) -> str:
    """Sual üçün ASCII-yaxın forma: «Neçə tapıntı» → «nece tapinti» (norm_text + Azərbaycan hərfləri)."""
    return norm_text(text).translate(_FOLD)


# demo-11: günün hissəsi, səbəb və tarix sualları (cədvəldəki sətirlərdən, yeni rəqəm hesablanmır — yalnız cəm)
def _rows_pos(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in ctx.get("Tapıntılar", []) if isinstance(r.get("Artıq kVt·s"), (int, float)) and r.get("Artıq kVt·s", 0) > 0]


def answer_part(ctx: dict[str, Any], part: str) -> str:
    rows = sorted([r for r in _rows_pos(ctx) if norm_text(str(r.get("Günün hissəsi", ""))) == norm_text(part)],
                  key=lambda r: -r["Artıq kVt·s"])
    if not rows:
        return f"Cədvəldə «{part}» hissəsinə aid tapıntı yoxdur."
    tot = sum(r["Artıq kVt·s"] for r in rows)
    top = "; ".join(f"{_label(r)} {_period(r)} — {_n(r['Artıq kVt·s'])} kVt·s" for r in rows[:3])
    return f"«{part}» üzrə {len(rows)} tapıntı, cəmi {_n(tot)} kVt·s. Ən böyükləri: {top}."


def answer_cause(ctx: dict[str, Any]) -> str:
    rows = sorted(_rows_pos(ctx), key=lambda r: -r["Artıq kVt·s"])[:3]
    if not rows:
        return "Tapıntı yoxdur: əhəmiyyətli israf aşkarlanmadı."
    lines = [f"{_label(r)} ({_n(r['Artıq kVt·s'])} kVt·s): {_short(r.get('Ehtimal olunan səbəb', '—'))}" for r in rows]
    return "Ən böyük 3 tapıntının ehtimal olunan səbəbi (fərziyyə, yalnız baş sayğacdan):\n" + "\n".join(lines)


_DATE_Q = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b|\b(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\b")


def answer_date(ctx: dict[str, Any], question: str) -> str | None:
    m = _DATE_Q.search(question)
    if not m:
        return None
    if m.group(1):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        d, mo, y = int(m.group(4)), int(m.group(5)), int(m.group(6) or 2025)
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return None
    key = f"{y:04d}-{mo:02d}-{d:02d}"
    hit = [r for r in _rows_pos(ctx) if str(r.get("Başlanğıc", ""))[:10] <= key <= str(r.get("Son", ""))[:10]]
    if not hit:
        return f"{d:02d}.{mo:02d}.{y} tarixini əhatə edən tapıntı cədvəldə yoxdur."
    return f"{d:02d}.{mo:02d}.{y} tarixini əhatə edən tapıntılar:\n" + "\n".join(
        f"{_label(r)} {_period(r)}, {r.get('Günün hissəsi', '—')}: {_n(r['Artıq kVt·s'])} kVt·s — {_short(r.get('Ehtimal olunan səbəb', '—'), 120)}"
        for r in sorted(hit, key=lambda r: -r["Artıq kVt·s"])[:5])


PARTS: list[tuple[tuple[str, ...], str]] = [
    (("gece",), "gecə"),
    (("axsam",), "axşam"),
    (("seher tezden", "seher"), "səhər tezdən"),
    (("is saat",), "iş saatları"),
    (("qeyri-is", "qeyri is", "hefte sonu", "heftesonu", "senbe", "bazar gun", "bayram"), "qeyri-iş günü"),
    (("butun gun",), "bütün gün"),
]

INTENTS: list[tuple[str, tuple[str, ...], Any]] = [
    # sıra vacibdir: «ən böyük israf neçə manat» → ən böyük (cavabda AZN var)
    ("en_boyuk", ("en boyuk", "en cox", "ilk sirada", "baslica", "esas israf"), answer_biggest),
    ("sebeb", ("sebeb", "niye", "niye "), answer_cause),
    ("kim", ("kim ", "kime", "ne etmeli", "ne edim", "ne edek", "mesul", "ilk addim", "hansi addim", "tovsiye"), answer_who),
    ("manat", ("manat", "azn", "qenaet", "pul", "xerc", "deyer", "ne qeder"), answer_money),
    ("umumi", ("umumi veziyyet", "umumi netice", "xulase", "veziyyet nec", "netice nedir"), answer_count),
    ("say", ("nece tapinti", "tapinti say", "nece hal", "nece anomaliya", "nece israf", "nece setir", "say "), answer_count),
]


def offline_answer(question: str, ctx: dict[str, Any]) -> str:
    q = " " + fold(question) + " "
    dated = answer_date(ctx, question)
    if dated:
        return dated
    for keys, part in PARTS:
        if any(k in q for k in keys):
            return answer_part(ctx, part)
    for _name, keys, fn in INTENTS:
        if any(k in q for k in keys):
            return fn(ctx)
    return UNKNOWN


# ------------------------------------------------------------------------------------------------ Gemini
def load_api_key(root: Path = ROOT) -> str | None:
    """GEMINI_API_KEY: mühit dəyişəni, yoxdursa .env. Heç vaxt loga/cavaba yazılmır."""
    v = os.environ.get(KEY_ENV, "").strip()
    if v:
        return v
    f = Path(root) / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, _, val = s.partition("=")
            if k.strip() == KEY_ENV and val.strip():
                return val.strip().strip('"').strip("'")
    return None


class GeminiError(Exception):
    """Mesajda açar və ya URL olmur — yalnız qısa səbəb."""


def gemini_call(key: str, system: str, question: str, timeout: float = GEMINI_TIMEOUT) -> str:
    model = os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": question}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 600},
    }).encode("utf-8")
    req = urllib.request.Request(GEMINI_URL.format(model=model), data=body, method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})  # açar başlıqda, URL-də yox
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise GeminiError(f"HTTP {exc.code}") from None
    except Exception as exc:  # timeout, şəbəkə, JSON — açar sızmasın deyə yalnız növ adı
        raise GeminiError(type(exc).__name__) from None
    try:
        text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"]).strip()
    except (KeyError, IndexError, TypeError):
        raise GeminiError("boş cavab") from None
    if not text:
        raise GeminiError("boş cavab")
    return text


def ask(question: str, ctx: dict[str, Any], key: str | None = None, call: Any = None) -> dict[str, Any]:
    """Cavab: {cavab, rejim, qeyd?}. Gemini → rəqəm yoxlaması → keçmədi/xəta/timeout → oflayn."""
    question = (question or "").strip()[:MAX_QUESTION]
    key = key if key is not None else load_api_key()
    note = None
    if key:
        try:
            text = (call or gemini_call)(key, system_prompt(ctx), question)
            bad = unknown_numbers(text, ctx)
            if not bad:
                return {"cavab": text, "rejim": MODE_GEMINI}
            note = "Gemini cavabındakı rəqəm kontekstdə yoxdur — oflayn cavab verildi"
            LOG.warning("Gemini cavabı rədd edildi: kontekstdə olmayan %d rəqəm", len(bad))
        except GeminiError as exc:
            note = "Gemini əlçatmazdır — oflayn cavab verildi"
            LOG.warning("Gemini xətası: %s", exc)
        except Exception as exc:  # mock/gözlənilməz — açar yoxdur mesajda
            note = "Gemini əlçatmazdır — oflayn cavab verildi"
            LOG.warning("Gemini xətası: %s", type(exc).__name__)
    out = {"cavab": offline_answer(question, ctx), "rejim": MODE_OFFLINE}
    if note:
        out["qeyd"] = note
    return out


# ------------------------------------------------------------------------------------------------ HTTP
async def api_sual(request: Any) -> Any:
    """POST /api/sual {sual, teslim?} → {cavab, rejim, teslim}. Excel oxuma və Gemini çağırışı thread-də."""
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "JSON gözlənilir: {\"sual\": \"...\"}"}, status_code=400)
    q = str((body or {}).get("sual") or "").strip()
    if not q:
        return JSONResponse({"error": "Sual boşdur."}, status_code=400)
    if str((body or {}).get("menbe") or "") == "audit":  # demo-11: təhvil cədvəli (audit modulu)
        from . import tehvil
        data = tehvil.load()
        if data.get("mövcud"):
            def work_audit() -> dict[str, Any]:
                # 1) audit modulunun öz oflayn köməkçisi (tarix/ay/rüb/qənaət/pul…); 2) tanımasa — təhvil cədvəli qaydaları
                # Əvvəl təhvil cədvəli (rəsmi rəqəmlər bir yerdən: 25 sətir, 181 544 kVt·s); cədvəl sualı
                # tanımasa — audit modulunun öz oflayn köməkçisi (gün/ay/rüb üzrə istehlak və normal səviyyə).
                out = {**ask(q, tehvil.chat_context(data)), "teslim": "audit"}
                if out.get("cavab") == UNKNOWN:
                    eg = tehvil.eg_answer(q)
                    if eg:
                        return {"cavab": "Audit modulunun gündəlik analizi:\n" + eg, "rejim": MODE_OFFLINE,
                                "menbe": "audit modulu", "teslim": "audit"}
                return out
            try:
                return JSONResponse(await run_in_threadpool(work_audit))
            except Exception as exc:
                LOG.warning("sual xətası (audit): %s", type(exc).__name__)
                return JSONResponse({"error": "Təhvil cədvəli oxunmadı."}, status_code=500)
    d = resolve_teslim((body or {}).get("teslim"))
    if d is None:
        return JSONResponse({"cavab": NO_RESULT, "rejim": MODE_OFFLINE, "teslim": None})

    def work() -> dict[str, Any]:
        ctx = load_context(d)
        return {**ask(q, ctx), "teslim": d.name}

    try:
        return JSONResponse(await run_in_threadpool(work))
    except Exception as exc:
        LOG.warning("sual xətası: %s", type(exc).__name__)
        return JSONResponse({"error": "Nəticə faylı oxunmadı."}, status_code=500)
