"""Süni intellekt köməkçisinin testləri. İnternetə çıxmır: Gemini HTTP çağırışı və query.py əvəzlənir.
Sonda real məlumatla (query.py varsa) oflayn cavabların rəqəmləri yoxlanılır."""
import io
import json
import os
import sys
import types
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from enerjigoz import assistant as A  # noqa: E402

KEY = 'AIzaSy-TEST-SECRET-key-123'
DATA = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')
QUERY_PY = os.path.join(ROOT, 'enerjigoz', 'query.py')

TOP = {'id': '2025-06-23-WH', 'start': '2025-06-23', 'end': '2025-07-16', 'alarm': '2025-06-23', 'days': 17,
       'part': 'iş saatları', 'severity': 'kritik', 'excess_kwh': 22518.8, 'excess_azn': 2814.9, 'temp': 30.1,
       'cause_code': 'CHILLER_DEGRADE', 'cause_title': 'Çiller/VRF səmərəliliyi tədricən pisləşir',
       'cause': 'Kompressor eyni soyuğu daha çox enerji ilə verir', 'action': 'Kondensatoru təmizləyin',
       'owner': 'Xidmət podratçısı', 'guard': '-', 'evidence': '', 'needs_inspection': False}
HEAT = dict(TOP, id='2025-01-16-WH', start='2025-01-16', end='2025-01-31', days=10, excess_kwh=5536.9,
            cause_code='HEATER', cause_title='Fərdi elektrik qızdırıcıları', cause='İşçilər üşüyür',
            action='Radiatorları yoxlayın')


def fake_query():
    """query.py müqaviləsinə uyğun saxta modul; çağırışları `calls`-a yazır."""
    q = types.ModuleType('enerjigoz.query')
    q.calls = []

    def rec(name, *a):
        q.calls.append((name,) + a)

    def summary(r, building='A binası'):
        rec('summary')
        return {'building': building, 'period_start': '2025-01-01', 'period_end': '2025-12-31', 'days': 365,
                'total_kwh': 1199913.0, 'normal_kwh': 1123853.0, 'year_waste_kwh': 78652.0,
                'year_waste_azn': 9831.5, 'alerts_total': 14, 'alerts_major': 7, 'alerts_minor': 7,
                'weekend': {'gap_kw': 6.4, 'simple_gap_kw': 6.0, 'excess_kwh_year': 19240.7, 'months_positive': 12,
                            'months': 12},
                'savings': {'konservativ': {'kwh': 43446.3, 'azn': 5430.8, 't_co2': 27.4},
                            'baza': {'kwh': 76584.0, 'azn': 9573.0, 't_co2': 48.2},
                            'yüksək': {'kwh': 83127.2, 'azn': 10390.9, 't_co2': 52.4}},
                'tariff_azn_per_kwh': 0.125, 'co2_kg_per_kwh': 0.63}

    def episodes(r, start=None, end=None, include_minor=False):
        rec('episodes', start, end)
        return [HEAT, TOP]

    def episode(r, episode_id):
        rec('episode', episode_id)
        return {'2025-01-16-WH': HEAT, '2025-06-23-WH': TOP}.get(episode_id, {'error': 'epizod tapılmadı'})

    def day(r, date):
        rec('day', date)
        if not '2025-01-01' <= date <= '2025-12-31':
            return {'error': 'Məlumat 01.01.2025 – 31.12.2025 dövrünü əhatə edir.'}
        return {'date': date, 'weekday': 'Cümə axşamı', 'working_day': True, 'temp_mean': 2.0, 'actual_kwh': 4860.0,
                'normal_kwh': 4438.0, 'excess_kwh': 422.0, 'excess_pct': 9.5,
                'episode_ids': ['2025-01-16-WH'] if date == '2025-01-16' else [],
                'top_hours': [{'hour': 11, 'excess_kwh': 115.8}]}

    def month(r, m):
        rec('month', m)
        return {'month': m, 'month_name': 'İyul 2025', 'actual_kwh': 152773.0, 'normal_kwh': 135303.0,
                'waste_kwh': 17524.0, 'waste_azn': 2190.5, 'temp_mean': 27.8,
                'episodes': [{'id': TOP['id'], 'cause_title': TOP['cause_title'], 'start': TOP['start'],
                              'end': TOP['end'], 'excess_kwh': TOP['excess_kwh']}], 'weekend_gap_kw': 5.6}

    def top_episodes(r, n=3):
        rec('top_episodes', n)
        return [TOP, HEAT][:n]

    def savings_info(r):
        rec('savings_info')
        return {'scenarios': summary(r)['savings'], 'assumptions': 'fərziyyələr'}

    def model_info(r):
        rec('model_info')
        return {'WH': {'name': 'İş saatları', 'cvrmse_pct': 7.4, 'nmbe_pct': 0.0, 'ashrae_ok': True}}

    def call(r, name, args, building):
        rec('call', name, args, building)
        if name == 'get_top_episodes':
            return {'count': 1, 'episodes': top_episodes(r, args.get('n', 3))}
        if name == 'get_summary':
            return summary(r, building)
        return {'error': 'alət yoxdur'}

    q.summary, q.episodes, q.episode, q.day, q.month = summary, episodes, episode, day, month
    q.top_episodes, q.savings_info, q.model_info, q.call = top_episodes, savings_info, model_info, call
    q.causes = lambda: []
    q.TOOLS = [{'name': 'get_summary', 'description': 'overview'},
               {'name': 'get_top_episodes', 'description': 'largest',
                'parameters': {'type': 'object', 'properties': {'n': {'type': 'integer'}}}}]
    return q


def sp(s):
    """pipeline.fmt minlikləri bölünməz boşluqla (U+00A0) ayırır; müqayisə üçün adi boşluğa çeviririk."""
    return (s or '').replace(' ', ' ')


