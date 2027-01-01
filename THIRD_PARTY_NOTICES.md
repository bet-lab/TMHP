# Third-party notices

TMHP is distributed under the MIT License (see `LICENSE`). The files listed
below contain or derive from software, fonts and data distributed under their
own terms. The MIT License of TMHP does not cover those parts.

## EnergyPlus version 24.2.0 plant fixture

`tests/energyplus/plant.idf` adapts the EnergyPlus version 24.2.0
`testfiles/PlantLoadProfile.idf` example to a TMHP-controlled heating loop.
The fixture's copyright notice, conditions, and disclaimer are reproduced in
`tests/energyplus/ENERGYPLUS-LICENSE.txt`.

## geolink

- Project: geolink (bet-lab/geolink), a ground thermal response research library
- License: MIT
- Copyright line (verbatim from the license):

  > Copyright (c) 2026 betlab

TMHP files that derive from geolink:

| Path | Relation |
| --- | --- |
| `src/tmhp/borehole_capacity.py` | The equivalent-cylinder borehole section (`EquivalentCylinderBorehole`, `CapacityStepResponse`, the finite-volume grid and backward-Euler march, the analytical line-source and hollow-cylinder wall responses) is ported from `src/geolink/borehole/equivalent_cylinder.py` at revision `4ff6238`: conductivity mapping only, with the target resistance supplied by the caller. The fluid-transit response, the dynamic g-function and the model hooks in the same file are original to TMHP. |

No other geolink source is included. `src/tmhp/integrations/geolink.py` calls
geolink at run time when it is installed and contains none of its code.

Full license text of geolink:

