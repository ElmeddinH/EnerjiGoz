# EnerjiGöz — tam kontekst (claude.ai layihəsindən və söhbətlərdən, 07.12.2026)

Bu fayl Claude Code üçündür. claude.ai-dakı layihə sənədlərinin və 24.11–07.12 söhbətlərinin xülasəsidir. Kodla ziddiyyət olarsa, kod və `CLAUDE.md` üstündür.

## 1. Yarış
- **Energy & AI Hackathon** — Energetika Nazirliyi + SOCAR. Final **11 dekabr 2026**, təxminən 09:00. Komandalar öz noutbuklarını gətirir, internet verilir.
- Şüar: "Enerji israfını tap. Onun qarşısını alan ideyanı yarat. İdeyanı işlək formada göstər."
- Meyarlar: aşkarlama 20 · texniki işləklik 20 · qənaət 25 · tətbiq və miqyas 20 · innovasiya 10 · təqdimat 5. "Standart həllər az bal alır."
- Təhvil: tapıntılar cədvəli (≤25 sətir; sütunlar: №, başlanğıc, son, günün hissəsi, kVt·saat, səbəb, sübut), GitHub-da kod və təlimat (code freeze-ə qədər), 7 slayd. Hər komandaya 10 dəq təqdimat + 10 dəq sual-cavab.
- Qiymətləndirmə qaydası: sətir həqiqi anomaliyanın dövrü ilə kəsişməli, ondan ≤2 dəfə uzun olmalı, günün hissəsi düz olmalıdır; kVt·saat ±30% bonus verir. Bölünmüş sətirlər toplanır.

## 2. Münsif brifinqi (24.11, 41 dəq) — əsas
- **11 dekabrda YENİ dataset verilir.** Struktur eynidir; anomaliyaların yeri, həcmi və tipi dəyişir, sayı 3-dən az da ola bilər. Analiz canlı aparılır: məhsul anomaliyaları özü tapmalı, izah etməli, qənaəti göstərməlidir. "Data analizə çevrilməsin, hazır məhsulla gəlin."
- Nümunə anomaliya tipləri: (1) gecə kondisioneri yanılı qalır; (2) çaydan/boyler saatda bir özü işə düşür; (3) insan sayı və temperatura görə gözlənilməyən istehlak; (4) freon sızması (yük tədricən artır).
- Data: real binanın strukturu, rəqəmlər sintetikdir. Temperatur iqlim normalarına, bayramlar qanunvericiliyə uyğundur.
- Qənaət illik kVt·saat və manatla verilir. Tarif: Tarif Şurası, 29.12.2024 №19, qeyri-əhali "Digər" = **0.125 AZN/kVt·saat**.
- Üstünlük verilir: tətbiq oluna bilən, real mexanizmi olan həll (potensial alıcılar iştirak edir); BMS inteqrasiyası (Siemens/Schneider/ABB analoqu); yerli şəraitə uyğunluq; məxfilik ("datanı necə qoruyursunuz?" → lokal/on-prem).
- Bonus: qaz/istilik qənaəti; IoT sayğac + AI konsepsiyası (datası olmasa da əsaslandırılmış təqdimat bal gətirir).
- Nazirliyin ekosistemi: enerji menecerləri və auditorlar (ildə bir hesabat); **EİS** — Enerji Effektivliyi İnformasiya Sistemi; **BES** — binaların enerji pasportlaşdırılması (A/B/C sinifləri); **ESCO** — investor xərcini qənaətdən qaytarır. Enerji səmərəliliyinin təsirini ölçmək nazirliyin açıq problemidir. Bu, qənaət aktının (`mv.py`) əsas bağlantısıdır.
- Təşkilatçının qeydi (07.12): bina 18 600 m², 12 mərtəbə (sahələri eyni), hər mərtəbədə 55 otaq; iş saatları B.e.–Cümə 08:00–18:00; avadanlıq iş saatları **simulyasiya** olunmalıdır.

## 3. Dünya təcrübəsi (04.12 araşdırması)
- LBNL (~6 000 bina): yalnız sayğac datası ilə işləyən sistemlər (EIS) median **4%**, BMS nöqtələri ilə FDD median **9%** qənaət verir. Konservativ ssenarimiz bu etalona uyğundur. Geri ödəmə **6–11 ay** (əvvəlki hesab).
- Yerli bağlantılar: Enerji Səmərəliliyi Fondu bazaya nisbətən fiziki ölçülmüş **≥20%** azalma tələb edir; Dünya Bankı **Super ESCO** təklif edib (~1.3 mlrd AZN); EİS 168 saylı qərarla (09.06.2026) yaradılıb; BES pasportu 2027-ci ilin yanvarından; 359-VIQ menecer tələbi (≥10 000 m² və ya >250 ton n.e.); qaz 28.5 qəp/m³; emissiya **0.632 kq CO₂/kVt·saat**.
- Analoqlar: Dexma (Spacewell) ən yaxın kommersiya analoqudur. Siemens Building X yalnız AB buludunda işləyir. Bizim fərqimiz: BMS tələb etmir, on-prem işləyir, şəffaf ASHRAE G14 bazası var, "barmaq izi → məsul → eskalasiya → ölçülmüş akt" dövrəsi qurulub.
- Presedentlər: İrlandiya OPW (275 bina, −20%), Türkiyə 2023/15 dairəvisi, Koreya KS F 1800, Hindistan EESL (ölçülmüş baza olmadıqda ESCO-nun uğursuzluğu).
- Hakatondan sonrakı yol: pilot (3 ay) → alt-sayğaclar → BMS (BACnet/Modbus) → EİS/BES ixracı → Fond/Super ESCO üçün M&V xidməti.

