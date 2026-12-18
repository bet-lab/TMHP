# Configuration file for the Sphinx documentation builder.
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import inspect
import os
import re
import sys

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

# -- Project information -------------------------------------------------------

project = "TMHP"
copyright = "2025, betlab"
author = "Habin Jo, Wonjun Choi"
release = "0.1.0"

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
        {"title": "Choose a model", "url": "models/index"},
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
    # Social-card image shown when the docs are linked on GitHub, Slack, etc.
    "og_image_url": "https://bet-lab.github.io/TMHP/_static/source_sink_matrix.svg",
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
ogp_image = "https://bet-lab.github.io/TMHP/_static/source_sink_matrix.svg"
ogp_image_alt = "TMHP source and sink family matrix"
ogp_use_first_image = True

# -- Sitemap ------------------------------------------------------------------

# html_baseurl is set above; sphinx-sitemap needs it to generate absolute URLs.
sitemap_url_scheme = "{link}"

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
                standard.note_object("model-parameter", f"{name}.{argument.astext()}", canonical.node_id)


# Each model's key in tmhp._deprecated_arguments, which lists the older
# constructor arguments the model still accepts and what replaced them.
_DEPRECATED_SCOPES = {
    "AirSourceHeatPumpBoiler": "ASHPB",
    "AirSourceHeatPump": "ASHP",
    "GroundSourceHeatPump": "GSHP",
    "GroundSourceHeatPumpBoiler": "GSHPB",
    "WaterSourceHeatPumpBoiler": "WSHPB",
}


def _sign_current_arguments(_app: Sphinx) -> None:
    """Sign each model with the arguments to use; the older ones get their own table."""
    import tmhp
    from tmhp._deprecated_arguments import DEPRECATED_ARGUMENTS

    for model, scope in _DEPRECATED_SCOPES.items():
        init = getattr(tmhp, model).__init__
        older = {argument.name for argument in DEPRECATED_ARGUMENTS[scope]}
        signature = inspect.signature(init)
        current = [parameter for parameter in signature.parameters.values() if parameter.name not in older]
        init.__signature__ = signature.replace(parameters=current)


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


def _check_public_api(app: Sphinx, env: BuildEnvironment) -> None:
    """Make a missing public import fail the docs job even without a nitpicky build."""
    import tmhp

    objects = env.get_domain("py").objects
    missing = [name for name in tmhp.__all__ if f"tmhp.{name}" not in objects]
    if missing:
        logging.getLogger(__name__).warning("Missing public TMHP references: %s", ", ".join(missing))


def _index_result_keys(app: Sphinx, doctree: nodes.document) -> None:
    """Give the result dictionary static row anchors and searchable, unit-bearing names."""
    if app.env.docname != "concepts/result-keys":
        return
    standard = app.env.get_domain("std")
    for table in doctree.findall(nodes.table):
        if not {"key-index", "state-index"}.intersection(table["classes"]):
            continue
        for row in next(table.findall(nodes.tbody)).findall(nodes.row):
            # State-point rows list all four properties. Other rows list keys in column one.
            source = row if "state-index" in table["classes"] else row[0]
            for key in source.findall(nodes.literal):
                name = key.astext()
                if not row["ids"]:
                    # Match reference.js so existing links into the dictionary still work.
                    row["ids"].append("key-" + re.sub(r"[^a-zA-Z0-9_]+", "-", name).rstrip("-"))
                standard.note_object("result-key", name, row["ids"][0])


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
    app.add_object_type("result-key", "result-key", objname="Result key")
    app.add_object_type("model-parameter", "model-parameter", objname="Model parameter")
    app.add_directive("deprecated-arguments", _DeprecatedArguments)
    app.connect("builder-inited", _sign_current_arguments)
    app.connect("viewcode-follow-imported", _viewcode_definitions)
    app.connect("doctree-read", _index_api)
    app.connect("doctree-read", _index_result_keys)
    app.connect("env-updated", _check_public_api)
    app.connect("doctree-resolved", _keep_model_bookmarks)
    app.connect("source-read", _track_page_assets)
    app.connect("html-page-context", _add_page_assets)
