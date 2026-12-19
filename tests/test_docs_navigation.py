"""Moved documentation pages keep their old addresses working.

``docs/source/conf.py`` maps each moved page's old address to its new one
(``redirects``), and ``docs/source/_templates/moved-page.html`` sends a reader on,
with the section anchor. An anchor follows the page when its heading kept its
text; the template maps the few that did not. This checks the map against the
source tree: an old page is gone, its new page exists, and every anchor the
template maps would otherwise be lost. ``scripts/check_docs_ui.py`` follows the
same addresses in a browser on a built site.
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
TEMPLATE = DOCS / str(_conf_value("redirect_html_template_file"))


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
    """The ids a page's headings and explicit labels give it."""
    lines = (DOCS / f"{doc}.rst").read_text(encoding="utf-8").split("\n")
    ids = {m.group(1) for line in lines if (m := re.fullmatch(r"\.\. _([\w-]+):", line))}
    for text, underline in zip(lines, lines[1:], strict=False):
        if text.strip() and not text.startswith((" ", "..")) and re.fullmatch(r"([=\-~^\"'`#*+])\1{2,}", underline):
            ids.add(_make_id(text.replace("``", "")))
    return ids


def _moved_anchors() -> list[tuple[str, str, str]]:
    """The template's anchor map: part of the old path, the anchor, the target relative to the old page."""
    text = TEMPLATE.read_text(encoding="utf-8")
    rows = re.findall(r'\["(/[\w-]+)", "#([\w-]+)", "([\w./-]+)"\]', text)
    assert rows, "the template's anchor map"
    return rows


@pytest.mark.parametrize(("source", "target"), sorted(REDIRECTS.items()))
def test_each_redirect_leaves_an_old_page_for_an_existing_one(source: str, target: str) -> None:
    assert not (DOCS / f"{source}.rst").exists(), f"{source} still exists; Sphinx would build it over the redirect"
    assert not (DOCS / f"{source}.md").exists(), source
    assert (DOCS / f"{_doc_of(source, target)}.rst").is_file(), (source, target)


def test_the_template_sends_on_with_the_anchor_and_says_so() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    assert text.count("${to_uri}") == 4  # canonical link, no-script refresh, script target, visible link
    assert "window.location.hash" in text
    assert re.search(r"<body>\s*<p>This page has moved to <a href=\"\$\{to_uri\}\">", text)
    # string.Template reads every other "$" as a placeholder.
    assert text.count("$") == text.count("${to_uri}")


@pytest.mark.parametrize(("part", "anchor", "target"), _moved_anchors())
def test_each_mapped_anchor_would_be_lost_without_the_map(part: str, anchor: str, target: str) -> None:
    (source,) = [old for old in REDIRECTS if f"/{posixpath.basename(old)}" == part]
    default = _doc_of(source, REDIRECTS[source])
    assert anchor not in _anchors(default), f"#{anchor} is on {default}; the map is not needed"
    mapped = _doc_of(source, target)
    assert (DOCS / f"{mapped}.rst").is_file(), mapped
    assert mapped != default


def test_the_annual_example_keeps_its_label_on_its_own_page() -> None:
    """``:ref:`annual-electricity``` and the old page's anchor both lead to the annual page."""
    assert "annual-electricity" in _anchors("tutorials/annual-electricity")


def test_the_naming_rules_moved_to_contributing() -> None:
    limits = (DOCS / "results" / "operating-limits.rst").read_text(encoding="utf-8")
    naming = (DOCS / "contributing" / "naming.rst").read_text(encoding="utf-8")
    rule = "``rated`` means a manufacturer/design reference operating point"
    assert rule in naming
    assert rule not in limits
    assert "naming rules" not in limits.lower()
