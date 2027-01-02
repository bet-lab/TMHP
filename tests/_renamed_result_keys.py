"""Result keys that were renamed or removed (#96, round 5; #274; #357; #384): old name -> new name.

The families return only the new names -- no alias, no old key next to the new
one. ``None`` means the key was removed without a one-key replacement
(``cmp_rps [rev/s]`` is ``cmp_rpm [rpm] / 60``; the isentropic and
electromechanical efficiencies are not defined since #274, whose compressor
reports ``eta_v [-]``, ``eta_ov [-]`` and ``f_loss [-]``). ``eta_v [-]`` was
renamed ``eta_cmp_vol [-]`` in #96 and is the key again since #274. A system's
exergy efficiency has no key since #384: it is that of a period, formed from the
columns of ``src/tmhp/_exergy_accounting.py``. The table is the one on
``docs/source/results/result-keys.rst`` ("Renamed keys");
``tests/test_result_key_names.py`` and ``tests/test_docs_alignment.py`` hold the
results, the repository and that page to it.
"""

from __future__ import annotations

RENAMED_RESULT_KEYS: dict[str, str | None] = {
    "eta_is [-]": None,
    "eta_em [-]": None,
    "eta_cmp_isen [-]": None,
    "eta_cmp_vol [-]": "eta_v [-]",
    "eta_cmp [-]": None,
    "pressure_ratio": "pr_cmp [-]",
    "pr_clamped": "pr_floor_active",
    "Q_ref_tank_request [W]": "Q_request [W]",
    "Q_tank_load [W]": "Q_request [W]",
    "ground_flow_ref_ratio": "ground_flow_ratio",
    "fan_flow_min_limit": "ou_fan_flow_min_limit",
    "fan_flow_max_limit": "ou_fan_flow_max_limit",
    "cmp_rps [rev/s]": None,
    "T_cond [°C]": "T_ref_cond_sat_l [°C]",
    "err_Q_evap [W]": "source_hx_residual [W]",
    "err_Q_ground [W]": "source_hx_residual [W]",
    "err_Q_water [W]": "source_hx_residual [W]",
    "X_bhe_in [W]": "X_bhe_f_in [W]",
    "X_bhe_out [W]": "X_bhe_f_out [W]",
    "Xc_ref_ou [W]": "Xc_ou_hx [W]",
    "X_eff_ref_ou [-]": "X_eff_ou_hx [-]",
    "X_eff_ref [-]": "X_ratio_ref_to_tank [-]",
    "X_eff_sys [-]": None,
    "ex_eff_sys [-]": None,
    "x_ref_cmp_in [-]": "quality_ref_cmp_in [-]",
}