def text_resp(text):
    return {'candidates': [{'content': {'role': 'model', 'parts': [{'text': text}]}, 'finishReason': 'STOP'}]}


def call_resp(name, args, sig='c2lnLTEyMw=='):
    return {'candidates': [{'content': {'role': 'model', 'parts': [
        {'functionCall': {'name': name, 'args': args}, 'thoughtSignature': sig}]}, 'finishReason': 'STOP'}]}


def http_error(code, message='', status=''):
    body = io.BytesIO(json.dumps({'error': {'code': code, 'message': message, 'status': status}}).encode())
    return urllib.error.HTTPError(A.API_BASE + '/models/x:generateContent', code, 'err', {}, body)


class FakeHttp:
    """Növbə ilə cavab qaytarır (dict) və ya xəta atır; bütün sorğuları yadda saxlayır."""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def __call__(self, method, url, headers, body, timeout):
        self.requests.append(dict(method=method, url=url, headers=dict(headers),
                                  body=json.loads(json.dumps(body)) if body is not None else None, timeout=timeout))
        r = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(r, BaseException):
            raise r
        return r(body) if callable(r) else r


class WithFakeQuery(unittest.TestCase):
    def setUp(self):
        self.q = fake_query()
        p = mock.patch.dict(sys.modules, {'enerjigoz.query': self.q})
        p.start()
        self.addCleanup(p.stop)

    def make(self, http, model='gemini-test-flash-lite', key=KEY):
        return A.Assistant(object(), 'A binası', key, model=model, http=http)


class FunctionCalling(WithFakeQuery):
    def test_tool_call_then_text(self):
        http = FakeHttp(call_resp('get_top_episodes', {'n': 1}), text_resp('Ən böyük itki 22 519 kVt·saat.'))
        rep = self.make(http).ask('Ən böyük itki?', [])
        self.assertTrue(rep.ok)
        self.assertFalse(rep.offline)
        self.assertIsNone(rep.error)
        self.assertEqual(rep.text, 'Ən böyük itki 22 519 kVt·saat.')
        self.assertEqual(rep.tools_used, ['get_top_episodes'])
        self.assertIn(('call', 'get_top_episodes', {'n': 1}, 'A binası'), self.q.calls)
        self.assertEqual(len(http.requests), 2)
        first, second = http.requests
        # sorğu forması
        self.assertEqual(first['method'], 'POST')
        self.assertTrue(first['url'].endswith('/models/gemini-test-flash-lite:generateContent'))
        self.assertNotIn(KEY, first['url'])
        self.assertEqual(first['headers']['x-goog-api-key'], KEY)
        self.assertEqual(first['timeout'], 30)
        self.assertEqual(first['body']['generationConfig'], {'temperature': 0.2})
        self.assertEqual(first['body']['tools'], [{'functionDeclarations': self.q.TOOLS}])
        sysi = first['body']['systemInstruction']['parts'][0]['text']
        for s in ('A binası', '01.01.2025', '31.12.2025', 'Azerbaijani', 'məlumat', 'yerində yoxlanılmalıdır',
                  'kVt·saat', 'AZN', 'Never invent'):
            self.assertIn(s, sysi)
        self.assertEqual(first['body']['contents'], [{'role': 'user', 'parts': [{'text': 'Ən böyük itki?'}]}])
        # ikinci sorğu: modelin functionCall növbəsi olduğu kimi (thoughtSignature ilə) + functionResponse
        c = second['body']['contents']
        self.assertEqual(len(c), 3)
        self.assertEqual(c[1]['role'], 'model')
        self.assertEqual(c[1]['parts'][0]['thoughtSignature'], 'c2lnLTEyMw==')
        self.assertEqual(c[1]['parts'][0]['functionCall'], {'name': 'get_top_episodes', 'args': {'n': 1}})
        fr = c[2]['parts'][0]['functionResponse']
        self.assertEqual(c[2]['role'], 'user')
        self.assertEqual(fr['name'], 'get_top_episodes')
        self.assertEqual(fr['response']['result']['episodes'][0]['excess_kwh'], 22518.8)
        self.assertEqual(first['body']['toolConfig'], {'functionCallingConfig': {'mode': 'ANY'}})
        self.assertEqual(second['body']['toolConfig'], {'functionCallingConfig': {'mode': 'AUTO'}})
        self.assertEqual(rep.model, 'gemini-test-flash-lite')
        self.assertTrue(rep.verified)

    def test_parallel_calls_and_call_id(self):
        resp = {'candidates': [{'content': {'role': 'model', 'parts': [
            {'functionCall': {'name': 'get_summary', 'args': {}, 'id': 'a1'}},
            {'functionCall': {'name': 'get_top_episodes', 'args': {'n': 2}, 'id': 'a2'}}]}}]}
        http = FakeHttp(resp, text_resp('ok'))
        rep = self.make(http).ask('x', [])
        self.assertEqual(rep.tools_used, ['get_summary', 'get_top_episodes'])
        parts = http.requests[1]['body']['contents'][-1]['parts']
        self.assertEqual([p['functionResponse']['id'] for p in parts], ['a1', 'a2'])

    def test_max_three_tool_rounds_then_text_only(self):
        def endless(body):
            if body.get('toolConfig', {}).get('functionCallingConfig', {}).get('mode') == 'NONE':
                return text_resp('Yekun cavab.')
            return call_resp('get_summary', {})
        http = FakeHttp(endless)
        rep = self.make(http).ask('sual', [])
        self.assertTrue(rep.ok)
        self.assertEqual(rep.text, 'Yekun cavab.')
        self.assertEqual(len(http.requests), 4)                # 3 alət dövrü + 1 yekun
        self.assertEqual(sum(1 for c in self.q.calls if c[0] == 'call'), 3)
        self.assertEqual([r['body']['toolConfig']['functionCallingConfig']['mode'] for r in http.requests],
                         ['ANY', 'AUTO', 'AUTO', 'NONE'])
        self.assertEqual(rep.tools_used, ['get_summary'])

    def test_thought_parts_not_shown(self):
        resp = {'candidates': [{'content': {'role': 'model', 'parts': [
            {'text': 'daxili düşüncə', 'thought': True}, {'text': 'Cavab.'}]}}]}
        rep = self.make(FakeHttp(resp)).ask('x', [])
        self.assertEqual(rep.text, 'Cavab.')

    def test_tool_exception_becomes_error_result(self):
        self.q.call = mock.Mock(side_effect=RuntimeError('boom'))
        http = FakeHttp(call_resp('get_summary', {}), text_resp('ok'))
        rep = self.make(http).ask('x', [])
        self.assertTrue(rep.ok)
        fr = http.requests[1]['body']['contents'][-1]['parts'][0]['functionResponse']
        self.assertIn('error', fr['response']['result'])


