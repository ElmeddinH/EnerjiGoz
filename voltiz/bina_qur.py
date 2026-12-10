"""Parametrik ofis binası: building_meta (sahə, mərtəbə, otaq/mərtəbə) → GLB + bina.json.

Yalnız stdlib. Bina REAL KONTUR DEYİL: ölçülər bir neçə açıq fərziyyədən hesablanır
(FERZIYYELER, bina.json-da "ferziyyeler" bölməsi). Avadanlıq yerləri və onlara düşən yük
simulyasiyadır. Fasad üslubu kampus-xerite prototiplərindən götürülüb: divarda həqiqi pəncərə
yuvaları, pilyastrlar, mərtəbə zolaqları, korniz, parapet və örtüklü giriş.

Koordinatlar (glTF): x şərqə, y yuxarı, +z cənuba (əsas fasad və giriş cənubdadır).
Node adları və extras.system dəyərləri twin.py / ingest.CANONICAL_EQUIP açarları ilə eynidir.
"""
from __future__ import annotations

from collections import defaultdict
import json
import math
import re
import struct
from typing import Any

GENERATOR_VERSION = "3"   # dəyişəndə data/bina_cache avtomatik yenilənir

SYSTEMS = ("chiller_vrf", "ahu_vav", "boiler_pumps", "heaters_plugs", "lighting_it", "server_ac")

# ------------------------------------------------------------- fərziyyələr ----
DEPTH = 18.0          # iki tərəfli dəhliz: 2 × 6.5 m otaq + 2.4 m dəhliz + 2.6 m divar/şaxta
GROUND = 4.2          # 1-ci mərtəbənin hündürlüyü
STOREY = 3.4          # digər mərtəbələr
BASEMENT = 3.6        # texniki zirzəmi (mərtəbə sayına daxil deyil)
PARAPET = 1.1
L_RATIO = 5.0         # uzunluq / dərinlik bundan böyükdürsə, L-forma
REVEAL = 0.22

# Node adları: "<sistem>__<yer>"; yük bölgüsü twin.compute_floor_load-da bu cədvələ görə aparılır.
MARKER_NODES = {
    "chiller_vrf__dam": ("chiller_vrf", "dam"),
    "ahu_vav__dam": ("ahu_vav", "dam"),
    "boiler_pumps__zirzemi": ("boiler_pumps", "zirzemi"),
}
FLOOR_EQUIP_NODES = {
    "ahu_vav__mertebeler": ("ahu_vav", "hər mərtəbə"),
    "lighting_it__qalxanlar": ("lighting_it", "hər mərtəbə"),
    "server_ac__mertebe_01": ("server_ac", "1-ci mərtəbə"),
}

YUK_BOLGUSU = {
    "lighting_it": "mərtəbələr arasında sahəyə görə bərabər (mərtəbə sahələri eynidir)",
    "heaters_plugs": "mərtəbələr arasında sahəyə görə bərabər",
    "ahu_vav": "AHU qurğuları arasında bərabər: hər mərtəbədə bir qurğu + damda mərkəzi AHU (N+1 pay)",
    "server_ac": "tam olaraq 1-ci mərtəbədəki server otağına",
    "chiller_vrf": "damdakı çiller/VRF markerinə",
    "boiler_pumps": "zirzəmidəki qazanxana/nasos markerinə",
}

AVADANLIQ_YERLERI = {
    "chiller_vrf": "damda: 2 çiller + VRF xarici blokları",
    "ahu_vav": "damda mərkəzi AHU + hər mərtəbədə nüvənin qərbində AHU/VAV otağı",
    "boiler_pumps": "texniki zirzəmidə: 2 qazan + sirkulyasiya nasosları",
    "lighting_it": "hər mərtəbədə nüvənin şərqində elektrik qalxanı; lift nüvədədir",
    "server_ac": "1-ci mərtəbə, qərb ucu, şimal tərəf (twin.py: 'Qərb & Server/Texniki' zonası)",
    "heaters_plugs": "mərtəbələr üzrə paylanmış (ayrıca marker yoxdur)",
}

# sRGB rəngləri: (rəng, kələkötürlük, metallıq). Voltİz tokenləri və app.js qrafik rəngləri.
PALETTE = {
    "facade": ("#E4E9E1", 0.9, 0),
    "pilaster": ("#F6F8F3", 0.85, 0),
    "trim": ("#FBFCF9", 0.8, 0),
    "plinth": ("#7E8B7C", 0.95, 0),
    "glass": ("#6F8D8E", 0.18, 0.05),
    "frame": ("#1E3327", 0.6, 0.1),
    "canopy": ("#12261A", 0.6, 0.1),
    "accent": ("#CDF26B", 0.5, 0),
    "paving": ("#C7CFC2", 0.95, 0),
    "roof": ("#A9B3A5", 0.95, 0),
    "cap": ("#56645A", 0.8, 0),
    "core": ("#BEC6BA", 0.9, 0),
    "basement": ("#959E90", 0.95, 0),
    "zona": ("#DCE6D8", 0.9, 0),
    "fan": ("#33413A", 0.5, 0.3),
    "server_ac": ("#12261A", 0.5, 0.2),
    "lighting_it": ("#9CCB6A", 0.6, 0),
    "ahu_vav": ("#2A6044", 0.6, 0.1),
    "chiller_vrf": ("#5F7A99", 0.5, 0.3),
    "boiler_pumps": ("#E3B341", 0.55, 0.2),
}
EMISSIVE = {"accent": "#4A5A1E"}


