"""Süni intellekt köməkçisi: administrator bina haqqında sualı adi dildə yazır, cavab yalnız analiz nəticəsindən gəlir.

İş qaydası:
  * Google Gemini (REST, pulsuz limit) sualı anlayır və lazım olan faktları `query.py` alətləri ilə özü soruşur
    (function calling; birinci addımda alət çağırışı məcburidir).
  * Modelin cavabındakı hər rəqəm həmin sualda alətlərin qaytardığı rəqəmlərlə yoxlanılır. Təsdiqlənməyən rəqəm
    varsa, cavab sistemin öz (qaydalara əsaslanan) hesablamasından verilir və ya xəbərdarlıqla göstərilir.
  * Açar yoxdursa, internet yoxdursa, limit dolubsa və ya Gemini xəta qaytarırsa, sadə suallara (ümumi vəziyyət,
    ən böyük itki, tarix, tarix aralığı, ay, rüb, qənaət, pul, həftə sonu, xəbərdarlıqların sayı) oflayn cavab verilir.

Qurulma: mühit dəyişəni GEMINI_API_KEY (Google AI Studio-dan pulsuz açar); istəyə görə GEMINI_MODEL
(boş qalsa, ən çox pulsuz limiti olan «flash-lite» modeli avtomatik seçilir).

Yalnız Python-un standart kitabxanası istifadə olunur (HTTP üçün). Açar heç yerə yazılmır və xəta mətnlərində
göstərilmir.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date as _date, timedelta as _td

import pandas as pd

from . import diagnose, pipeline, savings

API_BASE = 'https://generativelanguage.googleapis.com/v1beta'
TIMEOUT = 30                 # saniyə
MAX_TOOL_ROUNDS = 3          # bir sual üçün ən çox alət çağırışı dövrü (pulsuz limitə qənaət)
MAX_HISTORY = 6              # modelə göndərilən son söhbət növbələri
TEMPERATURE = 0.2
FALLBACK_MODEL = 'gemini-2.5-flash-lite'   # model siyahısı boş gələrsə
_EXCLUDE = ('preview', 'exp', 'image', 'tts', 'audio', 'live')
MINOR = 'məlumat'

SUGGESTED_QUESTIONS = [
    'Ümumi vəziyyət necədir?',
    'Ən böyük itki nə vaxt və niyə olub?',
    '16.01.2025 tarixində nə baş verib?',
    'İyul ayında nə qədər israf olub?',
    'EnerjiGöz işləsəydi nə qədər qənaət olardı?',
    'Həftə sonu nə qədər enerji boşa gedir?',
]

OFFLINE_HELP = ('İnternetsiz (oflayn) rejimdə bu suallara cavab verə bilərəm:\n'
                '• ümumi vəziyyət (məs. «Ümumi vəziyyət necədir?»);\n'
                '• ən böyük itki (məs. «Ən böyük itki nə olub?»);\n'
                '• konkret gün (məs. «16.01.2025 tarixində nə olub?», «16 yanvar», «dünən»);\n'
                '• tarix aralığı (məs. «23 iyun – 16 iyul»);\n'
                '• ay və ya rüb (məs. «İyul ayında nə qədər israf olub?», «1-ci rüb», «keçən ay»);\n'
                '• qənaət (məs. «EnerjiGöz işləsəydi nə qədər qənaət olardı?»);\n'
                '• pul itkisi (məs. «Nə qədər pul itirmişik?»);\n'
                '• həftə sonu israfı (məs. «Həftə sonu nə qədər enerji boşa gedir?»);\n'
                '• xəbərdarlıqların sayı (məs. «Neçə xəbərdarlıq olub?»).')

ERR_NO_KEY = 'API açarı daxil edilməyib, ona görə cavabı sistemin özü (internetsiz) hazırladı.'
ERR_NETWORK = 'İnternet bağlantısı yoxdur və ya Gemini xidməti əlçatan deyil.'
ERR_TIMEOUT = f'Gemini {TIMEOUT} saniyə ərzində cavab vermədi. Bir az sonra yenidən cəhd edin.'
ERR_KEY = ('API açarı yanlışdır və ya bu açarın Gemini-yə icazəsi yoxdur. '
           'Açarı Google AI Studio-da yoxlayın və yenidən daxil edin.')
ERR_QUOTA = ('Gemini-nin pulsuz limiti doldu. Bir dəqiqə sonra yenidən cəhd edin '
             '(gündəlik limit dolubsa, sabah yenilənir).')
ERR_LOCATION = 'Gemini xidməti bu ölkədən və ya bu hesab üçün əlçatan deyil.'
ERR_SERVER = 'Gemini serverində müvəqqəti problem var ({code}). Bir az sonra yenidən cəhd edin.'
ERR_BAD_RESPONSE = 'Gemini-dən anlaşılmaz cavab gəldi. Bir az sonra yenidən cəhd edin.'
ERR_BLOCKED = 'Gemini bu sualı təhlükəsizlik qaydalarına görə cavablandırmadı. Sualı başqa sözlərlə yazın.'
ERR_EMPTY = 'Gemini boş cavab qaytardı. Sualı bir az fərqli yazıb yenidən cəhd edin.'
ERR_NO_ANSWER = 'Bağışlayın, bu suala oflayn rejimdə cavab tapa bilmədim.'
ERR_UNVERIFIED = ('Süni intellektin cavabında yoxlanılmayan rəqəm olduğu üçün cavab sistemin öz hesablamasından '
                  'verildi.')
WARN_UNVERIFIED = ('⚠️ Bu cavabdakı bəzi rəqəmlər sistemin hesablamaları ilə təsdiqlənmədi; xahiş edirik, '
                   '«Hadisələr tarixçəsi» bölməsində yoxlayın.')


@dataclass
class Reply:
    text: str
    ok: bool
    offline: bool = False
    tools_used: list[str] = field(default_factory=list)
    error: str | None = None
    verified: bool = True          # False: modelin cavabında alətlərlə təsdiqlənməyən rəqəm qalıb
    model: str | None = None       # cavabı hazırlayan Gemini modeli (oflayn cavabda None)


class AssistantError(Exception):
    """İstifadəçi üçün sadə dildə xəta."""

    def __init__(self, msg: str):
        super().__init__(msg)
        self.msg = msg


# ---------------------------------------------------------------- configuration and HTTP
def config() -> tuple[str, str]:
    """(api_key, model) mühit dəyişənlərindən; yoxdursa boş sətir."""
    return os.environ.get('GEMINI_API_KEY', '').strip(), os.environ.get('GEMINI_MODEL', '').strip()


def _urllib_http(method: str, url: str, headers: dict, body: dict | None, timeout: float) -> dict:
    data = json.dumps(body).encode('utf-8') if body is not None else None
    h = dict(headers)
    if data is not None:
        h['Content-Type'] = 'application/json; charset=utf-8'
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def _redact(text: str, key: str | None) -> str:
    text = str(text)
    return text.replace(key, '***') if key else text


def _http_error_detail(e: urllib.error.HTTPError) -> tuple[str, str]:
    """(message, status) Gemini-nin xəta gövdəsindən."""
    try:
        err = json.loads(e.read().decode('utf-8')).get('error', {})
        return str(err.get('message', '')), str(err.get('status', ''))
    except Exception:                                  # noqa: BLE001
        return '', ''


def _to_error(e: Exception, key: str | None, model: str | None = None, names=()) -> AssistantError:
    """İstisnanı istifadəçi üçün sadə dilə çevirir; açar mətndə görünmür."""
    if isinstance(e, AssistantError):
        return AssistantError(_redact(e.msg, key))
    if isinstance(e, urllib.error.HTTPError):
        desc, status = _http_error_detail(e)
        low = desc.lower()
        if e.code == 429 or status == 'RESOURCE_EXHAUSTED':
            msg = ERR_QUOTA
        elif 'location' in low and e.code in (400, 403):
            msg = ERR_LOCATION
        elif e.code in (401, 403) or (e.code == 400 and ('api key' in low or 'api_key' in low)):
            msg = ERR_KEY
        elif e.code == 404:
            other = [n for n in names if n != model][:3]
            msg = (f'«{model or "?"}» modeli tapılmadı və ya bu API açarı üçün əlçatan deyil. Sol paneldə «Model» '
                   f'sahəsini boş qoyun (sistem modeli özü seçər) və ya başqa model yazın'
                   + (f', məsələn: {", ".join(other)}.' if other else '.'))
        elif 500 <= e.code < 600:
            msg = ERR_SERVER.format(code=e.code)
        else:
            msg = f'Gemini sorğunu qəbul etmədi (xəta {e.code})' + (f': {desc}' if desc else '.')
    elif isinstance(e, TimeoutError) or isinstance(getattr(e, 'reason', None), TimeoutError):
        msg = ERR_TIMEOUT
    elif isinstance(e, (urllib.error.URLError, ConnectionError, OSError)):
        msg = ERR_NETWORK
    elif isinstance(e, ValueError):                     # JSON pozulub
        msg = ERR_BAD_RESPONSE
    else:
        msg = f'Gözlənilməz xəta: {type(e).__name__}.'
    return AssistantError(_redact(msg, key))


# ---------------------------------------------------------------- model choice
def list_models(api_key: str, http=None) -> tuple[list[str], str | None]:
    """generateContent dəstəkləyən modellərin adları ('models/' prefiksi olmadan) və xəta (yoxdursa None)."""
    names, err = _list_models(api_key, http)
    return names, (err.msg if err else None)


def _list_models(api_key: str, http=None) -> tuple[list[str], AssistantError | None]:
    http = http or _urllib_http
    names, token = [], ''
    try:
        for _ in range(10):                            # səhifələr
            url = f'{API_BASE}/models?pageSize=200' + (f'&pageToken={urllib.parse.quote(token)}' if token else '')
            resp = http('GET', url, {'x-goog-api-key': api_key}, None, TIMEOUT)
            for m in resp.get('models', []) or []:
                if 'generateContent' in (m.get('supportedGenerationMethods') or []):
                    n = str(m.get('name', ''))
                    n = n[len('models/'):] if n.startswith('models/') else n
                    if n and n not in names:
                        names.append(n)
            token = resp.get('nextPageToken') or ''
            if not token:
                break
    except Exception as e:                             # noqa: BLE001
        return names, _to_error(e, api_key)
    return names, None


def _version(name: str) -> tuple[int, ...]:
    """'gemini-3.5-flash-lite' -> (3, 5); versiyasız ad -> ()."""
    m = re.search(r'(\d+(?:\.\d+)*)', name)
    return tuple(int(x) for x in m.group(1).split('.')) if m else ()


def _clean_name(name: str) -> bool:
    return not any(x in name.lower() for x in _EXCLUDE)


def pick_model(names: list[str]) -> str:
    """Ən yeni 'flash-lite' (ən böyük pulsuz gündəlik limit), yoxdursa ən yeni 'flash', yoxdursa birincisi.
    preview/exp/image/tts/audio/live adları yalnız başqa seçim olmayanda götürülür."""
    names = [n for n in names if n]
    if not names:
        return ''

    def newest(group):
        # ən yüksək versiya; bərabər olanda qısa ad (məs. '-001' sonluğu olmayan)
        return sorted(group, key=lambda n: (_version(n), -len(n)), reverse=True)[0]

    clean = [n for n in names if _clean_name(n)]
    for pool in (clean, names):
        lite = [n for n in pool if 'flash-lite' in n.lower()]
        if lite:
            return newest(lite)
        flash = [n for n in pool if 'flash' in n.lower()]
        if flash:
            return newest(flash)
    return clean[0] if clean else names[0]


# ---------------------------------------------------------------- facts (query.py) and text helpers
def _query():
    return importlib.import_module(__package__ + '.query')


def _n(x) -> str:
    try:
        return pipeline.fmt(float(x))
    except (TypeError, ValueError):
        return '—'


def _d1(x) -> str:
    try:
        return f'{float(x):.1f}'.replace('.', ',')
    except (TypeError, ValueError):
        return '—'


def _dmy(s) -> str:
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', str(s or ''))
    return f'{m.group(3)}.{m.group(2)}.{m.group(1)}' if m else str(s or '—')


def _sentence(s) -> str:
    s = str(s or '').strip()
    return s if not s or s[-1] in '.!?' else s + '.'


def _iso(x) -> str | None:
    """date/datetime/Timestamp/'YYYY-MM-DD…'/'dd.mm.yyyy' -> 'YYYY-MM-DD'; tanınmasa None."""
    if x is None or x == '':
        return None
    if hasattr(x, 'strftime'):
        try:
            return x.strftime('%Y-%m-%d')
        except (ValueError, TypeError):
            return None
    s = str(x).strip()
    if m := re.match(r'(\d{4})-(\d{2})-(\d{2})', s):
        return m.group(0)
    if m := re.fullmatch(r'(\d{1,2})\.(\d{1,2})\.(\d{4})', s):
        try:
            return _date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    return None


def _ts(iso: str) -> pd.Timestamp:
    return pd.Timestamp(iso)


def _month_bounds(ym: str) -> tuple[str, str]:
    y, m = int(ym[:4]), int(ym[5:7])
    last = (_date(y + (m == 12), m % 12 + 1, 1) - _td(days=1)).day
    return f'{ym}-01', f'{ym}-{last:02d}'


MONTH_NAMES = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'İyun', 'İyul', 'Avqust', 'Sentyabr', 'Oktyabr',
               'Noyabr', 'Dekabr']


def _month_label(ym: str) -> str:
    return f'{MONTH_NAMES[int(ym[5:7]) - 1]} {ym[:4]}'


# ---------------------------------------------------------------- replay date (as_of)
def _alert_map(r) -> dict:
    """Epizod id -> alarm, code, code_initial, diagnosis_day ('YYYY-MM-DD')."""
    out = {}
    for _, a in r.alerts.iterrows():
        out[f'{pd.Timestamp(a.start):%Y-%m-%d}-{a.seg}'] = dict(
            seg=a.seg, start=f'{pd.Timestamp(a.start):%Y-%m-%d}', alarm=f'{pd.Timestamp(a.alarm):%Y-%m-%d}',
            code=a.code, code_initial=a.get('code_initial') or a.code,
            diagnosis_day=f'{pd.Timestamp(a.diagnosis_day):%Y-%m-%d}' if pd.notna(a.get('diagnosis_day'))
            else f'{pd.Timestamp(a.alarm):%Y-%m-%d}')
    return out


def _excess_until(r, seg: str, start: str, as_of: str) -> float | None:
    """Epizodun as_of tarixinə qədər yığılmış artıq istehlakı (epizod günləri üzrə)."""
    for ep in r.episodes or []:
        if ep.seg == seg and f'{pd.Timestamp(ep.start):%Y-%m-%d}' == start:
            days = [d for d in ep.days if pd.Timestamp(d) <= _ts(as_of)]
            d = r.daily
            return float(d[(d.seg == seg) & d.date.isin(days)].excess.sum())
    return None


def _as_of_eps(r, eps, as_of: str | None, amap: dict | None = None) -> list:
    """Yalnız as_of tarixində məlum olan epizodlar; diaqnoz hələ yenilənməyibsə, ilkin diaqnoz göstərilir;
    davam edən epizodun sonu və həcmi as_of tarixinə qədər kəsilir."""
    eps = [e for e in (eps or []) if isinstance(e, dict)]
    if not as_of:
        return eps
    amap = amap if amap is not None else _alert_map(r)
    out = []
    for e in eps:
        info = amap.get(e.get('id')) or {}
        alarm = e.get('alarm') or info.get('alarm') or e.get('start') or ''
        if alarm > as_of:
            continue
        e = dict(e)
        ci, code = info.get('code_initial'), info.get('code')
        if ci and ci != code and as_of < info.get('diagnosis_day', '') and ci in diagnose.CATALOG:
            c = diagnose.CATALOG[ci]
            e.update(cause_code=ci, cause_title=c['title'], cause=c['cause'], action=c['action'], owner=c['owner'],
                     guard=c['guard'], diagnosis_note='ilkin diaqnoz (trend hələ təsdiqlənməyib)')
            if 'title' in e:
                e['title'] = c['title']
            for k in ('message', 'diagnosis_updated'):
                e.pop(k, None)
        if (e.get('end') or '') > as_of:
            e['end'], e['ongoing'] = as_of, True
            x = _excess_until(r, info.get('seg', str(e.get('id', ''))[11:]), e.get('start', ''), as_of)
            if x is not None:
                e['excess_kwh'] = round(x, 1)
                e['excess_azn'] = round(x * savings.TARIFF_AZN_PER_KWH, 1)
        out.append(e)
    return out


# ---------------------------------------------------------------- system instruction
def system_instruction(r, building: str, as_of=None) -> str:
    """Gemini üçün sistem təlimatı (bina adı, məlumat dövrü, tarif; oynatma tarixi verilibsə, o da)."""
    try:
        s = _query().summary(r, building)
    except Exception:                                  # noqa: BLE001
        s = {}
    s = s if isinstance(s, dict) else {}
    p0, p1 = s.get('period_start') or '', s.get('period_end') or ''
    year = p1[:4] if p1 else '?'
    tariff = str(s.get('tariff_azn_per_kwh', savings.TARIFF_AZN_PER_KWH)).replace('.', ',')
    co2 = str(s.get('co2_kg_per_kwh', savings.CO2_KG_PER_KWH)).replace('.', ',')
    text = (
        f'You are "EnerjiGöz", the energy-saving assistant for the building «{building}». You answer questions from '
        f'the building administrator and staff about this building\'s electricity use and energy waste.\n'
        f'Data period: {_dmy(p0)} – {_dmy(p1)} (hourly meter data); "this year" means {year}. '
        f'Tariff: {tariff} AZN per kVt·saat. CO2 factor: {co2} kg per kVt·saat. Units: energy in kVt·saat, power in kVt, '
        f'money in AZN. "Normal" consumption is the model baseline for the same weather, working hours and occupancy; '
        f'"artıq istehlak"/excess = actual minus normal.\n'
        'Rules:\n'
        '1. Always answer in formal, plain Azerbaijani (Latin script, polite "Siz" form), with simple words that an '
        'elderly person who is not an engineer understands. Briefly explain any technical term.\n'
        '2. Keep answers short: at most 6 sentences, unless the user asks for details.\n'
        '3. Use ONLY facts returned by the tools. Call a tool whenever you need a number, date, episode or cause. '
        'Never invent, estimate or recalculate numbers yourself (no sums, no multiplications): quote the numbers '
        'exactly as the tools return them, rounded. Every number in your answer is checked against the tool results. '
        'If the tools do not contain the answer, say clearly that the data does not contain it '
        '("Bu barədə məlumatda cavab yoxdur") and suggest what can be asked.\n'
        '4. Write dates as dd.mm.yyyy; write numbers with a space as thousands separator and a decimal comma '
        '(e.g. 22 519 kVt·saat, 6,4 kVt).\n'
        '5. Causes are probable hypotheses derived from meter data only: always say they must be verified on site '
        '("yerində yoxlanılmalıdır").\n'
        '6. Episodes with severity "məlumat" are minor signals (hidden by default); mention them only when asked or '
        'when they are the only relevant fact. Savings are a backtest estimate ("EnerjiGöz işləsəydi"), not a '
        'guarantee; quote the "baza" scenario unless asked otherwise. When a figure covers the whole data period, '
        'say so explicitly.\n'
        '7. Politely refuse questions unrelated to this building\'s energy use or the EnerjiGöz system.'
    )
    a = _iso(as_of)
    if a and (not p1 or a < p1):
        text += (f'\n8. REPLAY MODE: today is {_dmy(a)}. Anything after this date is the future: never mention it. '
                 f'İstifadəçi sistemi {_dmy(a)} tarixinə qədər oynadır; yalnız həmin tarixə qədər məlum olanları deyin; '
                 f'epizodun ilkin diaqnozu sonradan dəyişibsə, həmin tarixdə ilkin diaqnozu deyin.')
    return text


# ---------------------------------------------------------------- number verification
_SP = re.compile(r'[\u00a0\u202f\u2007\u2009]')
_MONTHS_ALL = r'(?:yanvar|fevral|mart|aprel|may|iyun|iyul|avqust|avgust|sentyabr|sentabr|oktyabr|oktabr|noyabr|dekabr)'
_ORD = r'(?:inci|nci|uncu|ncu|ci|cu)'


def _numbers(text: str) -> list[tuple[str, float]]:
    """Mətndəki rəqəmlər (tarixlər, saatlar, sıra sayları, illər çıxarılmaqla): [(yazılış, dəyər)]."""
    t = _fold(_SP.sub(' ', str(text or '')))
    t = re.sub(r'\b\d{4}-\d{1,2}-\d{1,2}\b', ' ', t)                       # 2025-01-16
    t = re.sub(r'\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b', ' ', t)               # 16.01.2025
    t = re.sub(r'\b\d{1,2}:\d{2}\b', ' ', t)                               # 08:00
    t = re.sub(r'\b(?:[12]?\d|3[01])\.(?:0[1-9]|1[0-2])\b(?![.,]\d)', ' ', t)   # 23.06 (gün.ay)
    t = re.sub(r'\b\d{1,2}(?:\s*-?\s*' + _ORD + r')?\s+' + _MONTHS_ALL + r'[a-z]*', ' ', t)   # 16 yanvar
    t = re.sub(r'\b' + _MONTHS_ALL + r'[a-z]*\s+\d{1,2}\b(?![\d ]*\d{3})', ' ', t)             # iyun 23-dən
    t = re.sub(r'\b\d+\s*-\s*' + _ORD + r'\b', ' ', t)                     # 2025-ci, 1-ci
    out = []
    for m in re.finditer(r'(?<![\d.,])(\d{1,3}(?: \d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?!\d)', t):
        tok = m.group(1)
        v = float(tok.replace(' ', '').replace(',', '.'))
        if re.fullmatch(r'\d{4}', tok) and 1900 <= v <= 2100:                # il
            continue
        out.append((tok, v))
    return out


def _pool(x, acc: list | None = None) -> list[float]:
    """Alət nəticələrindəki bütün rəqəmlər (+ siyahı uzunluqları, mətn içindəki rəqəmlər)."""
    acc = [] if acc is None else acc
    if isinstance(x, bool):
        return acc
    if isinstance(x, (int, float)):
        acc.append(abs(float(x)))
    elif isinstance(x, str):
        acc.extend(abs(v) for _, v in _numbers(x))
    elif isinstance(x, dict):
        for v in x.values():
            _pool(v, acc)
    elif isinstance(x, (list, tuple)):
        acc.append(float(len(x)))
        for v in x:
            _pool(v, acc)
    return acc


def _matches(v: float, pool) -> bool:
    v = abs(v)
    if v in (0.0, 1.0):
        return True
    return any(abs(v - t) <= 0.5 or abs(v - t) <= 0.005 * t for t in pool)


def unverified_numbers(answer: str, tool_results: list, question: str = '') -> list[str]:
    """Cavabdakı, alət nəticələrində (yuvarlaqlaşdırma nəzərə alınmaqla) və sualda olmayan rəqəmlər."""
    pool = _pool(tool_results) + [savings.TARIFF_AZN_PER_KWH, savings.CO2_KG_PER_KWH, 100.0]
    asked = [v for _, v in _numbers(question)]
    return [tok for tok, v in _numbers(answer)
            if not any(abs(v - a) < 1e-9 for a in asked) and not _matches(v, pool)]


# ---------------------------------------------------------------- offline: parsing the question
_FOLD = str.maketrans({'ə': 'e', 'ı': 'i', 'ö': 'o', 'ü': 'u', 'ğ': 'g', 'ş': 's', 'ç': 'c', '\u0307': None,
                       '’': "'", '‘': "'", '–': '-', '—': '-'})


def _fold(s: str) -> str:
    """Kiçik hərf + Azərbaycan hərfləri latın ASCII-yə: 'İyulda Ən böyük' -> 'iyulda en boyuk'."""
    return re.sub(r'\s+', ' ', str(s).lower().translate(_FOLD)).strip()


_MONTH_OF = {'yanvar': 1, 'fevral': 2, 'mart': 3, 'aprel': 4, 'may': 5, 'iyun': 6, 'iyul': 7, 'avqust': 8,
             'avgust': 8, 'sentyabr': 9, 'sentabr': 9, 'oktyabr': 10, 'oktabr': 10, 'noyabr': 11, 'dekabr': 12}
_MAY_SUFFIX = r'(?:da|dan|in|ina|inda|adek|adak|a(?=\s+(?:qeder|kimi|dek|dak)\b))?\b'
# bir qrup: ayın kökü. 'may' yalnız Azərbaycan şəkilçisi ilə və ya şəkilçisiz (sonra kontekst yoxlanılır)
_M = (r'(yanvar|fevral|mart|aprel|iyun|iyul|avqust|avgust|sentyabr|sentabr|oktyabr|oktabr|noyabr|dekabr'
      r'|may(?=' + _MAY_SUFFIX + r'))[a-z]*')


def _english_may(t: str) -> str:
    return re.sub(r'\bmay\s*be\b|\bmaybe\b', ' ', t)


def _years(p0: str, p1: str) -> list[int]:
    try:
        y0, y1 = int(p0[:4]), int(p1[:4])
        return list(range(y1, y0 - 1, -1))             # ən son il birinci
    except (TypeError, ValueError):
        return [_date.today().year]


def _pick_year(day: int, month: int, p0: str, p1: str) -> int:
    """İli yazılmayan tarix üçün məlumat dövrünə düşən (ən son) il."""
    ys = _years(p0, p1)
    for y in ys:
        try:
            iso = _date(y, month, day).isoformat()
        except ValueError:
            continue
        if p0 <= iso <= p1:
            return y
    return ys[0]


_DATE_PATTERNS = [
    r'\b(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b',
    r'(?<![\d,.])(?P<d>\d{1,2})[./](?P<m>\d{1,2})(?:[./](?P<y>\d{4}|\d{2}))?(?![\d,]|\.\d)(?!\s*(?:kvt|kw|azn|%))',
    r'(?<![\d,.])(?P<d>\d{1,2})-(?P<m>\d{1,2})-(?P<y>\d{4})\b',
    r'(?<![\d,.])(?P<d>\d{1,2})(?:\s*-?\s*' + _ORD + r')?\s+' + _M.replace('(yanvar', '(?P<mn>yanvar', 1)
    + r'(?:\s+(?P<y>20\d{2})\b)?',
    r'\b' + _M.replace('(yanvar', '(?P<mn>yanvar', 1)
    + r'\s+(?P<d>\d{1,2})(?![\d,.])(?!\s*(?:kvt|azn|gun|saat|%))(?:\s*-?\s*[a-z]*\s+(?P<y>20\d{2})\b)?',
]


def _find_dates(text: str, p0: str = '', p1: str = '') -> tuple[list[str], list[str]]:
    """Sualdakı tarixlər, mətndəki sıra ilə: (düzgün 'YYYY-MM-DD' siyahısı, mövcud olmayan tarixlər 'dd.mm.yyyy')."""
    t = _english_may(_fold(text))
    gy = re.search(r'(?<![\d.\-/])(20\d{2})(?![\d.\-/])', t)
    found, spans = [], []
    for pat in _DATE_PATTERNS:
        for mt in re.finditer(pat, t):
            if any(mt.start() < b and a < mt.end() for a, b in spans):
                continue
            g = mt.groupdict()
            d = int(g['d'])
            m = _MONTH_OF[g['mn']] if g.get('mn') else int(g['m'])
            if not (1 <= d <= 31 and 1 <= m <= 12):
                continue
            y = int(g['y']) if g.get('y') else (int(gy.group(1)) if gy else _pick_year(d, m, p0, p1))
            y += 2000 if y < 100 else 0
            spans.append((mt.start(), mt.end()))
            try:
                found.append((mt.start(), _date(y, m, d).isoformat(), None))
            except ValueError:
                found.append((mt.start(), None, f'{d:02d}.{m:02d}.{y}'))
    found.sort()
    return [iso for _, iso, _ in found if iso], [bad for _, _, bad in found if bad]


def _find_date(text: str, p0: str = '', p1: str = '') -> str | None:
    """Sualdakı birinci tarix -> 'YYYY-MM-DD' (yoxdursa və ya mövcud deyilsə None)."""
    ok, _ = _find_dates(text, p0, p1)
    return ok[0] if ok else None


def _find_months(text: str, p0: str = '', p1: str = '') -> list[str]:
    """Sualdakı ay adları -> ['YYYY-MM', ...] ('aprel ayında', 'iyulda', 'may ayı', '1 may'; ingiliscə 'may' yox)."""
    t = _english_may(_fold(text))
    gy = re.search(r'(?<![\d.\-/])(20\d{2})(?![\d.\-/])', t)
    out = []
    for mt in re.finditer(r'\b' + _M, t):
        stem = mt.group(1)
        if stem == 'may' and mt.group(0) == 'may':     # şəkilçisiz 'may': yalnız aydın kontekstdə
            after, before = t[mt.end():], t[:mt.start()]
            if not (re.match(r'\s+(?:ay|20\d{2})', after) or re.search(r'\d\s*$', before)):
                continue
        m = _MONTH_OF[stem]
        if gy:
            ym = f'{int(gy.group(1)):04d}-{m:02d}'
        else:
            ym = next((f'{y:04d}-{m:02d}' for y in _years(p0, p1)
                       if f'{y:04d}-{m:02d}-01' <= (p1 or '9999') and f'{y:04d}-{m:02d}-31' >= (p0 or '0000')),
                      f'{_years(p0, p1)[0]:04d}-{m:02d}')
        if ym not in out:
            out.append(ym)
    return out


def _find_month(text: str, p0: str = '', p1: str = '') -> str | None:
    ms = _find_months(text, p0, p1)
    return ms[0] if ms else None


_QUARTER_WORDS = {'birinci': 1, 'ikinci': 2, 'ucuncu': 3, 'dorduncu': 4}


def _find_quarter(t: str) -> int | None:
    if mt := re.search(r'\b([1-4])\s*-?\s*(?:' + _ORD + r')?\s*rub', t):
        return int(mt.group(1))
    if mt := re.search(r'\b(birinci|ikinci|ucuncu|dorduncu)\s+rub', t):
        return _QUARTER_WORDS[mt.group(1)]
    return None


# ---------------------------------------------------------------- offline answers
class _Ctx:
    def __init__(self, q, r, building, as_of):
        self.q, self.r, self.building = q, r, building
        s = q.summary(r, building)
        self.s = s if isinstance(s, dict) and not s.get('error') else {}
        self.p0, self.p1 = self.s.get('period_start') or '', self.s.get('period_end') or ''
        a = _iso(as_of)
        self.as_of = a if a and (not self.p1 or a < self.p1) else None
        self.ref = self.as_of or self.p1                # "bu gün"
        self._amap = None

    def eps(self, eps):
        if self.as_of and self._amap is None:
            self._amap = _alert_map(self.r)
        return _as_of_eps(self.r, eps, self.as_of, self._amap)

    def scope(self) -> str:
        if self.as_of:
            return (f'Sistem {_dmy(self.as_of)} tarixinə qədər oynadılır; rəqəmlər {_dmy(self.p0)} – '
                    f'{_dmy(self.as_of)} dövrü üzrədir.')
        full = self.p0[5:] == '01-01' and self.p1[5:] == '12-31' and self.p0[:4] == self.p1[:4]
        return (f'Bütün il üzrə ({_dmy(self.p0)} – {_dmy(self.p1)}).' if full
                else f'Bütün məlumat dövrü üzrə ({_dmy(self.p0)} – {_dmy(self.p1)}).')

    def year_note(self) -> str:
        return (f' (Bu hesab bütün məlumat dövrü, {_dmy(self.p0)} – {_dmy(self.p1)}, üzrədir; oynatma tarixindən '
                f'asılı deyil.)' if self.as_of else '')

    def future(self, iso: str) -> str | None:
        if self.as_of and iso > self.as_of:
            return (f'{_dmy(iso)} tarixi hələ gəlməyib: sistem {_dmy(self.as_of)} tarixinə qədər oynadılır. '
                    f'Həmin tarixə qədər olan günlər barədə soruşa bilərsiniz.')
        return None


def _err(x) -> str | None:
    return x.get('error') if isinstance(x, dict) and x.get('error') else None


def _list(x) -> list:
    if isinstance(x, dict):
        return x.get('episodes', []) if not x.get('error') else []
    return x or []


def _ep_line(e: dict) -> str:
    tail = ' (davam edir)' if e.get('ongoing') else ''
    return (f"• {_dmy(e.get('start'))}–{_dmy(e.get('end'))}{tail}: {e.get('cause_title', e.get('title', ''))} — "
            f"{_n(e.get('excess_kwh'))} kVt·saat ≈ {_n(e.get('excess_azn', (e.get('excess_kwh') or 0) * savings.TARIFF_AZN_PER_KWH))} AZN")


def _ans_day(c: _Ctx, iso: str) -> str:
    if f := c.future(iso):
        return f
    d = c.q.day(c.r, iso)
    if e := _err(d):
        return e
    exc, pct = d.get('excess_kwh') or 0.0, d.get('excess_pct')
    lines = [f"{_dmy(d.get('date'))} ({d.get('weekday', '')}, {'iş günü' if d.get('working_day') else 'qeyri-iş günü'}), "
             f"orta temperatur {_d1(d.get('temp_mean'))} °C.",
             f"Faktiki istehlak {_n(d.get('actual_kwh'))} kVt·saat, normal səviyyə {_n(d.get('normal_kwh'))} kVt·saat: "
             + ('istehlak normaya bərabərdir.' if abs(exc) < 0.5 else
                f"{'normadan artıq' if exc > 0 else 'normadan az'} {_n(abs(exc))} kVt·saat"
                + (f' ({pct:+.0f}%)' if isinstance(pct, (int, float)) else '')
                + (f' ≈ {_n(exc * savings.TARIFF_AZN_PER_KWH)} AZN' if exc > 0 else '') + '.')]
    raw = d.get('episodes') or [{'id': i} for i in d.get('episode_ids') or []]
    full = []
    for e in raw:
        x = c.q.episode(c.r, e.get('id'))
        full.append(x if not _err(x) else dict(e, start=None))
    full = c.eps([x for x in full if x.get('start')])
    explained = False
    for x in full:
        minor = ' (kiçik siqnal)' if x.get('severity') == MINOR else ''
        if x.get('part') == 'iş saatları' and not d.get('working_day'):
            lines.append(f"Bu tarix «{x.get('cause_title')}» epizodunun dövrünə düşür ({_dmy(x.get('start'))}–"
                         f"{_dmy(x.get('end'))}), lakin həmin epizod iş günlərinin iş saatlarına aiddir; bu gün iş "
                         f"günü deyil.")
            continue
        lines.append(f"Bu gün «{x.get('cause_title')}» epizoduna düşür{minor}: {_dmy(x.get('start'))}–"
                     f"{_dmy(x.get('end'))}{' (davam edir)' if x.get('ongoing') else ''}, cəmi artıq "
                     f"{_n(x.get('excess_kwh'))} kVt·saat. Ehtimal olunan səbəb: {_sentence(x.get('cause'))} "
                     f"Nə etməli: {_sentence(x.get('action'))}")
        explained = True
    if not full:
        lines.append('Bu gün üçün israf xəbərdarlığı yoxdur.')
    top = [h for h in d.get('top_hours') or [] if (h.get('excess_kwh') or 0) > 0]
    if explained and top:
        lines.append('Ən çox artıq istehlak olan saatlar: '
                     + ', '.join(f"{int(h['hour']):02d}:00 (+{_d1(h['excess_kwh'])} kVt·saat)" for h in top) + '.')
    if explained:
        lines.append('Səbəb ehtimaldır, yerində yoxlanılmalıdır.')
    return '\n'.join(lines)


def _ans_range(c: _Ctx, s: str, e: str, label: str | None = None) -> str:
    if s > e:
        s, e = e, s
    if f := c.future(s):
        return f
    if c.p1 and (s > c.p1 or e < c.p0):
        return f'Bu dövr üçün məlumat yoxdur. Məlumat {_dmy(c.p0)} – {_dmy(c.p1)} dövrünü əhatə edir.'
    lim = c.as_of or c.p1
    s2, e2 = max(s, c.p0 or s), min(e, lim or e)
    d = c.r.daily
    msk = (d.date >= _ts(s2)) & (d.date <= _ts(e2))
    actual, normal = float(d.kwh[msk].sum()), float(d.base[msk].sum())
    waste = float(d.excess.clip(lower=0)[msk & (d.z > 2)].sum())
    head = (label + f' ({_dmy(s2)} – {_dmy(e2)})') if label else f'{_dmy(s2)} – {_dmy(e2)} dövrü'
    lines = []
    if (s2, e2) != (s, e):
        lines.append(f'Məlumat yalnız {_dmy(s2)} – {_dmy(e2)} dövrü üçün var; cavab bu dövr üzrədir.')
    lines.append(f'{head}: faktiki istehlak {_n(actual)} kVt·saat, normal səviyyə {_n(normal)} kVt·saat. '
                 f'Qeyri-adi günlər üzrə israf {_n(waste)} kVt·saat ≈ {_n(waste * savings.TARIFF_AZN_PER_KWH)} AZN.')
    eps = c.eps(_list(c.q.episodes(c.r, s2, e2)))
    if eps:
        lines.append('Bu dövrə düşən əsas israf halları (hər birinin tam həcmi):')
        lines += [_ep_line(x) for x in eps]
        lines.append('Səbəblər ehtimaldır, yerində yoxlanılmalıdır.')
    else:
        lines.append('Bu dövrdə əsas israf halı olmayıb.')
    return '\n'.join(lines)


def _ans_month(c: _Ctx, ym: str) -> str:
    m0, m1 = _month_bounds(ym)
    if f := c.future(m0):
        return f
    if c.as_of and c.as_of < m1:                       # ay hələ bitməyib: yalnız bilinən günlər
        return _ans_range(c, m0, c.as_of, _month_label(ym))
    m = c.q.month(c.r, ym)
    if e := _err(m):
        return e
    waste = m.get('waste_kwh') or 0.0
    azn = m.get('waste_azn', waste * savings.TARIFF_AZN_PER_KWH)
    lines = [f"{m.get('month_name', ym)}: faktiki istehlak {_n(m.get('actual_kwh'))} kVt·saat, normal səviyyə "
             f"{_n(m.get('normal_kwh'))} kVt·saat. Qeyri-adi günlər üzrə israf {_n(waste)} kVt·saat ≈ {_n(azn)} AZN. "
             f"Orta temperatur {_d1(m.get('temp_mean'))} °C."]
    eps = c.eps([x for x in m.get('episodes') or [] if isinstance(x, dict)])
    if eps:
        lines.append('Bu aya düşən əsas israf halları (hər birinin tam həcmi):')
        lines += [_ep_line(x) for x in eps]
        lines.append('Səbəblər ehtimaldır, yerində yoxlanılmalıdır.')
    else:
        lines.append('Bu ayda əsas israf halı olmayıb.')
    if m.get('weekend_gap_kw') is not None:
        lines.append(f"Həftə sonu gecələri bina iş günü gecəsindən orta hesabla {_d1(m['weekend_gap_kw'])} kVt çox "
                     f"işlədib.")
    return '\n'.join(lines)


def _ans_top(c: _Ctx, s: str | None = None, e: str | None = None, label: str | None = None) -> str:
    if s:
        eps = _list(c.q.episodes(c.r, s, e))
    else:
        eps = c.q.top_episodes(c.r, 20)
        if x := _err(eps):
            return x
        eps = _list(eps)
    eps = sorted(c.eps(eps), key=lambda x: -(x.get('excess_kwh') or 0))[:3]
    where = f'{label} ' if label else ''
    if not eps:
        return f'{where}Məlumatda əhəmiyyətli israf halı aşkarlanmayıb.'.strip()
    a = eps[0]
    lines = ([] if s else [c.scope()]) + [
        f"{where + 'ən' if where else 'Ən'} böyük itki: «{a.get('cause_title')}» — {_dmy(a.get('start'))}–"
        f"{_dmy(a.get('end'))}{' (davam edir)' if a.get('ongoing') else ''} ({a.get('part', '')}). Artıq istehlak "
        f"{_n(a.get('excess_kwh'))} kVt·saat ≈ {_n(a.get('excess_azn'))} AZN.",
        f"Ehtimal olunan səbəb: {_sentence(a.get('cause'))}",
        f"Nə etməli: {_sentence(a.get('action'))} Məsul: {_sentence(a.get('owner'))}"]
    if len(eps) > 1:
        lines.append('Sonrakı ən böyük itkilər: ' + '; '.join(
            f"«{x.get('cause_title')}» {_dmy(x.get('start'))}–{_dmy(x.get('end'))}, {_n(x.get('excess_kwh'))} kVt·saat"
            for x in eps[1:]) + '.')
    lines.append('Səbəblər ehtimaldır, yerində yoxlanılmalıdır.')
    return '\n'.join(lines)


_SCEN = [('konservativ', 'konservativ (ehtiyatlı) hesab'), ('baza', 'baza (əsas) hesab'),
         ('yüksək', 'yüksək hesab (qoruyucularla)')]


def _scenarios(c: _Ctx, info) -> dict:
    return (info.get('scenarios') if isinstance(info, dict) and not _err(info) else None) or c.s.get('savings') or {}


def _ans_savings(c: _Ctx) -> str:
    sc = _scenarios(c, c.q.savings_info(c.r))
    lines = [f"Əgər EnerjiGöz bütün məlumat dövründə ({_dmy(c.p0)} – {_dmy(c.p1)}) işləsəydi, hesablamaya görə bu "
             f"qədər enerjiyə qənaət olunardı:"]
    for k, name in _SCEN:
        if v := sc.get(k):
            lines.append(f"• {name}: {_n(v.get('kwh'))} kVt·saat ≈ {_n(v.get('azn'))} AZN, "
                         f"{_d1(v.get('t_co2'))} t CO₂ az")
    lines.append('Bu, keçmiş məlumat üzərində aparılmış təxmini hesablamadır, zəmanət deyil; əsas rəqəm «baza» '
                 'hesabıdır.' + c.year_note())
    return '\n'.join(lines)


def _ans_savings_range(c: _Ctx, s: str, e: str, label: str) -> str:
    info = c.q.savings_info(c.r)
    if x := _err(info):
        return x
    per = {p.get('id'): p for p in info.get('per_episode_baza') or [] if isinstance(p, dict)}
    eps = [x for x in _list(c.q.episodes(c.r, s, e, True)) if x.get('id') in per]
    sc = _scenarios(c, info).get('baza') or {}
    lines = [f'{label} dövrünə düşən israf halları üzrə EnerjiGöz işləsəydi (baza hesab):']
    tot = 0.0
    for x in eps:
        p = per[x['id']]
        av = p.get('avoided_kwh') or 0.0
        tot += av
        lines.append(f"• «{p.get('cause_title', x.get('cause_title'))}» ({_dmy(x.get('start'))}–{_dmy(x.get('end'))}): "
                     f"faktiki israf {_n(p.get('waste_kwh'))} kVt·saat, qarşısı alınardı {_n(av)} kVt·saat ≈ "
                     f"{_n(av * savings.TARIFF_AZN_PER_KWH)} AZN")
    if not eps:
        lines.append('• bu dövrdə qənaət hesablanan israf halı yoxdur.')
    elif len(eps) > 1:
        lines.append(f'Cəmi: {_n(tot)} kVt·saat ≈ {_n(tot * savings.TARIFF_AZN_PER_KWH)} AZN.')
    lines.append('Qeyd: epizod bir neçə aya yayıla bilər; rəqəm bütün epizod üçündür. Həftə sonu rejimi üzrə qənaət '
                 f"illik hesablanır (baza: {_n(sc.get('weekend_kwh'))} kVt·saat/il) və aylara bölünmür.")
    return '\n'.join(lines)


def _ans_weekend(c: _Ctx) -> str:
    w = c.s.get('weekend') or {}
    if w.get('gap_kw') is None:
        return 'Həftə sonu rejimi üçün kifayət qədər məlumat yoxdur.'
    kwh = w.get('excess_kwh_year') or 0.0
    azn = w.get('excess_azn_year', kwh * savings.TARIFF_AZN_PER_KWH)
    return (f"{c.scope() if not c.as_of else ''} Qeyri-iş günlərində (həftə sonu, bayram) bina gecə saatlarında iş "
            f"günü gecəsindən orta hesabla {_d1(w.get('gap_kw'))} kVt çox enerji işlədir. Bu, il ərzində ≈ {_n(kwh)} "
            f"kVt·saat ≈ {_n(azn)} AZN deməkdir. Fərq {w.get('months_positive', '—')} aydan {w.get('months', '—')}-də "
            f"müşahidə olunub, yəni təkrarlanan problemdir.{c.year_note()}\n"
            f"Ehtimal olunan səbəb: həftə sonu cədvəli işləmir (ventilyasiya, isitmə və ya soyutma söndürülmür). "
            f"Bu ehtimaldır, yerində yoxlanılmalıdır: bina idarəetmə sistemində həftə sonu və bayram cədvəlini "
            f"yoxlayın.").strip()


def _as_of_totals(c: _Ctx) -> dict:
    d, a = c.r.daily, c.r.alerts
    msk = d.date <= _ts(c.as_of)
    waste = float(d.excess.clip(lower=0)[msk & (d.z > 2)].sum())
    a = a[pd.to_datetime(a.alarm) <= _ts(c.as_of)]
    major = int((a.severity != MINOR).sum())
    return dict(actual=float(d.kwh[msk].sum()), normal=float(d.base[msk].sum()), waste=waste,
                waste_azn=waste * savings.TARIFF_AZN_PER_KWH, total=int(len(a)), major=major, minor=int(len(a)) - major,
                days=int(d.date[msk].nunique()))


def _ans_money(c: _Ctx) -> str:
    s = c.s
    if c.as_of:
        t = _as_of_totals(c)
        waste, azn = t['waste'], t['waste_azn']
    else:
        waste, azn = s.get('year_waste_kwh'), s.get('year_waste_azn')
    lines = [c.scope(),
             f"Qeyri-adi günlər üzrə israf {_n(waste)} kVt·saat ≈ {_n(azn)} AZN "
             f"(tarif {str(savings.TARIFF_AZN_PER_KWH).replace('.', ',')} AZN/kVt·saat)."]
    top = sorted(c.eps(_list(c.q.top_episodes(c.r, 20))), key=lambda x: -(x.get('excess_kwh') or 0))[:1]
    if top:
        a = top[0]
        lines.append(f"Ən böyük itki: «{a.get('cause_title')}» ({_dmy(a.get('start'))}–{_dmy(a.get('end'))}) — "
                     f"{_n(a.get('excess_kwh'))} kVt·saat ≈ {_n(a.get('excess_azn'))} AZN.")
    w = s.get('weekend') or {}
    if w.get('gap_kw') is not None:
        lines.append(f"Həftə sonu rejimi ayrıca ildə ≈ {_n(w.get('excess_azn_year', (w.get('excess_kwh_year') or 0) * savings.TARIFF_AZN_PER_KWH))} "
                     f"AZN itki verir.{c.year_note()}")
    sv = (s.get('savings') or {}).get('baza') or {}
    if sv:
        lines.append(f"EnerjiGöz işləsəydi, baza hesabla ≈ {_n(sv.get('azn'))} AZN qənaət olunardı.{c.year_note()}")
    return '\n'.join(lines)


def _ans_scale(c: _Ctx) -> str:
    r = c.r
    annual = float(r.df.kwh.sum())
    aud = getattr(r, 'audit', None)
    found = float(r.per_episode.waste_kwh.sum()) + max(float(r.weekend.get('excess_kwh_year') or 0.0), 0.0) \
        + (aud.total_kwh if aud is not None and not any(f.kind == 'weekend' for f in aud.findings) else 0.0)
    if aud is not None and any(f.kind == 'weekend' for f in aud.findings):
        found = float(r.per_episode.waste_kwh.sum()) + aud.total_kwh
    sv = (c.s.get('savings') or {}).get('baza') or {}
    base = float(sv.get('kwh') or 0.0)
    share = found / annual * 100 if annual else 0.0
    capture = base / found * 100 if found else 0.0
    return (f"Bir neçə bina üzrə hesab «Qənaət» səhifəsindədir: orada bina sayını və israf payını seçib nəticəni "
            f"görə bilərsiniz.\n"
            f"Bu binanın rəqəmləri ({_dmy(c.p0)} – {_dmy(c.p1)}): illik istehlak {_n(annual)} kVt·saat; aşkar israf "
            f"{_n(found)} kVt·saat (illik istehlakın {_d1(share)}%-i); EnerjiGöz baza hesabla {_n(base)} kVt·saat ≈ "
            f"{_n(sv.get('azn'))} AZN qənaət edərdi (aşkar israfın {_d1(capture)}%-i).\n"
            f"Fərziyyə: digər binalar da bu bina qədər enerji işlədir və israf payı oxşardır "
            f"(bina sayı × illik istehlak × israf payı × tutma əmsalı). Nəticə təxminidir.")


def _ans_alerts(c: _Ctx) -> str:
    s = c.s
    if c.as_of:
        t = _as_of_totals(c)
        tot, major, minor = t['total'], t['major'], t['minor']
    else:
        tot, major, minor = s.get('alerts_total'), s.get('alerts_major'), s.get('alerts_minor')
    lines = [c.scope(), f"Cəmi {tot} xəbərdarlıq olub: {major} əsas və {minor} kiçik («məlumat» səviyyəli) siqnal."]
    eps = c.eps(_list(c.q.episodes(c.r)))
    if eps:
        lines.append('Əsas xəbərdarlıqlar:')
        lines += [f"{_ep_line(e)} ({e.get('severity')})" for e in eps]
    return '\n'.join(lines)


def _ans_model(c: _Ctx) -> str:
    mi = c.q.model_info(c.r)
    if e := _err(mi):
        return e
    items = mi.values() if isinstance(mi, dict) else mi
    lines = ['«Normal» istehlak modeli temperatura, iş saatlarına və adam sayına görə qurulub. Dəqiqliyi '
             '(ASHRAE Guideline 14: CV(RMSE) ≤ 30%, NMBE ±10%):']
    for v in items:
        if isinstance(v, dict):
            lines.append(f"• {v.get('name')}: CV(RMSE) {_d1(v.get('cvrmse_pct'))}%, NMBE {_d1(v.get('nmbe_pct'))}% — "
                         + ('tələbə uyğundur' if v.get('ashrae_ok') else 'tələbdən zəifdir'))
    return '\n'.join(lines)


def _ans_summary(c: _Ctx) -> str:
    s = c.s
    if not s:
        return c.q.summary(c.r, c.building).get('error') or ERR_NO_ANSWER
    if c.as_of:
        t = _as_of_totals(c)
        lines = [f"{s.get('building', c.building)}: {c.scope()}",
                 f"İstehlak {_n(t['actual'])} kVt·saat, normal səviyyə {_n(t['normal'])} kVt·saat.",
                 f"Qeyri-adi günlər üzrə israf: {_n(t['waste'])} kVt·saat ≈ {_n(t['waste_azn'])} AZN.",
                 f"Xəbərdarlıqlar: {t['major']} əsas və {t['minor']} kiçik siqnal."]
    else:
        w, sv = s.get('weekend') or {}, (s.get('savings') or {}).get('baza') or {}
        lines = [f"{s.get('building', c.building)}: {c.scope()} Məlumat {s.get('days')} günü əhatə edir.",
                 f"Ümumi istehlak {_n(s.get('total_kwh'))} kVt·saat, normal səviyyə {_n(s.get('normal_kwh'))} kVt·saat.",
                 f"Qeyri-adi günlər üzrə israf: {_n(s.get('year_waste_kwh'))} kVt·saat ≈ {_n(s.get('year_waste_azn'))} AZN.",
                 f"Xəbərdarlıqlar: {s.get('alerts_major')} əsas və {s.get('alerts_minor')} kiçik siqnal."]
        if w.get('gap_kw') is not None:
            lines.append(f"Həftə sonu gecələri bina iş günü gecəsindən orta hesabla {_d1(w.get('gap_kw'))} kVt çox "
                         f"işlədir (ildə ≈ {_n(w.get('excess_kwh_year'))} kVt·saat).")
        if sv:
            lines.append(f"EnerjiGöz işləsəydi, baza hesabla ≈ {_n(sv.get('kwh'))} kVt·saat ≈ {_n(sv.get('azn'))} AZN "
                         f"qənaət olunardı.")
    top = sorted(c.eps(_list(c.q.top_episodes(c.r, 20))), key=lambda x: -(x.get('excess_kwh') or 0))[:1]
    if top:
        a = top[0]
        lines.append(f"Ən böyük itki: «{a.get('cause_title')}», {_dmy(a.get('start'))}–{_dmy(a.get('end'))}"
                     f"{' (davam edir)' if a.get('ongoing') else ''}, {_n(a.get('excess_kwh'))} kVt·saat.")
    return '\n'.join(lines)


def _has(t: str, *words) -> bool:
    return any(w in t for w in words)


def offline_answer(r, question: str, building: str = 'A binası', as_of=None) -> str | None:
    """Qaydalara əsaslanan cavab (internet və açar lazım deyil). Sual tanınmasa None. Heç vaxt istisna atmır.
    `as_of`: oynatma tarixi — yalnız həmin tarixə qədər məlum olanlar deyilir."""
    try:
        t = _english_may(_fold(question or ''))
        if not t:
            return None
        c = _Ctx(_query(), r, building, as_of)
        dates, bad = _find_dates(question, c.p0, c.p1)
        months = _find_months(question, c.p0, c.p1)
        quarter = _find_quarter(t)
        note, rng, label = '', None, None
        ref_txt = (f'Sistem {_dmy(c.as_of)} tarixinə qədər oynadıldığı üçün' if c.as_of
                   else f'Məlumatdakı son tarix {_dmy(c.p1)} olduğu üçün')
        if not dates and c.ref:
            if re.search(r'\bbu ?gun(?:ku|du)?\b', t):
                dates = [c.ref]
                note = f'{ref_txt} «bu gün» {_dmy(c.ref)} kimi götürüldü.'
            elif re.search(r'\bdunen(?:ki)?\b', t):
                dates = [(_date.fromisoformat(c.ref) - _td(days=1)).isoformat()]
                note = f'{ref_txt} «dünən» {_dmy(dates[0])} kimi götürüldü.'
        if not months and c.ref:
            if re.search(r'\bbu ay(?:da|in|)\b', t):
                months = [c.ref[:7]]
                note = f'{ref_txt} «bu ay» {_month_label(months[0])} kimi götürüldü.'
            elif re.search(r'\b(?:kecen|otan|evvelki) ay(?:da|in|)\b', t):
                d0 = _date.fromisoformat(c.ref[:7] + '-01') - _td(days=1)
                months = [d0.isoformat()[:7]]
                note = f'{ref_txt} «keçən ay» {_month_label(months[0])} kimi götürüldü.'
        if len(dates) >= 2:
            rng = (min(dates), max(dates))
        elif quarter and not dates:
            y = int(months[0][:4]) if months else int((c.ref or c.p1 or str(_date.today()))[:4])
            if mt := re.search(r'\b(20\d{2})\b', t):
                y = int(mt.group(1))
            rng = (f'{y}-{3 * quarter - 2:02d}-01', _month_bounds(f'{y}-{3 * quarter:02d}')[1])
            label = f'{y} — {quarter}-{"ci" if quarter in (1, 2) else "cü"} rüb'
            months = []
        elif len(months) >= 2 and not dates:
            rng = (_month_bounds(min(months))[0], _month_bounds(max(months))[1])
            label = f'{_month_label(min(months))} – {_month_label(max(months))}'
            months = []

        scale = re.search(r'\b\d+\s*(?:dovlet\s+)?bina', t) or _has(t, 'miqyas', 'butun binalar', 'dovlet binalari',
                                                                   'olke uzre', 'respublika uzre')
        savings_q = _has(t, 'qenaet', 'qazanc', 'islese', 'olsayd', 'ssenari', 'qarsisi alin')
        money = re.search(r'\bpul\b|manat|\bazn\b|itirmis|itirdi|itiririk|xerc|\bneceye\b', t)
        biggest = re.search(r'\ben (boyuk|cox|iri|ciddi|pis|bahali|agir)', t) or _has(t, 'top ')
        weekend = _has(t, 'hefte sonu', 'heftesonu', 'istirahet gun', 'senbe', 'bazar gun', 'qeyri-is', 'qeyri is',
                       'bayram')

        def out(x):
            return f'{note}\n{x}' if note and x else x

        if bad and not dates and not rng:
            return f'«{bad[0]}» — belə tarix yoxdur. Zəhmət olmasa, tarixi yoxlayın (məs. 16.01.2025).'
        if scale:
            return out(_ans_scale(c))
        if savings_q:
            if rng:
                return out(_ans_savings_range(c, rng[0], rng[1], label or f'{_dmy(rng[0])} – {_dmy(rng[1])}'))
            if months:
                m0, m1 = _month_bounds(months[0])
                return out(_ans_savings_range(c, m0, m1, _month_label(months[0])))
            return out(_ans_savings(c))
        if rng:
            if biggest:
                return out(_ans_top(c, rng[0], rng[1], label or f'{_dmy(rng[0])} – {_dmy(rng[1])} dövründə'))
            return out(_ans_range(c, rng[0], rng[1], label))
        if dates:
            return out(_ans_day(c, dates[0]))
        if months:
            if biggest:
                m0, m1 = _month_bounds(months[0])
                if f := c.future(m0):
                    return out(f)
                return out(_ans_top(c, m0, min(m1, c.as_of or m1), f'{_month_label(months[0])} ayında'))
            return out(_ans_month(c, months[0]))
        if biggest:
            return out(_ans_top(c))
        if weekend:
            return out(_ans_weekend(c))
        if money:
            return out(_ans_money(c))
        if _has(t, 'model', 'deqiq', 'etibarl', 'cvrmse', 'ashrae'):
            return out(_ans_model(c))
        if _has(t, 'xeberdarliq', 'siqnal', 'epizod', 'alert'):
            return out(_ans_alerts(c))
        if _has(t, 'umumi', 'veziyyet', 'xulase', 'icmal', 'hesabat', 'israf', 'itki', 'nece gedir', 'netice', 'bu il'):
            return out(_ans_summary(c))
    except Exception:                                  # noqa: BLE001 — oflayn cavab heç vaxt tətbiqi dayandırmamalıdır
        return None
    return None


# ---------------------------------------------------------------- the assistant
class Assistant:
    """Gemini ilə söhbət + query.py alətləri. `http(method, url, headers, body_dict, timeout) -> dict` testlər üçün."""

    def __init__(self, r, building: str = 'A binası', api_key: str | None = None, model: str | None = None,
                 http=None):
        self.r, self.building = r, building or 'A binası'
        self._api_key = (api_key or '').strip()
        model = (model or '').strip()
        self.model = model[len('models/'):] if model.startswith('models/') else (model or None)
        self._auto = self.model is None
        self._http = http or _urllib_http
        self._names: list[str] = []
        self._system: dict = {}

    def __repr__(self) -> str:
        return (f'Assistant(building={self.building!r}, model={self.model!r}, '
                f'api_key={"***" if self._api_key else "yoxdur"})')

    # -- public
    def ask(self, question: str, history: list[dict] | None = None, as_of=None) -> Reply:
        """Sualı cavablandırır. `as_of`: oynatma tarixi (bu tarixdən sonrakılar deyilmir); None — bütün məlumat."""
        q = (question or '').strip()
        if not q:
            return Reply('Zəhmət olmasa, sualınızı yazın.', ok=False, error='Sual boşdur.')
        as_of = self._as_of(as_of)
        if not self._api_key:
            return self._offline(q, ERR_NO_KEY, as_of=as_of)
        tools: list[str] = []
        results: list = []
        try:
            model = self._ensure_model()
            text = _redact(self._chat(model, q, history or [], tools, results, as_of), self._api_key)
        except Exception as e:                         # noqa: BLE001
            err = _to_error(e, self._api_key, self.model, self._names)
            if isinstance(e, urllib.error.HTTPError) and e.code == 404 and self._auto:
                self.model = None                      # növbəti sualda model yenidən seçilsin
            return self._offline(q, err.msg, tools, as_of)
        if unverified_numbers(text, results, q):
            ans = offline_answer(self.r, q, self.building, as_of)
            if ans:
                return Reply(ans, ok=True, offline=True, tools_used=tools, error=ERR_UNVERIFIED)
            return Reply(f'{text}\n\n{WARN_UNVERIFIED}', ok=True, offline=False, tools_used=tools, verified=False,
                         model=model)
        return Reply(text, ok=True, offline=False, tools_used=tools, model=model)

    # -- internals
    def _as_of(self, as_of) -> str | None:
        a = _iso(as_of)
        if not a:
            return None
        try:
            end = f'{pd.Timestamp(self.r.df.date.max()):%Y-%m-%d}'
        except Exception:                              # noqa: BLE001
            end = ''
        return a if not end or a < end else None

    def _offline(self, q: str, why: str, tools=None, as_of=None) -> Reply:
        ans = offline_answer(self.r, q, self.building, as_of)
        if ans:
            return Reply(ans, ok=True, offline=True, tools_used=list(tools or []), error=why)
        return Reply(f'{why}\n\n{ERR_NO_ANSWER}\n{OFFLINE_HELP}', ok=False, offline=True,
                     tools_used=list(tools or []), error=why)

    def _ensure_model(self) -> str:
        if self.model:
            return self.model
        names, err = _list_models(self._api_key, self._http)
        if err:
            raise err
        self._names = names
        self.model = pick_model(names) or FALLBACK_MODEL
        return self.model

    def _system_text(self, as_of=None) -> str:
        if as_of not in self._system:
            self._system[as_of] = system_instruction(self.r, self.building, as_of)
        return self._system[as_of]

    @staticmethod
    def history_contents(history: list[dict], question: str | None = None) -> list[dict]:
        """Son MAX_HISTORY növbə -> Gemini `contents` (assistant -> model; ardıcıl eyni rollar birləşdirilir)."""
        turns = [h for h in history or [] if isinstance(h, dict) and str(h.get('text') or '').strip()
                 and h.get('role') in ('user', 'assistant', 'model')]
        if question is not None and turns and turns[-1].get('role') == 'user' \
                and str(turns[-1].get('text')).strip() == question.strip():
            turns = turns[:-1]                         # cari sual tarixçəyə artıq əlavə olunubsa, təkrarlanmasın
        turns = turns[-MAX_HISTORY:]
        out: list[dict] = []
        for h in turns:
            role = 'user' if h['role'] == 'user' else 'model'
            if not out and role == 'model':
                continue                               # söhbət istifadəçi ilə başlamalıdır
            text = str(h['text']).strip()
            if out and out[-1]['role'] == role:
                out[-1]['parts'][0]['text'] += '\n\n' + text
            else:
                out.append({'role': role, 'parts': [{'text': text}]})
        return out

    def _chat(self, model: str, question: str, history: list[dict], tools_used: list[str], results: list,
              as_of: str | None = None) -> str:
        q = _query()
        contents = self.history_contents(history, question)
        if contents and contents[-1]['role'] == 'user':
            contents[-1]['parts'][0]['text'] += '\n\n' + question
        else:
            contents.append({'role': 'user', 'parts': [{'text': question}]})
        url = f"{API_BASE}/models/{urllib.parse.quote(model, safe='-._')}:generateContent"
        headers = {'x-goog-api-key': self._api_key}
        for rnd in range(MAX_TOOL_ROUNDS + 1):
            # 1-ci addım: alət məcburi (ANY); sonra model özü seçir (AUTO); limit dolanda yalnız mətn (NONE)
            mode = 'ANY' if rnd == 0 else ('NONE' if rnd == MAX_TOOL_ROUNDS else 'AUTO')
            body = {'systemInstruction': {'parts': [{'text': self._system_text(as_of)}]},
                    'contents': contents,
                    'tools': [{'functionDeclarations': q.TOOLS}],
                    'toolConfig': {'functionCallingConfig': {'mode': mode}},
                    'generationConfig': {'temperature': TEMPERATURE}}
            resp = self._http('POST', url, headers, body, TIMEOUT)
            content = self._candidate_content(resp)
            parts = content.get('parts') or []
            calls = [p['functionCall'] for p in parts if isinstance(p, dict) and isinstance(p.get('functionCall'), dict)]
            if not calls or rnd == MAX_TOOL_ROUNDS:
                text = '\n'.join(str(p['text']) for p in parts
                                 if isinstance(p, dict) and p.get('text') and not p.get('thought')).strip()
                if not text:
                    raise AssistantError(ERR_EMPTY)
                return text
            contents.append({**content, 'role': content.get('role') or 'model'})   # thoughtSignature olduğu kimi
            responses = []
            for c in calls:
                name = str(c.get('name', ''))
                if name and name not in tools_used:
                    tools_used.append(name)
                res = self._run_tool(q, name, c.get('args'), as_of)
                results.append(res)
                part = {'name': name, 'response': {'result': res}}
                if c.get('id'):
                    part['id'] = c['id']
                responses.append({'functionResponse': part})
            contents.append({'role': 'user', 'parts': responses})
        raise AssistantError(ERR_EMPTY)                # bura çatmır

    def _run_tool(self, q, name: str, args, as_of: str | None = None) -> dict:
        try:
            res = q.call(self.r, name, args if isinstance(args, dict) else {}, self.building)
            res = json.loads(json.dumps(res, ensure_ascii=False, default=str))
            return self._filter_as_of(name, res, as_of) if as_of else res
        except Exception:                              # noqa: BLE001
            return {'error': 'Aləti işə salmaq mümkün olmadı.'}

    def _filter_as_of(self, name: str, res, as_of: str):
        """Oynatma rejimi: gələcək günlər və hələ məlum olmayan epizodlar alət nəticəsindən çıxarılır."""
        if not isinstance(res, dict) or res.get('error'):
            return res
        later = {'error': f'Bu məlumat {_dmy(as_of)} tarixində hələ məlum deyildi (sistem həmin tarixə qədər '
                          f'oynadılır).'}
        if name == 'get_day' and str(res.get('date', '')) > as_of:
            return later
        if name == 'get_month' and str(res.get('month', '')) + '-01' > as_of:
            return later
        if name == 'get_episode' and res.get('id'):
            lst = _as_of_eps(self.r, [res], as_of)
            return lst[0] if lst else later
        amap = _alert_map(self.r)
        if isinstance(res.get('episodes'), list):
            res['episodes'] = _as_of_eps(self.r, res['episodes'], as_of, amap)
            if 'count' in res:
                res['count'] = len(res['episodes'])
        if isinstance(res.get('episode_ids'), list):
            res['episode_ids'] = [i for i in res['episode_ids'] if amap.get(i, {}).get('alarm', '') <= as_of]
        return res

    @staticmethod
    def _candidate_content(resp: dict) -> dict:
        if not isinstance(resp, dict):
            raise AssistantError(ERR_BAD_RESPONSE)
        cands = resp.get('candidates') or []
        if not cands:
            if (resp.get('promptFeedback') or {}).get('blockReason'):
                raise AssistantError(ERR_BLOCKED)
            raise AssistantError(ERR_EMPTY)
        c = cands[0] or {}
        content = c.get('content') or {}
        if not content.get('parts'):
            if c.get('finishReason') in ('SAFETY', 'PROHIBITED_CONTENT', 'BLOCKLIST', 'SPII', 'RECITATION',
                                         'IMAGE_SAFETY'):
                raise AssistantError(ERR_BLOCKED)
            raise AssistantError(ERR_EMPTY)
        return content