class Errors(WithFakeQuery):
    def ask(self, exc, question='Qarışıq sual?'):
        return self.make(FakeHttp(exc)).ask(question, [])

    def test_quota_429_falls_back_offline(self):
        rep = self.ask(http_error(429, 'Resource has been exhausted', 'RESOURCE_EXHAUSTED'), 'Ümumi vəziyyət necədir?')
        self.assertIn('pulsuz limit', rep.error)
        self.assertIn('bir dəqiqə sonra', rep.error.lower())
        self.assertTrue(rep.offline)
        self.assertTrue(rep.ok)
        self.assertIn('76 584', sp(rep.text))

    def test_quota_429_unknown_question_offline_help(self):
        rep = self.ask(http_error(429))
        self.assertFalse(rep.ok)
        self.assertTrue(rep.offline)
        self.assertIn('pulsuz limit', rep.text)
        self.assertIn('16.01.2025', rep.text)                  # oflayn nə soruşmaq olar

    def test_wrong_key(self):
        for exc in (http_error(400, 'API key not valid. Please pass a valid API key.', 'INVALID_ARGUMENT'),
                    http_error(401), http_error(403, 'Permission denied', 'PERMISSION_DENIED')):
            rep = self.ask(exc)
            self.assertFalse(rep.ok)
            self.assertTrue(rep.offline)                       # cavab tapılmasa da oflayn kömək göstərilir
            self.assertIn('açarı yanlışdır', rep.error)
            self.assertIn(rep.error, rep.text)
            self.assertIn('16.01.2025', rep.text)

    def test_model_not_found_404(self):
        rep = self.ask(http_error(404, 'models/gemini-test-flash-lite is not found', 'NOT_FOUND'))
        self.assertFalse(rep.ok)
        self.assertIn('gemini-test-flash-lite', rep.error)
        self.assertIn('«Model»', rep.error)
        self.assertNotIn('GEMINI', rep.error)
        self.assertIn('tapılmadı', rep.error)

    def test_404_on_auto_model_resets_choice(self):
        models = {'models': [{'name': 'models/gemini-9-flash-lite', 'supportedGenerationMethods': ['generateContent']},
                             {'name': 'models/gemini-8-flash', 'supportedGenerationMethods': ['generateContent']}]}
        http = FakeHttp(models, http_error(404))
        a = self.make(http, model=None)
        rep = a.ask('x', [])
        self.assertIn('gemini-9-flash-lite', rep.error)
        self.assertIn('gemini-8-flash', rep.error)              # başqa model təklif olunur
        self.assertIsNone(a.model)

    def test_server_error_falls_back(self):
        rep = self.ask(http_error(503, 'The model is overloaded.', 'UNAVAILABLE'), 'Həftə sonu nə qədər israf olur?')
        self.assertIn('müvəqqəti', rep.error)
        self.assertTrue(rep.offline and rep.ok)
        self.assertIn('6,4 kVt', sp(rep.text))

    def test_no_internet_falls_back(self):
        rep = self.ask(urllib.error.URLError('getaddrinfo failed'), 'Ən böyük itki nə olub?')
        self.assertIn('İnternet', rep.error)
        self.assertTrue(rep.offline and rep.ok)
        self.assertIn('22 519', sp(rep.text))

    def test_timeout_falls_back(self):
        for exc in (TimeoutError('timed out'), urllib.error.URLError(TimeoutError('timed out'))):
            rep = self.ask(exc, 'EnerjiGöz işləsəydi nə qədər qənaət olardı?')
            self.assertIn('30 saniyə', rep.error)
            self.assertTrue(rep.offline and rep.ok)

    def test_bad_json_and_unexpected(self):
        rep = self.ask(ValueError('Expecting value'))
        self.assertFalse(rep.ok)
        self.assertIn('anlaşılmaz', rep.error)
        rep = self.ask(KeyError('x'))
        self.assertFalse(rep.ok)
        self.assertIn('Gözlənilməz', rep.error)

    def test_blocked_prompt_and_safety_finish(self):
        for resp in ({'promptFeedback': {'blockReason': 'SAFETY'}},
                     {'candidates': [{'finishReason': 'SAFETY'}]},
                     {'candidates': [{'content': {}, 'finishReason': 'PROHIBITED_CONTENT'}]}):
            rep = self.make(FakeHttp(resp)).ask('x', [])
            self.assertFalse(rep.ok)
            self.assertTrue(rep.offline)
            self.assertIn('təhlükəsizlik', rep.error)

    def test_empty_candidates(self):
        for resp in ({}, {'candidates': []}, {'candidates': [{'content': {'parts': [{'text': '  '}]}}]}):
            rep = self.make(FakeHttp(resp)).ask('x', [])
            self.assertFalse(rep.ok)
            self.assertIn('boş cavab', rep.error)

    def test_key_never_leaks(self):
        cases = [http_error(400, f'Bad key {KEY} given'), http_error(418, f'teapot {KEY}'),
                 urllib.error.URLError(f'proxy {KEY}'), RuntimeError(f'secret {KEY}'), ValueError(KEY),
                 http_error(429, KEY), http_error(404, KEY)]
        for exc in cases:
            a = self.make(FakeHttp(exc))
            rep = a.ask('Ümumi vəziyyət?', [])
            for s in (rep.text, rep.error or '', repr(rep), repr(a), str(a)):
                self.assertNotIn(KEY, s, msg=repr(exc))
        a = self.make(FakeHttp(text_resp(f'açar {KEY}')))
        self.assertNotIn(KEY, a.ask('x', []).text)
        self.assertIn('***', repr(a))

    def test_list_models_errors_redacted(self):
        names, err = A.list_models(KEY, FakeHttp(http_error(403, f'key {KEY} denied')))
        self.assertEqual(names, [])
        self.assertIn('açarı yanlışdır', err)
        self.assertNotIn(KEY, err)
        names, err = A.list_models(KEY, FakeHttp(urllib.error.URLError('down')))
        self.assertIn('İnternet', err)

    def test_list_models_network_error_on_ask_falls_back(self):
        a = self.make(FakeHttp(urllib.error.URLError('down')), model=None)
        rep = a.ask('Neçə xəbərdarlıq olub?', [])
        self.assertTrue(rep.offline and rep.ok)
        self.assertIn('14 xəbərdarlıq', sp(rep.text))

    def test_no_key_offline_without_http(self):
        http = FakeHttp(AssertionError('HTTP çağırılmamalı idi'))
        rep = A.Assistant(object(), 'A binası', '', http=http).ask('Ümumi vəziyyət necədir?', [])
        self.assertEqual(http.requests, [])
        self.assertTrue(rep.ok and rep.offline)
        self.assertIn('API açarı', rep.error)
        self.assertNotIn('GEMINI', rep.error)
        self.assertIsNone(rep.model)
        self.assertIn('78 652', sp(rep.text))

    def test_no_key_unknown_question(self):
        rep = A.Assistant(object(), 'A binası', None).ask('Bakıda hava necədir?', [])
        self.assertFalse(rep.ok)
        self.assertTrue(rep.offline)
        self.assertIn('oflayn', rep.text)
        self.assertIn('İyul ayında', rep.text)

    def test_empty_question(self):
        rep = A.Assistant(object(), 'A binası', KEY, http=FakeHttp(AssertionError())).ask('   ', [])
        self.assertFalse(rep.ok)


