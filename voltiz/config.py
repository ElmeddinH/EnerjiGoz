"""Voltİz sabitləri — bir yerdə, mənbə ilə (P18).

Hesablama sabitləri buradan oxunur; UI-da göstərilən hər rəqəm API-dən gəlir (CLAUDE.md qayda 1).
"""
from __future__ import annotations

# Şəbəkə elektrikinin CO₂ emissiya əmsalı, kq CO₂ / kVt·s (P18, 09.12.2026).
# Mənbə: UNFCCC Harmonized IFI Default Grid Factors v3.2, Azerbaijan, Combined Margin (Energy Efficiency) = 0.384;
# yuxarı hədd 0.4066 — Azərenerji CDM PDD. Əvvəlki əmsal mənbəsiz idi (P18, docs/VEZIYYET.md).
# İstifadə: mv_esco — ssenari co2_tonnes, akt mətnindəki "t CO₂", portfel saved_co2_t_yr. kVt·s və AZN-ə təsir etmir.
CO2_KG_PER_KWH = 0.384
# Elektrik tarifi, AZN / kVt·s — Tarif Şurası 29.12.2024, qeyri-əhali, ƏDV daxil (T31b).
# Kodda bir mənbə: forensics.TARIFF_COMMERCIAL buradan oxunur. Dəyərin əl ilə yazıldığı 4 yer bununla eyni olmalıdır
# (tests/test_sessiz.py yoxlayır): engine_eg/findings.py TARIFF (EnerjiGöz kopyası — redaktə edilmir), static/app.js what-if
# defoltu, static/index.html tarif seçimi, scripts/teslim_yoxla.py (müstəqil yoxlayıcı).
TARIFF_AZN_PER_KWH = 0.125
CO2_SOURCE = ("UNFCCC Harmonized IFI Default Grid Factors v3.2, Azerbaijan, Combined Margin (Energy Efficiency); "
              "yuxarı hədd 0.4066 — Azərenerji CDM PDD")
