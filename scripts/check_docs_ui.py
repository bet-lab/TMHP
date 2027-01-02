# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.50,<2"]
# ///
"""Exercise a local Sphinx build as GitHub Pages under /TMHP/, without a server.

After building either data profile, run
`uv run scripts/check_docs_ui.py --install chromium [docs/build/html]`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

if TYPE_CHECKING:
    from collections.abc import Callable

    from playwright.sync_api import Browser, Locator, Page, Route

BASE = "https://docs.test/TMHP/"


def search(page: Page, start: str) -> None:
    """Keyboard search must preserve the project prefix from both root and nested pages."""
    from playwright.sync_api import expect

    page.goto(BASE + start)
    page.keyboard.press("Control+k")
    query = page.get_by_role("combobox", name="Find a page")
    expect(query).to_be_focused()
    query.fill("Quick start")
    expect(page.get_by_role("option", selected=True)).to_contain_text("getting-started/quickstart")
    query.press("Enter")
    expect(page).to_have_url(BASE + "getting-started/quickstart.html")


def search_marks(page: Page) -> None:
    """The page a full-text search opens marks the words, also in a name that may break at the end of a line."""
    from playwright.sync_api import expect

    name = "warn_if_loop_modelled_as_water"
    page.goto(BASE + f"search.html?q={name}")
    page.locator("#search-results a").first.click()
    expect(page).to_have_url(re.compile(r"/api/support/heat-transfer\.html"))
    page.wait_for_load_state()  # the address changes before the page is read
    article = page.locator("article")
    written = (article.text_content() or "").count(name)
    assert written
    expect(article.locator(".highlighted")).to_have_text([name] * written)


def reference_search(page: Page) -> None:
    """Check real index entries and their destinations, including same-page results."""
    from playwright.sync_api import expect

    page.goto(BASE + "api/index.html")
    for query, target in (
        ("ASHPB", "models/ashpb.html"),
        ("AirSourceHeatPumpBoiler", "api/models/ashpb.html#tmhp.air_source_heat_pump_boiler.AirSourceHeatPumpBoiler"),
        ("GroundSourceHeatPumpEmpirical", "api/models/gshp.html#tmhp.gshp_empirical.GroundSourceHeatPumpEmpirical"),
        ("analyze_dynamic", "api/models/ashp.html#tmhp.air_source_heat_pump.AirSourceHeatPump.analyze_dynamic"),
        (
            "T_source",
            "api/models/gshpb.html#tmhp.ground_source_heat_pump_boiler.GroundSourceHeatPumpBoiler.analyze_steady",
        ),
        ("cop_sys", "results/result-keys.html#key-cop_sys"),
        ("n_cond", "api/models/ashp.html#deprecated-ashp-n-cond"),
        ("v_river", "api/models/wshpb.html#argument-WaterSourceHeatPumpBoiler-v_river"),
        ("failure_reason", "results/result-keys.html#key-failure_reason"),
    ):
        page.keyboard.press("Control+k")
        field = page.get_by_role("combobox", name="Find a page")
        field.fill(query)
        expect(page.get_by_role("listbox").get_by_role("option", selected=True)).to_contain_text(query)
        field.press("Enter")
        expect(page).to_have_url(BASE + target)
        page.wait_for_load_state()  # the address changes before the page listens for the keys
        expect(field).to_be_hidden()
        if "#" in target:
            expect(page.locator(":target")).to_be_visible()


#: Each model's API page.
MODEL_PAGES = (
    ("ashp", "AirSourceHeatPump"),
    ("ashpb", "AirSourceHeatPumpBoiler"),
    ("gshp", "GroundSourceHeatPump"),
    ("gshpb", "GroundSourceHeatPumpBoiler"),
    ("wshpb", "WaterSourceHeatPumpBoiler"),
)


def deprecated_arguments(page: Page) -> None:
    """Each model is signed once with its current arguments, and its older ones have their own table."""
    for family, model in MODEL_PAGES:
        page.goto(BASE + f"api/models/{family}.html")
        found = page.evaluate(
            r"""model => {
                const names = selector => [...document.querySelectorAll(selector)].map(node => node.textContent);
                const rows = [...document.querySelectorAll("table.deprecated-arguments tbody tr")];
                return {
                    signature: names(`dt[id$=".${model}"] .sig-param > .n`),
                    init: names(`dt[id$=".${model}.__init__"] .sig-param > .n`),
                    older: rows.map(row => row.cells[0].textContent.trim()),
                    use: rows.flatMap(row => [...row.cells[1].querySelectorAll("code")].map(code => code.textContent)),
                    ids: rows.map(row => row.id),
                };
            }""",
            model,
        )
        signature, older = set(found["signature"]), found["older"]
        # The constructor's entry tables the same arguments, so its line does not list them again.
        assert signature and found["init"] == ["…"], (family, found["init"])
        assert older and len(set(older)) == len(older), (family, older)
        assert not signature.intersection(older), (family, signature.intersection(older))
        assert set(found["use"]) <= signature, (family, set(found["use"]) - signature)
        assert all(anchor.startswith("deprecated-") for anchor in found["ids"]), (family, found["ids"])


def constructor_parameters(page: Page, mobile: bool) -> None:
    """Each constructor tables every current argument once, with an anchor, and stacks the tables on a phone.

    A group of arguments is folded, and its line names them.
    """
    for family, model in MODEL_PAGES:
        page.goto(BASE + f"api/models/{family}.html")
        page.evaluate("document.fonts.ready")
        found = page.evaluate(
            r"""model => {
                const entry = id => document.querySelector(`dt[id$="${id}"]`);
                const init = entry(`.${model}.__init__`);
                const folds = [...init.nextElementSibling.querySelectorAll(".api-fold")];
                const open = folds.filter(fold => fold.open).length;
                folds.forEach(fold => { fold.open = true; });
                const tables = [...init.nextElementSibling.querySelectorAll("table.constructor-parameters")];
                const rows = tables.flatMap(table => [...table.tBodies[0].rows]);
                const fieldLists = entry => entry.nextElementSibling.querySelectorAll(
                    ":scope > dl.field-list, :scope > .api-fold > dl.field-list").length;
                return {
                    signature: [...entry(`.${model}`).querySelectorAll(".sig-param > .n")].map(node => node.textContent),
                    open,
                    named: folds.flatMap(fold => [...fold.querySelectorAll("summary code")].map(code => code.textContent)),
                    arguments: rows.map(row => row.cells[0].textContent.trim()),
                    ids: rows.map(row => row.id),
                    headers: tables.map(table => [...table.tHead.rows[0].cells].map(cell => cell.textContent.trim())),
                    fields: fieldLists(init) + fieldLists(entry(`.${model}`)),
                    // Names, defaults and units on one line each: a code element that wraps has several boxes.
                    broken: rows.flatMap(row => [...row.cells].slice(0, 3).flatMap(cell =>
                        [...cell.querySelectorAll("code")].filter(code => code.getClientRects().length > 1)
                            .map(code => code.textContent))),
                    tables: tables.map(table => {
                        const box = table.closest(".table-wrapper") ?? table.parentElement;
                        return {display: getComputedStyle(table).display, width: box.clientWidth,
                                content: box.scrollWidth, labelled: [...table.tBodies[0].rows].every(row =>
                                    [...row.cells].every(cell => cell.dataset.column))};
                    }),
                };
            }""",
            model,
        )
        listed = found["arguments"]
        assert listed and sorted(listed) == sorted(found["signature"]), (family, set(listed) ^ set(found["signature"]))
        assert len(set(listed)) == len(listed), family
        assert found["open"] == 0 and found["named"] == listed, (family, found["open"], found["named"])
        assert all(header == ["Argument", "Default", "Unit", "Meaning"] for header in found["headers"]), family
        assert len(set(found["ids"])) == len(found["ids"]), family
        assert all(anchor.startswith("argument-") for anchor in found["ids"]), family
        assert not found["broken"], (family, found["broken"])
        # The tables replace the field lists: no argument is listed a second time.
        assert found["fields"] == 0, (family, found["fields"])
        for i, table in enumerate(found["tables"], 1):
            if mobile:
                assert table["display"] == "block" and table["labelled"], (family, i, table)
                assert table["content"] <= table["width"], (family, i, table)
            else:
                assert table["display"] == "table", (family, i, table)


def api_folds(page: Page) -> None:
    """An API page opens as the list of its entries; an address opens what it points to, and one button the rest."""
    from playwright.sync_api import expect

    support, model = "api/support/heat-transfer.html", "api/models/ashpb.html"
    opened = page.locator(".api-fold[open]")
    for path in (support, model):
        page.goto(BASE + path)
        folds = page.locator(".api-fold").count()
        assert folds >= 20, (path, folds)
        expect(opened).to_have_count(0)
        page.get_by_role("button", name="Open all details").click()
        expect(opened).to_have_count(folds)
        page.get_by_role("button", name="Close all details").click()
        expect(opened).to_have_count(0)

    ashpb = "tmhp.air_source_heat_pump_boiler.AirSourceHeatPumpBoiler"
    for path, target, folds in (
        (support, "tmhp.air_properties.air_density", 1),
        # The members of a class stand in its fold, without folds of their own.
        (support, "tmhp.g_function.GFunction.step_mean", 1),
        # A constructor that repeats its class stands at the class.
        (support, "tmhp.g_function.GFunction.__init__", 1),
        (model, "argument-AirSourceHeatPumpBoiler-V_cmp_ref", 1),
        (model, f"{ashpb}.n_ou", 1),
        # The constructor has a fold for each group of arguments, and none of them is meant.
        (model, f"{ashpb}.__init__", 0),
        # A heading of a docstring.
        ("api/support/refrigerant-thermo.html", "wet-suction", 1),
        ("api/support/simulation.html", "heat-and-electricity", 1),
        ("api/support/simulation.html", "what-a-step-gives-the-subsystem", 1),
        ("api/support/simulation.html", "carried-state", 1),
        ("api/support/simulation.html", "exergy", 1),
        ("api/support/subsystems.html", "thermal-model", 1),
    ):
        page.goto("about:blank")
        page.goto(f"{BASE}{path}#{target}")
        expect(opened).to_have_count(folds)
        expect(page.locator(":target")).to_be_in_viewport()


def touch_search(page: Page) -> None:
    """Reach a result without a keyboard on phones and tablets, keeping full-text search available."""
    from playwright.sync_api import expect

    original = page.viewport_size
    assert original
    try:
        for width in (390, 768, 1024):
            page.set_viewport_size({"width": width, "height": original["height"]})
            page.goto(BASE)
            page.evaluate("document.fonts.ready")
            trigger = page.get_by_role("button", name="Find a page, API or result key")
            expect(trigger).to_have_text("Find", use_inner_text=True)
            bounds = trigger.bounding_box()
            assert bounds and bounds["width"] >= 44 and bounds["height"] >= 44, (width, bounds)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            if width == 390:
                page.locator("button[aria-controls='head-nav']").tap()
            expect(page.locator(".searchbox input[name=q]")).to_be_visible()
            if width == 390:
                page.locator("button[aria-controls='head-nav']").tap()
            trigger.tap()
            dialog = page.get_by_role("dialog", name="Find a page, API or result key")
            field = dialog.get_by_role("combobox")
            expect(field).to_be_focused()
            dialog.get_by_role("button", name="Close").tap()
            expect(trigger).to_be_focused()
            trigger.tap()
            field.fill("cop_sys")
            dialog.get_by_role("option", name=re.compile("cop_sys")).tap()
            expect(page).to_have_url(BASE + "results/result-keys.html#key-cop_sys")
            expect(page.locator(":target")).to_contain_text("cop_sys [-]")
    finally:
        page.set_viewport_size(original)


def navigation(page: Page, mobile: bool) -> None:
    """Keep the home menu compact, the current section open and old fragments reachable."""
    from playwright.sync_api import expect

    page.goto(BASE)
    sidebar = page.locator(".globaltoc > ul:first-of-type")
    if mobile:
        page.locator("button[aria-controls='lside']").tap()
    entries = sidebar.locator(":scope > li > a")
    expect(entries).to_have_text(
        [
            "Getting started",
            "Models",
            "How-to guides",
            "Results & troubleshooting",
            "Integrations",
            "Model theory",
            "API reference",
            "Validation",
        ]
    )
    expect(entries.last).to_be_in_viewport()
    entries.filter(has_text="Results & troubleshooting").click()
    expect(page).to_have_url(BASE + "results/index.html")
    if mobile:
        page.locator("button[aria-controls='lside']").tap()
    expect(sidebar.get_by_role("link", name="Result keys", exact=True)).to_be_visible()
    expect(sidebar.locator(":scope > li > ul:visible")).to_have_count(1)

    page.goto(BASE)
    if mobile:
        page.locator("button[aria-controls='head-nav']").tap()
    header = page.locator(".sy-head-links")
    if not mobile:
        header.get_by_role("button", name="Reference").press("Enter")
    header.get_by_role("link", name="API reference").click()
    expect(page).to_have_url(BASE + "api/index.html")


#: What readers look for, and the page that answers it (the ``index`` directives of the pages).
SOUGHT = {
    "tank temperature": "concepts/shared/tank",
    "heat exchanger UA": "validation/defaults",
    "defrost": "concepts/shared/frost",
    "glycol": "concepts/shared/loop-liquid",
    "antifreeze": "concepts/shared/loop-liquid",
    "why is the heat pump off": "results/failure-reasons",
    "refrigerant": "tutorials/swap-refrigerant",
    "part load": "validation/part-load",
    "COP": "results/result-keys",
    "compressor": "concepts/shared/compressor",
    "efficiency map": "concepts/compressor-efficiency",
    "FMU": "integrations/fmu",
    "EnergyPlus": "integrations/energyplus-python",
}


def search_order(page: Page) -> None:
    """A full-text search for a main subject starts with the page about it, quotes it and opens it at its heading."""
    from playwright.sync_api import expect

    for query, name in SOUGHT.items():
        page.goto(BASE + f"search.html?q={query}")
        first = page.locator("#search-results li a").first
        expect(first).to_have_attribute("href", re.compile(rf"{re.escape(name)}\.html"))
        expect(page.locator("#search-results li").first.locator("p.context")).not_to_be_empty()
    first.click()
    expect(page.locator(":target h1")).to_be_in_viewport()
    # An entry that holds the words counts for them too: "heat pump off" brought its page first here.
    page.goto(BASE + "search.html?q=heat pump")
    expect(first).to_have_attribute("href", re.compile("heat_pump"))


def menus(page: Page, mobile: bool) -> None:
    """Escape closes a menu and gives its button the focus back; choosing a section or leaving the menu closes it too."""
    from playwright.sync_api import expect

    page.goto(BASE + "concepts/shared/tank.html")
    if not mobile:
        button = page.locator(".sy-head-links").get_by_role("button", name="Guides")
        for leave in (lambda: page.keyboard.press("Escape"), lambda: page.locator(".sy-head-brand").focus()):
            expect(button).to_have_attribute("aria-expanded", "false")
            button.press("Enter")
            expect(button).to_have_attribute("aria-expanded", "true")
            leave()
            expect(button).to_have_attribute("aria-expanded", "false")
        return
    # 21 px from the middle of its icon a tap still reaches the button.
    reached = page.locator(".sy-breadcrumbs .js-menu").evaluate_all("""buttons => buttons.map(button => {
        const box = button.getBoundingClientRect(), area = getComputedStyle(button, "::after");
        const left = box.left + parseFloat(area.left), top = box.top + parseFloat(area.top);
        return [[1, 1], [43, 1], [1, 43], [43, 43]].every(([x, y]) =>
            button.contains(document.elementFromPoint(left + x, top + y)));
    })""")
    assert reached == [True, True], reached
    for menu in ("rside", "lside", "head-nav"):
        button = page.locator(f"button[aria-controls='{menu}']:not(.rside-close)")
        button.tap()
        expect(page.locator(f"#{menu}")).to_have_attribute("aria-hidden", "false")
        if menu == "head-nav":  # its lists are open: their buttons are titles
            page.locator("#head-nav").get_by_role("button", name="Guides").tap()
        else:
            page.keyboard.press("Control+k")
            page.keyboard.press("Escape")
            expect(page.locator("dialog[open]")).to_have_count(0)
            # Not to_be_visible: a menu that closes stays in view while it slides away.
            assert page.locator(f"#{menu}").get_attribute("aria-hidden") == "false", menu
        page.keyboard.press("Escape")
        expect(page.locator(f"#{menu}")).to_be_hidden()
        expect(button).to_be_focused()
        # The titles of the lists open nothing on a phone, so they say nothing about a state.
        expect(page.locator(".sy-head-links button.js-menu[aria-expanded]")).to_have_count(0)
        # The keyboard goes into the menu, and the menu closes behind it.
        button.press("Enter")
        expect(page.locator(f"#{menu} a:focus")).to_have_count(1)
        page.locator(".sy-breadcrumbs").get_by_role("link", name="Shared submodels").focus()
        expect(page.locator(f"#{menu}")).to_be_hidden()
    contents = page.locator("button[aria-controls='rside']:not(.rside-close)")
    contents.tap()
    page.locator("#rside .localtoc a").nth(2).tap()
    expect(page.locator("#rside")).to_be_hidden()
    expect(page.locator(":target")).to_be_in_viewport()
    contents.tap()
    page.locator(".rside-close").tap()
    expect(contents).to_be_focused()


def tablet(page: Page) -> None:
    """The menu beside the article waits for 1024 px, so that a wider window never narrows the text below a phone's."""
    from playwright.sync_api import expect

    usual = page.viewport_size
    assert usual
    page.goto(BASE + "getting-started/minimal-input.html")
    for width in (768, 820, 1023, 1024):
        page.set_viewport_size({"width": width, "height": 1100})
        shown = expect(page.locator(".globaltoc"))
        shown.to_be_in_viewport() if width >= 1024 else shown.not_to_be_in_viewport()
        room = page.locator("article").evaluate("el => el.getBoundingClientRect().width")
        assert room > 680, (width, room)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    page.set_viewport_size({"width": 820, "height": 1100})
    menu = page.locator("#lside")
    expect(menu).to_be_hidden()  # and so out of the way of the Tab key
    button = page.locator(".sy-breadcrumbs button[aria-controls='lside']")
    button.press("Enter")
    expect(menu.locator("a.current").first).to_be_focused()
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    # A tablet turned on its side has the menu beside the page again, for a screen reader too.
    for leave in (lambda: page.keyboard.press("Escape"), lambda: None):
        button.click()
        leave()
        page.set_viewport_size({"width": 1180, "height": 820})
        page.wait_for_function("!document.body.dataset.expanded", timeout=2_000)
        expect(menu).to_be_visible()
        assert menu.get_attribute("aria-hidden") is None
        page.set_viewport_size({"width": 820, "height": 1100})
        expect(menu).to_be_hidden()
    # A list of the header left open is closed after the turn to a phone's width and back.
    guides = page.locator(".sy-head-links").get_by_role("button", name="Guides")
    guides.press("Enter")  # a pointer over the list would keep it in view
    expect(guides).to_have_attribute("aria-expanded", "true")
    for width in (600, 820):
        page.set_viewport_size({"width": width, "height": 1100})
        page.wait_for_function("!document.body.dataset.expanded", timeout=2_000)
    expect(guides).to_have_attribute("aria-expanded", "false")
    expect(page.locator(".sy-head-links").get_by_role("link", name="How-to guides")).to_be_hidden()
    page.set_viewport_size(usual)