class Verification(WithFakeQuery):
    """Modelin cavabındakı rəqəmlər alət nəticələri ilə yoxlanılır."""

    def test_invented_number_replaced_by_offline_answer(self):
        http = FakeHttp(text_resp('Qənaət 1 000 000 AZN olardı.'))          # alət çağırılmayıb, rəqəm uydurulub
        rep = self.make(http).ask('EnerjiGöz işləsəydi nə qədər qənaət olardı?', [])
        self.assertTrue(rep.ok)
        self.assertTrue(rep.offline)
        self.assertEqual(rep.error, A.ERR_UNVERIFIED)
        self.assertNotIn('1 000 000', sp(rep.text))
        self.assertIn('76 584', sp(rep.text))
        self.assertIsNone(rep.model)

    def test_invented_number_without_offline_answer_gets_warning(self):
        rep = self.make(FakeHttp(text_resp('Binada 37 kondisioner var.'))).ask('Salam, binada nə var?', [])
        self.assertTrue(rep.ok)
        self.assertFalse(rep.offline)
        self.assertFalse(rep.verified)
        self.assertTrue(rep.text.startswith('Binada 37 kondisioner var.'))
        self.assertTrue(rep.text.endswith(A.WARN_UNVERIFIED))
        self.assertEqual(rep.model, 'gemini-test-flash-lite')

    def test_rounded_numbers_and_dates_pass(self):
        final = ('Ən böyük itki 23.06.2025–16.07.2025 (17 gün, 2025-ci il) olub: 22\xa0519 kVt·saat ≈ 2 815 AZN. '
                 '16 yanvar və iyun 23-dən başlayan hallar da var; saat 08:00-da pik. 2 epizod göstərildi.')
        http = FakeHttp(call_resp('get_top_episodes', {'n': 2}), text_resp(final))
        rep = self.make(http).ask('Ən böyük itki?', [])
        self.assertTrue(rep.verified)
        self.assertFalse(rep.offline)
        self.assertEqual(rep.text, final)

    def test_numbers_extraction(self):
        vals = [v for _, v in A._numbers('16.01.2025, 23.06–16.07, 2025-01-16, saat 08:00, 1-ci rüb, 2025-ci il, '
                                         '16 yanvar, iyun 23-dən, 6,4 kVt, 1\xa0199\xa0913 kVt·saat, +10%, 0,125')]
        self.assertEqual(vals, [6.4, 1199913.0, 10.0, 0.125])

    def test_unverified_numbers_rules(self):
        tools = [{'episodes': [{'excess_kwh': 5536.9, 'excess_pct': 9.5}, {'excess_kwh': 76584.0}]}]
        self.assertEqual(A.unverified_numbers('5 537 kVt·saat, +10%, 9,5%, 2 hal', tools), [])
        self.assertEqual(A.unverified_numbers('5 600 kVt·saat və 11%', tools), ['5 600', '11'])
        self.assertEqual(A.unverified_numbers('76 600 kVt·saat', tools), [])          # ±0,5% nisbi
        self.assertEqual(A.unverified_numbers('100 bina üçün 999 999', tools, '100 bina?'), ['999 999'])
        self.assertEqual(A.unverified_numbers('Tarif 0,125 AZN', []), [])
        self.assertEqual(A.unverified_numbers('Heç bir rəqəm yoxdur.', []), [])

    def test_all_errors_fall_back_to_offline_answer(self):
        cases = [http_error(400, 'API key not valid.'), http_error(403), http_error(404),
                 {'promptFeedback': {'blockReason': 'SAFETY'}}, {'candidates': [{'finishReason': 'SAFETY'}]}, {},
                 http_error(429), http_error(500), urllib.error.URLError('x')]
        for exc in cases:
            rep = self.make(FakeHttp(exc)).ask('Ümumi vəziyyət necədir?', [])
            self.assertTrue(rep.ok and rep.offline, repr(exc))
            self.assertIn('78 652', sp(rep.text))
            self.assertTrue(rep.error)
            self.assertNotIn('GEMINI', rep.error)
            self.assertNotIn('GEMINI', rep.text)


