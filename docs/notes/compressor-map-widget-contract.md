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

## JSON (`schema: 2`)

Written with `scripts.data._common.write_json`; deterministic (no timestamps, no commit hashes); floats
written by Python `repr` round-trip (full precision). No NaN: a value that does not exist is `null`.

```jsonc
{
  "schema": 2,
  "coefficient_version": "ossorio-r290-2026-11-30",   // tmhp.compressor_efficiency.COEFFICIENT_VERSION
  "variables": {
    "PR": "pressure ratio r_p = P_cmp,out / P_cmp,in",
    "l": "natural log of the pressure ratio, ln r_p",
    "N": "shaft speed [rev/s], as is",
    "T_evap": "evaporating saturation temperature [degC], as is"
  },
  "terms": {                                    // MAP_TERMS in the widget's notation, the order of the coefficients
    "eta_ov": ["1", "l", "l^2", "l^3", "N", "N^2", "l*N", "T_evap"],
    "eta_v":  ["1", "PR", "PR^2", "N", "N^2", "PR*N", "T_evap"],
    "f_loss": ["1", "PR", "PR^2", "N", "N^2", "PR*N"]
  },
  "coefficients": { "eta_ov": [8 floats], "eta_v": [7 floats], "f_loss": [6 floats] },  // MAP_COEFFICIENTS, unchanged
  "domain": {
    "N_rps": [30.0, 110.0],
    "hull_PR_Te": [[PR, T_evap], ...]            // tmhp.compressor_efficiency.DOMAIN.hull_PR_Te.vertices (CCW, as the library holds them)
  },
  "peak_eta_ov": { "PR": float, "N_rps": float },  // argmax of eta_ov over (PR, N) inside the data domain at T_evap = 0, found numerically;
                                                   // the T_evap term is additive, so the location does not depend on T_evap
  "measured_points": [                           // validation/coefficients/<version>/points.csv, all 134 rows, in file order
    { "id": "thesis-r290-001", "T_evap_C": -30.22, "T_cond_C": 39.98, "N_rps": 30.0, "PR": 8.2267,
      "eta_v": 0.814, "eta_ov": 0.476, "f_loss": 0.213 }
  ],
  "check_points": [                              // evaluated by the library; the JS evaluator must reproduce them
    { "PR": 3.785, "N_rps": 70.0, "T_evap_C": 0.0,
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

- Each map is its coefficients dotted with its terms, read by name from `terms` (the generator translates the
  library's `MAP_TERMS` and stops on a name it does not know). Today, with `l = ln(PR)`:
  `eta_v = c_v · [1, PR, PR², N, N², PR·N, T_evap]`, `f_loss = c_f · [1, PR, PR², N, N², PR·N]`,
  `eta_ov = c_ov · [1, l, l², l³, N, N², l·N, T_evap]`.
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
- `PR <= 0` or non-finite input: no value (the library raises); JS returns `null`.

## Check points (the generator must include at least these)

| Case | Why it is there |
|---|---|
| (3.785, 70, 0) | the η_ov peak |
| (1.5, 70, 25) | η_v > 1 (≈ 1.014): the widget must show it raw |
| (1.0, 70, 0) | l = 0 |
| (1.2, 70, 0) | inside the speed range, outside the hull |
| (3.0, 15, 0) | below 30 rev/s (`rps_min` reaches here) |
| (3.0, 120, 0) | above 110 rev/s |
| (12.0, 70, -30) | high lift near the hull edge |
| one hull vertex | boundary counts as inside |
| (3.0, 70, -10) and (3.0, 70, 15) | the T_evap effect the module docstring quotes (0.62 → 0.69) |
| a grid of ≥ 20 further points | across PR 1.3–12, N 15–120, T_evap −30…25 |

## Agreement test

`tests/test_docs_compressor_map_data.py`:

1. The JSON's version, coefficients, domain and measured points equal the library and `points.csv`.
2. Regenerating the JSON reproduces the tracked file byte for byte.
3. `node` evaluates every check point through `compressor-map-model.js` and the result matches the JSON
   to relative 1e-9 (absolute 1e-12 near zero); `null` matches `null`; `in_domain` matches exactly.
4. The edges `rpRangeAt` gives lie in the domain by the library's own test, and `decimalsOf` writes every tick
   in full.
   - `node` missing (3 and 4): skip with the reason **unless** `CI` is set, then fail. (GitHub-hosted Ubuntu runners
     ship `node`.)

`scripts/check_docs_ui.py` (`compressor_map`) looks at the drawn widget at each width: the tables, what the
pointer reads by mouse and by touch and where it is written, the label of the peak and the colour bar.

## Widget conventions (from the compressor-map deck rules, 2026-11-23)

- Pressure ratio is written `r_p` (never PR or Π) in labels and text; speed `N`; evaporating temperature `T_evap`.
- Axis label = `Name (symbol) [unit]`; dimensionless quantities get no `[-]`.
- Colour roles: violet = a map of (r_p, N, T_evap) (η_v, η_ov); teal = a map of (r_p, N) (f_loss);
  orange = outside the measured data range only, a darker one for text on the light theme;
  blue sequential = efficiency magnitude in a heatmap; black/foreground diamond = the η_ov peak. Speed lines within one quantity are a single-hue ordinal ramp.
- Measured points sit at their measured coordinates, never jittered.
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

Sliders for the scale factors of `CompressorMapScale` (`k_v`, `k_ov`, `k_f` and the shape factors; #189,
`tmhp.calibrate_compressor`) are not part of this widget.