# ------------------------------------------------------------- həndəsə ----

class Mesh:
    """Bir node-un üçbucaqları, materiala görə qruplanmış."""

    def __init__(self) -> None:
        self.parts: dict[str, list] = defaultdict(list)

    def triangle(self, material: str, a, b, c) -> None:
        ux, uy, uz = (b[i] - a[i] for i in range(3))
        vx, vy, vz = (c[i] - a[i] for i in range(3))
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        norm = math.sqrt(nx * nx + ny * ny + nz * nz)
        if norm < 1e-9:
            return
        n = (nx / norm, ny / norm, nz / norm)
        self.parts[material].extend(((a, n), (b, n), (c, n)))

    def quad(self, material: str, a, b, c, d) -> None:
        self.triangle(material, a, b, c)
        self.triangle(material, a, c, d)

    def box(self, material: str, x0, x1, y0, y1, z0, z1, bottom: bool = True, top: bool = True) -> None:
        p = lambda x, y, z: (x, y, z)  # noqa: E731
        self.quad(material, p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1))  # cənub
        self.quad(material, p(x1, y0, z0), p(x0, y0, z0), p(x0, y1, z0), p(x1, y1, z0))  # şimal
        self.quad(material, p(x1, y0, z1), p(x1, y0, z0), p(x1, y1, z0), p(x1, y1, z1))  # şərq
        self.quad(material, p(x0, y0, z0), p(x0, y0, z1), p(x0, y1, z1), p(x0, y1, z0))  # qərb
        if top:
            self.quad(material, p(x0, y1, z1), p(x1, y1, z1), p(x1, y1, z0), p(x0, y1, z0))
        if bottom:
            self.quad(material, p(x0, y0, z0), p(x1, y0, z0), p(x1, y0, z1), p(x0, y0, z1))

    def cylinder(self, material: str, cx, cz, r, y0, y1, seg: int = 12) -> None:
        ring = [(cx + r * math.cos(2 * math.pi * k / seg), cz + r * math.sin(2 * math.pi * k / seg)) for k in range(seg)]
        for k in range(seg):
            (xa, za), (xb, zb) = ring[k], ring[(k + 1) % seg]
            self.quad(material, (xa, y0, za), (xb, y0, zb), (xb, y1, zb), (xa, y1, za))
            self.triangle(material, (cx, y1, cz), (xb, y1, zb), (xa, y1, za))

    def triangle_count(self) -> int:
        return sum(len(v) for v in self.parts.values()) // 3


def _inside(p, poly) -> bool:
    hit = False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            hit = not hit
    return hit


def _plane(origin, tangent, normal):
    """Divar koordinatları: s divar boyunca, h hündürlük, d bayıra çıxıntı."""
    def at(s, h, d=0.0):
        return (origin[0] + tangent[0] * s + normal[0] * d, h, origin[1] + tangent[1] * s + normal[1] * d)
    return at


def _rect(m: Mesh, pl, s0, s1, h0, h1, d, material) -> None:
    m.quad(material, pl(s0, h0, d), pl(s1, h0, d), pl(s1, h1, d), pl(s0, h1, d))


def _relief(m: Mesh, pl, s0, s1, h0, h1, d0, d1, material) -> None:
    """Divardan çıxan blok: pilyastr, zolaq, korniz, altlıq."""
    _rect(m, pl, s0, s1, h0, h1, d1, material)
    m.quad(material, pl(s0, h1, d0), pl(s1, h1, d0), pl(s1, h1, d1), pl(s0, h1, d1))
    m.quad(material, pl(s0, h0, d1), pl(s1, h0, d1), pl(s1, h0, d0), pl(s0, h0, d0))
    m.quad(material, pl(s0, h0, d0), pl(s0, h0, d1), pl(s0, h1, d1), pl(s0, h1, d0))
    m.quad(material, pl(s1, h0, d1), pl(s1, h0, d0), pl(s1, h1, d0), pl(s1, h1, d1))


