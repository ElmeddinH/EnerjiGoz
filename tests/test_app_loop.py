"""Uçdan-uca (tətbiq + saxta Telegram): xəbərdarlıq → "düzəldildi" → tədbir tarixi → qənaət aktı Telegram-a.
Real Telegram və real outputs/ faylları istifadə olunmur.   python -m unittest tests.test_app_loop -v  (≈40 san)"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from enerjigoz import notify  # noqa: E402

try:
    from streamlit.testing.v1 import AppTest
except Exception:  # pragma: no cover
    AppTest = None


@unittest.skipIf(AppTest is None, 'streamlit.testing yoxdur')
class ClosedLoop(unittest.TestCase):
    def test_alert_fixed_then_act_sent_once(self):
        state = tempfile.mkdtemp()
        with open(os.path.join(state, 'telegram_state.json'), 'w', encoding='utf-8') as f:
            json.dump({'chats': {'42': {'name': 'Test'}}, 'offset': 0}, f)
        sent, queue = [], []

        def fake(token, method, payload=None, timeout=10.0):
            if method == 'getUpdates':
                u = list(queue); queue.clear(); return u
            if method == 'sendMessage':
                sent.append(payload); return {'message_id': len(sent)}
            return True

        env = {'ENERJIGOZ_TG_TOKEN': '1:test', 'ENERJIGOZ_STATE_DIR': state}
        with mock.patch.dict(os.environ, env), mock.patch.object(notify, '_call', fake):
            at = AppTest.from_file(os.path.join(ROOT, 'app.py'), default_timeout=600)
            at.run()
            self.assertFalse(at.exception)

            def go(d):
                at.sidebar.select_slider[0].set_value(d); at.run()
                self.assertFalse(at.exception)
            go(dt.date(2025, 4, 1))
            [c for c in at.sidebar.checkbox if 'avtomatik' in c.label][0].check(); at.run()
            go(dt.date(2025, 4, 10))                                   # 08.04 xəbərdarlığı avtomatik gedir
            self.assertTrue(any('isitmə və soyutma' in p['text'] for p in sent))
            queue.append({'update_id': 1, 'callback_query': {'id': 'q', 'from': {'first_name': 'Nüsrət'},
                          'data': 'fb|20250408-WH|found', 'message': {'chat': {'id': 42}, 'message_id': 1, 'text': 'x'}}})
            go(dt.date(2025, 5, 7))                                    # cavab oxunur, tədbir tarixi = 07.05
            acts = json.load(open(os.path.join(state, 'actions.json'), encoding='utf-8'))
            self.assertEqual(acts['20250408-WH']['day'], '2025-05-07')
            go(dt.date(2025, 5, 20))                                   # ≥5 gün sonra akt özü gəlir
            go(dt.date(2025, 5, 27))
            akt = [p['text'] for p in sent if 'QƏNAƏT AKTI' in p['text']]
            self.assertEqual(len(akt), 1)
            self.assertIn('Tədbir: 07.05.2025', akt[0])
            self.assertIn('təsdiqləndi', akt[0])
            self.assertFalse(any('ESKALASİYA' in p['text'] for p in sent))   # tədbir görülüb → eskalasiya yoxdur
            queue.append({'update_id': 2, 'message': {'chat': {'id': 42, 'type': 'private'}, 'from': {'first_name': 'Nüsrət'},
                                                      'text': '/status'}})
            go(dt.date(2025, 5, 28))
            st_ = [p['text'] for p in sent if p['text'].startswith('📊')]
            self.assertTrue(st_ and '28.05.2025' in st_[-1] and 'operator dəqiqliyi 100%' in st_[-1], st_)


if __name__ == '__main__':
    unittest.main()
