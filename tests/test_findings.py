"""Rəsmi tapıntılar cədvəli üçün testlər.   python -m unittest discover -s tests -v"""
import os
import sys
import unittest

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from enerjigoz import data, export, findings  # noqa: E402
from synth import make_building  # noqa: E402
import bench  # noqa: E402

PARTS = {'gecə', 'səhər tezdən', 'iş saatları', 'axşam', 'bütün gün', 'qeyri-iş günü'}
COLUMNS = ['№', 'Başlanğıc tarixi', 'Son tarix', 'Günün hissəsi', 'Artıq istehlak, kVt·saat', 'Ehtimal olunan səbəb', 'Sübut (qısa)']


def _std(df):
    """synth.make_building → standart cədvəl (data.load ilə eyni sütunlar)."""
    p = os.path.join(ROOT, 'outputs', '_t.csv')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    df.to_csv(p, index=False)
    return data.load(p)


class OfficialTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        df, cls.truth = make_building()
        cls.fd = findings.analyze(_std(df))

    def test_format(self):
        o = self.fd.official()
        self.assertEqual(list(o.columns), COLUMNS)
        self.assertLessEqual(len(o), 25)
        self.assertTrue(set(o['Günün hissəsi']) <= PARTS)
        self.assertTrue(o['Sübut (qısa)'].str.len().gt(20).all(), 'hər sətirdə sübut olmalıdır')

    def test_injected_waste_found_by_official_rules(self):
        t = self.truth[self.truth['name'].isin(['heater', 'simul'])].copy()
        t['kind'] = t['name']; t['part'] = 'iş saatları'
        sc, _ = bench.score(self.fd.table, t[['kind', 'start', 'end', 'part', 'kwh']])
        self.assertTrue(sc.found.all(), sc.to_string())
        self.assertTrue(sc.kwh_ok.all(), sc.to_string())

    def test_xlsx_export(self):
        b = export.to_xlsx(self.fd)
        self.assertGreater(len(b), 3000)


class NoFalseAlarms(unittest.TestCase):
    def test_clean_building_gives_few_rows_and_a_verdict(self):
        df, _ = make_building(seed=11, inject_waste=False)
        fd = findings.analyze(_std(df))
        self.assertLessEqual(len(fd.table), 1, fd.table[['start', 'end', 'part', 'kwh']].to_string())
        self.assertTrue(fd.verdict)


class FewPeopleSameConsumption(unittest.TestCase):
    """Tapşırığın öz cümləsi: "binada az adam olur, amma istehlak azalmır". İnsan sayı iş günlərində yarıya düşür,
    sayğac normal qalır → iş saatı tapıntısı, LOW_OCC səbəbi, həcm ±30%."""

    def test_low_occupancy_found(self):
        import numpy as np
        rng = np.random.default_rng(301)
        df = bench.clean_building(301)
        t = bench.inject(df, 'az_adam', rng, [], 26.4, 22.5)
        fd = findings.analyze(df)
        sc, fp = bench.score(fd.table, pd.DataFrame([t]))
        self.assertTrue(sc.found.iloc[0], fd.table[['start', 'end', 'part', 'kwh', 'code']].to_string())
        self.assertTrue(sc.kwh_ok.iloc[0], sc.to_string())
        self.assertIn('LOW_OCC', sc.code.iloc[0])
        self.assertLessEqual(fp, 1)


class BuildingModel(unittest.TestCase):
    """Təşkilatçının məlumatı: 12 mərtəbə × 55 otaq, bərabər sahə. Avadanlıq iş saatları simulyasiyası alt-sayğac
    paylarına ±5 bənd uyğun olmalı, hər tapıntı mərtəbə/otaq ölçüsünə çevrilməlidir."""

    def test_simulation_matches_submeter_shares_and_explains_rows(self):
        from enerjigoz import building
        df = data.load(bench.SAMPLE)
        fd = findings.analyze(df)
        b = fd.bld
        self.assertEqual(b.rooms, 660)
        self.assertAlmostEqual(b.floor_area, 1550.0)
        self.assertGreater(b.fit['r2'], 0.85)
        for g, _, _ in building.GROUPS:
            self.assertLess(abs(b.fit['share_sim'][g] - b.fit['share_meter'][g]), 0.05, g)
        self.assertTrue(fd.table.physical.str.contains('otaq başına').all())
        heater = fd.table[fd.table.code == 'HEATER']
        self.assertTrue(len(heater) and heater.physical.str.contains('qızdırıcı').all())