## 4. Komanda
- **Khan Vision**. Lider: Elməddin (kod, arxitektura). Mentor: **Nurlan Cümşüdov**. Üzvlər: Nüsrət (sınaq, nümayiş noutbuku), İsmayıl və İlkin (elektrik yoxlama vərəqi), elektrik-mexanik mühəndis (səsli mesajlarla elektrik itkiləri siyahısı).
- Mühəndisin 8 səbəbi: gərginliyin qeyri-stabilliyi (170–250 V); transformatorun az gücü; kiçik kabel kəsiyi və pis birləşmələr; reaktiv enerji; nəzarətsiz daimi qoşulu avadanlıq; zəif torpaqlanma/sızma; köhnə sayğac və boşda duran motorlar; köhnə kabellər. Saatlıq kVt·saatda yalnız "sutka boyu sabit yük" (sızma, boşda qoşulu avadanlıq) görünür. Gərginlik, cos φ və faza balansı görünmür → IoT mərhələsi (3 fazalı ağıllı sayğac).
- Komanda yoldaşının köhnə botu (@enerjigozbot) **istifadə olunmur**: tokeni qrup çatında açıq paylaşılıb. Öz botumuz: **@EnerjiGozKhanBot**.

## 5. Qərarlar və səbəbləri
| Qərar | Səbəb |
|---|---|
| Qara qutu ML / LLM-ə data vermək yox; fiziki baza model + detektorlar + səbəb kataloqu | Uzun israfı "normal" kimi öyrənir, izah verə bilmir, yeni datada risklidir; LLM rəqəmləri etibarsızdır. Gradient boosting yalnız çarpaz yoxlama üçündür |
| Hədlər kor testlə (`tests/bench.py`) seçilir | 11 dekabr datası naməlumdur; 70 ssenari, 8 anomaliya tipi |
| "Anomaliya yoxdur" hökmü | Anomaliyasız datada saxta qənaət iddia etməmək |
| Qənaət iki cür: geriyə test (konservativ/baza/tavan) + qənaət aktı (IPMVP C) | Fondun "ölçülmüş azalma" tələbi; pitch-də konservativ rəqəm deyilir |
| Qapalı dövrə (`loop.py`): ✅ düzəldildi → tədbir tarixi → akt; ❓ → eskalasiya; ↩ → 14 gün susdurma | Telegram botu özlüyündə standart həlldir; innovasiya — cavabın sistemi dəyişməsidir |
| Telegram-a yalnız xülasə gedir, analiz oflayn işləyir; kanal adapterdir (e-poçt/SMS/BMS) | Dövlət binasında məxfilik sualı |
| Oflayn quraşdırma (`wheels/`, Python 3.12, Windows) | Hakatonda internet yavaş ola bilər |
| 12.08–26.09 iki sətrə bölündü (07.12) | 21–22.08 artıq ≈800 → ≈40 kVt·saat/gün; tək sətir 2× qaydasını pozurdu |
| `savings_summary.csv` = rəsmi qənaət; canlı mühərrikin rəqəmləri (76 593 / 43 451) ayrıca faylda | Köhnə rəqəmlərin slayda düşməsi təhlükəsi |
| Təqdimat sona saxlanılıb | Komanda başqa hakatonların slaydlarına baxmaq istəyir |

## 6. Rəqəmlərin tarixçəsi (köhnələr işlədilmir)
| Tarix | Cədvəl | Qənaət (konservativ / baza) |
|---|---|---|
| 25.11 (əl ilə analiz) | 5 epizod + həftə sonu, ≈76 MVt·saat (6.3%) | — |
| 04.12 (v1) | 12 sətir, ≈90 760 | 43 400 / 76 600 |
| 05–07.12 (v2) | 6 sətir, 94 049 (7.8%) | 49 280 / 80 410 |
| **07.12 axşam (indi)** | **7 sətir, 93 964 (7.8%), ≈11 746 AZN** | **49 273 / 79 905**; tavan 93 964 |
Kor test indi: 70 ssenari / 194 anomaliya → **94% tapıldı, 90% ±30%**, yanlış sətir 0.10 (anomaliyasız 0.42). Model CV(RMSE) 7.4%, NMBE ≈0. 38 test.

## 7. Açıq işlər və risklər (07.12)
- Windows-da ilk quraşdırma (`EnerjiGoz_BASLAT.bat`) hələ sona qədər sınanmayıb.
- Real tokenlə bot sınağı (`.env`); bot yalnız tətbiq işləyəndə cavab verir.
- Mentor sualları: code freeze saatı, təhvil platforması, repo public/giriş, repoda data ola bilərmi. Repo hazırda **private**-dir.
- Slaydlar v3 (7 slayd): qapalı dövrə slaydı, yeni rəqəmlər, QR (`assets/telegram_qr.png`).
- Məşqlər: `scripts/mesq.py yarat` → `run.py` → `mesq.py qiymetlendir`. Telegram demosu: 01.04 → avtomatik → 10.04 → ✅ → 07.05 → 20.05 (akt); 26.06 ✅ → 08.07 "tədbir işləmədi".
- Məhdudiyyətlər (özümüz deyirik): səbəb fərziyyədir; avadanlıq bölgüsü simulyasiyadır; arasında yalnız 1 normal iş günü olan iki problem ayrılmır; gərginlik və cos φ kVt·saatda görünmür.
- Sual-cavab bankı: `docs/sual_cavab_banki.md`.
