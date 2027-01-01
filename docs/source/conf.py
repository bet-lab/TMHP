# Configuration file for the Sphinx documentation builder.
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import inspect
import os
import re
import sys
import tomllib

from docutils import nodes
from docutils.statemachine import StringList
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.environment import BuildEnvironment
from sphinx.util import logging
from sphinx.util.docutils import SphinxDirective

# Add the src directory to sys.path so autodoc can find the TMHP package.
src_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src"))
sys.path.insert(0, src_path)
# The directives of this documentation: the charts and the line drawings.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "_ext"))

# -- Project information -------------------------------------------------------

project = "TMHP"
copyright = "2025, betlab"
author = "Habin Jo, Wonjun Choi"
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "pyproject.toml"), "rb") as _project:
    release = tomllib.load(_project)["project"]["version"]

# -- General configuration -----------------------------------------------------

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
    "sphinx_autodoc_typehints",
    "sphinx_copybutton",
    "sphinx_design",
    "myst_parser",
    "sphinx.ext.githubpages",
    # UX/UI layer (see pyproject.toml docs group for the rationale).
    "sphinxcontrib.mermaid",
    "sphinx_togglebutton",
    "sphinxext.opengraph",
    "notfound.extension",
    "sphinx_sitemap",
    "sphinx_last_updated_by_git",
    "sphinx_reredirects",
    "charts",
    "drawings",
    "result_keys",
    "failure_reasons",
    "api_folds",
    "line_breaks",
    "number_columns",
    "index_anchors",
]

autosummary_generate = True
autosummary_generate_overwrite = False

templates_path = ["_templates"]
exclude_patterns = ["_build", "build", "Thumbs.db", ".DS_Store"]

suppress_warnings = ["myst.xref_missing"]

# -- MyST-parser extensions ---------------------------------------------------

myst_enable_extensions = [
    "colon_fence",
    "deflist",
    "dollarmath",
    "fieldlist",
    "html_admonition",
    "html_image",
    "replacements",
    "smartquotes",
    "strikethrough",
    "substitution",
    "tasklist",
]

# -- HTML output ---------------------------------------------------------------

html_theme = "shibuya"
html_title = "TMHP"
html_short_title = "TMHP"
html_static_path = ["_static"]
html_favicon = "_static/favicon.png"
html_css_files = ["css/custom.css", "css/integration-diagrams.css"]

# Interactive-layer JS modules. Registered here (rather than injected via
# `_templates/page.html`) so Sphinx adds a content-hash `?v=` to each URL —
# without that, an edit to (say) `scroll-spy.js` would ride the browser's
# stale-cached copy until a hard refresh. Order matters: `global.js` runs
# after every module-defining file so the wiring side sees `window.tmhp*`.
_DEFER = {"defer": "defer"}
html_js_files = [
    ("js/core/glossary.js", _DEFER),
    ("js/core/cmdk.js", _DEFER),
    ("js/core/reading-progress.js", _DEFER),
    ("js/core/scroll-spy.js", _DEFER),
    ("js/core/global.js", _DEFER),
    ("js/core/reference.js", _DEFER),
    ("js/widgets/integration-diagrams.js", _DEFER),
]
html_baseurl = "https://bet-lab.github.io/TMHP/"

# Hide the per-page "Show Source" link — the GitHub icon already gives readers
# a path to the repo, and the in-tree .rst files aren't a useful artifact.
html_show_sourcelink = False
html_copy_source = False

html_theme_options = {
    # Cool blue accent fits a thermodynamics / refrigerant-cycle library and
    # keeps headings, links, and the active-nav indicator on one consistent hue.
    "accent_color": "iris",
    "github_url": "https://github.com/bet-lab/TMHP",
    # Keep all eight tasks visible and expand the reader's current section.
    "globaltoc_expand_depth": 0,
    "nav_links": [
        {"title": "Getting started", "url": "getting-started/index"},
        {"title": "Models", "url": "models/index"},
        {
            "title": "Guides",
            "children": [
                {"title": "How-to guides", "url": "tutorials/index"},
                {"title": "Results & troubleshooting", "url": "results/index"},
                {"title": "Integrations", "url": "integrations/index"},
            ],
        },
        {
            "title": "Reference",
            "children": [
                {"title": "Model theory", "url": "concepts/index"},
                {"title": "API reference", "url": "api/index"},
                {"title": "Validation", "url": "validation/index"},
            ],
        },
    ],
}

# -- Autodoc ------------------------------------------------------------------

autodoc_default_options = {
    "members": True,
    "member-order": "bysource",
    "special-members": "__init__",
    "undoc-members": True,
    "exclude-members": "__weakref__",
}

# Optional co-simulation adapters depend on packages that are not part of the
# docs dependency group. Mock them so the API reference can document the adapter
# modules without forcing every docs build to install PythonFMU or EnergyPlus.
autodoc_mock_imports = ["pythonfmu", "pythonfmu3", "pyenergyplus"]

# -- Napoleon -----------------------------------------------------------------

napoleon_google_docstring = True
napoleon_numpy_docstring = True
napoleon_include_init_with_doc = False
napoleon_include_private_with_doc = False
napoleon_include_special_with_doc = True
napoleon_use_admonition_for_examples = False
napoleon_use_admonition_for_notes = False
napoleon_use_admonition_for_references = False
napoleon_use_param = True
napoleon_use_rtype = True

