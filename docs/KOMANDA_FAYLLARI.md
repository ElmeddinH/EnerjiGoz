# Komanda faylları — müqavilə (T13-4)

Komanda yoldaşlarının araşdırması Voltİz-ə **kod dəyişmədən** fayl kimi qoşulur.
Bütün fayllar **opsionaldır**. Fayl yoxdursa və ya boşdursa UI "komanda faylı gözlənilir" yazır və heç nə uydurmur.
Qüsurlu sətir rədd edilir, xəbərdarlıq UI-da (3D → "Sensor planı və komanda faylları") və `logs/server.log`-da görünür; server çökmür.

Oxuyucu: `voltiz/komanda.py` · API: `GET /api/workspaces/{id}/komanda`, `GET /api/workspaces/{id}/tovsiye`.
Faylı dəyişəndən sonra brauzerdə səhifəni yeniləmək kifayətdir (server restart lazım deyil).

T17 (09.12): repoda komandanın G1–G6 faylları var (`voltiz-data-G1-G6.zip`). Aşağıdakı nümunələrdə rəqəm yoxdur — dəyərləri komanda mənbəsi ilə yazır.

| Fayl | Nə üçün | UI-da harada |
|---|---|---|
| `data/norma/cihaz_normalari.csv` | Avadanlıq qrupunun normativ göstəricisi | 3D → avadanlığa klik → "Bu rəqəm necə alındı?": `Simulyasiya: X · Norma: Y (mənbə) · Fərq: Z%` (nişan **norma**) |
| `data/norma/sensorlar.csv` | Otaq/zona səviyyəsi üçün sensor planı | 3D → "Sensor planı və komanda faylları" (yalnız bu binanın tapıntı kodları) |
| `data/kalibrasiya/ferziyye.json` | What-if diapazonları (balans nöqtəsi, iş qrafiki) | 3D → komanda faylları statusu; T13-5 what-if kartı |
| `data/tovsiye/katalog.json` | İşçi üçün tövsiyə mətni | Forensika → "İşçi üçün tövsiyə kartı" (kimə, nə vaxt, ilk addım; "ətraflı"da qalanı); 3D hadisə lentində "Tövsiyə" |
| `data/qaz/qaz_parametrleri.json` | F3-mini: qaz tarifi, qazanxana η, kVt·s/m³ + mənbələr | Forensika → HEATER kartı "Qazla müqayisə" (`VOLTIZ_QAZ=0` söndürür) |

## 1. `data/norma/cihaz_normalari.csv`
Ayırıcı `,` və ya `;`, onluq vergül qəbul olunur, UTF-8.

| Sütun | Məcburi | Qayda |
|---|---|---|
| `sistem_key` | bəli | `chiller_vrf`, `ahu_vav`, `boiler_pumps`, `heaters_plugs`, `lighting_it`, `server_ac` |
| `gosterici` | bəli | simulyasiyanın hesabladığı: `illik_kvts`, `illik_kvts_m2`, `orta_vt_m2`, `pik_kvt`. Başqa göstərici göstərilir, amma müqayisə olunmur (xəbərdarlıq) |
| `norma_deyeri` | yox | rəqəm; **boş** → UI "norma tapılmadı" (0 deyil, müqayisə yoxdur); rəqəm olmayan dəyər → sətir rədd edilir |
| `vahid` | yox | mətn (məs. `kVt·s/m²`) |
| `menbe` | **bəli** | boşdursa sətir **rədd edilir** |
| `qeyd` | yox | mətn |

Format nümunəsi (rəqəmsiz):
```
sistem_key,gosterici,norma_deyeri,vahid,menbe,qeyd
chiller_vrf,illik_kvts_m2,<dəyər>,kVt·s/m²,<standart və ya sənəd, bənd>,<qeyd>
```
Simulyasiya dəyəri: `illik_kvts` = faktiki illik × alt-sayğac payı; `illik_kvts_m2` = bu ÷ sahə; `orta_vt_m2` = bu × 1000 ÷ 8760; `pik_kvt` = baza modeli × pay, saatlıq maksimum.
Fərq % = (simulyasiya − norma) ÷ norma × 100.

T17-2 "Norma ilə müqayisə" paneli (3D bölməsi): yalnız `illik_kvts_m2`; `ahu_vav` norması `ahu_vav + boiler_pumps` cəmi ilə müqayisə olunur (ECON 19-da fan + nasos + idarəetmə birlikdədir). `orta_vt_m2` sətirləri illiyə çevrilmir — yalnız mətnlə. Səviyyə (`yaxşı təcrübə` / `tipik` / `normativ maksimum`) `qeyd`-in ilk sözündən götürülür.