def _window(m: Mesh, pl, s0, s1, h0, h1, door: bool = False) -> None:
    """Divarda açılmış yuva: yanlar, şüşə, impost, altlıq."""
    for a, b, c, d in (
        (pl(s0, h0, 0), pl(s0, h0, -REVEAL), pl(s0, h1, -REVEAL), pl(s0, h1, 0)),
        (pl(s1, h0, -REVEAL), pl(s1, h0, 0), pl(s1, h1, 0), pl(s1, h1, -REVEAL)),
        (pl(s0, h1, 0), pl(s0, h1, -REVEAL), pl(s1, h1, -REVEAL), pl(s1, h1, 0)),
        (pl(s0, h0, -REVEAL), pl(s0, h0, 0), pl(s1, h0, 0), pl(s1, h0, -REVEAL)),
    ):
        m.quad("facade", a, b, c, d)
    _rect(m, pl, s0, s1, h0, h1, -REVEAL, "glass")
    bar, mid, d = 0.07, (s0 + s1) / 2, -REVEAL + 0.03
    _rect(m, pl, mid - bar / 2, mid + bar / 2, h0, h1, d, "frame")
    transom = h0 + (h1 - h0) * (0.82 if door else 0.7)
    _rect(m, pl, s0, s1, transom - bar / 2, transom + bar / 2, d, "frame")
    if not door:
        _relief(m, pl, s0 - 0.08, s1 + 0.08, h0 - 0.08, h0, 0, 0.09, "trim")


def _wall(m: Mesh, pl, length, h_top, openings) -> None:
    """Həqiqi deşikli divar: pəncərələr dərinlik və kölgə ilə oxunur."""
    xs = sorted({0.0, length, *(o[0] for o in openings), *(o[1] for o in openings)})
    zs = sorted({0.0, h_top, *(o[2] for o in openings), *(o[3] for o in openings)})
    xi = {x: i for i, x in enumerate(xs)}
    zi = {z: j for j, z in enumerate(zs)}
    holes = set()
    for s0, s1, h0, h1, _ in openings:
        for i in range(xi[s0], xi[s1]):
            for j in range(zi[h0], zi[h1]):
                holes.add((i, j))
    for j, (za, zb) in enumerate(zip(zs, zs[1:])):
        run = None
        for i, (xa, xb) in enumerate(zip(xs, xs[1:])):
            if (i, j) not in holes:
                run = (run[0] if run else xa, xb)
            elif run:
                _rect(m, pl, run[0], run[1], za, zb, 0, "facade")
                run = None
        if run:
            _rect(m, pl, run[0], run[1], za, zb, 0, "facade")
    for s0, s1, h0, h1, kind in openings:
        _window(m, pl, s0, s1, h0, h1, door=(kind == "door"))


def _band(m: Mesh, pl, length, h0, h1, d, material, skip=()) -> None:
    # Uclardan çıxıntı qədər uzanır ki, künclərdə qonşu zolaqlarla birləşsin.
    cuts = sorted(skip)
    start = -d
    for a, b in cuts + [(length + d, length + d)]:
        if a - start > 0.02:
            _relief(m, pl, start, a, h0, h1, 0, d, material)
        start = max(start, b)


# --------------------------------------------------------------- bina ----

def floor_levels(floors: int) -> list[tuple[float, float]]:
    """Hər mərtəbənin (döşəmə, tavan) hündürlüyü, m."""
    out = []
    for k in range(1, floors + 1):
        y0 = 0.0 if k == 1 else GROUND + (k - 2) * STOREY
        out.append((y0, y0 + (GROUND if k == 1 else STOREY)))
    return out


def _footprint(plate_m2: float) -> tuple[str, list[tuple[float, float]], list[dict[str, Any]], float]:
    """Kontur (x, z), zona düzbucaqlıları və uzunluq. Cənub fasadı z = +DEPTH/2."""
    length = plate_m2 / DEPTH
    if length / DEPTH <= L_RATIO:
        a = length
        outline = [(-a / 2, DEPTH / 2), (a / 2, DEPTH / 2), (a / 2, -DEPTH / 2), (-a / 2, -DEPTH / 2)]
        rects = [{"x": (-a / 2, a / 2), "z": (-DEPTH / 2, DEPTH / 2), "shared": ()}]
        return "düzbucaqlı", outline, rects, a
    # L-forma: cənub qolu + şərq ucundan şimala qol, iki qol bərabər uzunluqda
    a = (length + DEPTH) / 2
    zn = -DEPTH / 2 - (a - DEPTH)
    outline = [(-a / 2, DEPTH / 2), (a / 2, DEPTH / 2), (a / 2, zn), (a / 2 - DEPTH, zn), (a / 2 - DEPTH, -DEPTH / 2), (-a / 2, -DEPTH / 2)]
    rects = [
        {"x": (-a / 2, a / 2), "z": (-DEPTH / 2, DEPTH / 2), "shared": ("north",)},
        {"x": (a / 2 - DEPTH, a / 2), "z": (zn, -DEPTH / 2), "shared": ("south",)},
    ]
    return "L-forma", outline, rects, a


