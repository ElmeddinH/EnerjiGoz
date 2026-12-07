# Sual-cavab bankı (münsiflər üçün) — 07.12.2026

Qayda: yalnız aşağıdakı rəqəmlər. Cavab 20–30 saniyə: **cavab → sübut → nə edirik**.
Rəqəmlər: rəsmi cədvəl 7 sətir, **93 964 kVt·saat = 7.8%** (≈11 746 AZN) · qənaət konservativ **49 273** / baza **79 905** / tavan 93 964 kVt·saat/il ·
akt: ölçülə bilən 6-dan 5-i təsdiqləndi · kor test 70 ssenari / 194 anomaliya: 94% tapıldı, 90% ±30%, yanlış sətir 0.10/ssenari · baza model CV(RMSE) 7.4%, NMBE ≈0% (ASHRAE G14: ≤30% / ±10%) ·
37 avtomatik test.

## A. Metod

**1. Niyə neyron şəbəkə / ML yox?**
Anomaliyanı "öyrənməyən" fiziki baza lazımdır: hava + insan sayı + iş rejimi → normal istehlak (ASHRAE Guideline 14, IPMVP). Qara qutu model uzun israfı "normal" kimi öyrənir və səbəbi izah edə bilmir. Kor testdə bu yanaşma 94% tapma, 90%-də kVt·saat ±30% verir. Gradient boosting-i yalnız çarpaz yoxlama kimi saxlayırıq.

**2. Səbəbi necə bilirsiniz?**
Bilmirik — ehtimal edirik, özümüz də belə deyirik. Hər səbəbin datada "barmaq izi" var: temperatur zonası, saat profili, trend (çiller pisləşməsi gündən-günə artır), insan sayı. Hər sətirdə **mühəndis yoxlama siyahısı** var, operator nəticəni düymə ilə təsdiqləyir. Bu təsdiq sistemin dəqiqliyini ölçür.

**3. 11 dekabrdakı yeni datada işləyəcəkmi?**
Bir əmr: `python run.py yeni.xlsx` (≈30 san) → rəsmi cədvəl (≤25 sətir). Hədləri əl ilə yox, kor testlə seçmişik: 70 təsadüfi ssenari, 194 anomaliya. Anomaliyasız datada "anomaliya yoxdur" hökmü verir. Gizli cavablı məşq datasetləri ilə sınamışıq (`scripts/mesq.py`).

**4. Niyə 12–20.08 və 25.08–26.09 iki ayrı sətirdir?**
21–22 avqustda artıq gündə ≈800 kVt·saatdan ≈40-a düşür, 25-də yenidən qalxır. Bunlar iki epizoddur. Bir sətir olsa, birinci epizoddan 2 dəfədən çox uzun olardı.

**5. Həftə sonu niyə il boyu bir sətirdir?**
Eyni həftədə, eyni havada, 2–6 nəfərlə qeyri-iş günü gecəsi iş günü gecəsindən +6.8 kVt yüksəkdir. Bu, 45 həftənin 45-də belədir. Xroniki cədvəl problemidir, epizod deyil.

**6. Avadanlıq bölgüsü dəqiqdirmi?**
Xeyr, simulyasiyadır: alt-sayğacların yalnız illik payı məlumdur. Qrafiklər normal istehlaka (R² 0.93) və illik paylara (±3.5 bənd) kalibrlənib, gecə yükü fiziki hədlərlə bağlanıb. Bu, ölçmə deyil, **yoxlama istiqaməti** verir: "əvvəl qazanxananı yoxla".

## B. Qənaət

**7. 79 905 kVt·saat haradan gəlir?**
Geriyə test: sistem yanvardan işləsəydi, hər sətir üçün xəbərdarlıq israfın görünən günü çıxır, tədbir səbəbə uyğun reaksiya müddətindən sonra görülür. Yalnız ondan sonrakı israf "qarşısı alınmış" sayılır. Konservativ ssenari (reaksiya 2× gec, tədbir 70% effektiv): **49 273**. Pitch-də konservativ rəqəmi deyirik.

**8. "Ölçülmüş" qənaət nədir?**
Qənaət aktı (IPMVP Seçim C): tədbirdən sonrakı günlərdə artıq normal küy diapazonuna qayıdıbsa, akt təsdiqlənir. 2025: ölçülə bilən 6 tapıntının 5-i. Enerji Səmərəliliyi Fondunun "ölçülmüş azalma" tələbi məhz bunu soruşur.

**9. Tarif və CO₂?**
0.125 AZN/kVt·saat (Tarif Şurası, 29.12.2024 №19, qeyri-məişət "digər"); 0.632 kq CO₂/kVt·saat.

## C. Tətbiq, insanlar, təhlükəsizlik

**10. Kim istifadə edir, insan harada daxil olur?**
Xəbərdarlıq məsul şəxsin Telegram-ına gedir. ✅ "düzəldildi" cavabı tədbir tarixini qeyd edir və sistem qənaəti həmin gündən ölçür. Akt özü geri gəlir. İsraf davam edirsə, "tədbir işləmədi" mesajı baş energetikə gedir. ❓ "tapılmadı" dərhal eskalasiya edilir. ↩ "yanlış" oxşar xəbərdarlıqları 14 gün susdurur və operator dəqiqliyi hesablanır.

**11. Dövlət binasında Telegram təhlükəsizdirmi?**
Telegram-a yalnız xülasə gedir: tarix, kVt·saat, səbəb, yoxlama siyahısı. Xam sayğac datası və model bina serverində qalır, analiz internetsiz işləyir. Kanal adapterdir: eyni mesaj korporativ e-poçt, SMS və ya BMS-ə gedə bilər. Nümayiş üçün Telegram seçilib, çünki hamıda var.

**12. İnternet / Telegram işləməsə?**
Analiz və rəsmi cədvəl tam oflayn işləyir. Paneldə eyni üç düymə var, dövrə orada da qapanır. Nümayiş üçün ekran yazısı ehtiyatdadır.

**13. Yanlış həyəcan nə qədərdir?**
Kor testdə ssenari başına 0.10 (anomaliyasız datada 0.42, hamısı kiçik, "orta" etibarlılıq) yanlış sətir. Real istifadədə "yanlış" düyməsi həmin tipi 14 gün susdurur, dəqiqlik sol paneldə görünür.

**14. 100 binaya necə miqyaslanır?**
Yeni sensor tələb etmir: saatlıq sayğac + hava + turniket. Hər bina öz baza modelini öz datasından öyrənir. Növbəti addımlar: BMS/EİS inteqrasiyası, ESCO modeli, 3 fazalı ağıllı sayğac (gərginlik, cos φ, sızma cərəyanı — bunlar kVt·saatda görünmür).

**15. Elektrik itkiləri (gərginlik, reaktiv enerji)?**
kVt·saat sayğacında görünmür, bunu açıq deyirik. Görünən hissə: sızma və boşda qoşulu avadanlıq sutka boyu sabit yük verir. Bunu "bütün gün" sətri kimi tutur və elektrik yoxlama vərəqi veririk. Qalanı IoT mərhələsidir.

**16. Ən zəif yeriniz nədir?**
(1) Səbəb fərziyyədir, ona görə operator təsdiqi dövrəyə daxildir. (2) Avadanlıq bölgüsü simulyasiyadır. (3) İki problem arasında yalnız 1 normal iş günü olsa, sistem onları ayıra bilmir. Hamısını ölçmüşük və sənədləşdirmişik.