# -- Type hints ---------------------------------------------------------------

typehints_fully_qualified = False
always_document_param_types = True
typehints_document_rtype = True

# -- Mermaid ------------------------------------------------------------------

# Use the same iris/blue palette as the Shibuya accent so cycle diagrams sit
# next to the rest of the page instead of looking like an embedded screenshot.
mermaid_version = "11.4.1"
mermaid_init_js = (
    "mermaid.initialize({"
    "startOnLoad: true,"
    "theme: 'base',"
    "themeVariables: {"
    "  'primaryColor': '#eef2ff',"
    "  'primaryTextColor': '#1e1b4b',"
    "  'primaryBorderColor': '#6366f1',"
    "  'lineColor': '#6366f1',"
    "  'tertiaryColor': '#f5f3ff',"
    "  'fontFamily': 'inherit'"
    "}"
    "});"
)

# -- Open Graph (social cards) ------------------------------------------------

ogp_site_url = "https://bet-lab.github.io/TMHP/"
ogp_site_name = "Thermodynamic Models for Heat Pumps"
# The card and the icon of the browser tab are drawn by scripts/visualization/site_images.py. X takes no SVG here.
ogp_image = "https://bet-lab.github.io/TMHP/_static/social-card.png"
ogp_image_alt = "TMHP, Thermodynamic Models for Heat Pumps"
ogp_custom_meta_tags = ['<meta name="twitter:card" content="summary_large_image" />']
ogp_use_first_image = False

# -- Sitemap ------------------------------------------------------------------

# html_baseurl is set above; sphinx-sitemap needs it to generate absolute URLs.
sitemap_url_scheme = "{link}"

# -- Moved pages --------------------------------------------------------------

# Each moved page leaves a page at its old address that sends the reader on,
# with the section anchor when the heading kept its text (the template maps the
# few that did not). Targets are relative to the old page. The page that became
# three opens the How-to list, which links all three, so a reader without
# JavaScript (no anchor, no map) still has the one they wanted in front of them.
redirects = {
    "concepts/result-keys": "../results/result-keys.html",
    "concepts/failure-reason-semantics": "../results/failure-reasons.html",
    "developer/reference-operating-limits": "../results/operating-limits.html",
    "models/reference-state": "../concepts/shared/compressor.html",
    "models/ground-response": "../concepts/shared/ground-response.html",
    "models/ground-flow": "../concepts/shared/ground-flow.html",
    "validation/adding-a-catalogue": "../contributing/adding-a-catalogue.html",
    "tutorials/source-workflows": "index.html",
}
redirect_html_template_file = "_templates/moved-page.html"