## 2. `data/norma/sensorlar.csv`

| Sütun | Məcburi | Qayda |
|---|---|---|
| `israf_kodu` | bəli | tapıntı kodu (`WEEKEND`, `CHILLER_DEGRADE`, …; siyahı — `voltiz/forensics.py → FAULT_CATALOG`). Kataloqda yoxdursa xəbərdarlıq, sətir qalır |
| `sensor` | bəli | sensorun adı |
| `olcdu` | yox | nəyi ölçür |
| `yerlesme` | yox | harada qoyulur |
| `texmini_qiymet_azn` | yox | rəqəm → kartda "≈ X AZN (vahid qiymət, quraşdırmasız, AMB 09.12.2026)"; boş → "mövcud BMS nöqtəsi" |
| `menbe` | **bəli** | boşdursa sətir rədd edilir |

```
israf_kodu,sensor,olcdu,yerlesme,texmini_qiymet_azn,menbe
CHILLER_DEGRADE,<sensor>,<nəyi ölçür>,<harada>,<qiymət>,<təklif / kataloq>
```

## 3. `data/kalibrasiya/ferziyye.json`
```json
{
  "menbe": "<sənəd və ya ölçmə>",
  "soyutma_setpoint_c": {"min": <−°C>, "max": <+°C>},
  "isitme_setpoint_c":  {"min": <−°C>, "max": <+°C>},
  "is_qrafiki_saat":    {"min": <−saat>, "max": <+saat>}
}
```
T16-3: `*_setpoint_c` açar adları uyğunluq üçün qalır, amma mənası modelin **xarici temperatur üzrə balans nöqtəsinin** (Tc/Th) sürüşməsidir — termostat setpointi deyil; termostatın təsiri üçün daxili temperatur sensoru lazımdır.
Hər açar opsionaldır; `{"min", "max"}` olmalıdır (min ≤ max), yoxsa açar nəzərə alınmır. `menbe` boşdursa heç bir diapazon istifadə olunmur.
JSON oxunmursa status "qüsurlu", server çökmür.

## 4. `data/tovsiye/katalog.json` (T13-3)
```json
{
  "CHILLER_DEGRADE": {
    "kime": "<vəzifə>",
    "ne_etmeli": ["<addım 1>", "<addım 2>"],
    "ne_vaxt": "<müddət>",
    "nece_yoxlanir": "<yoxlama üsulu>",
    "menbe": "<mənbə>"
  }
}
```
Repodakı şablon mövcud Voltİz kataloqundan köçürülüb (`kime` = məsul, `ne_etmeli` = yoxlama siyahısı), `ne_vaxt`, `nece_yoxlanir`, `menbe` boşdur — yeni rəqəm yazılmayıb.
`menbe` boş olduqca UI mənbəni "şablon (mənbə gözlənilir)" kimi göstərir. Boş sahə üçün Voltİz kataloqu işlənir
(`ne_vaxt` — kataloqdakı reaksiya müddəti, `nece_yoxlanir` — M&V: tədbir tarixi + icraçı → sayğacın normala qayıtması).
Kartdakı gözlənilən qənaət həmişə M&V-dən gəlir (ehtiyatlı–gözlənilən ssenari, `episode_breakdown`) — faylda yazılmır.

## 5. `data/qaz/qaz_parametrleri.json` (F3-mini)
```json
{"qaz_tarifi_azn_m3": <AZN/m³>, "tarif_menbe": "<qərar, bənd>",
 "qazanxana_seb_eff": {"tipik": <η>, ...}, "seb_menbe": "<mənbə>",
 "qaz_kvts_per_m3": <kVt·s/m³>, "kvts_menbe": "<mənbə>",
 "co2_kq_per_m3": <kq/m³>, "co2_menbe": "<mənbə>"}
```
Yalnız HEATER kartında: qazanxana istiliyi = tarif ÷ (η × kVt·s/m³); xalis qənaət alt = X·(elektrik tarifi − qazanxana istiliyi), üst = X·elektrik tarifi (X = tapıntının israfı, kVt·s). İsitmə nasoslarının elektrik kVt·s-i qaza çevrilmir. Mənbə sahələrindən biri boşdursa status "qüsurlu", kart göstərilmir.

## Statuslar
| Status | Məna |
|---|---|
| `gozlenilir` | fayl yoxdur və ya yalnız başlıq var |
| `oxundu` | ən azı bir etibarlı sətir |
| `sablon` | (katalog) sətirlər var, amma heç birində `menbe` yoxdur |
| `xeta` | fayl var, amma heç bir etibarlı sətir yoxdur və ya oxunmur — `warnings`-ə bax |
