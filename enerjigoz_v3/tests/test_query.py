"""query.py: the assistant's facts must equal the engine's numbers. Run: python -m unittest tests.test_query"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from enerjigoz import pipeline, query  # noqa: E402

DATA = os.path.join(ROOT, 'data', 'Dataset_2025_ENERGY_AI_HACKATHON_v2.xlsx')
MAJOR = {'2025-01-16-WH': 5537, '2025-02-05-WH': 590, '2025-04-08-WH': 13001, '2025-06-23-WH': 22519,
         '2025-08-12-WH': 4918, '2025-08-25-WH': 18602, '2025-11-04-WH': 9763}


def js(x):
    """Must survive strict JSON (no NaN) — this is what goes to the LLM."""
    return json.dumps(x, ensure_ascii=False, allow_nan=False)


class QueryOnSample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = pipeline.run(DATA)

    def assertError(self, x):
        self.assertIsInstance(x, dict)
        self.assertIn('error', x)
        self.assertIsInstance(x['error'], str)
        self.assertTrue(x['error'])
        js(x)

    # ---- reference numbers
    def test_summary(self):
        s = query.summary(self.r, 'A binası')
        js(s)
        self.assertEqual((s['alerts_total'], s['alerts_major'], s['alerts_minor']), (14, 7, 7))
        self.assertEqual(round(s['year_waste_kwh']), 78652)
        self.assertEqual(s['weekend']['gap_kw'], 6.4)
        self.assertEqual(s['weekend']['simple_gap_kw'], 6.0)
        self.assertEqual(round(s['weekend']['excess_kwh_year']), 19241)
        self.assertEqual({k: v['kwh'] for k, v in s['savings'].items()},
                         {'konservativ': 43446.3, 'baza': 76584.0, 'yüksək': 83127.2})
        self.assertEqual((s['period_start'], s['period_end'], s['days']), ('2025-01-01', '2025-12-31', 365))
        self.assertEqual(s['tariff_azn_per_kwh'], 0.125)

    def test_episodes_major(self):
        e = query.episodes(self.r)
        js(e)
        self.assertEqual({x['id']: round(x['excess_kwh']) for x in e}, MAJOR)
        self.assertEqual([x['id'] for x in e], sorted(MAJOR))
        self.assertTrue(all(x['part'] == 'iş saatları' and x['severity'] != 'məlumat' for x in e))
        self.assertEqual(len(query.episodes(self.r, include_minor=True)), 14)
        self.assertEqual(len(query.episodes(self.r, include_minor='true')), 14)
        for k in ('id', 'start', 'end', 'alarm', 'days', 'part', 'severity', 'excess_kwh', 'excess_azn', 'temp',
                  'cause_code', 'cause_title', 'cause', 'action', 'owner', 'guard', 'evidence', 'needs_inspection'):
            self.assertIn(k, e[0])

    def test_episodes_range_formats(self):
        for a, b in (('2025-04-01', '2025-04-30'), ('01.04.2025', '30.04.2025'), ('01.04', '30.04'), ('30.04', '01.04')):
            self.assertEqual([x['id'] for x in query.episodes(self.r, a, b)], ['2025-04-08-WH'], (a, b))
        self.assertEqual([x['id'] for x in query.episodes(self.r, start='2025-11-01')], ['2025-11-04-WH'])

    def test_episode_detail(self):
        e = query.episode(self.r, '2025-01-16-WH')
        js(e)
        self.assertEqual(e['cause_code'], 'HEATER')
        self.assertIn('Müşahidə', e['evidence'])
        self.assertIn('A binası', e['message'])
        self.assertEqual(e['diagnosis_updated'], '')
        self.assertEqual(query.episode(self.r, '2025-11-04-WH')['diagnosis_updated'], '')   # heating-season dead band: OVERHEAT from day 1
        upd = query.episode(self.r, '2025-06-23-WH')
        self.assertEqual(upd['cause_code'], 'CHILLER_DEGRADE')
        self.assertIn('07.07.2025', upd['diagnosis_updated'])
        # lenient id forms resolve to the same episode
        for alt in ('16.01.2025', '16.01', '2025-01-20', '2025-01-16-wh'):
            self.assertEqual(query.episode(self.r, alt)['id'], '2025-01-16-WH', alt)
        self.assertAlmostEqual(e['avoided_kwh']['baza'], 4087.0, places=1)

    def test_day(self):
        d = query.day(self.r, '2025-01-16')
        js(d)
        self.assertIn('2025-01-16-WH', d['episode_ids'])
        self.assertEqual(d['weekday'], 'Cümə axşamı')
        self.assertTrue(d['working_day'])
        self.assertEqual(set(d['segments']), {'WH', 'OFF'})
        self.assertLessEqual(len(d['top_hours']), 3)
        self.assertAlmostEqual(d['actual_kwh'], d['segments']['WH']['actual_kwh'] + d['segments']['OFF']['actual_kwh'], delta=0.2)
        self.assertTrue(d['episodes'][0]['abnormal_this_day'])
        self.assertFalse(query.day(self.r, '17.01.2025')['episodes'][0]['abnormal_this_day'])   # z 0,6 inside the span
        self.assertEqual(query.day(self.r, '16.01.2025'), d)
        self.assertEqual(query.day(self.r, '16.01'), d)
        self.assertEqual(query.day(self.r, '16 yanvar'), d)
        sat = query.day(self.r, '18.01.2025')
        self.assertEqual(sat['weekday'], 'Şənbə')
        self.assertFalse(sat['working_day'])
        self.assertEqual(list(sat['segments']), ['OFF'])

    def test_month(self):
        m = query.month(self.r, 4)
        js(m)
        self.assertIn('2025-04-08-WH', [x['id'] for x in m['episodes']])
        self.assertEqual(m['month'], '2025-04')
        for alt in ('2025-04', '4', 4.0, 'aprel', 'Aprel ayı', '04.2025', '2025-04-15'):
            self.assertEqual(query.month(self.r, alt), m, alt)
        self.assertEqual(round(sum(query.month(self.r, k)['waste_kwh'] for k in range(1, 13))), 78652)
        self.assertEqual(query.month(self.r, 'iyun')['month'], '2025-06')
        self.assertEqual(query.month(self.r, 'İyul')['month'], '2025-07')

    def test_top_and_savings_and_model(self):
        t = query.top_episodes(self.r)
        js(t)
        self.assertEqual([x['id'] for x in t], ['2025-06-23-WH', '2025-08-25-WH', '2025-04-08-WH'])
        self.assertEqual(len(query.top_episodes(self.r, 100)), 7)
        sv = query.savings_info(self.r)
        js(sv)
        self.assertEqual(sv['scenarios']['baza']['kwh'], 76584.0)
        self.assertTrue(sv['assumptions'])
        mi = query.model_info(self.r)
        js(mi)
        self.assertEqual(set(mi), {'WH', 'WO', 'NW'})
        self.assertTrue(all(v['ashrae_ok'] for v in mi.values()))
        c = query.causes()
        js(c)
        self.assertNotIn('UNKNOWN', [x['code'] for x in c])
        self.assertEqual(len(c), 6)

    # ---- bad input never raises
    def test_bad_inputs(self):
        r = self.r
        for x in (query.day(r, '2024-05-01'), query.day(r, 'abc'), query.day(r, None), query.day(r, '31.02.2025'),
                  query.day(r, 12345), query.month(r, 13), query.month(r, 'xyz'), query.month(r, '2024-04'),
                  query.month(r, None), query.episode(r, 'zzz'), query.episode(r, '2025-03-01-WH'),
                  query.episode(r, None), query.top_episodes(r, 'abc'), query.episodes(r, 'qq'),
                  query.summary(None), query.day(None, '2025-01-16')):
            self.assertError(x)
        self.assertIn('01.01.2025', query.day(r, '2026-01-05')['error'])     # names the data period

    # ---- Gemini tools
    def test_tools_match_dispatch(self):
        names = [t['name'] for t in query.TOOLS]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), {'get_summary', 'list_episodes', 'get_episode', 'get_day', 'get_month',
                                      'get_top_episodes', 'get_savings', 'get_model_info', 'list_causes'})
        js(query.TOOLS)
        args = {'get_episode': {'episode_id': '2025-01-16-WH'}, 'get_day': {'date': '16.01.2025'},
                'get_month': {'month': '4'}, 'get_top_episodes': {'n': 2}, 'list_episodes': {'start': '2025-04-01'}}
        for t in query.TOOLS:
            self.assertTrue(t['description'])
            p = t.get('parameters')
            if p:
                self.assertEqual(p['type'], 'object')
                for k in p.get('required', []):
                    self.assertIn(k, p['properties'])
                for v in p['properties'].values():
                    self.assertIn(v['type'], ('string', 'integer', 'boolean', 'number'))
            out = query.call(self.r, t['name'], args.get(t['name'], {}), 'A binası')
            self.assertIsInstance(out, dict, t['name'])
            self.assertNotIn('error', out, t['name'])
            js(out)
        self.assertEqual(query.call(self.r, 'get_top_episodes', {'n': 2.0})['count'], 2)
        self.assertEqual(query.call(self.r, 'get_summary', None, 'B binası')['building'], 'B binası')

    def test_call_errors(self):
        self.assertError(query.call(self.r, 'drop_tables', {}))
        self.assertError(query.call(self.r, 'get_day', {}))
        self.assertError(query.call(self.r, 'get_day', 'not a dict'))
        self.assertError(query.call(self.r, 'get_month', {'month': 'abc'}))
        self.assertError(query.call(None, 'get_summary', {}))


if __name__ == '__main__':
    unittest.main()
