# bina.json — parametrik 3D binanın təsviri

> **Struktur verilsə, bina avtomatik qurulur.** Üç rəqəm (ümumi sahə, mərtəbə sayı, otaq/mərtəbə)
> 0.2 saniyədə tam 3D ofis binasına çevrilir: fasad, mərtəbələr, nüvə, dam və zirzəmidəki avadanlıqla.
> Yeni bina yükləyəndə də eyni şey olur. Model **parametrikdir, real kontur deyil**. Mərtəbə və avadanlıq yükü **simulyasiyadır**.

## Necə qurulur

```
iş mühiti (STORE):  area_m2 · floors · rooms_per_floor
          │
          ▼  voltiz/bina_qur.py  (yalnız Python stdlib, tam təhlil lazım deyil)
   model.glb  +  bina.json        → data/bina_cache/  (gitignore; parametrlər dəyişəndə yenidən qurulur)
          │
          ▼  /api/workspaces/{id}/model.glb · /bina.json · /floor_load
   3D Əkiz bölməsi (three.js): mərtəbələr seçilən gün tipinin 14:00 simulyasiya yükü ilə rənglənir
```

| Giriş | Haradan | A binası | B binası |
|---|---|---|---|
| `area_m2` | iş mühiti | 18 600 | 12 400 |
| `floors` | iş mühiti | 12 | 8 |
| `rooms_per_floor` | iş mühiti | 55 | 40 |
| Nəticə | | 86 × 18 m, 12 mərtəbə, 1.7 MB | 86 × 18 m, 8 mərtəbə, 0.9 MB |

## Sxem

| Sahə | Tip | Məzmun |
|---|---|---|
| `version` | str | Generator versiyası (`bina_qur.GENERATOR_VERSION`); dəyişəndə keş yenilənir |
| `status` | str | "parametrik model — real kontur deyil; … simulyasiyadır" |
| `giris` | obyekt | `name`, `area_m2`, `floors`, `rooms_per_floor`: qurulmanın girişləri |
| `olculer` | obyekt | `forma` (düzbucaqlı / L-forma), `mertebe_sahesi_m2`, `uzunluq_m`, `derinlik_m`, `otaq_eni_m`, `korniz_m`, `hundurluk_m`, `kontur_xz`, `bbox` |
| `fasad` | obyekt | `esas` ("cənub"), `normal` [x,y,z], `giris`: girişin koordinatı (kamera üçün) |
| `mertebeler[]` | siyahı | `floor`, `node` (GLB node adı `mertebe_NN`), `y` [döşəmə, tavan] m, `area_m2`, `rooms`, `systems` (mərtəbəyə paylanan sistemlər) |
| `zonalar[]` | siyahı | twin.py-dəki 4 zona: `wing` adı, `x`, `z` sərhədləri |
| `avadanliq[]` | siyahı | `id` (GLB node adı), `system` (twin açarı), `location`, `role`, `marker` (yükü ayrıca göstərilirmi), `anchor` [x,y,z] |
| `ferziyyeler` | obyekt | Bütün fərziyyələr (aşağıda) |
| `glb_bytes`, `triangles`, `nodes` | | Diaqnostika |

Koordinatlar glTF-dədir: x şərqə, y yuxarı, +z cənuba; metr.

**GLB node-ları:** `fasad`, `dam`, `mertebe_01…NN`, `nuve`, `zirzemi`, və 6 avadanlıq node-u. Avadanlıq node-unun adı `<sistem>__<yer>` formasındadır, `extras.system` isə twin.py açarı ilə eynidir:

| Node | `extras.system` | Yük bölgüsü (`/floor_load`) |
|---|---|---|
| `chiller_vrf__dam` | chiller_vrf | Marker: dam |
| `ahu_vav__dam` | ahu_vav | Marker: mərkəzi AHU, N+1 paydan biri |
| `ahu_vav__mertebeler` | ahu_vav | Hər mərtəbəyə bir pay |
| `boiler_pumps__zirzemi` | boiler_pumps | Marker: zirzəmi |
| `lighting_it__qalxanlar` | lighting_it | Mərtəbələrə bərabər |
| `server_ac__mertebe_01` | server_ac | Tam olaraq 1-ci mərtəbəyə |
| (mərtəbə zonaları) | heaters_plugs | Mərtəbələrə bərabər |

