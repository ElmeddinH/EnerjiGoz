"""Telegram bildirişləri: xəbərdarlığı məsul şəxslərə göndərir, "Tapıldı / Tapılmadı / Yanlış" cavablarını jurnala yazır.

Yalnız standart kitabxana (urllib) — əlavə paket lazım deyil, oflayn quraşdırma pozulmur.

Token HEÇ VAXT kodda saxlanmır. Oxunma sırası:
  1) mühit dəyişəni ENERJIGOZ_TG_TOKEN
  2) layihə kökündəki .env faylı (ENERJIGOZ_TG_TOKEN=...)  — .gitignore-dadır
  3) tətbiqin sol panelində daxil edilən token (yalnız həmin sessiyanın yaddaşında qalır)

Abunəlik: istifadəçi botda /start yazır → "Yenilə" düyməsi onu abunəçilər siyahısına əlavə edir (/stop — çıxır).
Vəziyyət faylları (outputs/, .gitignore-dadır, şəxsi məlumatdır):
  telegram_state.json  abunəçilər + son oxunan yeniləmə nömrəsi
  feedback.csv         hər xəbərdarlığa verilən cavab (vaxt, kim, nəticə)
"""
from __future__ import annotations

import csv
import json
import os
import urllib.error
import urllib.request
from datetime import datetime

TOKEN_ENV = 'ENERJIGOZ_TG_TOKEN'
API = 'https://api.telegram.org/bot{token}/{method}'
MAX_LEN = 4000                       # Telegram limiti 4096 simvol
VERDICTS = {'found': '✅ Səbəb tapıldı, düzəldildi', 'notfound': '❓ Səbəb tapılmadı', 'false': '↩ Yanlış həyəcan'}
WELCOME = ('⚡ EnerjiGöz: xəbərdarlıqlara abunə oldunuz.\n'
           'İsraf aşkarlananda səbəb, tədbir və məsul şəxs bura gələcək. '
           'Yoxlamadan sonra düymə ilə nəticəni qeyd edin: "düzəldildi" cavabından sonra sistem qənaəti ölçür '
           'və aktı bura göndərir. Çıxmaq üçün /stop.')


BOT_USERNAME = 'EnerjiGozKhanBot'     # komandanın öz botu (07.12.2026); token yalnız .env / mühit dəyişənində
HELP = ('ℹ️ EnerjiGöz düymələri:\n'
        '✅ Səbəb tapıldı, düzəldildi — tədbir tarixi qeyd olunur, sistem qənaəti həmin gündən ölçür və ≥5 gün sonra '
        'QƏNAƏT AKTI göndərir. İsraf davam edirsə — «tədbir işləmədi» xəbərdarlığı baş energetikə gedir.\n'
        '❓ Səbəb tapılmadı — gözləmədən növbəti məsula (servis / baş energetik) ötürülür.\n'
        '↩ Yanlış həyəcan — oxşar xəbərdarlıqlar 14 gün avtomatik göndərilmir, operator dəqiqliyi hesablanır.\n\n'
        '/status — açıq israf halları və qənaət · /stop — abunəlikdən çıx')


class TelegramError(Exception):
    pass


# ----------------------------------------------------------------------------------------------- token
def load_token(root: str | None = None) -> str | None:
    t = os.environ.get(TOKEN_ENV, '').strip()
    if t:
        return t
    if root:
        p = os.path.join(root, '.env')
        if os.path.exists(p):
            with open(p, encoding='utf-8') as f:
                for line in f:
                    k, _, v = line.strip().partition('=')
                    if k.strip() == TOKEN_ENV and v.strip():
                        return v.strip().strip('"').strip("'")
    return None


def mask(token: str | None) -> str:
    if not token:
        return '—'
    return token.split(':')[0] + ':•••' + token[-4:]