# Sections that left a page which is still there: each old anchor (a heading's id or a label) and
# the page the section went to, with the anchor to open there (none: the top of the page, as in the
# redirect template's map). The old page carries every
# anchor in a hidden link (``_keep_moved_sections``), and ``js/core/model-links.js`` follows it, so
# a bookmark of the section lands on its new page. Without JavaScript the old page opens at the
# top, where a link names the new page.
moved_sections = {
    "concepts/models/ashp": {
        "ashp-frost": "concepts/shared/frost#ashp-frost",
        "ashp-frost-coil": "concepts/shared/frost#ashp-frost-coil",
        "ashp-frost-adjustment": "concepts/shared/frost#ashp-frost-adjustment",
        "ashp-frost-load": "concepts/shared/frost#ashp-frost-load",
        "ashp-frost-load-cop": "concepts/shared/frost#ashp-frost-load-cop",
        "ashp-frost-dry": "concepts/shared/frost#ashp-frost-dry",
        "ashp-frost-band": "concepts/shared/frost#ashp-frost-band",
        "ashp-frost-band-cop": "concepts/shared/frost#ashp-frost-band-cop",
        "ashp-frost-band-capacity": "concepts/shared/frost#ashp-frost-band-capacity",
        "ashp-frost-band-figure": "concepts/shared/frost#ashp-frost-band-figure",
        "ashp-frost-season-energy": "concepts/shared/frost#ashp-frost-season-energy",
    },
    "concepts/models/ashpb": {
        "solar-preheat-example": "tutorials/solar-preheat",
        "ashpb-frost": "concepts/shared/frost#ashpb-frost",
        "ashpb-frost-example": "concepts/shared/frost#ashpb-frost-example",
        "ashpb-solar-inputs": "concepts/shared/subsystems#ashpb-solar-inputs",
        "solar-inputs-and-the-collector-model": "concepts/shared/subsystems#solar-inputs-and-the-collector-model",
        "ashpb-stc-preheat": "concepts/shared/subsystems#ashpb-stc-preheat",
        "stc-preheat": "concepts/shared/subsystems#stc-preheat",
        "the-solar-preheat-circuit": "concepts/shared/subsystems#the-solar-preheat-circuit",
        "stc-tank-loop": "concepts/shared/subsystems#stc-tank-loop",
        "the-solar-tank-loop": "concepts/shared/subsystems#the-solar-tank-loop",
        "uv-lamp": "concepts/shared/subsystems#uv-lamp",
        "pv-ess": "concepts/shared/subsystems#pv-ess",
        "solar-power-and-a-battery": "concepts/shared/subsystems#solar-power-and-a-battery",
        "ashpb-pv-ess-balance": "concepts/shared/subsystems#ashpb-pv-ess-balance",
        "ashpb-compressor-calibration": "tutorials/calibrate-compressor#ashpb-compressor-calibration",
        "calibrating-the-compressor-to-a-catalogue": "tutorials/calibrate-compressor",
        # The table that left has a name of its own now; this was its numbered id.
        "id1": "concepts/shared/condensing-limit-charging#charging-verdicts-dry-coil",
    },
    "concepts/models/gshpb": {
        "gshpb-tank-backends": "concepts/shared/tank#gshpb-tank-backends",
        "tank-backends": "concepts/shared/tank#gshpb-tank-backends",
        "source-fluid": "concepts/shared/loop-liquid#source-fluid",
        "ground-loop-liquid-and-its-freezing-limit": "concepts/shared/loop-liquid",
        "stc-preheat": "concepts/shared/subsystems#stc-preheat",
        "the-solar-preheat-circuit": "concepts/shared/subsystems#the-solar-preheat-circuit",
        "stc-tank-loop": "concepts/shared/subsystems#stc-tank-loop",
        "the-solar-tank-loop": "concepts/shared/subsystems#the-solar-tank-loop",
        "pv-ess": "concepts/shared/subsystems#pv-ess",
        "solar-power-and-a-battery": "concepts/shared/subsystems#solar-power-and-a-battery",
        "gshpb-g-function-figure": "concepts/shared/bore-fields#ground-fields-chart",
    },
    "concepts/shared/compressor": {
        "discharge-control": "concepts/shared/discharge-limit#discharge-control",
        "discharge-temperature-control": "concepts/shared/discharge-limit#discharge-temperature-control",
        "discharge-control-against-catalogues": "concepts/shared/discharge-limit#discharge-control-against-catalogues",
        "the-control-against-the-catalogues": "concepts/shared/discharge-limit#the-control-against-the-catalogues",
        "operating-point-search": "concepts/shared/discharge-limit#operating-point-search",
        "answering-a-point-outside-the-envelope": "concepts/shared/discharge-limit#answering-a-point-outside-the-envelope",
    },
    "concepts/shared/ground-response": {
        "checks": "validation/ground-response",
        "bore-fields-and-pipe-configurations": "concepts/shared/bore-fields",
        # The numbered ids of the tables that left, and the chart or the named table that has their content now.
        "id4": "validation/ground-response#ground-response-part-step-error",
        "id5": "validation/ground-response#ground-response-checks-chart",
        "id6": "validation/ground-response#ground-response-checks-chart",
        "id7": "validation/ground-response#ground-response-checks-chart",
        "id13": "concepts/shared/bore-fields#borehole-resistance-by-pipe",
        "id14": "concepts/shared/bore-fields#ground-fields-chart",
        # The entry of the bore fields in the page's old list of contents, which their heading linked to.
        "id17": "concepts/shared/bore-fields",
    },
    "validation/index": {
        "capacity": "validation/ashpb-parity#capacity",
        "cooling-and-latent-load": "validation/indoor-coil#cooling-and-latent-load",
        "indoor-coil-conductance": "validation/indoor-coil#indoor-coil-conductance",
        "calibrated-parity": "validation/calibrated",
        "validation-calibrated-parity": "validation/calibrated",
        # The figure and tables that left have their own names now; these were their numbered ids.
        "id3": "validation/ashp-parity#validation-residual-figure",
        "id4": "validation/indoor-coil#validation-daikin-wet-coil",
        "id5": "validation/indoor-coil#validation-fujitsu-wet-coil",
        "id6": "validation/indoor-coil#validation-implied-indoor-conductance",
        "id7": "validation/calibrated#validation-calibrated-cop",
    },
    "validation/ashp-parity": {
        "cooling-and-latent-load": "validation/indoor-coil#cooling-and-latent-load",
        "indoor-coil-conductance": "validation/indoor-coil#indoor-coil-conductance",
        "validation-daikin-wet-coil": "validation/indoor-coil#validation-daikin-wet-coil",
        "validation-fujitsu-wet-coil": "validation/indoor-coil#validation-fujitsu-wet-coil",
        "validation-implied-indoor-conductance": "validation/indoor-coil#validation-implied-indoor-conductance",
    },
    "integrations/compatibility": {
        "scenarios": "contributing/host-protocol#scenarios",
        "oracle-and-tolerances": "contributing/host-protocol#oracle-and-tolerances",
        "receipts": "contributing/host-protocol#receipts",
        "references": "contributing/host-protocol#references",
        "running-the-tests": "contributing/host-tests#running-the-tests",
        "running-fmusim": "contributing/host-tests#running-fmusim",
        "compat-fmusim": "contributing/host-tests#compat-fmusim",
        "running-fmpy": "contributing/host-tests#running-fmpy",
        "running-omsimulator": "contributing/host-tests#running-omsimulator",
        "compat-omsimulator": "contributing/host-tests#compat-omsimulator",
        "coupling-with-modelica-buildings": "contributing/host-tests#coupling-with-modelica-buildings",
        "running-simulink": "contributing/host-tests#running-simulink",
        "compat-simulink": "contributing/host-tests#compat-simulink",
        "manual-hosts": "contributing/host-tests#manual-hosts",
    },
    "getting-started/first-dynamic-simulation": {
        "adding-two-hot-water-draws": "tutorials/realistic-dynamic-simulation",
        "time-step-and-the-thermostat": "concepts/shared/thermostat",
        "time-step-and-thermostat": "concepts/shared/thermostat#time-step-and-thermostat",
    },
    "getting-started/installation": {
        "running-the-dev-checks": "contributing/dev-checks#lint-types-and-tests",
        "building-the-docs-locally": "contributing/dev-checks#build-the-docs",
    },
    "results/operating-limits": {
        "compressor-efficiency-baseline-and-speed": "concepts/shared/compressor#compressor-efficiency-baseline-and-speed",
        "reduced-duty-charging": "concepts/shared/condensing-limit-charging#reduced-duty-charging",
        # The two verdict tables have their own names now; these were their numbered ids.
        "id1": "concepts/shared/condensing-limit-charging#charging-verdicts-ashpb",
        "id2": "concepts/shared/condensing-limit-charging#charging-verdicts-wshpb-gshpb",
        "discharge-control-against-catalogues": "concepts/shared/discharge-limit#discharge-control-against-catalogues",
        "ground-loop-api-and-migration": "concepts/shared/ground-flow#loop-flow-inputs",
        "fan-api-and-migration": "concepts/shared/fans#fan-inputs",
        "constant-speed-fans": "concepts/shared/fans#constant-speed-fans",
    },
    "results/result-keys": {
        "checking-a-result-in-code": "results/failure-reasons#how-to-branch-on-it",
    },
    "results/failure-reasons": {
        "operating-range": "tutorials/standard-conditions#operating-range",
        "checking-the-standard-conditions-first-operating-range": "tutorials/standard-conditions",
    },
    "integrations/energyplus-python": {
        "what-energyplus-python-plugins-are": "integrations/index#integration-vocabulary",
        "api-reference": "api/support/integrations",
    },
    "integrations/fmu": {
        "fmi-and-fmu-in-one-minute": "integrations/index#integration-vocabulary",
        "compatible-host-examples": "integrations/index#fmu-hosts",
        "api-reference": "api/support/integrations",
    },
    "validation/defaults": {
        "compressor-efficiency": "validation/compressor-maps",
        "what-is-modelled-and-where-each-loss-sits": "validation/compressor-maps#what-is-modelled-and-where-each-loss-sits",
        "the-maps": "validation/compressor-maps#the-maps",
        "the-data": "validation/compressor-maps#the-data",
        "why-the-evaporating-temperature": "validation/compressor-maps#why-the-evaporating-temperature",
        "the-comparison-that-chose-the-axes": "validation/compressor-maps#the-comparison-that-chose-the-axes",
        "limits": "validation/compressor-maps#limits",
        "does-the-map-survive-both-tests": "validation/compressor-maps#does-the-map-survive-both-tests",
        # The two tables and the figure that left have their own names now; these were their numbered ids.
        "id8": "validation/compressor-maps#compressor-maps-fit",
        "id9": "validation/compressor-maps#compressor-maps-axis-candidates",
        "id10": "validation/compressor-maps#compressor-maps-en14825-verdict",
    },
}

