"""Sensitivity of the frost correction to the frost-point band (#231).

``DefrostModel.frost_point_band_K`` (3 K) is the width of the band of frost
points above the coil temperature over which the fixed frosted-coil losses of
the EnergyPlus adjustment (12.5 % of the capacity, 4.6 % of the power) grow
from nothing to their full size. No measurement fixes it. This study says what
depends on it:

1. ``multipliers.csv`` -- the capacity, power and COP multipliers at the
   estimated coil temperature over outdoor dry bulb -30 ... 5 degC and
   relative humidity 30 ... 100 %, for a band of 0, 3 and 6 K and without one
   (``frost_point_band_K=None``: the fixed losses whatever the air can
   deposit, EnergyPlus' rule). The frost model alone, no cycle, at the coil
   temperature EnergyPlus estimates from the outdoor dry bulb alone, whatever
   the load, with the 3 K transition between 2 and 5 degC: the defaults before
   #280.
   Only the band changes between the four.
2. ``seasonal.csv`` and ``seasonal_by_temperature.csv`` -- a heating season of
   the default 4 kW air-to-air unit against a 20 degC room in three cold
   climates of the United States (Denver, cool and dry; Helena, cold and dry;
   Fairbanks, subarctic), with the same four bands on the library's frost
   model (at the evaporating temperature since #280). The load is a straight
   line from nothing at 16 degC outdoor (the balance point EN 14825 uses) to
   the nameplate capacity at the site's 99.6 % heating design dry bulb; what
   the unit does not deliver is made up by resistance heat. A load below the
   least continuous duty is met by cycling (below). Load, heat and
   backup are counted at the indoor coil (``Q_ref_iu``): the heat of the
   indoor fan is not credited. Each hour of the typical year is taken at its
   dry bulb and humidity, in bins of 1 K and 5 %; an hour whose dry bulb
   rounds to 16 degC carries no load and is left out (about 150 hours a
   site). ``electricity_vs_default_pct`` compares a band with 3 K at the same
   site, under the same reading of the humidity and with the same ``C_d``.

Loads below the least continuous duty
-------------------------------------
The library does not cycle: a load below what the compressor delivers at its
minimum speed is the unit off (``failure_reason == "compressor_min_speed"``,
:mod:`tmhp.min_capacity`). A real unit meets such a load by switching on and
off, and the study counts it that way. The unit runs at its floor
(:func:`validation.floor.at_floor`: the operating point 0.1 % above the
``Q_min [W]`` of the off row, solved as a request of its own) for the capacity
ratio ``CR`` of the hour, and there is no backup::

    CR = load / Q_floor
    PLF = 1 - C_d * (1 - CR)
    mean electrical power = CR * E_floor / PLF

``Q_floor`` and ``E_floor`` are ``Q_ref_iu [W]`` and ``E_tot [W]`` of that
operating point: with a frosting coil both are means over frosting and
defrost, as the load's row would be. The unit draws nothing while it is off.
``C_d`` is the degradation coefficient of the starts. The reference is 0.25,
the default for the heating mode of a variable-speed unit in the United
States test procedure for heat pumps (81 FR 36992, 8 June 2016); 0, no loss
at a start, is tabled beside it (column ``C_d``). Neither is a measurement of
this unit, and the coefficient is the study's: the library has none.

``Q_min [W]`` is the least duty the search found at the minimum speed, and in
some bins the unit runs at a duty up to 5 % below it, with less air over the
indoor coil and a lower COP. The study takes ``Q_min [W]`` as it is reported:
with the least duty that runs, the seasonal COP would be 0.01 to 0.05 lower.

``cycling_hours`` and ``cycling_load_kWh`` are the hours of such bins and
their load. ``frosting_hours`` counts the time the unit runs with a frosting
coil: the hours of a continuous bin, ``CR`` of those of a cycling one. Every
other column is defined as for a unit that runs all the time; a unit that is
off for any other reason, or short of the load, is still made up by
resistance heat.

The weather
-----------
``weather_bins.csv`` is the count of hours per bin, from the NREL TMY3
EnergyPlus weather files of the three stations (the files themselves are not
in the repository; ``--epw`` rebuilds the table from them).

The frost model's relative humidity (``tmhp.defrost.humidity_ratio``,
CoolProp) is over ice below 0 degC. A weather file gives a dew point and a
relative humidity and does not say over which phase. The two columns do not
settle it: in most sub-zero hours they agree to a few points whether both
are read over water or both over ice, and in some hours under neither. The
readings are far apart in cold air -- at -20 degC a vapour pressure of 80 %
of saturation over water is 97 % of saturation over ice -- so the season is
computed for two input scenarios (column ``humidity``):

``dew_point``
    The dew point is one over liquid water at every temperature, the usual
    convention of meteorological observations. Its vapour pressure (Magnus
    form over water) is kept, and the relative humidity the model is given is
    that vapour pressure over the model's own saturation pressure at the dry
    bulb.
``relative_humidity``
    The relative-humidity column is given to the model as it is: read as over
    ice below 0 degC, which is also how EnergyPlus' psychrometric functions
    read the file.

Run from the repository root::

    uv run python -m validation.frost_band_sensitivity.study
    uv run python -m validation.frost_band_sensitivity.study --epw helena=PATH --epw denver=PATH --epw fairbanks=PATH
"""

