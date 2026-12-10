"""demo-11: insident bildirişi energetikin öz WhatsApp nömrəsinə avtomatik (CallMeBot, şəxsi istifadə üçün pulsuz API).

Qurulma (yalnız istifadəçi edir, açar koda/GitHub-a yazılmır):
  1) callmebot.com səhifəsindəki bot nömrəsini telefonda kontakt kimi əlavə et (məs. adı «Voltİz Bildiriş»),
  2) ona WhatsApp-da «I allow callmebot to send me messages» yaz,
  3) gələn APIKEY-i .env-ə yaz:  CALLMEBOT_APIKEY=...   və   WHATSAPP_PHONE=+994...
Açar yoxdursa heç nə göndərilmir (oflayn qalır), UI ekrandakı nümayişlə və əl ilə «WhatsApp-da real göndər» ilə işləyir.
İnternet lazımdır. Açar heç vaxt loga və ya cavaba yazılmır.
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
API_URL = "https://api.callmebot.com/whatsapp.php"
KEY_ENV, PHONE_ENV = "CALLMEBOT_APIKEY", "WHATSAPP_PHONE"
TIMEOUT = 12.0
MAX_TEXT = 900
LOG = logging.getLogger("voltiz.whatsapp")


def _env_file(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    f = Path(root) / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k, _, v = s.partition("=")
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def config(root: Path = ROOT) -> tuple[str | None, str | None]:
    """(apikey, phone) — mühit dəyişəni, yoxdursa .env; nömrə yoxdursa static/mobil_config.json."""
    env = _env_file(root)
    key = os.environ.get(KEY_ENV, "").strip() or env.get(KEY_ENV) or None
    phone = os.environ.get(PHONE_ENV, "").strip() or env.get(PHONE_ENV) or None
    if not phone:
        try:
            phone = json.loads((Path(root) / "static" / "mobil_config.json").read_text(encoding="utf-8")).get("whatsapp")
        except Exception:  # noqa: BLE001
            phone = None
    digits = re.sub(r"\D", "", phone or "")
    return key, ("+" + digits if digits else None)


def masked(phone: str | None) -> str | None:
    if not phone or len(phone) < 8:
        return None
    return phone[:6] + "•••" + phone[-4:]


def status(root: Path = ROOT) -> dict[str, Any]:
    key, phone = config(root)
    return {"configured": bool(key and phone), "phone": masked(phone)}


def send(text: str, root: Path = ROOT, opener: Any = None) -> dict[str, Any]:
    """{sent, reason}. Açar/nömrə yoxdursa sent=False (heç bir şəbəkə sorğusu yoxdur)."""
    key, phone = config(root)
    if not (key and phone):
        return {"sent": False, "reason": "not_configured"}
    text = (text or "").strip()[:MAX_TEXT]
    if not text:
        return {"sent": False, "reason": "empty"}
    q = urllib.parse.urlencode({"phone": phone, "text": text, "apikey": key})
    try:
        with (opener or urllib.request.urlopen)(f"{API_URL}?{q}", timeout=TIMEOUT) as r:
            code = getattr(r, "status", 200)
            body = r.read(4000).decode("utf-8", errors="replace").lower()
    except urllib.error.HTTPError as exc:
        LOG.warning("WhatsApp göndərilmədi: HTTP %s", exc.code)
        return {"sent": False, "reason": f"http_{exc.code}"}
    except Exception as exc:  # noqa: BLE001 — internet yoxdur, timeout və s.
        LOG.warning("WhatsApp göndərilmədi: %s", type(exc).__name__)
        return {"sent": False, "reason": "network"}
    if code != 200 or "invalid" in body:
        LOG.warning("WhatsApp göndərilmədi: xidmət cavabı (status %s)", code)
        return {"sent": False, "reason": "service"}
    return {"sent": True, "reason": "ok", "phone": masked(phone)}


async def api_status(request: Any) -> Any:
    from starlette.responses import JSONResponse

    return JSONResponse(status())


async def api_send(request: Any) -> Any:
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse

    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"sent": False, "reason": "bad_json"}, status_code=400)
    text = str((body or {}).get("text") or "")
    if not text.strip():
        return JSONResponse({"sent": False, "reason": "empty"}, status_code=400)
    return JSONResponse(await run_in_threadpool(send, text))
