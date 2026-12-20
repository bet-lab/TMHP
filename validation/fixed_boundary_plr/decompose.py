"""Why the fixed-boundary COP moves with load: the running cycle of the shipped compressor.

For every case of the fixed-boundary sweep the model is solved on its running
cycle (``CYCLE_SETTINGS``: no on-off averaging, no frost) with the shipped
maps (``tmhp.compressor_efficiency``), variant ``current``. Rows at the
compressor speed floor are kept and flagged as in ``sweep.py``.

Until #274 the same model was also solved with the three efficiencies frozen
at their PLR = 1 values (``hx_only``: what the heat exchangers alone do) and
with the frozen v2026-09-15b correlations (``previous``, ``previous_hx``).
Since #274 a model takes no efficiencies of its own, only scale factors on the
default maps, so those variants cannot be built; their last results are in the
history before that change.

Output: ``validation/data/fixed_boundary_plr/decomposition.csv`` with a
``variant`` column, in the layout of ``sweep.py`` so ``shape_metrics.py``
reads it unchanged.

Run::

    uv run python3 -m validation.fixed_boundary_plr.decompose
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from tmhp import AirSourceHeatPump, AirSourceHeatPumpBoiler
from tmhp.compressor_efficiency import COEFFICIENT_VERSION
from validation.fixed_boundary_plr.sweep import (
    ASHP_CASES,
    ASHPB_CASES,
    CYCLE_SETTINGS,
    FRACTIONS,
    _state,
    write_provenance,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "validation" / "data" / "fixed_boundary_plr"


def _run_ashpb(cap, ref, t_out, t_tank, kwargs: dict, variant: str, version: str) -> list[dict]:
    model = AirSourceHeatPumpBoiler(hp_capacity=cap, ref=ref, **CYCLE_SETTINGS, **kwargs)
    rows = []
    for f in FRACTIONS:
        r = model.analyze_steady(T_tank_w=t_tank, T0=t_out, Q_ref_tank=cap * f, return_dict=True)
        assert isinstance(r, dict)
        delivered = float(r.get("Q_ref_tank [W]", float("nan")))
        rows.append(
            {
                "variant": variant,
                "model_class": "ASHPB",
                "duty": "heating",
                "capacity_W": cap,
                "refrigerant": ref,
                "t_outdoor_C": t_out,
                "t_sink_C": t_tank,
                "plr_request": f,
                "q_request_W": cap * f,
                "q_delivered_W": delivered,
                "cr_actual": delivered / cap,
                "fan_fraction": float(r.get("dV_ou_a [m3/s]", float("nan"))) / model.dV_fan_a_rated,
                "capacity_clamped": r.get("capacity_clamped"),
                "failure_reason": r.get("failure_reason", "none"),
                **_state(r),
                "coefficient_version": version,
            }
        )
    return rows


def _run_ashp(cap, ref, duty, t_out, t_room, kwargs: dict, variant: str, version: str) -> list[dict]:
    model = AirSourceHeatPump(hp_capacity=cap, ref=ref, **CYCLE_SETTINGS, **kwargs)
    sign = -1.0 if duty == "heating" else 1.0
    rows = []
    for f in FRACTIONS:
        r = model.analyze_steady(Q_r_iu=sign * cap * f, T0=t_out, T_a_room=t_room, return_dict=True, verbose=False)
        assert isinstance(r, dict)
        delivered = abs(float(r.get("Q_ref_iu [W]", float("nan"))))
        rows.append(
            {
                "variant": variant,
                "model_class": "ASHP",
                "duty": duty,
                "capacity_W": cap,
                "refrigerant": ref,
                "t_outdoor_C": t_out,
                "t_sink_C": t_room,
                "plr_request": f,
                "q_request_W": cap * f,
                "q_delivered_W": delivered,
                "cr_actual": delivered / cap,
                "fan_fraction": float(r.get("dV_ou_a [m3/s]", float("nan"))) / model.dV_ou_fan_a_rated,
                "capacity_clamped": r.get("capacity_clamped"),
                "failure_reason": r.get("failure_reason", "none"),
                **_state(r),
                "coefficient_version": version,
            }
        )
    return rows


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for cap, ref, t_out, t_tank in ASHPB_CASES:
        rows += _run_ashpb(cap, ref, t_out, t_tank, {}, "current", COEFFICIENT_VERSION)
        print(f"ASHPB {ref} {t_out:g}/{t_tank:g} done")
    for cap, ref, duty, t_out, t_room in ASHP_CASES:
        rows += _run_ashp(cap, ref, duty, t_out, t_room, {}, "current", COEFFICIENT_VERSION)
        print(f"ASHP {duty} {t_out:g}/{t_room:g} done")
    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "decomposition.csv", index=False)
    # console summary: COP at nameplate and at the lowest modulating PLR of each case
    pd.set_option("display.width", 250)
    summ = []
    for key, g in df.groupby(["model_class", "duty", "refrigerant", "t_outdoor_C", "t_sink_C"]):
        mod = g[(g.failure_reason == "none") & g.capacity_clamped.isna()]
        low = mod[mod.plr_request == mod.plr_request.min()].cop_sys
        top = mod[mod.plr_request == 1.0].cop_sys
        summ.append(
            {
                "case": " ".join(map(str, key)),
                "plr_low": mod.plr_request.min(),
                "cop_rated": float(top.iloc[0]) if len(top) else float("nan"),
                "cop_low": float(low.iloc[0]) if len(low) else float("nan"),
            }
        )
    print(pd.DataFrame(summ).to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    write_provenance()
    print(f"wrote {OUT_DIR / 'decomposition.csv'}")


if __name__ == "__main__":
    main()