# Headings renamed on a page that is still there, whose old id cannot be an explicit label: a label
# names one place in the whole site, and each of these ids is a label or a heading on another page
# too. Each old id, mapped to the id of the renamed heading, stays on the heading as a second id
# (``_keep_renamed_ids``), so a bookmark of the heading still opens it.
renamed_sections = {
    "concepts/models/gshp": {"cop-boundary": "what-the-cop-includes"},
    "concepts/models/ashp": {
        "cop-boundary": "what-the-power-and-the-cop-include",
        "source-side-mechanics": "fans-and-air",
        "sink-side-mechanics": "fans-and-air",
        "frost-and-defrost": "wet-outdoor-coil-heating",
        "references": "coils-in-humid-air",
    },
    "integrations/energyplus-python": {"input-output-boundary": "inputs-and-outputs"},
    "integrations/fmu": {"input-output-boundary": "inputs-and-outputs"},
}

# Figures and tables whose only address was the number Sphinx gives a caption without a name (id1, id2, …), and
# headings that linked to such a number in the page's list of contents. A number passes to another caption as soon as
# one is added, taken out or named. Each published number stays, as a second id, on the figure, table or section that
# shows its content now (``_keep_renamed_ids``); those whose content left the page are in ``moved_sections``. The
# build refuses a number that a caption of the page has again: give that caption a ``:name:``.
renumbered_captions = {
    "concepts/shared/ground-response": {
        "id2": "ground-step-response-chart",
        "id3": "ground-step-response-chart",
        "id8": "ground-step-response-chart",
        "id9": "ground-step-response-chart",
        "id10": "ground-cycling-chart",
        "id11": "ground-cycling-chart",
        "id12": "ground-cycling-chart",
        "id15": "the-steady-model",
        "id16": "dynamic-borehole-model",
        "id18": "references",
        "id19": "api",
    },
    "getting-started/first-dynamic-simulation": {"id1": "first-day-run"},
    "models/index": {"id1": "source-sink-matrix"},
    "tutorials/borehole-field": {"id1": "borehole-field-arguments", "id2": "borehole-fields-result"},
    "tutorials/swap-refrigerant": {"id1": "refrigerant-cycles"},
    "tutorials/visualize-the-cycle": {"id1": "solved-cycle-diagrams", "id2": "solved-cycle-diagrams"},
    "validation/defaults": {
        "id3": "defaults-example",
        "id4": "defaults-displacement",
        "id5": "defaults-example",
        "id6": "defaults-airflow-laws",
        "id7": "defaults-fan-airflow",
    },
    "validation/index": {"id2": "catalogue-coverage"},
    "validation/part-load": {"id1": "part-load-chart", "id2": "part-load-air-chart"},
}