def tables_and_folds(page: Page) -> None:
    """A closed fold has the border of an open one, a row reads from its top and a column of numbers is flush right."""
    page.goto(BASE + "tutorials/swap-refrigerant.html")
    columns = page.locator("#refrigerant-size-and-safety tr").evaluate_all(
        "rows => rows.map(row => [...row.cells].map(cell => cell.classList.contains('number')))"
    )
    assert columns, "no table"
    assert all(row == [False, True, True, False] for row in columns), columns
    aligned = page.locator("#refrigerant-size-and-safety tbody td.number").first.evaluate(
        "cell => [getComputedStyle(cell).verticalAlign, cell.closest('.stackable-table') ? 'right' : getComputedStyle(cell).textAlign]"
    )
    assert aligned == ["top", "right"], aligned
    # Digits compare within one unit: not 15.1 cm³ above 48.5 rev/s, nor below a name such as "rated speed [rev/s]".
    for name, held in (
        ("getting-started/minimal-input", {"Value": False}),
        ("concepts/refrigerant-and-coolprop", {"R32": False, "R290": False}),
        ("concepts/models/gshp", {"Q_bhe": True, "Q_unmet": True, "E_tot": True}),
    ):
        page.goto(BASE + f"{name}.html")
        for heading, number in held.items():
            cells = page.locator("article th").filter(has_text=re.compile(rf"^{heading}\b"))
            found = cells.evaluate_all("cells => [...new Set(cells.map(cell => cell.classList.contains('number')))]")
            assert found == [number], (name, heading, found)
    page.goto(BASE + "concepts/shared/tank.html")
    borders = page.locator("details.sd-dropdown:not(.key-more)").first.evaluate("""fold => [false, true].map(open => {
        fold.open = open;
        const style = getComputedStyle(fold);
        return [style.borderTopWidth, style.borderLeftWidth, style.borderTopColor];
    })""")
    assert borders[0] == borders[1], borders
    assert borders[0][0] == "1px", borders


def printed(page: Page) -> None:
    """On paper the folds are open, the text has the whole width, and a chart names the choice it shows."""
    from playwright.sync_api import expect

    page.emulate_media(media="print")
    page.goto(BASE + "concepts/shared/tank.html")
    folds = page.locator("details.sd-dropdown:not([open]) > .sd-card-body")
    assert min(folds.evaluate_all("bodies => bodies.map(body => body.getBoundingClientRect().height)")) > 20
    assert page.locator(".sy-main").evaluate("el => el.getBoundingClientRect().width === innerWidth")
    page.goto(BASE + "models/ashpb.html")
    chart = page.locator(".tmhp-chart.is-ready").first
    expect(chart.locator(".tc-choice label:visible")).to_have_text(["50 °C"])
    adjust = "marks => [...new Set(marks.map(mark => getComputedStyle(mark).printColorAdjust))]"
    assert chart.locator(".om-ramp i, .om-off-key").evaluate_all(adjust) == ["exact"]
    page.goto(BASE + "getting-started/minimal-input.html")
    assert page.locator(".sd-tab-content").count() == page.locator(".sd-tab-content:visible").count() > 1
    page.goto(BASE + "integrations/energyplus-python.html")
    cut = page.locator("article pre").evaluate_all(
        "all => all.filter(el => el.scrollWidth > el.clientWidth + 1).length"
    )
    assert cut == 0, "code runs off the paper"
    page.emulate_media(media="screen")
    chosen = page.evaluate("document.documentElement.className")
    for event, theme in (("beforeprint", "light"), ("afterprint", chosen)):
        page.evaluate("name => dispatchEvent(new Event(name))", event)
        assert page.evaluate("document.documentElement.className") == theme, event


#: What a bookmark lands on: its target, or the section that holds it when the target is a label's
#: empty span written before the section's heading.
LANDED = ":target:not(:empty), section:has(> :target:empty)"


def model_bookmarks(page: Page) -> None:
    """Check where permalinks from the original single-page guides actually land."""
    from playwright.sync_api import expect

    for bookmark, landing in (
        (
            "models/ashpb.html#tmhp.air_source_heat_pump_boiler.AirSourceHeatPumpBoiler.analyze_steady",
            "api/models/ashpb.html#tmhp.air_source_heat_pump_boiler.AirSourceHeatPumpBoiler.analyze_steady",
        ),
        ("models/ashpb.html#source-side-mechanics", "concepts/models/ashpb.html#source-side-mechanics"),
        # Frost left the theory pages for a shared page: the guide's bookmark follows both moves.
        ("models/ashp.html#ashp-frost-coil", "concepts/shared/frost.html#ashp-frost-coil"),
        ("models/ashpb.html#ashpb-frost", "concepts/shared/frost.html#ashpb-frost"),
        # The collector, PV and battery left the ASHPB theory page for a shared page.
        ("models/ashpb.html#pv-ess", "concepts/shared/subsystems.html#pv-ess"),
    ):
        page.goto(BASE + bookmark)
        expect(page).to_have_url(BASE + landing)
        expect(page.locator(LANDED)).to_be_visible()
    for family in ("ashpb", "gshpb"):
        for anchor, variant in (("usage", "preheat"), ("id1", "tank")):
            bookmark = f"models/{family}.html#{anchor}"
            page.goto(BASE + bookmark)
            expect(page).to_have_url(BASE + "api/" + bookmark)
            expect(page.locator(":target")).to_contain_text(f"{family.upper()}_STC_{variant}")

    frost = "shared/frost"  # the frost tables and figure moved on from the theory pages
    for family, number, content, theory in (
        ("ashp", 1, "System COP by fan flow", "models/ashp"),
        ("ashp", 2, "Default 4 kW unit, 35 °C outdoor", "models/ashp"),
        ("ashp", 3, "Frost adjustment at 2 °C", frost),
        ("ashp", 4, "System COP under frost", frost),
        ("ashp", 5, "COP multiplier at the estimated coil temperature", frost),
        ("ashp", 6, "Capacity multiplier at the estimated coil temperature", frost),
        ("ashp", 7, "The multipliers of the study", frost),
        ("ashp", 8, "Electricity of a heating season", frost),
        ("ashpb", 2, "system_schematic.png", "models/ashpb"),
        ("ashpb", 3, "The default 15 kW unit delivering 8 kW", frost),
        ("ashpb", 4, "State of charge", "shared/subsystems"),
        ("gshp", 1, "4 kW R32 unit, heating at 20 °C", "models/gshp"),
    ):
        page.goto(BASE + f"models/{family}.html#id{number}")
        expect(page).to_have_url(re.compile(rf"/concepts/{theory}\.html#"))
        target = page.locator(":target")
        if content.endswith(".png"):
            expect(target.locator("img")).to_have_attribute("src", re.compile(re.escape(content) + "$"))
        elif (family, number) == ("ashpb", 4):
            expect(target).to_contain_text(content)
        elif (family, number) == ("ashp", 7):  # a chart: its caption is that of a figure
            expect(target.locator("figcaption")).to_contain_text(content)
        else:
            expect(target.locator("caption")).to_contain_text(content)


#: A heading whose text changed: its page, the old id it keeps (conf.py ``renamed_sections`` or an explicit
#: label) and its new text.
RENAMED_HEADINGS = (
    ("concepts/models/gshp.html", "cop-boundary", "What the COP includes"),
    (
        "concepts/refrigerant-and-coolprop.html",
        "subcritical-operation-r32-r290-r410a-r134a",
        "The critical temperature is a hard limit",
    ),
    (
        "concepts/refrigerant-and-coolprop.html",
        "supercritical-transcritical-operation-r744-not-supported",
        "The critical temperature is a hard limit",
    ),
    (
        "concepts/refrigerant-and-coolprop.html",
        "mapping-coolprop-errors-to-failure-reason",
        "The critical temperature is a hard limit",
    ),
    ("concepts/refrigerant-and-coolprop.html", "why-coolprop-specifically", "Why CoolProp"),
    ("tutorials/swap-refrigerant.html", "refrigerant-properties", "Which refrigerants run"),
    ("tutorials/swap-refrigerant.html", "refrigerant-catalogue", "Which refrigerants run"),
    ("tutorials/swap-refrigerant.html", "picking-by-application", "Which refrigerants run"),
    ("tutorials/swap-refrigerant.html", "screening-criteria-summary", "Which refrigerants run"),
    ("tutorials/swap-refrigerant.html", "sweep", "Sweep four refrigerants"),
    ("tutorials/swap-refrigerant.html", "the-cycles-side-by-side", "Reading the result"),
    ("tutorials/swap-refrigerant.html", "compare-two-cycle-diagrams", "Reading the result"),
    ("tutorials/visualize-the-cycle.html", "the-t-s-companion-view", "Plot a solved boiler cycle"),
    (
        "concepts/models/gshpb.html",
        "steady-state-a-request-without-an-operating-point",
        "Where the machine runs",
    ),
    ("concepts/models/ashp.html", "cop-boundary", "What the power and the COP include"),
    ("concepts/models/ashp.html", "source-side-mechanics", "Fans and air"),
    ("concepts/models/ashp.html", "sink-side-mechanics", "Fans and air"),
    ("concepts/models/ashp.html", "frost-and-defrost", "Wet outdoor coil (heating)"),
    ("concepts/models/ashp.html", "references", "Coils in humid air"),
    ("concepts/shared/frost.html", "the-averaged-row", "What the row reports"),
    ("concepts/models/gshpb.html", "stc-to-ground-loop", "Solar heat to the ground loop"),
    ("concepts/models/gshpb.html", "stc-routed-between-tank-and-ground", "Solar heat routed between tank and ground"),
    ("integrations/index.html", "model-core-and-adapter-seams", "How EnergyPlus and an FMI master run the ASHPB"),
    ("integrations/fmu.html", "input-output-boundary", "Inputs and outputs"),
    ("integrations/energyplus-python.html", "input-output-boundary", "Inputs and outputs"),
    ("models/ashp.html", "air-source-heat-pump-ashp-space-conditioning", "Air-source heat pump (ASHP)"),
    ("models/gshp.html", "ground-source-heat-pump-gshp-space-conditioning", "Ground-source heat pump (GSHP)"),
    ("validation/part-load.html", "two-different-curves", "What the curves show"),
    ("validation/part-load.html", "panel-a-fixed-temperatures", "What the curves show"),
    ("validation/part-load.html", "panel-b-the-certification-trajectory", "Against certified units"),
    ("validation/compressor-maps.html", "compressor-efficiency-maps", "Compressor map fit and scores"),
    (
        "validation/compressor-maps.html",
        "why-the-evaporating-temperature",
        "The evaporating temperature and the refrigerant",
    ),
    ("validation/compressor-maps.html", "the-comparison-that-chose-the-axes", "The comparison that chose the form"),
    ("api/models/ashpb.html", "air-source-boiler-api-ashpb", "ASHPB API"),
    ("api/models/gshpb.html", "ground-source-boiler-api-gshpb", "GSHPB API"),
    ("api/models/wshpb.html", "water-source-boiler-api-wshpb", "WSHPB API"),
    ("api/models/ashp.html", "air-source-space-conditioning-api-ashp", "ASHP API"),
    ("api/models/gshp.html", "ground-source-space-conditioning-api-gshp", "GSHP API"),
    ("results/failure-reasons.html", "off-mode-fallback", "What an off row contains"),
    ("results/failure-reasons.html", "how-to-branch-on-it", "Checking a run in code"),
)


#: A figure, a table or an entry of a list of contents that had a number for an address: its page, that number
#: (conf.py ``renumbered_captions``) and words of what shows its content now.
RENUMBERED_CAPTIONS = (
    ("concepts/shared/ground-response.html", "id2", "Drop below the undisturbed ground"),
    ("concepts/shared/ground-response.html", "id3", "Drop below the undisturbed ground"),
    ("concepts/shared/ground-response.html", "id8", "Drop below the undisturbed ground"),
    ("concepts/shared/ground-response.html", "id9", "Drop below the undisturbed ground"),
    ("concepts/shared/ground-response.html", "id10", "The default machines in one-minute steps"),
    ("concepts/shared/ground-response.html", "id11", "The default machines in one-minute steps"),
    ("concepts/shared/ground-response.html", "id12", "The default machines in one-minute steps"),
    ("concepts/shared/ground-response.html", "id15", "The steady model"),
    ("concepts/shared/ground-response.html", "id16", "Dynamic borehole model"),
    ("concepts/shared/ground-response.html", "id18", "References"),
    ("concepts/shared/ground-response.html", "id19", "API"),
    ("getting-started/first-dynamic-simulation.html", "id1", "The run of the code above"),
    ("models/index.html", "id1", "The five families share the same refrigerant cycle"),
    ("tutorials/borehole-field.html", "id1", "The arguments of a field"),
    ("tutorials/borehole-field.html", "id2", "8 kW GSHPB"),
    ("tutorials/swap-refrigerant.html", "id1", "The four cycles of the sweep"),
    ("tutorials/visualize-the-cycle.html", "id1", "The P–h diagram (a) and the T–s diagram (b)"),
    ("tutorials/visualize-the-cycle.html", "id2", "The P–h diagram (a) and the T–s diagram (b)"),
    ("validation/defaults.html", "id3", "The sizes these rules give a machine of 8 kW"),
    ("validation/defaults.html", "id4", "Default displacement for each kilowatt"),
    ("validation/defaults.html", "id5", "The sizes these rules give a machine of 8 kW"),
    ("validation/defaults.html", "id6", "Catalogue airflow laws"),
    ("validation/defaults.html", "id7", "Catalogue units and the default"),
    ("validation/index.html", "id2", "What the catalogues cover"),
    ("validation/part-load.html", "id1", "A 9 kW R32 ASHPB in steady operation"),
    ("validation/part-load.html", "id2", "A 3.5 kW R32 ASHP in steady operation"),
)


def renumbered_captions(page: Page) -> None:
    """An old number opens what shows the content of its figure, table or section now."""
    from playwright.sync_api import expect

    around = "ancestor-or-self::*[self::figure or self::details or self::section or self::div[@id]][1]"
    for address, number, words in RENUMBERED_CAPTIONS:
        page.goto(f"{BASE}{address}#{number}")
        expect(page).to_have_url(f"{BASE}{address}#{number}")
        shown = page.locator(":target").first.locator(f"xpath={around}")
        expect(shown).to_contain_text(words)
        expect(shown).to_be_in_viewport()


def renamed_headings(page: Page) -> None:
    """An old heading id is on its page once and opens the renamed heading, from its page and from the guide.

    A model guide forwards a bookmark of its theory or API page's old id there (``_keep_model_bookmarks``).
    """
    from playwright.sync_api import expect

    for address, old, heading in RENAMED_HEADINGS:
        bookmarks = [address]
        if address.startswith(("concepts/models/", "api/models/")):
            bookmarks.append("models/" + address.rsplit("/", 1)[1])
        for bookmark in bookmarks:
            page.goto(f"{BASE}{bookmark}#{old}")
            expect(page).to_have_url(f"{BASE}{address}#{old}")
            expect(page.locator(f'[id="{old}"]')).to_have_count(1)
            section = page.locator(f'section:has(> [id="{old}"]:empty)')
            expect(section).to_have_count(1)
            # The heading link after the text is a pilcrow or an icon.
            expect(section.locator(":scope > :is(h1, h2, h3)")).to_have_text(
                re.compile("^" + re.escape(heading) + r"\W*$")
            )


