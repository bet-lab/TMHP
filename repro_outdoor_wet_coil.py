"""Reproduce the numbers of the issue "난방 실외 코일이 건코일로 풀려 ..." on TMHP main.

Run from a TMHP checkout:  uv run python repro_outdoor_wet_coil.py
1. 42-point grid: is the reported outdoor-coil outlet supersaturated?
2. One point (2 °C, RH 0.84, tank 45 °C, 6 kW): dry coil (main), humidity added afterwards
   with the dry-coil effectiveness ("post-processing"), and the wet coil solved with the cycle
   (the outdoor-coil call gets ``w_a_in`` through a temporary patch; main's code is unchanged).
"""
import math, warnings
warnings.filterwarnings("ignore")
import tmhp.air_source_heat_pump_boiler as ashpb
from tmhp import AirSourceHeatPumpBoiler
from tmhp.constants import c_a
from tmhp.air_properties import air_density
from tmhp.defrost import humidity_ratio, saturation_humidity_ratio as wsat, frost_point
from tmhp.heat_exchanger import calc_UA_from_dV_fan, water_latent_heat

# 1. grid ---------------------------------------------------------------------------------
print("| T0 \\ RH, load | " + " | ".join(f"{rh:.2f}, {q/1e3:.0f} kW" for rh in (0.6, 0.84, 0.95) for q in (3000, 6000)) + " |")
n_wet = n_sup = 0
for T0 in (-10, -7, -2, 2, 5, 7, 10):
    cells = []
    for RH in (0.6, 0.84, 0.95):
        for Q in (3000.0, 6000.0):
            r = AirSourceHeatPumpBoiler().analyze_steady(T_tank_w=45.0, T0=float(T0), Q_ref_tank=Q, RH_out=RH)
            w = humidity_ratio(T0, RH)
            wet = r["T_ref_evap_sat [°C]"] < frost_point(T0, w)
            excess = (w - wsat(r["T_ou_a_mid [°C]"])) * 1e3
            n_wet += wet; n_sup += excess > 0
            cells.append(f"+{excess:.2f}" if excess > 0 else ("– (wet)" if wet else "–"))
    print(f"| {T0} °C | " + " | ".join(cells) + " |")
print(f"wet {n_wet} / 42, supersaturated {n_sup} / 42")

# 2. one point --------------------------------------------------------------------------
T0, RH, Q = 2.0, 0.84, 6000.0
w_in = humidity_ratio(T0, RH)
orig = ashpb.calc_HX_perf_for_target_heat

def solve(wet):
    ashpb.calc_HX_perf_for_target_heat = (lambda *a, **k: orig(*a, **{**k, "w_a_in": w_in})) if wet else orig
    try:
        m = AirSourceHeatPumpBoiler()
        r = m.analyze_steady(T_tank_w=45.0, T0=T0, Q_ref_tank=Q, RH_out=RH)
    finally:
        ashpb.calc_HX_perf_for_target_heat = orig
    Te, Qou = r["T_ref_evap_sat [°C]"], r["Q_ref_ou [W]"]
    kw = dict(Q_ref_target=Qou, T_a_in_C=T0, T_ref_sat_K=Te + 273.15, A_cross=m.A_cross, UA_rated=m.UA_ou_rated,
              dV_fan_ref=m.dV_fan_a_ref, dV_fan_min=m.dV_fan_a_min, dV_fan_max=m.dV_fan_a_max, exponent=m.n_ou, rho_air="inlet")
    c = orig(**kw, **({"w_a_in": w_in} if wet else {}))
    return m, r, Te, Qou, c

m, r_dry, Te, Qou, dry = solve(False)
_, r_wet, Te_w, Qou_w, wet = solve(True)
# post-processing: the dry coil's effectiveness and flow, humidity added on the line to saturated air at T_e
eps = dry["epsilon"]; C = c_a * air_density(T0) * dry["dV_fan"]
w_post = w_in - eps * (w_in - wsat(Te)); Ql_post = C / c_a * (w_in - w_post) * water_latent_heat(Te + 273.15)
rows = [
    ("evaporating temperature [°C]", f"{Te:.2f}", f"{Te:.2f}", f"{Te_w:.2f}"),
    ("air flow [m3/s] / eps", f"{dry['dV_fan']:.3f} / {eps:.3f}", f"{dry['dV_fan']:.3f} / {eps:.3f}", f"{wet['dV_fan']:.3f} / {wet['epsilon']:.3f}"),
    ("outlet [°C] / [g/kg]", f"{dry['T_a_mid_C']:.2f} / {w_in*1e3:.2f} (sat {wsat(dry['T_a_mid_C'])*1e3:.2f})",
     f"{dry['T_a_mid_C']:.2f} / {w_post*1e3:.2f}", f"{wet['T_a_mid_C']:.2f} / {wet['w_a_mid']*1e3:.2f}"),
    ("sensible + latent [W]", f"{dry['Q_air']:.0f} + 0", f"{dry['Q_air']:.0f} + {Ql_post:.0f}", f"{wet['Q_sensible']:.0f} + {wet['Q_latent']:.0f}"),
    ("cycle outdoor-coil heat [W]", f"{Qou:.0f}", f"{Qou:.0f}", f"{Qou_w:.0f}"),
    ("frost [kg/h]", "0", f"{C / c_a * (w_in - w_post) * 3600:.2f}", f"{wet['m_dot_condensate'] * 3600:.2f}"),
    ("compressor / fan / total [W]", f"{r_dry['E_cmp [W]']:.0f} / {r_dry['E_ou_fan [W]']:.1f} / {r_dry['E_tot [W]']:.0f}", "(same as dry)",
     f"{r_wet['E_cmp [W]']:.0f} / {r_wet['E_ou_fan [W]']:.1f} / {r_wet['E_tot [W]']:.0f}"),
    ("COP = 6 kW / total", f"{Q / r_dry['E_tot [W]']:.3f}", "(same as dry)", f"{Q / r_wet['E_tot [W]']:.3f}"),
]
print("\n| | dry (main) | post-processing | wet, solved with the cycle |\n|---|---|---|---|")
for row in rows:
    print("| " + " | ".join(row) + " |")
print(f"inlet frost point {frost_point(T0, w_in):.2f} °C, w_in {w_in*1e3:.3f} g/kg, w_sat(T_e) {wsat(Te)*1e3:.3f} g/kg")
