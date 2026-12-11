"""EnerjiGöz v3 mühərrikini yoxla: python yoxla_v3.py <data.xlsx>

v3 datasında (Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx, münsif binası) gözlənilən nəticə:
    25 sətir, cəmi 183 298 kVt·saat; qənaət baza 146 833 kVt·saat / 18 354 AZN.
Sətirlər gozlenilen_v3.csv faylı ilə müqayisə olunur (yalnız v3 datası üçün)."""
import os
import sys

import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from enerjigoz_v3 import table, voltiz_bridge  # noqa: E402


def main():
    if len(sys.argv) < 2:
        sys.exit('İstifadə: python yoxla_v3.py <data.xlsx>')
    rows, r = voltiz_bridge.rows(sys.argv[1])
    total = sum(x['kwh'] for x in rows)
    n = lambda v: f'{v:,.0f}'.replace(',', ' ')
    print(f'{len(rows)} sətir, cəmi {n(total)} kVt·saat')
    for x in rows:
        print(f"  {x['start']:%d.%m}–{x['end']:%d.%m}  {x['part']:13s} {x['code']:15s} {n(x['kwh']):>8s}")
    s = r.summary.set_index('scenario')
    print(f"Qənaət baza: {n(s.loc['baza', 'total_kwh'])} kVt·saat, {n(s.loc['baza', 'azn'])} AZN")
    t = table.findings_table(r)
    exp = pd.read_csv(os.path.join(HERE, 'gozlenilen_v3.csv'), encoding='utf-8-sig')
    if len(t) == len(exp) and t.iloc[:, 4].sum() == exp.iloc[:, 4].sum():
        same = t.iloc[:, :5].astype(str).reset_index(drop=True).equals(exp.iloc[:, :5].astype(str))
        print('gozlenilen_v3.csv ilə: ' + ('EYNİDİR ✓' if same else 'FƏRQ VAR ✗'))
    else:
        print('gozlenilen_v3.csv ilə: fərqlidir (başqa bina datasıdırsa normaldır)')


if __name__ == '__main__':
    main()
