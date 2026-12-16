/** Explore catalogue cases from the parity harness without combining their scores. */
(() => {
  "use strict";
  const root = document.getElementById("validation-table-mount");
  if (!root) return;
  const url = new URL("../../data/validation-points.json", document.currentScript.src);
  const get = id => root.querySelector("#vt-" + id);
  const pageSize = 6;
  const family = { ASHPB: "Air-to-water", ASHP: "Air-to-air" };
  const status = { adopted: "Adopted", hold: "Held", capacity_short: "Capacity short" };
  const filters = {
    family: "model_class", status: "cohort", manufacturer: "manufacturer", refrigerant: "refrigerant",
    capacity: "nominal_kw", mode: "mode", source: "t_source_c",
  };
  const sortFields = {
    unit: "Unit", t_source_c: "Source air", t_sink_c: "Sink", nominal_kw: "Rated kW",
    q_cat_kw: "Duty", cop_cat: "Catalogue COP", cop_mod: "Model COP", delta_pct: "Error",
  };
  const fmt = x => x == null ? "—" : x.toFixed(2);
  const signed = x => x == null ? "—" : (x > 0 ? "+" : "") + x.toFixed(1);
  const label = x => x.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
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
    const name = status[cohort] || label(cohort);
    const search = [row.unit, row.manufacturer, row.refrigerant, row.mode, row.nominal_kw, row.rating_standard,
      family[row.model_class], row.t_source_c, row.t_sink_c, row.q_cat_kw, row.failure_reason,
      row.capacity_binding, name].join(" ").toLowerCase();
    return { ...row, cohort, name, search };
  }

  /** Populate the catalogue list and default to one adopted air-to-water unit. */
  function unitOptions(rows) {
    const select = get("unit");
    const units = new Map(rows.map(r => [r.slug, r.unit.startsWith(r.manufacturer + " ")
      ? r.unit : r.manufacturer + " " + r.unit]));
    select.add(new Option("All units", "all"));
    for (const [slug, title] of [...units].sort((a, b) => a[1].localeCompare(b[1], "en"))) {
      select.add(new Option(title, slug));
    }
    const first = rows.find(r => r.model_class === "ASHPB" && r.cohort === "adopted") ||
      rows.find(r => r.cohort === "adopted") || rows.find(r => r.usable) || rows[0];
    return first.slug;
  }

  /** Offer only values in this catalogue, keeping exact temperatures such as 46.1 °C. */
  function filterOptions(rows) {
    for (const [id, field] of Object.entries(filters)) {
      const select = get(id);
      const values = [...new Set(rows.map(r => r[field]))].sort((a, b) =>
        typeof a === "number" ? a - b : a.localeCompare(b));
      select.closest("label").hidden = values.length < 2;
      select.replaceChildren(new Option("All", "all"));
      for (const value of values) {
        const unit = id === "capacity" ? " kW" : id === "source" ? " °C" : "";
        select.add(new Option(family[value] || status[value] || label(String(value)) + unit, value));
      }
    }
  }

  /** Draw equal-domain parity or signed residuals. Only comparable COP pairs have coordinates. */
  function draw(svg, rows, residual, choose) {
    const d3 = window.d3;
    const chart = d3.select(svg).attr("viewBox", "0 0 300 228");
    chart.selectAll("*").remove();
    const left = 40, right = 286, top = 25, bottom = 188;
    const maxCOP = Math.ceil(Math.max(...rows.map(r => Math.max(r.cop_cat, r.cop_mod)), 2));
    const extentX = residual ? d3.extent(rows, r => r.t_source_c) : [0, maxCOP];
    const extentY = residual
      ? [Math.min(-12, ...rows.map(r => r.delta_pct)), Math.max(12, ...rows.map(r => r.delta_pct))]
      : [0, maxCOP];
    if (extentX[0] === extentX[1]) {
      extentX[0] -= 2;
      extentX[1] += 2;
    }
    const x = d3.scaleLinear().domain(extentX).nice(5).range([left, right]);
    const y = d3.scaleLinear().domain(extentY).nice(5).range([bottom, top]);
    const position = r => [x(residual ? r.t_source_c : r.cop_cat), y(residual ? r.delta_pct : r.cop_mod)];
    const band = chart.append("path").attr("class", "vt-band");
    const line = chart.append("path").attr("class", "vt-reference");
    if (residual) {
      band.attr("d", "M" + left + " " + y(10) + "H" + right + "V" + y(-10) + "H" + left + "Z");
      line.attr("d", "M" + left + " " + y(0) + "H" + right);
    } else {
      const max = x.domain()[1];
      band.attr("d", "M" + left + " " + bottom + "L" + x(max / 1.1) + " " + top +
        "H" + right + "V" + y(max * 0.9) + "Z");
      line.attr("d", "M" + left + " " + bottom + "L" + right + " " + top);
    }
    chart.append("g").attr("transform", "translate(0," + bottom + ")").call(d3.axisBottom(x).ticks(5).tickSize(4));
    chart.append("g").attr("transform", "translate(" + left + ",0)").call(d3.axisLeft(y).ticks(5).tickSize(4));
    chart.append("text").attr("x", left).attr("y", 14).text(residual ? "COP error (%)" : "Model COP");
    chart.append("text").attr("x", (left + right) / 2).attr("y", 224)
      .attr("text-anchor", "middle").text(residual ? "Source air (°C)" : "Catalogue COP");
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
        signed(row.delta_pct) + "% error" + (row.status === "hold" ? " · Excluded from scores" : "");
    } else {
      score.textContent = [row.failure_reason, row.capacity_binding, "No comparable COP"].filter(Boolean).join(" · ");
    }
    get("detail").replaceChildren(title, spec, duty, score);
  }

  /** Keep only one page of buttons in the tab order, with the active point visible in both plots. */
  function explorer(rows) {
    let activeUnit, scoped, visible, page, cursors;
    let direction = 1;
    const body = get("results");
    const unit = get("unit");
    const defaultUnit = unitOptions(rows);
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
      cursors.forEach(update => update(row));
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

    /** Update cohort counts, paired plots and results as one filtered data set. */
    function refresh() {
      const terms = get("search").value.toLowerCase().replaceAll("−", "-").match(/\S+/g) || [];
      const current = Object.entries(filters).map(([id, field]) => [field, get(id).value])
        .filter(([, value]) => value !== "all");
      const active = current.length + Number(terms.length > 0);
      get("summary").textContent = "Filters and search" + (active ? " (" + active + " active)" : "");
      visible = scoped.filter(row => current.every(([field, value]) => String(row[field]) === value) &&
        terms.every(term => row.search.includes(term)));
      const plotted = visible.filter(r => r.usable);
      const summary = [visible.length + (visible.length === 1 ? " point" : " points")];
      const adopted = count(visible, "adopted"), held = count(visible, "hold");
      if (adopted) summary.push(adopted + " adopted");
      if (held) summary.push(held + " held");
      const short = count(visible, "capacity_short");
      if (short) summary.push(short + " short");
      const other = visible.length - plotted.length - short;
      if (other) summary.push(other + " other unevaluated");
      get("count").textContent = visible.length
        ? summary.join(" · ")
        : "No operating points match. Open Filters and search to change or reset the filters.";
      const series = new Set(plotted.map(group));
      for (const key of root.querySelectorAll(".vt-key span")) key.hidden = !series.has(key.className);
      get("plots").hidden = !plotted.length;
      get("list").hidden = get("detail").hidden = !visible.length;
      cursors = plotted.length ? [draw(get("parity"), plotted, false, choose), draw(get("residual"), plotted, true, choose)] : [];
      if (!plotted.length) {
        for (const id of ["parity", "residual"]) {
          const svg = get(id);
          window.d3.select(svg).on("click", null);
          svg.replaceChildren();
        }
      }
      if (!visible.length) {
        body.replaceChildren();
        get("detail").replaceChildren();
      }
      sort();
    }

    /** Clear incompatible filters on catalogue changes and reset without widening the chosen scope. */
    function resetFilters() {
      activeUnit = unit.value;
      scoped = activeUnit === "all" ? rows : rows.filter(r => r.slug === activeUnit);
      filterOptions(scoped);
      get("search").value = "";
      refresh();
    }

    /** Restore the catalogue on history traversal without clearing filters on same-unit anchor jumps. */
    function restoreUnit() {
      unit.value = new URLSearchParams(location.search).get("unit") || defaultUnit;
      if (!unit.value) unit.value = defaultUnit;
      if (activeUnit !== unit.value) resetFilters();
    }

    // Browsers can restore form values after dispatching popstate.
    window.addEventListener("popstate", () => setTimeout(restoreUnit, 0));
    unit.addEventListener("change", () => {
      resetFilters();
      const link = new URL(location.href);
      link.searchParams.set("unit", unit.value);
      history.replaceState(history.state, "", link);
    });
    for (const id of Object.keys(filters)) get(id).addEventListener("change", refresh);
    get("search").addEventListener("input", refresh);
    get("reset").addEventListener("click", resetFilters);
    get("sort").addEventListener("change", sort);
    get("order").addEventListener("click", () => { direction *= -1; sort(); });
    get("prev").addEventListener("click", () => choose(visible[(page - 1) * pageSize]));
    get("next").addEventListener("click", () => choose(visible[(page + 1) * pageSize]));
    for (const button of root.querySelectorAll("[data-plot]")) {
      button.addEventListener("click", () => {
        get("plots").dataset.current = button.dataset.plot;
        root.querySelectorAll("[data-plot]").forEach(b => b.setAttribute("aria-pressed", String(b === button)));
      });
    }
    restoreUnit();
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