class ModelChoice(WithFakeQuery):
    def test_pick_model_prefers_newest_flash_lite(self):
        names = ['gemini-2.0-flash', 'gemini-2.5-flash-lite', 'gemini-3.5-flash-lite', 'gemini-3.5-flash',
                 'gemini-2.5-pro', 'gemini-10-flash-lite-preview-06-2026', 'gemini-3.5-flash-lite-001']
        self.assertEqual(A.pick_model(names), 'gemini-3.5-flash-lite')

    def test_pick_model_versions_numeric(self):
        self.assertEqual(A.pick_model(['gemini-2.5-flash-lite', 'gemini-10-flash-lite', 'gemini-9.1-flash-lite']),
                         'gemini-10-flash-lite')
        self.assertEqual(A.pick_model(['gemini-3-flash-lite', 'gemini-3.1-flash-lite']), 'gemini-3.1-flash-lite')

    def test_pick_model_flash_when_no_lite(self):
        self.assertEqual(A.pick_model(['gemini-2.5-pro', 'gemini-2.0-flash', 'gemini-3-flash', 'gemini-4-flash-tts',
                                       'gemini-4-flash-live', 'gemini-4-flash-image']), 'gemini-3-flash')

    def test_pick_model_excluded_only_if_nothing_else(self):
        self.assertEqual(A.pick_model(['gemini-3-flash-lite-preview', 'gemini-2.5-pro']), 'gemini-3-flash-lite-preview')
        self.assertEqual(A.pick_model(['gemini-2.5-pro', 'gemini-exp-1206']), 'gemini-2.5-pro')
        self.assertEqual(A.pick_model(['gemini-exp-1', 'gemini-exp-2']), 'gemini-exp-1')
        self.assertEqual(A.pick_model(['gemini-2.5-flash-lite-preview-09-2025', 'gemini-2.0-flash-lite']),
                         'gemini-2.0-flash-lite')
        self.assertEqual(A.pick_model([]), '')

    def test_list_models_filters_and_pages(self):
        p1 = {'models': [{'name': 'models/gemini-3-flash-lite', 'supportedGenerationMethods': ['generateContent',
                                                                                              'countTokens']},
                         {'name': 'models/text-embedding-004', 'supportedGenerationMethods': ['embedContent']}],
              'nextPageToken': 'abc'}
        p2 = {'models': [{'name': 'models/gemini-3-flash', 'supportedGenerationMethods': ['generateContent']}]}
        http = FakeHttp(p1, p2)
        names, err = A.list_models(KEY, http)
        self.assertIsNone(err)
        self.assertEqual(names, ['gemini-3-flash-lite', 'gemini-3-flash'])
        self.assertEqual(http.requests[0]['method'], 'GET')
        self.assertIn('/v1beta/models?pageSize=200', http.requests[0]['url'])
        self.assertIn('pageToken=abc', http.requests[1]['url'])
        self.assertEqual(http.requests[0]['headers']['x-goog-api-key'], KEY)
        self.assertNotIn(KEY, http.requests[0]['url'])

    def test_auto_model_cached(self):
        models = {'models': [{'name': 'models/gemini-2.5-flash', 'supportedGenerationMethods': ['generateContent']},
                             {'name': 'models/gemini-2.5-flash-lite', 'supportedGenerationMethods': ['generateContent']}]}
        http = FakeHttp(models, text_resp('bir'), text_resp('iki'))
        a = self.make(http, model=None)
        self.assertEqual(a.ask('x', []).text, 'bir')
        self.assertEqual(a.ask('y', []).text, 'iki')
        self.assertEqual(a.model, 'gemini-2.5-flash-lite')
        self.assertEqual([r['method'] for r in http.requests], ['GET', 'POST', 'POST'])
        self.assertIn('/models/gemini-2.5-flash-lite:generateContent', http.requests[1]['url'])

    def test_explicit_model_no_listing(self):
        http = FakeHttp(text_resp('ok'))
        a = self.make(http, model='models/gemini-x-flash')
        a.ask('x', [])
        self.assertEqual(len(http.requests), 1)
        self.assertIn('/models/gemini-x-flash:generateContent', http.requests[0]['url'])

    def test_default_http_builds_request(self):
        seen = {}

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout):
            seen.update(url=req.full_url, method=req.get_method(), data=req.data, timeout=timeout,
                        key=req.get_header('X-goog-api-key'), ctype=req.get_header('Content-type'))
            return Resp(b'{"ok": 1}')
        with mock.patch('urllib.request.urlopen', urlopen):
            out = A._urllib_http('POST', A.API_BASE + '/models/m:generateContent', {'x-goog-api-key': KEY},
                                 {'a': 'ə'}, 30)
        self.assertEqual(out, {'ok': 1})
        self.assertEqual((seen['method'], seen['key'], seen['timeout']), ('POST', KEY, 30))
        self.assertEqual(json.loads(seen['data'].decode('utf-8')), {'a': 'ə'})
        self.assertIn('application/json', seen['ctype'])
        self.assertNotIn(KEY, seen['url'])

    def test_config_from_env(self):
        with mock.patch.dict(os.environ, {'GEMINI_API_KEY': ' k ', 'GEMINI_MODEL': ''}):
            self.assertEqual(A.config(), ('k', ''))
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(A.config(), ('', ''))