from __future__ import annotations

import argparse
import math
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from tmhp import AirSourceHeatPump
from tmhp.defrost import FROST_TRANSITION_K, P_ATM, DefrostModel
from validation.floor import FLOOR_MARGIN, at_floor

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "validation" / "results" / "frost_band_sensitivity"
WEATHER_BINS = Path(__file__).resolve().parent / "weather_bins.csv"

#: Settings compared: the label of each and its ``frost_point_band_K`` (``None``: no band, the fixed
#: losses whatever the air deposits; nothing else of the frost model changes).
BANDS: dict[str, float | None] = {"none": None, "0": 0.0, "3": 3.0, "6": 6.0}
#: The band the others are compared with (the library default before #280; the default since is no band).
DEFAULT_BAND = "3"

#: Grid of the multiplier table: outdoor dry bulb [degC] and relative humidity [-].
T_OUT_GRID = tuple(float(t) for t in range(-30, 6))
RH_GRID = tuple(round(0.30 + 0.05 * i, 2) for i in range(15))

#: Room temperature of the seasonal case [degC] (EN 14511 heating rating condition).
T_ROOM = 20.0
#: Outdoor temperature at which the building needs no heat [degC] (EN 14825, 16 degC).
T_BALANCE = 16.0
#: Degradation coefficients of the cycling below the least continuous duty (module docstring): the reference first.
C_D = (0.25, 0.0)
#: Sites: name, climate zone of ASHRAE 169, and the 99.6 % heating design dry bulb [degC]
#: (ASHRAE Handbook 2009 climatic design data, as printed in the station's ``.stat`` file).
SITES: dict[str, dict] = {
    "denver": {"station": "Denver Intl AP, CO (WMO 725650)", "zone": "5B", "T_design": -17.4},
    "helena": {"station": "Helena Regional AP, MT (WMO 727720)", "zone": "6B", "T_design": -26.3},
    "fairbanks": {"station": "Fairbanks Intl AP, AK (WMO 702610)", "zone": "8", "T_design": -41.9},
}
#: Outdoor-temperature classes of the breakdown [degC]: lower edge (inclusive), upper edge.
T_CLASSES = ((-60.0, -20.0), (-20.0, -10.0), (-10.0, -5.0), (-5.0, 2.0), (2.0, 5.0), (5.0, T_BALANCE))