class SavingsAct(unittest.TestCase):
    """Qənaət aktı (IPMVP Seçim C): israf bağlandıqdan sonra normaya qayıdırsa akt təsdiqlənir; "bu günə qədər" məlum
    data ilə (as_of) bağlanmamış tapıntı "davam edir", az gün varsa "gözlənilir"."""

    def test_act_statuses(self):
        from enerjigoz import mv
        df, truth = make_building()
        fd = findings.analyze(_std(df))
        prep = mv.prepare(fd)
        i = int(fd.table[fd.table.part == 'iş saatları'].kwh.idxmax())
        p = prep[i]
        self.assertEqual(mv.act_from(p, as_of=p['end'] - pd.Timedelta(days=1))['status'], 'davam edir')
        self.assertEqual(mv.act_from(p, as_of=p['end'] + pd.Timedelta(days=2))['status'], 'gözlənilir')
        a = mv.act_from(p, as_of=p['end'] + pd.Timedelta(days=40))
        self.assertEqual(a['status'], 'təsdiqləndi', a)
        self.assertGreater(a['avoided_kwh'], 0)
        self.assertIn('QƏNAƏT AKTI', mv.act_text(a, 'B'))


class EmptyVerdict(unittest.TestCase):
    """Münsiflər: anomaliya 3-dən az, hətta heç olmaya bilər. Boş nəticə çökməməli, "anomaliya yoxdur" hökmü ilə ixrac olunmalıdır."""

    def test_no_findings_exports_cleanly(self):
        df, _ = make_building(seed=11, inject_waste=False)
        fd = findings.analyze(_std(df))
        fd.table = fd.table.iloc[0:0]              # nəticəni məcburi boşalt
        o = fd.official()
        self.assertEqual(list(o.columns), COLUMNS)
        self.assertEqual(len(o), 0)
        self.assertGreater(len(export.to_xlsx(fd)), 3000)
        self.assertEqual(len(export.details(fd)), 0)


class JudgeTypes(unittest.TestCase):
    """Münsiflərin 4 tipi (gecə kondisioneri, periodik boyler, izahsız artım, freon sızması) A binasının təmiz
    versiyasına vurulur və rəsmi qaydalarla yoxlanılır."""

    def test_each_judge_type(self):
        import numpy as np
        ok = 0
        for i, kind in enumerate(bench.JUDGE_KINDS):
            rng = np.random.default_rng(100 + i)
            df = bench.clean_building(100 + i)
            t = bench.inject(df, kind, rng, [], 26.4, 22.5)
            self.assertIsNotNone(t)
            fd = findings.analyze(df)
            sc, fp = bench.score(fd.table, pd.DataFrame([t]))
            ok += int(sc.found.iloc[0])
            self.assertLessEqual(fp, 1)
        self.assertGreaterEqual(ok, 3)


class ElectricalConstantLoad(unittest.TestCase):
    """Elektrik mühəndisinin tipi: gecə-gündüz sabit +kVt (yerə sızma, qoşulu qalan nasos/kompressor).
    "bütün gün" sətri kimi tapılmalı və mühəndis yoxlama siyahısı (sızma cərəyanı, УЗО) ilə gəlməlidir."""

    def test_constant_load_found_with_electrical_checklist(self):
        import numpy as np
        rng = np.random.default_rng(500)
        df = bench.clean_building(500)
        t = bench.inject(df, 'sabit_yük', rng, [], 26.4, 22.5)
        fd = findings.analyze(df)
        sc, fp = bench.score(fd.table, pd.DataFrame([t]))
        self.assertTrue(sc.found.iloc[0], fd.table[['start', 'end', 'part', 'kwh', 'code']].to_string())
        row = fd.table[(fd.table.start <= t['end']) & (fd.table.end >= t['start']) & (fd.table.part == 'bütün gün')].iloc[0]
        self.assertIn('sızma', row.check)
        self.assertLessEqual(fp, 1)



class AdjacentProblems(unittest.TestCase):
    """07.12: sona yaxın, aralarında həftə sonu + 2 normal iş günü olan iki gecə problemi bir sətirdə birləşirdi."""
    def test_two_night_problems_near_end_are_split(self):
        from enerjigoz import baseline
        df = bench.clean_building(3)
        df = df[df.date < pd.Timestamp(2025, 7, 1)].copy()                 # yarım il
        wins = [(pd.Timestamp('2025-06-09'), pd.Timestamp('2025-06-16'), 25.0),
                (pd.Timestamp('2025-06-21'), pd.Timestamp('2025-06-27'), 18.0)]
        truth = []
        for s, e, kw in wins:
            m = df.date.between(s, e) & df.h.isin([23, 0, 1, 2, 3, 4]) & df.work
            df.loc[m, 'kwh'] += kw
            truth.append(dict(kind='x', start=s, end=e, part='gecə', kwh=float(m.sum() * kw)))
        t = findings.analyze(df, baseline.fit(df)).table
        sc, _ = bench.score(t, pd.DataFrame(truth))
        self.assertTrue(sc.found.all(), t[['start', 'end', 'part', 'kwh']])
        self.assertTrue(sc.kwh_ok.all())

if __name__ == '__main__':
    unittest.main()