# ----------------------------------------------------------------------------------------------- api
def _call(token: str, method: str, payload: dict | None = None, timeout: float = 10.0):
    if not token:
        raise TelegramError('Token yoxdur')
    data = json.dumps(payload or {}).encode('utf-8')
    req = urllib.request.Request(API.format(token=token, method=method), data=data,
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        try:
            out = json.loads(e.read().decode('utf-8'))
        except Exception:
            raise TelegramError(f'HTTP {e.code}') from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise TelegramError(f'Şəbəkə xətası: {getattr(e, "reason", e)}') from None
    if not out.get('ok'):
        raise TelegramError(out.get('description', 'naməlum xəta'))
    return out.get('result')


def bot_info(token: str) -> dict:
    """getMe → {'username': ..., 'link': 'https://t.me/...'}"""
    me = _call(token, 'getMe')
    return {'username': me.get('username', ''), 'name': me.get('first_name', ''),
            'link': f"https://t.me/{me.get('username', '')}"}


def _keyboard(ref: str) -> dict:
    # hər düymə ayrı sətirdə — telefonda oxunaqlı; "düzəldildi" qənaət aktının ölçməsini başladır (loop.py)
    return {'inline_keyboard': [[{'text': v, 'callback_data': f'fb|{ref}|{k}'[:64]}] for k, v in VERDICTS.items()]}


def send(token: str, chat_id, text: str, ref: str | None = None) -> int:
    """Bir mesaj göndərir; ref verilsə, altında cavab düymələri olur. message_id qaytarır."""
    if len(text) > MAX_LEN:
        text = text[:MAX_LEN - 1] + '…'
    payload = {'chat_id': chat_id, 'text': text, 'disable_web_page_preview': True}
    if ref:
        payload['reply_markup'] = _keyboard(ref)
    return _call(token, 'sendMessage', payload)['message_id']


def broadcast(token: str, chats: dict, text: str, ref: str | None = None) -> tuple[int, list[str]]:
    ok, errors = 0, []
    for cid, info in chats.items():
        try:
            send(token, cid, text, ref)
            ok += 1
        except TelegramError as e:
            errors.append(f"{info.get('name', cid)}: {e}")
    return ok, errors


# ----------------------------------------------------------------------------------------------- state
def _state_path(state_dir):
    return os.path.join(state_dir, 'telegram_state.json')


def _feedback_path(state_dir):
    return os.path.join(state_dir, 'feedback.csv')


def load_state(state_dir: str) -> dict:
    p = _state_path(state_dir)
    if os.path.exists(p):
        try:
            with open(p, encoding='utf-8') as f:
                s = json.load(f)
            s.setdefault('chats', {}); s.setdefault('offset', 0)
            return s
        except (OSError, ValueError):
            pass
    return {'chats': {}, 'offset': 0}


def save_state(state_dir: str, state: dict) -> None:
    os.makedirs(state_dir, exist_ok=True)
    tmp = _state_path(state_dir) + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _state_path(state_dir))


FEEDBACK_COLUMNS = ['vaxt', 'mənbə', 'kim', 'xəbərdarlıq', 'nəticə']


def record_feedback(state_dir: str, ref: str, verdict: str, who: str, source: str = 'telegram') -> dict:
    os.makedirs(state_dir, exist_ok=True)
    p = _feedback_path(state_dir)
    row = {'vaxt': datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'mənbə': source, 'kim': who,
           'xəbərdarlıq': ref, 'nəticə': VERDICTS.get(verdict, verdict)}
    new = not os.path.exists(p)
    with open(p, 'a', newline='', encoding='utf-8-sig' if new else 'utf-8') as f:
        w = csv.DictWriter(f, FEEDBACK_COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)
    return row