#: Old address of a moved page (with an anchor) and where it must land.
MOVED_PAGES = (
    ("concepts/result-keys.html#key-cop_sys", "results/result-keys.html#key-cop_sys"),
    (
        "concepts/failure-reason-semantics.html#invalid-input-versus-an-unsolvable-point",
        "results/failure-reasons.html#invalid-input-versus-an-unsolvable-point",
    ),
    (
        "developer/reference-operating-limits.html#reading-capacity-binding",
        "results/operating-limits.html#reading-capacity-binding",
    ),
    ("developer/reference-operating-limits.html#developer-reference-naming-rules", "contributing/naming.html"),
    ("models/reference-state.html#rating-conditions", "concepts/shared/compressor.html#rating-conditions"),
    ("models/ground-response.html#the-steady-model", "concepts/shared/ground-response.html#the-steady-model"),
    ("models/ground-flow.html#example", "concepts/shared/ground-flow.html#example"),
    ("validation/adding-a-catalogue.html#the-steps", "contributing/adding-a-catalogue.html#the-steps"),
    ("tutorials/source-workflows.html", "tutorials/index.html"),
    ("tutorials/source-workflows.html#heating-and-cooling-over-a-day", "tutorials/heat-and-cool-a-room.html"),
    (
        "tutorials/source-workflows.html#ground-source-space-conditioning",
        "tutorials/heat-and-cool-a-room.html#ground-source-space-conditioning",
    ),
    ("tutorials/source-workflows.html#annual-electricity", "tutorials/annual-electricity.html"),
    ("tutorials/source-workflows.html#annual-heating-and-cooling-electricity", "tutorials/annual-electricity.html"),
    (
        "tutorials/source-workflows.html#hot-water-from-the-ground-or-a-water-loop",
        "tutorials/hot-water-from-a-loop.html",
    ),
    # Sections that left a page which is still there (conf.py moved_sections).
    ("concepts/models/ashp.html#ashp-frost", "concepts/shared/frost.html#ashp-frost"),
    ("concepts/models/ashp.html#ashp-frost-coil", "concepts/shared/frost.html#ashp-frost-coil"),
    ("concepts/models/ashp.html#ashp-frost-adjustment", "concepts/shared/frost.html#ashp-frost-adjustment"),
    ("concepts/models/ashp.html#ashp-frost-load", "concepts/shared/frost.html#ashp-frost-load"),
    ("concepts/models/ashp.html#ashp-frost-load-cop", "concepts/shared/frost.html#ashp-frost-load-cop"),
    ("concepts/models/ashp.html#ashp-frost-dry", "concepts/shared/frost.html#ashp-frost-dry"),
    ("concepts/models/ashp.html#ashp-frost-band", "concepts/shared/frost.html#ashp-frost-band"),
    ("concepts/models/ashp.html#ashp-frost-band-cop", "concepts/shared/frost.html#ashp-frost-band-cop"),
    ("concepts/models/ashp.html#ashp-frost-band-capacity", "concepts/shared/frost.html#ashp-frost-band-capacity"),
    ("concepts/models/ashp.html#ashp-frost-band-figure", "concepts/shared/frost.html#ashp-frost-band-figure"),
    ("concepts/models/ashp.html#ashp-frost-season-energy", "concepts/shared/frost.html#ashp-frost-season-energy"),
    ("concepts/models/gshpb.html#gshpb-tank-backends", "concepts/shared/tank.html#gshpb-tank-backends"),
    ("concepts/models/gshpb.html#tank-backends", "concepts/shared/tank.html#gshpb-tank-backends"),
    ("concepts/models/gshpb.html#source-fluid", "concepts/shared/loop-liquid.html#source-fluid"),
    ("concepts/models/gshpb.html#ground-loop-liquid-and-its-freezing-limit", "concepts/shared/loop-liquid.html"),
    ("concepts/models/gshpb.html#stc-preheat", "concepts/shared/subsystems.html#stc-preheat"),
    (
        "concepts/models/gshpb.html#the-solar-preheat-circuit",
        "concepts/shared/subsystems.html#the-solar-preheat-circuit",
    ),
    ("concepts/models/gshpb.html#stc-tank-loop", "concepts/shared/subsystems.html#stc-tank-loop"),
    ("concepts/models/gshpb.html#the-solar-tank-loop", "concepts/shared/subsystems.html#the-solar-tank-loop"),
    ("concepts/models/gshpb.html#pv-ess", "concepts/shared/subsystems.html#pv-ess"),
    (
        "concepts/models/gshpb.html#solar-power-and-a-battery",
        "concepts/shared/subsystems.html#solar-power-and-a-battery",
    ),
    ("concepts/models/gshpb.html#gshpb-g-function-figure", "concepts/shared/bore-fields.html#ground-fields-chart"),
    # The figure's number on the guide, from before the guide and the theory were two pages.
    ("models/gshpb.html#id2", "concepts/shared/bore-fields.html#ground-fields-chart"),
    ("concepts/shared/ground-response.html#checks", "validation/ground-response.html"),
    (
        "concepts/shared/ground-response.html#bore-fields-and-pipe-configurations",
        "concepts/shared/bore-fields.html",
    ),
    (
        "concepts/shared/ground-response.html#id4",
        "validation/ground-response.html#ground-response-part-step-error",
    ),
    ("concepts/shared/ground-response.html#id5", "validation/ground-response.html#ground-response-checks-chart"),
    ("concepts/shared/ground-response.html#id6", "validation/ground-response.html#ground-response-checks-chart"),
    ("concepts/shared/ground-response.html#id7", "validation/ground-response.html#ground-response-checks-chart"),
    ("concepts/shared/ground-response.html#id13", "concepts/shared/bore-fields.html#borehole-resistance-by-pipe"),
    ("concepts/shared/ground-response.html#id14", "concepts/shared/bore-fields.html#ground-fields-chart"),
    ("concepts/shared/ground-response.html#id17", "concepts/shared/bore-fields.html"),
    (
        "concepts/models/ashpb.html#id1",
        "concepts/shared/condensing-limit-charging.html#charging-verdicts-dry-coil",
    ),
    ("concepts/models/ashpb.html#ashpb-frost", "concepts/shared/frost.html#ashpb-frost"),
    ("concepts/models/ashpb.html#ashpb-frost-example", "concepts/shared/frost.html#ashpb-frost-example"),
    ("concepts/models/ashpb.html#solar-preheat-example", "tutorials/solar-preheat.html"),
    ("concepts/models/ashpb.html#ashpb-solar-inputs", "concepts/shared/subsystems.html#ashpb-solar-inputs"),
    (
        "concepts/models/ashpb.html#solar-inputs-and-the-collector-model",
        "concepts/shared/subsystems.html#solar-inputs-and-the-collector-model",
    ),
    ("concepts/models/ashpb.html#ashpb-stc-preheat", "concepts/shared/subsystems.html#ashpb-stc-preheat"),
    ("concepts/models/ashpb.html#stc-preheat", "concepts/shared/subsystems.html#stc-preheat"),
    (
        "concepts/models/ashpb.html#the-solar-preheat-circuit",
        "concepts/shared/subsystems.html#the-solar-preheat-circuit",
    ),
    ("concepts/models/ashpb.html#stc-tank-loop", "concepts/shared/subsystems.html#stc-tank-loop"),
    ("concepts/models/ashpb.html#the-solar-tank-loop", "concepts/shared/subsystems.html#the-solar-tank-loop"),
    ("concepts/models/ashpb.html#uv-lamp", "concepts/shared/subsystems.html#uv-lamp"),
    ("concepts/models/ashpb.html#pv-ess", "concepts/shared/subsystems.html#pv-ess"),
    (
        "concepts/models/ashpb.html#solar-power-and-a-battery",
        "concepts/shared/subsystems.html#solar-power-and-a-battery",
    ),
    ("concepts/models/ashpb.html#ashpb-pv-ess-balance", "concepts/shared/subsystems.html#ashpb-pv-ess-balance"),
    (
        "concepts/models/ashpb.html#ashpb-compressor-calibration",
        "tutorials/calibrate-compressor.html#ashpb-compressor-calibration",
    ),
    ("concepts/models/ashpb.html#calibrating-the-compressor-to-a-catalogue", "tutorials/calibrate-compressor.html"),
    (
        "integrations/energyplus-python.html#what-energyplus-python-plugins-are",
        "integrations/index.html#integration-vocabulary",
    ),
    ("integrations/energyplus-python.html#api-reference", "api/support/integrations.html"),
    ("integrations/fmu.html#fmi-and-fmu-in-one-minute", "integrations/index.html#integration-vocabulary"),
    ("integrations/fmu.html#compatible-host-examples", "integrations/index.html#fmu-hosts"),
    ("integrations/fmu.html#api-reference", "api/support/integrations.html"),
    ("integrations/compatibility.html#scenarios", "contributing/host-protocol.html#scenarios"),
    ("integrations/compatibility.html#oracle-and-tolerances", "contributing/host-protocol.html#oracle-and-tolerances"),
    ("integrations/compatibility.html#receipts", "contributing/host-protocol.html#receipts"),
    ("integrations/compatibility.html#references", "contributing/host-protocol.html#references"),
    ("integrations/compatibility.html#running-the-tests", "contributing/host-tests.html#running-the-tests"),
    ("integrations/compatibility.html#running-fmusim", "contributing/host-tests.html#running-fmusim"),
    ("integrations/compatibility.html#compat-fmusim", "contributing/host-tests.html#compat-fmusim"),
    ("integrations/compatibility.html#running-fmpy", "contributing/host-tests.html#running-fmpy"),
    ("integrations/compatibility.html#running-omsimulator", "contributing/host-tests.html#running-omsimulator"),
    ("integrations/compatibility.html#compat-omsimulator", "contributing/host-tests.html#compat-omsimulator"),
    (
        "integrations/compatibility.html#coupling-with-modelica-buildings",
        "contributing/host-tests.html#coupling-with-modelica-buildings",
    ),
    ("integrations/compatibility.html#running-simulink", "contributing/host-tests.html#running-simulink"),
    ("integrations/compatibility.html#compat-simulink", "contributing/host-tests.html#compat-simulink"),
    ("integrations/compatibility.html#manual-hosts", "contributing/host-tests.html#manual-hosts"),
    (
        "getting-started/first-dynamic-simulation.html#adding-two-hot-water-draws",
        "tutorials/realistic-dynamic-simulation.html",
    ),
    (
        "getting-started/first-dynamic-simulation.html#time-step-and-the-thermostat",
        "concepts/shared/thermostat.html",
    ),
    (
        "getting-started/first-dynamic-simulation.html#time-step-and-thermostat",
        "concepts/shared/thermostat.html#time-step-and-thermostat",
    ),
    ("getting-started/installation.html#running-the-dev-checks", "contributing/dev-checks.html#lint-types-and-tests"),
    ("getting-started/installation.html#building-the-docs-locally", "contributing/dev-checks.html#build-the-docs"),
    ("validation/index.html#capacity", "validation/ashpb-parity.html#capacity"),
    ("validation/index.html#cooling-and-latent-load", "validation/indoor-coil.html#cooling-and-latent-load"),
    ("validation/index.html#indoor-coil-conductance", "validation/indoor-coil.html#indoor-coil-conductance"),
    ("validation/index.html#calibrated-parity", "validation/calibrated.html"),
    ("validation/index.html#validation-calibrated-parity", "validation/calibrated.html"),
    ("validation/index.html#id3", "validation/ashp-parity.html#validation-residual-figure"),
    ("validation/index.html#id4", "validation/indoor-coil.html#validation-daikin-wet-coil"),
    ("validation/index.html#id5", "validation/indoor-coil.html#validation-fujitsu-wet-coil"),
    ("validation/index.html#id6", "validation/indoor-coil.html#validation-implied-indoor-conductance"),
    ("validation/ashp-parity.html#cooling-and-latent-load", "validation/indoor-coil.html#cooling-and-latent-load"),
    ("validation/ashp-parity.html#indoor-coil-conductance", "validation/indoor-coil.html#indoor-coil-conductance"),
    (
        "validation/ashp-parity.html#validation-daikin-wet-coil",
        "validation/indoor-coil.html#validation-daikin-wet-coil",
    ),
    (
        "validation/ashp-parity.html#validation-fujitsu-wet-coil",
        "validation/indoor-coil.html#validation-fujitsu-wet-coil",
    ),
    (
        "validation/ashp-parity.html#validation-implied-indoor-conductance",
        "validation/indoor-coil.html#validation-implied-indoor-conductance",
    ),
    ("validation/index.html#id7", "validation/calibrated.html#validation-calibrated-cop"),
    ("concepts/shared/compressor.html#discharge-control", "concepts/shared/discharge-limit.html#discharge-control"),
    (
        "concepts/shared/compressor.html#discharge-temperature-control",
        "concepts/shared/discharge-limit.html#discharge-temperature-control",
    ),
    (
        "concepts/shared/compressor.html#discharge-control-against-catalogues",
        "concepts/shared/discharge-limit.html#discharge-control-against-catalogues",
    ),
    (
        "concepts/shared/compressor.html#the-control-against-the-catalogues",
        "concepts/shared/discharge-limit.html#the-control-against-the-catalogues",
    ),
    (
        "concepts/shared/compressor.html#operating-point-search",
        "concepts/shared/discharge-limit.html#operating-point-search",
    ),
    (
        "concepts/shared/compressor.html#answering-a-point-outside-the-envelope",
        "concepts/shared/discharge-limit.html#answering-a-point-outside-the-envelope",
    ),
    (
        "results/operating-limits.html#compressor-efficiency-baseline-and-speed",
        "concepts/shared/compressor.html#compressor-efficiency-baseline-and-speed",
    ),
    (
        "results/operating-limits.html#reduced-duty-charging",
        "concepts/shared/condensing-limit-charging.html#reduced-duty-charging",
    ),
    ("results/operating-limits.html#id1", "concepts/shared/condensing-limit-charging.html#charging-verdicts-ashpb"),
    (
        "results/operating-limits.html#id2",
        "concepts/shared/condensing-limit-charging.html#charging-verdicts-wshpb-gshpb",
    ),
    (
        "results/operating-limits.html#discharge-control-against-catalogues",
        "concepts/shared/discharge-limit.html#discharge-control-against-catalogues",
    ),
    (
        "results/operating-limits.html#ground-loop-api-and-migration",
        "concepts/shared/ground-flow.html#loop-flow-inputs",
    ),
    ("results/operating-limits.html#fan-api-and-migration", "concepts/shared/fans.html#fan-inputs"),
    ("results/operating-limits.html#constant-speed-fans", "concepts/shared/fans.html#constant-speed-fans"),
    # The operating-limits page's own old address: the redirect keeps the anchor, then the page sends it on.
    (
        "developer/reference-operating-limits.html#reduced-duty-charging",
        "concepts/shared/condensing-limit-charging.html#reduced-duty-charging",
    ),
    ("results/result-keys.html#checking-a-result-in-code", "results/failure-reasons.html#how-to-branch-on-it"),
    ("results/failure-reasons.html#operating-range", "tutorials/standard-conditions.html#operating-range"),
    (
        "results/failure-reasons.html#checking-the-standard-conditions-first-operating-range",
        "tutorials/standard-conditions.html",
    ),
    ("validation/defaults.html#compressor-efficiency", "validation/compressor-maps.html"),
    (
        "validation/defaults.html#what-is-modelled-and-where-each-loss-sits",
        "validation/compressor-maps.html#what-is-modelled-and-where-each-loss-sits",
    ),
    ("validation/defaults.html#the-maps", "validation/compressor-maps.html#the-maps"),
    ("validation/defaults.html#the-data", "validation/compressor-maps.html#the-data"),
    (
        "validation/defaults.html#why-the-evaporating-temperature",
        "validation/compressor-maps.html#why-the-evaporating-temperature",
    ),
    (
        "validation/defaults.html#the-comparison-that-chose-the-axes",
        "validation/compressor-maps.html#the-comparison-that-chose-the-axes",
    ),
    ("validation/defaults.html#limits", "validation/compressor-maps.html#limits"),
    (
        "validation/defaults.html#does-the-map-survive-both-tests",
        "validation/compressor-maps.html#does-the-map-survive-both-tests",
    ),
    ("validation/defaults.html#id8", "validation/compressor-maps.html#compressor-maps-fit"),
    ("validation/defaults.html#id9", "validation/compressor-maps.html#compressor-maps-axis-candidates"),
    ("validation/defaults.html#id10", "validation/compressor-maps.html#compressor-maps-en14825-verdict"),
    # A model guide's bookmark of a section that moved on from its theory page follows both moves.
    ("models/ashpb.html#solar-preheat-example", "tutorials/solar-preheat.html"),
    # The result-key search and the failure reason keep their selection in the query string.
    (
        "concepts/result-keys.html?key=cop_sys&model=ASHP#key-cop_sys",
        "results/result-keys.html?key=cop_sys&model=ASHP#key-cop_sys",
    ),
    (
        "concepts/failure-reason-semantics.html?reason=compressor_min_speed",
        "results/failure-reasons.html?reason=compressor_min_speed",
    ),
)


