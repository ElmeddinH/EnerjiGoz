"""Telegram @EnerjiGozKhanBot İnteqrasiyası — Standart urllib (əlavə paketsiz, kodda sıfır token)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
import urllib.error
import urllib.request

from .config import TARIFF_AZN_PER_KWH
from .storage import OperationalStore

TOKEN_ENV_KEY = "ENERJIGOZ_TG_TOKEN"
API_TPL = "https://api.telegram.org/bot{token}/{method}"


class TelegramGatewayError(Exception):
    pass


def load_bot_token(root_dir: str | Path) -> str | None:
    env_v = os.environ.get(TOKEN_ENV_KEY, "").strip()
    if env_v:
        return env_v
    env_file = Path(root_dir) / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, _, v = s.partition("=")
            if k.strip() == TOKEN_ENV_KEY and v.strip():
                return v.strip().strip('"').strip("'")
    return None


def mask_token(token: str | None) -> str:
    if not token or ":" not in token:
        return "Qoşulmayıb"
    prefix = token.split(":")[0]
    return f"{prefix}:•••{token[-4:]}"


def tg_api_call(token: str, method: str, payload: dict[str, Any] | None = None, timeout: float = 8.0) -> Any:
    if not token:
        raise TelegramGatewayError("Telegram qoşulmayıb (administrator tokeni təyin etməlidir).")
    body = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        API_TPL.format(token=token, method=method),
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise TelegramGatewayError(f"Telegram HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TelegramGatewayError(f"Şəbəkə xətası: {getattr(exc, 'reason', exc)}") from None
    if not parsed.get("ok"):
        raise TelegramGatewayError(str(parsed.get("description", "Telegram API xətası")))
    return parsed.get("result")


def inline_incident_keyboard(ws_id: str, finding_no: int) -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [{"text": "✅ Tədbir görüldü (M&V başlat)", "callback_data": f"vz|{ws_id}|{finding_no}|fixed"[:64]}],
            [{"text": "❓ Səbəb tapılmadı (Eskalasiya)", "callback_data": f"vz|{ws_id}|{finding_no}|escalated"[:64]}],
            [{"text": "↩ Yanlış siqnal (14 gün susdur)", "callback_data": f"vz|{ws_id}|{finding_no}|muted"[:64]}],
        ]
    }


def _num(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def incident_message(building_name: str, finding_no: int, period: str, part: str, waste_kwh: float, cause: str,
                     owner: str, checklist: list[str]) -> str:
    """T19-d: məsul və ilk addım kataloqdan gəlir (server `komanda.owner_and_steps` ilə — konsolla eyni).
    Əvvəl bütün mətndə "," → " " əvəzlənirdi (minlik ayırıcı üçün) və kataloq cümlələrindəki vergüllər itirdi."""
    steps = [s for s in (checklist or []) if str(s).strip()]
    first = steps[0] if steps else "—"
    rest = f"\n(+{len(steps) - 1} addım — Voltİz konsolunda)" if len(steps) > 1 else ""
    return (
        f"⚡ Voltİz İnsident Bildirişi — {building_name} (#{finding_no})\n"
        f"Dövr: {period} ({part})\n"
        f"Artıq sərfiyyat: {_num(waste_kwh)} kVt·saat (≈{_num(waste_kwh * TARIFF_AZN_PER_KWH)} AZN)\n"
        f"Diaqnoz: {cause}\n"
        f"Məsul: {owner}\n"
        f"İlk addım: {first}{rest}"
    )


def dispatch_incident_telegram(
    token: str,
    store: OperationalStore,
    ws_id: str,
    building_name: str,
    finding_no: int,
    period: str,
    part: str,
    waste_kwh: float,
    cause: str,
    owner: str,
    checklist: list[str],
) -> dict[str, Any]:
    chats = store.list_tg_chats()
    if not chats:
        raise TelegramGatewayError("Aktiv Telegram abunəçisi yoxdur. Botda /start yazıb «Sinxronlaşdır» düyməsini sıxın.")
    msg = incident_message(building_name, finding_no, period, part, waste_kwh, cause, owner, checklist)
    kb = inline_incident_keyboard(ws_id, finding_no)
    sent_n = 0
    errors = []
    for ch in chats:
        try:
            tg_api_call(token, "sendMessage", {"chat_id": ch["chat_id"], "text": msg[:4000], "reply_markup": kb})
            sent_n += 1
        except TelegramGatewayError as e:
            errors.append(f"{ch['name']}: {e}")
    store.log_event(ws_id, "telegram_dispatch", f"Tapıntı №{finding_no} Telegram-a göndərildi ({sent_n} alıcı)")
    return {"sent": sent_n, "errors": errors}


def sync_telegram_updates(token: str, store: OperationalStore, default_date: str) -> dict[str, Any]:
    offset = int(store.get_meta("tg_offset", "0") or "0")
    updates = tg_api_call(token, "getUpdates", {"offset": offset, "timeout": 0}) or []
    new_subs = []
    callbacks = []
    for u in updates:
        offset = max(offset, int(u["update_id"]) + 1)
        if "message" in u:
            m = u["message"]
            cid = str(m.get("chat", {}).get("id", ""))
            who = m.get("from", {}).get("first_name") or "Operator"
            txt = (m.get("text") or "").strip()
            if txt.startswith("/start") and cid:
                store.add_tg_chat(cid, who)
                new_subs.append(who)
                try:
                    tg_api_call(token, "sendMessage", {
                        "chat_id": cid,
                        "text": "⚡ Voltİz Enterprise xəbərdarlıq sisteminə qoşuldunuz. Çıxmaq üçün /stop yazın.",
                    })
                except TelegramGatewayError:
                    pass
            elif txt.startswith("/stop") and cid:
                store.remove_tg_chat(cid)
        elif "callback_query" in u:
            cq = u["callback_query"]
            data = str(cq.get("data") or "")
            who = cq.get("from", {}).get("first_name") or "Telegram operatoru"
            parts = data.split("|")
            if len(parts) == 4 and parts[0] == "vz":
                _, ws_id, fno_s, new_st = parts
                iv_d = default_date if new_st == "fixed" else None
                tg_user = cq.get("from", {}).get("username") or who
                store.update_incident(ws_id, int(fno_s), new_st, intervention_date=iv_d, actor=f"Telegram: {tg_user}")
                callbacks.append({"ws_id": ws_id, "finding_no": int(fno_s), "status": new_st, "actor": who})
                try:
                    tg_api_call(token, "answerCallbackQuery", {"callback_query_id": cq["id"], "text": f"Qeydə alındı: {new_st}"})
                except TelegramGatewayError:
                    pass
    store.set_meta("tg_offset", str(offset))
    return {"new_subscribers": new_subs, "callbacks": callbacks, "subscribers": store.list_tg_chats()}
