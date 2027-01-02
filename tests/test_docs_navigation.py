"""Moved documentation pages keep their old addresses working.

``docs/source/conf.py`` maps each moved page's old address to its new one
(``redirects``), and ``docs/source/_templates/moved-page.html`` sends a reader on,
with the section anchor. An anchor follows the page when its heading kept its
text; the template maps the few that did not. This checks the map against the
source tree: an old page is gone, its new page exists, and every anchor the
template maps would otherwise be lost. The lists below name the old addresses
and the mapped anchors on their own, so a row dropped from either map fails
here. ``scripts/check_docs_ui.py`` follows the same addresses in a browser on a
built site, with and without JavaScript.
"""

from __future__ import annotations

import ast
import posixpath
import re
import unicodedata
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS = REPO_ROOT / "docs" / "source"


def _conf_value(name: str) -> object:
    """A literal assigned at the top level of conf.py, read without running it."""
    tree = ast.parse((DOCS / "conf.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"conf.py does not set {name}")


REDIRECTS: dict[str, str] = _conf_value("redirects")  # type: ignore[assignment]
SECTIONS: dict[str, dict[str, str]] = _conf_value("moved_sections")  # type: ignore[assignment]
RENAMED: dict[str, dict[str, str]] = _conf_value("renamed_sections")  # type: ignore[assignment]
RENUMBERED: dict[str, dict[str, str]] = _conf_value("renumbered_captions")  # type: ignore[assignment]
TEMPLATE = DOCS / str(_conf_value("redirect_html_template_file"))

#: Every page that moved, and the document its old address opens.
MOVED = {
    "concepts/result-keys": "results/result-keys",
    "concepts/failure-reason-semantics": "results/failure-reasons",
    "developer/reference-operating-limits": "results/operating-limits",
    "models/reference-state": "concepts/shared/compressor",
    "models/ground-response": "concepts/shared/ground-response",
    "models/ground-flow": "concepts/shared/ground-flow",
    "validation/adding-a-catalogue": "contributing/adding-a-catalogue",
    # Became three pages; the How-to list links all three.
    "tutorials/source-workflows": "tutorials/index",
}

#: The old anchors whose heading did not survive on the page the old address opens, and where each goes.
MAPPED = {
    ("tutorials/source-workflows", "heating-and-cooling-over-a-day"): "tutorials/heat-and-cool-a-room",
    ("tutorials/source-workflows", "ground-source-space-conditioning"): (
        "tutorials/heat-and-cool-a-room#ground-source-space-conditioning"
    ),
    ("tutorials/source-workflows", "annual-electricity"): "tutorials/annual-electricity",
    ("tutorials/source-workflows", "annual-heating-and-cooling-electricity"): "tutorials/annual-electricity",
    ("tutorials/source-workflows", "hot-water-from-the-ground-or-a-water-loop"): "tutorials/hot-water-from-a-loop",
    ("developer/reference-operating-limits", "developer-reference-naming-rules"): "contributing/naming",
}


#: Sections that left a page which is still there: (old page, old anchor) and the page it went to, with the anchor
#: it opens there (none: the top of the page).
MOVED_SECTIONS = {
    ("concepts/models/ashp", "ashp-frost"): "concepts/shared/frost#ashp-frost",
    ("concepts/models/ashp", "ashp-frost-coil"): "concepts/shared/frost#ashp-frost-coil",
    ("concepts/models/ashp", "ashp-frost-adjustment"): "concepts/shared/frost#ashp-frost-adjustment",
    ("concepts/models/ashp", "ashp-frost-load"): "concepts/shared/frost#ashp-frost-load",
    ("concepts/models/ashp", "ashp-frost-load-cop"): "concepts/shared/frost#ashp-frost-load-cop",
    ("concepts/models/ashp", "ashp-frost-dry"): "concepts/shared/frost#ashp-frost-dry",
    ("concepts/models/ashp", "ashp-frost-band"): "concepts/shared/frost#ashp-frost-band",
    ("concepts/models/ashp", "ashp-frost-band-cop"): "concepts/shared/frost#ashp-frost-band-cop",
    ("concepts/models/ashp", "ashp-frost-band-capacity"): "concepts/shared/frost#ashp-frost-band-capacity",
    ("concepts/models/ashp", "ashp-frost-band-figure"): "concepts/shared/frost#ashp-frost-band-figure",
    ("concepts/models/ashp", "ashp-frost-season-energy"): "concepts/shared/frost#ashp-frost-season-energy",
    ("concepts/models/ashpb", "solar-preheat-example"): "tutorials/solar-preheat",
    ("concepts/models/ashpb", "ashpb-frost"): "concepts/shared/frost#ashpb-frost",
    ("concepts/models/ashpb", "ashpb-frost-example"): "concepts/shared/frost#ashpb-frost-example",
    ("concepts/models/ashpb", "ashpb-solar-inputs"): "concepts/shared/subsystems#ashpb-solar-inputs",
    (
        "concepts/models/ashpb",
        "solar-inputs-and-the-collector-model",
    ): "concepts/shared/subsystems#solar-inputs-and-the-collector-model",
    ("concepts/models/ashpb", "ashpb-stc-preheat"): "concepts/shared/subsystems#ashpb-stc-preheat",
    ("concepts/models/ashpb", "stc-preheat"): "concepts/shared/subsystems#stc-preheat",
    ("concepts/models/ashpb", "the-solar-preheat-circuit"): "concepts/shared/subsystems#the-solar-preheat-circuit",
    ("concepts/models/ashpb", "stc-tank-loop"): "concepts/shared/subsystems#stc-tank-loop",
    ("concepts/models/ashpb", "the-solar-tank-loop"): "concepts/shared/subsystems#the-solar-tank-loop",
    ("concepts/models/ashpb", "uv-lamp"): "concepts/shared/subsystems#uv-lamp",
    ("concepts/models/ashpb", "pv-ess"): "concepts/shared/subsystems#pv-ess",
    ("concepts/models/ashpb", "solar-power-and-a-battery"): "concepts/shared/subsystems#solar-power-and-a-battery",
    ("concepts/models/ashpb", "ashpb-pv-ess-balance"): "concepts/shared/subsystems#ashpb-pv-ess-balance",
    (
        "concepts/models/ashpb",
        "ashpb-compressor-calibration",
    ): "tutorials/calibrate-compressor#ashpb-compressor-calibration",
    ("concepts/models/ashpb", "calibrating-the-compressor-to-a-catalogue"): "tutorials/calibrate-compressor",
    ("concepts/models/ashpb", "id1"): "concepts/shared/condensing-limit-charging#charging-verdicts-dry-coil",
    ("concepts/models/gshpb", "gshpb-tank-backends"): "concepts/shared/tank#gshpb-tank-backends",
    ("concepts/models/gshpb", "tank-backends"): "concepts/shared/tank#gshpb-tank-backends",
    ("concepts/models/gshpb", "source-fluid"): "concepts/shared/loop-liquid#source-fluid",
    ("concepts/models/gshpb", "ground-loop-liquid-and-its-freezing-limit"): "concepts/shared/loop-liquid",
    ("concepts/models/gshpb", "stc-preheat"): "concepts/shared/subsystems#stc-preheat",
    ("concepts/models/gshpb", "the-solar-preheat-circuit"): "concepts/shared/subsystems#the-solar-preheat-circuit",
    ("concepts/models/gshpb", "stc-tank-loop"): "concepts/shared/subsystems#stc-tank-loop",
    ("concepts/models/gshpb", "the-solar-tank-loop"): "concepts/shared/subsystems#the-solar-tank-loop",
    ("concepts/models/gshpb", "pv-ess"): "concepts/shared/subsystems#pv-ess",
    ("concepts/models/gshpb", "solar-power-and-a-battery"): "concepts/shared/subsystems#solar-power-and-a-battery",
    ("concepts/models/gshpb", "gshpb-g-function-figure"): "concepts/shared/bore-fields#ground-fields-chart",
    ("concepts/shared/ground-response", "checks"): "validation/ground-response",
    ("concepts/shared/ground-response", "bore-fields-and-pipe-configurations"): "concepts/shared/bore-fields",
    ("concepts/shared/ground-response", "id4"): "validation/ground-response#ground-response-part-step-error",
    ("concepts/shared/ground-response", "id5"): "validation/ground-response#ground-response-checks-chart",
    ("concepts/shared/ground-response", "id6"): "validation/ground-response#ground-response-checks-chart",
    ("concepts/shared/ground-response", "id7"): "validation/ground-response#ground-response-checks-chart",
    ("concepts/shared/ground-response", "id13"): "concepts/shared/bore-fields#borehole-resistance-by-pipe",
    ("concepts/shared/ground-response", "id14"): "concepts/shared/bore-fields#ground-fields-chart",
    ("concepts/shared/ground-response", "id17"): "concepts/shared/bore-fields",
    (
        "integrations/energyplus-python",
        "what-energyplus-python-plugins-are",
    ): "integrations/index#integration-vocabulary",
    ("integrations/energyplus-python", "api-reference"): "api/support/integrations",
    ("integrations/fmu", "fmi-and-fmu-in-one-minute"): "integrations/index#integration-vocabulary",
    ("integrations/fmu", "compatible-host-examples"): "integrations/index#fmu-hosts",
    ("integrations/fmu", "api-reference"): "api/support/integrations",
    ("integrations/compatibility", "scenarios"): "contributing/host-protocol#scenarios",
    ("integrations/compatibility", "oracle-and-tolerances"): "contributing/host-protocol#oracle-and-tolerances",
    ("integrations/compatibility", "receipts"): "contributing/host-protocol#receipts",
    ("integrations/compatibility", "references"): "contributing/host-protocol#references",
    ("integrations/compatibility", "running-the-tests"): "contributing/host-tests#running-the-tests",
    ("integrations/compatibility", "running-fmusim"): "contributing/host-tests#running-fmusim",
    ("integrations/compatibility", "compat-fmusim"): "contributing/host-tests#compat-fmusim",
    ("integrations/compatibility", "running-fmpy"): "contributing/host-tests#running-fmpy",
    ("integrations/compatibility", "running-omsimulator"): "contributing/host-tests#running-omsimulator",
    ("integrations/compatibility", "compat-omsimulator"): "contributing/host-tests#compat-omsimulator",
    (
        "integrations/compatibility",
        "coupling-with-modelica-buildings",
    ): "contributing/host-tests#coupling-with-modelica-buildings",
    ("integrations/compatibility", "running-simulink"): "contributing/host-tests#running-simulink",
    ("integrations/compatibility", "compat-simulink"): "contributing/host-tests#compat-simulink",
    ("integrations/compatibility", "manual-hosts"): "contributing/host-tests#manual-hosts",
    ("getting-started/first-dynamic-simulation", "adding-two-hot-water-draws"): (
        "tutorials/realistic-dynamic-simulation"
    ),
    ("getting-started/first-dynamic-simulation", "time-step-and-the-thermostat"): "concepts/shared/thermostat",
    ("getting-started/first-dynamic-simulation", "time-step-and-thermostat"): (
        "concepts/shared/thermostat#time-step-and-thermostat"
    ),
    ("getting-started/installation", "running-the-dev-checks"): "contributing/dev-checks#lint-types-and-tests",
    ("getting-started/installation", "building-the-docs-locally"): "contributing/dev-checks#build-the-docs",
    ("validation/index", "capacity"): "validation/ashpb-parity#capacity",
    ("validation/index", "cooling-and-latent-load"): "validation/indoor-coil#cooling-and-latent-load",
    ("validation/index", "indoor-coil-conductance"): "validation/indoor-coil#indoor-coil-conductance",
    ("validation/index", "calibrated-parity"): "validation/calibrated",
    ("validation/index", "validation-calibrated-parity"): "validation/calibrated",
    ("validation/index", "id3"): "validation/ashp-parity#validation-residual-figure",
    ("validation/index", "id4"): "validation/indoor-coil#validation-daikin-wet-coil",
    ("validation/index", "id5"): "validation/indoor-coil#validation-fujitsu-wet-coil",
    ("validation/index", "id6"): "validation/indoor-coil#validation-implied-indoor-conductance",
    ("validation/ashp-parity", "cooling-and-latent-load"): "validation/indoor-coil#cooling-and-latent-load",
    ("validation/ashp-parity", "indoor-coil-conductance"): "validation/indoor-coil#indoor-coil-conductance",
    ("validation/ashp-parity", "validation-daikin-wet-coil"): "validation/indoor-coil#validation-daikin-wet-coil",
    ("validation/ashp-parity", "validation-fujitsu-wet-coil"): "validation/indoor-coil#validation-fujitsu-wet-coil",
    (
        "validation/ashp-parity",
        "validation-implied-indoor-conductance",
    ): "validation/indoor-coil#validation-implied-indoor-conductance",
    ("validation/index", "id7"): "validation/calibrated#validation-calibrated-cop",
    ("concepts/shared/compressor", "discharge-control"): "concepts/shared/discharge-limit#discharge-control",
    ("concepts/shared/compressor", "discharge-temperature-control"): (
        "concepts/shared/discharge-limit#discharge-temperature-control"
    ),
    ("concepts/shared/compressor", "discharge-control-against-catalogues"): (
        "concepts/shared/discharge-limit#discharge-control-against-catalogues"
    ),
    ("concepts/shared/compressor", "the-control-against-the-catalogues"): (
        "concepts/shared/discharge-limit#the-control-against-the-catalogues"
    ),
    ("concepts/shared/compressor", "operating-point-search"): "concepts/shared/discharge-limit#operating-point-search",
    ("concepts/shared/compressor", "answering-a-point-outside-the-envelope"): (
        "concepts/shared/discharge-limit#answering-a-point-outside-the-envelope"
    ),
    ("results/operating-limits", "compressor-efficiency-baseline-and-speed"): (
        "concepts/shared/compressor#compressor-efficiency-baseline-and-speed"
    ),
    ("results/operating-limits", "reduced-duty-charging"): (
        "concepts/shared/condensing-limit-charging#reduced-duty-charging"
    ),
    ("results/operating-limits", "id1"): "concepts/shared/condensing-limit-charging#charging-verdicts-ashpb",
    ("results/operating-limits", "id2"): "concepts/shared/condensing-limit-charging#charging-verdicts-wshpb-gshpb",
    ("results/operating-limits", "discharge-control-against-catalogues"): (
        "concepts/shared/discharge-limit#discharge-control-against-catalogues"
    ),
    ("results/operating-limits", "ground-loop-api-and-migration"): "concepts/shared/ground-flow#loop-flow-inputs",
    ("results/operating-limits", "fan-api-and-migration"): "concepts/shared/fans#fan-inputs",
    ("results/operating-limits", "constant-speed-fans"): "concepts/shared/fans#constant-speed-fans",
    ("results/result-keys", "checking-a-result-in-code"): "results/failure-reasons#how-to-branch-on-it",
    ("results/failure-reasons", "operating-range"): "tutorials/standard-conditions#operating-range",
    ("results/failure-reasons", "checking-the-standard-conditions-first-operating-range"): (
        "tutorials/standard-conditions"
    ),
    ("validation/defaults", "compressor-efficiency"): "validation/compressor-maps",
    ("validation/defaults", "what-is-modelled-and-where-each-loss-sits"): (
        "validation/compressor-maps#what-is-modelled-and-where-each-loss-sits"
    ),
    ("validation/defaults", "the-maps"): "validation/compressor-maps#the-maps",
    ("validation/defaults", "the-data"): "validation/compressor-maps#the-data",
    ("validation/defaults", "why-the-evaporating-temperature"): (
        "validation/compressor-maps#why-the-evaporating-temperature"
    ),
    ("validation/defaults", "the-comparison-that-chose-the-axes"): (
        "validation/compressor-maps#the-comparison-that-chose-the-axes"
    ),
    ("validation/defaults", "limits"): "validation/compressor-maps#limits",
    ("validation/defaults", "does-the-map-survive-both-tests"): (
        "validation/compressor-maps#does-the-map-survive-both-tests"
    ),
    ("validation/defaults", "id8"): "validation/compressor-maps#compressor-maps-fit",
    ("validation/defaults", "id9"): "validation/compressor-maps#compressor-maps-axis-candidates",
    ("validation/defaults", "id10"): "validation/compressor-maps#compressor-maps-en14825-verdict",
}

#: Figures, tables and entries of a list of contents that had a number for an address: (page, that number) and the id
#: of what shows their content now.
RENUMBERED_CAPTIONS = {
    ("concepts/shared/ground-response", "id2"): "ground-step-response-chart",
    ("concepts/shared/ground-response", "id3"): "ground-step-response-chart",
    ("concepts/shared/ground-response", "id8"): "ground-step-response-chart",
    ("concepts/shared/ground-response", "id9"): "ground-step-response-chart",
    ("concepts/shared/ground-response", "id10"): "ground-cycling-chart",
    ("concepts/shared/ground-response", "id11"): "ground-cycling-chart",
    ("concepts/shared/ground-response", "id12"): "ground-cycling-chart",
    ("concepts/shared/ground-response", "id15"): "the-steady-model",
    ("concepts/shared/ground-response", "id16"): "dynamic-borehole-model",
    ("concepts/shared/ground-response", "id18"): "references",
    ("concepts/shared/ground-response", "id19"): "api",
    ("getting-started/first-dynamic-simulation", "id1"): "first-day-run",
    ("models/index", "id1"): "source-sink-matrix",
    ("tutorials/borehole-field", "id1"): "borehole-field-arguments",
    ("tutorials/borehole-field", "id2"): "borehole-fields-result",
    ("tutorials/swap-refrigerant", "id1"): "refrigerant-cycles",
    ("tutorials/visualize-the-cycle", "id1"): "solved-cycle-diagrams",
    ("tutorials/visualize-the-cycle", "id2"): "solved-cycle-diagrams",
    ("validation/defaults", "id3"): "defaults-example",
    ("validation/defaults", "id4"): "defaults-displacement",
    ("validation/defaults", "id5"): "defaults-example",
    ("validation/defaults", "id6"): "defaults-airflow-laws",
    ("validation/defaults", "id7"): "defaults-fan-airflow",
    ("validation/index", "id2"): "catalogue-coverage",
    ("validation/part-load", "id1"): "part-load-chart",
    ("validation/part-load", "id2"): "part-load-air-chart",
}

#: Renamed headings that keep their old id as a second id: (page, old id) and the id of the renamed heading.
RENAMED_SECTIONS = {
    ("concepts/models/gshp", "cop-boundary"): "what-the-cop-includes",
    ("concepts/models/ashp", "cop-boundary"): "what-the-power-and-the-cop-include",
    ("concepts/models/ashp", "source-side-mechanics"): "fans-and-air",
    ("concepts/models/ashp", "sink-side-mechanics"): "fans-and-air",
    ("concepts/models/ashp", "frost-and-defrost"): "wet-outdoor-coil-heating",
    ("concepts/models/ashp", "references"): "coils-in-humid-air",
    ("integrations/energyplus-python", "input-output-boundary"): "inputs-and-outputs",
    ("integrations/fmu", "input-output-boundary"): "inputs-and-outputs",
}


def _doc_of(source: str, target: str) -> str:
    """The document a target relative to the old page names, without its suffix."""
    path = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
    assert path.endswith(".html"), target
    return path.removesuffix(".html")


def _make_id(text: str) -> str:
    """The id docutils gives a heading: lower-case ASCII words joined by hyphens (``docutils.nodes.make_id``)."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def _anchors(doc: str) -> set[str]:
    """The ids a page's headings, explicit labels and named tables or figures give it."""
    lines = (DOCS / f"{doc}.rst").read_text(encoding="utf-8").split("\n")
    ids = {m.group(1) for line in lines if (m := re.fullmatch(r"\.\. _([\w-]+):", line))}
    ids |= {m.group(1) for line in lines if (m := re.fullmatch(r"\s+:name: ([\w-]+)", line))}
    for text, underline in zip(lines, lines[1:], strict=False):
        if text.strip() and not text.startswith((" ", "..")) and re.fullmatch(r"([=\-~^\"'`#*+])\1{2,}", underline):
            ids.add(_make_id(text.replace("``", "")))
    return ids


def _moved_anchors() -> dict[tuple[str, str], str]:
    """The template's anchor map: (old page, anchor) to the document and anchor it opens."""
    text = TEMPLATE.read_text(encoding="utf-8")
    rows = re.findall(r'\["(/[\w-]+)", "#([\w-]+)", "([\w./#-]+)"\]', text)
    assert rows, "the template's anchor map"
    found = {}
    for part, anchor, target in rows:
        (source,) = [old for old in REDIRECTS if f"/{posixpath.basename(old)}" == part]
        page, _, fragment = target.partition("#")
        found[source, anchor] = _doc_of(source, page) + (f"#{fragment}" if fragment else "")
    return found


def test_every_moved_page_has_a_redirect_to_its_new_page() -> None:
    assert {source: _doc_of(source, target) for source, target in REDIRECTS.items()} == MOVED


@pytest.mark.parametrize(("source", "target"), sorted(MOVED.items()))
def test_each_redirect_leaves_an_old_page_for_an_existing_one(source: str, target: str) -> None:
    assert not (DOCS / f"{source}.rst").exists(), f"{source} still exists; Sphinx would build it over the redirect"
    assert not (DOCS / f"{source}.md").exists(), source
    assert (DOCS / f"{target}.rst").is_file(), (source, target)


def test_the_template_sends_on_with_the_query_and_anchor_and_says_so() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    assert text.count("${to_uri}") == 4  # canonical link, no-script refresh, script target, visible link
    assert re.search(r'<noscript><meta http-equiv="refresh" content="0; url=\$\{to_uri\}"></noscript>', text)
    # The result-key search and the failure reason keep their selection in the query string.
    assert "window.location.replace(target + window.location.search + hash)" in text
    assert "window.location.hash" in text
    assert re.search(r"<body>\s*<p>This page has moved to <a href=\"\$\{to_uri\}\">", text)
    # string.Template reads every other "$" as a placeholder.
    assert text.count("$") == text.count("${to_uri}")


def test_the_template_maps_each_anchor_whose_heading_did_not_survive() -> None:
    assert _moved_anchors() == MAPPED


@pytest.mark.parametrize(("source", "anchor"), sorted(MAPPED))
def test_each_mapped_anchor_would_be_lost_without_the_map(source: str, anchor: str) -> None:
    default = MOVED[source]
    assert anchor not in _anchors(default), f"#{anchor} is on {default}; the map is not needed"
    mapped, _, fragment = MAPPED[source, anchor].partition("#")
    assert mapped != default
    assert (DOCS / f"{mapped}.rst").is_file(), mapped
    if fragment:
        assert fragment in _anchors(mapped), (mapped, fragment)


def test_the_split_page_opens_a_list_of_all_three_pages() -> None:
    """Without JavaScript there is no anchor map; the How-to list still names the page each section went to."""
    listing = (DOCS / "tutorials" / "index.rst").read_text(encoding="utf-8")
    for page in {MAPPED[key].partition("#")[0] for key in MAPPED if key[0] == "tutorials/source-workflows"}:
        assert f"<{posixpath.basename(page)}>`" in listing, page


def test_the_annual_example_keeps_its_label_on_its_own_page() -> None:
    """``:ref:`annual-electricity``` and the old page's anchor both lead to the annual page."""
    assert "annual-electricity" in _anchors("tutorials/annual-electricity")


def test_the_naming_rules_moved_to_contributing() -> None:
    limits = (DOCS / "results" / "operating-limits.rst").read_text(encoding="utf-8")
    naming = (DOCS / "contributing" / "naming.rst").read_text(encoding="utf-8")
    rule = "``rated`` means a manufacturer/design reference operating point"
    assert rule in naming
    assert rule not in limits
    assert "Naming rules\n" not in limits
    # Without JavaScript the old anchor opens this page; a link names where the rules went.
    assert ":doc:`naming rules </contributing/naming>`" in limits


def test_conf_carries_each_moved_section() -> None:
    assert {(page, anchor): target for page, anchors in SECTIONS.items() for anchor, target in anchors.items()} == (
        MOVED_SECTIONS
    )


@pytest.mark.parametrize(("source", "anchor"), sorted(MOVED_SECTIONS))
def test_each_moved_section_left_a_page_that_still_links_its_new_page(source: str, anchor: str) -> None:
    """The anchor is gone from the old page (the hidden link would repeat an id) and on the new one."""
    assert (DOCS / f"{source}.rst").is_file(), source
    assert anchor not in _anchors(source), f"#{anchor} is still on {source}"
    page, _, fragment = MOVED_SECTIONS[source, anchor].partition("#")
    assert (DOCS / f"{page}.rst").is_file(), page
    if fragment:
        assert fragment in _anchors(page), (page, fragment)
    # Without JavaScript the old page opens at the top; a link on it names the new page.
    text = (DOCS / f"{source}.rst").read_text(encoding="utf-8")
    names = {f"/{page}"}  # a link from the docs root, or one relative to a page in the same folder
    if posixpath.dirname(page) == posixpath.dirname(source):
        names.add(posixpath.basename(page))
    # A link to a label of the new page names it as well: the label moved with its text.
    target = (DOCS / f"{page}.rst").read_text(encoding="utf-8")
    labels = "|".join(map(re.escape, re.findall(r"^\.\. _([\w-]+):$", target, re.M))) or "(?!)"
    by_label = re.search(rf":ref:`(?:(?:{labels})`|[^`]*<(?:{labels})>`)", text)
    assert by_label or any(f":doc:`{name}`" in text or f"<{name}>`" in text for name in names), (source, page)


def test_the_moved_sections_follow_their_anchors_in_the_browser() -> None:
    """``scripts/check_docs_ui.py`` visits every moved section (and its model guide bookmark) in Chromium."""
    script = (REPO_ROOT / "scripts" / "check_docs_ui.py").read_text(encoding="utf-8")
    for (source, anchor), target in MOVED_SECTIONS.items():
        page, _, fragment = target.partition("#")
        landing = f"{page}.html" + (f"#{fragment}" if fragment else "")
        # The formatter puts a pair too long for one line on two.
        pair = rf'\(\s*"{re.escape(f"{source}.html#{anchor}")}",\s*"{re.escape(landing)}",?\s*\)'
        assert re.search(pair, script), (source, anchor)


def test_conf_keeps_each_renamed_heading_id() -> None:
    assert {(page, old): new for page, ids in RENAMED.items() for old, new in ids.items()} == RENAMED_SECTIONS


@pytest.mark.parametrize(("page", "old"), sorted(RENAMED_SECTIONS))
def test_each_renamed_heading_keeps_an_id_no_label_could_keep(page: str, old: str) -> None:
    """The renamed heading is on the page, its old id is not (the build refuses a repeated id), and a label
    could not carry the old id: a label names one place, and the id is also used on another page."""
    anchors = _anchors(page)
    assert RENAMED_SECTIONS[page, old] in anchors, (page, RENAMED_SECTIONS[page, old])
    assert old not in anchors, f"#{old} is still on {page}"
    docs = (path.relative_to(DOCS).with_suffix("").as_posix() for path in DOCS.rglob("*.rst"))
    elsewhere = any(doc != page and old in _anchors(doc) for doc in docs)
    shared = any(other != page and old in ids for other, ids in RENAMED.items())
    assert elsewhere or shared, f"#{old} is used nowhere else; keep it on {page} as an explicit label"


def test_conf_keeps_each_caption_number() -> None:
    assert {(page, old): new for page, ids in RENUMBERED.items() for old, new in ids.items()} == RENUMBERED_CAPTIONS


@pytest.mark.parametrize(("page", "number"), sorted(RENUMBERED_CAPTIONS))
def test_each_caption_number_opens_something_named_on_its_page(page: str, number: str) -> None:
    """The browser check opens the number and reads what it lands on; the build refuses a number in use."""
    assert re.fullmatch(r"id\d+", number), number
    assert RENUMBERED_CAPTIONS[page, number] in _anchors(page), (page, RENUMBERED_CAPTIONS[page, number])
    assert (page, number) not in MOVED_SECTIONS
    script = (REPO_ROOT / "scripts" / "check_docs_ui.py").read_text(encoding="utf-8")
    assert f'("{page}.html", "{number}", "' in script, (page, number)


#: Renamed headings whose old id only that heading used: an explicit label above the heading keeps it.
#: (page, old id) and the id of the renamed heading.
LABELLED_RENAMES = {
    (
        "concepts/refrigerant-and-coolprop",
        "subcritical-operation-r32-r290-r410a-r134a",
    ): "the-critical-temperature-is-a-hard-limit",
    (
        "concepts/refrigerant-and-coolprop",
        "supercritical-transcritical-operation-r744-not-supported",
    ): "the-critical-temperature-is-a-hard-limit",
    (
        "concepts/refrigerant-and-coolprop",
        "mapping-coolprop-errors-to-failure-reason",
    ): "the-critical-temperature-is-a-hard-limit",
    ("concepts/refrigerant-and-coolprop", "why-coolprop-specifically"): "why-coolprop",
    ("tutorials/swap-refrigerant", "refrigerant-properties"): "which-refrigerants-run",
    ("tutorials/swap-refrigerant", "refrigerant-catalogue"): "which-refrigerants-run",
    ("tutorials/swap-refrigerant", "picking-by-application"): "which-refrigerants-run",
    ("tutorials/swap-refrigerant", "screening-criteria-summary"): "which-refrigerants-run",
    ("tutorials/swap-refrigerant", "sweep"): "sweep-four-refrigerants",
    ("tutorials/swap-refrigerant", "the-cycles-side-by-side"): "reading-the-result",
    ("tutorials/swap-refrigerant", "compare-two-cycle-diagrams"): "reading-the-result",
    ("tutorials/visualize-the-cycle", "the-t-s-companion-view"): "plot-a-solved-boiler-cycle",
    ("validation/part-load", "two-different-curves"): "what-the-curves-show",
    ("validation/part-load", "panel-a-fixed-temperatures"): "what-the-curves-show",
    ("validation/part-load", "panel-b-the-certification-trajectory"): "against-certified-units",
    ("validation/compressor-maps", "compressor-efficiency-maps"): "compressor-map-fit-and-scores",
    (
        "validation/compressor-maps",
        "why-the-evaporating-temperature",
    ): "the-evaporating-temperature-and-the-refrigerant",
    ("validation/compressor-maps", "the-comparison-that-chose-the-axes"): "the-comparison-that-chose-the-form",
    ("concepts/shared/frost", "the-averaged-row"): "what-the-row-reports",
    ("concepts/models/gshpb", "stc-to-ground-loop"): "solar-heat-to-the-ground-loop",
    ("concepts/models/gshpb", "stc-routed-between-tank-and-ground"): "solar-heat-routed-between-tank-and-ground",
    ("integrations/index", "model-core-and-adapter-seams"): "how-energyplus-and-an-fmi-master-run-the-ashpb",
    ("models/ashp", "air-source-heat-pump-ashp-space-conditioning"): "air-source-heat-pump-ashp",
    ("models/gshp", "ground-source-heat-pump-gshp-space-conditioning"): "ground-source-heat-pump-gshp",
    ("api/models/ashpb", "air-source-boiler-api-ashpb"): "ashpb-api",
    ("api/models/gshpb", "ground-source-boiler-api-gshpb"): "gshpb-api",
    ("api/models/wshpb", "water-source-boiler-api-wshpb"): "wshpb-api",
    ("api/models/ashp", "air-source-space-conditioning-api-ashp"): "ashp-api",
    ("api/models/gshp", "ground-source-space-conditioning-api-gshp"): "gshp-api",
    ("results/failure-reasons", "off-mode-fallback"): "what-an-off-row-contains",
    ("results/failure-reasons", "how-to-branch-on-it"): "checking-a-run-in-code",
}


@pytest.mark.parametrize(("page", "old"), sorted(LABELLED_RENAMES))
def test_each_labelled_rename_keeps_its_old_id_as_a_label_above_the_heading(page: str, old: str) -> None:
    """The label stands directly above the renamed heading (comments and blank lines between)."""
    lines = (DOCS / f"{page}.rst").read_text(encoding="utf-8").split("\n")
    (start,) = [i for i, line in enumerate(lines) if line == f".. _{old}:"]
    after = [line for line in lines[start + 1 :] if line.strip() and not line.startswith(("..", "   "))]
    title = after[1] if re.fullmatch(r"([=\-~^\"'`#*+])\1{2,}", after[0]) else after[0]
    assert _make_id(title.replace("``", "")) == LABELLED_RENAMES[page, old], (page, old, title)


def test_conf_connects_the_hook_that_keeps_the_renamed_ids() -> None:
    assert 'app.connect("doctree-read", _keep_renamed_ids)' in (DOCS / "conf.py").read_text(encoding="utf-8")


def test_the_renamed_headings_keep_their_ids_in_the_browser() -> None:
    """``scripts/check_docs_ui.py`` opens every kept old id in Chromium (and from the model guide)."""
    script = (REPO_ROOT / "scripts" / "check_docs_ui.py").read_text(encoding="utf-8")
    for page, old in sorted({**RENAMED_SECTIONS, **LABELLED_RENAMES}):
        # The formatter puts an entry too long for one line on several.
        assert re.search(rf'\(\s*"{re.escape(page)}\.html",\s*"{re.escape(old)}",\s', script), (page, old)


def test_moved_text_points_where_its_references_went() -> None:
    """Text that referred to a section that moved now names the page the section moved to."""
    compressor = " ".join((DOCS / "concepts" / "shared" / "compressor.rst").read_text(encoding="utf-8").split())
    conventions = " ".join((DOCS / "tutorials" / "standard-conditions.rst").read_text(encoding="utf-8").split())
    assert (
        "use a 50 °C inlet by default. See :doc:`/tutorials/standard-conditions` for the operating conditions."
        in compressor
    )
    assert "W55 uses an 8 K rise and a 47 °C inlet." in conventions and "so W55 uses a 50 °C inlet" in conventions
    ashpb = " ".join((DOCS / "concepts" / "models" / "ashpb.rst").read_text(encoding="utf-8").split())
    assert "(plus ``E_uv`` with a UV lamp, see :doc:`/concepts/shared/subsystems`)" in ashpb
    assert "UV lamp\n-------\n" in (DOCS / "concepts" / "shared" / "subsystems.rst").read_text(encoding="utf-8")
