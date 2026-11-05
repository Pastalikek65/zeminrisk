"""Earthquake Scenario Catalog.

Provides peer-reviewed historical seismic events and benchmark design scenarios
for Turkey (Kahramanmaraş-Hatay 2023, Marmara, Bingöl-Yedisu).
"""

from typing import Literal

from pydantic import BaseModel


class DetailedScenario(BaseModel):
    id: str
    name: str
    short_name: str
    magnitude: float
    depth_km: float
    epicenter: list[float]  # [lon, lat]
    fault_mechanism: Literal["strike-slip", "normal", "reverse"]
    fault_name: str
    date_str: str
    description: str
    max_recorded_pga_g: float
    max_recorded_pgv_cms: float
    afad_station_highlight: str
    significance_notes: str


SCENARIO_CATALOG: list[DetailedScenario] = [
    DetailedScenario(
        id="pazarcik-2023",
        name="6 Şubat 2023 Pazarcık Depremi (Mw 7.8)",
        short_name="Pazarcık Mw 7.8",
        magnitude=7.8,
        depth_km=8.6,
        epicenter=[37.043, 37.288],
        fault_mechanism="strike-slip",
        fault_name="Doğu Anadolu Fay Zonu (DAFZ) - Amanos & Pazarcık Segmentleri",
        date_str="06.02.2023 04:17",
        description=(
            "Doğu Anadolu Fayı üzerinde ~300 km'lik sol-yanal atımlı kırılma; Antakya ve "
            "Asi vadisinde zemin büyütmesi ve şiddetli yıkım."
        ),
        max_recorded_pga_g=1.76,
        max_recorded_pgv_cms=98.98,
        afad_station_highlight="İstasyon 3123 (Hatay Merkez)",
        significance_notes=(
            "Yakın fay etkisi, yönelim darbesi (forward directivity) ve Asi nehri alüvyon "
            "tabakasında derin rezonans."
        ),
    ),
    DetailedScenario(
        id="elbistan-2023",
        name="6 Şubat 2023 Elbistan Depremi (Mw 7.6)",
        short_name="Elbistan Mw 7.6",
        magnitude=7.6,
        depth_km=7.0,
        epicenter=[37.203, 38.089],
        fault_mechanism="strike-slip",
        fault_name="Çardak - Sürgü Fayı",
        date_str="06.02.2023 13:24",
        description=(
            "İlk depremden 9 saat sonra gerçekleşen tetiklenmiş ikinci ana şok; süper-kesme "
            "(supershear) yırtılma hızı."
        ),
        max_recorded_pga_g=1.24,
        max_recorded_pgv_cms=72.4,
        afad_station_highlight="İstasyon 4614 (Göksun)",
        significance_notes=(
            "Pazarcık kırılmasından kaynaklanan Coulomb gerilme transferi sonucu Çardak "
            "fayının yırtılması."
        ),
    ),
    DetailedScenario(
        id="defne-2023",
        name="20 Şubat 2023 Defne / Hatay Depremi (Mw 6.4)",
        short_name="Defne Mw 6.4",
        magnitude=6.4,
        depth_km=16.0,
        epicenter=[36.126, 36.084],
        fault_mechanism="strike-slip",
        fault_name="Antakya - Samandağ Fay Zonu",
        date_str="20.02.2023 20:04",
        description=(
            "Hatay il merkezinin doğrudan altında meydana gelen sığ odaklı deprem; önceden "
            "hasar almış binaların son göçmesi."
        ),
        max_recorded_pga_g=0.88,
        max_recorded_pgv_cms=51.2,
        afad_station_highlight="İstasyon 3124 (Hatay Defne)",
        significance_notes="Antakya grabeninin güney sınır fayında gerçekleşen doğrudan deprem.",
    ),
    DetailedScenario(
        id="marmara-future",
        name="Beklenen Büyük Marmara Depremi (Mw 7.5)",
        short_name="Marmara Mw 7.5",
        magnitude=7.5,
        depth_km=10.0,
        epicenter=[28.320, 40.850],
        fault_mechanism="strike-slip",
        fault_name="Kuzey Anadolu Fayı (KAF) - Kumburgaz Sismik Boşluğu",
        date_str="Tasarım / Gelecek Senaryosu",
        description=(
            "1766'dan bu yana kırılmamış Marmara Denizi içi Kumburgaz segmentinin kırılma modeli."
        ),
        max_recorded_pga_g=0.92,
        max_recorded_pgv_cms=68.5,
        afad_station_highlight="Simüle Edilmiş Marmara İstasyon Ağı",
        significance_notes=(
            "İstanbul kıyı hattı, Bakırköy-Avcılar havzası zemin büyütmesi ve sıvılaşma riski."
        ),
    ),
]


def get_scenario_by_id(scenario_id: str) -> DetailedScenario | None:
    for sc in SCENARIO_CATALOG:
        if sc.id == scenario_id:
            return sc
    return None
