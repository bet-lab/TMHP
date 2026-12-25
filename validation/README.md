# `validation/` — where TMHP's automatic choices come from

## COP definition and historical outputs

Physics-based space-conditioning ASHP/GSHP results through commit `c5d673e`
use **coil-duty COP**, `Q_ref_iu / E_tot`, including archived CSVs and figures
in this directory. They remain historical evidence. New runs use final indoor
air delivery, `abs(Q_a_iu_out - Q_a_iu_in) / E_tot`, with fan heat included
once in the outlet. `results/<slug>.csv`, `results/provenance/<slug>.json`,
`results/summary.csv` and `results/manifest.json` are regenerated together by
`scripts/regen-validation.sh`. Each unit run records its own provenance (commit,
uncommitted edits, `src/tmhp` and `validation/parity` tree hashes, coefficient
version, Python/CoolProp/platform, time); the summary refuses units whose
records disagree and the manifest carries what they share.
`tests/test_validation_results_current.py` reruns every point of every catalogue
(757 points, about 21 s) and fails when the code no longer reproduces the
committed numbers. `manifest.json`'s `src_tmhp_tree` is the tree the results came
from; it may lag `src/tmhp` as long as that rerun still matches, and
`scripts/regen-validation.sh --parity-only` (about 12 s) moves it forward.
The certified A→D gradient the part-load tests compare with is committed as
`data/keymark_en14825_gradient.csv` (quantiles of COP(D)/COP(A) over the Heat
Pump Keymark population, from hplib `125c2ef6`) with its provenance in
`data/provenance/keymark_en14825_gradient.json`; rebuild both with
`python -m validation.extraction.keymark_gradient`. Other result folders under `results/`
and `data/` are one-off studies. Each carries a provenance record
(`results/<study>/provenance.json`, `data/provenance/<study>.json`, written by
`validation/study_provenance.py`): the script and command, the commit and source
trees, and the model settings the study chose explicitly (a study of the running
cycle passes `defrost=False` rather than inheriting the default). `tests/test_study_results_current.py` reruns a sample of each cheap
study, and of the model-drawn docs figures (`docs/source/_static/provenance/`),
against the committed numbers; a record with `"status": "dated"` says why that
study was not rerun. Check the record before using a study for a current
system-COP comparison. Coil-based capacity,
requested/delivered PLR and catalogue-specific COP boundaries remain separate.
DHW and empirical models keep their existing definitions. See
`docs/source/models/ashp.rst` and `gshp.rst` for electrical boundaries,
direction checks and seasonal aggregation.

TMHP decides a lot on the user's behalf. Give it a capacity and a refrigerant
and it produces heat-exchanger conductances, a compressor displacement and a
rated air flow. That convenience is only worth having if each of those numbers
can be traced to a published document rather than to somebody's judgement, and
if a reader can rerun the step that produced it.

This directory is that trace. It holds three things:

| | what it is | tracked? |
|---|---|---|
| `evidence/` | the source documents themselves | **no** — publisher PDFs are not redistributable |
| `registry/sources.yaml` | what each document is, where to get it, its sha256 | yes |
| `extraction/`, `data/` | the scripts that read them and the numbers that come out | yes |

A reader who obtains the same document from the manufacturer and gets the same
checksum is running on identical bytes. Everything under `data/` then follows
from those bytes by the scripts in `extraction/`.

## The chain, in order

```
uv run python -m validation.extraction.dt_convention      # L1  the method is an identity
uv run python -m validation.extraction.en328_inversion    # L2/L3 evaporator practice
uv run python -m validation.extraction.env327_inversion   # L2/L3 condenser practice
uv run python -m validation.extraction.trane_geometry     # L5  independent geometric route
uv run python -m validation.extraction.ua_transfer_law    # L6/L7 the capacity rule of this route
```

Each script prints its own result and writes a CSV under `data/`. They are
ordered but independent: any one can be rerun alone, and the last one fails
loudly if an earlier output is missing rather than silently using a stale file.

This chain is the component-catalogue route to a coil conductance, and its
result is `UA_ou = hp_capacity / 5` (`data/ua_default_derivation.json`,
`recommended_divisor`). It is not where the library's default comes from. The
default outdoor coil takes a rating-point LMTD, 5.0 K as a condenser
(`LMTD_ou_cond_rated`) and 6.5 K as an evaporator (`LMTD_ou_evap_rated`), and
its conductance is `UA = hp_capacity / LMTD` (`RATED_LMTD_DEFAULTS_K` in
`tmhp.default_inputs`). Those two values are the earlier default conductances
of the approach-temperature rule of `default_inputs/hx_approach` — a
leaving-end approach of 2.73 K as a condenser and 2.82 K as an evaporator,
fitted to the saturation temperatures printed for the outdoor units of split
and air-to-water heat pumps — written as `hp_capacity / UA` over 5 to 16 kW
and rounded to 0.5 K. For the default 4 kW `AirSourceHeatPump` that rule gives
`UA_ou_rated` = 800 W/K, where `hp_capacity / 5` gives 800 W/K. The
condensing LMTD of 5.0 K and the divisor of this route give the same
conductance from different evidence. `docs/source/validation/defaults.rst`
describes both routes.

