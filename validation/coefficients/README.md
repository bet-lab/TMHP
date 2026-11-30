# Compressor efficiency coefficient archive

One folder per release of the library's default compressor efficiency models.

`ossorio-r290-2026-11-30/` is the fit behind the maps the library ships
(`src/tmhp/compressor_efficiency.py`,
`COEFFICIENT_VERSION = "ossorio-r290-2026-11-30"`): three polynomial maps in
the pressure ratio, the speed and the evaporating temperature, fitted to 134
measured points of one R290 scroll (#217, #218); `eta_v` and `f_loss` are
quadratic in the pressure ratio, `eta_ov` cubic in its logarithm (#247). Its
README describes the fit and why this basis;
`validation/compressor_maps/ossorio_te/emit.py` writes the constants of the
library module from it.

`ossorio-r290-te-2026-11-21/` is the release before: the same data and axes,
all three maps cubic in ln PR. Its folder keeps the data extraction notes and
the comparison that chose the axes (`comparison/`, #218). The pipeline now
writes the newer folder; this one is reproduced at the commit that made it.

The earlier releases are records. Their maps are no longer in the library; the
code that evaluates them is kept, number for number, in `recorded_maps/` for
the validation studies that compare against them and for the tests whose
scenarios were recorded on machines built with them (#164). `recorded_maps/`
also records `ossorio-r290-te-2026-11-21`, read from its archive, so that the
scenarios of the tests (marker `earlier_defaults`, `tests/conftest.py`) do not
move when the library's maps change (#222).

Removed (#222): BITZER compressor data are not used in TMHP. The archives fitted
with them -- `semi-empirical-2026-11-15/` (the release before 2026-11-21, discarded by
#217, with its pipeline `validation/compressor_maps/semi_empirical/`) and
`BITZER-three-C3-absolute-N-2026-10-06/` (the quadratic map of 2026-10-06, with
`recorded_maps/bitzer_quadratic_2026_10_06.py`) -- the BITZER pilot
`validation/bitzer_efficiency_pilot/` (raw points, extraction conditions and
source versions in its `metadata/`) and
`validation/data/compressor_maps/bitzer_highpr_raw.csv` are in the history at
commit `7a3a9436`. The BITZER data were not part of the NAS transfer of the
compressor originals (`validation/registry/nas-transfer-compressor-20261116.json`,
#185); their provenance record is the pilot's `metadata/` at that commit.

- `v2026-09-24/` -- the correlations of 2026-09-24
  (`recorded_maps/v2026_09_24.py`). The constants there are the fitted values
  rounded for publication (largest relative difference ~1e-4). The table and
  the paragraphs below describe that archive.
- `v2026-09-15/`, `v2026-09-15b/`, `v1-legacy/` -- older sets. The studies
  that compare against them load `v2026-09-15b/frozen_forms.py` and
  `v1-legacy/legacy_forms.py` from those folders.

| file | content |
| --- | --- |
| `coefficients.json` | fitted coefficients, estimator and decision notes |
| `fit_results.json`, `model_selection.csv`, `selected.json` | candidate structures and the selected one |
| `loco_pooled.csv`, `loco_strata.csv` | leave-one-compressor-out cross-validation |
| `within_machine_contrasts.csv` | per-machine speed contrasts (fixed-effects rule R4) |
| `split.json`, `data_sources.csv`, `manifest.json` | train/test split, data provenance, run manifest |

The pipeline that produced it is `validation/compressor_maps/` (`fit.py`,
`cv.py`, `split.py`, `emit_coefficients.py`; parsers under `parse/`). Its input
points under `validation/data/compressor_maps/` are regenerated from the
untracked evidence documents, which are not redistributable.

Ported from PR #52 with two omissions: the archive's `figures/` (17 MB,
regenerable) and `compressor_maps/final_figures.py`, which depends on
validation analyses (`fixed_boundary_plr`, `parity`) that are not in this
repository yet. Earlier coefficient versions remain on the PR #52 branch.
