"""EnerjiGöz Telegram botu: administrator vəziyyəti soruşa bilir, yeni israf aşkarlananda bot özü yazır.

İşə salma (kompüter/server açıq qaldıqca işləyir):
    set TELEGRAM_BOT_TOKEN=...            (PowerShell: $env:TELEGRAM_BOT_TOKEN="...")
    set TELEGRAM_CHAT_ID=111,222          administratorlar (vergüllə)
    python -m enerjigoz.bot data/fayl.xlsx --building "A binası"

Necə işləyir:
  * Bot yalnız TELEGRAM_CHAT_ID siyahısındakı administratorlara cavab verir və xəbərdarlıq göndərir.
    Başqası /start yazsa, ona yalnız "icazə yoxdur" və öz ID-si deyilir (administrator onu siyahıya əlavə edə bilsin).
  * Komandalar: /status (indiki vəziyyət), /alerts (son xəbərdarlıqlar), /id, /help.
  * Data faylı yeniləndikdə (sayğac sistemi faylı üzərinə yazanda və ya operator yeni faylı eyni yerə qoyanda)
    bot analizi yenidən aparır və YENİ xəbərdarlıqları administratorlara özü göndərir.
  * Artıq göndərilmiş xəbərdarlıqlar yadda saxlanılır (bot_state.json), bot yenidən başlasa da təkrar göndərilmir.
"""
import argparse
import json
import os
import sys
import time

import pandas as pd

from . import notify, pipeline, savings, secrets_store

POLL = 25                      # Telegram long-poll, saniyə


def alert_key(a) -> str:
    return f'{a.seg}|{pd.Timestamp(a.start):%Y-%m-%d}'


def significant(r) -> pd.DataFrame:
    return r.alerts[r.alerts.severity != 'məlumat']


def status_text(r, building: str, src: str = '') -> str:
    last = pd.Timestamp(r.df.date.max()).normalize()
    d = r.daily[r.daily.date == last]
    fact, base = d.kwh.sum(), d.base.sum()
    exc = fact - base
    yr = r.daily[r.daily.date.dt.year == last.year]
    waste = yr.excess.clip(lower=0)[yr.z > 2].sum()
    al = significant(r)
    open_ = al[al.end >= last]
    lines = [f'📊 {building} — vəziyyət {last:%d.%m.%Y} (datanın son günü)',
             f'Bu gün: faktiki {pipeline.fmt(fact)} kVt·saat, normal {pipeline.fmt(base)} → '
             f'{"artıq" if exc >= 0 else "normadan aşağı"} {pipeline.fmt(abs(exc))} kVt·saat ({exc / max(base, 1) * 100:+.0f}%)',
             f'Açıq israf epizodları: {len(open_)}']
    for a in open_.itertuples():
        lines.append(f'  🔴 {a.start:%d.%m}-dən: {a.title} ({pipeline.fmt(a.excess_kwh)} kVt·saat)')
    lines += [f'{last.year} ilin əvvəlindən israf: {pipeline.fmt(waste)} kVt·saat ≈ '
              f'{pipeline.fmt(waste * savings.TARIFF_AZN_PER_KWH)} AZN',
              f'Xəbərdarlıq sayı: {len(al[al.alarm.dt.year == last.year])}']
    b = r.baseload
    if b['detected']:
        lines.append(f"Gecə baza yükü: {b['start']:%d.%m.%Y}-dən +{b['increase_kw']:.1f} kVt artıb ⚠️ (mühəndis yoxlaması)")
    else:
        lines.append(f"Gecə baza yükü: sabit (≈{b['night_kw']:.0f} kVt)")
    if src:
        lines.append(f'Data: {src}')
    return '\n'.join(lines)


def alerts_list(r, n: int = 5) -> str:
    al = significant(r).sort_values('alarm', ascending=False).head(n)
    if al.empty:
        return 'Xəbərdarlıq yoxdur.'
    rows = [f'{a.alarm:%d.%m} · {a.severity.upper()} · {a.title} · {pipeline.fmt(a.excess_kwh)} kVt·saat'
            for a in al.itertuples()]
    return f'🔔 Son {len(rows)} xəbərdarlıq:\n' + '\n'.join(rows)


HELP = ('EnerjiGöz botu. Komandalar:\n'
        '/status — indiki vəziyyət (bu gün, açıq israflar, ilin əvvəlindən israf)\n'
        '/alerts — son xəbərdarlıqlar\n'
        '/id — sizin chat ID\n'
        'Yeni israf aşkarlananda bot özü yazacaq.')


