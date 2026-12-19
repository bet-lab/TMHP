/** Explore catalogue cases from the parity harness without combining their scores. */
(() => {
  "use strict";
  const root = document.getElementById("validation-table-mount");
  if (!root) return;
  const url = new URL("../../data/validation-points.json", document.currentScript.src);
  const get = id => root.querySelector("#vt-" + id);
  const pageSize = 6;
  const family = { ASHPB: "ASHPB", ASHP: "ASHP" };
  // The source and sink of each family, so that a search for them still finds its points.
  const kind = { ASHPB: "air-to-water", ASHP: "air-to-air" };
  const status = {
    adopted: "Scored", hold: "Shown but not scored", capacity_short: "Not evaluated (capacity short)",
  };
  // A search word that names a family or a status matches that key exactly, not part of a longer word:
  // "ASHP" leaves the ASHPB out, "scored" the points shown but not scored and "evaluated" the points not
  // evaluated. Other words match anywhere, the status each point is shown with included ("shown").
  const keyWords = {
    ashp: r => r.model_class === "ASHP", ashpb: r => r.model_class === "ASHPB",
    scored: r => r.cohort === "adopted", adopted: r => r.cohort === "adopted",
    unscored: r => r.cohort === "hold", held: r => r.cohort === "hold", hold: r => r.cohort === "hold",
    evaluated: r => r.usable, unevaluated: r => !r.usable,
  };
  // Status phrases, as the explorer prints them, are read as words before the search is split into words.
  const phrases = [
    [/shown but not scored|not scored/g, "unscored"], [/not evaluated \(([^)]*)\)/g, "unevaluated $1"],
    [/not evaluated/g, "unevaluated"], [/capacity short/g, "capacity_short"],
  ];
  const unitFilters = { manufacturer: "manufacturer", refrigerant: "refrigerant", capacity: "nominal_kw" };
  const pointFilters = { status: "cohort", mode: "mode", source: "t_source_c" };
  const sortFields = {
    unit: "Unit", t_source_c: "Source air", t_sink_c: "Sink", nominal_kw: "Rated kW",
    q_cat_kw: "Duty", cop_cat: "Catalogue COP", cop_mod: "Model COP", delta_pct: "Error",
  };
  const fmt = x => x == null ? "—" : x.toFixed(2);
  const signed = x => x == null ? "—" : (x > 0 ? "+" : "") + x.toFixed(1);
  const label = x => x.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
  // A point the harness could not evaluate is named for its reason, under the same heading as capacity short.
  const cohortName = c => status[c] || "Not evaluated (" + label(c).toLowerCase() + ")";
  const count = (rows, key) => rows.filter(r => r.cohort === key).length;
  const group = r => r.status === "hold" ? "vt-held" : r.model_class === "ASHPB" ? "vt-water" : "vt-air";

  /** Keep held units and unevaluated points distinct, including when a catalogue grows. */
  function readCase(row) {
    if (!row.slug || !row.unit || !row.manufacturer ||
        !family[row.model_class] || !["adopted", "hold"].includes(row.status) ||
        ![row.t_source_c, row.t_sink_c, row.nominal_kw, row.q_cat_kw, row.cop_cat].every(Number.isFinite) ||
        typeof row.usable !== "boolean" ||
        (row.usable && ![row.cop_mod, row.delta_pct].every(Number.isFinite))) {
      throw new Error("Incomplete catalogue point");
    }
    const cohort = row.usable ? row.status : row.failure_reason;
    const name = cohortName(cohort);
    const search = [row.unit, row.manufacturer, row.refrigerant, row.mode, row.nominal_kw, row.rating_standard,
      kind[row.model_class], row.t_source_c, row.t_sink_c, row.q_cat_kw, row.failure_reason,
      row.capacity_binding, name].join(" ").toLowerCase();
    return { ...row, cohort, name, search };
  }

  /** Offer exact values from this scope and discard selections that no longer exist. */
  function filterOptions(id, field, rows, selected) {
    const select = get(id);
    const values = [...new Set(rows.map(r => r[field]))].sort((a, b) =>
      typeof a === "number" ? a - b : a.localeCompare(b));
    const suffix = id === "capacity" ? " kW" : id === "source" ? " °C" : "";
    select.replaceChildren(new Option("All", "all"));
    for (const value of values) {
      select.add(new Option(id === "status" ? cohortName(value) : label(String(value)) + suffix, value));
    }
    if (values.some(value => String(value) === selected)) select.value = selected;
    if (id in pointFilters) select.closest("label").hidden = values.length < 2;
  }

  /** Keep a matching unit or default to an adopted water unit, then another adopted or usable unit. */
  function unitOptions(units, requested) {
    const select = get("unit");
    const titles = units.map(r => [r.slug, r.unit.startsWith(r.manufacturer + " ")
      ? r.unit : r.manufacturer + " " + r.unit]);
    select.replaceChildren(new Option("All matching units", "all"));
    for (const [slug, title] of titles.sort((a, b) => a[1].localeCompare(b[1], "en"))) {
      select.add(new Option(title, slug));
    }
    const first = units.find(r => r.model_class === "ASHPB" && r.cohort === "adopted") ||
      units.find(r => r.cohort === "adopted") || units.find(r => r.usable) || units[0];
    select.value = requested === "all" || units.some(r => r.slug === requested) ? requested : first.slug;
    get("matches").textContent = units.length + (units.length === 1 ? " unit" : " units");
  }

  /** Plot comparable pairs on equal scales and return a setter for the selected point. */
  function draw(svg, rows, choose) {
    const d3 = window.d3;
    const size = 320, inset = 44, edge = size - 14;
    const chart = d3.select(svg).attr("viewBox", `0 0 ${size} ${size}`);
    chart.selectAll("*").remove();
    if (!rows.length) {
      chart.on("click", null);
      return null;
    }

    const left = inset, right = edge, top = size - edge, bottom = size - inset;
    const maxCOP = Math.ceil(Math.max(...rows.map(r => Math.max(r.cop_cat, r.cop_mod)), 2));
    const x = d3.scaleLinear().domain([0, maxCOP]).nice(5).range([left, right]);
    const y = x.copy().range([bottom, top]);
    const position = r => [x(r.cop_cat), y(r.cop_mod)];
    // The upper edge reaches the top of the plotting area before the right edge.
    const max = x.domain()[1];
    chart.append("path").attr("class", "vt-band")
      .attr("d", `M${left} ${bottom}L${x(max / 1.1)} ${top}H${right}V${y(max * 0.9)}Z`);
    chart.append("path").attr("class", "vt-reference")
      .attr("d", `M${left} ${bottom}L${right} ${top}`);
    chart.append("g").attr("transform", `translate(0,${bottom})`).call(d3.axisBottom(x).ticks(5).tickSize(4));
    chart.append("g").attr("transform", `translate(${left},0)`).call(d3.axisLeft(y).ticks(5).tickSize(4));
    chart.append("text").attr("transform", "rotate(-90)").attr("x", -(top + bottom) / 2).attr("y", 12)
      .attr("text-anchor", "middle").text("Model COP");
    chart.append("text").attr("x", (left + right) / 2).attr("y", size - 6)
      .attr("text-anchor", "middle").text("Catalogue COP");
    const points = rows.map(r => ({ row: r, xy: position(r) }));
    chart.selectAll("circle").data(points).join("circle")
      .attr("class", p => group(p.row)).attr("r", 2.65)
      .attr("cx", p => p.xy[0]).attr("cy", p => p.xy[1]);
    const marker = chart.append("circle").attr("class", "vt-cursor").attr("r", 5);
    chart.on("click", event => {
      const [px, py] = d3.pointer(event, svg);
      let nearest = null, distance = 14;
      for (const { row, xy } of points) {
        const d = Math.hypot(px - xy[0], py - xy[1]);
        if (d < distance) { distance = d; nearest = row; }
      }
      if (nearest) choose(nearest);
    });
    return row => {
      marker.attr("visibility", row.usable ? "visible" : "hidden");
      if (row.usable) {
        const [cx, cy] = position(row);
        marker.attr("cx", cx).attr("cy", cy);
      }
    };
  }

  /** Report the actual duty separately when the model could not meet the catalogue rating. */
  function inspect(row) {
    const title = document.createElement("strong");
    title.textContent = row.unit + " · Point " + row.case_id + " · " + row.name;
    const spec = document.createElement("div");
    spec.textContent = [row.manufacturer, family[row.model_class], row.refrigerant, row.nominal_kw + " kW",
      row.rating_standard === "unknown" ? "Standard unspecified" : row.rating_standard].join(" · ");
    const duty = document.createElement("div");
    duty.textContent = label(row.mode) + " at " + row.t_source_c + " °C air / " + row.t_sink_c +
      " °C sink · " + fmt(row.q_pred_kw) + " of " + fmt(row.q_cat_kw) + " kW delivered";
    const score = document.createElement("div");
    if (row.usable) {
      score.textContent = "COP " + fmt(row.cop_cat) + " catalogue · " + fmt(row.cop_mod) + " model · " +
        signed(row.delta_pct) + "% error" + (row.status === "hold" ? " · Not scored" : "");
    } else {
      score.textContent = [row.failure_reason, row.capacity_binding, "No comparable COP"].filter(Boolean).join(" · ");
    }
    get("detail").replaceChildren(title, spec, duty, score);
  }

  /** Keep only one page of buttons in the tab order, marking the active point on the plot. */
  function explorer(rows) {
    let scoped, visible, page, markPoint;
    let direction = 1;
    const body = get("results");
    const unit = get("unit");
    // One representative per catalogue, preferring a point with a comparable COP.
    const bySlug = new Map();
    for (const row of rows) {
      if (!bySlug.get(row.slug)?.usable) bySlug.set(row.slug, row);
    }
    const units = [...bySlug.values()];
    const types = [...get("family").querySelectorAll("input")];
    for (const radio of types) {
      radio.disabled = !units.some(r => radio.value === "all" || r.model_class === radio.value);
    }
    for (const [field, title] of Object.entries(sortFields)) get("sort").add(new Option(title, field));

    /** Redraw a page without replacing a focused button unnecessarily on selection. */
    function showPage() {
      const start = page * pageSize;
      body.replaceChildren();
      for (const row of visible.slice(start, start + pageSize)) {
        const tr = body.insertRow();
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = row.unit;
        button.setAttribute("aria-label", row.unit + ", point " + row.case_id + ", " + row.name +
          ", " + row.t_source_c + " °C air, " + row.t_sink_c + " °C sink");
        button.addEventListener("click", () => choose(row));
        const extra = document.createElement("span");
        extra.textContent = [row.refrigerant, row.mode, row.name].join(" · ");
        tr.insertCell().append(button, extra);
        for (const val of [row.t_source_c + " / " + row.t_sink_c, fmt(row.cop_cat), fmt(row.cop_mod), signed(row.delta_pct)]) {
          tr.insertCell().textContent = val;
        }
        tr.dataset.case = row.slug + "-" + row.case_id;
        tr.addEventListener("click", event => { if (event.target !== button) choose(row); });
      }
      get("page").textContent = (start + 1) + "–" + Math.min(start + pageSize, visible.length) + " of " + visible.length;
      get("prev").disabled = !page;
      get("next").disabled = start + pageSize >= visible.length;
    }

    /** Synchronise a chart or table selection by the original case object. */
    function choose(row) {
      const index = visible.indexOf(row);
      const target = Math.floor(index / pageSize);
      if (page !== target) {
        page = target;
        showPage();
      }
      Array.from(body.rows).forEach((tr, i) => {
        tr.querySelector("button").setAttribute("aria-pressed", String(i === index % pageSize));
      });
      markPoint?.(row);
      inspect(row);
    }

    /** Sort real numbers first in either direction so missing predictions stay last. */
    function sort() {
      const field = get("sort").value;
      get("order").textContent = direction === 1 ? "Ascending" : "Descending";
      visible.sort((a, b) => {
        const x = a[field], y = b[field];
        if (x == null || y == null) return Number(x == null) - Number(y == null);
        return direction * (typeof x === "number" ? x - y : x.localeCompare(y, "en", { numeric: true }));
      });
      page = null;
      if (visible.length) choose(visible[0]);
    }

    /** Update cohort counts, parity and results as one filtered data set. */
    function refresh() {
      let text = get("search").value.toLowerCase().replaceAll("−", "-").replace(/\s+/g, " ");
      for (const [pattern, word] of phrases) text = text.replace(pattern, word);
      const terms = text.match(/\S+/g) || [];
      const current = Object.entries(pointFilters).map(([id, field]) => [field, get(id).value])
        .filter(([, value]) => value !== "all");
      const active = current.length + Number(terms.length > 0);
      get("summary").textContent = "Point filters and search" + (active ? " (" + active + " active)" : "");
      visible = scoped.filter(row => current.every(([field, value]) => String(row[field]) === value) &&
        terms.every(term => Object.hasOwn(keyWords, term) ? keyWords[term](row) : row.search.includes(term)));
      const plotted = visible.filter(r => r.usable);
      const summary = [visible.length + (visible.length === 1 ? " point" : " points")];
      const adopted = count(visible, "adopted"), held = count(visible, "hold");
      if (adopted) summary.push(adopted + " scored");
      if (held) summary.push(held + " shown but not scored");
      const short = count(visible, "capacity_short");
      if (short) summary.push(short + " not evaluated (capacity short)");
      const other = visible.length - plotted.length - short;
      if (other) summary.push(other + " not evaluated (other reasons)");
      get("count").textContent = visible.length
        ? summary.join(" · ")
        : "No operating points match. Open Point filters and search to change or reset the filters.";
      const series = new Set(plotted.map(group));
      for (const key of root.querySelectorAll(".vt-key span")) key.hidden = !series.has(key.className);
      get("plots").hidden = get("guide").hidden = !plotted.length;
      get("list").hidden = get("detail").hidden = !visible.length;
      markPoint = draw(get("parity"), plotted, choose);
      if (!visible.length) {
        body.replaceChildren();
        get("detail").replaceChildren();
      }
      sort();
    }

    /** Reset only the operating conditions for the current catalogue selection. */
    function resetFilters() {
      for (const [id, field] of Object.entries(pointFilters)) filterOptions(id, field, scoped);
      get("search").value = "";
      refresh();
    }

    /** Apply filters in display order. A type change takes priority over incompatible specifications. */
    function selectUnits(requested) {
      const type = types.find(r => !r.disabled && r.value === requested.family) || types[0];
      type.checked = true;
      let matches = units.filter(r => type.value === "all" || r.model_class === type.value);
      const summary = ["Unit filters"];
      for (const [id, field] of Object.entries(unitFilters)) {
        filterOptions(id, field, matches, requested[id]);
        const select = get(id);
        if (select.value === "all") continue;
        matches = matches.filter(r => String(r[field]) === select.value);
        summary.push(select.selectedOptions[0].text.replace(" kW", "\u00a0kW"));
      }
      get("unit-summary").textContent = summary.join(" · ");
      unitOptions(matches, requested.unit);
      const slugs = new Set(matches.map(r => r.slug));
      const next = rows.filter(r => unit.value === "all" ? slugs.has(r.slug) : r.slug === unit.value);
      // Anchor navigation and edits that only change the list keep the current point and conditions.
      if (scoped && next.length === scoped.length && next.every((row, i) => row === scoped[i])) return;
      scoped = next;
      resetFilters();
    }

    /** Read all selection controls so changes and URL presets follow the same path. */
    function selection() {
      const selected = { unit: unit.value, family: types.find(r => r.checked).value };
      for (const id of Object.keys(unitFilters)) selected[id] = get(id).value;
      return selected;
    }

    /** Rebuild the choices and replace only this fragment's selection in browser history. */
    function changeSelection(requested) {
      selectUnits(requested);
      const link = new URL(location.href);
      for (const [id, value] of Object.entries(selection())) {
        if (id !== "unit" && value === "all") link.searchParams.delete(id);
        else link.searchParams.set(id, value);
      }
      history.replaceState(history.state, "", link);
    }

    /** Restore both the candidate list and the unit after the browser restores form controls. */
    function restoreSelection() {
      selectUnits(Object.fromEntries(new URLSearchParams(location.search)));
    }

    window.addEventListener("popstate", () => setTimeout(restoreSelection, 0));
    unit.addEventListener("change", () => changeSelection(selection()));
    for (const id of ["family", ...Object.keys(unitFilters)]) {
      get(id).addEventListener("change", () => {
        const requested = selection();
        // Comparing all units is opt-in for each new set of candidates.
        if (requested.unit === "all") delete requested.unit;
        changeSelection(requested);
      });
    }
    get("clear").addEventListener("click", () => changeSelection(unit.value === "all" ? {} : { unit: unit.value }));
    for (const id of Object.keys(pointFilters)) get(id).addEventListener("change", refresh);
    get("search").addEventListener("input", refresh);
    get("reset").addEventListener("click", resetFilters);
    get("sort").addEventListener("change", sort);
    get("order").addEventListener("click", () => { direction *= -1; sort(); });
    get("prev").addEventListener("click", () => choose(visible[(page - 1) * pageSize]));
    get("next").addEventListener("click", () => choose(visible[(page + 1) * pageSize]));
    restoreSelection();
    root.hidden = false;
    root.closest("section")?.classList.add("vt-ready");
  }

  fetch(url).then(response => {
    if (!response.ok) throw new Error("Validation data unavailable");
    return response.json();
  }).then(data => {
    if (!Array.isArray(data) || !data.length || !window.d3) throw new Error("Missing validation inputs");
    explorer(data.map(readCase));
  }).catch(() => {
    const error = document.getElementById("vt-error");
    error.hidden = false;
    error.textContent = "The interactive results could not load. The parity figure and group results are available below.";
  });
})();
