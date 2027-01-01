# Compressor efficiency coefficient archive

One folder per release of the library's default compressor efficiency models.

`ossorio-r290-2027-01-01/` is the fit behind the maps the library ships
(`src/tmhp/compressor_efficiency.py`,
`COEFFICIENT_VERSION = "ossorio-r290-2027-01-01"`): three equations with ten
constants in all, fitted to 134 measured points of one R290 scroll (#217,
#442). Its README describes the fit and compares it with the release before;
`validation/compressor_maps/ossorio_te/emit.py` writes the constants of the
library module from it.

`ossorio-r290-2026-11-30/` is the release before: polynomials in the pressure
ratio, the speed and the evaporating temperature with 21 constants, `eta_v`
and `f_loss` quadratic in the pressure ratio and `eta_ov` cubic in its
logarithm (#218, #247). `ossorio-r290-te-2026-11-21/` is the one before that,
with all three maps cubic in ln PR; its folder keeps the data extraction notes
and the comparison that chose the axes (`comparison/`, #218). The pipeline
writes the newest folder only; an older one is reproduced at the commit named
in its README.

The earlier releases are records. Their maps are no longer in the library.
Until #274 the code that evaluated them was kept in `recorded_maps/` for the
studies that compared against them and for the tests whose scenarios were
recorded on them (#164, #222); since #274 a model takes no efficiencies of its
own, only scale factors on the shipped maps, so nothing can run them and that
code was removed (it is in the history before that change).

Removed (#222): BITZER compressor data are not used in TMHP. The archives fitted
with them -- `semi-empirical-2026-11-15/` (the release before 2026-11-21, discarded by
#217, with its pipeline `validation/compressor_maps/semi_empirical/`) and
`BITZER-three-C3-absolute-N-2026-10-06/` (the quadratic map of 2026-10-06) --
the BITZER pilot
`validation/bitzer_efficiency_pilot/` (raw points, extraction conditions and
source versions in its `metadata/`) and
`validation/data/compressor_maps/bitzer_highpr_raw.csv` are in the history at
commit `7a3a9436`. The BITZER data were not part of the NAS transfer of the
compressor originals (`validation/registry/nas-transfer-compressor-20261116.json`,
#185); their provenance record is the pilot's `metadata/` at that commit.

- `v2026-09-24/` -- the correlations of 2026-09-24 (a textbook split into
  isentropic, volumetric and electromechanical efficiencies, which TMHP no
  longer defines, #274). The table and the paragraphs below describe that
  archive.
- `v2026-09-15/`, `v2026-09-15b/` -- older sets. Their evaluation code
  (`v2026-09-15b/frozen_forms.py`, and `v1-legacy/legacy_forms.py` of the set
  before) was removed with #274.

| file | content |
| --- | --- |
| `coefficients.json` | fitted coefficients, estimator and decision notes |
| `fit_results.json`, `model_selection.csv`, `selected.json` | candidate structures and the selected one |
| `loco_pooled.csv`, `loco_strata.csv` | leave-one-compressor-out cross-validation |
| `within_machine_contrasts.csv` | per-machine speed contrasts (fixed-effects rule R4) |
| `split.json`, `data_sources.csv`, `manifest.json` | train/test split, data provenance, run manifest |

The pipeline that produced it (`validation/compressor_maps/`: `fit.py`,
`cv.py`, `split.py`, `emit_coefficients.py`, parsers under `parse/`) was
removed with #274 and is in the history before that change. Its input points
are kept under `validation/data/compressor_maps/`.

Ported from PR #52 with two omissions: the archive's `figures/` (17 MB,
regenerable) and `compressor_maps/final_figures.py`, which depends on
validation analyses (`fixed_boundary_plr`, `parity`) that are not in this
repository yet. Earlier coefficient versions remain on the PR #52 branch.
