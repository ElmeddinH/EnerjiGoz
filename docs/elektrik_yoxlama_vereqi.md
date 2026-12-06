# Elektrik yoxlama siyahıları — mühəndis təsdiqi üçün vərəq

Kim: İsmayıl Hüseynli, İlkin Abdurahmanlı (elektrik və elektronika). Son tarix: 9 dekabr, code freeze-dən əvvəl.

Hər tapıntı növü üçün sistem operatora və Telegrama "Nə yoxlamalı" siyahısı göndərir. Bu siyahılar komandanın elektrik-mexanik mühəndisinin səsli şərhlərindən (06.12) və HVAC təcrübəsindən yazılıb. Mühəndis gözü ilə yoxlayın:
- bənd texniki cəhətdən düzgündürmü və real binada yoxlanıla bilərmi?
- ardıcıllıq doğrudurmu (ən ucuz və ən ehtimallı yoxlama birinci)?
- nə əksikdir (məs. ölçü aləti, təhlükəsizlik qeydi)?

Düzəlişləri "Düzəliş" sütununa yazın. Kodda yeri: `enerjigoz/findings.py` → `CHECK`, naməlum hal üçün `enerjigoz/diagnose.py` → `UNKNOWN`.

| Kod | Tapıntı növü | Sistemin yoxlama siyahısı | Düzgündür? (✓/✗) | Düzəliş / əlavə |
|---|---|---|---|---|
| CONSTANT | Sutka boyu sabit yük (sızma, qoşulu avadanlıq) | 1) Elektrik paneli: yerə sızma cərəyanı, qoruyucu açarın (УЗО/RCD) işləməsi, torpaqlanma; 2) işləməyən, amma qoşulu qalan avadanlıq (nasos, kompressor, motor dolaqlarının qızdırıcısı); 3) son həftədə qoşulan yeni avadanlıq; 4) boyler/su qızdırıcısının taymeri | | |
| CYCLING | Periodik dövriyyə (boyler, kompressor) | 1) Boyler/su qızdırıcısı və çaydanların termostatı və taymeri; 2) kompressorun tez-tez işə düşməsi (təzyiq itkisi); 3) iş vaxtından sonra avtomatik söndürmə (ağıllı rozetka) | | |
| UNEXPLAINED | İzahsız sabit artım (iş saatları) | 1) Son həftələrdə qoşulan avadanlıq (server, qızdırıcı, emalatxana avadanlığı); 2) BMS-də əl ilə ötürmə (override) rejimi; 3) panellər üzrə faza cərəyanlarını müqayisə edin — hansı xətt artıb | | |
| LOW_OCC | Az adam, istehlak azalmır | 1) Turniket datası ilə mərtəbə/zona üzrə işıq və HVAC-ın avtomatik azaldılması; 2) boş mərtəbələrdə AHU və VRF cədvəli; 3) məzuniyyət/tədbir günləri üçün BMS təqvimi | | |
| SPIKE | Qısa sıçrayış | 1) Həmin saatlarda işə salınan avadanlıq (sınaq, lift/nasos işə düşməsi); 2) sayğac xətası ehtimalı — ikinci sayğacla tutuşdurun | | |
| EARLY_START | HVAC səhər tezdən erkən işə düşür | 1) BMS-də AHU/çiller/qazanxana start vaxtı; 2) optimal start: xarici temperatura görə 30–90 dəq əvvəl, sabit 05:00 yox; 3) bayram təqvimi | | |
| NIGHT_AC | Kondisioner gecə söndürülmür | 1) Kondisioner/VRF gecə cədvəli; 2) iş saatından sonra mərtəbə üzrə avtomatik söndürmə; 3) server otağı xaricindəki bloklar | | |
| NIGHT_HEAT | Qızdırıcılar gecə qoşulu qalır | 1) Elektrik qızdırıcıları gecə qoşulu qalır — mərtəbə gəzintisi; 2) isitmə cədvəlinin gecə rejimi | | |
| NIGHT_SCHED | İşıq/AHU cədvəli gecə rejiminə keçmir | 1) İşıqlandırma və AHU cədvəli; 2) mühafizə postlarından kənar zonalarda işıqlar | | |
| WEEKEND | Həftə sonu rejimi işləmir | 1) BMS təqvimində qeyri-iş günləri və bayramlar; 2) qazanxana nasosları, AHU, işıqlandırma həftə sonu rejimi | | |
| HEATER | Fərdi elektrik qızdırıcıları | 1) Qazanxananın çıxış temperaturu; 2) şikayət gələn mərtəbələrin radiatorları; 3) fərdi qızdırıcıların sayı | | |
| SIMUL_HC | Eyni vaxtda isitmə və soyutma | 1) AHU-da qızdırıcı və soyuducu klapanların eyni anda açıq olması; 2) isitmə dövrəsini və ya çilleri dayandırın | | |
| CHILLER_DEGRADE | Çiller/VRF səmərəliliyi pisləşir | 1) Kondensatorun təmizlənməsi; 2) freon təzyiqi və sızma; 3) kompressorun cərəyanı | | |
| COOL_SETPOINT | Soyutma setpointi aşağı | 1) Mərkəzi setpointi 24 °C-yə qaytarın; 2) VRF pultlarında əl ilə dəyişiklikləri məhdudlaşdırın | | |
| OVERHEAT | Həddən artıq isitmə | 1) İsitmə əyrisi (xarici temperatura görə su temperaturu); 2) otaq setpointləri ≤21 °C | | |
| UNKNOWN | Səbəb müəyyən edilmədi | Mühəndis yoxlaması: 1) elektrik paneli — yerə sızma cərəyanı, qoruyucu açarın (УЗО/RCD) işləməsi, torpaqlanma; 2) işləməyən, amma qoşulu qalan avadanlıq (nasos, kompressor); 3) son həftədə qoşulan yeni avadanlıq. Yoxlamadan sonra nəticəni qeyd edin: səbəb tapıldı / tapılmadı. | | |

## Ayrıca suallar

1. Fərdi qızdırıcı üçün 2 kVt, split kondisioner üçün 1.5 kVt elektrik gücü götürülüb (fiziki ekvivalent hesabında). Bu dəyərlər Azərbaycan ofis binası üçün realdırmı?
2. Gərginlik qeyri-stabilliyi, reaktiv enerji, faza disbalansı saatlıq kVt·saat datasında görünmür. IoT mərhələsi üçün hansı sayğac lazımdır (model, ölçdüyü: V, I, cos φ, THD, sızma cərəyanı)? Təxmini qiyməti?
3. "Sabit yük" üçün yerində yoxlama ardıcıllığı: əvvəl panel (sızma), yoxsa əvvəl qoşulu avadanlıq? Hansı alətlə (kleşşi-ampermetr, izolyasiya testeri)?
4. Gecə 40 kVt bazanın simulyasiyada bölgüsü: server ≈11 kVt, minimum ventilyasiya ≈21 kVt, qalan digər. Bu bölgü inzibati bina üçün inandırıcıdırmı?