def moved_pages(page: Page) -> None:
    """A bookmark of a moved page lands on its new page, at the same section where the heading kept its text."""
    from playwright.sync_api import expect

    for old, new in MOVED_PAGES:
        page.goto(BASE + old)
        expect(page).to_have_url(BASE + new)
        if "#" in new:
            expect(page.locator(LANDED)).to_be_visible()
    expect(page.locator(".reason-lookup select")).to_have_value("compressor_min_speed")


def moved_pages_without_script(page: Page) -> None:
    """Without JavaScript an old address opens its new page at the top (no anchor, no map).

    The page that became three opens the How-to list, and the operating-limits page links the naming rules.
    """
    from playwright.sync_api import expect

    page.goto(BASE + "concepts/result-keys.html")
    expect(page).to_have_url(BASE + "results/result-keys.html")
    page.goto(BASE + "tutorials/source-workflows.html#annual-electricity")
    expect(page).to_have_url(BASE + "tutorials/index.html")
    for title in (
        "Heat and cool a room over a day",
        "Calculate annual electricity and COP",
        "Heat water from a ground or water loop",
    ):
        expect(page.locator(".next-steps").get_by_role("link", name=title)).to_be_visible()
    page.goto(BASE + "developer/reference-operating-limits.html#developer-reference-naming-rules")
    expect(page).to_have_url(BASE + "results/operating-limits.html")
    expect(page.locator("article").get_by_role("link", name="naming rules")).to_have_attribute(
        "href", "../contributing/naming.html"
    )


def model_tables(page: Page, mobile: bool) -> None:
    """Keep theory tables readable after moving them out of the model guides, the shared frost page's too, and
    the standard-conditions tables that left the failure reasons."""
    for doc in (
        "concepts/models/ashp",
        "concepts/models/ashpb",
        "concepts/models/gshp",
        "concepts/models/gshpb",
        "concepts/shared/frost",
        "tutorials/standard-conditions",
    ):
        page.goto(BASE + f"{doc}.html")
        page.evaluate("document.fonts.ready")
        # The numbers behind a chart are the chart's own table, with its own layout.
        tables = page.locator(".yue table:not(figure table)").evaluate_all(r"""tables => tables.map(table => {
            const box = table.closest(".table-wrapper");
            const headers = [...table.tHead.rows[0].cells].map(cell => cell.textContent.trim());
            // The name of a row heads it without a label, and so does the one value that explains it.
            const headed = (row, i) => table.classList.contains("stack-term") && (i === 0 || row.cells.length === 2);
            const labelled = [...table.tBodies[0].rows].every(row => [...row.cells].every((cell, i) =>
                cell.dataset.column === headers[i] && !headers[i].includes("\\(") &&
                (getComputedStyle(cell, "::before").content !== "none") !== headed(row, i)));
            return {display: getComputedStyle(table).display, labelled,
                    width: box.clientWidth, content: box.scrollWidth};
        })""")
        assert tables, doc
        for i, table in enumerate(tables, 1):
            if mobile:
                assert table["display"] == "block" and table["labelled"], (doc, i, table)
                assert table["content"] <= table["width"], (doc, i, table)
            else:
                assert table["display"] == "table", (doc, i, table)


def models(page: Page) -> None:
    """Selecting a source changes the example, and closing the enlarged figure restores focus."""
    from playwright.sync_api import expect

    page.goto(BASE + "models/")
    page.locator(".model-picker label").get_by_text("Ground", exact=True).click()
    expect(page.locator(".model-example:visible pre")).to_contain_text("GroundSourceHeatPumpBoiler")
    page.goto(BASE + "concepts/cycle-architecture.html")
    expand = page.get_by_role("button", name="Expand figure").first
    expand.press("Enter")
    dialog = page.get_by_role("dialog", name="Expanded figure")
    expect(dialog.get_by_role("button", name="Close")).to_be_focused()
    image = dialog.locator("img")
    initial = image.evaluate("img => img.clientWidth")
    dialog.get_by_role("button", name="Zoom in").click()
    assert image.evaluate("img => img.clientWidth") > initial
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(expand).to_be_focused()


def figure_zoom(page: Page) -> None:
    """Zoom relative to the fitted SVG on either limiting axis, then restore its position."""
    from playwright.sync_api import expect

    page.goto(BASE + "tutorials/swap-refrigerant.html#refrigerant-cycles")  # the address opens its fold
    figure = page.locator("figure#refrigerant-cycles")
    source = figure.locator("img").evaluate("img => img.src")
    figure.get_by_role("button", name="Expand figure").click()
    dialog = page.get_by_role("dialog", name="Expanded figure")
    image = dialog.locator("img")
    image.evaluate("img => img.decode()")
    viewport = dialog.get_by_role("region", name="Scrollable figure")
    bounds = viewport.bounding_box()
    assert bounds
    ratio = image.evaluate("img => img.naturalWidth / img.naturalHeight")
    fitted = min(bounds["width"], bounds["height"] * ratio)
    initial = image.bounding_box()
    assert initial and abs(initial["width"] - fitted) <= 1
    assert abs(initial["height"] - fitted / ratio) <= 1
    download = dialog.get_by_role("link", name="Download SVG")
    expect(download).to_have_js_property("href", source)
    assert download.get_attribute("download") is not None
    zoom_in = dialog.get_by_role("button", name="Zoom in")
    zoom_out = dialog.get_by_role("button", name="Zoom out")
    scale = dialog.locator("output.figure-scale")
    expect(zoom_out).to_be_disabled()
    for factor in (1.5, 2, 2.5, 3, 3.5, 4):
        zoom_in.click()
        box = image.bounding_box()
        assert box and abs(box["width"] - initial["width"] * factor) <= 1, (factor, initial, box)
        assert abs(box["height"] - initial["height"] * factor) <= 1, (factor, initial, box)
        expect(scale).to_have_text(f"{factor}×")
    expect(zoom_in).to_be_disabled()
    expect(zoom_out).to_be_enabled()
    size = page.viewport_size
    if size and size["width"] < size["height"]:
        # The browser can clamp scrollLeft before the resize handler sees the old position.
        viewport.evaluate("el => el.scrollLeft = el.scrollWidth")
        settle = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
        page.evaluate(settle)
        try:
            page.set_viewport_size({"width": size["height"], "height": size["width"]})
            page.evaluate(settle)
            remaining = viewport.evaluate("el => el.scrollWidth - el.clientWidth - el.scrollLeft")
            assert abs(remaining) <= 1, remaining
        finally:
            page.set_viewport_size(size)
            page.evaluate(settle)
    viewport.evaluate("el => el.scrollTo(100, 100)")
    dialog.get_by_role("button", name="Fit").click()
    expect(scale).to_have_text("1×")
    expect(zoom_out).to_be_disabled()
    expect(zoom_in).to_be_enabled()
    assert image.bounding_box() == initial


def integrations(page: Page) -> None:
    """Keyboard selection changes the return values while all three routes stay in place."""
    from playwright.sync_api import expect

    page.goto(BASE + "integrations/")
    diagram = page.locator('[data-diagram="hero"]')
    controls = diagram.locator(".tid-ctl button[data-lane]")
    routes = diagram.locator(".tid-lanes [data-lane]")
    active = diagram.locator(".tid-lanes .tid-active")
    outputs = diagram.locator(".tid-returns")
    expect(controls).to_have_count(4)
    expect(diagram.locator('.tid-ctl [data-lane="all"]')).to_have_attribute("aria-pressed", "true")
    expect(routes).to_have_count(3)
    expect(outputs).to_be_visible()
    page.evaluate("document.fonts.ready")
    expect(diagram.locator(".tid-wires .tid-branch")).to_have_count(3)
    expect(diagram.locator(".tid-wires .tid-entry")).to_have_count(1)
    overview = outputs.inner_text()
    assert overview.strip()

    def positions() -> list[list[float]]:
        """Use local coordinates because focusing a control may scroll the page."""
        coordinates: list[list[float]] = diagram.evaluate("""view => {
            const frame = view.getBoundingClientRect();
            return [...view.querySelectorAll('.tid-lanes [data-lane], .tid-core')].map(item => {
                const rect = item.getBoundingClientRect();
                return [rect.x - frame.x, rect.y - frame.y];
            });
        }""")
        return coordinates

    initial = positions()
    for lane, terms in (
        ("py", ("state points", "time series")),
        ("ep", ("outlet", "flow", "electricity")),
        ("fm", ("E_tot", "Q_ref_tank", "T_tank_w")),
        ("all", ()),
    ):
        button = diagram.locator(f'.tid-ctl button[data-lane="{lane}"]')
        button.press("Enter")
        expect(button).to_be_focused()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(diagram.locator('.tid-ctl [aria-pressed="false"]')).to_have_count(3)
        expect(diagram.locator(".tid-core")).to_be_visible()
        assert routes.evaluate_all("""rows => rows.length === 3 && rows.every(row =>
            ['.tid-host', '.tid-input', '.tid-api'].every(selector => {
                const label = row.querySelector(selector);
                return label?.checkVisibility({visibilityProperty: true, opacityProperty: true}) &&
                    label.innerText.trim() && parseFloat(getComputedStyle(label).fontSize) >= 13;
            })
        )"""), lane
        for before, after in zip(initial, positions(), strict=True):
            assert all(abs(a - b) <= 1 for a, b in zip(before, after, strict=True)), (lane, before, after)
        if lane == "all":
            expect(active).to_have_count(0)
            expect(outputs).to_have_text(overview, use_inner_text=True)
        else:
            expect(active).to_have_attribute("data-lane", lane)
            expect(outputs).not_to_have_text(overview, use_inner_text=True)
            for term in terms:
                expect(outputs).to_contain_text(term, ignore_case=True, use_inner_text=True)
        if lane == "ep":
            viewport = page.viewport_size
            assert viewport
            branch = diagram.locator('.tid-wires [data-route="ep"] .tid-branch')
            wire = diagram.locator(".tid-wires [data-route].tid-active")
            expect(wire).to_have_attribute("data-route", lane)
            for width in (390 if viewport["width"] >= 600 else 1440, viewport["width"]):
                previous = branch.get_attribute("d")
                assert previous
                page.set_viewport_size({"width": width, "height": viewport["height"]})
                # ResizeObserver rebuilds the SVG asynchronously when the flow changes direction.
                expect(branch).not_to_have_attribute("d", previous)
                expect(button).to_have_attribute("aria-pressed", "true")
                expect(wire).to_have_attribute("data-route", lane)
                assert branch.evaluate("""path => {
                    const end = path.getPointAtLength(path.getTotalLength());
                    const entry = path.ownerSVGElement.querySelector('.tid-entry').getPointAtLength(0);
                    return Math.hypot(end.x - entry.x, end.y - entry.y) <= 1;
                }"""), width


def activate(button: Locator, mobile: bool) -> None:
    """Exercise touch on the narrow viewport and keyboard activation on desktop."""
    if mobile:
        button.tap()
    else:
        button.press("Enter")


def energyplus(page: Page, mobile: bool) -> None:
    """Plant controls expose the same COPs as the fallback table, with no jumps between calls."""
    from playwright.sync_api import expect

    page.goto(BASE + "integrations/energyplus-python.html")
    plant = page.locator('[data-diagram="ep-example"]')
    note = plant.locator('.tid-detail [aria-hidden="false"]')
    for topic in ("building", "loop", "plugin"):
        stage = plant.locator(f'.tid-stage[data-topic="{topic}"]')
        previous = note.inner_text()
        activate(stage, mobile)
        expect(stage).to_have_attribute("aria-pressed", "true")
        expect(note).not_to_have_text(previous, use_inner_text=True)

    rows = page.locator("table.ep-point-data tbody tr")
    expect(rows).to_have_count(4)
    for row in rows.all():
        ref, *_, cop = (cell.strip() for cell in row.locator("td").all_text_contents())
        bar = plant.get_by_role("button", name=re.compile(rf"{ref}.*COP {re.escape(cop)}"))
        activate(bar, mobile)
        expect(bar).to_have_attribute("aria-pressed", "true")
        expect(note).to_contain_text(ref)
        expect(note).to_contain_text(cop)

    communication_steps(page, page.locator('[data-diagram="ep-seq"]'), mobile, direct=False)


def fmu(page: Page, mobile: bool) -> None:
    """Both adapters share a kernel, with state retained before returning outputs to the master."""
    from playwright.sync_api import expect

    page.goto(BASE + "integrations/fmu.html")
    comparison = page.locator('[data-diagram="fmi-compare"]')
    for version, tool, scalar, result in (
        ("FMI 2.0", "pythonfmu", "Real", "bool"),
        ("FMI 3.0", "pythonfmu3", "Float64", "Fmi3StepResult"),
    ):
        adapter = comparison.locator(".tid-versions .tid-stage").filter(has_text=version)
        expect(adapter).to_be_visible()
        for value in (tool, scalar, result):
            expect(adapter.get_by_text(value, exact=True)).to_be_visible()
    expect(comparison.locator(".tid-core")).to_contain_text("AirSourceHeatPumpBoiler.step()")

    interval = page.locator('[data-diagram="fmu-example"]')
    note = interval.locator('.tid-detail [aria-hidden="false"]')
    for topic, keyword in (("inputs", "draw"), ("boiler", "tank"), ("outputs", "power")):
        stage = interval.locator(f'button[data-topic="{topic}"]')
        previous = note.inner_text()
        activate(stage, mobile)
        expect(stage).to_have_attribute("aria-pressed", "true")
        expect(note).not_to_have_text(previous, use_inner_text=True)
        expect(note).to_contain_text(keyword, ignore_case=True)
        if topic == "inputs":
            for name in ("T0", "RH_out", "dhw_draw", "T_sup_w"):
                expect(stage).to_contain_text(name)

    sequence = page.locator('[data-diagram="fmu-seq"]')
    messages = sequence.locator(".tid-msg")
    exchanges = (
        ("right", "FMI master to FMU adapter"),
        ("right", "FMI master to FMU adapter"),
        ("right", "FMU adapter to TMHP"),
        ("left", "TMHP to FMU adapter"),
        ("self", "FMU adapter"),
        ("left", "FMU adapter to FMI master"),
    )
    for i, (direction, exchange) in enumerate(exchanges):
        message = messages.nth(i)
        expect(message).to_have_attribute("data-direction", direction)
        expect(message).to_have_accessible_name(re.compile(rf"^{i + 1}\. {re.escape(exchange)}\."))
    communication_steps(page, sequence, mobile, direct=True)


def communication_steps(page: Page, sequence: Locator, mobile: bool, *, direct: bool) -> None:
    """Selecting each call directly or via Step must leave every message in place."""
    from playwright.sync_api import expect

    messages = sequence.locator(".tid-msg")
    expect(messages).to_have_count(6)
    page.evaluate("document.fonts.ready")

    def positions() -> list[float]:
        """Measure each step relative to its diagram, ignoring page scrolling."""
        coordinates: list[float] = sequence.evaluate("""view => {
            const frame = view.getBoundingClientRect();
            return [...view.querySelectorAll('.tid-msg')].flatMap(item => {
                const rect = item.getBoundingClientRect();
                return [rect.x - frame.x, rect.y - frame.y];
            });
        }""")
        return coordinates

    initial = positions()
    advance = sequence.locator('[data-act="step"]')
    for step in range(1, 7):
        activate(messages.nth(step - 1) if direct else advance, mobile)
        expect(sequence.locator('.tid-msg[aria-current="step"] .tid-no')).to_have_text(str(step))
        expect(sequence.locator('.tid-detail [aria-hidden="false"]')).to_contain_text(f"Step {step}")
        expect(sequence.locator(".tid-hint")).to_have_text(f"Step {step} of 6")
        current = positions()
        assert all(abs(a - b) <= 1 for a, b in zip(initial, current, strict=True)), (step, initial, current)
    expect(advance).to_be_disabled()
    activate(sequence.locator('[data-act="reset"]'), mobile)
    expect(sequence.locator('[aria-current="step"]')).to_have_count(0)