## Fərziyyələr (`ferziyyeler`)

| Fərziyyə | Dəyər |
|---|---|
| Mərtəbə hündürlüyü | 1-ci 4.2 m, digərləri 3.4 m; texniki zirzəmi 3.6 m; parapet 1.1 m |
| Dərinlik | 18 m: iki tərəfli dəhlizli ofis (2 × 6.5 m otaq + 2.4 m dəhliz + 2.6 m divar/şaxta) |
| Mərtəbə sahəsi | Ümumi sahə ÷ mərtəbə sayı, bütün mərtəbələr eyni |
| Forma | Uzunluq/dərinlik ≤ 5 olarsa düzbucaqlı, əks halda iki bərabər qollu L |
| Otaq eni | Uzun fasadların cəmi ÷ otaq/mərtəbə (2.6–6 m), hər otağa bir pəncərə |
| Əsas fasad | Cənub, giriş ortada |
| Avadanlıq yerləri | Çiller/VRF və mərkəzi AHU damda; qazanxana və nasoslar zirzəmidə; mərtəbə AHU/VAV otağı və elektrik qalxanı hər mərtəbədə nüvənin yanında; server otağı 1-ci mərtəbənin qərb ucunda |
| Yük bölgüsü | Yeni əmsal yoxdur: paylanan yüklər mərtəbələrə bərabər, `ahu_vav` N+1 qurğuya bərabər, qalanları öz yerinə. Cəm saxlanılır: mərtəbələr + markerlər = `typical_profiles` (test: `tests/test_bina.py`) |
| `ahu_vav` bölgüsü (`ahu_vav_qurgu_sayi`, `ahu_vav_bolgu`) | N mərtəbə AHU/VAV qurğusu + 1 mərkəzi AHU = N+1 qurğu, hər birinə yükün 1/(N+1) payı (qurğu gücləri eyni fərz edilir). Generator versiyası 3 |

## Nümunə (A binası, qısaldılıb)

```json
{
  "version": "1",
  "status": "parametrik model — real kontur deyil; mərtəbə və avadanlıq yükü simulyasiyadır",
  "giris": {"name": "A binası", "area_m2": 18600.0, "floors": 12, "rooms_per_floor": 55},
  "olculer": {"forma": "düzbucaqlı", "mertebe_sahesi_m2": 1550.0, "uzunluq_m": 86.11, "derinlik_m": 18.0,
              "otaq_eni_m": 3.13, "korniz_m": 41.6, "hundurluk_m": 42.7,
              "kontur_xz": [[-43.06, 9.0], [43.06, 9.0], [43.06, -9.0], [-43.06, -9.0]]},
  "fasad": {"esas": "cənub", "normal": [0, 0, 1], "giris": [0.0, 1.6, 12.0]},
  "mertebeler": [
    {"floor": 1, "node": "mertebe_01", "y": [0.0, 4.2], "area_m2": 1550.0, "rooms": 55,
     "systems": ["lighting_it", "heaters_plugs", "ahu_vav", "server_ac"]},
    {"floor": 2, "node": "mertebe_02", "y": [4.2, 7.6], "area_m2": 1550.0, "rooms": 55,
     "systems": ["lighting_it", "heaters_plugs", "ahu_vav"]}
  ],
  "avadanliq": [
    {"id": "chiller_vrf__dam", "system": "chiller_vrf", "location": "dam", "role": "çiller + VRF", "marker": true},
    {"id": "server_ac__mertebe_01", "system": "server_ac", "location": "1-ci mərtəbə", "role": "server otağı", "marker": false}
  ],
  "ferziyyeler": {"derinlik_m": 18.0, "esas_fasad": "cənub (giriş cənub fasadının ortasında)", "...": "..."}
}
```

Yenidən qurmaq və ya baxmaq üçün:

```
.venv\Scripts\python voltiz/bina_qur.py 18600 12 55      # bina_sinaq.glb yazır (cari qovluğa)
```