```
MIT License

Copyright (c) 2026 betlab

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Heat Pump Keymark records, via hplib

- Source: [hplib](https://github.com/FZJ-IEK3-VSA/hplib) (Forschungszentrum
  Juelich), `input/csv` at commit `125c2ef6c3fc38043368daac1352557fd2a90106`,
  doi:10.5281/zenodo.5521597. The CSV files republish the declared values of the
  Heat Pump Keymark certificates published by the European Heat Pump Association.
- License of the software and bundled documents: MIT. Copyright line (verbatim
  from the license):

  > Copyright (c) 2021 Tjarko Tjaden, Hauke Hoops, RE-Lab-Projects

  hplib's README places the database CSV files it builds from these records under
  CC BY 4.0.

TMHP contains no hplib code. It contains values of single certificates, by
manufacturer and model, and statistics computed from the records:

| Path | Relation |
| --- | --- |
| `validation/data/keymark_en14825_summary.csv`, `validation/data/keymark_en14825_gradient.csv` | Quantiles of the declared COP of the air-to-water population, and of its COP(D)/COP(A) ratio. |
| `validation/data/keymark_a2a_declared.csv`, `validation/data/keymark_a2a_summary.csv` | Declared EN 14825 heating and cooling values of the air-to-air certificates (38 rows), and their statistics. |
| `validation/data/auxiliary_power/keymark_pto_air_to_water.csv`, `validation/data/auxiliary_power/keymark_pto_air_to_air.csv` | Rated capacity and input, design load and the powers in thermostat-off, standby, off and crankcase-heater mode, one row for each certified model (8,676 and 19 rows). |

`validation/data/provenance/keymark_en14825_gradient.json` records the commit,
the archive checksum and the input checksum of the gradient file; the extraction
code is `validation/extraction/keymark_declared.py` and
`validation/extraction/keymark_gradient.py`. The CC BY 4.0 statement in hplib's
README is about the database files it builds. The rows here come from its
`input/csv`.

## Numbers from catalogues, papers and test reports

The validation compares TMHP with numbers that other publishers printed, and the
default inputs are regressions on such numbers. The files below hold values
transcribed from their tables. TMHP grants no rights in them: the terms of each
publisher apply, and many publishers' terms of use restrict copying. The source
documents themselves are not in the repository.

| Path | Numbers from | Where each document is named |
| --- | --- | --- |
| `validation/catalogs/`, `validation/results/` | Performance tables of Daikin, Fujitsu, Panasonic and Samsung units | Each YAML file of `validation/catalogs/` |
| `validation/default_inputs/` | Catalogues, data books and manuals of heat pump and compressor manufacturers, and AHRI, ORNL and KTH reports | `sources.json` in each of its three folders |
| `validation/data/compressor_maps/` | AHRI Low-GWP AREP test reports, journal papers and a Highly catalogue | `validation/registry/sources.yaml` |
| `validation/coefficients/ossorio-r290-2027-01-01/`, `validation/coefficients/ossorio-r290-2026-11-30/`, `validation/coefficients/ossorio-r290-te-2026-11-21/` | R. J. Ossorio Santiago, *Modelling of Heat Pumps Working with Variable-Speed Compressors*, PhD thesis, Universitat Politècnica de València, 2024, [doi:10.4995/Thesis/10251/203104](https://doi.org/10.4995/Thesis/10251/203104), Appendix 1; for the comparison, the coefficients of Ossorio, Marchante-Avellaneda & Navarro-Peris (2024), [doi:10.1016/j.applthermaleng.2024.122666](https://doi.org/10.1016/j.applthermaleng.2024.122666), and a Fujitsu catalogue | The README of each folder |
| `validation/data/en328_evaporator_inversion.csv`, `validation/data/env327_condenser_inversion.csv`, `validation/data/trane_precedent_geometry.csv`, `validation/data/hp_outdoor_coil_ua_geometry.csv` | Heat exchanger catalogues of Alfa Laval, GEA Searle, Güntner and LU-VE, and Trane product data | `validation/registry/sources.yaml` |
| `validation/lg_kssjb481a_255/results/` | An LG Electronics engineering manual | `validation/lg_kssjb481a_255/README.md` |

One file is under an open licence.
`validation/data/inverter_efficiency_ossorio2023.csv` holds measurements of
R. Ossorio and E. Navarro-Peris, *Testing of variable-speed scroll compressors and
their inverters for the evaluation of compact energy consumption models*, Applied
Thermal Engineering 230 (2023) 120725,
[doi:10.1016/j.applthermaleng.2023.120725](https://doi.org/10.1016/j.applthermaleng.2023.120725),
supplementary data mmc2, under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). TMHP took the points of
its three inverters into one table.

## Fonts and scripts of the documentation

These files are served with the documentation.

| Path | Work | Licence |
| --- | --- | --- |
| `docs/source/_static/fonts/Inter*.woff2` | Inter 4.001, Copyright 2016 The Inter Project Authors | SIL Open Font License 1.1, `docs/source/_static/fonts/Inter-OFL.txt` |
| `docs/source/_static/fonts/JetBrainsMono*.woff2` | JetBrains Mono 2.304, Copyright 2020 The JetBrains Mono Project Authors | SIL Open Font License 1.1, `docs/source/_static/fonts/JetBrainsMono-OFL.txt` |
| `docs/source/_static/js/lib/d3.v7.custom.min.js` | Modules of D3 7, Copyright Mike Bostock; d3-ease also Copyright 2001 Robert Penner | ISC; d3-ease BSD 3-Clause; `docs/source/_static/js/lib/D3-LICENSE.txt` |
| `docs/source/_static/js/lib/cytoscape.min.js` | Cytoscape.js 3.30.0, Copyright The Cytoscape Consortium | MIT, in the head of the file |

## Methods implemented from the literature (no code included)

- **Equivalent-radius mapping** of the borehole section, `r_eq = sqrt(n) r_po`,
  after Xu and Spitler (2006). GHEDesigner (BSD-3-Clause) implements the same
  mapping; geolink compared its implementation with GHEDesigner's short
  time-step response. Neither geolink's ported file nor TMHP contains
  GHEDesigner code.
- **Multipole borehole resistances, g-functions and pipe networks** are
  computed by calling [pygfunction](https://github.com/MassimoCimmino/pygfunction)
  (BSD-3-Clause), a run-time dependency. geolink's own port of pygfunction's
  multipole and U-tube models was *not* brought into TMHP.