class History(WithFakeQuery):
    def test_last_six_turns_only(self):
        hist = []
        for i in range(10):
            hist += [{'role': 'user', 'text': f's{i}'}, {'role': 'assistant', 'text': f'c{i}'}]
        http = FakeHttp(text_resp('ok'))
        self.make(http).ask('yeni sual', hist)
        c = http.requests[0]['body']['contents']
        self.assertEqual([x['role'] for x in c], ['user', 'model', 'user', 'model', 'user', 'model', 'user'])
        self.assertEqual(c[0]['parts'][0]['text'], 's7')
        self.assertEqual(c[-2]['parts'][0]['text'], 'c9')
        self.assertEqual(c[-1]['parts'][0]['text'], 'yeni sual')

    def test_leading_model_dropped_and_roles_merged(self):
        hist = [{'role': 'assistant', 'text': 'salam'}, {'role': 'user', 'text': 'a'}, {'role': 'user', 'text': 'b'},
                {'role': 'assistant', 'text': ''}, {'role': 'system', 'text': 'x'}]
        out = A.Assistant.history_contents(hist)
        self.assertEqual(out, [{'role': 'user', 'parts': [{'text': 'a\n\nb'}]}])

    def test_current_question_not_duplicated(self):
        hist = [{'role': 'user', 'text': 'a'}, {'role': 'assistant', 'text': 'b'}, {'role': 'user', 'text': 'sual'}]
        http = FakeHttp(text_resp('ok'))
        self.make(http).ask('sual', hist)
        c = http.requests[0]['body']['contents']
        self.assertEqual([x['parts'][0]['text'] for x in c], ['a', 'b', 'sual'])

    def test_history_none(self):
        http = FakeHttp(text_resp('ok'))
        self.assertTrue(self.make(http).ask('sual', None).ok)


class OfflineParsing(unittest.TestCase):
    P = ('2025-01-01', '2025-12-31')

    def test_dates(self):
        cases = {'16.01.2025 tarixində nə olub?': '2025-01-16', '16.01 nə olub': '2025-01-16',
                 '16/01/25': '2025-01-16', '16 yanvar': '2025-01-16', '16-cı yanvarda': '2025-01-16',
                 'yanvarın 16-sı nə olub?': '2025-01-16', '2025-01-16': '2025-01-16', '5 İYUL': '2025-07-05',
                 '1 sentyabr 2024': '2024-09-01', '16-01-2025': '2025-01-16', '3-cü mart': '2025-03-03'}
        for text, iso in cases.items():
            self.assertEqual(A._find_date(text, *self.P), iso, text)

    def test_not_dates(self):
        for text in ('6,4 kVt nədir?', 'İyul ayında nə olub?', 'Ümumi vəziyyət', '2025-ci il', 'iyul 2025',
                     '31.02.2025', 'gecə 2.5 kvt artım', 'avqust ayında 5 gün'):
            self.assertIsNone(A._find_date(text, *self.P), text)

    def test_year_from_period(self):
        self.assertEqual(A._find_date('16.01', '2024-06-01', '2025-05-31'), '2025-01-16')
        self.assertEqual(A._find_date('16.08', '2024-06-01', '2025-05-31'), '2024-08-16')

    def test_months(self):
        cases = {'aprel ayında nə olub?': '2025-04', 'İyulda israf': '2025-07', 'IYUL': '2025-07',
                 'iyunda': '2025-06', 'mayın sonunda': '2025-05', 'Avqust 2024': '2024-08', 'avgustda': '2025-08',
                 'Yanvar': '2025-01', 'fevralda': '2025-02', 'martda': '2025-03', 'sentyabrda': '2025-09',
                 'oktyabrda': '2025-10', 'Noyabr ayı': '2025-11', 'dekabrda nə qədər?': '2025-12'}
        for text, ym in cases.items():
            self.assertEqual(A._find_month(text, *self.P), ym, text)
        self.assertIsNone(A._find_month('Ümumi vəziyyət necədir?', *self.P))

    def test_english_may_is_not_a_month(self):
        for text in ('May be the building wastes energy?', 'maybe gecə israf var', 'maya dəyəri nədir', 'may',
                     'You may ask'):
            self.assertIsNone(A._find_month(text, *self.P), text)
            self.assertIsNone(A._find_date(text, *self.P), text)
        for text, ym in {'may ayı': '2025-05', 'mayda': '2025-05', 'May ayında nə olub?': '2025-05',
                         'may 2025': '2025-05', 'mayadək': '2025-05', 'maydan sonra': '2025-05'}.items():
            self.assertEqual(A._find_month(text, *self.P), ym, text)
        self.assertEqual(A._find_date('1 may nə olub', *self.P), '2025-05-01')

    def test_ranges_and_invalid_dates(self):
        for text in ('23 iyun – 16 iyul', 'iyun 23-dən iyul 16-dək', '23.06.2025-16.07.2025', '23.06 - 16.07'):
            self.assertEqual(A._find_dates(text, *self.P)[0], ['2025-06-23', '2025-07-16'], text)
        self.assertEqual(A._find_dates('31.02.2025 nə olub', *self.P), ([], ['31.02.2025']))
        self.assertEqual(A._find_dates('31 aprel', *self.P), ([], ['31.04.2025']))

    def test_quarter(self):
        for text, q in {'1-ci rüb': 1, '2-ci rübdə': 2, '3 rüb': 3, 'dördüncü rüb': 4, 'birinci rübdə': 1}.items():
            self.assertEqual(A._find_quarter(A._fold(text)), q, text)
        self.assertIsNone(A._find_quarter('ümumi'))

    def test_fold(self):
        self.assertEqual(A._fold('İyulda ƏN Böyük  Şənbə Çox ığ'), 'iyulda en boyuk senbe cox ig')


