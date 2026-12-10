"""Telegram botunun testləri (internetə çıxmır)."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from enerjigoz import bot, notify, pipeline  # noqa: E402

ADMINS = ['111', '222']


def upd(uid, cid, text):
    return {'update_id': uid, 'message': {'chat': {'id': int(cid)}, 'text': text}}


class BotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = pipeline.run(os.path.join(ROOT, 'data', 'demo_B_binasi.csv'), 'B binası')
        sig = cls.full.alerts[cls.full.alerts.severity != 'məlumat']
        cls.n = len(sig)
        cls.partial = pipeline.Result(**{**cls.full.__dict__, 'alerts': cls.full.alerts.drop(sig.index[-1])})

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.data = os.path.join(self.dir, 'data.csv')
        open(self.data, 'w').close()
        self.state = os.path.join(self.dir, 'state.json')
        self.results = [self.partial]

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def make(self, **kw):
        return bot.Bot(self.data, 'B binası', 'T', ADMINS, self.state, run=lambda p, b: self.results[-1], **kw)

    def touch(self, t):
        os.utime(self.data, (t, t))

    def test_first_start_sends_no_history_then_only_new_alerts(self):
        b = self.make()
        self.touch(1000)
        self.assertEqual(b.check_data(), [])                 # keçmiş xəbərdarlıqlar spam edilmir
        self.assertEqual(b.check_data(), [])                 # fayl dəyişməyib
        self.results.append(self.full)                       # yeni data: bir yeni xəbərdarlıq
        self.touch(2000)
        new = b.check_data()
        self.assertEqual(len(new), 1)
        last = self.full.alerts[self.full.alerts.severity != 'məlumat'].iloc[-1]
        self.assertEqual(new[0], last.message)
        self.touch(3000)
        self.assertEqual(self.make().check_data(), [])        # yenidən başlasa da təkrar göndərmir

    def test_send_existing_option(self):
        b = self.make(send_existing=True)
        self.touch(1000)
        self.assertEqual(len(b.check_data()), self.n - 1)

    def test_unreadable_or_missing_file_reported_once(self):
        def bad(p, b):
            raise ValueError('temperatur sütunu yoxdur')
        b = bot.Bot(self.data, 'B binası', 'T', ADMINS, self.state, run=bad)
        self.touch(1000)
        self.assertIn('oxunmadı', b.check_data()[0])
        os.remove(self.data)
        self.assertIn('tapılmadı', b.check_data()[0])
        self.assertEqual(b.check_data(), [])

    def test_locked_file_is_retried_silently(self):
        calls = []

        def flaky(p, b):
            calls.append(1)
            if len(calls) == 1:
                raise PermissionError('locked')
            return self.full
        b = bot.Bot(self.data, 'B binası', 'T', ADMINS, self.state, run=flaky, send_existing=True)
        self.touch(1000)
        with mock.patch('builtins.print'):
            self.assertEqual(b.check_data(), [])
        self.assertEqual(len(b.check_data()), self.n)       # növbəti dövrdə oxundu
        self.assertEqual(len(calls), 2)

    def test_only_admins_get_answers(self):
        b = self.make()
        self.touch(1000)
        b.check_data()
        (cid, txt), = b.handle(upd(1, '999', '/start'))
        self.assertEqual(cid, '999')
        self.assertIn('yalnız administratorlar', txt)
        self.assertNotIn('kVt', txt)                          # heç bir bina məlumatı getmir
        (cid, txt), = b.handle(upd(2, '111', '/status'))
        self.assertEqual(cid, '111')
        self.assertIn('vəziyyət', txt)
        self.assertIn('Açıq israf epizodları', txt)
        self.assertIn('xəbərdarlıq', b.handle(upd(3, '222', '/alerts@EnerjiGozBot'))[0][1])
        self.assertIn('/status', b.handle(upd(4, '222', 'salam'))[0][1])
        self.assertEqual(b.handle({'update_id': 5}), [])

    def test_poll_once_answers_and_broadcasts_to_admins_only(self):
        b = self.make()
        self.touch(1000)
        b.check_data()
        self.results.append(self.full)
        self.touch(2000)
        api = mock.Mock(return_value={'ok': True, 'result': [upd(7, '111', '/status'), upd(8, '555', '/status')]})
        b.api = api
        with mock.patch.object(notify, 'send', return_value=(True, 'ok')) as s:
            b.poll_once(timeout=0)
        to = [c.args[2] for c in s.call_args_list]
        self.assertEqual(to[:2], ADMINS)                     # yeni xəbərdarlıq: hər administratora
        self.assertEqual(to[2:], ['111', '555'])             # cavablar
        self.assertIn('yalnız administratorlar', s.call_args_list[3].args[0])
        self.assertEqual(b.state['offset'], 9)
        self.assertEqual(bot.Bot(self.data, 'B', 'T', ADMINS, self.state).state['offset'], 9)

    def test_network_error_does_not_crash(self):
        b = self.make()
        b.api = mock.Mock(side_effect=OSError('no net'))
        with mock.patch.object(bot.time, 'sleep'), mock.patch('builtins.print'):
            b.poll_once(timeout=0)


class MultiAdminSend(unittest.TestCase):
    def test_sends_to_each_admin_and_reports_failures(self):
        def fake(token, method, params, timeout=None):
            if params['chat_id'] == '222':
                raise notify.urllib.error.URLError('x')
            return {'ok': True}
        with mock.patch.object(notify, '_call', side_effect=fake) as c:
            ok, info = notify.send('salam', 'T', '111, 222')
        self.assertFalse(ok)
        self.assertEqual(c.call_count, 2)
        self.assertIn('1/2', info)
        with mock.patch.object(notify, '_call', return_value={'ok': True}):
            self.assertEqual(notify.send('salam', 'T', '111,222,111'), (True, '2 administratora göndərildi'))


if __name__ == '__main__':
    unittest.main()