# -- 404 page -----------------------------------------------------------------

# Render relative to the docs root rather than the failing page's directory so
# the sidebar / nav links resolve correctly on the served 404.
notfound_urls_prefix = "/TMHP/"

# -- Last updated by git ------------------------------------------------------

# Per-page "Last updated YYYY-MM-DD" footer. Falls back silently when the file
# isn't in git (e.g. autogenerated autosummary stubs). The landing page is
# also excluded — a date on the front matter reads as ambiguous (which file
# was last touched?) and adds nothing the reader can act on.
git_untracked_check_dependencies = False
git_exclude_patterns = ["api/generated/*", "index.rst"]

# -- Page-specific widgets ----------------------------------------------------

_PAGE_ASSETS = {
    **{
        f"models/{family}": {"js": ("js/core/model-links.js",)}
        for family in ("ashp", "ashpb", "gshp", "gshpb", "wshpb")
    },
    "validation/index": {
        "css": ("css/validation-explorer.css",),
        "js": ("js/lib/d3.v7.custom.min.js", "js/widgets/validation-table.js"),
    },
    "concepts/cycle-architecture": {
        "css": ("css/cycle.css", "css/architecture.css", "css/architecture-info.css"),
        "js": ("js/widgets/architecture.js",),
    },
}


for _page in moved_sections:
    _assets = _PAGE_ASSETS.setdefault(_page, {})
    if "js/core/model-links.js" not in _assets.get("js", ()):
        _assets["js"] = (*_assets.get("js", ()), "js/core/model-links.js")


def _track_page_assets(app: Sphinx, docname: str, _source: list[str]) -> None:
    """Rebuild a widget's page when only its assets change."""
    for paths in _PAGE_ASSETS.get(docname, {}).values():
        for path in paths:
            app.env.note_dependency(f"_static/{path}")
    if docname.startswith("models/") and docname in _PAGE_ASSETS:
        for section in ("api", "concepts"):
            app.env.note_dependency(f"{section}/{docname}.rst")


# The former all-in-one guides used Sphinx's order-dependent IDs for
# caption permalinks. Keep those URLs tied to the same tables and figures.
_LEGACY_MODEL_BOOKMARKS = {
    "ashp-fan-cop": "id1",
    "ashp-cooling-balance": "id2",
    "ashp-frost-adjustment": "id3",
    "ashp-frost-load-cop": "id4",
    "ashp-frost-band-cop": "id5",
    "ashp-frost-band-capacity": "id6",
    "ashp-frost-band-figure": "id7",
    "ashp-frost-season-energy": "id8",
    "ashpb-system-diagram": "id2",
    "ashpb-frost-example": "id3",
    "ashpb-pv-ess-balance": "id4",
    "gshp-heating-example": "id1",
    "gshpb-g-function-figure": "id2",
}


def _keep_model_bookmarks(app: Sphinx, doctree: nodes.document, docname: str) -> None:
    """Attach moved fragments to their guide links, keeping local sections first."""
    if app.builder.format != "html" or not docname.startswith("models/") or docname not in _PAGE_ASSETS:
        return
    existing = set(doctree.ids)
    for section in ("api", "concepts"):
        destination = f"{section}/{docname}"
        href = app.builder.get_relative_uri(docname, destination)
        link = next((node for node in doctree.findall(nodes.reference) if node.get("refuri") == href), None)
        if link is None or destination not in app.env.found_docs:
            continue
        # A section that left the theory page is followed there first; the theory page sends it on.
        for anchor in moved_sections.get(destination, {}):
            if anchor in existing:
                continue
            ids = [anchor]
            if (legacy := _LEGACY_MODEL_BOOKMARKS.get(anchor)) and legacy not in existing:
                ids.append(legacy)
            link += nodes.inline("", "", ids=ids, classes=["moved-anchor"])
            existing.update(ids)
        for anchor, target in app.env.get_doctree(destination).ids.items():
            # Explicit labels may belong to paragraphs, tables or figures. Skip
            # generated table IDs and named external links, which have no local target.
            if anchor in existing or target.get("refuri"):
                continue
            if not (
                isinstance(target, nodes.section) or target.get("names") or anchor.startswith(("tmhp.", "module-tmhp."))
            ):
                continue
            ids = [anchor]
            if (legacy := _LEGACY_MODEL_BOOKMARKS.get(anchor)) and legacy not in existing:
                # Docutils renders a secondary ID as a span inside the marker.
                ids.append(legacy)
            link += nodes.inline("", "", ids=ids, classes=["moved-anchor"])
            existing.update(ids)