def architecture(page: Page, root: Path) -> None:
    """The cycle stays aligned during selection, opens matching references and pans when zoomed."""
    from playwright.sync_api import expect

    page.goto(BASE + "concepts/cycle-architecture.html")
    diagram = page.locator("#cy-arch")
    viewport = diagram.locator("#cy-arch-viewport")
    expect(viewport).to_be_visible()
    components = ("compressor", "condenser", "valve", "evaporator", "source", "sink", "solver")
    buttons = viewport.locator("button[data-component]")
    expect(buttons).to_have_count(len(components))
    paths = viewport.locator("[data-from][data-to] path")
    expect(paths).to_have_count(8)
    # Axis-aligned SVG paths can have zero bounding width or height.
    assert paths.evaluate_all("""paths => paths.every(path =>
        path.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && path.getTotalLength() > 0)
    """)
    expect(viewport.locator(".cy-phase:visible")).to_have_count(4)
    expect(viewport.locator(".cy-state circle:visible")).to_have_count(4)
    for start, end in (("source", "evaporator"), ("condenser", "sink")):
        expect(viewport.locator(f'[data-from="{start}"][data-to="{end}"]')).to_be_visible()
    page.evaluate("document.fonts.ready")
    clipped = viewport.evaluate("""view => {
        const frame = view.getBoundingClientRect();
        return [...view.querySelectorAll('button[data-component], [data-from][data-to]')].filter(item => {
            const rect = item.getBoundingClientRect();
            return rect.left < frame.left - 1 || rect.right > frame.right + 1 ||
                   rect.top < frame.top - 1 || rect.bottom > frame.bottom + 1;
        }).map(item => item.dataset.component || item.dataset.from + '-' + item.dataset.to);
    }""")
    assert not clipped, clipped

    def centers() -> dict[str, list[float]]:
        """Measure within the diagram so scrolling to a focused button cannot look like a layout shift."""
        coordinates: dict[str, list[float]] = viewport.evaluate("""view => {
            const frame = view.getBoundingClientRect();
            return Object.fromEntries([...view.querySelectorAll('button[data-component], .cy-state circle')].map(el => {
                const key = el.dataset.component ||
                    el.closest('.cy-state').querySelector('text:not(.cy-phase)').textContent.trim();
                const rect = el.getBoundingClientRect();
                return [key, [rect.x + rect.width / 2 - frame.x, rect.y + rect.height / 2 - frame.y]];
            }));
        }""")
        return coordinates

    nodes = centers()
    top, bottom = nodes["compressor"], nodes["valve"]
    left, right = nodes["evaporator"], nodes["condenser"]
    assert abs(top[0] - bottom[0]) <= 1 and abs(left[1] - right[1]) <= 1, nodes
    assert abs((left[0] + right[0]) / 2 - top[0]) <= 1, nodes
    assert abs((top[1] + bottom[1]) / 2 - left[1]) <= 1, nodes
    for a, b in (("1", "2"), ("4", "3")):
        assert abs(nodes[a][1] - nodes[b][1]) <= 1, nodes
    # Both heat links run horizontally or both run vertically, depending on the space left by the sidebar.
    links = ((nodes["source"], left), (nodes["sink"], right))
    assert any(all(abs(port[i] - exchanger[i]) <= 1 for port, exchanger in links) for i in (0, 1)), nodes

    def assert_stable(action: str) -> None:
        """Allow one CSS pixel of rounding after focus scrolls or the zoom resets."""
        current = centers()
        assert current.keys() == nodes.keys(), action
        for key, initial_center in nodes.items():
            assert all(abs(current[key][i] - initial_center[i]) <= 1 for i in (0, 1)), (action, key, current[key])

    panels = diagram.locator("#cy-arch-info [data-panel]:visible")
    for component in components:
        button = viewport.locator(f'button[data-component="{component}"]')
        expect(button).to_be_visible()
        if component != "compressor":  # Check the initial selection before any input.
            button.press("Enter")
        expect(viewport.locator('button[data-component][aria-pressed="true"]')).to_have_count(1)
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(panels).to_have_count(1)
        expect(panels).to_have_attribute("data-panel", component)
        assert_stable(component)
        source = panels.locator("a.cy-source").first
        expect(source).to_be_visible()
        expect(panels.locator("a.cy-api").first).to_be_visible()
        source_url = source.evaluate("link => link.href")
        github = "https://github.com/bet-lab/TMHP/blob/"
        assert source_url.startswith((BASE + "_modules/tmhp/", github)) and urlsplit(source_url).fragment, source_url
        for href in panels.locator("a").evaluate_all("links => links.map(link => link.href)"):
            if href.startswith(github):
                continue
            assert href.startswith(BASE), (component, href)
            url = urlsplit(href.removeprefix(BASE))
            target = root / unquote(url.path)
            if target.is_dir():
                target /= "index.html"
            assert target.is_file(), (component, href)
            if url.fragment:
                assert f'id="{unquote(url.fragment)}"' in target.read_text(encoding="utf-8"), (component, href)

    compressor = viewport.locator('button[data-component="compressor"]')
    width = "button => button.getBoundingClientRect().width"
    initial = compressor.evaluate(width)
    diagram.locator("#cy-arch-zoom-in").click()
    enlarged = compressor.evaluate(width)
    assert enlarged > initial
    diagram.locator("#cy-arch-zoom-out").click()
    assert compressor.evaluate(width) < enlarged
    diagram.locator("#cy-arch-zoom-in").click()
    before = centers()["compressor"]
    box = viewport.bounding_box()
    assert box is not None
    viewport.drag_to(viewport, target_position={"x": box["width"] / 2 + 20, "y": box["height"] / 2})
    assert abs(centers()["compressor"][0] - before[0] - 20) <= 1
    diagram.locator("#cy-arch-fit").click()
    assert abs(compressor.evaluate(width) - initial) < 1
    assert_stable("fit")


def cycle(page: Page, root: Path, mobile: bool) -> None:
    """Compare aligned plots and recover from stale data and unavailable R410A settings."""
    from playwright.sync_api import expect

    grid = json.loads((root / "_static/widgets/cycle/index.json").read_text(encoding="utf-8"))
    # A stale index may be served while a new version of the fluid files goes live.
    page.route(
        "**/widgets/cycle/index.json",
        lambda route: route.fulfill(json={**grid, "grid": "previous"}),
        times=1,
    )
    page.goto(BASE + "tutorials/visualize-the-cycle.html")
    charts = page.locator("#cwStage svg")
    page.locator("#cwRetry").click()
    expect(charts).to_have_count(1)
    # ResizeObserver may redraw the SVG while the surrounding stage scrolls into view.
    page.locator("#cwStage").scroll_into_view_if_needed()
    for state in ("1s", "3s"):
        marker = charts.locator(f'[data-point="{state}"] .cw-marker')
        box = marker.bounding_box()
        assert box is not None
        # Click through overlapping touch targets, as a pointer on the plot does.
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        expect(page.locator("#cwPoint")).to_have_value(state)
    page.locator("#cwCompare").select_option("R290")
    expect(charts).to_have_count(2)
    if not mobile:
        # Force only R290's metrics to wrap, independent of the installed fonts.
        wrap = page.add_style_tag(content="#cwStage .cw-plot:last-child .cw-metrics > * { flex-basis: 100% }")
        try:
            # Query and measure in one frame so a redraw cannot detach the two grid rectangles.
            boxes = page.locator("#cwStage").evaluate(
                """stage => Array.from(stage.querySelectorAll("svg rect.cw-grid"),
                    node => node.getBoundingClientRect().toJSON())"""
            )
            left, right = boxes
            assert left["right"] < right["left"], boxes
            for key in ("top", "width", "height"):
                assert abs(left[key] - right[key]) <= 1, boxes
            ticks = [chart.locator(":scope > text:not(.cw-axis)").all_text_contents() for chart in charts.all()]
            assert ticks[0] == ticks[1] and len(ticks[0]) >= 2, ticks
        finally:
            wrap.evaluate("node => node.remove()")
    page.locator('#cwDiagram [data-type="ts"]').click()
    page.locator('#cwRoot button[data-component="valve"]').click()
    expect(charts.first).to_have_accessible_name(re.compile("Entropy.*Expansion valve"))
    expect(page.locator("#cwPoint")).to_have_value("4")
    expect(charts.locator('[data-point="4"] .cw-halo')).to_have_count(2)
    expect(page.locator("#cwReadout")).to_contain_text("R290")
    page.locator("#cwReset").click()
    page.locator("#cwRef").select_option("R410A")
    sink = page.locator("#cw-T_sink")
    sink.press("End")
    expect(page.locator("#cwStatus")).to_contain_text("unavailable")
    expect(charts).to_have_count(0)
    sink.press("ArrowLeft")
    expect(sink).to_have_attribute("aria-valuetext", f"{grid['params']['T_sink'][-2]:g} °C")
    expect(charts).to_have_count(1)
    expect(page.locator("#cwStatus")).to_be_empty()


def result_keys(page: Page) -> None:
    """The lookup narrows the tables in place, keeps its filters in the address and yields to a link into the page."""
    from playwright.sync_api import expect

    url = BASE + "results/result-keys.html?via=docs"
    count = page.locator(".key-lookup output")
    keys = page.locator("#result-keys tr:visible code[id]")
    page.goto(url + "&key=cop_sys&model=ASHP")
    expect(keys).to_have_text("cop_sys [-]")
    expect(count).to_have_text(re.compile(r"^1 of 2\d\d keys$"))
    expect(page.locator("#result-keys h2:visible")).to_contain_text("Electrical power and COP")
    page.locator('.key-lookup button[type="reset"]').press("Enter")
    expect(page).to_have_url(url)
    expect(count).to_have_text(re.compile(r"^2\d\d keys$"))
    expect(page.locator("#how-to-read-a-result")).to_be_visible()

    # What is looked for is marked, also in a name that may break at the end of a line.
    query = page.locator("#key-name")
    marked = "[...CSS.highlights.get('key-lookup')].map(String)"
    query.fill("ou_fan_flow_min_limit")
    assert "ou_fan_flow_min_limit" in page.evaluate(marked)

    # A plain word is looked for in the meanings and in their folds, which open for it and close again.
    query.fill("triple point")
    fold = page.locator("tr:visible details")
    expect(keys).to_have_text("Q_ou_latent [W]")
    expect(fold).to_have_attribute("open", "")
    query.fill("Q_ou_latent")
    expect(fold).not_to_have_attribute("open", "")
    assert "Q_ou_latent" in page.evaluate(marked)

    # A link to a hidden key shows the whole page again. The history keeps what was looked for.
    page.evaluate("location.hash = 'key-E_cmp-W'")
    expect(page.locator("tr:has(:target) code[id]")).to_have_text("E_cmp [W]")
    expect(page).to_have_url(url + "#key-E_cmp-W")
    page.go_back()
    expect(page).to_have_url(url + "&key=Q_ou_latent")
    expect(query).to_have_value("Q_ou_latent")
    expect(keys).to_have_text("Q_ou_latent [W]")

    # A name of an earlier release, and a key that only a solar or battery variant has.
    query.fill("err_Q_evap")
    expect(count).to_have_text(re.compile(r"^0 of 2\d\d keys and 1 former name$"))
    expect(page.locator(".former-index tr:visible td").nth(1)).to_have_text("source_hx_residual [W]")
    query.fill("E_pv_out")
    expect(keys).to_have_count(0)
    count.get_by_role("link", name="E_pv_out [W]").click()
    expect(page.locator("tr:has(:target) code[id]")).to_have_text("E_pv_out [W]")

    # The panel of a part links to its keys. The lists offer only what the model has.
    page.goto(url + "&model=GSHP&part=boreholes&method=steady")
    expect(count).to_have_text(re.compile(r"^\d+ of 2\d\d keys$"))
    shown = keys.all_text_contents()
    assert {"T_bhe_wall [°C]", "Q_bhe [W]", "R_b_eff [mK/W]"} <= set(shown), shown
    assert not {"E_cmp [W]", "T_tank_w [°C]"} & set(shown), shown
    expect(page.locator('#key-part option[value="tank"]')).to_be_disabled()
    page.locator("#key-model").select_option("WSHPB")
    expect(page.locator("#key-part")).to_have_value("")
    page.locator("#key-part").select_option("compressor")
    dimmed = page.locator(".exergy-index tr:visible code.is-other")
    expect(dimmed).to_have_count(0)
    page.locator("#key-method").select_option("dynamic")
    expect(page.locator(".exergy-index tr:visible code:not(.is-other)")).to_have_text(["X_cmp [W]", "Xc_cmp [W]"])
    expect(dimmed).to_have_text(["X_eff_cmp [-]", "X_in_cmp [W]", "X_out_cmp [W]"])


def explore(page: Page) -> None:
    """A change of the draw profile keeps the time of the day explorer."""
    from playwright.sync_api import expect

    page.goto(BASE + "tutorials/realistic-dynamic-simulation.html")
    page.locator("#day-minute").press("Home")
    expect(page.locator("#day-time")).to_have_text("00:00")
    energy = page.locator("#day-energy")
    before = energy.inner_text()
    page.locator("#day-profile").select_option("heavy")
    expect(energy).not_to_have_text(before)
    expect(page.locator("#day-time")).to_have_text("00:00")


#: The words of a chart or a line drawing that leave it or lie on each other, for every option of a chart's switches. A
#: switch draws at once.
ILLEGIBLE = """figures => figures.flatMap(figure => {
    const found = () => [...figure.querySelectorAll(".tc-view svg, .dw-drawing")].flatMap(svg => {
        const edge = svg.getBoundingClientRect();
        const words = [...svg.querySelectorAll("text")].map(text => ({ text: text.textContent, box: text.getBoundingClientRect() }))
            .filter(word => word.box.width);
        const cut = words.filter(({ box }) => box.left < edge.left - 1 || box.right > edge.right + 1).map(word => word.text);
        const on = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 3;
        const pairs = words.flatMap((word, i) => words.slice(i + 1).filter(other => on(word.box, other.box)).map(other => word.text + " | " + other.text));
        // A bold line or a point of a map, or any line of a drawing, under a word: its middle, along its length.
        const marks = [...svg.querySelectorAll(".om-edge, .om-point, .dw-line, .dw-flow, .dw-box")].flatMap(mark => {
            const [length, matrix] = [mark.getTotalLength(), mark.getScreenCTM()];
            return Array.from({ length: Math.ceil(length / 2) + 1 }, (_, i) => mark.getPointAtLength(Math.min(length, 2 * i)).matrixTransform(matrix));
        });
        const struck = words.filter(({ box }) => marks.some(({ x, y }) => x > box.left + 1 && x < box.right - 1 && y > box.top + 3 && y < box.bottom - 3)).map(word => word.text + " | a line");
        return [...cut, ...pairs, ...struck].map(text => figure.id + ": " + text);
    });
    // Under every setting of the switches. Setting one can draw the others anew.
    const switches = () => [...figure.querySelectorAll(".tc-choice")].map(group => [...group.querySelectorAll("input")]);
    const each = i => i < switches().length ? switches()[i].flatMap((_, option) => { switches()[i][option].click(); return each(i + 1); }) : found();
    return each(0);
})"""


#: Where the thumb of a chart's slider stands for a value, from the slider's left, and how far that is from the cursor.
#: A browser draws the thumb 16 px wide. Plots side by side share one slider, which runs under them all.
THUMB = """(input, value) => {
    const chart = input.closest(".tmhp-chart");
    const track = input.getBoundingClientRect();
    const thumb = 8 + (value - input.min) / (input.max - input.min) * (track.width - 16);
    const cursor = chart.querySelector(".tc-cursor:not([visibility=hidden]), .tc-cursor-step, .tc-ring:not([visibility=hidden])").getBoundingClientRect();
    const beside = new Set([...chart.querySelectorAll(".tc-plot")].map(plot => plot.getBoundingClientRect().left)).size > 1;
    return [thumb, beside ? 0 : Math.abs(track.left + thumb - cursor.left - cursor.width / 2)];
}"""

#: The heights a chart has while its cursor goes from one end to the other.
HEIGHTS = """input => [...new Set(Array.from({ length: 41 }, (_, i) => {
    input.value = Number(input.min) + (input.max - input.min) * i / 40;
    input.dispatchEvent(new Event("input"));
    return input.closest(".tc-view").offsetHeight;
}))]"""

#: What a chart with points beside its curves says of a point under the pointer, and how many points it rings: for a point
#: of its first and of its last plot, after the slider has moved the cursor on, and after a switch has changed the curves.
PICKED = """figures => figures.filter(figure => figure.querySelector(".tc-point") && figure.querySelector(".tc-cursor:not([visibility=hidden])")).map(figure => {
    const says = () => [figure.querySelector(".tc-picked").textContent, figure.querySelectorAll(".tc-ring:not([visibility=hidden])").length];
    const pick = place => {
        const point = [...figure.querySelectorAll(".tc-point")].at(place);
        const box = point.getBoundingClientRect();
        point.ownerSVGElement.dispatchEvent(new PointerEvent("pointermove", {
            pointerType: "mouse", clientX: box.x + box.width / 2, clientY: box.y + box.height / 2,
        }));
        return says();
    };
    const input = figure.querySelector(".tc-slider input");
    const first = pick(0);
    const last = pick(-1);
    input.value = input.valueAsNumber > (Number(input.min) + Number(input.max)) / 2 ? input.min : input.max;
    input.dispatchEvent(new Event("input"));
    const moved = says();
    pick(0);
    figure.querySelector(".tc-choice input:not(:checked)")?.click();
    return { chart: figure.id, picked: [first, last], left: figure.querySelector(".tc-choice") ? [moved, says()] : [moved] };
})"""