class OfflineRouting(WithFakeQuery):
    def ans(self, text):
        t = A.offline_answer(object(), text, 'A binası')
        return sp(t) if t is not None else None

    def names(self):
        return [c[0] for c in self.q.calls]

    def test_date_routes_to_day(self):
        t = self.ans('16.01.2025 tarixində nə baş verib?')
        self.assertIn(('day', '2025-01-16'), self.q.calls)
        self.assertIn('16.01.2025', t)
        self.assertIn('4 860', t)
        self.assertIn('Fərdi elektrik qızdırıcıları', t)
        self.assertIn('yerində yoxlanılmalıdır', t)

    def test_date_out_of_period_returns_query_error(self):
        t = self.ans('16.01.2023 nə olub')
        self.assertIn('31.12.2025', t)

    def test_month_routes_to_month(self):
        t = self.ans('İyul ayında nə qədər israf olub?')
        self.assertIn(('month', '2025-07'), self.q.calls)
        self.assertIn('17 524', t)
        self.assertIn('22 519', t)
        self.assertIn('5,6 kVt', t)

    def test_biggest(self):
        for qtext in ('Ən böyük itki nə vaxt və niyə olub?', 'en cox israf hansidir', 'Ən ciddi problem?'):
            t = self.ans(qtext)
            self.assertIn('22 519', t, qtext)
            self.assertIn('23.06.2025', t)
            self.assertIn('16.07.2025', t)

    def test_savings(self):
        t = self.ans('EnerjiGöz işləsəydi nə qədər qənaət olardı?')
        for s in ('43 446', '76 584', '83 127', '9 573', '48,2'):
            self.assertIn(s, t)

    def test_weekend(self):
        t = self.ans('Həftə sonu nə qədər enerji boşa gedir?')
        for s in ('6,4 kVt', '19 241', '2 405', '12 aydan 12'):
            self.assertIn(s, t)

    def test_summary_and_alerts(self):
        t = self.ans('Ümumi vəziyyət necədir?')
        for s in ('01.01.2025', '1 199 913', '78 652', '76 584', '22 519'):
            self.assertIn(s, t)
        t = self.ans('Neçə xəbərdarlıq olub?')
        self.assertIn('14 xəbərdarlıq', t)
        self.assertIn('7 əsas', t)

    def test_model(self):
        self.assertIn('7,4%', self.ans('Model nə qədər dəqiqdir?'))

    def test_unknown_is_none(self):
        for t in ('Salam', 'Bakıda hava necədir?', '', '   '):
            self.assertIsNone(self.ans(t), t)

    def test_never_raises(self):
        self.q.summary = mock.Mock(side_effect=RuntimeError('x'))
        self.assertIsNone(self.ans('Ümumi vəziyyət'))

    def test_suggested_questions_all_answered(self):
        self.assertTrue(5 <= len(A.SUGGESTED_QUESTIONS) <= 6)
        for qtext in A.SUGGESTED_QUESTIONS:
            self.assertTrue(self.ans(qtext), qtext)


