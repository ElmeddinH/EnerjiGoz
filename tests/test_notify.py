"""Telegram modulu: şəbəkəsiz testlər (API çağırışı saxtalaşdırılır).   python -m unittest tests.test_notify -v"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from enerjigoz import notify  # noqa: E402


class Token(unittest.TestCase):
    def test_env_then_dotenv(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {notify.TOKEN_ENV: ''}):
                self.assertIsNone(notify.load_token(d))
                with open(os.path.join(d, '.env'), 'w') as f:
                    f.write('# şərh\nENERJIGOZ_TG_TOKEN="123:abc"\n')
                self.assertEqual(notify.load_token(d), '123:abc')
            with mock.patch.dict(os.environ, {notify.TOKEN_ENV: '999:env'}):
                self.assertEqual(notify.load_token(d), '999:env')

    def test_mask_hides_secret(self):
        self.assertNotIn('SECRETPART', notify.mask('123:SECRETPARTxyz9'))

    def test_no_token_in_source(self):
        import re
        for dp, _, fs in os.walk(ROOT):
            if any(x in dp for x in ('.git', '.venv', 'wheels', '__pycache__', 'bench_cache')):
                continue
            for fn in fs:
                if fn.endswith(('.py', '.md', '.txt', '.json', '.toml', '.ps1', '.sh')):
                    with open(os.path.join(dp, fn), encoding='utf-8', errors='ignore') as f:
                        self.assertIsNone(re.search(r'\b\d{8,10}:[A-Za-z0-9_-]{30,}\b', f.read()), f'token-a bənzər sətir: {fn}')


class Flow(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.calls = []

    def fake(self, updates):
        def _call(token, method, payload=None, timeout=10.0):
            self.calls.append((method, payload))
            if method == 'getUpdates':
                return updates
            if method == 'sendMessage':
                return {'message_id': 1}
            return True
        return _call

    def test_start_subscribes_and_callback_is_logged(self):
        ups = [{'update_id': 5, 'message': {'chat': {'id': 42, 'type': 'private'}, 'from': {'first_name': 'Nüsrət'}, 'text': '/start'}},
               {'update_id': 6, 'callback_query': {'id': 'q1', 'from': {'first_name': 'Nüsrət'}, 'data': 'fb|20250623-WH|found',
                                                   'message': {'chat': {'id': 42}, 'message_id': 9, 'text': 'x'}}}]
        with mock.patch.object(notify, '_call', self.fake(ups)):
            r = notify.sync('t', self.d)
        self.assertIn('42', r['chats'])
        self.assertEqual(r['new_chats'], ['Nüsrət'])
        fb = notify.read_feedback(self.d)
        self.assertEqual(fb[-1]['xəbərdarlıq'], '20250623-WH')
        self.assertIn('tapıldı', fb[-1]['nəticə'])
        self.assertEqual(notify.load_state(self.d)['offset'], 6)
        # növbəti sorğu yalnız yeni yeniləmələri istəyir; /stop abunəliyi bağlayır
        stop = [{'update_id': 7, 'message': {'chat': {'id': 42}, 'from': {}, 'text': '/stop'}}]
        with mock.patch.object(notify, '_call', self.fake(stop)):
            r = notify.sync('t', self.d)
        last_get = [c for c in self.calls if c[0] == 'getUpdates'][-1]
        self.assertEqual(last_get[1]['offset'], 7)
        self.assertNotIn('42', r['chats'])

    def test_help_and_status_commands(self):
        ups = [{'update_id': 1, 'message': {'chat': {'id': 7, 'type': 'private'}, 'from': {'first_name': 'A'}, 'text': '/help'}},
               {'update_id': 2, 'message': {'chat': {'id': 7, 'type': 'private'}, 'from': {'first_name': 'A'}, 'text': '/status'}}]
        with mock.patch.object(notify, '_call', self.fake(ups)):
            notify.sync('t', self.d, status_fn=lambda: 'STATUS-OK')
        texts = [p['text'] for m, p in self.calls if m == 'sendMessage']
        self.assertTrue(any('düzəldildi' in t for t in texts))
        self.assertIn('STATUS-OK', texts)
        # tətbiq yoxdursa və ya status xəta verirsə, sinxronizasiya dayanmır
        with mock.patch.object(notify, '_call', self.fake([dict(ups[1], update_id=3)])):
            notify.sync('t', self.d, status_fn=lambda: 1 / 0)
        self.assertTrue(any('hazırlanmadı' in p['text'] for m, p in self.calls if m == 'sendMessage'))

    def test_send_has_feedback_buttons_and_length_limit(self):
        with mock.patch.object(notify, '_call', self.fake([])):
            notify.send('t', 1, 'a' * 5000, ref='20250101-WO')
        method, payload = self.calls[-1]
        self.assertEqual(method, 'sendMessage')
        self.assertLessEqual(len(payload['text']), notify.MAX_LEN)
        btns = [b for row in payload['reply_markup']['inline_keyboard'] for b in row]
        self.assertEqual(len(btns), 3)
        self.assertTrue(all(len(b['callback_data'].encode()) <= 64 for b in btns))

    def test_broadcast_collects_errors(self):
        def boom(*a, **k):
            raise notify.TelegramError('Forbidden: bot was blocked by the user')
        with mock.patch.object(notify, '_call', boom):
            ok, errs = notify.broadcast('t', {'1': {'name': 'A'}}, 'salam')
        self.assertEqual(ok, 0)
        self.assertIn('blocked', errs[0])


if __name__ == '__main__':
    unittest.main()