def charts(page: Page, root: Path, mobile: bool) -> None:
    """Every chart draws inside the page's width, all its words can be read, and its slider moves the cursor over it.

    A point beside a curve is read while the pointer is on it, and never under other curves or another place of the cursor.
    """
    from playwright.sync_api import expect

    usual = page.viewport_size
    assert usual is not None
    if mobile:
        page.set_viewport_size({"width": 360, "height": usual["height"]})  # the narrowest phone has the least room
    drawn = 0
    pointed = 0
    for file in sorted(root.rglob("*.html")):
        if 'class="tmhp-chart' not in file.read_text(encoding="utf-8"):
            continue
        path = file.relative_to(root).as_posix()
        page.goto(BASE + path)
        # A chart in a fold draws when the fold opens.
        page.evaluate("document.querySelectorAll('details:has(.tmhp-chart)').forEach(fold => { fold.open = true; })")
        figures = page.locator(".tmhp-chart")
        expect(page.locator(".tmhp-chart.is-ready:has(.tc-view svg)")).to_have_count(figures.count())
        drawn += figures.count()
        wide = figures.evaluate_all(
            """figures => figures.flatMap(figure => [...figure.querySelectorAll(".tc-view svg")].filter(svg =>
                svg.getBoundingClientRect().right > figure.getBoundingClientRect().right + 1).map(() => figure.id))"""
        )
        assert not wide, (path, wide)
        illegible = figures.evaluate_all(ILLEGIBLE)
        assert not illegible, (path, sorted(set(illegible)))
        for found in figures.evaluate_all(PICKED):
            pointed += 1
            assert all(text and rings == 1 for text, rings in found["picked"]), (path, found)
            assert all(state == ["", 0] for state in found["left"]), (path, found)
        for slider in page.locator(".tmhp-chart .tc-slider input").all():
            stops = []
            for key in ("Home", "ArrowRight", "ArrowRight", "End"):
                slider.press(key)
                stops.append((slider.input_value(), slider.get_attribute("aria-valuetext")))
                assert slider.evaluate(THUMB, stops[-1][0])[1] < 1.5, (path, stops[-1])
            assert len(set(stops)) == 4, (path, stops)
            # A press on the track takes the cursor to the stop there, and a key pressed at once goes on from it.
            slider.hover(position={"x": slider.evaluate(THUMB, stops[2][0])[0], "y": 20})
            page.mouse.down()
            page.mouse.up()
            slider.press("ArrowLeft")
            assert slider.input_value() == stops[1][0], (path, stops)
            # A drag that ends nearer to its stop than to the next leaves the cursor there.
            if float(stops[2][0]) - float(stops[1][0]) > 6:
                for thumb, act in ((0, page.mouse.down), (2, page.mouse.up)):
                    slider.hover(position={"x": slider.evaluate(THUMB, stops[1][0])[0] + thumb, "y": 20})
                    act()
                assert slider.input_value() == stops[1][0], (path, stops)
            assert len(slider.evaluate(HEIGHTS)) == 1, (path, stops)
    assert drawn >= 40 and pointed >= 10, (drawn, pointed)
    page.set_viewport_size(usual)


def drawings(page: Page, root: Path) -> None:
    """The words of every line drawing stand inside it, clear of each other and of its lines."""
    seen = 0
    for file in sorted(root.rglob("*.html")):
        if 'class="tmhp-drawing' not in file.read_text(encoding="utf-8"):
            continue
        path = file.relative_to(root).as_posix()
        page.goto(BASE + path)
        page.evaluate("document.querySelectorAll('details:has(.tmhp-drawing)').forEach(fold => { fold.open = true; })")
        figures = page.locator(".tmhp-drawing")
        seen += figures.count()
        illegible = figures.evaluate_all(ILLEGIBLE)
        assert not illegible, (path, illegible)
    assert seen >= 10, seen


#: Where a line ends inside a word of a name in code font. The next line may start with a capital: ``AirSource|Heat``.
CUT = """() => {
    for (const fold of document.querySelectorAll("article details")) fold.open = true;
    const cut = [], letter = document.createRange();
    for (const name of document.querySelectorAll("article :is(code, .sig-name)")) {
        if (name.closest("pre") || name.closest("thead")?.offsetWidth < 5) continue;  // the head of a stacked table
        let line = "", bottom = 0;
        for (const texts = document.createTreeWalker(name, NodeFilter.SHOW_TEXT); texts.nextNode();) {
            for (let at = 0; at < texts.currentNode.length; at++) {
                letter.setStart(texts.currentNode, at);
                letter.setEnd(texts.currentNode, at + 1);
                const box = [...letter.getClientRects()].pop();
                if (/\\s/.test(letter)) line = "";
                if (!box?.width) continue;
                const pair = line.slice(-1) + letter;
                if (box.top > bottom - 2 && /[a-z0-9]{2}/i.test(pair) && !/[a-z0-9][A-Z]/.test(pair)) cut.push(`${line}|${letter}`);
                line = box.top > bottom - 2 ? `${letter}` : line + letter;
                bottom = box.bottom;
            }
        }
    }
    return cut;
}"""


#: The units that the next check looks for behind a number.
UNIT = r"(?:°C|K|k?Wh?|L/min|kg/s|rev/s|mm?|h|min|s|%)(?![\w-])"
#: Where a line of a built page could end between a number and its unit or inside one of them: at a plain space, or after
#: a dash or a slash that no word joiner follows. In a table a range and the number of a standard may break. Code,
#: formulas and raw HTML stand as written.
LOOSE = r"""([html, unit]) => {
    const article = new DOMParser().parseFromString(html, "text/html").querySelector("article");
    const quantity = new RegExp(String.raw`(?<![\w.,-])\d[\d.,]*(?:e-\u2060?\d+)?[ \n]${unit}|\de-\d`, "g");
    const slash = /(?<!\w)(?:L|kg|rev|W|k?J)\/[a-z(]/gi;
    const other = /\d–\d[\d.]*(?!\w)|(?<![\w.,–-])(?:(?:Eq\.|EN|ISO|Python)[ \n]\d|(?:EN|ISO)\s\d+-\d)/g;
    const written = "pre, code, .sig, .math, svg, script, style, .tmhp-chart, .tmhp-day, .power-comparison", loose = [];
    for (const texts = document.createTreeWalker(article, NodeFilter.SHOW_TEXT); texts.nextNode();) {
        const text = texts.currentNode, around = text.parentElement;
        if (around.closest(written)) continue;
        const patterns = around.closest("td, th") ? [quantity, slash] : [quantity, slash, other];
        loose.push(...patterns.flatMap(pattern => text.data.match(pattern) ?? []));
    }
    return loose;
}"""


def line_breaks(page: Page, root: Path) -> None:
    """No line ends inside a word of a name in code font, between a number and its unit or inside one of them."""
    seen = 0
    for file in sorted(root.rglob("*.html")):
        html, path = file.read_text(encoding="utf-8"), file.relative_to(root).as_posix()
        assert not re.search(rf"\d</span></code>[ \n]{UNIT}", html), path
        if '<code class="docutils literal' not in html:
            continue
        page.goto(BASE + path)
        page.evaluate("document.fonts.ready")
        cut, loose = page.evaluate(CUT), page.evaluate(LOOSE, [html, UNIT])
        assert not cut and not loose, (path, cut, loose)
        seen += 1
    assert seen >= 60, seen


#: A drag of the scroll bar: it moves the page frame by frame, and no other event tells of it.
DRAG = "async () => { for (let i = 0; i < 4; i++) { scrollBy(0, -100); await new Promise(requestAnimationFrame); } }"
#: The page hears of a new address a frame late: it has taken the new place, then moved by `away` and grown.
LATE_HASHCHANGE = """addEventListener("hashchange", event => {
    if (!event.isTrusted) return;
    event.stopImmediatePropagation();
    requestAnimationFrame(() => setTimeout(() => {
        scrollBy(0, window.away);
        document.querySelector("article").prepend(document.createElement("hr"));
        dispatchEvent(new HashChangeEvent("hashchange", event));
    }));
})"""


def late_charts(page: Page) -> None:
    """The place an address points to stays in view while the charts above it draw, until the reader moves."""
    from playwright.sync_api import expect

    figures = "**/_static/data/figures/*.json*"
    waiting: list[Route] = []
    holds = True

    def hold(route: Route) -> None:
        if holds:
            waiting.append(route)
        else:
            route.fallback()

    def visit(
        page: Page, address: str, reader: str, finish: Callable[[], None] | None = None, link: bool = False
    ) -> float:
        """Where the section stands once the charts have drawn, if the reader has done this before.

        With `finish`, which lets the page finish loading, the reader has done it before that too. With `link` a link
        within the page has brought the reader to the section.
        """
        nonlocal holds
        holds = True
        path, section = address.split("#")
        page.goto("about:blank")
        page.goto(BASE + (path if link else address), wait_until="domcontentloaded" if finish else "load")
        if link:
            page.evaluate("section => { location.hash = section; }", section)
        page.wait_for_function("scrollY > 0")
        page.wait_for_timeout(100)  # the page has taken its place
        before = page.evaluate("scrollY")
        if reader == "turns the wheel":
            page.mouse.wheel(0, -400)
        elif reader == "drags the scroll bar":
            page.evaluate(DRAG)
        if reader != "stays":
            page.wait_for_function("before => scrollY < before", arg=before)
            page.wait_for_timeout(100)
        if finish:
            assert page.evaluate("document.readyState") == "interactive"
            finish()
        holds = False  # a map asks for the files of its machines when it has its own
        while waiting:
            waiting.pop().fallback()
        expect(page.locator(".tmhp-chart .tc-view:empty")).to_have_count(0)
        page.wait_for_timeout(200)
        return page.locator(":target").evaluate("section => section.getBoundingClientRect().top")

    page.route(figures, hold)
    readers = ("stays", "turns the wheel", "drags the scroll bar")
    for address in (
        "validation/part-load.html#what-is-not-modelled",
        "concepts/models/ashp.html#fans-and-air",
        "results/operating-limits.html#discharge-temperature-control",
    ):
        for reader in readers:
            top = visit(page, address, reader)
            assert (top < 160) == (reader == "stays"), (address, reader, top)  # under the page's header
    for reader in readers:
        top = visit(page, address, reader, link=True)
        assert (top < 160) == (reader == "stays"), (address, reader, "after a link within the page", top)

    page.unroute(figures)

    # The address can change in the very frame in which the page above grows. The new place counts, not the old one.
    page.goto(BASE + "tutorials/borehole-field.html#borehole-field-arguments")
    expect(page.locator(".tmhp-chart .tc-view:empty")).to_have_count(0)
    page.evaluate(
        """section => new Promise(done => requestAnimationFrame(() => {
            document.querySelector("article").prepend(document.createElement("hr"));
            location.hash = section;
            setTimeout(done, 200);
        }))""",
        "borehole-fields-result",
    )
    top = page.locator(":target").evaluate("table => table.getBoundingClientRect().top")
    assert top < 160, ("a page that grows as its address changes", top)

    # A chart can also draw between the jump and hashchange. A link still brings its target into view, a step back the
    # place the reader left. Chromium steps back to the target, and keeps its place in a page that grows. WebKit does
    # neither, and here the page acts as it does there.
    grown = page.context.new_page()
    grown.add_init_script(LATE_HASHCHANGE)
    grown.goto(BASE + "tutorials/borehole-field.html#borehole-field-arguments")
    grown.add_style_tag(content="html { overflow-anchor: none }")
    for move, away in (("location.hash = 'borehole-fields-result'", 0), ("history.back()", -400)):
        grown.evaluate(f"() => {{ window.away = {away}; {move}; }}")
        grown.wait_for_timeout(200)
        grown.evaluate("document.querySelector('article').prepend(document.createElement('hr'))")  # a later chart
        grown.wait_for_timeout(200)
        top = grown.locator(":target").evaluate("section => section.getBoundingClientRect().top")
        assert (top < 160) == (not away), (move, "before the page grows", top)
    grown.close()

    # A reader can move while the page is still loading: a picture on its way holds the end of that back.
    slow = page.context.new_page()
    slow.route(figures, hold)
    slow.add_init_script(
        """addEventListener("DOMContentLoaded", () => document.body.append(Object.assign(new Image(), { src: "late.png" })))"""
    )
    pictures: list[Route] = []
    slow.route("**/late.png", lambda route: pictures.append(route))

    def finish() -> None:
        while pictures:
            pictures.pop().abort()
        slow.wait_for_load_state("load")
        slow.wait_for_timeout(100)

    for reader in readers:
        top = visit(slow, "validation/part-load.html#what-is-not-modelled", reader, finish)
        assert (top < 160) == (reader == "stays"), (reader, "before the page has loaded", top)
    slow.close()


#: What the map says at source temperatures for every step of the request: the readings, the sentences under them, and
#: the words of the two sliders.
READINGS = """(chart, temperatures) => {
    const sliders = [...chart.querySelectorAll(".om-slider input")];
    const [across, up] = sliders;
    const set = (input, value) => { input.value = value; input.dispatchEvent(new Event("input")); };
    return temperatures.map(at => {
        set(across, at);
        return Array.from({ length: Math.round(up.max / up.step) }, (_, i) => {
            set(up, (i + 1) * up.step);
            return [...chart.querySelectorAll(".om-reading dd, .om-says")].map(node => node.textContent)
                .concat(sliders.map(input => input.getAttribute("aria-valuetext"))).map(text => text.replaceAll("\u00a0", " "));
        });
    });
}"""


def map_data(files: Path, name: str) -> dict[str, Any]:
    """A file of the map with the machines of the files it names, which it can give cases of its own."""
    data = json.loads((files / f"{name}.json").read_text(encoding="utf-8"))
    if "maps" not in data:
        return data
    maps = [json.loads((files / f"{other}.json").read_text(encoding="utf-8")) for other in data["maps"]]
    machines = {machine["name"]: machine for file in maps for machine in file["machines"]}
    for own in data.get("machines", []):
        columns = {case["name"]: case["columns"] for case in machines[own["name"]]["cases"]}
        cases = [{**case, "columns": case.get("columns") or columns[case["from"]]} for case in own["cases"]]
        machines[own["name"]] = {**machines[own["name"]], "cases": cases}
    return {**maps[0], "machines": list(machines.values())}


def map_answer(data: dict[str, Any], case: dict[str, Any], column: dict[str, Any], step: int, request: float) -> tuple:
    """What a file of the map holds for a step of the request: the sentence, and the duty, the COP and the speed."""
    for point in case.get("points", []):
        if point["at"] == column["at"] and abs(point["kW"] - request) < 1e-6:
            values = (
                [0.0, None, None] if point["status"] == "off" else [point[key] for key in ("delivered", "cop", "rps")]
            )
            return f"{point['name']}: {point['says']}", values
    for run in column["runs"]:
        if run["steps"][0] <= step <= run["steps"][1]:
            place = step - run["steps"][0] + 1
            return "Meets the request.", [request, run["cop"][place], run["rps"][place]]
    for less in column["held"]:
        if less["steps"][0] <= step <= less["steps"][1]:
            here = [
                less[key][step - less["steps"][0] if len(less[key]) > 1 else 0] for key in ("kW", "cop", "rps", "by")
            ]
            return f"Held by {data['limits'][here.pop()]['words']}.", here
    reason = next(reason for first, last, reason in column["off"] if first <= step <= last)
    return f"Off: {data['reasons'][reason]['words']}.", [0.0, None, None]


def map_readings(chart: Locator, data: dict[str, Any]) -> None:
    """Every machine and case of the map, at a few temperatures and every request: the page says what its file holds."""

    def says(shown: str, value: float | None) -> bool:
        """Whether a number on the page is ``value`` to the digit it is shown with; a dash is no value."""
        digits = re.sub(r"[^\d.]", "", shown)
        if value is None or not digits:
            return value is None and shown == "–"
        return abs(float(digits) - value) <= 0.501 * 10.0 ** -len(digits.partition(".")[2])

    def spans(words: str, column: dict[str, Any], top: float) -> bool:
        """Whether a sentence gives the least and the largest duty at a temperature; the axis can end below the largest.

        Where no request is met, a larger one can still come down to a duty the machine runs at.
        """
        place = f" At {column['at']:.0f} °C it runs ".replace("-", "−")
        runs, held = column["runs"], [kW for less in column["held"] for kW in less["kW"]]
        if not runs and not held:
            return words == place + "at no duty."
        least, largest = (runs[0]["kW"][0], runs[-1]["kW"][1]) if runs else (min(held), max(held))
        only = re.fullmatch(r"at ([\d.]+) kW only\.", words.removeprefix(place))
        if only:
            return says(only[1], least) and says(only[1], largest)
        found = re.fullmatch(r"from ([\d.]+) to (at least )?([\d.]+) kW\.", words.removeprefix(place))
        if not found or found[1] == found[3]:
            return False
        return says(found[1], least) and says(found[3], largest) and bool(found[2]) == (largest > 0.998 * top)

    machines, cases = chart.locator(".tc-choice").first, chart.locator(".tc-choice").last
    solved = {machine["name"]: machine for machine in data["machines"]}
    names = machines.locator("input").evaluate_all("inputs => inputs.map(input => input.value)")
    assert set(names) == set(solved) and len(names) == 5, names
    for i, name in enumerate(names):
        machines.locator("label").nth(i).click()
        machine = solved[name]
        for j, case in enumerate(machine["cases"]):
            cases.locator("label").nth(j).click()
            whole = [column for column in case["columns"] if column["at"] == int(column["at"])]
            chosen = [whole[round(share * (len(whole) - 1))] for share in (0, 0.05, 0.1, 0.16, 0.5, 1)]
            chosen += [column for column in whole if column["at"] in {point["at"] for point in case.get("points", [])}]
            chosen += [column for column in whole if column["held"] and not column["runs"]][:1]
            for column, texts in zip(chosen, chart.evaluate(READINGS, [item["at"] for item in chosen]), strict=True):
                assert len(texts) == round(machine["top"] / machine["step"])
                for step, (asked, *shown, words, across, up) in enumerate(texts, 1):
                    request = step * machine["step"]
                    sentence, values = map_answer(data, case, column, step, request)
                    where = (name, case["name"], column["at"], asked, shown, words, sentence, values, up)
                    assert says(asked, request) and words.startswith(sentence), where
                    assert all(says(*pair) for pair in zip(shown, values, strict=True)), where
                    assert spans(words.removeprefix(sentence), column, machine["top"]), where
                    spoken = f"{machine['source']} {column['at']:.0f} °C, request {asked}: ".replace("-", "−") + words
                    assert across == up == spoken + ("" if values[1] is None else f" COP {shown[1]}"), where