def _keep_moved_sections(app: Sphinx, doctree: nodes.document, docname: str) -> None:
    """Carry the anchors of sections that left this page in a hidden link to each page they went to."""
    moved = moved_sections.get(docname)
    if app.builder.format != "html" or not moved:
        return
    pages: dict[str, list[tuple[str, str]]] = {}
    for anchor, target in moved.items():
        if anchor in doctree.ids:
            if re.fullmatch(r"id\d+", anchor):
                raise ValueError(f"{docname}#{anchor} was a caption that left; name the one that has its number now")
            raise ValueError(f"{docname}#{anchor} is still on the page; drop it from moved_sections")
        page, _, fragment = target.partition("#")
        pages.setdefault(page, []).append((anchor, fragment))
    html = ['<div class="moved-sections" hidden>']
    for page, anchors in pages.items():
        html.append(f'<a href="{app.builder.get_relative_uri(docname, page)}" tabindex="-1">')
        html.extend(f'<span class="moved-anchor" id="{a}" data-hash="{f}"></span>' for a, f in anchors)
        html.append("</a>")
    html.append("</div>")
    doctree += nodes.raw("", "".join(html), format="html")


def _keep_renamed_ids(app: Sphinx, doctree: nodes.document) -> None:
    """Keep each old id of ``renamed_sections`` and ``renumbered_captions`` as a second id of what it names now."""
    docname = app.env.docname
    for old, new in renamed_sections.get(docname, {}).items():
        section = doctree.ids.get(new)
        if not isinstance(section, nodes.section):
            raise ValueError(f"{docname}#{new} is not a heading; fix renamed_sections")
        if old in doctree.ids:
            raise ValueError(f"{docname}#{old} is still on the page; drop it from renamed_sections")
        section["ids"].append(old)
        doctree.ids[old] = section
    for old, new in renumbered_captions.get(docname, {}).items():
        shown = doctree.ids.get(new)
        if shown is None:
            raise ValueError(f"{docname}#{new} is not on the page; fix renumbered_captions")
        if old in doctree.ids:
            raise ValueError(f"{docname}#{old} is on the page again; name the caption that has this number now")
        shown["ids"].append(old)
        doctree.ids[old] = shown


#: Marks a heading of a docstring until the page is read.
_DOCSTRING_HEADING = "docstring-heading"


def _address_docstring_headings(_app: Sphinx, doctree: nodes.document) -> None:
    """Give each heading that ``_head_with_rubrics`` set the id of a section of its name, unless the page has it."""
    for rubric in doctree.findall(nodes.rubric):
        if _DOCSTRING_HEADING not in rubric["classes"]:
            continue
        rubric["classes"].remove(_DOCSTRING_HEADING)
        anchor = nodes.make_id(rubric.astext())
        if anchor and anchor not in doctree.ids:
            rubric["ids"].append(anchor)
            doctree.ids[anchor] = rubric


def _viewcode_definitions(_app: Sphinx, module: str, _fullname: str) -> str | None:
    """Keep source backlinks on definitions when a second API page repeats their signatures."""
    # Viewcode stores one module name per source file but one page per object.
    # Following these re-exports can pair a definition's name with the alias page.
    # Each defining module has its own automodule directive and source links.
    if module in {"tmhp.enex_functions", "tmhp.integrations", "tmhp.visualization"}:
        return module
    return None


def _index_api(app: Sphinx, doctree: nodes.document) -> None:
    """Resolve public imports to the defining module, including class members."""
    if not app.env.docname.startswith("api/"):
        return
    import tmhp

    python = app.env.get_domain("py")
    standard = app.env.get_domain("std")
    # Each argument row of a constructor table gets an anchor; the argument's index entry points to it.
    rows: dict[tuple[str, str], str] = {}
    for table in doctree.findall(nodes.table):
        if "constructor-parameters" not in table["classes"]:
            continue
        description = table.parent
        while not isinstance(description, addnodes.desc):
            description = description.parent
        model = next(description.findall(addnodes.desc_signature))["fullname"].removesuffix(".__init__")
        for row in next(table.findall(nodes.tbody)).findall(nodes.row):
            argument = row[0].astext()
            # Keep the case: GSHP, GSHPB and WSHPB take both R_b and r_b.
            row["ids"].append("argument-" + re.sub(r"[^A-Za-z0-9_]+", "-", f"{model}-{argument}"))
            rows[model, argument] = row["ids"][0]
    for signature in doctree.findall(addnodes.desc_signature):
        name = signature.get("fullname", "")
        root = name.partition(".")[0]
        if root not in tmhp.__all__ or signature.get("module") != getattr(tmhp, root).__module__:
            continue
        canonical = python.objects.get(f"{signature['module']}.{name}")
        if not canonical or canonical.docname != app.env.docname:
            continue
        python.note_object(f"tmhp.{name}", canonical.objtype, canonical.node_id, aliased=True)
        # Constructors also appear as __init__. Index their arguments just once.
        if not app.env.docname.startswith("api/models/") or name.endswith(".__init__"):
            continue
        for parameter in signature.findall(addnodes.desc_parameter):
            argument = next(parameter.findall(addnodes.desc_sig_name), None)
            if argument is not None:
                anchor = rows.get((name, argument.astext()), canonical.node_id)
                standard.note_object("model-parameter", f"{name}.{argument.astext()}", anchor)


