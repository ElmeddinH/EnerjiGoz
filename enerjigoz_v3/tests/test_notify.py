"""Telegram göndəricisinin testləri. İnternetə çıxmır: Telegram API çağırışı əvəzlənir."""
import io
import os
import sys
import unittest
import urllib.error
from unittest import mock

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run  # noqa: E402
from enerjigoz import notify, pipeline  # noqa: E402

TOKEN = '123456:SECRET-token'


def http_error(code, desc=''):
    body = io.BytesIO(('{"ok":false,"description":"%s"}' % desc).encode())
    return urllib.error.HTTPError('https://api.telegram.org/bot' + TOKEN, code, 'err', {}, body)


class Split(unittest.TestCase):
    def test_short_text_one_part(self):
        self.assertEqual(notify.split('a\nb'), ['a\nb'])

    def test_long_text_split_on_lines_and_nothing_lost(self):
        text = '\n'.join(f'sətir {i} ' + 'x' * 90 for i in range(200))
        parts = notify.split(text)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= notify.MAX_LEN for p in parts))
        self.assertEqual('\n'.join(parts), text)

    def test_single_huge_line(self):
        parts = notify.split('y' * 9000)
        self.assertEqual([len(p) for p in parts], [4096, 4096, 808])


class Send(unittest.TestCase):
    def test_not_configured(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(notify, '_call') as c:
            ok, info = notify.send('salam')
        self.assertFalse(ok)
        self.assertIn('qurulmayıb', info)
        c.assert_not_called()

    def test_success_uses_env_and_sends_all_parts(self):
        env = {'TELEGRAM_BOT_TOKEN': TOKEN, 'TELEGRAM_CHAT_ID': '42'}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(notify, '_call', return_value={'ok': True}) as c:
            ok, info = notify.send('a' * 5000)
        self.assertTrue(ok, info)
        self.assertEqual(c.call_count, 2)
        tok, method, params = c.call_args_list[0].args
        self.assertEqual((tok, method, params['chat_id']), (TOKEN, 'sendMessage', '42'))
        self.assertEqual(''.join(x.args[2]['text'] for x in c.call_args_list), 'a' * 5000)

    def test_errors_in_plain_language_and_token_hidden(self):
        cases = [(http_error(401, 'Unauthorized'), 'tokeni yanlışdır'),
                 (http_error(400, 'Bad Request: chat not found'), 'chat_id yanlışdır'),
                 (http_error(403, 'Forbidden: bot was blocked by the user'), 'bloklayıb'),
                 (urllib.error.URLError('getaddrinfo failed'), 'internet'),
                 (TimeoutError(), 'internet'),
                 (http_error(500, 'bad ' + TOKEN), 'Telegram xətası 500')]
        for exc, want in cases:
            with self.subTest(want=want), mock.patch.object(notify, '_call', side_effect=exc):
                ok, info = notify.send('salam', TOKEN, '42')
            self.assertFalse(ok)
            self.assertIn(want, info)
            self.assertNotIn(TOKEN, info)

    def test_telegram_refuses(self):
        with mock.patch.object(notify, '_call', return_value={'ok': False, 'description': 'x ' + TOKEN}):
            ok, info = notify.send('salam', TOKEN, '42')
        self.assertFalse(ok)
        self.assertNotIn(TOKEN, info)

    def test_chat_ids_from_updates(self):
        upd = {'ok': True, 'result': [{'message': {'chat': {'id': 77, 'first_name': 'Operator'}}},
                                      {'message': {'chat': {'id': 77, 'first_name': 'Operator'}}}]}
        with mock.patch.object(notify, '_call', return_value=upd):
            self.assertEqual(notify.chat_ids(TOKEN), ([('77', 'Operator')], ''))
        with mock.patch.object(notify, '_call', return_value={'ok': True, 'result': []}):
            ids, err = notify.chat_ids(TOKEN)
        self.assertEqual(ids, [])
        self.assertIn('/start', err)


class RunMessages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = pipeline.run(os.path.join(ROOT, 'data', 'demo_B_binasi.csv'), 'B binası')

    def test_all_sends_every_significant_alert(self):
        n = int((self.r.alerts.severity != 'məlumat').sum())
        self.assertEqual(len(run.messages(self.r, 'B binası', 'all')), n)

    def test_new_sends_only_alerts_raised_on_last_day(self):
        self.assertEqual(run.messages(self.r, 'B binası', 'new'), [])
        last = pd.Timestamp(self.r.df.date.max())
        al = self.r.alerts.copy()
        i = al.index[al.severity != 'məlumat'][0]
        al.loc[i, 'alarm'] = last
        r2 = pipeline.Result(**{**self.r.__dict__, 'alerts': al})
        self.assertEqual(run.messages(r2, 'B binası', 'new'), [al.loc[i, 'message']])

    def test_send_stops_on_failure_and_does_not_crash(self):
        with mock.patch.object(notify, 'send', return_value=(False, 'internet yoxdur')) as s, \
                mock.patch('sys.stdout', new_callable=io.StringIO) as out:
            run.send_telegram(self.r, 'B binası', 'all')
        self.assertEqual(s.call_count, 1)
        self.assertIn('göndərilmədi', out.getvalue())


if __name__ == '__main__':
    unittest.main()
