"""Export published peer-reviewed GMPE numerical coefficient tables into cleanroom Rust.

Run ONLY with the external OpenQuake oracle environment (not a runtime dependency):
    oq_oracle/Scripts/python.exe scripts/export_gmpe_tables.py

Outputs `crates/zemin-core/src/gmpe_tables.rs` containing static numeric arrays and
literature citations (no OpenQuake runtime dependency or AGPL code).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openquake.hazardlib.gsim.abrahamson_2014 import AbrahamsonEtAl2014
from openquake.hazardlib.gsim.akkar_2014 import AkkarEtAlRjb2014
from openquake.hazardlib.gsim.boore_2014 import BooreEtAl2014
from openquake.hazardlib.gsim.campbell_bozorgnia_2014 import CampbellBozorgnia2014
from openquake.hazardlib.gsim.chiou_youngs_2014 import ChiouYoungs2014
from openquake.hazardlib.gsim.kale_2015 import KaleEtAl2015Turkey
from openquake.hazardlib.gsim.kotha_2020 import KothaEtAl2020Site

OUT_RS = Path(__file__).resolve().parents[1] / "crates" / "zemin-core" / "src" / "gmpe_tables.rs"


def _fmt_f64(v: Any) -> str:
    f = float(v)
    if f == 0.0:
        return "0.0"
    return f"{f:.10g}" if "." in f"{f:.10g}" or "e" in f"{f:.10g}" else f"{f:.10g}.0"


def _emit_struct_and_data(
    struct_name: str,
    prefix: str,
    coeffs_obj: Any,
    fields: list[str],
    skip_imts: set[str] | None = None,
) -> list[str]:
    skip = skip_imts or set()
    raw = coeffs_obj.to_dict()

    sa_rows: list[tuple[float, dict[str, Any]]] = []
    pga_row: dict[str, Any] | None = None
    pgv_row: dict[str, Any] | None = None

    for k, row in raw.items():
        ks = str(k).strip()
        if ks in skip:
            continue
        if ks == "PGA":
            pga_row = row
        elif ks == "PGV":
            pgv_row = row
        elif ks.startswith("SA(") and ks.endswith(")"):
            t_val = float(ks[3:-1])
            sa_rows.append((t_val, row))

    sa_rows.sort(key=lambda x: x[0])
    assert pga_row is not None, f"{struct_name} missing PGA"

    lines: list[str] = []
    lines.append("#[derive(Debug, Clone, Copy)]")
    lines.append(f"pub struct {struct_name} {{")
    lines.append("    pub period_sec: f64,")
    for col in fields:
        rust_col = col.lower()
        lines.append(f"    pub {rust_col}: f64,")
    lines.append("}")
    lines.append("")

    def format_instance(period: float, row: dict[str, Any]) -> str:
        vals = [f"period_sec: {_fmt_f64(period)}"]
        for col in fields:
            vals.append(f"{col.lower()}: {_fmt_f64(row[col])}")
        return f"{struct_name} {{ " + ", ".join(vals) + " }"

    lines.append(f"pub const {prefix}_PGA: {struct_name} = {format_instance(0.0, pga_row)};")
    if pgv_row is not None:
        lines.append(f"pub const {prefix}_PGV: {struct_name} = {format_instance(-1.0, pgv_row)};")
    lines.append("")
    lines.append(f"pub const {prefix}_SA: &[{struct_name}] = &[")
    for t_val, row in sa_rows:
        lines.append(f"    {format_instance(t_val, row)},")
    lines.append("];")
    lines.append("")
    return lines


def main() -> None:
    out: list[str] = [
        "// Copyright 2026 ZeminRisk Contributors (Apache-2.0)",
        "// Auto-generated static peer-reviewed GMPE regression coefficient tables.",
        "//",
        "// Sources:",
        "// - ASB14: Akkar, Sandikkaya & Bommer (2014), Bull. Earthq. Eng. 12:359-387.",
        "// - KAAH15: Kale, Akkar, Ansari & Hamzehloo (2015), BSSA 105(2A):963-980.",
        "// - KWB20: Kotha, Weatherill, Bindi & Cotton (2020), Bull. Earthq. Eng. 18:4091-4125.",
        "// - ASK14: Abrahamson, Silva & Kamai (2014), Earthquake Spectra 30(3):1025-1055.",
        (
            "// - BSSA14: Boore, Stewart, Seyhan & Atkinson (2014),"
            " Earthquake Spectra 30(3):1057-1085."
        ),
        "// - CB14: Campbell & Bozorgnia (2014), Earthquake Spectra 30(3):1087-1115.",
        "// - CY14: Chiou & Youngs (2014), Earthquake Spectra 30(3):1117-1153.",
        "",
        "#![allow(clippy::excessive_precision)]",
        "",
    ]

    specs: list[tuple[str, str, Any, set[str]]] = [
        ("Asb14Coeffs", "ASB14", AkkarEtAlRjb2014.COEFFS, set()),
        ("Kaah15Coeffs", "KAAH15", KaleEtAl2015Turkey.COEFFS, set()),
        ("Kwb20Coeffs", "KWB20", KothaEtAl2020Site.COEFFS, set()),
        ("Ask14Coeffs", "ASK14", AbrahamsonEtAl2014.COEFFS, set()),
        ("Bssa14Coeffs", "BSSA14", BooreEtAl2014.COEFFS, set()),
        ("Cb14Coeffs", "CB14", CampbellBozorgnia2014.COEFFS, {"CAV", "IA"}),
        ("Cy14Coeffs", "CY14", ChiouYoungs2014.COEFFS, set()),
    ]

    for struct_name, prefix, coeffs_obj, skip in specs:
        d = coeffs_obj.to_dict()
        cols = list(next(iter(d.values())).keys())
        out.extend(_emit_struct_and_data(struct_name, prefix, coeffs_obj, cols, skip))

    OUT_RS.write_text("\n".join(out), encoding="utf-8")
    print(f"Generated {OUT_RS} ({OUT_RS.stat().st_size} bytes, {len(out)} lines)")


if __name__ == "__main__":
    main()