# ------------------------------------------------- giriş yoxlaması (T34) ----
# Mərtəbə/otaq/sahə datasetdən, metadatadan və ya formadan gəlir — hər dəyər yoxlanır və sıxılır,
# ona görə heç bir girişdə server/JS xətası və ya donma olmur. A/B (18600/12/55, 12400/8/40)
# hədlərin içindədir: dəyişmir, GLB bit-bit eynidir.
FLOORS_RANGE = (1, 60)
ROOMS_PF_RANGE = (1, 120)
AREA_MIN_M2 = 50.0
AREA_MAX_M2 = 200000.0    # ümumi sahə (60 × 10000 m² → 22 MB GLB, brauzer üçün ağır)
PLATE_MAX_M2 = 10000.0     # mərtəbə lövhəsi (test_bina «L»: 40000/4); böyük lövhə GLB-ni şişirdir (1e9 m² → donma)
DEFAULT_PARAMS = {"area_m2": 18600.0, "floors": 12, "rooms_per_floor": 55}
_FIELD_AZ = {"area_m2": "sahə", "floors": "mərtəbə", "rooms_per_floor": "otaq/mərtəbə"}


def parse_number(v: Any) -> float | None:
    """Rəqəm və ya None (boş, mətn, NaN, sonsuz). «18 600», «18600,5», «12 mərtəbə» qəbul olunur."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        s = str(v).strip().replace(" ", "").replace(" ", "").replace(",", ".")
        m = re.match(r"^[-+]?\d+(?:\.\d+)?", s)
        if not m:
            return None
        x = float(m.group(0))
    return x if math.isfinite(x) else None


def _bad(key: str, v: Any, d: float) -> str:
    what = "verilməyib" if v is None or str(v).strip() == "" else f"«{v}» etibarsızdır"
    return f"{_FIELD_AZ[key]} {what} — şərti {d:g} götürüldü"


def sanitize_params(area_m2: Any = None, floors: Any = None, rooms_per_floor: Any = None,
                    rooms_total: Any = None) -> dict[str, Any]:
    """Giriş → {"area_m2", "floors", "rooms_per_floor", "sertli", "qeydler"}.

    Boş/qeyri-rəqəm/≤ 0 → şərti defolt (sertli=True, UI-da «şərti model» etiketi);
    həddən kənar → sıxılır (qeyd yazılır). rooms_total verilib otaq/mərtəbə verilməyibsə,
    otaq/mərtəbə = ⌈otaq cəmi ÷ mərtəbə⌉.
    """
    notes: list[str] = []
    sertli = False
    val: dict[str, float] = {}
    for key, v in (("area_m2", area_m2), ("floors", floors)):
        x = parse_number(v)
        if x is None or x <= 0:
            sertli = True
            x = float(DEFAULT_PARAMS[key])
            notes.append(_bad(key, v, x))
        val[key] = x
    lo, hi = FLOORS_RANGE
    fl = int(round(val["floors"]))
    if not lo <= fl <= hi:
        notes.append(f"mərtəbə {fl} → {min(max(fl, lo), hi)} (hədd {lo}–{hi})")
        fl = min(max(fl, lo), hi)
    x = parse_number(rooms_per_floor)
    tot = parse_number(rooms_total)
    if (x is None or x <= 0) and tot is not None and tot > 0:
        x = float(math.ceil(tot / fl))
        if int(tot) % fl:
            notes.append(f"{int(tot)} otaq {fl} mərtəbəyə bərabər bölünmür — mərtəbəyə {int(x)} götürüldü")
    elif x is None or x <= 0:
        sertli = True
        x = float(DEFAULT_PARAMS["rooms_per_floor"])
        notes.append(_bad("rooms_per_floor", rooms_per_floor, x))
    lo, hi = ROOMS_PF_RANGE
    rpf = max(int(round(x)), 0)
    if not lo <= rpf <= hi:
        notes.append(f"otaq/mərtəbə {rpf} → {min(max(rpf, lo), hi)} (hədd {lo}–{hi})")
        rpf = min(max(rpf, lo), hi)
    area = float(val["area_m2"])
    a_hi = min(PLATE_MAX_M2 * fl, AREA_MAX_M2)
    if not AREA_MIN_M2 <= area <= a_hi:
        new = min(max(area, AREA_MIN_M2), a_hi)
        notes.append(f"sahə {area:g} m² → {new:g} m² (hədd {AREA_MIN_M2:g}–{a_hi:g} m²: mərtəbə lövhəsi ≤ {PLATE_MAX_M2:g}, cəmi ≤ {AREA_MAX_M2:g} m²)")
        area = new
    return {"area_m2": area, "floors": fl, "rooms_per_floor": rpf, "sertli": sertli, "qeydler": notes}


def build(area_m2: float, floors: int, rooms_per_floor: int, name: str = "Bina") -> tuple[bytes, dict[str, Any]]:
    floors = max(1, int(floors))
    rooms_per_floor = max(1, int(rooms_per_floor))
    plate = float(area_m2) / floors
    shape, outline, rects, main_len = _footprint(plate)
    levels = floor_levels(floors)
    eave = levels[-1][1]
    top = eave + PARAPET

    # Otaq eni: uzun fasadlarda hər tərəfdə otaq/mərtəbə ÷ 2 otaq, hər otağa bir pəncərə
    perimeter_long = sum(math.dist(a, b) for a, b in zip(outline, outline[1:] + outline[:1]) if math.dist(a, b) > DEPTH + 0.5)
    room_w = min(6.0, max(2.6, perimeter_long / max(rooms_per_floor, 1)))

    nodes: list[tuple[str, Mesh, dict[str, Any]]] = []
    facade, roof = Mesh(), Mesh()

    entrance_edge = max(range(len(outline)), key=lambda i: (round(outline[i][1], 3) == DEPTH / 2) * 1e6 + math.dist(outline[i], outline[(i + 1) % len(outline)]))
    entrance_point = None
    for idx, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1])):
        length = math.dist(a, b)
        t = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
        n = (t[1], -t[0])
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if _inside((mid[0] + n[0] * 0.1, mid[1] + n[1] * 0.1), outline):
            n = (-n[0], -n[1])
        pl = _plane(a, t, n)
        bays = max(1, round(length / room_w))
        bay = length / bays
        win_w = min(1.9, bay * 0.56)
        door_bays: set[int] = set()
        if idx == entrance_edge:
            c = bays // 2
            door_bays = {c} if bays % 2 else {c - 1, c}
        openings = []
        for i in range(bays):
            cx = bay * (i + 0.5)
            for k, (y0, y1) in enumerate(levels, start=1):
                if k == 1 and i in door_bays:
                    openings.append((bay * i + 0.35, bay * (i + 1) - 0.35, 0.15, y1 - 0.75, "door"))
                elif k == 1:
                    openings.append((cx - win_w / 2, cx + win_w / 2, 0.95, y1 - 0.75, "window"))
                else:
                    openings.append((cx - win_w / 2, cx + win_w / 2, y0 + 0.9, y1 - 0.55, "window"))
        _wall(facade, pl, length, top, openings)
        for i in range(1, bays):
            _relief(facade, pl, bay * i - 0.17, bay * i + 0.17, 0.62, eave - 0.1, 0, 0.15, "pilaster")
        door_span = [(bay * min(door_bays), bay * (max(door_bays) + 1))] if door_bays else []
        _band(facade, pl, length, 0, 0.62, 0.1, "plinth", skip=door_span)
        _band(facade, pl, length, GROUND - 0.08, GROUND + 0.22, 0.09, "trim", skip=[])
        for y0, _ in levels[2:]:
            _band(facade, pl, length, y0 - 0.06, y0 + 0.1, 0.05, "trim")
        _band(facade, pl, length, eave - 0.12, eave + 0.28, 0.24, "trim")
        _band(facade, pl, length, top - 0.12, top, 0.12, "cap")
        # Parapetin daxili üzü və üstü
        _rect(facade, pl, 0, length, eave, top, -0.3, "facade")
        facade.quad("cap", pl(0, top, 0), pl(length, top, 0), pl(length, top, -0.3), pl(0, top, -0.3))
        if door_bays:
            s0, s1 = door_span[0][0] - 0.7, door_span[0][1] + 0.7
            ch = GROUND - 0.55
            _relief(facade, pl, s0, s1, ch, ch + 0.28, 0, 2.6, "canopy")
            _rect(facade, pl, s0, s1, ch, ch + 0.28, 2.61, "accent")
            for s in (s0 + 0.25, s1 - 0.25):
                _relief(facade, pl, s - 0.09, s + 0.09, 0.15, ch, 2.2, 2.38, "canopy")
            _relief(facade, pl, s0, s1, 0, 0.15, 0, 3.2, "paving")
            entrance_point = pl((s0 + s1) / 2, 1.6, 3.0)

    for r in rects:
        (x0, x1), (z0, z1) = r["x"], r["z"]
        roof.quad("roof", (x0, eave + 0.02, z1), (x1, eave + 0.02, z1), (x1, eave + 0.02, z0), (x0, eave + 0.02, z0))
    nodes.append(("fasad", facade, {"obyekt": "fasad", "simulyasiya": False}))
    nodes.append(("dam", roof, {"obyekt": "dam"}))

    # Mərtəbə zonaları: hər mərtəbə bir node, üçün rəngi seçilmiş saatın simulyasiya yükü ilə dəyişir
    inset = 0.45
    for k, (y0, y1) in enumerate(levels, start=1):
        mesh = Mesh()
        for r in rects:
            (x0, x1), (z0, z1) = r["x"], r["z"]
            zs0 = z0 + (0 if "north" in r["shared"] else inset)
            zs1 = z1 - (0 if "south" in r["shared"] else inset)
            mesh.box("zona", x0 + inset, x1 - inset, y0 + 0.08, y1 - 0.42, zs0, zs1)
        systems = ["lighting_it", "heaters_plugs", "ahu_vav"] + (["server_ac"] if k == 1 else [])
        nodes.append((f"mertebe_{k:02d}", mesh, {"floor": k, "y": [round(y0, 2), round(y1, 2)], "systems": systems}))

    # Nüvə (lift + pilləkən), əsas qolun mərkəzində; avadanlıq ölçüləri kiçik binada sıxılır
    cx = 0.0
    sc = min(1.0, (main_len / 2 - 1.0) / 20.0)
    X = lambda off: cx + off * sc  # noqa: E731
    core = Mesh()
    core.box("core", X(-4), X(4), -BASEMENT, eave + 1.6, -3.0, 3.0)
    nodes.append(("nuve", core, {"obyekt": "nüvə: lift və pilləkən"}))

    lighting, ahu_floor = Mesh(), Mesh()
    for y0, _ in levels:
        lighting.box("lighting_it", X(4.15), X(4.75), y0 + 0.1, y0 + 2.1, -0.8, 0.8)
        ahu_floor.box("ahu_vav", X(-7.4), X(-4.3), y0 + 0.1, y0 + 2.3, -1.3, 1.3)
    lighting.box("lighting_it", X(-2.5), X(2.5), eave + 1.6, eave + 3.4, -2.2, 2.2)  # lift maşın otağı
    nodes.append(("lighting_it__qalxanlar", lighting, {"system": "lighting_it", "location": "hər mərtəbə", "role": "elektrik qalxanları, lift"}))
    nodes.append(("ahu_vav__mertebeler", ahu_floor, {"system": "ahu_vav", "location": "hər mərtəbə", "role": "mərtəbə AHU/VAV"}))

    server = Mesh()
    xw = -main_len / 2 + 1.2
    for j in range(6):
        server.box("server_ac", xw + j * 1.05, xw + j * 1.05 + 0.75, 0.1, 2.3, -DEPTH / 2 + 1.4, -DEPTH / 2 + 2.6)
    server.box("server_ac", xw, xw + 2.2, 0.1, 2.0, -DEPTH / 2 + 4.2, -DEPTH / 2 + 5.2)  # dəqiq kondisioner (CRAC)
    nodes.append(("server_ac__mertebe_01", server, {"system": "server_ac", "location": "1-ci mərtəbə", "floor": 1, "role": "server otağı"}))

    chill = Mesh()
    for x0 in (X(8), X(14)):
        chill.box("chiller_vrf", x0, x0 + 5 * sc, eave, eave + 2.4, -4.5, -0.5)
        for f in (0.28, 0.72):
            chill.cylinder("fan", x0 + 5 * sc * f, -2.5, 0.85 * sc, eave + 2.4, eave + 2.6)
    for j in range(4):
        x0 = X(-17) + j * 2.0 * sc
        chill.box("chiller_vrf", x0, x0 + 1.2 * sc, eave, eave + 1.6, 2.6, 3.6)
    nodes.append(("chiller_vrf__dam", chill, {"system": "chiller_vrf", "location": "dam", "role": "çiller + VRF"}))

    ahu_roof = Mesh()
    ahu_roof.box("ahu_vav", X(-14), X(-6), eave, eave + 2.6, -5.5, -2.2)
    ahu_roof.box("ahu_vav", X(-6), X(-4), eave + 0.8, eave + 1.8, -4.2, -3.2)  # kanal nüvəyə
    nodes.append(("ahu_vav__dam", ahu_roof, {"system": "ahu_vav", "location": "dam", "role": "mərkəzi AHU"}))

    base = Mesh()
    base.box("basement", X(-16), X(16), -BASEMENT, -0.02, -DEPTH / 2 + 0.6, DEPTH / 2 - 0.6, top=False)
    nodes.append(("zirzemi", base, {"obyekt": "texniki zirzəmi", "y": [-BASEMENT, 0]}))

    boiler = Mesh()
    for x0 in (X(6), X(10)):
        boiler.box("boiler_pumps", x0, x0 + 3 * sc, -BASEMENT + 0.1, -BASEMENT + 2.3, -4.0, -1.0)
        boiler.cylinder("boiler_pumps", x0 + 1.5 * sc, -1.6, 0.22, -BASEMENT + 2.3, -0.05, seg=8)
    for j in range(4):
        boiler.cylinder("boiler_pumps", X(7) + j * 1.4 * sc, 2.0, 0.35, -BASEMENT + 0.1, -BASEMENT + 0.9, seg=10)
    nodes.append(("boiler_pumps__zirzemi", boiler, {"system": "boiler_pumps", "location": "zirzəmi", "role": "qazanxana + nasoslar"}))

    def anchor(node_name: str) -> list[float]:
        mesh = next(m for nm, m, _ in nodes if nm == node_name)
        pts = [v[0] for verts in mesh.parts.values() for v in verts]
        return [round((min(p[i] for p in pts) + max(p[i] for p in pts)) / 2, 2) for i in range(3)]

    xs_all = [p[0] for p in outline]
    zs_all = [p[1] for p in outline]
    q = (max(xs_all) - min(xs_all)) / 4
    meta = {
        "version": GENERATOR_VERSION,
        "status": "parametrik model — real kontur deyil; mərtəbə və avadanlıq yükü simulyasiyadır",
        "giris": {"name": name, "area_m2": round(float(area_m2), 1), "floors": floors, "rooms_per_floor": rooms_per_floor},
        "olculer": {
            "forma": shape,
            "mertebe_sahesi_m2": round(plate, 1),
            "uzunluq_m": round(main_len, 2),
            "derinlik_m": DEPTH,
            "otaq_eni_m": round(room_w, 2),
            "korniz_m": round(eave, 2),
            "hundurluk_m": round(top, 2),
            "kontur_xz": [[round(x, 2), round(z, 2)] for x, z in outline],
            "bbox": {"x": [round(min(xs_all), 2), round(max(xs_all), 2)], "y": [-BASEMENT, round(eave + 3.4, 2)], "z": [round(min(zs_all), 2), round(max(zs_all), 2)]},
        },
        "fasad": {"esas": "cənub", "normal": [0, 0, 1], "giris": [round(c, 2) for c in entrance_point] if entrance_point else None},
        "mertebeler": [
            {"floor": k, "node": f"mertebe_{k:02d}", "y": [round(y0, 2), round(y1, 2)], "area_m2": round(plate, 1), "rooms": rooms_per_floor,
             "systems": ["lighting_it", "heaters_plugs", "ahu_vav"] + (["server_ac"] if k == 1 else [])}
            for k, (y0, y1) in enumerate(levels, start=1)
        ],
        "zonalar": [
            {"wing": "Qərb & Server/Texniki", "x": [round(min(xs_all), 2), round(min(xs_all) + q, 2)], "z": [-DEPTH / 2, DEPTH / 2]},
            {"wing": "Şimal Fasad", "x": [round(min(xs_all) + q, 2), round(max(xs_all) - q, 2)], "z": [-DEPTH / 2, 0.0]},
            {"wing": "Cənub Fasad", "x": [round(min(xs_all) + q, 2), round(max(xs_all) - q, 2)], "z": [0.0, DEPTH / 2]},
            {"wing": "Şərq Qanad", "x": [round(max(xs_all) - q, 2), round(max(xs_all), 2)], "z": [round(min(zs_all), 2), DEPTH / 2]},
        ],
        "avadanliq": [
            {"id": nm, "system": ex["system"], "location": ex["location"], "role": ex.get("role"), "marker": nm in MARKER_NODES, "anchor": anchor(nm)}
            for nm, _, ex in nodes if "system" in ex
        ],
        "ferziyyeler": {
            "mertebe_hundurluyu_m": {"birinci": GROUND, "diger": STOREY, "zirzemi": BASEMENT, "parapet": PARAPET},
            "derinlik_m": DEPTH,
            "derinlik_izahi": "iki tərəfli dəhlizli ofis: 2 × 6.5 m otaq + 2.4 m dəhliz + 2.6 m divar/şaxta",
            "mertebe_sahesi": "ümumi sahə ÷ mərtəbə sayı; bütün mərtəbələr eyni sahədədir",
            "forma": f"uzunluq / dərinlik ≤ {L_RATIO:g} olarsa düzbucaqlı, əks halda iki bərabər qollu L-forma",
            "otaq_eni": "uzun fasadların cəmi ÷ otaq/mərtəbə (2.6–6 m), hər otağa bir pəncərə",
            "esas_fasad": "cənub (giriş cənub fasadının ortasında)",
            "zirzemi_ve_dam": "texniki zirzəmi və dam mərtəbə sayına daxil deyil",
            "avadanliq_yerleri": AVADANLIQ_YERLERI,
            "yuk_bolgusu": YUK_BOLGUSU,
            "ahu_vav_qurgu_sayi": floors + 1,
            "ahu_vav_bolgu": (f"{floors} mərtəbə AHU/VAV qurğusu + 1 mərkəzi AHU (dam) = {floors + 1} qurğu; "
                              f"ahu_vav yükünün hər qurğuya 1/{floors + 1} payı düşür (qurğu gücləri eyni fərz edilir)"),
        },
    }
    root_extras = {"status": meta["status"], "version": GENERATOR_VERSION, "ferziyyeler_bax": "bina.json → ferziyyeler"}
    glb = _write_glb(nodes, f"Voltİz parametrik bina — {name}", root_extras)
    meta["glb_bytes"] = len(glb)
    meta["triangles"] = sum(m.triangle_count() for _, m, _ in nodes)
    meta["nodes"] = [nm for nm, _, _ in nodes]
    return glb, meta


# ---------------------------------------------------------------- glTF ----

def _linear(hex_code: str) -> list[float]:
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return [round(channel(int(hex_code[i:i + 2], 16)), 4) for i in (1, 3, 5)]


def _write_glb(nodes, root_name: str, root_extras: dict[str, Any]) -> bytes:
    blob = bytearray()
    buffer_views: list[dict] = []
    accessors: list[dict] = []
    materials: list[dict] = []
    material_ids: dict[str, int] = {}
    for name, (hex_code, rough, metal) in PALETTE.items():
        mat = {"name": name, "doubleSided": True, "pbrMetallicRoughness": {
            "baseColorFactor": [*_linear(hex_code), 1], "metallicFactor": metal, "roughnessFactor": rough}}
        if name in EMISSIVE:
            mat["emissiveFactor"] = _linear(EMISSIVE[name])
        material_ids[name] = len(materials)
        materials.append(mat)

    def accessor(data) -> int:
        while len(blob) % 4:
            blob.append(0)
        offset = len(blob)
        blob.extend(struct.pack(f"<{len(data) * 3}f", *(c for p in data for c in p)))
        buffer_views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(blob) - offset, "target": 34962})
        accessors.append({"bufferView": len(buffer_views) - 1, "componentType": 5126, "count": len(data), "type": "VEC3",
                          "min": [min(p[i] for p in data) for i in range(3)], "max": [max(p[i] for p in data) for i in range(3)]})
        return len(accessors) - 1

    gltf_meshes, gltf_nodes = [], [{"name": "bina", "children": [], "extras": root_extras}]
    for name, mesh, extras in nodes:
        prims = []
        for mat in PALETTE:
            verts = mesh.parts.get(mat)
            if verts:
                prims.append({"attributes": {"POSITION": accessor([v[0] for v in verts]), "NORMAL": accessor([v[1] for v in verts])},
                              "material": material_ids[mat], "mode": 4})
        gltf_meshes.append({"name": name, "primitives": prims})
        gltf_nodes[0]["children"].append(len(gltf_nodes))
        gltf_nodes.append({"name": name, "mesh": len(gltf_meshes) - 1, "extras": extras})
    gltf_nodes[0]["extras"]["title"] = root_name

    used = sorted({p["material"] for m in gltf_meshes for p in m["primitives"]})
    remap = {old: new for new, old in enumerate(used)}
    for m in gltf_meshes:
        for p in m["primitives"]:
            p["material"] = remap[p["material"]]
    gltf = {
        "asset": {"version": "2.0", "generator": f"Voltİz bina_qur {GENERATOR_VERSION} (parametrik, real kontur deyil)"},
        "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": gltf_nodes, "meshes": gltf_meshes,
        "materials": [materials[i] for i in used], "accessors": accessors, "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(blob)}],
    }
    json_chunk = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    json_chunk += b" " * (-len(json_chunk) % 4)
    blob += b"\0" * (-len(blob) % 4)
    total = 12 + 8 + len(json_chunk) + 8 + len(blob)
    out = struct.pack("<III", 0x46546C67, 2, total)
    out += struct.pack("<I4s", len(json_chunk), b"JSON") + json_chunk
    out += struct.pack("<I4s", len(blob), b"BIN\0") + bytes(blob)
    return out


def read_glb_json(glb: bytes) -> dict[str, Any]:
    """GLB-nin JSON chunk-unu oxu (testlər və diaqnostika üçün)."""
    magic, version, total = struct.unpack_from("<III", glb, 0)
    if magic != 0x46546C67 or version != 2 or total != len(glb):
        raise ValueError("GLB başlığı yanlışdır")
    length, kind = struct.unpack_from("<I4s", glb, 12)
    if kind != b"JSON":
        raise ValueError("Birinci chunk JSON deyil")
    return json.loads(glb[20:20 + length].decode("utf-8"))


if __name__ == "__main__":
    import sys
    from pathlib import Path
    import time

    args = [float(a) for a in sys.argv[1:4]] or [18600.0, 12, 55]
    t0 = time.perf_counter()
    glb_bytes, info = build(args[0], int(args[1]), int(args[2]), "Sınaq")
    out = Path("bina_sinaq.glb")
    out.write_bytes(glb_bytes)
    print(f"{out}: {len(glb_bytes):,} bayt, {info['triangles']:,} üçbucaq, {info['olculer']['forma']}, "
          f"{info['olculer']['uzunluq_m']} × {info['olculer']['derinlik_m']} m, {time.perf_counter() - t0:.2f} san")