def _estimated_coil_model(band: float | None) -> DefrostModel:
    """The frost model alone at the estimated coil temperature (EnergyPlus' correlation) and the 3 K onset.

    The defaults before #280; the multiplier table is that of the band at the estimated coil temperature, which
    follows the outdoor dry bulb alone, whatever the load.
    """
    return DefrostModel(coil_temperature="correlation", transition_K=FROST_TRANSITION_K, frost_point_band_K=band)


def _model(band: float | None) -> DefrostModel:
    """The model of the season: the library's frost model (at the evaporating temperature) with ``band``."""
    return DefrostModel(frost_point_band_K=band)


def multipliers() -> pd.DataFrame:
    """Multipliers of the frost adjustment at the estimated coil temperature over the grid, for each band."""
    rows = []
    for label, band in BANDS.items():
        model = _estimated_coil_model(band)
        for T_out in T_OUT_GRID:
            for RH in RH_GRID:
                frost = model.frost_state(T_out, RH)
                rows.append(
                    {
                        "band": label,
                        "T_out_C": T_out,
                        "RH": RH,
                        "frost_onset": frost.frost_onset if frost.active else 0.0,
                        "defrost_fraction": frost.defrost_fraction,
                        "capacity_multiplier": frost.capacity_multiplier,
                        "power_multiplier": frost.power_multiplier,
                        "cop_multiplier": frost.capacity_multiplier / (frost.power_multiplier + frost.defrost_fraction),
                    }
                )
    return pd.DataFrame(rows)


def _vapour_pressure_over_water(T_C: np.ndarray) -> np.ndarray:
    """Saturation vapour pressure over liquid water [Pa]: the Magnus form of WMO-No. 8 (2018), Annex 4.B."""
    return 611.2 * np.exp(17.62 * T_C / (243.12 + T_C))


def _model_saturation_pressure(T_C: float) -> float:
    """Partial pressure of water vapour in saturated air at ``T_C`` as the frost model has it [Pa] (ice below 0 degC)."""
    from CoolProp.HumidAirProp import HAPropsSI

    return float(HAPropsSI("P_w", "T", T_C + 273.15, "P", P_ATM, "R", 1.0))


#: Readings of a weather file's humidity (module docstring).
HUMIDITY_READINGS = ("dew_point", "relative_humidity")


def weather_bins_from_epw(site: str, path: Path) -> pd.DataFrame:
    """Hours of a typical year below the balance point, by dry bulb (1 K) and model relative humidity (5 %).

    One table per reading of the file's humidity (:data:`HUMIDITY_READINGS`).
    """
    hours = pd.read_csv(path, skiprows=8, header=None, usecols=[6, 7, 8], names=["T_db", "T_dp", "RH_pct"])
    # Missing values of the format: 99.9 (dry bulb, dew point) and 999 (relative humidity).
    missing = (hours["T_db"] >= 99.0) | (hours["T_dp"] >= 99.0) | (hours["RH_pct"] > 110.0)
    if missing.any():
        raise ValueError(
            f"{path.name}: {int(missing.sum())} hour(s) without a dry bulb, dew point or relative humidity"
        )
    hours["T_out_C"] = hours["T_db"].round()
    hours = hours[hours["T_out_C"] < T_BALANCE].copy()
    saturation = {T: _model_saturation_pressure(T) for T in sorted(hours["T_db"].unique())}
    vapour = _vapour_pressure_over_water(np.minimum(hours["T_dp"], hours["T_db"]).to_numpy())
    readings = {
        "dew_point": vapour / hours["T_db"].map(saturation).to_numpy(),
        "relative_humidity": hours["RH_pct"].to_numpy() / 100.0,
    }
    tables = []
    for reading in HUMIDITY_READINGS:
        hours["RH"] = np.clip(np.round(readings[reading] / 0.05) * 0.05, 0.05, 1.0).round(2)
        bins = hours.groupby(["T_out_C", "RH"]).size().rename("hours").reset_index()
        bins.insert(0, "humidity", reading)
        bins.insert(0, "site", site)
        tables.append(bins)
    return pd.concat(tables, ignore_index=True)


