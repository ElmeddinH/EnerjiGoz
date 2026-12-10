"""Açarların (Gemini API açarı, Telegram tokeni, chat ID) KODUN İÇİNDƏ saxlanması: `enerjigoz/keys.py`.

Məqsəd: zip arxivini açan hər kəs tətbiqi eyni açarlarla dərhal işlədə bilsin, hər dəfə yenidən yazmaq lazım olmasın.
Ayrıca qovluq və ya kompüter faylı yoxdur: açarlar `keys.py` faylındadır, tətbiqin «Administrator ayarları» bölməsində
«Yadda saxla» düyməsi həmin faylı yeniləyir.

Diqqət: `keys.py` adi mətndir və zip-ə düşür. Yalnız pulsuz açarlar üçün nəzərdə tutulub; faylı açıq (public) GitHub-a
qoymaq açarı hamıya göstərir (Google/Telegram belə açarları avtomatik ləğv edə bilər). Açarlar heç vaxt jurnala
yazılmır, ekranda göstərilmir və xəta mətnlərinə düşmür.

Sınaqlar üçün: mühit dəyişəni ENERJIGOZ_SECRETS başqa bir `.py` faylı göstərə bilər.
"""
import ast
import json
import os
import re
import tempfile

NAMES = ('gemini_key', 'telegram_token', 'telegram_chat')
CONST = {'gemini_key': 'GEMINI_API_KEY', 'telegram_token': 'TELEGRAM_BOT_TOKEN', 'telegram_chat': 'TELEGRAM_CHAT_ID'}
MAX_LEN = 512

_HEADER = '''"""EnerjiGöz açarları. Tətbiqdəki «Administrator ayarları → Yadda saxla» düymələri bu faylı yeniləyir.

Bu fayl zip-ə düşür: zip-i açan hər kəs tətbiqi bu açarlarla işlədir. Yalnız pulsuz açarlar yazın;
açıq (public) GitHub-a qoymayın. Boş qoyulan dəyər = açar yoxdur (köməkçi oflayn işləyir, Telegram söndürülür).
"""
'''
_LINE = re.compile(r'^(GEMINI_API_KEY|TELEGRAM_BOT_TOKEN|TELEGRAM_CHAT_ID)\s*=\s*(.*?)\s*$')


def path() -> str:
    return os.environ.get('ENERJIGOZ_SECRETS') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'keys.py')


def _clean(value) -> str:
    v = str(value or '').strip()
    if len(v) > MAX_LEN or any(ord(c) < 32 or ord(c) > 126 for c in v):   # açar tək sətir, yalnız ASCII
        return ''
    return v


def load() -> dict:
    """Koddakı dəyərlər. Fayl yoxdursa və ya pozulubsa boş lüğət (heç vaxt istisna atmır). Fayl idxal edilmir, mətn kimi oxunur."""
    try:
        with open(path(), encoding='utf-8') as f:
            lines = f.read().splitlines()
    except (OSError, ValueError):
        return {}
    inv = {v: k for k, v in CONST.items()}
    out = {}
    for line in lines:
        m = _LINE.match(line)
        if not m:
            continue
        try:
            val = ast.literal_eval(m.group(2))
        except (ValueError, SyntaxError):
            continue
        val = _clean(val) if isinstance(val, str) else ''
        if val:
            out[inv[m.group(1)]] = val
    return out


def get(name: str) -> str:
    return load().get(name, '')


def _write(data: dict) -> None:
    p = path()
    d = os.path.dirname(p) or '.'
    os.makedirs(d, exist_ok=True)
    body = _HEADER + ''.join(f'{CONST[n]} = {json.dumps(data.get(n, ""))}\n' for n in NAMES)   # json sətri = etibarlı Python sətri
    fd, tmp = tempfile.mkstemp(dir=d, prefix='.keys-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            f.write(body)
        os.replace(tmp, p)                                                # atomik: yarımçıq fayl qalmır
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def save(name: str, value: str) -> bool:
    """Dəyəri koda yazır; uğurlu olduqda True. Boş/yararsız dəyər və ya yazıla bilməyən fayl → False (istisna atmır)."""
    if name not in NAMES:
        return False
    v = _clean(value)
    if not v:
        return False
    data = load()
    data[name] = v
    try:
        _write(data)
    except OSError:
        return False
    return True


def delete(name: str) -> bool:
    """Dəyəri boşaldır (yoxdursa da True). Yazıla bilməyibsə False."""
    data = load()
    if name not in data:
        return True
    data.pop(name)
    try:
        _write(data)
    except OSError:
        return False
    return True


def tail(name: str) -> str:
    """Tanımaq üçün dəyərin son 4 simvolu (qısa dəyərlərdə heç nə); tam dəyər heç vaxt qaytarılmır."""
    v = get(name)
    return v[-4:] if len(v) >= 12 else ''
