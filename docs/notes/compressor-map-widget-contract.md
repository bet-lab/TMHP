# Compressor-map widget: data and evaluation contract (#253)

The one contract the data generator, the widget and the page follow. Change it here first; the
briefs point to this file and do not restate it.

## Files

| Role | Path |
|---|---|
| Generator | `scripts/data/gen_compressor_map_data.py` (run as `python -m scripts.data.gen_compressor_map_data`) |
| Data (tracked, like `validation-points.json`) | `docs/source/_static/data/compressor-maps.json` |
| Pure evaluator (ES module, no DOM) | `docs/source/_static/js/widgets/compressor-map-model.js` |
| Widget (DOM, drawing) | `docs/source/_static/js/widgets/compressor-map.js` |
| Raw-HTML include | `docs/source/_static/html/compressor_map_widget.html` (`.. raw:: html` `:file:`, as `cycle_widget.html`) |
| Page | `docs/source/concepts/compressor-efficiency.rst` |
| Tests | `tests/test_docs_compressor_map_data.py` |

## JSON (`schema: 3`)

Written with `scripts.data._common.write_json` (`compact`: one line per top-level entry); deterministic (no
timestamps, no commit hashes). Floats are written by Python `repr` and round-trip; the numbers that come out of
CoolProp carry ten significant digits, so the file does not depend on the last bits of a machine's mathematics
library. No NaN: a value that does not exist is `null`.

```jsonc
{
  "schema": 3,
  "coefficient_version": "ossorio-r290-2027-01-01",   // tmhp.compressor_efficiency.COEFFICIENT_VERSION
  "variables": { "PR": "...", "n": "...", "p_c": "...", "w": "..." },   // what each name of `terms` is, with its unit
  "N_ref_rps": 60.0,                            // n = N / N_ref_rps
  "forms": { "eta_ov": "w / S", "eta_v": "S", "f_loss": "S" },          // S = coefficients . terms
  "terms": {                                    // MAP_TERMS, unchanged
    "eta_ov": ["w", "p_c", "p_c/n", "n^2"],
    "eta_v":  ["1", "PR", "PR/n"],
    "f_loss": ["1", "PR", "PR/n"]
  },
  "coefficients": { "eta_ov": [4 floats], "eta_v": [3 floats], "f_loss": [3 floats] },  // MAP_COEFFICIENTS, unchanged
  "domain": {
    "N_rps": [30.0, 110.0],
    "hull_PR_Te": [[PR, T_evap], ...]            // tmhp.compressor_efficiency.DOMAIN.hull_PR_Te.vertices (CCW, as the library holds them)
  },
  "states": {                                    // what eta_ov needs of a refrigerant (tmhp.refrigerant.compression_state)
    "superheat_K": 5.0,
    "T_evap_C": [-30, ..., 25],                  // the whole degrees of the slider
    "refrigerants": {
      "R290": {                                  // and "R32"; one entry per T_evap_C in each list
        "p_evap_bar": [...],
        "PR_max": [...],                         // 14, or the ratio at 0.999 of the critical pressure
        "w_bar": [[16 floats], ...],             // at the Chebyshev points l_k = ln(PR_max) (1 - cos(pi k / 15)) / 2 of l = ln r_p
        "peak_eta_ov": [{ "PR": float, "N_rps": float }, ...]   // where eta_ov is highest over r_p and N
      }
    }
  },
  "measured_refrigerant": "R290",
  "measured_points": [                           // validation/coefficients/<version>/points.csv, all 134 rows, in file order
    { "id": "thesis-r290-001", "T_evap_C": -30.22, "T_cond_C": 39.98, "N_rps": 30.0, "PR": 8.2267,
      "p_cond_bar": 13.69, "w_bar": 3.822, "eta_v": 0.814, "eta_ov": 0.476, "f_loss": 0.213 }
  ],
  "check_points": [                              // evaluated by the library; the JS evaluator must reproduce them
    { "refrigerant": "R290", "PR": 3.0, "N_rps": 70.0, "T_evap_C": 0.0,
      "eta_v": float, "eta_ov": float, "f_loss": float, "in_domain": true }
  ],
  "sources": {                                   // citation keys the page's References section resolves
    "data": "ossorio_thesis_appendix1",
    "same_tests": "ossorio_navarro_2023",
    "published_correlations": "ossorio_2024"
  }
}
```

## Evaluation rules (Python is the reference; JS must agree)

- With `S` the sum of a map's coefficients times its terms: `eta_v = S`, `f_loss = S`, `eta_ov = w / S`. The terms
  are read by name; a name the evaluator does not know throws.
- `p_c = r_p p_evap` and `w` belong to a refrigerant, a whole-degree `T_evap` and `r_p` (`stateAt`). Between the
  tabulated pressure ratios `w` is the polynomial through them (barycentric formula). `eta_ov` has no value where
  `r_p` is not above 1 and where the discharge pressure would be above the critical pressure.