def operating_map(page: Page, root: Path) -> None:
    """The map says what its files hold, answers the keyboard, and the name of a limit on its edge opens the limit."""
    from playwright.sync_api import expect

    files = root / "_static/data/figures"
    for address, name in (
        ("tutorials/standard-conditions", "operating-map-ratings"),
        ("results/operating-limits", "operating-map"),
    ):
        page.goto(BASE + address + ".html")
        chart = page.locator(f"#{name}-chart")
        expect(chart.locator(".om-reading")).to_be_visible()
        drawn = chart.locator("path.om-cop").evaluate_all("bands => bands.map(band => getComputedStyle(band).fill)")
        keys = chart.locator(".om-ramp i").evaluate_all(
            "keys => keys.map(key => getComputedStyle(key).backgroundColor)"
        )
        assert drawn == keys and len(set(keys)) == 6, (drawn, keys)
        map_readings(chart, map_data(files, name))
    page.reload()
    request = chart.get_by_role("slider", name="Request")
    request.press("End")
    expect(chart).to_contain_text("Held by the highest compressor speed")
    request.press("Home")
    expect(chart).to_contain_text("Off: ")
    chart.locator("svg a").first.click()
    expect(page).to_have_url(BASE + "results/operating-limits.html#binding-compressor")


def compressor_map(page: Page, mobile: bool) -> None:
    """The map explorer takes the edges of its data as inside, reads the place under the pointer also where the page
    shrinks the drawing, covers the drawing with no box, keeps its labels in it, and says in its tables what the
    pointer reads."""
    from playwright.sync_api import expect

    def reads(x: float, y: float, text: Locator) -> list[float]:
        """The pressure ratio and, in the heat map, the speed written at a place of the window."""
        page.keyboard.press("Escape")
        expect(text).to_be_hidden()
        if mobile:
            page.touchscreen.tap(x, y)  # the finger has lifted when the tooltip is read
        else:
            page.mouse.move(0, 0)
            page.mouse.move(x, y)
        expect(text).to_be_visible()
        return [float(n) for n in re.findall(r"(?:r\s*p|N) (\d+(?:\.\d+)?)", text.text_content() or "")]

    usual = page.viewport_size
    assert usual
    for width in (usual["width"], 320):  # at 320 px the heat map is wider than its box
        page.set_viewport_size({"width": width, "height": usual["height"]})
        page.goto(BASE + "concepts/compressor-efficiency.html")
        widget = page.locator("#cmwRoot.cmw-ready")
        expect(widget).to_be_visible()
        page.evaluate("document.fonts.ready")
        tip, slider = widget.locator(".cmw-tip"), widget.get_by_role("slider")
        measured = 0
        for temperature in range(-30, 26, 5):
            slider.fill(str(temperature))
            # Five speeds at the low edge of the data, in its middle and at the high edge; then the peak.
            inside = widget.locator(".cmw-table").first.locator("tbody td:last-child").all_text_contents()
            assert len(inside) == 16 and inside[:15] == ["yes"] * 15, (temperature, inside)
            # The measured points shown are in a table of their own. Some temperatures have none within 2.5 K.
            shown = widget.locator(".cmw-pt").count()
            assert widget.locator(".cmw-table:nth-of-type(2) tbody tr").count() == shown, (temperature, shown)
            measured += shown
            frame, *label = widget.locator(".cmw-heat .cmw-frame, .cmw-peak text").evaluate_all(
                "marks => marks.map(mark => { const box = mark.getBoundingClientRect(); return [box.left, box.right]; })"
            )
            for left, right in label:  # one line, or two where a phone has no room
                assert frame[0] - 1 <= left and right <= frame[1] + 1, (width, temperature, frame, label)
            assert label
        assert measured > 100, measured  # of the 134 points
        slider.fill("0")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width

        # A measured point: the reading is its row of the table, clear of the point, and fades the points it lies over.
        slider.fill("-30")
        rows = widget.locator(".cmw-table").last.locator("tbody tr").all()
        assert len(rows) == widget.locator(".cmw-pt").count() > 10
        widget.locator(".cmw-heat").evaluate("mark => mark.scrollIntoView({ block: 'center' })")
        for row, point in zip(rows, widget.locator(".cmw-pt").all(), strict=True):
            box = point.bounding_box()
            assert box
            reads(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, tip)
            found = re.search(r"measured (\S+), map (\S+) \((\S+)\)", tip.inner_text())
            assert found and list(found.groups()) == row.locator("td").all_text_contents()[3:], (
                width,
                tip.inner_text(),
            )
            assert point.evaluate("mark => !mark.closest('.cmw-under')"), (width, tip.inner_text())
            under = tip.evaluate("""text => {
                const t = text.getBoundingClientRect();
                return [...document.querySelectorAll('.cmw-measured > g')].map(mark => {
                    const m = mark.getBoundingClientRect();
                    return [Math.min(t.right - m.left, m.right - t.left, t.bottom - m.top, m.bottom - t.top),
                            Number(getComputedStyle(mark).opacity) < 0.5];
                });
            }""")
            # How far each point reaches into the text; one that only touches it may go either way.
            assert all(faded == (depth > 0) for depth, faded in under if abs(depth) > 1), (
                width,
                tip.inner_text(),
                under,
            )
        # A font that arrives can move the drawing: the map is drawn again, and the reading at its place in it.
        text = tip.inner_text()
        moved = widget.locator(".cmw-heat").evaluate("""heat => {
            const top = selector => document.querySelector(selector).getBoundingClientRect().top;
            const depth = () => top('.cmw-tip') - top('.cmw-heat .cmw-frame'), before = depth();
            const arrives = margin => {
                heat.style.marginTop = margin;
                document.fonts.dispatchEvent(new Event('loadingdone'));
                return depth() - before;
            };
            return [arrives('18px'), arrives('')];
        }""")
        assert all(abs(by) < 1 for by in moved), (width, moved)
        expect(tip).to_have_text(text, use_inner_text=True)
        expect(widget.locator(".cmw-read")).to_have_count(2)
        slider.fill("0")

        widget.get_by_role("checkbox").uncheck()  # a measured point near a corner would take the tooltip
        text = widget.locator(".cmw-status").inner_text()
        found = re.search(r"([\d.]+)–([\d.]+) at .*N (\d+)–(\d+) rev/s", text)
        assert found, text
        low, high, slow, fast = map(float, found.groups())
        domain = widget.locator(".cmw-heat .cmw-domain")
        domain.evaluate("mark => mark.scrollIntoView({ block: 'center' })")
        box = domain.bounding_box()
        assert box
        for x, y, ratio, speed in (
            (box["x"] + 1, box["y"] + 1, low, fast),
            (box["x"] + box["width"] - 1, box["y"] + box["height"] - 1, high, slow),
        ):
            r_p, n = reads(x, y, tip)
            assert abs(r_p / ratio - 1) < 0.03 and abs(n - speed) < 2, (width, r_p, n, ratio, speed)
            text_box, area = tip.bounding_box(), widget.locator(".cmw-heat .cmw-frame").bounding_box()
            assert text_box and area
            for side, size in (("x", "width"), ("y", "height")):
                assert area[side] <= text_box[side], (width, text_box, area)
                assert text_box[side] + text_box[size] <= area[side] + area[size], (width, text_box, area)
        assert tip.evaluate("text => getComputedStyle(text).backgroundColor") == "rgba(0, 0, 0, 0)"
        values = widget.locator(".cmw-values b")
        table = widget.locator(".cmw-table").first
        symbols = table.locator("thead th").all_text_contents()
        at_high = [row.locator("td").all_text_contents() for row in table.locator("tbody tr").all()[10:15]]
        expected = [
            float(row[symbols.index(title[title.index("(") + 1 : -1])])
            for title in widget.locator(".cmw-panel-title").all_text_contents()
            for row in at_high
        ]
        for panel in widget.locator(".cmw-panel .cmw-plot svg").all():
            edge = panel.locator(".cmw-domain-v").last
            edge.evaluate("mark => mark.scrollIntoView({ block: 'center' })")
            box = edge.bounding_box()
            assert box
            r_p = reads(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, panel.locator(".cmw-cross-at"))[0]
            assert abs(r_p / high - 1) < 0.03, (width, r_p, high)
            expect(tip).to_be_hidden()  # the values of the curves stand over the panels, five in each
            shown_values = [float(value) for value in values.all_text_contents()]
            assert all(abs(a - b) < 0.01 for a, b in zip(shown_values, expected, strict=True)), (shown_values, expected)
            # The pressure ratio stands under the frame, inside the drawing, and no number of the axis shows through it.
            # It is measured in its font: one that arrives puts it back in its place.
            place, bottom, edges, numbers = panel.evaluate("""drawing => {
                drawing.querySelector('.cmw-cross-at').setAttribute('x', 0);
                document.fonts.dispatchEvent(new Event('loadingdone'));
                const box = mark => mark.getBoundingClientRect(), at = box(drawing.querySelector('.cmw-cross-at'));
                return [[at.left, at.right, at.top], box(drawing.querySelector('.cmw-frame')).bottom,
                        [box(drawing).left, box(drawing).right],
                        [...drawing.querySelectorAll('.cmw-axis-x')].filter(n => getComputedStyle(n).visibility === 'visible')
                            .map(n => [box(n).left, box(n).right])];
            }""")
            assert place[2] >= bottom - 2 and numbers, (width, place, bottom, numbers)
            assert edges[0] - 1 <= place[0] and place[1] <= edges[1] + 1, (width, place, edges)
            assert all(right <= place[0] or left >= place[1] for left, right in numbers), (width, place, numbers)
        page.keyboard.press("Escape")
        expect(values).to_have_text(["—"] * 15)
        expect(widget.locator(".cmw-under")).to_have_count(0)
        domain.evaluate("mark => mark.scrollIntoView({ block: 'center' })")
        box = domain.bounding_box()
        assert box
        reads(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, tip)
        # The next refrigerant: another overall efficiency in the same data range, without the points of the first.
        rows = table.locator("tbody tr")
        before = rows.all_text_contents()
        widget.get_by_role("radio").first.press("ArrowRight")
        expect(tip).to_be_hidden()  # it read the map of the first
        after = rows.all_text_contents()
        assert len(after) == 16 and all(a != b and "—" not in a for a, b in zip(after, before, strict=True)), after
        expect(widget.locator(".cmw-pt")).to_have_count(0)
        expect(widget.locator(".cmw-read, .cmw-under")).to_have_count(0)
        for quantity in ("eta_ov", "eta_v", "f_loss"):
            choice = page.locator(f'.cmw-seg-item input[value="{quantity}"]')
            choice.locator("..").click()  # the label: the input itself is not drawn
            expect(choice).to_be_checked()
            ticks = widget.locator(".cmw-colourbar svg text").evaluate_all(
                "labels => labels.map(label => [Number(label.textContent), Number(label.getAttribute('x'))])"
            )
            (v0, x0), (v1, x1) = ticks[0], ticks[-1]
            for value, x in ticks:
                assert abs(x0 + (value - v0) * (x1 - x0) / (v1 - v0) - x) < 0.5, (quantity, ticks)
    page.set_viewport_size(usual)


def failure_reasons(page: Page) -> None:
    """Keep the reason, its explanation and the link to its entry in sync with browser history."""
    from playwright.sync_api import expect

    url = BASE + "results/failure-reasons.html?via=docs"
    speed = url + "&reason=compressor_min_speed"
    selector = page.locator(".reason-lookup select")
    result = page.locator(".reason-result")
    entry = result.get_by_role("link", name="Full entry")
    target = page.locator(".failure-reason:target code").first
    page.goto(speed)
    entry.click()
    expect(target).to_have_text("compressor_min_speed")
    selector.select_option("none")
    expect(page).to_have_url(url + "&reason=none")
    page.go_back()
    expect(page).to_have_url(speed)
    expect(selector).to_have_value("compressor_min_speed")
    expect(result).to_contain_text("Q_min [W]")
    page.go_forward()
    expect(page).to_have_url(url + "&reason=none")
    expect(selector).to_have_value("none")
    expect(result).to_contain_text("No failure")

    page.goto(url)
    expect(selector).to_have_value("none")
    expect(result).to_contain_text("No failure")
    names = page.locator(".failure-reason").evaluate_all("found => found.map(item => item.id.slice('reason-'.length))")
    assert len(set(names)) == 18
    expect(selector.locator("option")).to_have_text(names)
    # LIMITS has no words for the curve-fit GSHP's two: their entries, in a fold, give the next step themselves.
    own_advice = {
        "outside_curve_domain": "run again after each change",
        "not_converged": "Treat the step of the curve-fit",
    }
    for name in reversed(names):
        selector.select_option(name)
        expect(page).to_have_url(url + "&reason=" + name)
        expect(result.locator("dd")).to_have_count(2)
        expect(result.locator("dd").nth(1)).to_contain_text(own_advice.get(name, ""))
        entry.press("Enter")
        expect(target).to_have_text(name)
        expect(target).to_be_visible()

    page.goto(url + "&reason=unknown")
    expect(selector).to_have_value("")
    expect(result).to_contain_text("Unknown")
    expect(result.locator("dl, a")).to_have_count(0)
    selector.select_option("none")
    expect(selector.locator("option")).to_have_text(names)
    expect(result).to_contain_text("No failure")


def square_parity(page: Page) -> None:
    """Equal COP increments must span equal screen distances, even after resizing or filtering."""
    from playwright.sync_api import expect

    plot = page.locator("#vt-parity")
    expect(plot).to_be_visible()
    # Measure SVG geometry without the stroke widths and line caps in Playwright's bounding box.
    bounds = "node => node.getBoundingClientRect().toJSON()"
    box = plot.evaluate(bounds)
    assert abs(box["width"] - box["height"]) < 1, box
    axes = plot.locator(".domain").all()
    assert len(axes) == 2
    horizontal, vertical = (axis.evaluate(bounds) for axis in axes)
    assert abs(horizontal["width"] - vertical["height"]) < 1, (horizontal, vertical)
    ticks = [axis.locator("..").locator(".tick text").all_text_contents() for axis in axes]
    assert ticks[0] == ticks[1] and len(ticks[0]) >= 2, ticks
    diagonal = plot.locator(".vt-reference").evaluate(bounds)
    assert abs(diagonal["width"] - diagonal["height"]) < 1, diagonal
    assert abs(diagonal["width"] - horizontal["width"]) < 1


#: The case of every row the explorer lists, read page by page from the first page to the last.
CASES_ON_EVERY_PAGE = """root => {
  const next = root.querySelector("#vt-next");
  const cases = [];
  for (let turn = 0; turn <= 1000; turn++) {
    cases.push(...Array.from(root.querySelectorAll("#vt-results tr"), tr => tr.dataset.case));
    if (next.disabled) return cases;
    next.click();
  }
  throw new Error("The explorer did not reach its last page");
}"""


def case(row: dict) -> str:
    """The ``data-case`` the explorer gives a point's row."""
    return f"{row['slug']}-{row['case_id']}"


def listed(page: Page, expected: list[str], words: str) -> None:
    """From its first page to its last, the explorer lists exactly the expected points, each once."""
    cases = page.locator("#validation-table-mount").evaluate(CASES_ON_EVERY_PAGE)
    twice = sorted({c for c in cases if cases.count(c) > 1})
    assert not twice, f"{words!r} lists {twice[:5]} more than once"
    extra, missing = sorted(set(cases) - set(expected)), sorted(set(expected) - set(cases))
    assert not extra and not missing, f"{words!r} lists {extra[:5]} and leaves out {missing[:5]}"


