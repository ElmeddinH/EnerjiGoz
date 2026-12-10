"""Xəbərdarlığı operatorun telefonuna Telegram botu ilə göndərmək (istəyə bağlı, internet tələb edir).

Qurulma (bir dəfə):
  1. Telegram-da @BotFather-ə yazın: /newbot → bota ad verin → TOKEN alın.
  2. Operator öz telefonundan bota istənilən mesaj yazır (məs. /start).
  3. `python -m enerjigoz.notify TOKEN` operatorun CHAT_ID-sini göstərir.
  4. Mühit dəyişənləri: TELEGRAM_BOT_TOKEN=..., TELEGRAM_CHAT_ID=...
     TELEGRAM_CHAT_ID administratorların siyahısıdır: bir neçə ID vergüllə yazılır (məs. 111,222).
     Mesaj YALNIZ bu ID-lərə gedir; bota /start yazan başqa adamlar heç nə almır.
     (və ya tətbiqin sol panelində "📨 Telegram" bölməsinə yazın).

Yalnız Python-un standart kitabxanası istifadə olunur. Token heç yerə yazılmır və xəta mətnlərində göstərilmir.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = 'https://api.telegram.org/bot{token}/{method}'
MAX_LEN = 4096          # Telegram-ın bir mesaj üçün hədd (simvol)
TIMEOUT = 10            # saniyə


def config() -> tuple[str, str]:
    """Token və chat_id mühit dəyişənlərindən; yoxdursa boş sətir."""
    return os.environ.get('TELEGRAM_BOT_TOKEN', '').strip(), os.environ.get('TELEGRAM_CHAT_ID', '').strip()


def admin_ids(chat_id: str | None) -> list[str]:
    """'111, 222;333' -> ['111', '222', '333'] (təkrarlar atılır, sıra saxlanılır)."""
    out = []
    for x in (chat_id or '').replace(';', ',').replace(' ', ',').split(','):
        x = x.strip()
        if x and x not in out:
            out.append(x)
    return out


def split(text: str, limit: int = MAX_LEN) -> list[str]:
    """Uzun mətni sətir sərhədlərində ≤limit simvolluq hissələrə bölür."""
    parts, cur = [], ''
    for line in text.split('\n'):
        while len(line) > limit:                      # tək çox uzun sətir
            if cur:
                parts.append(cur); cur = ''
            parts.append(line[:limit]); line = line[limit:]
        cand = line if not cur else cur + '\n' + line
        if len(cand) > limit:
            parts.append(cur); cur = line
        else:
            cur = cand
    if cur.strip():
        parts.append(cur)
    return parts


def _call(token: str, method: str, params: dict, timeout: float = TIMEOUT) -> dict:
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(API.format(token=token, method=method), data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def _error(e: Exception, token: str) -> str:
    """Xətanı operator üçün sadə dilə çevirir; token mətndə görünmür."""
    if isinstance(e, urllib.error.HTTPError):
        try:
            desc = json.loads(e.read().decode('utf-8')).get('description', '')
        except Exception:
            desc = ''
        if e.code in (401, 404):
            msg = 'bot tokeni yanlışdır'
        elif e.code == 400 and 'chat not found' in desc.lower():
            msg = 'chat_id yanlışdır və ya operator bota hələ yazmayıb'
        elif e.code == 403:
            msg = 'operator botu bloklayıb və ya botla söhbəti başlamayıb'
        elif e.code == 429:
            msg = 'çox tez-tez göndərilir, bir az sonra yenidən cəhd edin'
        else:
            msg = f'Telegram xətası {e.code}' + (f': {desc}' if desc else '')
    elif isinstance(e, (urllib.error.URLError, TimeoutError, OSError)):
        msg = 'internet bağlantısı yoxdur və ya Telegram əlçatan deyil'
    else:
        msg = f'gözlənilməz xəta: {type(e).__name__}'
    return msg.replace(token, '***') if token else msg


def send(text: str, token: str | None = None, chat_id: str | None = None) -> tuple[bool, str]:
    """Mətni administrator(lar)a göndərir; chat_id vergüllə bir neçə ID ola bilər.
    Qaytarır (hamısına çatdımı, izah). Heç vaxt istisna atmır."""
    if token is None or chat_id is None:
        t, c = config()
        token, chat_id = token or t, chat_id or c
    token, ids = (token or '').strip(), admin_ids(chat_id)
    if not token or not ids:
        return False, 'Telegram qurulmayıb: bot tokeni və chat_id lazımdır'
    if len(ids) == 1:
        return _send_one(text, token, ids[0])
    bad = []
    for cid in ids:
        ok, info = _send_one(text, token, cid)
        if not ok:
            bad.append(f'{cid}: {info}')
    if bad:
        return False, f'{len(ids) - len(bad)}/{len(ids)} administratora çatdı; ' + '; '.join(bad)
    return True, f'{len(ids)} administratora göndərildi'


def _send_one(text: str, token: str, chat_id: str) -> tuple[bool, str]:
    parts = split(text)
    if not parts:
        return False, 'boş mesaj göndərilmədi'
    for i, p in enumerate(parts):
        try:
            r = _call(token, 'sendMessage', {'chat_id': chat_id, 'text': p, 'disable_web_page_preview': 'true'})
        except Exception as e:
            sent = f' ({i}/{len(parts)} hissə göndərildi)' if i else ''
            return False, _error(e, token) + sent
        if not r.get('ok'):
            return False, 'Telegram mesajı qəbul etmədi: ' + str(r.get('description', '')).replace(token, '***')
    return True, 'göndərildi' + (f' ({len(parts)} hissə)' if len(parts) > 1 else '')


def chat_ids(token: str) -> tuple[list[tuple[str, str]], str]:
    """Bota son yazanların (chat_id, ad) siyahısı — qurulma üçün."""
    try:
        r = _call(token.strip(), 'getUpdates', {})
    except Exception as e:
        return [], _error(e, token.strip())
    seen = {}
    for u in r.get('result', []):
        m = u.get('message') or u.get('edited_message') or u.get('channel_post') or {}
        ch = m.get('chat') or {}
        if 'id' in ch:
            name = ch.get('title') or ' '.join(x for x in (ch.get('first_name'), ch.get('last_name')) if x) or ch.get('username', '')
            seen[str(ch['id'])] = name
    return list(seen.items()), '' if seen else 'Bota hələ heç kim yazmayıb: operator telefondan bota /start yazsın, sonra yenidən yoxlayın'


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    tok = sys.argv[1] if len(sys.argv) > 1 else config()[0]
    if not tok:
        sys.exit('İstifadə: python -m enerjigoz.notify BOT_TOKEN')
    ids, err = chat_ids(tok)
    for cid, name in ids:
        print(f'TELEGRAM_CHAT_ID={cid}   ({name})')
    if err:
        print(err)