- A measured point is evaluated at its own `p_cond_bar` and `w_bar`, not at the table.
- No isentropic or electromechanical efficiency is derived: the cycle closes the compressor with the three maps
  alone (#274).
- Raw map values are shown and checked **as they are**. The library's range rule (`check_efficiencies`:
  `eta_v > 0` with no upper bound, `0 < eta_ov <= 1`, `0 <= f_loss < 1`; a value outside makes the operating
  point infeasible, nothing is clipped) is a separate fact the widget may annotate but never applies to the
  numbers it reports.
- `in_domain` = `N_rps` in `[30, 110]` **and** `(PR, T_evap)` inside the hull (library `MapDomain.contains`,
  `rtol = 0`). Points exactly on the boundary count as inside, as in the library.
- The two edges of the hull at one `T_evap` (`rpRangeAt`) are points of the boundary, so `in_domain` is true
  for them; the evaluator moves an intersection that rounding left outside back by the last places.
- `PR <= 0`, `N <= 0` or non-finite input: no value (the library raises); JS returns `null`.

## Check points (the generator must include at least these)

| Case (refrigerant, r_p, N, T_evap) | Why it is there |
|---|---|
| (R290, 3.0, 70, 0) and (R32, 3.0, 70, 0) | the same point for two refrigerants: only `eta_ov` differs |
| (R290, 1.0, 70, 0) | no compression: `eta_ov` is `null` |
| (R290, 1.2, 70, 0) | inside the speed range, outside the hull |
| (R290, 3.0, 15, 0) | below 30 rev/s (`rps_min` reaches here) |
| (R290, 3.0, 120, 0) | above 110 rev/s |
| (R290, 12.0, 70, -30) | high lift near the hull edge |
| one hull vertex | boundary counts as inside |
| (R290, 3.0, 70, -10) and (R290, 3.0, 70, 15) | the effect of T_evap on `eta_ov` |
| a grid of ≥ 20 further points for each refrigerant | across PR 1.3–12, N 15–120, T_evap −30…25; `eta_ov` is `null` above the critical pressure |

## Agreement test

`tests/test_docs_compressor_map_data.py`:

1. The JSON's version, coefficients, domain and measured points equal the library and `points.csv`.
2. Regenerating the JSON reproduces the tracked file byte for byte.
3. `node` evaluates every check point through `compressor-map-model.js` and the result matches the JSON
   to relative 1e-9 (absolute 1e-12 near zero; `eta_ov` to relative 1e-6, as `w` is read from a table); `null`
   matches `null`; `in_domain` matches exactly.
4. The edges `rpRangeAt` gives lie in the domain by the library's own test, and `decimalsOf` writes every tick
   in full.
   - `node` missing (3 and 4): skip with the reason **unless** `CI` is set, then fail. (GitHub-hosted Ubuntu runners
     ship `node`.)

`scripts/check_docs_ui.py` (`compressor_map`) looks at the drawn widget at each width: the tables, what the
pointer reads by mouse and by touch and where it is written, the label of the peak and the colour bar.

## Widget conventions (from the compressor-map deck rules, 2026-11-23)

- Pressure ratio is written `r_p` (never PR or Π) in labels and text; speed `N`; evaporating temperature `T_evap`.
- Axis label = `Name (symbol) [unit]`; dimensionless quantities get no `[-]`.
- Colour roles: violet = the map that also depends on the refrigerant and T_evap (η_ov); teal = a map of (r_p, N)
  (η_v, f_loss);
  orange = outside the measured data range only, a darker one for text on the light theme;
  blue sequential = efficiency magnitude in a heatmap; black/foreground diamond = the η_ov peak. Speed lines within one quantity are a single-hue ordinal ramp.
- Measured points sit at their measured coordinates, never jittered. They are shown with their own refrigerant only.
- Theme: Shibuya CSS variables (`--sy-c-*`) with fallbacks, as `cycle_widget.html`; light and dark both work.
- No CDN. D3 comes from the self-hosted bundle `docs/source/_static/js/lib/d3.v7.custom.min.js`
  (`D3_BUILD.md`); it lacks `contours` and the colour interpolators. Either extend the bundle by the
  documented procedure or draw those parts without D3.
- Width: works from 320 px to the content column; no horizontal page scroll.
- A reading never lays an opaque box over a drawing. In the heatmap it is text with a light edge around its letters,
  inside the frame, on the side with the fewest measured points; the marks it still meets fade, and a cross or a ring
  shows the place read. The values of the curves stand in a row over each panel, in all three at once, and the pressure
  ratio read stands in the row of the axis numbers.
- The tables under the drawings hold what the pointer reads, for a reader without one: the map at the edges and the
  middle of the domain for every drawn speed, and the measured points near the slider's temperature with their
  residuals. The first table evaluates the map at the coordinates it prints. The second evaluates it at the measured
  ones, and prints r_p to three decimals: that rounding moves the map value by less than the last digit printed.

## Out of scope for #253

Sliders for the scale factors of `CompressorMapScale` (`k_v`, `k_ov`, `k_f`; `tmhp.calibrate_compressor`) are not
part of this widget.