def _class_of(T_out: float) -> str:
    for low, high in T_CLASSES:
        if low <= T_out < high:
            return f"{low:g} to {high:g}" if low > -60.0 else f"below {high:g}"
    raise ValueError(T_out)


def cycling_power(load: float, heat: float, power: float, C_d: float) -> tuple[float, float]:
    """Capacity ratio [-] and mean electrical power [W] of a unit that meets ``load`` by cycling.

    ``heat`` and ``power`` [W] are those of the operating point it runs at
    while it is on; ``C_d`` [-] is the degradation coefficient of the starts.
    """
    ratio = load / heat
    return ratio, ratio * power / (1.0 - C_d * (1.0 - ratio))


def bin_results(weather: pd.DataFrame, site: str, band: str) -> pd.DataFrame:
    """The default unit at each weather bin of ``weather`` (rows of one site), with the band ``band`` of :data:`BANDS`.

    One row per bin and degradation coefficient of :data:`C_D`: its hours, the
    heat the load line asks for, what the heat pump delivers and draws, what
    resistance heat makes up [kWh], and the part met by cycling.
    """
    design = SITES[site]["T_design"]
    rows = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        unit = AirSourceHeatPump(defrost=_model(BANDS[band]))
        for T_out, RH, hours in weather[["T_out_C", "RH", "hours"]].itertuples(index=False):
            load = unit.hp_capacity * (T_BALANCE - T_out) / (T_BALANCE - design)

            def solve(duty: float, T_out: float = float(T_out), RH: float = float(RH)) -> dict:
                return unit.analyze_steady(Q_r_iu=duty, T0=T_out, T_a_room=T_ROOM, RH_out=RH, return_dict=True)

            row = at_floor(solve, -load)
            if row.get("failure_reason") == "compressor_min_speed":
                raise RuntimeError(f"{site}, band {band}, {T_out:g} degC, RH {RH:g}: no operating point at the floor")
            running = bool(row.get("hp_is_on", False)) and row.get("failure_reason", "none") == "none"
            # ``at_floor`` answers a load below the least continuous duty with the row of that duty.
            cycling = running and float(row["Q_request [W]"]) != -load
            heat = abs(float(row["Q_ref_iu [W]"])) if running else 0.0
            power = float(row["E_tot [W]"]) if running else 0.0
            frosting = running and float(row["frost_capacity_factor [-]"]) < 1.0
            for C_d in C_D:
                ratio, mean_power = cycling_power(load, heat, power, C_d) if cycling else (1.0, power)
                delivered = load if cycling else heat
                rows.append(
                    {
                        "site": site,
                        "band": band,
                        "C_d": C_d,
                        "class": _class_of(float(T_out)),
                        "hours": hours,
                        "load_kWh": load * hours / 1000.0,
                        "hp_heat_kWh": delivered * hours / 1000.0,
                        "hp_electricity_kWh": mean_power * hours / 1000.0,
                        "backup_kWh": max(load - delivered, 0.0) * hours / 1000.0,
                        "cycling_hours": hours if cycling else 0,
                        "cycling_load_kWh": load * hours / 1000.0 if cycling else 0.0,
                        "frosting_hours": ratio * hours if frosting else 0.0,
                    }
                )
    return pd.DataFrame(rows)