@unittest.skipUnless(os.path.exists(QUERY_PY) and os.path.exists(DATA), 'query.py və ya məlumat faylı yoxdur')
class RealData(unittest.TestCase):
    """Həqiqi analiz nəticəsi üzərində oflayn cavablar (internet lazım deyil)."""

    @classmethod
    def setUpClass(cls):
        from enerjigoz import pipeline
        sys.modules.pop('enerjigoz.query', None)
        cls.r = pipeline.run(DATA)

    def ans(self, text):
        t = A.offline_answer(self.r, text, 'A binası')
        self.assertTrue(t and t.strip(), text)
        return sp(t)

    def test_suggested_questions(self):
        for qtext in A.SUGGESTED_QUESTIONS:
            self.ans(qtext)

    def test_biggest_episode(self):
        t = self.ans('Ən böyük itki nə vaxt və niyə olub?')
        for s in ('22 519 kVt·saat', '23.06.2025', '16.07.2025', 'Çiller'):
            self.assertIn(s, t)

    def test_savings_baza(self):
        t = self.ans('EnerjiGöz işləsəydi nə qədər qənaət olardı?')
        self.assertIn('baza (əsas) hesab: 76 584 kVt·saat', t)
        self.assertIn('43 446', t)
        self.assertIn('83 127', t)

    def test_summary(self):
        t = self.ans('Ümumi vəziyyət necədir?')
        for s in ('01.01.2025 – 31.12.2025', '78 652', '7 əsas', '6,4 kVt', '19 241', '76 584'):
            self.assertIn(s, t)

    def test_day_and_month(self):
        t = self.ans('16.01.2025 tarixində nə baş verib?')
        self.assertIn('16.01.2025', t)
        self.assertIn('qızdırıcı', t)
        t = self.ans('İyul ayında nə qədər israf olub?')
        self.assertIn('İyul 2025', t)
        self.assertIn('22 519', t)

    def test_weekend(self):
        t = self.ans('Həftə sonu nə qədər enerji boşa gedir?')
        self.assertIn('6,4 kVt', t)
        self.assertIn('19 241', t)

    def test_no_key_assistant_uses_offline(self):
        rep = A.Assistant(self.r, 'A binası', '').ask('Ən böyük itki nə olub?', [])
        self.assertTrue(rep.ok and rep.offline)
        self.assertIn('22 519', sp(rep.text))

    JURY = {
        'İyulda qənaət nə qədər olardı?': ['İyul 2025', '13 213', 'illik hesablanır'],
        'May ayında nə olub?': ['May 2025'],
        '1 may nə olub?': ['01.05.2025'],
        '23 iyun – 16 iyul arası nə olub?': ['23.06.2025 – 16.07.2025', '22 519'],
        'İyun 23-dən iyul 16-dək nə baş verib?': ['23.06.2025 – 16.07.2025', '22 519'],
        '01.06.2025-31.07.2025 dövründə israf nə qədərdir?': ['01.06.2025 – 31.07.2025', '23 479'],
        'Bu ay nə qədər israf olub?': ['Məlumatdakı son tarix 31.12.2025', 'Dekabr 2025'],
        'Keçən ay necə keçdi?': ['Məlumatdakı son tarix 31.12.2025', 'Noyabr 2025'],
        'Dünən nə olub?': ['«dünən» 30.12.2025', '30.12.2025 ('],
        'Bu gün vəziyyət necədir?': ['«bu gün» 31.12.2025'],
        'Nə qədər pul itirmişik?': ['Bütün il üzrə', '9 832 AZN', '2 815 AZN'],
        'Neçə manat itki var?': ['9 832 AZN'],
        '100 binada nə qədər qənaət olar?': ['«Qənaət» səhifəsində', '1 199 913', 'Fərziyyə'],
        '1-ci rübdə nə qədər israf olub?': ['01.01.2025 – 31.03.2025', '7 150', '5 537'],
        '31.02.2025 tarixində nə olub?': ['belə tarix yoxdur'],
        'Neçə xəbərdarlıq olub?': ['Bütün il üzrə', '14 xəbərdarlıq'],
        'Ən böyük itki nə vaxt və niyə olub?': ['Bütün il üzrə', '22 519'],
        'Mayda ən böyük itki hansıdır?': ['May 2025 ayında ən böyük itki', '13 001'],
    }

    def test_jury_questions(self):
        for qtext, parts in self.JURY.items():
            t = self.ans(qtext)
            for p in parts:
                self.assertIn(p, t, qtext)
        for qtext in ('May be the building wastes energy at night?', 'Bakıda hava necədir?'):
            self.assertIsNone(A.offline_answer(self.r, qtext, 'A binası'), qtext)

    def test_as_of_offline(self):
        a = '2025-06-28'
        t = sp(A.offline_answer(self.r, 'Ən böyük itki nə olub?', 'A binası', a))
        self.assertIn('Sistem 28.06.2025 tarixinə qədər oynadılır', t)
        self.assertIn('13 001', t.splitlines()[1])                     # o vaxt ən böyüyü keçid mövsümü idi
        self.assertNotIn('Çiller', t)                                   # çiller diaqnozu hələ təsdiqlənməmişdi
        self.assertIn('Soyutma setpointi aşağı', t)                     # ilkin diaqnoz
        self.assertIn('23.06.2025–28.06.2025', t)                       # davam edən epizod kəsilir
        self.assertIn('hələ gəlməyib', A.offline_answer(self.r, '20.07.2025 nə olub', 'A binası', a))
        self.assertIn('hələ gəlməyib', A.offline_answer(self.r, 'İyul ayında nə olub?', 'A binası', a))
        t = sp(A.offline_answer(self.r, 'Neçə xəbərdarlıq olub?', 'A binası', a))
        self.assertIn('Cəmi 6 xəbərdarlıq', t)
        self.assertNotIn('25.08.2025', t)
        t = sp(A.offline_answer(self.r, 'Bu gün nə olub?', 'A binası', a))
        self.assertIn('oynadıldığı üçün «bu gün» 28.06.2025', t)

    def test_as_of_default_unchanged(self):
        for qtext in A.SUGGESTED_QUESTIONS + ['Neçə xəbərdarlıq olub?']:
            base = A.offline_answer(self.r, qtext, 'A binası')
            self.assertEqual(A.offline_answer(self.r, qtext, 'A binası', None), base)
            self.assertEqual(A.offline_answer(self.r, qtext, 'A binası', '2025-12-31'), base)   # son gün = adi rejim
        self.assertEqual(A.system_instruction(self.r, 'A binası'), A.system_instruction(self.r, 'A binası', None))
        self.assertNotIn('REPLAY', A.system_instruction(self.r, 'A binası', '2025-12-31'))

    def test_as_of_online(self):
        import datetime
        http = FakeHttp(call_resp('get_top_episodes', {'n': 10}), text_resp('Ən böyük itki 13 001 kVt·saat.'))
        a = A.Assistant(self.r, 'A binası', KEY, model='gemini-x-flash-lite', http=http)
        rep = a.ask('Ən böyük itki?', [], as_of=datetime.date(2025, 6, 28))
        self.assertTrue(rep.ok and rep.verified and not rep.offline)
        sysi = http.requests[0]['body']['systemInstruction']['parts'][0]['text']
        self.assertIn('28.06.2025 tarixinə qədər oynadır', sysi)
        self.assertIn('ilkin diaqnozu', sysi)
        eps = http.requests[1]['body']['contents'][-1]['parts'][0]['functionResponse']['response']['result']['episodes']
        self.assertTrue(all(e['alarm'] <= '2025-06-28' for e in eps))
        ch = [e for e in eps if e['id'] == '2025-06-23-WH'][0]
        self.assertEqual(ch['cause_code'], 'COOL_SETPOINT')
        self.assertEqual(ch['end'], '2025-06-28')
        self.assertTrue(ch['ongoing'])
        # oynatma olmadan eyni sual — təlimatda oynatma qaydası yoxdur
        http2 = FakeHttp(call_resp('get_top_episodes', {'n': 1}), text_resp('22 519 kVt·saat.'))
        rep = A.Assistant(self.r, 'A binası', KEY, model='m', http=http2).ask('Ən böyük itki?', [])
        self.assertTrue(rep.verified)
        self.assertNotIn('REPLAY', http2.requests[0]['body']['systemInstruction']['parts'][0]['text'])

    def test_system_instruction_has_period(self):
        s = A.system_instruction(self.r, 'A binası')
        self.assertIn('01.01.2025 – 31.12.2025', s)
        self.assertIn('2025', s)


if __name__ == '__main__':
    unittest.main()
