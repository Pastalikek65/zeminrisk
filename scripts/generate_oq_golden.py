"""Generate 1,000-point OpenQuake GMPE golden reference fixture (`oq_gmpe_golden.json`).

Must be executed ONLY with an external OpenQuake oracle environment (e.g. `oq_oracle`)
because `openquake.engine` is AGPL-3.0 and stays strictly outside ZeminRisk's Apache-2.0 runtime.
Produces purely numeric peer-reviewed verification outputs for Rust parity tests.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from openquake.hazardlib import imt
from openquake.hazardlib.gsim.abrahamson_2014 import AbrahamsonEtAl2014
from openquake.hazardlib.gsim.akkar_2014 import AkkarEtAlRjb2014
from openquake.hazardlib.gsim.boore_2014 import BooreEtAl2014
from openquake.hazardlib.gsim.campbell_bozorgnia_2014 import CampbellBozorgnia2014
from openquake.hazardlib.gsim.chiou_youngs_2014 import ChiouYoungs2014
from openquake.hazardlib.gsim.kale_2015 import KaleEtAl2015Turkey
from openquake.hazardlib.gsim.kotha_2020 import KothaEtAl2020Site

TARGET_FIXTURE = (
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "oq_gmpe_golden.json"
)


def main() -> None:
    rng = np.random.default_rng(20230206)
    n = 1000

    # Cover full domain: Mw [4.5..8.0], Rjb [0.1..200], Vs30 [180..1100], 3 mechanisms
    mags = np.round(rng.uniform(4.5, 8.0, n), 3)
    # Log-uniform Rjb over [0.1, 200] so near-field & far-field are densely sampled
    r_jbs = np.round(np.exp(rng.uniform(np.log(0.1), np.log(200.0), n)), 3)
    vs30s = np.round(rng.uniform(180.0, 1100.0, n), 1)
    rakes = rng.choice([0.0, -90.0, 90.0], size=n)
    dips = np.where(rakes == 0.0, rng.uniform(75.0, 90.0, n), rng.uniform(40.0, 75.0, n))
    dips = np.round(dips, 1)
    ztors = np.round(np.where(mags >= 6.8, rng.uniform(0.0, 2.5, n), rng.uniform(0.5, 6.0, n)), 2)
    hypo_depths = np.round(np.clip(ztors + rng.uniform(4.0, 12.0, n), 4.0, 25.0), 2)
    widths = np.round(np.clip(10.0 ** (0.32 * mags - 1.01), 2.0, 35.0), 2)

    # Consistent dipping planar geometry quantities
    hw_sign = rng.choice([-1.0, 1.0], size=n)
    r_xs = np.round(hw_sign * (r_jbs + rng.uniform(0.0, 8.0, n)), 3)
    # For hanging wall, approx r_rup bounded above r_jb and ztor
    r_rups = np.round(np.sqrt(r_jbs**2 + ztors**2 + 0.5), 3)
    r_y0s = np.round(np.where(rng.random(n) < 0.3, rng.uniform(0.0, 20.0, n), 0.0), 3)

    # Basin depths: z1pt0 in meters for ASK14/CY14, z2pt5 in km for CB14
    ln_z1_cal = (-7.15 / 4.0) * np.log((vs30s**4 + 570.94**4) / (1360.0**4 + 570.94**4))
    z1pt0_m = np.round(np.clip(np.exp(ln_z1_cal) * rng.uniform(0.7, 1.4, n), 10.0, 1500.0), 1)
    z2pt5_raw = np.exp(7.089 - 1.144 * np.log(vs30s)) * rng.uniform(0.7, 1.4, n)
    z2pt5_km = np.round(np.clip(z2pt5_raw, 0.1, 8.0), 3)
    vs30measured = rng.choice([True, False], size=n)

    ctx = np.recarray(
        n,
        dtype=[
            ("mag", float),
            ("dip", float),
            ("rake", float),
            ("ztor", float),
            ("hypo_depth", float),
            ("width", float),
            ("vs30", float),
            ("vs30measured", bool),
            ("z1pt0", float),
            ("z2pt5", float),
            ("backarc", bool),
            ("rjb", float),
            ("rrup", float),
            ("rx", float),
            ("ry0", float),
            ("rcdpp", float),
            ("sids", int),
            ("rlz", int),
            ("occurrence_rate", float),
        ],
    )
    ctx["mag"] = mags
    ctx["dip"] = dips
    ctx["rake"] = rakes
    ctx["ztor"] = ztors
    ctx["hypo_depth"] = hypo_depths
    ctx["width"] = widths
    ctx["vs30"] = vs30s
    ctx["vs30measured"] = vs30measured
    ctx["z1pt0"] = z1pt0_m
    ctx["z2pt5"] = z2pt5_km
    ctx["backarc"] = False
    ctx["rjb"] = r_jbs
    ctx["rrup"] = r_rups
    ctx["rx"] = r_xs
    ctx["ry0"] = r_y0s
    ctx["rcdpp"] = 0.0
    ctx["sids"] = np.arange(n, dtype=int)
    ctx["rlz"] = 0
    ctx["occurrence_rate"] = 1.0

    imts = [
        imt.PGA(),
        imt.PGV(),
        imt.SA(0.1),
        imt.SA(0.2),
        imt.SA(0.3),
        imt.SA(0.5),
        imt.SA(1.0),
        imt.SA(2.0),
        imt.SA(3.0),
    ]
    imt_keys = ["PGA", "PGV", "SA_0.1", "SA_0.2", "SA_0.3", "SA_0.5", "SA_1.0", "SA_2.0", "SA_3.0"]

    models: list[tuple[str, Any]] = [
        ("ASB14", AkkarEtAlRjb2014()),
        ("KAAH15", KaleEtAl2015Turkey()),
        ("KWB20", KothaEtAl2020Site()),
        ("ASK14", AbrahamsonEtAl2014()),
        ("BSSA14", BooreEtAl2014()),
        ("CB14", CampbellBozorgnia2014()),
        ("CY14", ChiouYoungs2014()),
    ]

    model_outputs: dict[str, dict[str, dict[str, list[float]]]] = {}
    for model_id, inst in models:
        mean = np.zeros((len(imts), n), dtype=np.float64)
        sig = np.zeros((len(imts), n), dtype=np.float64)
        tau = np.zeros((len(imts), n), dtype=np.float64)
        phi = np.zeros((len(imts), n), dtype=np.float64)
        inst.compute(ctx, imts, mean, sig, tau, phi)

        per_imt: dict[str, dict[str, list[float]]] = {}
        for j, k in enumerate(imt_keys):
            per_imt[k] = {
                "median": [float(x) for x in np.exp(mean[j])],
                "sigma": [float(x) for x in sig[j]],
            }
        model_outputs[model_id] = per_imt

    payload = {
        "n": n,
        "imt_keys": imt_keys,
        "inputs": {
            "mag": mags.tolist(),
            "dip": dips.tolist(),
            "rake": rakes.tolist(),
            "ztor": ztors.tolist(),
            "hypo_depth": hypo_depths.tolist(),
            "width": widths.tolist(),
            "vs30": vs30s.tolist(),
            "vs30measured": vs30measured.tolist(),
            "z1pt0_m": z1pt0_m.tolist(),
            "z2pt5_km": z2pt5_km.tolist(),
            "rjb": r_jbs.tolist(),
            "rrup": r_rups.tolist(),
            "rx": r_xs.tolist(),
            "ry0": r_y0s.tolist(),
        },
        "models": model_outputs,
    }

    TARGET_FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    TARGET_FIXTURE.write_text(json.dumps(payload), encoding="utf-8")
    size_b = TARGET_FIXTURE.stat().st_size
    print(f"Wrote {n}-point OpenQuake golden fixture -> {TARGET_FIXTURE} ({size_b} bytes)")


if __name__ == "__main__":
    main()
