"""The procedures and figures of the validation pages against the harness, the loader and the defaults.

``docs/source/validation/adding-a-catalogue.rst`` and ``validation/README.md``
tell a contributor how to add a catalogue: the example file must load, the
fields it shows must be the ones the loader reads, and the commands must be
ones that work (a single ``--unit`` run against the committed results is
refused by the summary, so the pages route to ``--parity-only``).
``validation/README.md`` also states which rule sets the outdoor-coil
default, with its figures; ``docs/source/validation/part-load.rst`` names
the untracked evidence the Keymark extraction reads.
"""

from __future__ import annotations

import json
import re
import warnings
from pathlib import Path

import pytest
import yaml
from validation.extraction import keymark_declared
from validation.parity import run as parity_run
from validation.parity.spec import (
    ALLOWED_PUBLISHED_INPUTS,
    CATALOG_STATUSES,
    RATING_STANDARDS,
    Catalog,
    OperatingPoint,
    load,
    load_all,
)

import tmhp
from tests._docs_figures import flat as _flat
from tests._docs_figures import quotes as _quotes
from tests._docs_figures import sentence as _sentence

ROOT = Path(__file__).resolve().parents[1]
ADDING = ROOT / "docs" / "source" / "validation" / "adding-a-catalogue.rst"
INDEX = ROOT / "docs" / "source" / "validation" / "index.rst"
PART_LOAD = ROOT / "docs" / "source" / "validation" / "part-load.rst"
README = ROOT / "validation" / "README.md"
REGEN = ROOT / "scripts" / "regen-validation.sh"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _yaml_example(page: str) -> str:
    start = page.index(".. code-block:: yaml", page.index("The catalogue file"))
    lines = page[start:].splitlines()[1:]
    block = []
    for line in lines:
        if line and not line.startswith(" "):
            break
        block.append(line)
    return "\n".join(line[4:] for line in block)


# ---------------------------------------------------------------------------
# The catalogue file
# ---------------------------------------------------------------------------


def test_the_example_catalogue_loads_and_shows_the_header_fields() -> None:
    page = _read(ADDING)
    raw = yaml.safe_load(_yaml_example(page))
    for key in ("rating_standard", "status"):
        assert key in raw, key
    assert "# hold_reason:" in _yaml_example(page)
    assert set(raw["published_inputs"]) <= ALLOWED_PUBLISHED_INPUTS
    points = tuple(OperatingPoint(**p) for p in raw.pop("points"))
    catalog = Catalog(points=points, **raw)
    assert catalog.rating_standard in RATING_STANDARDS and catalog.status in CATALOG_STATUSES
    # The example is an extract of the committed file, not an invented one:
    # its header, its source and every operating point it shows.
    committed = load(ROOT / "validation" / "catalogs" / f"{catalog.slug}.yaml")
    for name in (
        "name",
        "manufacturer",
        "model_class",
        "refrigerant",
        "nominal_capacity_kW",
        "cop_definition",
        "rating_standard",
        "status",
        "published_inputs",
    ):
        assert getattr(catalog, name) == getattr(committed, name), name
    for key in ("document", "table"):
        assert catalog.source[key] == committed.source[key], key
    rows = {point.id: point for point in committed.points}
    assert points and all(point == rows[point.id] for point in points)
    assert f"# two of the file's {len(committed.points)} rows" in page
    # The comments list exactly what the loader accepts.
    comment = re.search(r"rating_standard: .*# (.*)$", _yaml_example(page), flags=re.MULTILINE).group(1)
    assert set(comment.split(" | ")) == RATING_STANDARDS
    comment = re.search(r"status: .*# (.*)$", _yaml_example(page), flags=re.MULTILINE).group(1)
    assert set(comment.split(" | ")) == CATALOG_STATUSES


def test_a_file_without_a_standard_is_unknown_and_a_held_file_needs_a_reason() -> None:
    """What the field descriptions say about the defaults and the hold rule."""
    page = _flat(_read(ADDING))
    assert "A file without the field is ``unknown``." in page
    assert Catalog.__dataclass_fields__["rating_standard"].default == "unknown"
    assert Catalog.__dataclass_fields__["status"].default == "adopted"
    with pytest.raises(ValueError, match="hold_reason"):
        Catalog(
            slug="x",
            name="x",
            manufacturer="x",
            model_class="ASHPB",
            refrigerant="R32",
            nominal_capacity_kW=1.0,
            points=(),
            status="hold",
        )
    # "The adopted air-to-water catalogues state no standard and form the unknown group."
    a2w = [c for c in load_all() if c.model_class == "ASHPB" and c.status == "adopted"]
    assert a2w and {c.rating_standard for c in a2w} == {"unknown"}


# ---------------------------------------------------------------------------
# The procedure
# ---------------------------------------------------------------------------