### Why it is built this way

Published literature reports the conductance of *particular machines*. Nobody
publishes a conductance-per-unit-capacity rule, which is what a model that
sizes its own heat exchangers actually needs. Component heat-exchanger
catalogues close that gap, because a manufacturer rates an entire range at one
declared condition: models of different capacity land on a common operating
point, so conductance per unit duty becomes comparable across the range by
construction.

Inverting such a catalogue is not a fit. When the refrigerant side changes
phase the capacity-rate ratio vanishes, the LMTD and effectiveness-NTU
statements coincide, and the declared triple (duty, air volume flow, rating
temperature difference) pins the conductance exactly. There is no parameter to
adjust, so the result is either right or the table was misread —
`dt_convention` proves the first part and the effectiveness guard in
`_inversion.ua_from_declared_rating` catches the second.

## Adding a catalogue

The process is fixed; `docs/source/contributing/adding-a-catalogue.rst` gives
it in full, with the catalogue schema. In short:

1. **Put the document in `evidence/`** under `catalogs/`, `pdfs/`, `data/` or
   `screens/`. Nothing here is committed.
2. **Register it**: add an entry to the `DESCRIBED` map in
   `extraction/build_registry.py` — title, publisher, document id, the rating
   condition it declares, and where a reader can obtain it — then run
   `uv run python -m validation.extraction.build_registry`. A document with no
   entry is listed under `unused_archive`, which is the audit trail for
   "nobody has checked this file yet". The command rewrites
   `registry/sources.yaml` from the whole evidence tree and stops, leaving the
   registry untouched, if any described document is missing. Without the full
   archive, add the `DESCRIBED` entry only and say in the pull request that the
   registry has to be rebuilt.
3. **Transcribe the operating grid** into `catalogs/<slug>.yaml` (schema:
   `docs/source/contributing/adding-a-catalogue.rst`). One file per outdoor unit:
   nameplate, refrigerant, rating standard and status, the declared
   displacement if the manufacturer publishes one, and the temperature grid
   with its target capacity and power. To look at the new unit alone, run
   `uv run python -m validation.parity.run --unit <slug> --no-summary
   --results-dir <scratch directory>` with a directory outside the repository.
4. **Commit the catalogue, then regenerate every unit**:
   `scripts/regen-validation.sh --parity-only`. It applies TMHP's *default*
   rules unchanged — that is the point of the exercise — and replaces
   `results/<slug>.csv`, `results/provenance/`, `results/summary.csv` and
   `results/manifest.json` as a set. Do not run `--unit <slug>` against
   `results/`: the summary refuses units whose provenance records differ in
   code or environment, and one new unit beside results made from other model
   code or in another environment is refused. `results/manifest.json` records
   Linux x86-64, Python 3.13 and CoolProp 7.2.0 for the committed results.
   Regenerate on Linux x86-64 with Python 3.12 and CoolProp 7.2.0.
   Regeneration rewrites the provenance of every unit
   (step 4 of `docs/source/contributing/adding-a-catalogue.rst`).
   `scripts/regen-validation.sh` without `--parity-only` also reruns the
   studies and figures, and needs the gitignored
   `data/keymark_en14825_declared.csv`, built from the hplib records under
   `evidence/data/hplib/csv/`.
5. **Refresh what is read from the results**:
   `uv run python -m scripts.data.gen_validation_data`,
   `uv run python -m validation.parity.rated_point` (Gate A) and
   `uv run python -m scripts.validation.parity_figure`.
6. **Update the figures quoted in the text** of
   `docs/source/validation/index.rst`, `ashpb-parity.rst`, `ashp-parity.rst`
   and `calibrated.rst` beside it, the repository `README.md` and the
   discharge-control counts on
   `docs/source/concepts/shared/discharge-limit.rst`, until
   `tests/test_validation_docs_alignment.py`,
   `tests/test_discharge_control_page.py`,
   `tests/test_validation_results_current.py` and
   `tests/test_study_results_current.py` pass.
7. **Commit** `results/`, the regenerated
   `docs/source/_static/data/validation-*.json` and parity figure,
   `registry/sources.yaml` if you rebuilt it, and the page edits. Pushing to `main` rebuilds the documentation site.

Step 4 is where the discipline lives. A catalogue is a *validation* set, never
a calibration set: no parameter is tuned to the unit being tested. Values the
manufacturer publishes about the machine itself — displacement, rated air flow —
are inputs, not tuning. Everything else comes from the defaults derived here.

## What is deliberately not claimed

The component-catalogue chain above is established for dry,
round-tube-plate-fin outdoor coils of packaged equipment. The approach rule
that sets the default rests on the outdoor coils (fin-and-tube, propeller fan)
of wall-mounted, ducted and other split units and of air-to-water units, so
residential mini-splits are inside its evidence. Frosted coils are outside
both, and neither contains a coil identified as microchannel. `trane_geometry`
prints the sensitivity of its result to every quantity it had to declare rather
than to read, and the largest of those — the refrigerant-side film coefficient —
moves the answer by −19 % to +59 %. That is the honest width of the geometric
route, and it is why neither rule rests on it.