# Each model's key in tmhp._deprecated_arguments, which lists the older
# constructor arguments the model still accepts and what replaced them.
_DEPRECATED_SCOPES = {
    "AirSourceHeatPumpBoiler": "ASHPB",
    "AirSourceHeatPump": "ASHP",
    "GroundSourceHeatPump": "GSHP",
    "GroundSourceHeatPumpBoiler": "GSHPB",
    "WaterSourceHeatPumpBoiler": "WSHPB",
}


def _documented_model(what: str, name: str, obj: object) -> str | None:
    """The model a class or constructor entry documents, if it is one of the five with older arguments."""
    if what == "class":
        model = getattr(obj, "__name__", "")
    elif what == "method" and name.endswith(".__init__"):
        model = name.removesuffix(".__init__").rpartition(".")[2]
    else:
        return None
    return model if model in _DEPRECATED_SCOPES else None


def _older_arguments(model: str) -> set[str]:
    from tmhp._deprecated_arguments import DEPRECATED_ARGUMENTS

    return {argument.name for argument in DEPRECATED_ARGUMENTS[_DEPRECATED_SCOPES[model]]}


def _current_signature(
    _app: Sphinx, what: str, name: str, obj: object, _options: object, _signature: str, _annotation: str
) -> tuple[str, None] | None:
    """Sign a model with its current arguments; the older ones get their own table.

    The arguments after the first older one are marked keyword-only: the signature as shown no longer gives
    their positions. The entry of the constructor stands below the one of its class and tables the same arguments,
    so it does not list them again.
    """
    model = _documented_model(what, name, obj)
    if model is None:
        return None
    from sphinx.util.inspect import stringify_signature

    import tmhp

    if what == "method" and _tables_its_constructor("class", getattr(tmhp, model)):
        return "(…)", None
    older = _older_arguments(model)
    parameters: list[inspect.Parameter] = []
    keyword_only = False
    for parameter in inspect.signature(getattr(tmhp, model)).parameters.values():
        if parameter.name in older:
            keyword_only = True
            continue
        if keyword_only and parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD:
            parameter = parameter.replace(kind=inspect.Parameter.KEYWORD_ONLY)
        parameters.append(parameter.replace(annotation=inspect.Parameter.empty))
    shown = stringify_signature(inspect.Signature(parameters), show_return_annotation=False)
    return shown.replace("\\", "\\\\"), None


def _drop_older_argument_fields(
    _app: Sphinx, what: str, name: str, obj: object, _options: object, lines: list[str]
) -> None:
    """Remove the type fields sphinx-autodoc-typehints adds for a model's older arguments."""
    model = _documented_model(what, name, obj)
    if model is None:
        return
    fields = re.compile(rf"^:(?:param|type) (?:{'|'.join(map(re.escape, _older_arguments(model)))}):")
    kept: list[str] = []
    dropping = False
    for line in lines:
        if fields.match(line):
            dropping = True
        elif not (dropping and line.startswith(" ")):
            dropping = False
            kept.append(line)
    lines[:] = kept


class _DeprecatedArguments(SphinxDirective):
    """Table a model's older constructor arguments and the ones to use instead."""

    required_arguments = 1

    def run(self) -> list[nodes.Node]:
        from tmhp._deprecated_arguments import DEPRECATED_ARGUMENTS

        model = self.arguments[0]
        scope = _DEPRECATED_SCOPES[model]
        arguments = DEPRECATED_ARGUMENTS[scope]

        def literal(text: str) -> str:
            return re.sub(r"\b([A-Za-z]\w*_\w+)\b", r"``\1``", text)

        lines = [".. list-table::", "   :header-rows: 1", "", "   * - Argument", "     - Use instead"]
        for argument in arguments:
            use = " and ".join(f"``{name}``" for name in argument.use)
            note = f". {literal(argument.note)}" if argument.note else ""
            lines += [f"   * - ``{argument.name}``", f"     - {use}{note}"]
        container = nodes.container()
        self.state.nested_parse(StringList(lines, source=self.get_source_info()[0]), self.content_offset, container)
        table = next(container.findall(nodes.table))
        table["classes"].append("deprecated-arguments")
        standard = self.env.get_domain("std")
        for argument, row in zip(arguments, next(table.findall(nodes.tbody)).findall(nodes.row), strict=True):
            # Searching an older name lands on its row.
            row["ids"].append(nodes.make_id(f"deprecated-{scope}-{argument.name}"))
            standard.note_object("model-parameter", f"{model}.{argument.name}", row["ids"][0], location=row)
        return container.children


# Constructors whose argument groups were rendered as tables; their type fields are dropped.
_TABLED_CONSTRUCTORS: set[str] = set()


def _constructor_tables(_app: Sphinx, what: str, name: str, _obj: object, _options: object, lines: list[str]) -> None:
    """Render a model constructor's argument groups as tables; a variant points to its model's."""
    if what != "method" or not name.endswith(".__init__"):
        return
    import tmhp
    from tmhp._constructor_docs import parameter_tables, parse_groups

    intro, groups = parse_groups(lines)
    if not groups:
        return
    owner = getattr(tmhp, name.removesuffix(".__init__").rpartition(".")[2])
    model = next(cls for cls in owner.__mro__ if cls.__name__ in _DEPRECATED_SCOPES)
    if model is owner:
        lines[:] = [*intro, "", *parameter_tables(model, groups)]
        _TABLED_CONSTRUCTORS.add(name)
    else:
        # A solar or battery variant passes its other keyword arguments on to the model.
        lines[:] = [
            f"The keyword arguments not named here are those of :class:`~tmhp.{model.__name__}`,",
            f"listed under :meth:`its constructor <tmhp.{model.__name__}.__init__>`.",
        ]


