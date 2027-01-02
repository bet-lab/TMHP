# Default compressor efficiency maps: Ossorio R290 scroll, PR quadratics for eta_v and f_loss (2026-11-30)

> **Replaced on 2027-01-01 by `ossorio-r290-2027-01-01/`** (#442): three equations with ten constants in all instead
> of these polynomials with 21. This folder is kept as a record. `validation/compressor_maps/ossorio_te/` now writes
> the newer folder; the commands below, and the comparison scripts `form_compare.py`, `form_review.py` and
> `te_error_figures.py`, run at commit `5d73f074`, the last one before the change.

The library's default compressor efficiency models (`src/tmhp/compressor_efficiency.py`,
`COEFFICIENT_VERSION = "ossorio-r290-2026-11-30"`). They replace `ossorio-r290-te-2026-11-21/`, whose
three maps were all cubic in ln PR. Same data, same axes; only the pressure-ratio basis of `eta_v` and
`f_loss` changes (#247). BITZER data are not used.

## Data

`ossorio_thesis_r290_134.csv` is the file of `ossorio-r290-te-2026-11-21/`, unchanged: 134 measured
points of a 46 cm3/rev R290 scroll compressor at 30, 50, 70, 90 and 110 rev/s with a superheat of about
10 K (R. J. Ossorio Santiago, *Modelling of Heat Pumps Working with Variable-Speed Compressors*, PhD
thesis, Universitat Politecnica de Valencia, 2024, doi:10.4995/Thesis/10251/203104, Appendix 1, PDF
pp. 244-252; the tests of Compressor A of Ossorio & Navarro-Peris (2023), Appl. Therm. Eng. 230:120725). The electrical
input is **compressor plus inverter**. The source, the extraction and the check against the author's
tabulated efficiencies are described in the README of `ossorio-r290-te-2026-11-21/`.

`points.csv` is written by `validation/compressor_maps/ossorio_te/fit.py` and equals the earlier
archive's file byte for byte:

    eta_v  = m_dot / (rho_1 V N)
    eta_ov = m_dot (h_2s - h_1) / W
    f_loss = 1 - m_dot (h_2 - h_1) / W        h_2 from the measured discharge temperature

## Maps

With the speed `N` in rev/s and the evaporating saturation temperature `T_e` in degrees C, both as they are:

    eta_v  = c . [1, PR, PR^2, N, N^2, PR N, T_e]
    f_loss = c . [1, PR, PR^2, N, N^2, PR N]
    eta_ov = c . [1, l, l^2, l^3, N, N^2, l N, T_e]        l = ln PR

The terms of each map are recorded beside its coefficients (`coefficients.json`, `terms`), and the library
reads its basis from them (`MAP_TERMS`). The cycle uses the three maps as they are (#274): `m_dot = rho_1 V N
eta_v`, `E_cmp = m_dot (h_2s - h_1) / eta_ov`, `Q_loss = f_loss E_cmp` and `h_2 = h_1 + (E_cmp - Q_loss) /
m_dot`; no isentropic or electromechanical efficiency is defined. (Until #274 it evaluated them as the textbook
split, `eta_v`, `1 - f_loss` and `eta_ov / (1 - f_loss)`, which gave the same cycle.)

| map | RMSE | 10-fold CV RMSE | largest error |
|---|---|---|---|
| eta_v | 0.0074 | 0.0080 | 0.025 |
| eta_ov | 0.0206 | 0.0221 | 0.075 |
| f_loss | 0.0122 | 0.0129 | 0.035 |

`eta_ov` is the earlier map itself (same terms, same coefficients).

## Why this basis (#247)

`validation/compressor_maps/ossorio_te/form_compare.py` fitted each candidate to the 134 points and scored
it with the folds of `fit.py` (`form_compare/scores.json`). 10-fold CV RMSE:

| map | ln PR cubic (8 / 8 / 7 terms) | ln PR quadratic | PR quadratic (7 / 7 / 6 terms) | adopted |
|---|---|---|---|---|
| eta_v | 0.0081 | 0.0082 | **0.0080** | PR quadratic |
| eta_ov | **0.0221** | 0.0298 | 0.0503 | ln PR cubic |
| f_loss | 0.0149 | 0.0146 | **0.0129** | PR quadratic |

- **eta_v and f_loss:** the PR quadratic does as well or better with one term fewer. Nothing recorded why the
  logarithm was used (#218 compared ln PR forms only with the PR-N quadratic of #90). For `eta_v` the change is
  a simplification, not a gain in accuracy (0.0081 against 0.0080; betlab-master, #247).
- **eta_ov:** the measured overall efficiency rises steeply at low pressure ratios and falls slowly at high
  ones. A polynomial in PR leaves an error that leans with the pressure ratio, and its CV error is 2.3 times
  that of the ln PR cubic, so `eta_ov` keeps the cubic.
- **Electrical input:** for a given mass flow between given states it depends on `eta_ov` alone
  (`E_cmp = m_dot (h_2s - h_1) / eta_ov`), and `eta_ov` is the earlier map. This archive still moves it through
  the speed. At a given speed the new `eta_v` changes the mass flow, and the input with it. At a given mass flow
  it changes the speed, on which `eta_ov` depends: over the 134 measured conditions the input moves by a median
  0.01 % and at most 0.3 %. At a given duty the change is as small: at the 749 catalogue points that deliver the
  requested duty (17 units), the system power in the results regenerated for #247 (commit `e7b540b8`) differs
  from the results before by a median 0.02 % and at most 0.5 %.

Inside the data domain (6000 random points, `form_review.py`), against the earlier maps: `eta_v` moves by a
median 0.0006 (largest 0.005), `f_loss` by a median 0.0016 (largest 0.017), and the gas's enthalpy rise over
the isentropic one, `(h_2 - h_1) / (h_2s - h_1) = (1 - f_loss) / eta_ov`, by a median 0.18 % (largest 2.2 %).
The mass flow follows `eta_v`; the discharge enthalpy, and with it the discharge temperature and the condenser
duty at a given compressor state, follows `(1 - f_loss) / eta_ov`.

## Why the evaporating temperature

As in the earlier archive, `eta_v` and `eta_ov` carry a T_e term and `f_loss` does not.
`validation/compressor_maps/ossorio_te/te_error_figures.py`, each map in its own basis (F test of the one
added term):

| map | RMSE, PR-N / with T_e | MAPE, PR-N / with T_e | 10-fold CV RMSE, PR-N / with T_e | F, p |
|---|---|---|---|---|
| eta_ov | 0.0335 / 0.0206 | 4.7 % / 2.9 % | 0.0345 / 0.0221 (−36 %) | F(1, 126) 206, 3e-28 |
| eta_v | 0.0143 / 0.0074 | 1.3 % / 0.6 % | 0.0149 / 0.0080 (−46 %) | F(1, 127) 343, 7e-38 |
| f_loss | 0.0122 / 0.0121 | 8.5 % / 8.2 % | 0.0129 / 0.0128 (−1 %) | F(1, 127) 2.9, 0.09 |

The data domain feeds the `efficiency_extrapolated` flag only and is that of the earlier archive: the speeds
30-110 rev/s and the convex (PR, T_e) hull of the points. Outside it the maps are followed as they are.

## The comparison that chose the axes

The axes (PR, N, T_e) were chosen in #218. That evidence stays in `ossorio-r290-te-2026-11-21/comparison/`
and its README; `figures/catalogue_fit` and `figures/correlation_points_on_quadratic` here are drawn from it
and are the same as there.

## Figures

`validation/compressor_maps/ossorio_te/figures.py` draws the data figures in the dartwork-mpl `scientific`
preset, 17 cm wide, as PNG and PDF in `figures/`. The figures carry no titles; the captions are here.

| file | caption |
|---|---|
| `map_pipeline` | How the 134 measured test points become the maps. Upper three rows: measured flow, power and speed, with the CoolProp states from the measured T_e, T_c, suction and discharge temperatures, give three efficiencies per point (the fit targets). Lower rows: measured T_e, T_c and N give the pressure ratio and the terms PR (ln PR for η_ov), N (rev/s) and T_e (°C), the last two as they are (the axes). Least squares joins them into the three maps: f_loss and η_v quadratic in PR, η_ov cubic in ln PR. Accent: the evaporating temperature; it reaches η_ov and η_v, not f_loss. |
| `cycle_use` | How the cycle uses the three maps at the operating point the solver tries (redrawn for #274). η_v sets the mass flow ṁ = ρ_1 V N η_v, η_ov the electrical input E_cmp = ṁ(h_2s − h_1)/η_ov, and f_loss the heat the shell gives off, Q_loss = f_loss E_cmp; the discharge enthalpy follows from the energy balance, h_2 = h_1 + (E_cmp − Q_loss)/ṁ. |
| `map_heatmaps` | a–i: the maps at T_e = −20 / 0 / 20 °C (columns) for η_v, η_ov and f_loss (rows), with the measured points at that T_e on the same colour scale. Pale: outside the data. f_loss has no T_e term. |
| `map_slices` | a–i: the maps at 30 / 70 / 110 rev/s (columns) against the measured points coloured by T_e; solid at T_e = −20 / 0 / 20 °C inside the data, dotted outside it; dashed, the PR–N quadratic of 2026-11-01. |
| `te_residuals` | a, b: measured minus map for η_ov and η_v against T_e, each map in its own basis without (circles) and with the T_e term (triangles); same 134 points, spread by up to ±1.2 K so that they do not overlap. |
| `te_error_parity` | a–d: measured against map for η_ov (a, b) and η_v (c, d), coloured by T_e; left without, right with the T_e term. |
| `correlation_points_on_quadratic` | The PR–N quadratic of 2026-11-01 against the Ossorio 2024 correlation it was fitted to (#218 evidence, as in the earlier archive). |
| `catalogue_fit` | Fujitsu ASYG30LMTA calibration of the four candidates of #218 (as in the earlier archive). |

`map_pipeline` and `cycle_use` are drawn with the betlab Figure System kit; their scripts are kept in
`validation/compressor_maps/ossorio_te/concept/` (they run inside the kit, not here). `cycle_use` is copied
from the earlier archive; `map_pipeline` was redrawn for this basis, and the kit's layout lint passes on it.

## Reproduce

    uv run python -m validation.compressor_maps.ossorio_te.fit               # points.csv, coefficients.json
    uv run python -m validation.compressor_maps.ossorio_te.emit              # constants of the library module
    uv run python -m validation.compressor_maps.ossorio_te.figures           # data figures
    uv run python -m validation.compressor_maps.ossorio_te.te_error_figures  # te_error_parity, T_e table
    uv run python -m validation.compressor_maps.ossorio_te.form_compare      # #247 comparison (reads the earlier archive)

`tests/test_compressor_default_map.py` checks that the library block equals this archive, that the archive
refits from `points.csv`, that the library basis is the fit's design matrix, and that the maps reproduce the
archived errors.
