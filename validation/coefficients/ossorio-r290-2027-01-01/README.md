# Default compressor efficiency maps: Ossorio R290 scroll, ten constants (2027-01-01)

The library's default compressor efficiency models (`src/tmhp/compressor_efficiency.py`,
`COEFFICIENT_VERSION = "ossorio-r290-2027-01-01"`). They replace the polynomials of `ossorio-r290-2026-11-30/`
(8 + 7 + 6 = 21 constants) with 4 + 3 + 3 = 10 constants fitted to the same data (#442). BITZER data are not used.

## Data

`ossorio_thesis_r290_134.csv` is the file of `ossorio-r290-2026-11-30/`, unchanged: 134 measured points of a
46 cm3/rev R290 scroll compressor at 30, 50, 70, 90 and 110 rev/s with a superheat of about 10 K (R. J. Ossorio
Santiago, *Modelling of Heat Pumps Working with Variable-Speed Compressors*, PhD thesis, Universitat Politecnica de
Valencia, 2024, doi:10.4995/Thesis/10251/203104, Appendix 1, PDF pp. 244-252; the tests of Compressor A of Ossorio &
Navarro-Peris (2023), Appl. Therm. Eng. 230:120725). The electrical input is **compressor plus inverter**. The
source, the extraction and the check against the author's tabulated efficiencies are described in the README of
`ossorio-r290-te-2026-11-21/`.

`points.csv` is written by `validation/compressor_maps/ossorio_te/fit.py` with CoolProp HEOS (Propane). The columns of
the earlier archive are unchanged; `p_cond_bar` and `w_bar` are new:

    eta_v      = m_dot / (rho_1 V N)
    eta_ov     = m_dot (h_2s - h_1) / W
    f_loss     = 1 - m_dot (h_2 - h_1) / W        h_2 from the measured discharge temperature
    p_cond_bar = discharge pressure [bar]
    w_bar      = rho_1 (h_2s - h_1)               isentropic compression work of 1 m3 of suction gas [bar]

1 bar = 100 kJ/m3.

## Maps

With `n = N / (60 rev/s)`, the pressure ratio `PR`, the discharge pressure `p_c` [bar] and the work `w` [bar]:

    w / eta_ov = 0.5031 w + 0.2180 p_c + 0.1028 p_c / n + 0.7223 n^2
    eta_v      = 1.00753 - 0.00928 PR - 0.00564 PR / n
    f_loss     = 0.09583 - 0.00279 PR + 0.00839 PR / n

`coefficients.json` holds the constants in full. `w / eta_ov` is the electrical input per 1 m3 of suction gas, and the
equation is linear in its constants. Each row of its fit is weighted by `eta_ov^2 / w`, so that the sum of squares is,
to first order, that of the error of `eta_ov` itself. `eta_v` and `f_loss` are ordinary least squares.

`w` and `p_c` belong to the refrigerant. At one pressure ratio and speed the overall efficiency therefore depends on
the refrigerant and on the evaporating temperature, with the same four constants for all of them. `eta_v` and `f_loss`
do not.

| map | constants | RMSE | RMSE at a left-out condition | largest error |
|---|---|---|---|---|
| eta_v | 3 | 0.0158 | 0.0171 | 0.049 |
| eta_ov | 4 | 0.0236 | 0.0245 | 0.070 |
| f_loss | 3 | 0.0118 | 0.0123 | 0.036 |

*RMSE at a left-out condition: the constants are fitted without one test condition (one pair of evaporating and
condensing temperatures, 27 in all) and the error is taken at that condition; every condition is left out once.*

The cycle uses the three maps as they are (#274): `m_dot = rho_1 V N eta_v`, `E_cmp = m_dot (h_2s - h_1) / eta_ov`,
`Q_loss = f_loss E_cmp` and `h_2 = h_1 + (E_cmp - Q_loss) / m_dot`.

The data domain feeds the `efficiency_extrapolated` flag only and is that of the earlier archive: the speeds 30-110
rev/s and the convex (PR, T_e) hull of the points. Outside it the maps are followed as they are. Between pressure
ratios 1.05 and 12, speeds 10 and 120 rev/s and evaporating temperatures -30 and 25 degC, `eta_ov` stays between 0 and
1 for R290 and R32.

## Comparison with the 21 constants (#442)

`validation/compressor_maps/ossorio_te/compare.py` fits each form to the 134 points and judges it at the left-out
conditions and on other compressors (`comparison.json`, with the error of each of them). For another compressor one
level factor is fitted (`k_ov`, `k_v` or `k_f` of `CompressorMapScale`), so that only the shape of the map is judged.

| map | form | constants | RMSE at a left-out condition [percentage points] | error on other compressors |
|---|---|---|---|---|
| eta_ov | cubic in ln PR, with T_e (2026-11-30) | 8 | 2.55 | 7.06 % |
| eta_ov | the same without T_e | 7 | 3.75 | 6.31 % |
| eta_ov | **this archive** | 4 | 2.45 | 5.64 % |
| eta_ov | this archive, with a T_e term | 5 | 2.57 | 5.38 % |
| eta_v | quadratic in PR, with T_e (2026-11-30) | 7 | 0.82 | 4.65 % |
| eta_v | **this archive** | 3 | 1.71 | 4.67 % |
| f_loss | quadratic in PR (2026-11-30) | 6 | 1.31 | 2.62 percentage points |
| f_loss | **this archive** | 3 | 1.23 | 2.68 percentage points |

*Error on other compressors: mean over the sets of one compressor with one refrigerant (11 sets; 5 for `f_loss`) of
the RMS of the ln error for `eta_ov` and `eta_v`, and of the RMSE for `f_loss`. The sets are from AHRI AREP reports 11,
21, 26 and 39, Cuevas & Lebrun (2009), Ossorio et al. (2019) and Shao et al. (2004); none has vapour injection.*

- **eta_ov:** half the constants, and smaller errors on both data sets. On the other compressors the error is smaller
  for 10 of the 11 sets; the exception is the R290 rotary compressor of Ossorio et al. (2019), 2.01 to 3.15 %. A term
  in the evaporating temperature does not lower the error at the left-out conditions, so there is none.
- **eta_v:** the error on the R290 data doubles, and that on other compressors does not change. The COP at a given
  capacity hardly depends on `eta_v`: the speed makes up for it.
- **f_loss:** the same errors with half the constants.

What the change does to the COP of the models is in `CHANGELOG.md`, and what it does to a calibration is in
`validation/results/calibration/`.

## Figures

`validation/compressor_maps/ossorio_te/figures.py` draws the data figures in the dartwork-mpl `scientific` preset,
17 cm wide, as PNG and PDF in `figures/`. The figures carry no titles; the captions are here.

| file | caption |
|---|---|
| `map_slices` | The maps at 30 / 70 / 110 rev/s (columns) against the measured points coloured by T_e. η_ov: one curve per evaporating temperature (−20 / 0 / 20 °C, R290), solid inside the data and dotted outside it. η_v and f_loss: one curve, the same at every evaporating temperature. |
| `parity` | a–f: map against measured value for the 134 points, coloured by T_e, with the RMSE of the fit; top the maps of 2026-11-30, bottom these. |
| `other_compressors` | Error of η_ov on each of the 11 other compressor–refrigerant sets, with the 21-constant maps and with these, after one level factor for each set. |
| `cycle_use` | How the cycle uses the three maps at the operating point the solver tries. η_v sets the mass flow ṁ = ρ_1 V N η_v, η_ov the electrical input E_cmp = ṁ(h_2s − h_1)/η_ov, and f_loss the heat the shell gives off, Q_loss = f_loss E_cmp; the discharge enthalpy follows from the energy balance, h_2 = h_1 + (E_cmp − Q_loss)/ṁ. |

`cycle_use` was drawn with the betlab Figure System kit
(`validation/compressor_maps/ossorio_te/concept/MP2_cycle_use.py`, which runs inside the kit, not here). The file here
is that drawing of the 2026-11-30 archive with the arguments of the maps rewritten.

## Reproduce

    uv run python -m validation.compressor_maps.ossorio_te.fit       # points.csv, coefficients.json
    uv run python -m validation.compressor_maps.ossorio_te.emit      # constants of the library module
    uv run python -m validation.compressor_maps.ossorio_te.compare   # comparison.json
    uv run python -m validation.compressor_maps.ossorio_te.figures   # data figures

`tests/test_compressor_default_map.py` checks that the library block equals this archive, that the archive refits from
`points.csv`, that the library evaluates the equations above, and that the maps reproduce the archived errors.