def validation(page: Page, root: Path) -> None:
    """Keep the square parity plot, table and selected point inside the chosen catalogue."""
    from playwright.sync_api import expect

    rows = json.loads((root / "_static/data/validation-points.json").read_text(encoding="utf-8"))
    slugs = {row["slug"] for row in rows}
    default = next(
        row["slug"] for row in rows if row["model_class"] == "ASHPB" and row["status"] == "adopted" and row["usable"]
    )
    initial = [row for row in rows if row["slug"] == default]
    held = sum(row["status"] == "hold" and row["usable"] for row in rows)
    short = sum(row["failure_reason"] == "capacity_short" for row in rows)
    url = BASE + "validation/?via=docs"
    page.goto(url)
    unit = page.get_by_role("combobox", name="Catalogue / unit")
    plots = page.locator("#vt-plots")
    detail = page.locator("#vt-detail")
    filters = page.locator("#vt-summary")
    expect(page.locator("#vt-count")).to_have_text(re.compile(rf"^{len(initial)} points?\b.*"))
    expect(unit).to_have_value(default)
    expect(unit.locator("option")).to_have_count(len(slugs) + 1)
    square_parity(page)
    expect(plots.locator("svg")).to_have_count(1)
    expect(page.locator("#vt-residual, [data-plot]")).to_have_count(0)
    expect(plots.locator("circle.vt-water")).to_have_count(sum(row["usable"] for row in initial))
    expect(page.locator(f"#vt-results tr[data-case^='{default}-']")).to_have_count(min(6, len(initial)))
    for asset, attribute in (("validation-explorer.css", "href"), ("validation-table.js", "src")):
        expect(page.locator(f'[{attribute}*="{asset}"]')).to_have_attribute(attribute, re.compile(r"\?v=\w+$"))

    unit.select_option("panasonic_wh_mxc09j3e8")
    # The fourth scored point is well separated from its neighbours, including at phone width. Points the
    # model leaves off draw no circle, so the fourth circle is not always the fourth point.
    mxc09 = [row for row in rows if row["slug"] == "panasonic_wh_mxc09j3e8"]
    fourth = [index for index, row in enumerate(mxc09) if row["usable"]][3]
    plots.locator("circle.vt-water").nth(3).click()
    expect(detail).to_contain_text(f"Point {fourth + 1} · Scored")
    expect(page.locator("#vt-results button").nth(fourth)).to_have_attribute("aria-pressed", "true")
    page.locator("#vt-results button").first.press("Enter")
    if mxc09[0]["usable"]:
        expect(detail).to_contain_text("Point 1 · Scored")
        expect(detail).to_contain_text("% error")
    else:
        expect(detail).to_contain_text("Point 1 · Not evaluated")
        expect(detail).to_contain_text("No comparable COP")
    page.locator("#vt-next").click()
    expect(page.locator("#vt-page")).to_have_text("7–12 of 15")

    # Changing the unit replaces just the current fragment's history entry.
    page.locator("#parity h2 a.headerlink").evaluate("link => link.click()")
    unit.select_option("all")
    expect(page).to_have_url(url + "&unit=all#parity")
    page.go_back()
    expect(unit).to_have_value("panasonic_wh_mxc09j3e8")
    expect(page.locator("#vt-page")).to_have_text("1–6 of 15")
    expect(plots.locator("circle:not(.vt-cursor)")).to_have_count(sum(row["usable"] for row in mxc09))
    square_parity(page)
    page.go_forward()
    expect(unit).to_have_value("all")
    expect(page.locator("#vt-page")).to_have_text(f"1–6 of {len(rows)}")
    expect(plots.locator("circle:not(.vt-cursor)")).to_have_count(sum(row["usable"] for row in rows))
    square_parity(page)
    filters.click()
    # Over every unit, a family or status word finds exactly the points with that key, and any other word
    # matches anywhere, in the status each point is shown with too ("shown"). Each search lists those points
    # themselves across its pages, not just as many.
    search = page.locator("#vt-search")
    for words, wanted in (
        ("ASHP", lambda r: r["model_class"] == "ASHP"),
        ("ASHPB", lambda r: r["model_class"] == "ASHPB"),
        ("scored", lambda r: r["usable"] and r["status"] == "adopted"),
        ("evaluated", lambda r: r["usable"]),
        ("shown", lambda r: r["usable"] and r["status"] == "hold"),
        ("Shown but", lambda r: r["usable"] and r["status"] == "hold"),
        ("held", lambda r: r["usable"] and r["status"] == "hold"),
        ("Not scored", lambda r: r["usable"] and r["status"] == "hold"),
        ("not evaluated", lambda r: not r["usable"]),
        ("Not evaluated (capacity short)", lambda r: r["failure_reason"] == "capacity_short"),
        ("not  scored", lambda r: r["usable"] and r["status"] == "hold"),
        ("constructor", lambda r: False),
        ("ASHP scored", lambda r: r["model_class"] == "ASHP" and r["usable"] and r["status"] == "adopted"),
    ):
        search.fill(words)
        expected = [case(row) for row in rows if wanted(row)]
        found = len(expected)
        expect(page.locator("#vt-results tr")).to_have_count(min(6, found))
        if found:
            expect(page.locator("#vt-page")).to_have_text(f"1–{min(6, found)} of {found}")
            listed(page, expected, words)
    search.fill("")
    status = page.locator("#vt-status")
    status.select_option("hold")
    expect(detail).to_contain_text("Not scored")
    expect(page.locator("#vt-count")).to_contain_text(f"{held} shown but not scored")
    expect(plots.locator("circle.vt-held")).to_have_count(held)
    square_parity(page)
    listed(page, [case(row) for row in rows if row["status"] == "hold" and row["usable"]], "status hold")
    status.select_option("capacity_short")
    expect(detail).to_contain_text("No comparable COP")
    expect(page.locator("#vt-count")).to_contain_text(f"{short} not evaluated (capacity short)")
    expect(plots).to_be_hidden()
    listed(page, [case(row) for row in rows if row["failure_reason"] == "capacity_short"], "status capacity short")

    unit.select_option("fujitsu_asuh09lpas")
    expect(page).to_have_url(url + "&unit=fujitsu_asuh09lpas#parity")
    expect(status).to_have_value("all")
    expect(plots.locator("circle.vt-held")).to_have_count(122)
    expect(detail).to_contain_text("ASUH09LPAS")
    page.locator("#vt-search").fill("Daikin")
    expect(filters).to_contain_text("1 active")
    expect(plots).to_be_hidden()
    expect(detail).to_be_hidden()
    expect(page.locator("#vt-results tr")).to_have_count(0)
    # A family or status word matches its key, not part of a longer word: this held ASHP unit is all
    # "ASHP", "held" and "not scored", and none of it "ASHPB" or "scored".
    fujitsu = [case(row) for row in rows if row["slug"] == "fujitsu_asuh09lpas"]
    for words, found in (
        ("ASHP", True),
        ("ashpb", False),
        ("air-to-air", True),
        ("held", True),
        ("not scored", True),
        ("shown but not scored", True),
        ("scored", False),
        ("adopted", False),
    ):
        page.locator("#vt-search").fill(words)
        expect(page.locator("#vt-results tr")).to_have_count(6 if found else 0)
        if found:
            expect(page.locator("#vt-page")).to_have_text("1–6 of 122")
            listed(page, fujitsu, words)
    page.locator("#vt-reset").click()
    expect(filters).not_to_contain_text("active")
    expect(unit).to_have_value("fujitsu_asuh09lpas")
    expect(page.locator("#vt-page")).to_have_text("1–6 of 122")
    page.reload()
    expect(unit).to_have_value("fujitsu_asuh09lpas")
    expect(detail).to_contain_text("Not scored")
    page.goto(url + "&unit=unknown#parity")
    expect(unit).to_have_value(default)


THEME_PAGES = (
    "index.html",
    "getting-started/quickstart.html",
    "concepts/models/ashpb.html",
    "results/failure-reasons.html",
    "validation/index.html",
    "integrations/index.html",
)
# A theme or extension rule that no page uses today: rendered once, injected into a page.
LATENT_PARTS = (
    '<details class="toggle-details"><summary class="toggle-details__summary">Show</summary><p>Text</p></details>'
    '<div class="edit-this-page"><a href="#">Edit this page</a></div>'
)


def theme_defaults(page: Page) -> None:
    """No box pairs rounded corners with a line on one side, and no link carries an arrow after its text."""
    scan = r"""() => {
        const found = [];
        for (const el of document.querySelectorAll("body *")) {
            const s = getComputedStyle(el);
            const sides = ["Top", "Right", "Bottom", "Left"].map((k) => [
                parseFloat(s[`border${k}Width`]) * (s[`border${k}Style`] === "none" ? 0 : 1), s[`border${k}Color`]]);
            const round = ["TopLeft", "TopRight", "BottomRight", "BottomLeft"]
                .some((k) => parseFloat(s[`border${k}Radius`]) > 0);
            // A line down one side: a left or right border unlike the other three, or an inset
            // shadow offset sideways only, with no blur. (A key cap's bottom edge or a tab row's
            // underline runs along, not down, and is not one.)
            const shadow = s.boxShadow.split(/,(?![^(]*\))/).some((part) => {
                if (!part.includes("inset")) return false;
                const [x, y, blur] = (part.match(/-?[\d.]+px/g) || []).map(parseFloat);
                return blur === 0 && x !== 0 && y === 0;
            });
            const side = [1, 3].some((i) => sides[i][0] > 0 && sides.some(([w, c], j) => j !== i && (w !== sides[i][0] || c !== sides[i][1])));
            if (round && (side || shadow) && el.getClientRects().length) found.push(el.outerHTML.slice(0, 120));
            if (el.matches("a")) {
                for (const part of ["::before", "::after"]) {
                    const text = getComputedStyle(el, part).content;
                    if (/[\u2192\u203a\u00bb\u27f6]/.test(text)) found.push(`${part} ${text} ${el.outerHTML.slice(0, 80)}`);
                }
            }
        }
        return found;
    }"""
    for name in THEME_PAGES:
        page.goto(BASE + name)
        if name == "index.html":
            page.locator("article").evaluate(
                "(article, html) => article.insertAdjacentHTML('beforeend', html)", LATENT_PARTS
            )
            summary = page.locator("details.toggle-details summary")
            widths = summary.evaluate(
                "el => ['Top', 'Right', 'Bottom', 'Left'].map((k) => getComputedStyle(el)[`border${k}Width`])"
            )
            assert len(set(widths)) == 1, widths
            after = page.locator(".edit-this-page a").evaluate("el => getComputedStyle(el, '::after').content")
            assert after in ("none", "normal"), after
        found = page.evaluate(scan)
        assert not found, (name, found)


def catalogue_filters(page: Page, root: Path) -> None:
    """Unit choices follow type and specifications, independent of point filters and anchor navigation."""
    from playwright.sync_api import expect

    rows = json.loads((root / "_static/data/validation-points.json").read_text(encoding="utf-8"))
    # The plot draws the points the model evaluated; the others are listed in the table only.
    mxc09_drawn = sum(row["usable"] for row in rows if row["slug"] == "panasonic_wh_mxc09j3e8")
    wxg16 = [row["usable"] for row in rows if row["slug"] == "panasonic_wh_wxg16me8"]
    wxg16_drawn, wxg16_short = sum(wxg16), len(wxg16) - sum(wxg16)

    url = BASE + "validation/?via=docs"
    page.goto(url + "#per-unit-results")
    unit = page.get_by_role("combobox", name="Catalogue / unit")
    air = page.get_by_role("radio", name="ASHP", exact=True)
    water = page.get_by_role("radio", name="ASHPB", exact=True)
    all_types = page.get_by_role("radio", name="All", exact=True)
    matches = page.locator("#vt-matches")
    points = page.locator("#vt-parity circle:not(.vt-cursor)")
    expect(all_types).to_be_checked()
    all_types.press("ArrowRight")
    expect(air).to_be_checked()
    expect(matches).to_have_text("7 units")
    expect(unit.locator("option")).to_have_count(8)
    expect(unit).to_have_value("daikin_rxm20a")
    expect(points).to_have_count(72)
    unit.select_option("daikin_rxm35a")
    page.locator("#vt-unit-summary").click()
    manufacturer = page.locator("#vt-manufacturer")
    manufacturer.select_option("Daikin")
    expect(unit).to_have_value("daikin_rxm35a")
    expect(matches).to_have_text("5 units")
    expect(unit.locator("option")).to_have_count(6)
    unit.select_option("all")
    expect(points).to_have_count(360)
    expect(page.locator("#vt-page")).to_have_text("1–6 of 360")
    page.locator("#vt-summary").click()
    mode = page.locator("#vt-mode")
    mode.select_option("heating")
    expect(page.locator("#vt-count")).not_to_contain_text("360 points")
    page.locator("#vt-reset").click()
    expect(points).to_have_count(360)
    expect(manufacturer).to_have_value("Daikin")
    expect(air).to_be_checked()

    # The old manufacturer is incompatible. Changing type must still give a scored unit.
    water.check()
    expect(manufacturer).to_have_value("all")
    expect(matches).to_have_text("10 units")
    expect(unit).to_have_value("panasonic_wh_mxc09j3e8")
    expect(points).to_have_count(mxc09_drawn)
    page.locator("#vt-refrigerant").select_option("R290")
    expect(matches).to_have_text("3 units")
    page.locator("#vt-capacity").select_option("16")
    expect(matches).to_have_text("1 unit")
    expect(unit).to_have_value("panasonic_wh_wxg16me8")
    expect(points).to_have_count(wxg16_drawn)
    expect(page.locator("#vt-count")).to_contain_text(f"{wxg16_short} not evaluated (capacity short)")
    expect(page.locator("#vt-unit-summary")).to_contain_text("R290")
    expect(page.locator("#vt-unit-summary")).to_contain_text("16 kW")
    square_parity(page)
    preset = page.url
    for part in ("via=docs", "family=ASHPB", "refrigerant=R290", "capacity=16", "#per-unit-results"):
        assert part in preset, preset

    page.locator("#parity h2 a.headerlink").evaluate("link => link.click()")
    page.locator("#vt-clear").click()
    expect(unit).to_have_value("panasonic_wh_wxg16me8")
    expect(matches).to_have_text("17 units")
    page.go_back()
    expect(page).to_have_url(preset)
    expect(matches).to_have_text("1 unit")
    page.go_forward()
    expect(matches).to_have_text("17 units")
    page.goto(preset)
    page.reload()
    expect(water).to_be_checked()
    expect(matches).to_have_text("1 unit")
    expect(points).to_have_count(wxg16_drawn)
    expect(page.locator("#vt-capacity")).to_have_value("16")

    # Same-scope anchor traversal preserves the active operating-point filter.
    page.goto(url + "&family=ASHP&manufacturer=Fujitsu&unit=all#parity")
    expect(matches).to_have_text("2 units")
    expect(points).to_have_count(244)
    page.locator("#vt-summary").click()
    mode.select_option("cooling")
    cooling = points.count()
    assert 0 < cooling < 244
    page.evaluate("location.hash = 'per-unit-results'")
    page.go_back()
    expect(mode).to_have_value("cooling")
    expect(points).to_have_count(cooling)
    page.goto(url + "&family=bad&manufacturer=missing&capacity=99&unit=missing")
    expect(all_types).to_be_checked()
    expect(matches).to_have_text("17 units")
    expect(points).to_have_count(mxc09_drawn)


def check(browser: Browser, root: Path, width: int) -> None:
    """Isolate each viewport, failing on uncaught script errors and missing local assets."""
    mobile = width < 600
    errors: list[str] = []

    def serve(route: Route) -> None:
        """Block off-site requests and let Playwright infer the MIME type from the local file."""
        url = route.request.url
        if urlsplit(url).netloc != urlsplit(BASE).netloc:
            route.abort()
            return
        relative = unquote(urlsplit(url).path.removeprefix(urlsplit(BASE).path))
        if not relative or relative.endswith("/"):
            relative += "index.html"
        file = (root / relative).resolve()
        if not url.startswith(BASE) or not file.is_relative_to(root) or not file.is_file():
            errors.append(f"Missing asset {url}")
            route.fulfill(status=404)
            return
        route.fulfill(path=file)

    with browser.new_context(
        viewport={"width": width, "height": 844 if mobile else 900},
        has_touch=mobile,
        color_scheme="dark" if mobile else "light",
        reduced_motion="reduce",
        service_workers="block",
    ) as context:
        context.route("**/*", serve)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda error: errors.append(f"{page.url} {error}"))
        if mobile:
            touch_search(page)
        search(page, "")
        search(page, "concepts/why-physics-based.html")
        search_marks(page)
        reference_search(page)
        navigation(page, mobile)
        search_order(page)
        menus(page, mobile)
        tablet(page)
        tables_and_folds(page)
        printed(page)
        model_bookmarks(page)
        renamed_headings(page)
        renumbered_captions(page)
        moved_pages(page)
        model_tables(page, mobile)
        deprecated_arguments(page)
        constructor_parameters(page, mobile)
        api_folds(page)
        models(page)
        figure_zoom(page)
        integrations(page)
        theme_defaults(page)
        energyplus(page, mobile)
        fmu(page, mobile)
        architecture(page, root)
        cycle(page, root, mobile)
        result_keys(page)
        explore(page)
        charts(page, root, mobile)
        drawings(page, root)
        line_breaks(page, root)
        late_charts(page)
        operating_map(page, root)
        compressor_map(page, mobile)
        failure_reasons(page)
        validation(page, root)
        catalogue_filters(page, root)
    with browser.new_context(
        viewport={"width": width, "height": 844 if mobile else 900}, java_script_enabled=False, service_workers="block"
    ) as context:
        context.route("**/*", serve)
        page = context.new_page()
        page.set_default_timeout(8000)
        moved_pages_without_script(page)
        assert not errors, "\n".join(errors)
    print(f"Docs UI passed at {width}px")


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", nargs="?", type=Path, default=Path("docs/build/html"))
    parser.add_argument(
        "--install",
        choices=("chromium", "chromium-with-deps"),
        help="Install the headless browser matching this script's Playwright version before testing.",
    )
    args = parser.parse_args()
    root = args.html.resolve()
    if not (root / "index.html").is_file():
        parser.error(f"No Sphinx build found in {root}")
    if args.install:
        install = [sys.executable, "-m", "playwright", "install", "--only-shell", "chromium"]
        if args.install == "chromium-with-deps":
            install.append("--with-deps")
        subprocess.run(install, check=True)
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        for width in (1440, 390):
            check(browser, root, width)