def read_feedback(state_dir: str) -> list[dict]:
    p = _feedback_path(state_dir)
    if not os.path.exists(p):
        return []
    with open(p, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def _who(u: dict) -> str:
    n = ' '.join(x for x in (u.get('first_name'), u.get('last_name')) if x)
    return n or u.get('username') or str(u.get('id', ''))


def sync(token: str, state_dir: str, status_fn=None) -> dict:
    """Yeni yeniləmələri oxuyur: /start → abunə, /stop → çıxış, /help, /status (status_fn() mətni), düymə → cavab jurnalı.
    Qaytarır: {'chats': {...}, 'new_chats': [...], 'feedback': [...]}"""
    st = load_state(state_dir)
    payload = {'timeout': 0, 'allowed_updates': ['message', 'callback_query']}
    if st['offset']:
        payload['offset'] = st['offset'] + 1
    updates = _call(token, 'getUpdates', payload) or []
    new_chats, fb = [], []
    for u in updates:
        st['offset'] = max(st['offset'], int(u.get('update_id', 0)))
        msg = u.get('message')
        if msg:
            chat = msg.get('chat', {})
            cid = str(chat.get('id'))
            text = (msg.get('text') or '').strip().lower()
            name = chat.get('title') or _who(msg.get('from', {}))
            if text.startswith('/stop'):
                if st['chats'].pop(cid, None) is not None:
                    _safe(token, 'sendMessage', {'chat_id': cid, 'text': 'EnerjiGöz: abunəlik dayandırıldı.'})
                continue
            if text.startswith('/help'):
                _safe(token, 'sendMessage', {'chat_id': cid, 'text': HELP})
            elif text.startswith('/status'):
                try:
                    body = status_fn() if status_fn else 'Status hazırda əlçatan deyil: EnerjiGöz tətbiqi işləmir.'
                except Exception as e:          # status mətni heç vaxt sinxronizasiyanı dayandırmasın
                    body = f'Status hazırlanmadı: {e}'
                _safe(token, 'sendMessage', {'chat_id': cid, 'text': body[:MAX_LEN]})
            if cid not in st['chats']:
                st['chats'][cid] = {'name': name, 'username': chat.get('username', ''),
                                    'since': datetime.now().strftime('%Y-%m-%d %H:%M')}
                new_chats.append(name)
                _safe(token, 'sendMessage', {'chat_id': cid, 'text': WELCOME})
        cq = u.get('callback_query')
        if cq:
            parts = (cq.get('data') or '').split('|')
            if len(parts) == 3 and parts[0] == 'fb':
                _, ref, verdict = parts
                who = _who(cq.get('from', {}))
                fb.append({**record_feedback(state_dir, ref, verdict, who), 'ref': ref, 'verdict': verdict})
                _safe(token, 'answerCallbackQuery', {'callback_query_id': cq.get('id'),
                                                     'text': f"Qeyd olundu: {VERDICTS.get(verdict, verdict)}"})
                m = cq.get('message') or {}
                if m:
                    # düymələri götür, nəticəni mesajın altına yaz — eyni xəbərdarlıq iki dəfə cavablanmasın
                    _safe(token, 'editMessageText', {
                        'chat_id': m['chat']['id'], 'message_id': m['message_id'],
                        'text': (m.get('text') or '')[:MAX_LEN - 120] + f"\n\n— {VERDICTS.get(verdict, verdict)} · {who} · "
                                                                       f"{datetime.now():%d.%m %H:%M}"})
    save_state(state_dir, st)
    return {'chats': st['chats'], 'new_chats': new_chats, 'feedback': fb}


def _safe(token, method, payload):
    try:
        return _call(token, method, payload)
    except TelegramError:
        return None


# ----------------------------------------------------------------------------------------------- texts
def alert_ref(alarm, seg) -> str:
    return f'{alarm:%Y%m%d}-{seg}'


def finding_ref(row) -> str:
    return f'T{row.start:%Y%m%d}-{row.end:%m%d}'


def finding_text(row, building: str, tariff: float) -> str:
    """Rəsmi cədvəlin bir sətri → operator mesajı (səbəb + sübut + avadanlıq/miqyas + mühəndis yoxlaması)."""
    kwh = float(row.kwh)
    lines = [f"⚠️ {building} — {row.part}, {row.start:%d.%m.%Y}–{row.end:%d.%m.%Y}",
             f"Artıq: {_n(kwh)} kVt·saat ≈ {_n(kwh * tariff)} AZN (etibarlılıq: {row.confidence})",
             f"Ehtimal olunan səbəb: {row.cause}",
             f"Sübut: {row.evidence}"]
    if getattr(row, 'physical', ''):
        lines += [f"Ehtimal olunan avadanlıq: {row.equip}", f"Miqyas: {row.physical}"]
    lines += [f"Nə yoxlamalı: {row.check}",
              "Yoxlamadan sonra nəticəni düymə ilə qeyd edin: «düzəldildi» → sistem qənaəti tədbir tarixindən ölçüb akt göndərəcək."]
    return '\n'.join(lines)


def summary_text(verdict: str, table, building: str) -> str:
    lines = [f'📋 EnerjiGöz — {building}: rəsmi tapıntılar cədvəli', verdict, '']
    for i, r in enumerate(table.itertuples(), 1):
        lines.append(f"{i}. {r.start:%d.%m}–{r.end:%d.%m} · {r.part} · {_n(r.kwh)} kVt·saat · {r.cause.split(':')[0][:60]}")
    return '\n'.join(lines)


def _n(x: float) -> str:
    return f'{x:,.0f}'.replace(',', ' ')


def escalation_text(a, building: str, title: str | None = None) -> str:
    return (f"⏫ ESKALASİYA — {building}: «{title or a.title}»\n"
            f"Xəbərdarlıq {a.alarm:%d.%m.%Y} göndərilib, tədbir müddəti keçib, israf davam edir.\n"
            f"Növbəti məsul: servis podratçısı / baş energetik. Nəticəni düymə ilə qeyd edin.")