#: Stands for the colon of an attribute's first line while napoleon reads it.
_COLON = "\ue000"


def _hide_colon(_app: Sphinx, what: str, _name: str, _obj: object, _options: object, lines: list[str]) -> None:
    """Keep napoleon from reading "Failure reason: the cycle has no solution." as a type and its description."""
    if what in {"attribute", "data", "property"} and lines:
        lines[0] = lines[0].replace(":", _COLON)


def _show_colon(_app: Sphinx, _what: str, _name: str, _obj: object, _options: object, lines: list[str]) -> None:
    lines[:] = [line.replace(_COLON, ":") for line in lines]


def _head_with_rubrics(_app: Sphinx, what: str, _name: str, _obj: object, _options: object, lines: list[str]) -> None:
    """Set the underlined headings of a class or a function as rubrics: no section can stand inside an entry.

    Napoleon has replaced the headings it knows ("Parameters", "Notes") by then.
    """
    if what == "module":
        return
    for i in range(len(lines) - 1, 0, -1):
        heading = lines[i - 1]
        alone = i == 1 or not lines[i - 2].strip()
        if alone and heading[:1].strip() and re.fullmatch(r"([-=~])\1{2,}", lines[i].rstrip()):
            lines[i - 1 : i + 1] = [f".. rubric:: {heading.strip()}", f"   :class: {_DOCSTRING_HEADING}", ""]


def _tables_its_constructor(what: str, obj: object) -> bool:
    """Whether a documented class is a model whose constructor docstring groups its arguments."""
    if what != "class" or getattr(obj, "__name__", "") not in _DEPRECATED_SCOPES:
        return False
    from tmhp._constructor_docs import parse_groups

    return bool(parse_groups(inspect.getdoc(obj.__init__) or "")[1])


def _drop_type_fields(_app: Sphinx, what: str, name: str, obj: object, _options: object, lines: list[str]) -> None:
    """Keep only the tables in a tabled constructor: they give each argument's default, unit and meaning.

    The model's class entry loses the same fields: they would list every argument a second time.
    """
    if name not in _TABLED_CONSTRUCTORS and not _tables_its_constructor(what, obj):
        return
    kept: list[str] = []
    dropping = False
    for line in lines:
        if line.startswith((":param ", ":type ", ":rtype:")):
            dropping = True
        elif not (dropping and line.startswith(" ")):
            dropping = False
            kept.append(line)
    lines[:] = kept


def _check_public_api(app: Sphinx, env: BuildEnvironment) -> None:
    """Make a missing public import fail the docs job even without a nitpicky build."""
    import tmhp

    objects = env.get_domain("py").objects
    missing = [name for name in tmhp.__all__ if f"tmhp.{name}" not in objects]
    if missing:
        logging.getLogger(__name__).warning("Missing public TMHP references: %s", ", ".join(missing))


def _add_page_assets(app: Sphinx, pagename: str, _template: str, _context: dict, _doctree: object) -> None:
    """Let Sphinx version each asset and load dependencies before their widgets."""
    assets = _PAGE_ASSETS.get(pagename)
    if assets:
        for priority, path in enumerate(assets.get("css", ()), start=810):
            app.add_css_file(path, priority=priority)
        for path in assets["js"]:
            app.add_js_file(path, loading_method="defer")


def setup(app: Sphinx) -> None:
    """Keep navigation, search and page assets in sync with the published documents."""
    app.add_object_type("model-parameter", "model-parameter", objname="Model parameter")
    app.add_directive("deprecated-arguments", _DeprecatedArguments)
    # The pages are read again when one of these tables changes.
    for table in ("moved_sections", "renamed_sections", "renumbered_captions"):
        app.add_config_value(table, {}, "env", dict)
    # Before sphinx-autodoc-typehints (500) for the signature, after it for the fields it adds.
    app.connect("autodoc-process-signature", _current_signature, priority=400)
    app.connect("autodoc-process-docstring", _drop_older_argument_fields, priority=600)
    # Before napoleon and sphinx-autodoc-typehints (500), and after them.
    app.connect("autodoc-process-docstring", _constructor_tables, priority=400)
    app.connect("autodoc-process-docstring", _drop_type_fields, priority=600)
    app.connect("autodoc-process-docstring", _hide_colon, priority=400)
    app.connect("autodoc-process-docstring", _show_colon, priority=600)
    app.connect("autodoc-process-docstring", _head_with_rubrics, priority=600)
    app.connect("viewcode-follow-imported", _viewcode_definitions)
    app.connect("doctree-read", _index_api)
    app.connect("doctree-read", _keep_renamed_ids)
    app.connect("doctree-read", _address_docstring_headings)
    app.connect("env-updated", _check_public_api)
    app.connect("doctree-resolved", _keep_model_bookmarks)
    app.connect("doctree-resolved", _keep_moved_sections)
    app.connect("source-read", _track_page_assets)
    app.connect("html-page-context", _add_page_assets)
