<div align="center">

# TMHP: Thermodynamic Models for Heat Pumps

**Cycle-resolved heat-pump models for Python studies, EnergyPlus plants, and FMI co-simulation**

_Refrigerant-agnostic · condition-agnostic · integration-ready · first-principles from the cycle up_

[![Python](https://img.shields.io/badge/python-≥3.12-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](#license)
[![Docs](https://img.shields.io/badge/docs-online-blue.svg)](https://bet-lab.github.io/TMHP/)
[![CoolProp](https://img.shields.io/badge/powered%20by-CoolProp-orange.svg)](http://www.coolprop.org)

[**Documentation**](https://bet-lab.github.io/TMHP/) ·
[**Quick start**](https://bet-lab.github.io/TMHP/getting-started/quickstart.html) ·
[**API reference**](https://bet-lab.github.io/TMHP/api/) ·
[**Integrations**](https://bet-lab.github.io/TMHP/integrations/) ·
[**Validation**](https://bet-lab.github.io/TMHP/validation/) ·
Sister project: [**Energy-Exergy Analysis Engine**](https://github.com/bet-lab/enex-analysis-engine)

</div>

---

## Overview

TMHP is a Python library of **thermodynamic cycle models** for heat pumps. The model families cover air-, ground-, and water-source DHW boilers plus air- and ground-source space-conditioning heat pumps for heating and cooling.

Each cycle-resolved model family solves the same closed refrigerant cycle from first principles. No coefficient is fitted to a manufacturer's performance curve, and a unit runs from its nameplate without recalibration. The one measured input is the compressor: three efficiency maps of one R290 scroll compressor, used for every machine and refrigerant, which you can scale to a specific machine when you have its data. Swap the refrigerant, change the source side, or move the operating point, and the shared core produces a coherent answer.

TMHP is also an integration package. The same cycle-resolved heat-pump core can run natively in Python, answer a building-simulator plant callback, or be exported as FMI 2.0 and FMI 3.0 Co-Simulation FMUs. The current EnergyPlus and FMI adapters wrap the validated ASHPB reference implementation, while the documentation keeps that adapter scope separate from the broader refrigerant-cycle model family.

| What you need | What TMHP gives you |
| --- | --- |
| Physics beyond catalogue curves | Refrigerant state points, compressor work, heat exchangers, COP, and convergence diagnostics from a shared thermodynamic cycle core |
| Refrigerant and operating-point studies | Subcritical-cycle CoolProp pure and pseudo-pure refrigerants (R32, R290, R410A, R134a, …) can be swapped at runtime without re-fitting empirical coefficients |
| Building-simulation coupling | EnergyPlus Python Plugin support for plant-loop surrogate modeling |
| Tool-to-tool co-simulation | FMI 2.0 and FMI 3.0 FMU export for the current ASHPB `step()` adapter, aligned with the shared cycle core |
| Reproducible validation | Shared catalogue parity harness applies the default settings with source provenance and explicit evidence limits |

---

## Why physics-based?

Most building-energy simulators (EnergyPlus, TRNSYS, and friends) model a heat pump as an empirical curve fit against the manufacturer's catalogue. That is cheap and accurate inside the calibration envelope, but it carries structural limits:

| Curve-fit models                                      | This library                                             |
| ----------------------------------------------------- | -------------------------------------------------------- |
| Tied to the operating range of the original test data | Explores operating points within model and compressor limits          |
| Refrigerant is baked into the coefficients            | Any subcritical-cycle CoolProp refrigerant, swappable at runtime |
| Refrigerant state is hidden                           | Full thermodynamic state at every cycle node             |
| Requires re-fitting for every new unit                | One model class, parameterized by geometry & components  |

You pay for it with a few extra parameters and a slightly more expensive time step. This makes refrigerants, operating conditions, and system topologies explicit. Accuracy outside a benchmarked range is not established by the cycle equations alone: respect compressor envelopes and the assumptions and evidence limits in [validation/README.md](validation/README.md).

---

## Integration-ready

TMHP keeps the heat-pump thermodynamics in one reusable model boundary instead of duplicating the same component logic for every simulator.

| Integration path | Use it when | TMHP boundary |
| --- | --- | --- |
| [Native Python](https://bet-lab.github.io/TMHP/getting-started/) | You are running design studies, validation, notebooks, or regression tests directly in Python | All five model families support `analyze_steady()` and `analyze_dynamic()`. Only ASHPB supports `step()` |
| [EnergyPlus plugin](https://bet-lab.github.io/TMHP/integrations/energyplus-python.html) | EnergyPlus should keep the IDF, schedules, plant loop, tank state, meters, and reporting | TMHP answers each plant-solver request through the current steady ASHPB reference adapter |
| [FMU export](https://bet-lab.github.io/TMHP/integrations/fmu.html) | A co-simulation master such as FMPy, Modelica tooling, OMSimulator, Dymola, or Simulink should drive the heat pump as an external component | TMHP provides separate FMI 2.0 and FMI 3.0 adapters over the current ASHPB dynamic boundary: weather, draw, tank, power, heat, COP, and diagnostics |

This makes TMHP useful for whole-building studies, model-based controls, refrigerant screening, heat-pump component benchmarking, and cross-tool validation while keeping the core package independent of any one simulator.

---

## How it works

<div align="center">

<img src="docs/source/_static/source_sink_matrix.svg" alt="TMHP source/sink family matrix: ASHPB, GSHPB, and WSHPB serve DHW tanks, while ASHP and GSHP serve space-conditioning loads with the same refrigerant-cycle core" width="900">

<sub><i>Model-family view — the refrigerant-cycle core stays fixed while the public class boundary changes.</i></sub>

<br/><br/>

<a href="https://bet-lab.github.io/TMHP/concepts/cycle-architecture.html">
  <img src="docs/source/_static/cycle-architecture.svg" alt="Cycle architecture: source → evaporator → compressor → condenser → expander, with a cycle-closure solver optimizing the evaporating-side approach temperature and compressor speed" width="900">
</a>

<sub><i>Shared cycle architecture — bold blocks are reused across ASHPB, GSHPB, WSHPB, ASHP, and GSHP. <a href="https://bet-lab.github.io/TMHP/concepts/cycle-architecture.html">Open the interactive version</a></i></sub>

</div>

Each time step solves a closed refrigerant cycle coupled to the surrounding system (tank, building, ground loop, …). The active demand boundary supplies the target duty — tank charge for boiler families or indoor-unit load for space-conditioning families — and the cycle solver selects a feasible minimum-power operating point. The cycle closes on a physical optimum, not on fitted coefficients.

| Sub-model                | Method                                                                                                |
| ------------------------ | ----------------------------------------------------------------------------------------------------- |
| Refrigerant state points | [CoolProp](http://www.coolprop.org) (REFPROP-grade equation of state)                                 |
| Compressor work          | Three measured maps — volumetric efficiency η_v, overall efficiency η_ov (at the inverter input) and heat-loss share f_loss — with ten constants in all, fitted to 134 measured points of one 46 cm³ R290 scroll compressor. η_v and f_loss are evaluated at pressure ratio and shaft speed, η_ov at the isentropic work per m³ of suction gas, the discharge pressure and the shaft speed. No isentropic or electromechanical efficiency is defined. Match a specific machine with `CompressorMapScale` or `calibrate_compressor` |
| Condenser / evaporator   | ε-NTU (effectiveness-NTU) heat exchanger model                                                        |
| Outdoor unit fan         | Single-zone VAV fan power curve of PNNL-26917 with a floor of 10 % of rated power + air-side ε-NTU     |
| Ground heat exchanger    | g-function (ground thermal response) via [pygfunction](https://github.com/MassimoCimmino/pygfunction), with borehole heat capacity and fluid transit by default |
| PV / solar thermal       | [pvlib](https://pvlib-python.readthedocs.io)-driven irradiance & power                                |
| Cycle closure            | Internal minimization → optimal evaporating temperature                                               |
| Plotting backend         | [dartwork-mpl](https://github.com/dartworklabs/dartwork-mpl) — thin matplotlib utility layer          |

The same refrigerant cycle is reused across the cycle-resolved families. What varies between models is composed along three independent axes:

- **Environmental medium** — air, ground, or water. Water serves DHW boilers only; air and ground also have space-conditioning classes.
- **Demand side** — a domestic-hot-water tank or a building load. `AirSourceHeatPump` and `GroundSourceHeatPump` use `Q_r_iu > 0` for cooling and `Q_r_iu < 0` for heating.
- **Auxiliary subsystems** — parallel energy contributors that augment (not replace) the cycle: solar thermal collectors (STC) preheat the tank, photovoltaics (PV) offset compressor and fan electricity, and an energy storage system (ESS) buffers surplus PV generation.

Each concrete model in the [next section](#models) is a fixed, code-backed combination of these axes.

---

## Installation

Requires Python ≥ 3.12. TMHP is not on PyPI; install it with pip from this repository:

```bash
python -m pip install "git+https://github.com/bet-lab/TMHP.git"
```

Add a tag or commit after `.git`, such as `@v0.1.0`, to keep one version. To reproduce the published catalogue results, add `"coolprop==7.2.0"` to the command. The [installation guide](https://bet-lab.github.io/TMHP/getting-started/installation.html) shows how to replace an installed copy, because pip keeps one that has the same version number.

To run the examples and tests or to change the code, clone the repository and install it with the [`uv`](https://github.com/astral-sh/uv) package manager:

```bash
git clone https://github.com/bet-lab/TMHP.git
cd TMHP
uv sync --locked --no-dev
```

The `--locked` flag checks the committed `uv.lock`. Use `--no-dev` to omit the default development group. Save a Python example as `first.py` and run `uv run --no-dev python first.py` from the repository root.

Runtime dependencies pulled in automatically:

- [CoolProp](http://www.coolprop.org) · [NumPy](https://numpy.org) · [SciPy](https://scipy.org) · [pandas](https://pandas.pydata.org) · [Matplotlib](https://matplotlib.org)
- [pvlib](https://pvlib-python.readthedocs.io) (PV / solar thermal subsystems) · [pygfunction](https://github.com/MassimoCimmino/pygfunction) (g-function borehole) · [tqdm](https://tqdm.github.io) (progress bars)
- [dartwork-mpl](https://github.com/dartworklabs/dartwork-mpl) (compressor plots and Mollier diagrams)

Optional dev / docs tooling lives behind [PEP 735](https://peps.python.org/pep-0735/) dependency groups, so the runtime install stays lean:

```bash
uv sync --locked --group dev      # ruff, mypy, pytest, pytest-cov
uv sync --locked --group docs     # sphinx + shibuya theme + authoring / UX extensions
```

Optional co-simulation tooling lives behind the `integrations` extra:

```bash
uv sync --locked --no-dev --extra integrations  # pythonfmu, pythonfmu3, and fmpy for FMU adapters
```

The EnergyPlus Python Plugin adapter uses `pyenergyplus`, which is bundled with an EnergyPlus installation rather than published on PyPI.

See the [installation guide](https://bet-lab.github.io/TMHP/getting-started/installation.html) for the full per-group breakdown and the CI-equivalent `--locked` workflow.

---

## Quick start

For grouped model inputs and typed results, see the [configuration API](https://bet-lab.github.io/TMHP/api/configuration.html) and [worked example](https://bet-lab.github.io/TMHP/tutorials/configuration-results.html). To compare sources, follow [heat and cool a room over a day](https://bet-lab.github.io/TMHP/tutorials/heat-and-cool-a-room.html) or [heat water from a ground or water loop](https://bet-lab.github.io/TMHP/tutorials/hot-water-from-a-loop.html); for a year, [calculate annual electricity and COP](https://bet-lab.github.io/TMHP/tutorials/annual-electricity.html).

### Steady-state operating point

The first runnable example uses `AirSourceHeatPumpBoiler` because it is the quantitatively validated reference case and has the smallest input surface. The same refrigerant argument and diagnostic pattern carry over to the other cycle-resolved source/sink families documented below; load inputs and heat-duty output names are model-specific.

```python
from tmhp import AirSourceHeatPumpBoiler

# Build a model — the refrigerant is a constructor argument (default: R290)
ashpb = AirSourceHeatPumpBoiler()

# Steady state: tank at 55 °C, ambient at 5 °C, target condenser duty 8 kW
result = ashpb.analyze_steady(
    T_tank_w=55.0,
    T0=5.0,
    Q_ref_tank=8_000.0,
)

print(f"COP (refrigerant) : {result['cop_ref [-]']:.2f}")
print(f"COP (system)      : {result['cop_sys [-]']:.2f}")
print(f"Heating capacity  : {result['Q_ref_tank [W]'] / 1e3:.2f} kW")
print(f"Compressor power  : {result['E_cmp [W]'] / 1e3:.2f} kW")
print(f"Evap sat. temp.   : {result['T_ref_evap_sat [°C]']:.1f} °C")
print(f"Cond sat. temp.   : {result['T_ref_cond_sat_v [°C]']:.1f} °C")
```

Select a refrigerant with `ref`. TMHP models subcritical single-stage compression. With default hot-water settings, `AirSourceHeatPumpBoiler(ref="R744")` raises `ValueError` during construction. CO₂'s critical temperature (about 31 °C) is below the 40 °C delivery set point. User-defined `HEOS::` mixtures are unsupported.

```python
from tmhp import AirSourceHeatPumpBoiler

ashpb_r32 = AirSourceHeatPumpBoiler(ref="R32")
ashpb_r410 = AirSourceHeatPumpBoiler(ref="R410A")
ashpb_r134a = AirSourceHeatPumpBoiler(ref="R134a")
```

With R32 or R410A the compressor's 65 °C condensing limit leaves about 58 °C for the tank at the rated duty. Above that the boiler reduces its duty, down to its lowest speed at about 63 °C, so it lowers the default thermostat range from 60–65 °C to about 60–63 °C and says so in an `OperatingLimitWarning`.

### Time-stepping dynamic simulation

```python
import numpy as np
from tmhp import AirSourceHeatPumpBoiler

ashpb = AirSourceHeatPumpBoiler()

simulation_period_sec = 24 * 3600
dt_s                  = 60
n_steps               = simulation_period_sec // dt_s

dhw_usage_schedule = np.zeros(n_steps)            # m³/s per step
T0_schedule        = np.full(n_steps, 5.0)        # outdoor °C per step

df = ashpb.analyze_dynamic(
    simulation_period_sec = simulation_period_sec,
    dt_s                  = dt_s,
    T_tank_w_init_C       = 50.0,
    dhw_usage_schedule    = dhw_usage_schedule,
    T0_schedule           = T0_schedule,
)

print(df[["time [h]", "T_tank_w [°C]", "runtime_fraction [-]", "E_tot [W]"]].head())
print("Electricity (kWh)", df["E_tot [W]"].sum() * dt_s / 3.6e6)
```

---

## Models

All five families expose `analyze_steady()` and `analyze_dynamic()`. The latter returns a DataFrame with one row per step. [Column availability](https://bet-lab.github.io/TMHP/results/result-keys.html) depends on the family, method and options. The FMI adapters advance ASHPB one `step()` at a time. For GSHPB, pass the full schedule to `analyze_dynamic()` so the borehole model can use the load history. Calling `step()` on GSHPB raises `NotImplementedError`.

ASHPB always uses one mixed tank and has no `tank_model` argument. Only the base GSHPB supports `tank_model="stratified"` or `"hybrid"`, with an always-full tank and no subsystems.

<details open>
<summary><b>Air-source heat pump boilers (ASHPB)</b></summary>

| Class                     | Description                                   |
| ------------------------- | --------------------------------------------- |
| `AirSourceHeatPumpBoiler` | Core ASHPB — refrigerant cycle + storage tank |
| `ASHPB_STC_preheat`       | + Solar thermal collector preheat             |
| `ASHPB_STC_tank`          | Pumped collector loop charging one mixed tank |
| `ASHPB_PV_ESS`            | + PV + Energy Storage System                  |

</details>

<details open>
<summary><b>Ground-source heat pump boilers (GSHPB)</b></summary>

| Class                        | Description                               |
| ---------------------------- | ----------------------------------------- |
| `GroundSourceHeatPumpBoiler` | Core GSHPB with g-function borehole model |
| `GSHPB_STC_preheat`          | + STC preheat                             |
| `GSHPB_STC_tank`             | Pumped collector loop charging one mixed tank |
| `GSHPB_STC_ground`           | + STC charging the borehole loop          |
| `GSHPB_STC_routed`           | + STC routed per step to tank or ground   |
| `GSHPB_PV_ESS`               | + PV + Energy Storage System              |

</details>

<details open>
<summary><b>Water-source heat pump boiler (WSHPB)</b></summary>

| Class                       | Description         |
| --------------------------- | ------------------- |
| `WaterSourceHeatPumpBoiler` | Water-loop source + DHW tank |

</details>

<details open>
<summary><b>Space-conditioning heat pumps</b></summary>

| Class                  | Description              |
| ---------------------- | ------------------------ |
| `AirSourceHeatPump`    | Air source + building load; `Q_r_iu > 0` cooling, `< 0` heating |
| `GroundSourceHeatPump` | Ground source + building load; `Q_r_iu > 0` cooling, `< 0` heating |
| `GroundSourceHeatPumpEmpirical` | GSHP EquationFit shortcut; not a refrigerant-cycle-core family |

</details>

<details>
<summary><b>Supporting modules</b></summary>

The table lists the public modules the API reference documents. The project layout below also names the other module files, except the private helpers whose names start with an underscore.

| Module                  | Purpose                                                        |
| ----------------------- | -------------------------------------------------------------- |
| `configuration.py`      | Grouped constructor arguments (`build_model`) and grouped result access (`results`) |
| `operating_limits.py`   | `OperatingLimitWarning` and the run totals of stopped and limited steps |
| `standard_conditions.py` | Standard rating conditions and `operating_range()`             |
| `refrigerant.py`        | CoolProp state-point helpers                                   |
| `thermodynamics.py`     | Energy and exergy flows of the cycle                           |
| `compressor_efficiency.py` | Compressor efficiency maps (η_v, η_ov, f_loss) and `CompressorMapScale` |
| `compressor_calibration.py` | Fit of the factor `k_ov` to a catalogue (`calibrate_compressor`) |
| `compressor_plots.py`   | Figures of the compressor maps and of a calibration            |
| `compressor_envelope.py` | Compressor pressure-ratio operating-envelope guard            |
| `reference_state.py`    | Compressor reference state solved from the nameplate capacity  |
| `min_capacity.py`       | Off state of a request without an operating point              |
| `heat_transfer.py`      | ε-NTU heat exchanger calculations                              |
| `heat_exchanger.py`     | Heat-exchanger components: UA scaling, tank coil, air coil and wet coil |
| `hx_fan.py`             | Air-side fan & heat-exchanger model                            |
| `air_properties.py`     | Air density and heat capacity at the coil's air temperature    |
| `defrost.py`            | Outdoor-coil frost and defrost (`DefrostModel`)                |
| `source_fluid.py`       | Source-loop liquid (water or antifreeze), its freezing point and lower limit |
| `ground_defaults.py`    | Capacity-proportional ground-side defaults and sizing checks   |
| `g_function.py`         | Borehole g-function (pygfunction)                              |
| `ground_coupling.py`    | Borehole load-history coupling abstraction                     |
| `ground_superposition.py` | Online-FFT superposition forced on (long runs get it by default) |
| `borehole.py`           | Borehole resistance; single/double U-tube and coaxial pipes    |
| `borefield.py`          | Bore fields at any coordinates and depths, series connections  |
| `borehole_capacity.py`  | Borehole heat capacity, short-time response, fluid transit     |
| `weather.py`            | Outdoor air temperature & weather utilities                    |
| `dhw.py`                | Domestic hot water demand profiles                             |
| `cop.py`                | COP correlations                                               |
| `enex_functions.py`     | Energy / exergy helpers                                        |
| `dynamic_context.py`    | Per-step simulation state                                      |
| `subsystems.py`         | Subsystem composition (STC / PV / UV)                          |
| `stratified_tank.py`    | Multi-node stratified tank backend                             |
| `hybrid_tank.py`        | Hybrid thermocline tank backend                                |
| `simulation_summary.py` | Stdout summary tables                                          |
| `visualization.py`      | Plotting facade                                                |
| `mollier_diagram.py`    | T-h / P-h / T-s plots                                          |
| `integrations/fmu.py`   | FMI 2.0 co-simulation adapter for the current ASHPB `step()` boundary |
| `integrations/fmu3.py`  | FMI 3.0 co-simulation adapter for the current ASHPB `step()` boundary |
| `integrations/energyplus_plugin.py` | EnergyPlus Python Plugin adapter for the current ASHPB steady-state boundary |
| `integrations/geolink.py` | Ground response from a borehole-to-borehole response matrix of the optional `geolink` package |
| `uv_treatment.py`       | UV treatment subsystem                                         |
| `calc_util.py`          | Unit conversions                                               |
| `constants.py`          | Physical constants                                             |

</details>

---

## Validation

The [catalogue parity harness](validation/parity/) runs the default settings against registered manufacturer data. Its documented coverage includes air-to-water `AirSourceHeatPumpBoiler` and air-to-air `AirSourceHeatPump`, heating and cooling, R32/R410A/R290, and multiple manufacturers. Read the [validation report](docs/source/validation/index.rst) for per-unit boundaries, unevaluated points, held catalogues and residual analysis; catalogue standards are not pooled into one interchangeable COP definition.

Committed harness output, default settings applied unchanged, one figure per family (catalogue rating standards are not pooled):

- **air-to-water (`AirSourceHeatPumpBoiler`, 10 units): COP MAPE 6.0 %, bias +1.7 %, 138/153 points**
- **air-to-air (`AirSourceHeatPump`, 5 Daikin units): COP MAPE 8.2 %, bias +0.9 %, 360/360 points**

The compressor efficiencies are the default maps of `tmhp.compressor_efficiency` (`ossorio-r290-2027-01-01`): three maps with ten constants in all, fitted to 134 measured points of one 46 cm³/rev R290 scroll on the power of compressor and inverter together, with the same constants for every unit whatever its refrigerant and compressor. The data start at 30 rev/s; below that speed the maps are extrapolated and the COP at part load runs low against certified units ([compressor map fit and scores](docs/source/validation/compressor-maps.rst)).

Air-to-air cooling is near the catalogues on average (+1.6 %; from +7.2 % at 20 °C to −3.4 % at 40 °C outdoor) with each catalogue row run at its own indoor wet bulb, and the average hides two opposite errors: −13.2 % where the catalogue carries almost no latent load, +13.3 % where it carries the most. Heating carries the EnergyPlus frost and defrost adjustment and comes out even on average (+0.3 % over its 180 points), high at −15 °C (+11.9 %), low from −10 to 0 °C (−1.6 % at −10 °C, −5.8 % at −5 °C and −5.5 % at 0 °C) and near the catalogue where the coil does not frost (+1.6 % at +6 °C). The frost adjustment follows the load on the outdoor coil, which these full-load catalogues do not exercise (the EN 14825 part-load trajectory does: `docs/source/validation/part-load.rst`).

The air-to-water set carries the same frost and defrost adjustment. Its bias is +3.3 % at +7 °C outdoor and above (+2.0 % at +25 °C, where the wet outdoor coil takes latent heat from air at the default relative humidity of 0.84, which the harness does not replace with the catalogues' unstated one), +1.7 % at +2 °C, +1.5 % at -7 °C and -2.8 % below. Without the adjustment the mean is +24 % at +2 °C, +22 % at -7 °C and +11 % at -15 °C. The frost adjustment is evaluated at the evaporating temperature of each operating point, so a unit at part load, which evaporates warmer, collects less frost.

Split by the published injection, the six rotaries without injection — the machines the single-stage cycle represents — run 6.2 % / +4.3 % (84/93 points) and the four injection scrolls 5.7 % / −2.4 % (54/60). Of the 15 air-to-water points not evaluated, 8 run below the published duty, so their COP is not compared with the catalogue's full-load figure: one at the 120 rev/s speed ceiling (because of the frost adjustment), three on the discharge-temperature limit and four of the Samsung unit at 65 °C leaving water on the R32 condensing limit. The other 7, all R32 units in cold air with hot water, do not run: they discharge above `T_dis_max` at every duty tried.

Ground-source, water-source and subsystem-augmented families are not compared against catalogue data.

```bash
uv sync --locked --all-groups
scripts/regen-validation.sh            # every catalogue in parallel, then the site data and figures
uv run python -m validation.parity.run --unit samsung_ehs_mono_ht_r32_14kw   # one unit
```

`validation/results/manifest.json` records the commit, the `src/tmhp` tree, the coefficient version and the Python/CoolProp versions the unit runs shared (each unit's own record is in `validation/results/provenance/`), and `tests/test_validation_results_current.py` fails when the model no longer reproduces them. [validation/README.md](validation/README.md) documents source checksums, extraction, catalogue transcription and the result chain. Manufacturer PDFs are obtained separately and are not committed.

The outdoor-coil default evidence covers dry round-tube-plate-fin packaged equipment; frost, microchannel coils and residential mini-splits lie outside that evidence. Catalogue maximum-capacity conditions require separate interpretation, and high-temperature vapour-injection hardware is outside the single-stage cycle boundary.

Jo, H. & Choi, W., *“Thermodynamic Modeling of Refrigerant Cycle in an Air-Source Heat Pump Boiler and Performance Validation”*, KJACR (2026, in press). Samsung Electronics, *EHS Mono HT Quiet R32 Technical Data Book* (2024). Further catalogue provenance and checksums: [validation/registry/sources.yaml](validation/registry/sources.yaml).

---

## Documentation

The full documentation — getting-started guide, concept pages, tutorials, API reference, and validation report — lives at **<https://bet-lab.github.io/TMHP/>**.

If you're new to the library, start with the [getting-started guide](https://bet-lab.github.io/TMHP/getting-started/) for a path from `uv sync --locked --no-dev` to your first dynamic simulation and a machine of your own size.

---

<details>
<summary><b>Project layout</b></summary>

```text
tmhp/
├── src/tmhp/                # Importable package
│   ├── __init__.py                # Public re-exports
│   │
│   ├── air_source_heat_pump.py            # ASHP (space conditioning)
│   ├── air_source_heat_pump_boiler.py     # ASHPB core
│   ├── ashpb_stc_preheat.py
│   ├── ashpb_stc_tank.py
│   ├── ashpb_pv_ess.py
│   │
│   ├── ground_source_heat_pump.py         # GSHP (space conditioning)
│   ├── ground_source_heat_pump_boiler.py  # GSHPB core
│   ├── gshpb_stc_preheat.py
│   ├── gshpb_stc_tank.py
│   ├── gshpb_stc_ground.py
│   ├── gshpb_stc_routed.py
│   ├── gshpb_pv_ess.py
│   ├── gshp_empirical.py
│   │
│   ├── water_source_heat_pump_boiler.py   # WSHPB core
│   │
│   ├── configuration.py           # Grouped inputs and results
│   ├── operating_limits.py        # Operating-limit warnings and run totals
│   ├── standard_conditions.py     # Rating conditions, operating_range()
│   ├── default_inputs.py          # Catalogue-based default inputs (internal)
│   ├── equipment_presets.py       # Named equipment presets of the adapters (internal)
│   │
│   ├── refrigerant.py             # CoolProp helpers
│   ├── thermodynamics.py          # Cycle analysis
│   ├── compressor_efficiency.py   # Efficiency maps and their scale
│   ├── compressor_calibration.py  # Fit of k_ov to a catalogue
│   ├── compressor_plots.py        # Map and calibration figures
│   ├── compressor_envelope.py     # Pressure-ratio guard
│   ├── compressor_speed.py        # Speed-envelope guard (internal)
│   ├── reference_state.py         # Reference state from the nameplate capacity
│   ├── min_capacity.py            # Off state of a request without an operating point
│   ├── heat_transfer.py           # ε-NTU
│   ├── heat_exchanger.py          # Heat-exchanger components
│   ├── hx_fan.py                  # Air-side fan & heat-exchanger model
│   ├── air_properties.py          # Air density and heat capacity
│   ├── defrost.py                 # Outdoor-coil frost and defrost
│   │
│   ├── source_fluid.py            # Source-loop liquid
│   ├── ground_defaults.py         # Ground-side defaults and sizing checks
│   ├── ground_loop.py             # Borefield bookkeeping (internal)
│   ├── ground_flow_control.py     # Ground-loop flow control helpers (internal)
│   ├── pump.py                    # Pipe loss and pump power (internal)
│   ├── g_function.py              # Borehole g-function
│   ├── ground_coupling.py         # Borehole load-history coupling
│   ├── ground_superposition.py    # Online-FFT superposition forced on
│   ├── borehole.py                # Borehole resistance
│   ├── borefield.py               # Bore fields and series connections
│   ├── borehole_capacity.py       # Borehole heat capacity and fluid transit
│   │
│   ├── weather.py
│   ├── dhw.py
│   ├── cop.py
│   ├── enex_functions.py
│   ├── dynamic_context.py
│   ├── subsystems.py
│   ├── stratified_tank.py
│   ├── hybrid_tank.py
│   ├── simulation_summary.py
│   ├── visualization.py
│   ├── mollier_diagram.py
│   ├── integrations/                # FMI / EnergyPlus / geolink adapters
│   ├── uv_treatment.py
│   ├── calc_util.py
│   └── constants.py
│
├── docs/                          # Sphinx documentation
├── tests/                         # Unit / smoke tests
├── pyproject.toml
├── uv.lock
└── README.md
```

</details>

---

## Cite

If you use this library in academic work, please cite the validation paper and give the tagged version you used, or the commit if it has no tag:

```bibtex
@article{Jo2026Thermodynamic,
  title   = {Thermodynamic Modeling of Refrigerant Cycle in an Air-Source
             Heat Pump Boiler and Performance Validation},
  author  = {Jo, Habin and Choi, Wonjun},
  journal = {Korean Journal of Air-Conditioning and Refrigeration Engineering},
  year    = {2026},
  note    = {in press}
}
```

---

## Related work

- Sister project: [**Energy-Exergy Analysis Engine**](https://github.com/bet-lab/enex-analysis-engine) — an energy / exergy analysis library developed in parallel by the same team. It consumes simulation output from TMHP (or any other source) and computes the second-law balance; the two projects ship as separate packages.

---

## License

MIT License © 2025 betlab (Habin Jo, Wonjun Choi). See [`LICENSE`](LICENSE) for the full text. It does not cover the numbers under `validation/` that come from other publishers' catalogues, papers and reports, nor the fonts and scripts of others in the documentation; [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) lists both.

---

## Acknowledgments

This work was supported by the Korea Authority of Land & Infrastructure Safety (KALIS) grant funded by the Ministry of Land, Infrastructure and Transport (MOLIT) of the Republic of Korea.
