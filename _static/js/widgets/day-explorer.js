/** Link the 24-hour tutorial's minute slider to seven traces from analyze_dynamic. */
(() => {
  "use strict";
  const root = document.querySelector("#day-explorer");
  if (!root) return;
  const url = new URL("../../data/timeseries-24h.json", document.currentScript.src);
  const find = selector => root.querySelector(selector);
  /** A number stays on the line of its unit. */
  const write = (selector, text) => { find(selector).textContent = text.replace(/(\d) /g, "$1\u00a0"); };
  const profile = find("#day-profile");
  const slider = find("#day-minute");
  const stack = find(".day-plot");
  const ns = "http://www.w3.org/2000/svg";
  const tracks = [
    ["draw_lpm", "DHW draw", "L/min", "blue"],
    ["t_amb_c", "Outdoor air", "°C", "muted"],
    ["t_tank_c", "Tank water", "°C", "warm"],
    ["run", "Run fraction", "%", "primary"],
    ["q_heat_kw", "Heat to tank", "kW", "warm"],
    ["p_total_kw", "Electric input", "kW", "primary"],
    ["cop", "System COP", "", "violet"],
  ];

  /** Skip missing values rather than joining the off periods to zero. */
  function path(svg, data, className) {
    const trace = document.createElementNS(ns, "path");
    trace.setAttribute("d", data);
    if (className) trace.setAttribute("class", className);
    svg.append(trace);
  }

  /** Leave headroom for cursor dots. Heat and power share a range. */
  function trace(day, [key, label, unit, color]) {
    const rows = day.series;
    const values = rows.map(r => r[key]).filter(Number.isFinite);
    const low = Math.min(...values, key === "t_tank_c" ? day.lower_c : 0);
    const ceiling = key === "t_tank_c" ? day.upper_c : 0;
    const high = key === "p_total_kw" ? Math.max(...rows.map(r => r.q_heat_kw)) : Math.max(...values, ceiling);
    const y = v => (90 - 80 * (v - low) / (high - low || 1)).toFixed(2);
    const row = document.createElement("div");
    row.className = "day-row";
    row.style.setProperty("--day-trace", "var(--day-" + color + ")");
    const name = document.createElement("span");
    const value = document.createElement("strong");
    name.append(label, value);
    const plot = document.createElement("div");
    plot.className = "day-line";
    plot.setAttribute("aria-hidden", "true");
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 " + slider.max + " 100");
    svg.setAttribute("preserveAspectRatio", "none");
    if (key === "t_tank_c") {
      path(svg, [day.lower_c, day.upper_c].map(v => "M0 " + y(v) + "H" + slider.max).join(""), "day-bounds");
    }
    if (key === "cop") {
      const totals = rows.filter(r => r.cop_running !== null);
      // The dots of a long run touch: the line of the cumulative ratio is drawn over them.
      path(svg, rows.filter(r => r.cop !== null).map(r => "M" + r.t_min + " " + y(r.cop) + "h0.01").join(""), "day-cycle");
      path(svg, totals.map((r, i) => (i ? "L" : "M") + r.t_min + " " + y(r.cop_running)).join(""), "day-running");
    } else {
      path(svg, rows.map((r, i) => (i ? "L" : "M") + i + " " + y(r[key])).join(""));
    }
    const dot = document.createElement("span");
    dot.className = "day-dot";
    plot.append(svg, dot);
    row.append(name, plot);
    stack.append(row);
    return r => {
      const v = r[key];
      dot.hidden = v === null;
      if (!dot.hidden) dot.style.top = y(v) + "%";
      value.textContent = v === null ? "Off" : (key === "run" ? (v * 100).toFixed(1) : v.toFixed(2)) + " " + unit;
      return label + " " + value.textContent;
    };
  }

  /** Bind pointer and keyboard input once, rebuilding only the curves on a profile change. */
  function mount(data) {
    let day, readouts;
    const clock = n => String(n).padStart(2, "0");

    /** The selected time is the start of a one-minute step. */
    function select(minute) {
      slider.value = String(minute);
      const r = day.series[slider.valueAsNumber];
      const time = clock(Math.floor(r.t_min / 60)) + ":" + clock(r.t_min % 60);
      find("#day-time").textContent = time;
      stack.style.setProperty("--minute", 100 * r.t_min / slider.max + "%");
      const description = readouts.map(update => update(r));
      const mode = r.failure ? "Called but off · " + r.failure : r.limit ? "Reduced duty · " + r.limit : r.run ? "Running" : "Off";
      find("#day-limit").textContent = mode.replaceAll("_", " ");
      find("#day-cumulative").textContent = "Cumulative COP " + (r.cop_running?.toFixed(2) ?? "—");
      write("#day-demand", "DHW " + r.q_demand_kw.toFixed(2) + " kW requested · " + r.q_unmet_kw.toFixed(2) + " kW unmet");
      const diagnostics = Array.from(find(".day-current").children, item => item.textContent);
      slider.setAttribute("aria-valuetext", [time, ...description, ...diagnostics].join(", "));
    }

    /** Keep the cursor at the same minute when the user changes the day. */
    function changeDay() {
      day = profile.value === "heavy" ? data.heavy : data;
      const total = day.totals;
      write("#day-settings", day.refrigerant + " · Initial tank " + day.initial_c + " °C · Limits " +
        day.lower_c.toFixed(0) + "–" + day.upper_c.toFixed(0) + " °C");
      write("#day-energy", total.Q_ref_tank_kWh.toFixed(2) + " kWh heat · " +
        total.E_tot_kWh.toFixed(2) + " kWh electric · COP " + total.cop_sys_day.toFixed(2));
      const counts = [day.starts + " starts", day.limited_min.toFixed(0) + " min at reduced duty",
        day.off_steps + " min called but off", day.unmet_kwh.toFixed(2) + " kWh unmet"];
      write("#day-diagnostics", counts.map(count => count.replaceAll(" ", "\u00a0")).join(" · "));
      stack.replaceChildren();
      readouts = tracks.map(track => trace(day, track));
      select(slider.valueAsNumber);
    }

    /** Resolve a plot gesture to the nearest sampled minute and let vertical touch gestures scroll. */
    function point(event) {
      const rect = find(".day-line").getBoundingClientRect();
      select(Math.round((event.clientX - rect.left) * slider.max / rect.width));
    }

    profile.addEventListener("change", changeDay);
    slider.addEventListener("input", () => select(slider.valueAsNumber));
    find("#day-jump").addEventListener("click", () => {
      const starts = day.series.filter((r, i, rows) => r.run && !rows[i - 1]?.run);
      const next = starts.find(r => r.t_min > slider.valueAsNumber) ?? starts[0];
      if (next) select(next.t_min);
    });
    stack.addEventListener("pointerdown", event => {
      if (!event.target.closest(".day-line")) return;
      stack.setPointerCapture(event.pointerId);
      point(event);
    });
    stack.addEventListener("pointermove", event => {
      if (stack.hasPointerCapture(event.pointerId)) point(event);
    });
    changeDay();
    root.hidden = false;
    root.parentElement.classList.add("day-ready");
  }

  fetch(url).then(response => {
    if (!response.ok) throw new Error("Unable to load daily data");
    return response.json();
  }).then(data => {
    for (const day of [data, data.heavy]) {
      if (day.step_min !== 1 || day.series.length !== 1440 || !day.series.every((r, i) =>
        r.t_min === i && tracks.every(([key]) => Number.isFinite(r[key]) || (key === "cop" && r[key] === null)))) {
        throw new Error("Incomplete day");
      }
    }
    mount(data);
  }).catch(() => {
    const error = document.querySelector("#day-error");
    error.hidden = false;
    error.textContent = "Minute data unavailable. The plot below shows the 100 L day.";
  });
})();