def test_the_procedure_routes_through_a_full_parity_regeneration() -> None:
    script = _read(REGEN)
    assert "--parity-only)" in script  # the option exists
    assert "keymark_en14825_declared.csv" in script and "exit 1" in script  # the full run needs the evidence
    for path in (ADDING, README, INDEX):
        text = _flat(_read(path))
        assert "regen-validation.sh --parity-only" in text, path.name
        # Every single-unit run the page suggests stays out of the committed results.
        for command in re.findall(r"validation\.parity\.run --unit <slug>[^`\n]*", text):
            assert "--no-summary --results-dir <scratch directory>" in command, (path.name, command)
    # The refusal the pages quote is the harness's own message.
    with pytest.raises(SystemExit, match="the unit results were not produced by the same code and environment"):
        parity_run.common_provenance(
            [
                {"slug": "a", **dict.fromkeys(parity_run.MUST_AGREE, "x")},
                {"slug": "b", **dict.fromkeys(parity_run.MUST_AGREE, "x"), "src_tmhp_tree": "y"},
            ]
        )
    assert '"the unit results were not produced by the same code and environment"' in _flat(_read(ADDING))
    # The dirty scope the page lists is the harness's.
    listed = re.search(r"uncommitted edits under (.*?), the Python", _flat(_read(ADDING))).group(1)
    assert set(re.findall(r"``([^`]+)``", listed)) == set(parity_run.SOURCE_PATHS)


def test_the_pages_name_the_environment_the_results_were_made_in() -> None:
    """The regeneration environment the pages give is the one the committed manifest records."""
    manifest = json.loads((ROOT / "validation" / "results" / "manifest.json").read_text(encoding="utf-8"))
    page = _flat(_read(ADDING))
    platform, python, coolprop = re.search(
        r"``validation/results/manifest\.json`` records it: (.+?), Python (\S+) and CoolProp (\S+), the version",
        page,
    ).groups()
    assert {"Linux on x86-64": "Linux-x86_64"}[platform] == manifest["platform"]
    assert manifest["python"].split(".")[:2] == python.split(".")
    assert coolprop == manifest["coolprop"]
    lock = _read(ROOT / "uv.lock")
    assert re.search(rf'name = "coolprop"\nversion = "{re.escape(coolprop)}"', lock)
    assert f"uv sync --locked --all-groups --python {python}" in page
    readme = _flat(_read(README))
    readme_platform, readme_python, readme_coolprop = re.search(
        r"Regenerate on (.+?) with Python (\S+) and CoolProp (\S+), the environment `results/manifest\.json` records",
        readme,
    ).groups()
    assert {"Linux x86-64": "Linux-x86_64"}[readme_platform] == manifest["platform"]
    assert (readme_python, readme_coolprop) == (python, manifest["coolprop"])
    # No workflow regenerates the results, as the page says.
    assert "No CI job regenerates the results." in page
    for workflow in (ROOT / ".github" / "workflows").glob("*.yml"):
        text = _read(workflow)
        assert "regen-validation" not in text and "validation.parity.run" not in text, workflow.name
    # The relative allowance the page quotes is the results test's.
    assert "allows a relative 1e-6" in page
    assert "rel=1e-6" in _read(ROOT / "tests" / "test_validation_results_current.py")


def test_the_registry_needs_the_whole_archive() -> None:
    from validation.extraction import build_registry

    source = Path(build_registry.__file__).read_text(encoding="utf-8")
    assert "described document(s) missing" in source and "The registry was left untouched" in source
    assert "it needs every document the ``DESCRIBED`` map lists" in _flat(_read(ADDING))


def test_readme_points_at_the_schema_that_exists() -> None:
    text = _read(README)
    assert "catalogs/README.md" not in text
    assert "docs/source/validation/adding-a-catalogue.rst" in text
    assert ADDING.is_file()


# ---------------------------------------------------------------------------
# Which rule sets the outdoor coil
# ---------------------------------------------------------------------------


def test_readme_names_the_approach_rule_as_the_outdoor_coil_default() -> None:
    text = _flat(_read(README))
    assert "the default itself" not in text
    assert "lie outside the evidence" not in text
    regression = json.loads((Path(tmhp.__file__).parent / "data" / "hx_approach_regression.json").read_text())
    condensing, evaporating = _sentence(text, "a leaving-end approach of {} K as a condenser and {} K as an evaporator")
    _quotes(condensing, regression["strata"]["outdoor_coil|fin_tube|condensing"]["law"]["dT_out_K"], "condenser")
    _quotes(evaporating, regression["strata"]["outdoor_coil|fin_tube|evaporating"]["law"]["dT_out_K"], "evaporator")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ashp = tmhp.AirSourceHeatPump()
    divisor = json.loads((ROOT / "validation" / "data" / "ua_default_derivation.json").read_text())[
        "recommended_divisor"
    ]
    assert f"`UA_ou = hp_capacity / {divisor:g}`" in text
    capacity, ua, route = _sentence(
        text, "For the default {} kW `AirSourceHeatPump` that rule gives `UA_ou_rated` = {} W/K, where"
    ) + _sentence(text, "`hp_capacity / 5` gives {} W/K.")
    _quotes(capacity, ashp.hp_capacity / 1000.0, "capacity")
    _quotes(ua, ashp.UA_ou_rated, "UA_ou_rated")
    _quotes(route, ashp.hp_capacity / divisor, "component-catalogue route")
    assert "outdoor_coil|fin_tube|condensing" in ashp.default_input_estimates["UA_ou_rated"].key


# ---------------------------------------------------------------------------
# Untracked evidence of the part-load page
# ---------------------------------------------------------------------------


def test_part_load_page_names_the_keymark_evidence() -> None:
    text = _flat(_read(PART_LOAD))
    expected = keymark_declared.CSV_DIR.relative_to(ROOT).as_posix() + "/"
    assert text.count(f"``{expected}``") >= 2  # in the box and under Reproduce
    for committed in (keymark_declared.OUT_SUMMARY, keymark_declared.OUT_A2A_SUMMARY):
        name = committed.relative_to(ROOT).as_posix()
        assert f"``{name}``" in text and committed.is_file(), name
