"""Geotechnical Boreholes, SPT-N Profiles, and Subsurface Stratigraphy Engine.

Maintains calibrated borehole logs across Antakya and evaluates layer-by-layer
liquefaction safety factors (FS_liq) and Iwasaki (1982) LPI indices.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field


class SoilLayer(BaseModel):
    depth_top_m: float
    depth_bottom_m: float
    soil_type: str
    soil_symbol: str
    spt_n60: int
    vs_ms: float
    unit_weight_kn_m3: float
    is_saturated: bool
    is_liquefiable: bool
    fs_liq: float = Field(description="Safety factor against liquefaction under scenario PGA")


class BoreholeLog(BaseModel):
    id: str
    name: str
    location_desc: str
    lat: float
    lon: float
    elevation_m: float
    groundwater_table_m: float
    total_depth_m: float
    tbdy_site_class: Literal["ZA", "ZB", "ZC", "ZD", "ZE"]
    vs30_ms: float
    lpi_score: float
    lpi_hazard_category: str
    layers: list[SoilLayer]


def compute_layer_fs_liq(
    depth_m: float,
    spt_n60: int,
    is_saturated: bool,
    soil_symbol: str,
    pga_g: float = 1.05,
    magnitude: float = 7.8,
) -> float:
    """Calculate liquefaction safety factor FS = CRR / CSR * MSF for a soil depth."""
    if not is_saturated or soil_symbol in ("CL", "CH", "GP", "ROCK") or spt_n60 >= 30:
        return 3.0

    gamma_tot = 18.5
    gamma_water = 9.81
    sigma_v0 = gamma_tot * depth_m
    u0 = max(0.0, gamma_water * (depth_m - 1.5))
    sigma_v0_eff = max(5.0, sigma_v0 - u0)

    if depth_m <= 9.15:
        rd = 1.0 - 0.00765 * depth_m
    elif depth_m <= 23.0:
        rd = 1.174 - 0.0267 * depth_m
    else:
        rd = 0.744 - 0.008 * depth_m

    csr = 0.65 * pga_g * (sigma_v0 / sigma_v0_eff) * rd
    cn = min(1.7, (100.0 / sigma_v0_eff) ** 0.5)
    n1_60 = spt_n60 * cn

    if n1_60 < 30:
        term1 = 1.0 / (34.0 - n1_60)
        term2 = n1_60 / 135.0
        term3 = 50.0 / ((10.0 * n1_60 + 45.0) ** 2)
        crr_75 = term1 + term2 + term3 - (1.0 / 200.0)
    else:
        crr_75 = 2.0

    msf = float((10.0**2.24) / (magnitude**2.56))
    fs = float((crr_75 / max(0.01, csr)) * msf)
    return float(round(max(0.1, min(3.0, fs)), 2))


RawLayerTuple = tuple[float, float, str, str, int, float, float, bool]

BOREHOLES_RAW: list[dict[str, Any]] = [
    {
        "id": "SK-01",
        "name": "Sondaj SK-01 (Asi Taşkın Yatağı / Sümerler)",
        "location_desc": "Cumhuriyet Meydanı & Asi Nehri sahil koridoru",
        "lat": 36.2025,
        "lon": 36.1595,
        "elevation_m": 84.0,
        "gwl_m": 1.2,
        "layers_raw": [
            (0.0, 2.0, "Nebati Toprak & Yüzeysel Dolgu", "ML", 8, 160.0, 17.5, False),
            (2.0, 6.0, "Yumuşak Siltli Kil", "CL", 5, 140.0, 18.0, True),
            (6.0, 14.0, "Gevşek Suya Doygun İnce Kum", "SP", 5, 130.0, 19.0, True),
            (14.0, 22.0, "Orta Sıkı Çakıllı Kum", "SW", 14, 210.0, 19.5, True),
            (22.0, 30.0, "Sıkı İri Çakıl Tabakası", "GW", 28, 380.0, 20.5, True),
        ],
    },
    {
        "id": "SK-02",
        "name": "Sondaj SK-02 (Cebrail Mahallesi / Rönesans Civarı)",
        "location_desc": "Eski Asi Nehri eski menderes alüvyon yatağı",
        "lat": 36.2110,
        "lon": 36.1540,
        "elevation_m": 86.5,
        "gwl_m": 1.8,
        "layers_raw": [
            (0.0, 1.5, "Dolgu ve Moloz", "ML", 9, 170.0, 17.0, False),
            (1.5, 5.0, "Plastik Kil", "CH", 7, 150.0, 18.2, True),
            (5.0, 15.0, "Gevşek Doygun Kum & Siltli Kum", "SP", 4, 125.0, 18.8, True),
            (15.0, 23.0, "Killi Sıkı Çakıl", "GC", 18, 260.0, 19.8, True),
            (23.0, 30.0, "Kalkerleşmiş Konglomera", "ROCK", 35, 490.0, 21.0, True),
        ],
    },
    {
        "id": "SK-03",
        "name": "Sondaj SK-03 (Atatürk Parkı Sahra Alanı)",
        "location_desc": "Gündüz Caddesi batı yeşil kuşak düzlüğü",
        "lat": 36.2005,
        "lon": 36.1545,
        "elevation_m": 88.0,
        "gwl_m": 2.4,
        "layers_raw": [
            (0.0, 3.0, "Park Toprağı & Alüvyon Silt", "ML", 10, 180.0, 17.5, False),
            (3.0, 9.0, "Orta Plastik Kil", "CL", 11, 195.0, 18.4, True),
            (9.0, 17.0, "Orta Sıkı Kum", "SW", 16, 230.0, 19.2, True),
            (17.0, 30.0, "Sıkı Kumlu Çakıl", "GW", 32, 420.0, 20.8, True),
        ],
    },
    {
        "id": "SK-04",
        "name": "Sondaj SK-04 (Kurtuluş Caddesi & Tarihi Merkez)",
        "location_desc": "Habib-i Neccar eteği tarihi Roma yerleşim aksı",
        "lat": 36.2040,
        "lon": 36.1630,
        "elevation_m": 115.0,
        "gwl_m": 7.5,
        "layers_raw": [
            (0.0, 4.0, "Tarihi Arkeolojik Katman & Harçlı Moloz", "ML", 15, 220.0, 18.0, False),
            (4.0, 11.0, "Sıkı Kireçli Kil", "CL", 20, 280.0, 19.0, False),
            (11.0, 20.0, "Kireçtaşı Bloklu Yamaç Molozu", "GP", 34, 460.0, 21.0, False),
            (20.0, 30.0, "Masif Kireçtaşı Ana Kaya", "ROCK", 50, 780.0, 23.0, False),
        ],
    },
    {
        "id": "SK-05",
        "name": "Sondaj SK-05 (Habib-i Neccar Dağ Yamacı)",
        "location_desc": "Doğu graben kenar fayı yükselen blok",
        "lat": 36.1980,
        "lon": 36.1720,
        "elevation_m": 260.0,
        "gwl_m": 18.0,
        "layers_raw": [
            (0.0, 1.0, "Ayrışmış Kaya & Yüzeysel Döküntü", "GP", 25, 340.0, 19.0, False),
            (1.0, 30.0, "Sağlam Masif Kireçtaşı Ana Kaya", "ROCK", 60, 920.0, 24.0, False),
        ],
    },
    {
        "id": "SK-06",
        "name": "Sondaj SK-06 (Defne / Armutlu Girişi)",
        "location_desc": "Antakya güney graben havzası",
        "lat": 36.1920,
        "lon": 36.1510,
        "elevation_m": 92.0,
        "gwl_m": 2.1,
        "layers_raw": [
            (0.0, 2.5, "Yüzeysel Dolgu", "ML", 8, 160.0, 17.5, False),
            (2.5, 8.0, "Yumuşak Siltli Kil", "CL", 6, 145.0, 18.0, True),
            (8.0, 16.0, "Gevşek Doygun İnce Kum", "SP", 5, 135.0, 18.5, True),
            (16.0, 30.0, "Kumlu Çakıl", "GW", 24, 340.0, 20.0, True),
        ],
    },
]

ISTANBUL_BOREHOLES_RAW: list[dict[str, Any]] = [
    {
        "id": "IST-01",
        "name": "Sondaj IST-01 (Avcılar / Ambarlı Sahil)",
        "location_desc": "Bakırköy-Güngören Formasyonu ve Ambarlı kıyı alüvyonu",
        "lat": 40.9775,
        "lon": 28.7165,
        "elevation_m": 14.0,
        "gwl_m": 1.6,
        "layers_raw": [
            (0.0, 2.5, "Kıyı Dolgu & Silt", "ML", 7, 155.0, 17.5, False),
            (2.5, 7.5, "Yumuşak Küçükçekmece Kili", "CH", 6, 150.0, 18.2, True),
            (7.5, 14.5, "Gevşek Suya Doygun İnce Kum", "SP", 6, 145.0, 18.8, True),
            (14.5, 23.0, "Aşırı Konsolide Marn / Silt", "CL", 19, 250.0, 19.6, True),
            (23.0, 30.0, "Sert Güngören Kireçtaşı-Marn", "ROCK", 42, 520.0, 21.5, True),
        ],
    },
    {
        "id": "IST-02",
        "name": "Sondaj IST-02 (Bakırköy / Ataköy Sahil)",
        "location_desc": "Ataköy Ayamama Deresi eski taşkın yatağı alüvyonu",
        "lat": 40.9765,
        "lon": 28.8690,
        "elevation_m": 9.5,
        "gwl_m": 1.8,
        "layers_raw": [
            (0.0, 2.0, "Kontrolsüz Kentsel Dolgu", "ML", 9, 175.0, 17.8, False),
            (2.0, 6.0, "Siltli Kumlu Kil", "CL", 9, 180.0, 18.4, True),
            (6.0, 13.5, "Doygun Orta Gevşek Kum", "SP", 7, 160.0, 18.9, True),
            (13.5, 22.0, "Orta Sıkı Çakıllı Kum", "SW", 18, 255.0, 19.8, True),
            (22.0, 30.0, "Bakırköy Kireçtaşı", "ROCK", 38, 480.0, 21.2, True),
        ],
    },
    {
        "id": "IST-03",
        "name": "Sondaj IST-03 (Zeytinburnu / Kazlıçeşme)",
        "location_desc": "Marmara sahil dolgu ve Çırpıcı Çayı alüvyon koridoru",
        "lat": 40.9895,
        "lon": 28.9065,
        "elevation_m": 7.0,
        "gwl_m": 1.4,
        "layers_raw": [
            (0.0, 3.0, "Marmara Kıyı Dolgusu", "ML", 8, 165.0, 17.6, True),
            (3.0, 11.0, "Doygun Siltli İnce Kum", "SP", 8, 170.0, 18.7, True),
            (11.0, 20.0, "Killi Sıkı Kum & Çakıl", "SC", 17, 245.0, 19.5, True),
            (20.0, 30.0, "Kireçli Kil & Marn Anakaya", "ROCK", 40, 510.0, 21.4, True),
        ],
    },
    {
        "id": "IST-04",
        "name": "Sondaj IST-04 (Küçükçekmece Göl Havzası)",
        "location_desc": "Küçükçekmece lagün kenarı yumuşak holosen çökeli",
        "lat": 40.9960,
        "lon": 28.7740,
        "elevation_m": 5.5,
        "gwl_m": 1.1,
        "layers_raw": [
            (0.0, 2.0, "Lagün Kenarı Organik Silt", "ML", 4, 130.0, 16.8, True),
            (2.0, 12.0, "Çok Gevşek Doygun İnce Kum", "SP", 4, 125.0, 18.5, True),
            (12.0, 21.0, "Yumuşak Plastik Kil", "CH", 10, 175.0, 18.9, True),
            (21.0, 30.0, "Sert Kiltaşı / Gürpınar Birimi", "CL", 28, 360.0, 20.4, True),
        ],
    },
    {
        "id": "IST-05",
        "name": "Sondaj IST-05 (Maltepe / Dragos Sahil)",
        "location_desc": "Anadolu yakası sahil şeridi ve Paleozoyik geçiş kuşağı",
        "lat": 40.9245,
        "lon": 29.1310,
        "elevation_m": 12.0,
        "gwl_m": 2.8,
        "layers_raw": [
            (0.0, 2.5, "Yüzeysel Dolgu & Bahçe Toprağı", "ML", 11, 195.0, 18.0, False),
            (2.5, 9.0, "Orta Sıkı Siltli Kum", "SW", 14, 235.0, 19.0, True),
            (9.0, 18.0, "Ayrışmış Şeyl / Grovak Zonu", "GC", 26, 350.0, 20.5, True),
            (18.0, 30.0, "Sağlam Trakya Formasyonu Anakaya", "ROCK", 55, 810.0, 23.2, False),
        ],
    },
    {
        "id": "IST-06",
        "name": "Sondaj IST-06 (Tuzla Tersane / Aydınlı)",
        "location_desc": "Doğu Marmara alüvyon yelpazesi ve denizel kum tabakası",
        "lat": 40.8220,
        "lon": 29.2980,
        "elevation_m": 8.0,
        "gwl_m": 2.0,
        "layers_raw": [
            (0.0, 2.0, "Kıyı Dolgusu", "ML", 9, 175.0, 17.9, False),
            (2.0, 10.5, "Gevşek Denizel İnce Kum", "SP", 7, 165.0, 18.8, True),
            (10.5, 19.0, "Sert Killi Çakıl", "GC", 21, 290.0, 20.0, True),
            (19.0, 30.0, "Pelitli Kireçtaşı Anakaya", "ROCK", 48, 690.0, 22.5, False),
        ],
    },
]


def generate_boreholes(pga_g: float = 1.05, region: str = "antakya") -> list[BoreholeLog]:
    """Generate calibrated borehole dataset for Antakya or Istanbul with live FS_liq."""
    reg = region.strip().lower()
    if reg == "istanbul":
        raw_catalog = ISTANBUL_BOREHOLES_RAW
    elif reg == "all":
        raw_catalog = BOREHOLES_RAW + ISTANBUL_BOREHOLES_RAW
    else:
        raw_catalog = BOREHOLES_RAW

    boreholes: list[BoreholeLog] = []

    for b_raw in raw_catalog:
        layers: list[SoilLayer] = []
        sum_di_vsi = 0.0
        lpi_integral = 0.0
        raw_layers: list[RawLayerTuple] = b_raw["layers_raw"]

        for top, bot, stype, sym, n60, vs, gamma, sat in raw_layers:
            thick = bot - top
            mid_z = (top + bot) / 2.0
            fs = compute_layer_fs_liq(mid_z, n60, sat, sym, pga_g=pga_g)
            is_liq = fs < 1.0 and sat

            if mid_z <= 20.0 and is_liq:
                f_z = max(0.0, 1.0 - fs)
                w_z = 10.0 - 0.5 * mid_z
                lpi_integral += f_z * w_z * thick

            sum_di_vsi += thick / vs

            layers.append(
                SoilLayer(
                    depth_top_m=top,
                    depth_bottom_m=bot,
                    soil_type=stype,
                    soil_symbol=sym,
                    spt_n60=n60,
                    vs_ms=vs,
                    unit_weight_kn_m3=gamma,
                    is_saturated=sat,
                    is_liquefiable=is_liq,
                    fs_liq=fs,
                )
            )

        vs30 = round(30.0 / sum_di_vsi, 1)

        site_class: Literal["ZA", "ZB", "ZC", "ZD", "ZE"]
        if vs30 > 760:
            site_class = "ZA"
        elif vs30 > 360:
            site_class = "ZC"
        elif vs30 > 180:
            site_class = "ZD"
        else:
            site_class = "ZE"

        lpi_score = round(lpi_integral, 1)
        if lpi_score > 15:
            lpi_cat = "Çok Yüksek Sıvılaşma Riski (LPI > 15)"
        elif lpi_score > 5:
            lpi_cat = "Yüksek Sıvılaşma Riski (5 < LPI <= 15)"
        else:
            lpi_cat = "Düşük / Sıvılaşma Riski Yok (LPI <= 5)"

        boreholes.append(
            BoreholeLog(
                id=str(b_raw["id"]),
                name=str(b_raw["name"]),
                location_desc=str(b_raw["location_desc"]),
                lat=float(b_raw["lat"]),
                lon=float(b_raw["lon"]),
                elevation_m=float(b_raw["elevation_m"]),
                groundwater_table_m=float(b_raw["gwl_m"]),
                total_depth_m=30.0,
                tbdy_site_class=site_class,
                vs30_ms=vs30,
                lpi_score=lpi_score,
                lpi_hazard_category=lpi_cat,
                layers=layers,
            )
        )

    return boreholes


def get_boreholes_geojson(pga_g: float = 1.05, region: str = "antakya") -> dict[str, Any]:
    """Export boreholes as standard OGC GeoJSON FeatureCollection."""
    bhs = generate_boreholes(pga_g=pga_g, region=region)
    features = []
    for b in bhs:
        features.append(
            {
                "type": "Feature",
                "id": b.id,
                "geometry": {
                    "type": "Point",
                    "coordinates": [b.lon, b.lat],
                },
                "properties": {
                    "borehole_id": b.id,
                    "name": b.name,
                    "location_desc": b.location_desc,
                    "elevation_m": b.elevation_m,
                    "groundwater_table_m": b.groundwater_table_m,
                    "tbdy_site_class": b.tbdy_site_class,
                    "vs30_ms": b.vs30_ms,
                    "lpi_score": b.lpi_score,
                    "lpi_hazard_category": b.lpi_hazard_category,
                    "total_depth_m": b.total_depth_m,
                    "layers_count": len(b.layers),
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "metadata": {"region": region, "total_boreholes": len(bhs), "pga_g": pga_g},
        "features": features,
    }
