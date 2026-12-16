/** Linked cycle diagrams and the model architecture map share the same flow order. */
(() => {
  "use strict";
  const root = document.querySelector(".cw-root");
  if (!root || root.dataset.initialized) return;
  root.dataset.initialized = "true";
  const find = selector => root.querySelector(selector);
  const assetDir = new URL("../../widgets/cycle/", document.currentScript.src);
  const points = {
    "1": "Compressor inlet", "2": "Compressor outlet",
    "3": "Valve inlet", "4": "Valve outlet",
    "1s": "Saturated vapour, low P", "2s": "Saturated vapour, high P", "3s": "Saturated liquid",
  };
  const components = {
    compressor: { title: "Compressor", path: ["1", "2"], detail: "Work raises the pressure and enthalpy of the vapour." },
    condenser: { title: "Condenser", path: ["2", "2s", "3s", "3"], detail: "The refrigerant releases heat as it cools, condenses and subcools." },
    valve: { title: "Expansion valve", path: ["3", "4"], detail: "Throttling lowers pressure at constant enthalpy." },
    evaporator: { title: "Evaporator", path: ["4", "1s", "1"], detail: "The refrigerant absorbs heat as it boils and superheats." },
  };

  /** Build HTML with literal text so data and Python snippets always stay inert. */
  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  /** Keep the tab sequence in flow order even where the bottom row reads right to left. */
  function buildLoop() {
    const loop = find(".cw-loop");
    const arrows = ["→", "↓", "←", "↑"];
    Object.entries(components).forEach(([name, { title, path }], index) => {
      const button = element("button", title);
      button.type = "button";
      button.dataset.component = name;
      button.append(element("span", path[0] + " → " + path.at(-1)));
      const arrow = element("span", arrows[index]);
      arrow.setAttribute("aria-hidden", "true");
      loop.append(button, arrow);
    });
  }

  /** Mark a single component in the loop, and in the architecture's boundary controls. */
  function markComponent(name) {
    root.querySelectorAll("button[data-component]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.component === name));
    });
  }

  /** The model map links each boundary or cycle block to its corresponding API. */
  function mountArchitecture() {
    const show = name => {
      markComponent(name);
      root.querySelectorAll("#cy-arch-info > div").forEach(panel => {
        panel.hidden = panel.dataset.panel !== name;
      });
    };
    root.addEventListener("click", event => {
      const button = event.target.closest("button[data-component]");
      if (button) show(button.dataset.component);
    });
    show("compressor");
  }

  buildLoop();
  if (root.id === "cy-arch") {
    mountArchitecture();
    return;
  }

  const primary = find("#cwRef");
  const compare = find("#cwCompare");
  const stage = find("#cwStage");
  const status = find("#cwStatus");
  const point = find("#cwPoint");
  const fields = [
    ["T_source", "Source", "°C", 5],
    ["T_sink", "Sink", "°C", 55],
    ["dT_subcool", "Subcooling", "K", 3],
    ["dT_superheat", "Superheat", "K", 5],
  ];
  const sliders = {};
  const loads = new Map();
  let index;
  let generation = 0;
  let diagram = "ph";
  let selected = "compressor";
  let series = [];

  /** Fetch only local build products. Report failures to the caller for a retry. */
  async function loadJSON(file) {
    const response = await fetch(new URL(file, assetDir), { cache: "no-cache" });
    if (!response.ok) throw new Error("Cycle asset failed to load");
    return response.json();
  }

  /** Coalesce concurrent requests and discard failed promises so Retry can recover. */
  function loadFluid(fluid) {
    if (!loads.has(fluid)) {
      const request = loadJSON(fluid + ".json?v=" + index.grid).then(data => {
        if (data.grid !== index.grid || data.refrigerant !== fluid || !data.saturation?.T || !data.states) {
          throw new Error("Cycle grid mismatch");
        }
        return data;
      }).catch(error => {
        if (loads.get(fluid) === request) loads.delete(fluid);
        throw error;
      });
      loads.set(fluid, request);
    }
    return loads.get(fluid);
  }

  /** Translate grid positions to physical units, also for the coarser build profile. */
  function value(key) {
    return index.params[key][Number(sliders[key]?.value ?? 0)];
  }

  /** Announce each physical value instead of the internal zero-based slider index. */
  function updateValues() {
    for (const [key, , unit] of fields) {
      const text = value(key) + " " + unit;
      sliders[key].setAttribute("aria-valuetext", text);
      find("#cw-value-" + key).textContent = text;
    }
  }

  /** Reuse the controls when a deployment changes the available fluids or axes. */
  function configureGrid() {
    primary.replaceChildren();
    compare.replaceChildren(new Option("None", ""));
    for (const fluid of index.params.refrigerant) {
      for (const select of [primary, compare]) select.add(new Option(fluid, fluid));
    }
    for (const [key] of fields) {
      sliders[key].max = String(index.params[key].length - 1);
      sliders[key].disabled = sliders[key].max === "0";
    }
    find("#cwScope").textContent = "Teaching cycle · " + value("Q_cond") / 1000 +
      " kW condenser duty · Fixed UA " + value("UA_cond") + " W/K (condenser), " +
      value("UA_evap") + " W/K (evaporator). Refrigerant COP excludes auxiliary power.";
  }

  /** Install labelled controls and event handlers once. */
  function buildControls() {
    for (const [key, title, unit] of fields) {
      const field = element("div", undefined, "cw-field");
      const caption = element("div");
      const slider = element("input");
      const label = element("label", title);
      const output = element("span", "", "cw-val");
      slider.type = "range";
      slider.id = "cw-" + key;
      label.htmlFor = slider.id;
      slider.setAttribute("aria-label", title + (unit === "°C" ? " temperature" : ""));
      slider.min = "0";
      slider.addEventListener("input", render);
      output.id = "cw-value-" + key;
      caption.append(label, output);
      field.append(caption, slider);
      find("#cwControls").append(field);
      sliders[key] = slider;
    }
    for (const [name, title] of Object.entries(points)) {
      point.add(new Option(name.replace("s", "′") + " · " + title, name));
    }
    for (const selector of ["#cwControls", "#cwReset", "#cwDiagram"]) find(selector).hidden = false;
    primary.addEventListener("change", changeFluids);
    compare.addEventListener("change", changeFluids);
    find("#cwReset").addEventListener("click", reset);
    find("#cwDiagram").addEventListener("click", event => {
      const button = event.target.closest("button");
      if (button) setDiagram(button.dataset.type);
    });
    point.addEventListener("change", () => selectPoint(point.value));
    find(".cw-loop").addEventListener("click", selectComponent);
    stage.addEventListener("click", event => {
      const hit = event.target.closest("[data-point]");
      if (!hit) return selectComponent(event);
      // The generous touch targets can overlap. Use the nearest marker in this plot.
      let nearest = hit;
      let distance = Infinity;
      for (const marker of hit.closest("svg").querySelectorAll(".cw-marker")) {
        const rect = marker.getBoundingClientRect();
        const d = Math.hypot(event.clientX - rect.x - rect.width / 2, event.clientY - rect.y - rect.height / 2);
        if (d < distance) {
          nearest = marker.parentElement;
          distance = d;
        }
      }
      selectPoint(nearest.dataset.point);
    });
    find("#cwCopy").addEventListener("click", copyCode);
    new ResizeObserver(drawCharts).observe(stage);
  }

  /** Restore a real grid point nearest the requested default, preserving nonuniform axes. */
  function reset() {
    for (const [key, , , initial] of fields) {
      const axis = index.params[key];
      const nearest = axis.reduce((a, b) => Math.abs(b - initial) < Math.abs(a - initial) ? b : a);
      sliders[key].value = String(axis.indexOf(nearest));
    }
    primary.value = "R32";
    compare.value = "";
    point.value = "2";
    selected = "compressor";
    setDiagram("ph");
    changeFluids();
  }

  /** Synchronise the selected axes without changing the operating point. */
  function setDiagram(type) {
    diagram = type;
    root.querySelectorAll("#cwDiagram button").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.type === diagram));
    });
    find(".cw-boundary").hidden = diagram === "ph";
    drawCharts();
  }

  /** A component choice inspects its outlet and emphasizes the entire path through it. */
  function selectComponent(event) {
    const chosen = event.target.closest("[data-component]");
    if (chosen) selectPoint(components[chosen.dataset.component].path.at(-1));
  }

  /** Assign each state to the component that produces it, including saturation crossings. */
  function selectPoint(name) {
    point.value = name;
    selected = Object.keys(components).find(key => components[key].path.slice(1).includes(name));
    inspect();
    drawCharts();
  }

  /** Keep this selection authoritative even when earlier requests resolve out of order. */
  async function changeFluids() {
    const current = ++generation;
    if (compare.value === primary.value) compare.value = "";
    for (const option of compare.options) option.disabled = option.value === primary.value;
    const fluids = [primary.value, compare.value].filter(Boolean);
    series = [];
    stage.replaceChildren();
    find("#cwInspect").hidden = find("#cwCode").hidden = find("#cwRetry").hidden = true;
    updateValues();
    status.textContent = "Loading " + fluids.join(" and ") + "…";
    try {
      const data = await Promise.all(fluids.map(loadFluid));
      if (current !== generation) return;
      series = data.map(asset => ({ asset, fluid: asset.refrigerant }));
      render();
    } catch {
      if (current === generation) showFailure();
    }
  }

  /** Keep the error separate from missing thermodynamic states and never show old results. */
  function showFailure() {
    series = [];
    stage.replaceChildren();
    find("#cwInspect").hidden = find("#cwCode").hidden = true;
    status.textContent = "Could not load cycle data. Check your connection and retry.";
    find("#cwRetry").hidden = false;
  }

  /** Read the exact solver key, without interpolation across missing states or profiles. */
  function render() {
    updateValues();
    if (!series.length) return;
    const missing = [];
    stage.replaceChildren();
    for (const entry of series) {
      const { asset, fluid } = entry;
      const key = index.meta.key_axes.map(axis => axis === "refrigerant"
        ? index.params.refrigerant.indexOf(fluid) : sliders[axis]?.value ?? 0).join("_");
      const packed = asset.states[key];
      entry.state = packed && Object.fromEntries(index.meta.point_order.map((name, i) => [name, packed[i]]));
      if (!entry.state) {
        missing.push(fluid);
        continue;
      }
      const panel = element("div", undefined, "cw-plot");
      const metrics = element("div", undefined, "cw-metrics");
      const { "1": [h1], "2": [h2], "3": [h3] } = entry.state;
      const cop = (h2 - h3) / (h2 - h1);
      const power = value("Q_cond") / 1000 / cop;
      const label = element("span", "COP");
      label.append(element("sub", "ref"), " " + cop.toFixed(2));
      metrics.append(element("strong", fluid), label, element("span", "Compressor " + power.toFixed(2) + " kW"));
      panel.append(metrics);
      stage.append(panel);
      entry.panel = panel;
    }
    status.textContent = missing.length
      ? missing.join(", ") + " unavailable at these settings. Lower the sink temperature or choose another fluid."
      : "";
    find("#cwInspect").hidden = missing.length === series.length;
    find("#cwCode").hidden = false;
    find("#cwCode pre code").textContent = pythonCode();
    find("#cwCopyStatus").textContent = "";
    inspect();
    drawCharts();
  }

  /** Present measured properties in HTML so every state is accessible without hovering. */
  function inspect() {
    markComponent(selected);
    const { title, path, detail } = components[selected];
    find("#cwExplain").textContent = title + " (" + path.join(" → ").replaceAll("s", "′") + "). " + detail;
    const table = element("table");
    table.setAttribute("aria-label", point.selectedOptions[0].textContent);
    const head = table.createTHead().insertRow();
    head.append(element("td"));
    for (const { fluid } of series) {
      const column = element("th", fluid);
      column.scope = "col";
      head.append(column);
    }
    const body = table.createTBody();
    for (const [key, decimals] of [["T", 1], ["P", 1], ["h", 1], ["s", 3]]) {
      const row = body.insertRow();
      const label = element("th", key + " (" + index.meta.units[key] + ")");
      label.scope = "row";
      row.append(label);
      const position = index.meta.value_order.indexOf(key);
      for (const { state } of series) {
        row.insertCell().textContent = state ? state[point.value][position].toFixed(decimals) : "—";
      }
    }
    find("#cwReadout").replaceChildren(table);
  }

  /** Provide a repository-local example using the solver's own display-unit values. */
  function pythonCode() {
    return `from CoolProp.CoolProp import PropsSI
from scripts.data.gen_refrigerant_data import (
    solve_cycle,
)

for ref in ${JSON.stringify(series.map(entry => entry.fluid))}:
    q_cond_w = ${value("Q_cond")}
    states = solve_cycle(
        refrigerant=ref,
        t_source_c=${value("T_source")},
        t_sink_c=${value("T_sink")},
        dt_subcool=${value("dT_subcool")},
        dt_superheat=${value("dT_superheat")},
        q_cond_w=q_cond_w,
        ua_cond=${value("UA_cond")},
        ua_evap=${value("UA_evap")},
        t_crit_k=PropsSI("Tcrit", ref),
        t_min_k=PropsSI("Tmin", ref),
    )
    if states is None:
        print(ref, "unavailable")
        continue
    print(ref, "h, T, P, s")
    names = ${JSON.stringify(index.meta.point_order)}
    for name, row in zip(names, states):
        print(name, row)
    h = [row[0] for row in states]
    h1, h2, h3 = h[1], h[2], h[5]
    cop_ref = (h2 - h3) / (h2 - h1)
    power = q_cond_w / 1000 / cop_ref
    print(f"COP_ref {cop_ref:.2f}")
    print(f"Compressor {power:.2f} kW")`;
  }

  /** Leave the snippet selectable when clipboard access is unavailable. */
  async function copyCode() {
    const code = find("#cwCode pre code");
    try {
      await navigator.clipboard.writeText(code.textContent);
      find("#cwCopyStatus").textContent = "Copied";
    } catch {
      window.getSelection().selectAllChildren(code);
      find("#cwCopyStatus").textContent = "Select and copy the code.";
    }
  }

  /** Create a chart element in the SVG namespace with numeric coordinates in CSS pixels. */
  function svg(parent, tag, attrs, text) {
    const child = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, val] of Object.entries(attrs)) child.setAttribute(name, val);
    if (text !== undefined) child.textContent = text;
    parent.append(child);
    return child;
  }

  /** Pick readable linear intervals for the current pixel width and axis range. */
  function ticks(min, max, count) {
    const step = (max - min) / count;
    const decade = 10 ** Math.floor(Math.log10(step));
    const interval = [1, 2, 2.5, 5, 10].find(n => n * decade >= step) * decade;
    const values = [];
    for (let t = Math.ceil(min / interval); t <= max / interval; t++) {
      values.push(Number((t * interval).toFixed(3)));
    }
    return values;
  }

  /** Sample the tabulated branches for screen resolution while preserving both endpoints. */
  function envelope(saturation, xKey, yKey) {
    const result = [];
    const n = saturation.T.length;
    const step = Math.max(1, Math.floor(n / 600));
    const x = saturation[xKey + "_liq"], vapour = saturation[xKey + "_vap"];
    const y = yKey === "P" ? saturation.p_sat : saturation.T;
    for (let i = 0; i < n - 1; i += step) {
      if (y[i] > (yKey === "P" ? 70 : -40)) result.push([x[i], y[i]]);
    }
    result.push([x.at(-1), y.at(-1)], [vapour.at(-1), y.at(-1)]);
    for (let i = n - 2; i >= 0; i -= step) {
      if (y[i] > (yKey === "P" ? 70 : -40)) result.push([vapour[i], y[i]]);
    }
    return result;
  }

  /** Both charts use identical physical limits, including the selected discharge states. */
  function drawCharts() {
    const valid = series.filter(entry => entry.state);
    if (!valid.length) return;
    const log = diagram === "ph";
    const enthalpy = diagram !== "ts";
    const xKey = enthalpy ? "h" : "s", yKey = log ? "P" : "T";
    const xi = index.meta.value_order.indexOf(xKey), yi = index.meta.value_order.indexOf(yKey);
    const projected = valid.map(({ state, asset, fluid, panel }) => ({
      fluid, panel, dome: envelope(asset.saturation, xKey, yKey),
      coords: Object.fromEntries(Object.entries(state).map(([name, row]) => [name, [row[xi], row[yi]]])),
    }));
    const all = projected.flatMap(item => [...item.dome, ...Object.values(item.coords)]);
    const xs = all.map(xy => xy[0]), ys = all.map(xy => xy[1]);
    const margin = (Math.max(...xs) - Math.min(...xs)) * 0.10;
    const xMin = Math.min(...xs) - margin;
    const xMax = Math.max(...xs) + margin;
    const yMin = log ? 90 : -30;
    const yMax = log ? 8000 : Math.ceil((Math.max(...ys) + 15) / 10) * 10;
    for (const chart of projected) drawPlot(chart, { xMin, xMax, yMin, yMax, log, enthalpy });
  }

  /** Lay out one responsive diagram with an external legend and fully labelled axes. */
  function drawPlot({ fluid, panel, coords, dome }, { xMin, xMax, yMin, yMax, log, enthalpy }) {
    const width = panel.clientWidth;
    if (!width) return;
    const height = Math.round(Math.min(390, Math.max(286, width * 0.62)));
    const left = log ? 42 : 34, right = width - 16, top = 30, bottom = height - 48;
    const scale = log ? Math.log : y => y;
    const px = x => left + (x - xMin) / (xMax - xMin) * (right - left);
    const py = y => bottom - (scale(y) - scale(yMin)) / (scale(yMax) - scale(yMin)) * (bottom - top);
    const path = pairs => pairs.map(([x, y], i) => (i ? "L" : "M") + px(x).toFixed(2) + " " + py(y).toFixed(2)).join("");
    const xTitle = enthalpy ? "Enthalpy (kJ/kg)" : "Entropy (kJ/(kg·K))";
    const yTitle = log ? "Pressure (kPa, log scale)" : "Temperature (°C)";
    panel.querySelector("svg")?.remove();
    const plot = svg(panel, "svg", {
      viewBox: "0 0 " + width + " " + height, role: "img",
      "aria-label": fluid + " cycle. " + yTitle + " versus " + xTitle + ". " + components[selected].title + " selected.",
    });
    const clipId = "cw-clip-" + fluid;
    const clip = svg(svg(plot, "defs", {}), "clipPath", { id: clipId });
    const bounds = { x: left, y: top, width: right - left, height: bottom - top };
    svg(clip, "rect", bounds);
    svg(plot, "text", { class: "cw-axis", x: left, y: 16 }, yTitle);
    svg(plot, "text", { class: "cw-axis", x: (left + right) / 2, y: height - 5, "text-anchor": "middle" }, xTitle);
    for (const x of ticks(xMin, xMax, (right - left) / 48)) {
      svg(plot, "line", { class: "cw-grid", x1: px(x), x2: px(x), y1: top, y2: bottom });
      svg(plot, "text", { x: px(x), y: bottom + 19, "text-anchor": "middle" }, x);
    }
    const yTicks = log ? [100, 200, 500, 1000, 2000, 5000] : ticks(yMin, yMax, (bottom - top) / 28);
    for (const y of yTicks) {
      svg(plot, "line", { class: "cw-grid", x1: left, x2: right, y1: py(y), y2: py(y) });
      svg(plot, "text", { x: left - 5, y: py(y) + 4, "text-anchor": "end" }, y);
    }
    svg(plot, "rect", { ...bounds, class: "cw-grid", fill: "none" });
    const layer = svg(plot, "g", { "clip-path": "url(#" + clipId + ")" });
    svg(layer, "path", { d: path(dome), class: "cw-dome" });
    if (!log) {
      for (const key of ["T_source", "T_sink"]) {
        svg(layer, "line", { x1: left, x2: right, y1: py(value(key)), y2: py(value(key)), class: "cw-reference" });
      }
    }
    for (const [name, component] of Object.entries(components)) {
      const part = svg(layer, "g", { "data-component": name, "data-active": selected === name });
      const d = path(component.path.map(p => coords[p]));
      svg(part, "path", { class: "cw-leg", d });
      svg(part, "path", { class: "cw-target", d });
    }
    // Draw the filled markers above the saturation crossings.
    for (const name of ["1s", "2s", "3s", "1", "2", "3", "4"]) {
      const [x, y] = coords[name];
      const cx = px(x), cy = py(y), main = !name.endsWith("s");
      const group = svg(plot, "g", { "data-point": name });
      if (name === point.value) svg(group, "circle", { cx, cy, class: "cw-halo", r: 9 });
      svg(group, "circle", { cx, cy, r: main ? 5 : 3.5, class: "cw-marker" + (main ? " cw-main" : "") });
      svg(group, "circle", { cx, cy, r: 12, fill: "transparent", cursor: "pointer" });
      if (main) {
        const dx = name === "1" || name === "2" ? 15 : -15;
        svg(group, "text", { x: cx + dx, y: cy + 5, class: "cw-number", "text-anchor": "middle" }, name);
      }
    }
  }

  /** Read metadata before requesting the initially selected refrigerant. */
  async function initialize() {
    const current = ++generation;
    status.textContent = "Loading cycle data…";
    find("#cwRetry").hidden = true;
    try {
      const data = await loadJSON("index.json");
      if (current !== generation) return;
      if (!data.params?.refrigerant?.includes("R32") || !data.meta?.point_order || !data.grid) {
        throw new Error("Incomplete cycle index");
      }
      if (!index) buildControls();
      const sameAxes = index && JSON.stringify(index.params) === JSON.stringify(data.params);
      if (index?.grid !== data.grid) loads.clear();
      index = data;
      if (sameAxes) changeFluids();
      else {
        configureGrid();
        reset();
      }
    } catch {
      if (current === generation) showFailure();
    }
  }
  find("#cwRetry").addEventListener("click", initialize);
  initialize();
})();
