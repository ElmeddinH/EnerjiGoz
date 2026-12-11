"""Demo-11: təhvil verilmiş rəsmi cədvəl (audit modulu, enerjigoz_v3) — yalnız oxuyur.

Mənbə: enerjigoz_v3/netice/Tapintilar_cedveli_KhanVision.xlsx (münsiflərə 10.12.2026-da göndərilən fayl).
Rəqəmlər fayldan olduğu kimi gəlir — heç bir hesablama, hədd və mühərrik dəyişmir.
GET /api/tehvil → {mövcud, fayl, sütunlar, sətirlər, say, cəm_kvts, azn, tarif, hissələr}.
"""
from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path
from typing import Any

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
TEHVIL_XLSX = ROOT / "enerjigoz_v3" / "netice" / "Tapintilar_cedveli_KhanVision.xlsx"
# demo-11: EnerjiGöz v3 mühərrikinin rəsmi cədvəli (panel = chatbot = ixrac, 25 / 183 298); yoxdursa təhvil faylı
V3_XLSX = ROOT / "data" / "v3" / "Tapintilar_cedveli_v3.xlsx"
TARIF_AZN = 0.125  # AZN/kVt·saat — rəsmi cədvəldə və slaydlarda istifadə olunan tarif
COLS = ["№", "Başlanğıc tarixi", "Son tarix", "Günün hissəsi", "Artıq istehlak, kVt·saat", "Ehtimal olunan səbəb", "Sübut (qısa)"]
KWH = "Artıq istehlak, kVt·saat"
EG_DIR = ROOT / "enerjigoz_v3"
EG_DATASET = EG_DIR / "data" / "Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx"
EG_BUILDING = "Yeni dataset (v3)"
LOG = logging.getLogger("voltiz.tehvil")


def load(path: Path | None = None) -> dict[str, Any]:
    """Excel → JSON. Fayl yoxdursa {mövcud: False}."""
    p = Path(path) if path else (V3_XLSX if V3_XLSX.is_file() else TEHVIL_XLSX)
    if not p.is_file():
        return {"mövcud": False, "fayl": p.name, "sətirlər": [], "say": 0, "cəm_kvts": 0}
    wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
    try:
        ws = wb[wb.sheetnames[0]]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    hdr = [str(h).strip() if h is not None else "" for h in rows[0]]
    out: list[dict[str, Any]] = []
    for r in rows[1:]:
        if all(c in (None, "") for c in r):
            continue
        d = {h: (r[i] if i < len(r) else None) for i, h in enumerate(hdr) if h}
        out.append({c: d.get(c) for c in COLS})
    total = sum(float(r[KWH]) for r in out if isinstance(r.get(KWH), (int, float)))
    parts: dict[str, float] = {}
    for r in out:
        if isinstance(r.get(KWH), (int, float)):
            parts[str(r.get("Günün hissəsi"))] = parts.get(str(r.get("Günün hissəsi")), 0.0) + float(r[KWH])
    return {
        "mövcud": True, "fayl": p.name, "sütunlar": COLS, "sətirlər": out, "say": len(out),
        "cəm_kvts": round(total), "azn": round(total * TARIF_AZN), "tarif": TARIF_AZN,
        "hissələr": {k: round(v) for k, v in sorted(parts.items(), key=lambda kv: -kv[1])},
    }


async def api_tehvil(request: Any) -> Any:
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse

    try:
        return JSONResponse(await run_in_threadpool(load))
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"mövcud": False, "error": f"Təhvil cədvəli oxunmadı ({type(exc).__name__})."}, status_code=500)


# ------------------------------------------------------------------------------------- chat üçün kontekst
def chat_context(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """chat.py-nin gözlədiyi formaya çevirir (Tapıntılar / Xülasə), mənbə = audit modulu."""
    data = data or load()
    tap = []
    for r in data.get("sətirlər", []):
        tap.append({"№": r.get("№"), "Başlanğıc": r.get("Başlanğıc tarixi"), "Son": r.get("Son tarix"),
                    "Günün hissəsi": r.get("Günün hissəsi"), "Artıq kVt·s": r.get(KWH),
                    "Tip": r.get("Günün hissəsi"), "Ehtimal olunan səbəb": r.get("Ehtimal olunan səbəb"),
                    "Sübut": r.get("Sübut (qısa)"),
                    "AZN": round(float(r[KWH]) * TARIF_AZN) if isinstance(r.get(KWH), (int, float)) else None})
    xul = [["Tapıntı sayı", data.get("say", 0)], ["İtki, kVt·s", data.get("cəm_kvts", 0)],
           ["İtki, AZN (tarif 0.125)", data.get("azn", 0)]]
    return {"teslim": "audit modulu (təhvil cədvəli)", "Tapıntılar": tap, "Qənaət": [], "Qənaət_qeyd": "",
            "Xülasə": xul, "Data_problemi": [], "hissələr": data.get("hissələr", {}), "mənbə": "audit"}


# ------------------------------------------------------------------ audit modulunun öz oflayn köməkçisi (İlkin)
# enerjigoz_v3/enerjigoz/assistant.py → offline_answer(r, sual): tarix, aralıq, ay, rüb, qənaət, pul, həftə sonu …
# r = pipeline.run(v3 dataseti) bir dəfə, arxa planda hesablanır (~40–60 san) və yaddaşda saxlanılır.
_EG: dict[str, Any] = {"r": None, "err": None, "busy": False}
_EG_LOCK = threading.Lock()


def _eg_modules():
    p = str(EG_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)
    from enerjigoz import assistant, pipeline  # noqa: PLC0415
    return assistant, pipeline


def _eg_compute() -> None:
    try:
        _assistant, pipeline = _eg_modules()
        _EG["r"] = pipeline.run(str(EG_DATASET), EG_BUILDING)
    except Exception as exc:  # noqa: BLE001
        _EG["err"] = type(exc).__name__
        LOG.warning("audit modulu köməkçisi hazırlanmadı: %s", type(exc).__name__)
    finally:
        _EG["busy"] = False


def eg_warm() -> None:
    """Arxa planda bir dəfə hesablayır (server açılanda çağırılır)."""
    with _EG_LOCK:
        if _EG["r"] is not None or _EG["busy"] or _EG["err"] or not EG_DATASET.is_file():
            return
        _EG["busy"] = True
    threading.Thread(target=_eg_compute, name="eg-assistant", daemon=True).start()


def eg_ready() -> bool:
    return _EG["r"] is not None


def eg_answer(question: str) -> str | None:
    """İlkinin oflayn köməkçisinin cavabı; hazır deyilsə və ya sualı tanımırsa None."""
    if _EG["r"] is None:
        eg_warm()
        return None
    try:
        assistant, _pipeline = _eg_modules()
        ans = assistant.offline_answer(_EG["r"], question, EG_BUILDING)
        return ans.strip() if isinstance(ans, str) and ans.strip() else None
    except Exception as exc:  # noqa: BLE001
        LOG.warning("audit köməkçisi xətası: %s", type(exc).__name__)
        return None
