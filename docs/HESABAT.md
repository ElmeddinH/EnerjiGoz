# Voltİz — avtopilot hesabatı

> Hər tapşırıqdan sonra əlavə olunur: tarix-saat, commit, qısa cədvəl, açıq risklər. Qızıl nüsxədə yalnız mətn/yeni açar
> fərqi olduqda etalon avtomatik yenilənir və fərqin xülasəsi burada yazılır; rəqəm dəyişərsə iş dayanır.

## T1 — P12: İ/i normallaşdırma · 08.12.2026 07:01 · `ed7acd1`
| | |
|---|---|
| Nəticə | A 88 829 → 93 646 kVt·s (7.8%), ≈11 706 AZN (21 həftəiçi bayram datadan oxunur); B 2 679 → 8 076 kVt·s |
| Qızıl nüsxə | komanda təsdiqi ilə yeniləndi; FƏRQ YOX |
| Testlər | 30/30; test_02 WH R² həddi 0.94 → 0.90 (təsdiqlə) |
| Açıq risk | Telegram tokeni boşdur (client_errors.log, 08.12 04:38:35) |

## T2 — Dürüstlük: status + demo bazası · 08.12.2026 07:18 · `8bca9eb`
| | |
|---|---|
| Status | "təsdiqləndi" yalnız tədbir tarixi + icraçı olanda; qalanı "normallaşdı (ölçülüb)". Qızıl mühitdə A: 7 epizoddan 5-də sayğac normala qayıtdı · 1-i tədbirlə təsdiqli; B: 2/2 · 0 |
| Qənaət bölgüsü | A: tədbirlə təsdiqlənmiş 11 828.4 kVt·s (1 478.5 AZN) + özü normallaşan 57 266.0 (7 158.3 AZN) = köhnə cəm 69 094.4 ✓; B: 0 + 12 027.6 |
| İnsident | yeni "İcraçı" sahəsi (`inc-actor-<№>`), avtomatik "Baş analitik" silindi (app.js, server.py), boş icraçı + fixed → ipucu; Telegram → "Telegram: <istifadəçi>" |
| Demo bazası | `scripts/demo_hazirla.py` + `DEMO_HAZIRLA.bat` — müvəqqəti surətdə sınandı: A №3, №4 təsdiqləndi, audit-də 2 hadisə. Real baza hələ toxunulmayıb (ən sonda) |
| Qızıl nüsxə | avtomatik yeniləndi — 12 mətn fərqi (status + akt mətni), 35 yeni açar (`*_acts`, `verified_savings_*`, `normalized_*`, `with_intervention`); rəqəm fərqi 0. Testlər 31/31; test_08 artıq müvəqqəti bazada işləyir |

Açıq risklər: demo bazası server bağlı olanda qurulmalıdır (skript yoxlayır); `.env` tokeni boşdur.

## T3 — UI düzəlişləri · 08.12.2026 07:21 · `4b92a46`
| | |
|---|---|
| Naviqasiya | bölmə dəyişəndə səhifə yuxarıdan açılır; "İş sifarişinə keç" sətrə sürüşdürür; rels ipucu klikdən sonra gizlənir |
| İnsident | statuslar ingiliscə mötərizəsiz; tarix GG.AA.İİİİ (mətn sahəsi, API ISO qalır, yanlış tarixdə xəbərdarlıq); audit jurnalı: "Status dəyişdi", "Canlı sınaq", tarixlər GG.AA.İİİİ (P9 da həll olunur) |
| M&V / Pareto | "Tədbir işlədimi?" — hər sətrin sonunda "əvvəl → sonra kVt·s/gün · −N%" + status; Pareto mesajı həmişə ilk 3 problem |
| Digər | rəsmi cədvəlin altında yuvarlaqlaşdırma qeydi; təkrar kodlu tapıntılarda "təkrarlanıb" (İş Masası və Forensika) |
| Yoxlama | qızıl nüsxə FƏRQ YOX (backend dəyişməyib); 31/31; `node --check` + tarix funksiyaları node-da sınandı |

Açıq risk: brauzerdə vizual yoxlama bu sessiyada edilməyib (brauzer aləti yoxdur) — Ctrl+F5 ilə bax: M&V sətir sonu mətnləri sağ kənara sığırmı.

## T5 — P10: requests · 08.12.2026 07:23 · bu bölmənin commit-i: "T5: ..."
| | |
|---|---|
| Dəyişiklik | `requirements.txt`: `requests==2.34.2` (.venv versiyası; asılılıqları artıq quraşdırılıb) |
| Sənəd | VEZIYYET: P10 və P9 həll edildi |
| Yoxlama | qızıl nüsxə FƏRQ YOX; 31/31; yoxla.py "paket requests: 2.34.2" |
