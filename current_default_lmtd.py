import warnings; warnings.filterwarnings("ignore")
import tmhp
from tmhp.default_inputs import hx_duty_per_nameplate as r
from tmhp import _source_boiler as sb
out = {}
for cap in (5000, 9000, 12000, 16000):
    a = tmhp.AirSourceHeatPumpBoiler(hp_capacity=cap)
    b = tmhp.AirSourceHeatPump(hp_capacity=cap)
    g = tmhp.GroundSourceHeatPump(hp_capacity=cap)
    gb = tmhp.GroundSourceHeatPumpBoiler(hp_capacity=cap)
    w = tmhp.WaterSourceHeatPumpBoiler(hp_capacity=cap)
    mb, mg = b._rating_mode(None), g._rating_mode(None)
    src_ratio = getattr(sb, "SOURCE_HX_STRATUM", None)
    rows = {
      "ASHPB tank BPHE": cap / a.UA_tank_hx,
      "ASHPB outdoor evap": r("outdoor_coil|fin_tube|evaporating", "heating") * cap / a.UA_ou_rated,
      f"ASHP outdoor cond ({mb} np)": r("outdoor_coil|fin_tube|condensing", mb) * cap / b.UA_ou_rated,
      f"ASHP outdoor evap ({mb} np)": r("outdoor_coil|fin_tube|evaporating", mb) * cap / b.UA_ou_evap_rated,
      "ASHP indoor": cap / b.UA_iu_rated,
      f"GSHP ground cond ({mg} np)": r("liquid_source_hx|water_to_air|coaxial|condensing", mg) * cap / g.UA_ground_rated,
      f"GSHP ground evap ({mg} np)": r("liquid_source_hx|water_to_air|coaxial|evaporating", mg) * cap / g.UA_ground_evap_rated,
      "GSHP indoor": cap / g.UA_iu_rated,
      "GSHPB tank BPHE": cap / gb.UA_tank_hx,
      "GSHPB ground (heating np)": r(sb.SOURCE_HX_STRATUM, "heating") * cap / gb.UA_ground,
      "WSHPB water (heating np)": r(sb.SOURCE_HX_STRATUM, "heating") * cap / w.UA_water,
    }
    for k, v in rows.items():
        out.setdefault(k, []).append(round(v, 2))
print("ratios:", {k: round(r(k, m), 3) for k, m in [("outdoor_coil|fin_tube|evaporating","heating"),("outdoor_coil|fin_tube|evaporating","cooling"),("outdoor_coil|fin_tube|condensing","cooling"),("liquid_source_hx|water_to_air|coaxial|condensing","cooling"),("liquid_source_hx|water_to_air|coaxial|evaporating","cooling"),("liquid_source_hx|water_to_air|coaxial|evaporating","heating")]})
print("caps 5/9/12/16 kW")
for k, v in out.items(): print(f"{k:32s}", v)