class Bot:
    def __init__(self, data: str, building: str, token: str, admins: list[str], state_path: str,
                 api=notify._call, run=pipeline.run, send_existing: bool = False):
        self.data, self.building, self.token = data, building, token
        self.admins = [str(x) for x in admins]
        self.state_path, self.api, self.run = state_path, api, run
        self.state = {'offset': 0, 'sent': []}
        if os.path.exists(state_path):
            with open(state_path, encoding='utf-8') as f:
                self.state.update(json.load(f))
        self.first = not os.path.exists(state_path) and not send_existing
        self.r, self.mtime, self.error = None, None, ''

    # ---------- data ----------
    def _save(self):
        tmp = self.state_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self.state, f, ensure_ascii=False)
        os.replace(tmp, self.state_path)

    def _fail(self, msg: str) -> list[str]:
        """Eyni xətanı administratorlara yalnız bir dəfə göndər."""
        if msg == self.error:
            return []
        self.error = msg
        return [msg]

    def check_data(self) -> list[str]:
        """Fayl dəyişibsə yenidən analiz edir; administratorlara göndəriləcək YENİ mesajları qaytarır."""
        try:
            m = os.path.getmtime(self.data)
        except OSError:
            return self._fail(f'⚠️ {self.building}: data faylı tapılmadı ({os.path.basename(self.data)})')
        if m == self.mtime:
            return []
        try:
            r = self.run(self.data, self.building)
        except ValueError as e:                    # faylın məzmunu yararsızdır: fayl yenidən dəyişənə qədər gözlə
            self.mtime = m
            return self._fail(f'⚠️ {self.building}: yeni data faylı oxunmadı — {e}')
        except Exception as e:                     # fayl yazılır/kilidlidir və s.: növbəti dövrdə yenidən cəhd et
            print(f'Data oxunmadı ({type(e).__name__}), yenidən cəhd ediləcək', flush=True)
            return []
        self.mtime, self.r, self.error = m, r, ''
        new = []
        sent = set(self.state['sent'])
        for a in significant(self.r).sort_values('alarm').itertuples():
            k = alert_key(a)
            if k not in sent:
                sent.add(k)
                new.append(a.message)
        b = self.r.baseload
        if b['detected']:
            k = f"baseload|{b['start']:%Y-%m-%d}"
            if k not in sent:
                sent.add(k)
                new.append(pipeline.baseload_text(b, self.building))
        self.state['sent'] = sorted(sent)
        self._save()
        if self.first:                     # ilk işə salınma: keçmiş xəbərdarlıqları göndərmə, yalnız yadda saxla
            self.first = False
            return []
        return new

    # ---------- commands ----------
    def handle(self, update: dict) -> list[tuple[str, str]]:
        msg = update.get('message') or update.get('edited_message') or {}
        cid = str((msg.get('chat') or {}).get('id', ''))
        text = (msg.get('text') or '').strip()
        if not cid or not text:
            return []
        cmd = text.split()[0].split('@')[0].lower()
        if cid not in self.admins:
            return [(cid, f'⛔ Bu bot yalnız administratorlar üçündür. Sizin ID: {cid}\n'
                          'Administrator bu ID-ni siyahıya (TELEGRAM_CHAT_ID) əlavə edə bilər.')]
        if cmd == '/id':
            return [(cid, f'Sizin chat ID: {cid}')]
        if cmd in ('/status', '/veziyyet', '/vəziyyət'):
            if self.r is None:
                return [(cid, self.error or 'Data hələ oxunmayıb.')]
            src = f'{os.path.basename(self.data)}, fayl yenilənib {time.strftime("%d.%m.%Y %H:%M", time.localtime(self.mtime))}'
            out = status_text(self.r, self.building, src)
            return [(cid, out + (f'\n{self.error}' if self.error else ''))]
        if cmd in ('/alerts', '/xeberdarliqlar'):
            return [(cid, alerts_list(self.r) if self.r is not None else (self.error or 'Data hələ oxunmayıb.'))]
        return [(cid, HELP)]

    # ---------- network ----------
    def say(self, cid: str, text: str) -> bool:
        ok, info = notify.send(text, self.token, cid)
        if not ok:
            print(f'Telegram ({cid}): {info}', flush=True)
        return ok

    def broadcast(self, text: str):
        for cid in self.admins:
            self.say(cid, text)
            time.sleep(0.05)

    def poll_once(self, timeout: int = POLL):
        for t in self.check_data():
            self.broadcast(t)
        try:
            r = self.api(self.token, 'getUpdates', {'offset': self.state['offset'], 'timeout': timeout,
                                                    'allowed_updates': '["message"]'}, timeout=timeout + 10)
        except Exception as e:
            print(f'Telegram: {notify._error(e, self.token)}; 5 san sonra yenidən', flush=True)
            time.sleep(5)
            return
        for u in r.get('result', []):
            self.state['offset'] = u['update_id'] + 1
            for cid, text in self.handle(u):
                self.say(cid, text)
        if r.get('result'):
            self._save()


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='EnerjiGöz Telegram botu')
    ap.add_argument('data')
    ap.add_argument('--building', default='A binası')
    ap.add_argument('--state', default=os.path.join('outputs', 'bot_state.json'))
    ap.add_argument('--send-existing', action='store_true', help='ilk işə salınmada mövcud xəbərdarlıqları da göndər')
    a = ap.parse_args()
    token, chat = notify.config()
    token = token or secrets_store.get('telegram_token')          # koddakı açarlar (enerjigoz/keys.py), ehtiyat
    chat = chat or secrets_store.get('telegram_chat')
    admins = notify.admin_ids(chat)
    if not token or not admins:
        sys.exit('TELEGRAM_BOT_TOKEN və TELEGRAM_CHAT_ID (administrator ID-ləri, vergüllə) lazımdır. Bax: enerjigoz/notify.py')
    os.makedirs(os.path.dirname(a.state) or '.', exist_ok=True)
    bot = Bot(a.data, a.building, token, admins, a.state, send_existing=a.send_existing)
    print(f'EnerjiGöz botu işləyir: {a.building}, {len(admins)} administrator, data: {a.data}. Dayandırmaq: Ctrl+C', flush=True)
    try:
        while True:
            bot.poll_once()
    except KeyboardInterrupt:
        print('Bot dayandırıldı.')


if __name__ == '__main__':
    main()