def totals(detail: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Sums of :func:`bin_results` over ``keys``, with the seasonal performance factors."""
    out = detail.groupby(keys, sort=False)[
        [
            "hours",
            "load_kWh",
            "hp_heat_kWh",
            "hp_electricity_kWh",
            "backup_kWh",
            "cycling_hours",
            "cycling_load_kWh",
            "frosting_hours",
        ]
    ].sum()
    out["scop_hp"] = out["hp_heat_kWh"] / out["hp_electricity_kWh"]
    out["electricity_kWh"] = out["hp_electricity_kWh"] + out["backup_kWh"]
    out["scop_system"] = out["load_kWh"] / out["electricity_kWh"]
    return out.reset_index()


def seasonal(bins: pd.DataFrame, site: str, humidity: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Heating season of the default unit at ``site`` for each degradation coefficient and band.

    Two tables: the totals, and by outdoor-temperature class.
    """
    weather = bins[(bins["site"] == site) & (bins["humidity"] == humidity)]
    detail = pd.concat([bin_results(weather, site, band) for band in BANDS], ignore_index=True)
    detail.insert(1, "humidity", humidity)
    detail = detail.sort_values("C_d", key=lambda c: c.map(C_D.index), kind="stable")
    season = totals(detail, ["site", "humidity", "C_d", "band"])
    reference = season.loc[season["band"] == DEFAULT_BAND].set_index("C_d")["electricity_kWh"]
    season["electricity_vs_default_pct"] = 100.0 * (season["electricity_kWh"] / season["C_d"].map(reference) - 1.0)
    return season, totals(detail, ["site", "humidity", "C_d", "band", "class"])


def run(bins: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Every table of the study from the weather bins."""
    seasons, classes = zip(
        *(seasonal(bins, site, humidity) for site in SITES for humidity in HUMIDITY_READINGS), strict=True
    )
    return {
        "multipliers.csv": multipliers(),
        "seasonal.csv": pd.concat(seasons, ignore_index=True),
        "seasonal_by_temperature.csv": pd.concat(classes, ignore_index=True),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--epw",
        action="append",
        default=[],
        metavar="SITE=PATH",
        help="rebuild weather_bins.csv from this TMY3 EnergyPlus weather file (all sites must be given)",
    )
    args = parser.parse_args(argv)
    if args.epw:
        given = dict(item.split("=", 1) for item in args.epw)
        if set(given) != set(SITES):
            parser.error(f"--epw needs every site of {sorted(SITES)}, got {sorted(given)}")
        bins = pd.concat([weather_bins_from_epw(site, Path(given[site])) for site in SITES], ignore_index=True)
        bins.to_csv(WEATHER_BINS, index=False)
    bins = pd.read_csv(WEATHER_BINS)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tables = run(bins)
    for name, table in tables.items():
        table.to_csv(OUT_DIR / name, index=False)

    from validation import study_provenance

    study_provenance.write(
        OUT_DIR / "provenance.json",
        "validation/frost_band_sensitivity/study.py",
        [OUT_DIR / name for name in tables],
        {
            "model": "AirSourceHeatPump(defrost=DefrostModel(frost_point_band_K=band)), every other argument the default",
            "multiplier_model": "DefrostModel(coil_temperature='correlation', transition_K=3.0, frost_point_band_K=band)",
            "bands": {label: band for label, band in BANDS.items()},
            "T_room_C": T_ROOM,
            "T_balance_C": T_BALANCE,
            "load_line": "hp_capacity * (T_balance - T_out) / (T_balance - T_design)",
            "below_least_continuous_duty": {
                "operating_point": f"validation.floor.at_floor ({FLOOR_MARGIN:g} * Q_min [W])",
                "capacity_ratio": "CR = load / Q_floor",
                "part_load_factor": "PLF = 1 - C_d * (1 - CR)",
                "mean_electrical_power": "CR * E_floor / PLF",
                "C_d": list(C_D),
            },
            "sites": SITES,
            "weather": "validation/frost_band_sensitivity/weather_bins.csv (NREL TMY3, hours per 1 K and 5 % bin)",
            "humidity_readings": list(HUMIDITY_READINGS),
        },
        "how much the frost multipliers at the estimated coil temperature and a heating season in a cold climate "
        "depend on the frost-point band",
        command="python -m validation.frost_band_sensitivity.study",
    )
    season = tables["seasonal.csv"]
    print(season.to_string(index=False, float_format=lambda v: f"{v:.3f}" if not math.isnan(v) else "nan"))


if __name__ == "__main__":
    main()
