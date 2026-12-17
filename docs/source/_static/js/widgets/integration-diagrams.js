/** Responsive maps of TMHP's native, EnergyPlus and FMI integration boundaries. */
(() => {
  "use strict";

  /** Use explicit text nodes for technical labels so they reflow with the content column. */
  function node(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    return el;
  }

  /** Give each diagram its own named region, with controls scoped to this instance. */
  function heading(el, title) {
    el.setAttribute("role", "region");
    el.setAttribute("aria-label", title);
    el.append(node("strong", "tid-title", title));
  }

  /** Connect adjacent stages, independently of the controls that select them. */
  function connector() {
    const arrow = node("span", "tid-link", "→");
    arrow.setAttribute("aria-hidden", "true");
    return arrow;
  }

  /** Keep technical names separate from what each participant sends or receives. */
  function block(title, description, tag = "div") {
    const box = node(tag, "tid-block");
    if (tag === "button") box.type = "button";
    box.append(node("span", "tid-name", title), node("span", "tid-desc", description));
    return box;
  }

  /** Connect three stages on one row or in one vertical path when the column narrows. */
  function path(boxes) {
    const row = node("div", "tid-path");
    boxes.forEach((box, i) => {
      if (i) row.append(connector());
      row.append(box);
    });
    return row;
  }

  /** Keep identifiers intact except at the prefix boundary on narrow screens. */
  function stage(role, lines) {
    const box = node("div", "tid-stage tid-" + role);
    for (const text of lines) {
      const label = node("span", text.includes("_") || text.endsWith("()") ? "tid-code" : "", text);
      if (text.startsWith("analyze_")) label.replaceChildren("analyze_", node("wbr"), text.slice(8));
      box.append(label);
    }
    return box;
  }

  /** Trace the actual grid after reflow, transposing both axes for vertical lanes. */
  function connectPaths(map, rows, core, returns) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("aria-hidden", "true");
    svg.classList.add("tid-wires");
    map.append(svg);

    /** Use local coordinates along and across the flow so the elbow radius stays constant. */
    function draw() {
      const bounds = map.getBoundingClientRect();
      const vertical = getComputedStyle(map).flexDirection === "column";
      const extent = element => {
        const rect = element.getBoundingClientRect();
        const x = rect.left - bounds.left, y = rect.top - bounds.top;
        return vertical ? { start: y, end: y + rect.height, center: x + rect.width / 2 }
          : { start: x, end: x + rect.width, center: y + rect.height / 2 };
      };
      const point = (along, across) => vertical ? `${across} ${along}` : `${along} ${across}`;
      const path = (className, d) => {
        const line = document.createElementNS(svg.namespaceURI, "path");
        line.setAttribute("class", className);
        line.setAttribute("d", d);
        return line;
      };
      const arrow = (from, to) => {
        const x = to.start, y = to.center;
        return path("tid-arrow", `M${point(from, y)} L${point(x - 7, y)}
          M${point(x - 7, y - 3.5)} L${point(x, y)} L${point(x - 7, y + 3.5)} Z`);
      };
      const target = extent(core);
      const wires = [];
      const bus = (extent(rows[0].lastElementChild).end + target.start) / 2;
      for (const row of rows) {
        const [host, inputs, api] = [...row.children].map(extent);
        const y = api.center;
        const radius = Math.sign(target.center - y) * 9;
        let d = `M${point(api.end, y)} L${point(bus, y)}`;
        if (Math.abs(y - target.center) > 1) {
          d = `M${point(api.end, y)} L${point(bus - 9, y)}
            Q${point(bus, y)} ${point(bus, y + radius)} L${point(bus, target.center)}`;
        }
        const branch = document.createElementNS(svg.namespaceURI, "g");
        branch.dataset.route = row.dataset.lane;
        branch.classList.toggle("tid-active", row.classList.contains("tid-active"));
        branch.append(arrow(host.end, inputs), arrow(inputs.end, api), path("tid-branch", d));
        wires.push(branch);
      }
      const entry = arrow(bus, target);
      entry.classList.add("tid-entry");
      const junction = document.createElementNS(svg.namespaceURI, "circle");
      junction.setAttribute("cx", vertical ? target.center : bus);
      junction.setAttribute("cy", vertical ? bus : target.center);
      junction.setAttribute("r", 3);
      svg.replaceChildren(...wires, entry, junction, arrow(target.end, extent(returns)));
    }
    const observer = new ResizeObserver(draw);
    observer.observe(map);
    rows.forEach(row => observer.observe(row));
    observer.observe(core);
  }

  /** Preserve all three paths while following one host through the shared cycle. */
  function hero(el) {
    el.setAttribute("role", "region");
    el.setAttribute("aria-label", "TMHP integration paths");
    const lanes = {
      py: {
        host: ["Python", "Runs the study"],
        inputs: ["Operating point", "or schedule"],
        api: ["analyze_steady()", "analyze_dynamic()"],
        solver: ["Native models", "Steady or dynamic"],
        outputs: ["State points", "Time series"],
      },
      ep: {
        host: ["EnergyPlus", "Owns the tank"],
        inputs: ["T_in, mdot, cp", "load, T0, RH_out"],
        api: ["analyze_steady()", "ASHPB plugin"],
        solver: ["ASHPB", "Steady solve"],
        outputs: ["Outlet temp.", "Mass flow", "Electricity"],
      },
      fm: {
        host: ["FMI master", "Schedules steps"],
        inputs: ["T0, RH_out", "dhw_draw, T_sup_w"],
        api: ["step()", "FMU owns the tank"],
        solver: ["ASHPB", "Dynamic step"],
        outputs: ["E_tot", "Q_ref_tank", "T_tank_w"],
      },
    };
    const controls = node("div", "tid-ctl");
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", "Highlight an integration path");
    const map = node("div", "tid-map");
    const rows = node("div", "tid-lanes");
    for (const [id, data] of Object.entries(lanes)) {
      const lane = node("div", "tid-lane");
      lane.dataset.lane = id;
      lane.append(stage("host", data.host), stage("input", data.inputs), stage("api", data.api));
      rows.append(lane);
    }
    const shared = node("div", "tid-package");
    const overview = {
      solver: ["Native models", "ASHPB adapters"],
      outputs: ["Study results", "Plant response", "Step results"],
    };
    const core = stage("core", ["TMHP cycle core", ...overview.solver]);
    const returns = stage("returns", ["Returns", ...overview.outputs]);
    returns.setAttribute("role", "status");
    shared.append(core, returns);
    map.append(rows, shared);
    el.append(controls, map);
    connectPaths(map, [...rows.children], core, returns);
    for (const [id, data] of Object.entries({ all: overview, ...lanes })) {
      const control = node("button", "", data.host?.[0] ?? "All paths");
      control.type = "button";
      control.dataset.lane = id;
      control.setAttribute("aria-pressed", String(id === "all"));
      control.addEventListener("click", () => {
        for (const item of controls.children) item.setAttribute("aria-pressed", String(item === control));
        map.classList.toggle("tid-focused", id !== "all");
        for (const row of rows.children) row.classList.toggle("tid-active", row.dataset.lane === id);
        for (const wire of map.querySelectorAll("[data-route]")) wire.classList.toggle("tid-active", wire.dataset.route === id);
        core.replaceChildren(...stage("core", ["TMHP cycle core", ...data.solver]).childNodes);
        // Repeat the full method where the narrow API columns break at the underscore.
        for (const method of data.api ?? []) {
          if (method.startsWith("analyze_")) core.append(node("span", "tid-method tid-code", method));
        }
        returns.replaceChildren(...stage("returns", ["Returns", ...data.outputs]).childNodes);
      });
      controls.append(control);
    }
  }

  /** Selecting an actor explains what crosses that boundary while retaining the whole route. */
  function example(el, title, stages) {
    heading(el, title);
    const note = node("div", "tid-detail");
    note.setAttribute("aria-live", "polite");
    const buttons = stages.map(([name, desc]) => block(name, desc, "button"));
    const choose = index => {
      buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(i === index)));
      note.textContent = stages[index][2];
    };
    buttons.forEach((button, i) => button.addEventListener("click", () => choose(i)));
    el.append(path(buttons), note);
    choose(1);
  }

  /** Overlay the notes in one grid cell, reserving room for the longest translation or value. */
  function notes(container, descriptions) {
    container.classList.add("tid-notes");
    container.setAttribute("role", "status");
    container.setAttribute("aria-atomic", "true");
    const entries = descriptions.map(([title, text]) => {
      const entry = node("div");
      entry.append(node("strong", "", title), " ", text);
      container.append(entry);
      return entry;
    });
    return index => entries.forEach((entry, i) => entry.setAttribute("aria-hidden", String(i !== index)));
  }

  /** Use the published table for both the bar heights and the power readout. */
  function epExample(el) {
    const table = document.querySelector("table.ep-point-data");
    if (!table?.tBodies.length) return;
    const data = Array.from(table.tBodies[0].rows, row => Array.from(row.cells, cell => cell.textContent.trim()));
    if (data.length !== 4 || data.some(row => row.length !== 5 || !row[0] ||
      row.slice(1).some(value => !Number.isFinite(Number(value)) || Number(value) <= 0))) return;

    el.setAttribute("role", "region");
    el.setAttribute("aria-label", "EnergyPlus plant connection and refrigerant comparison");
    const panels = node("div", "tid-point");
    const plant = node("div", "tid-panel");
    const plot = node("div", "tid-panel");
    heading(plant, "EnergyPlus · fixed inputs");
    heading(plot, "System COP · one operating point");
    const flow = node("div", "tid-plant");
    const bars = node("div", "tid-bars");
    const detail = node("div", "tid-detail");
    const descriptions = [
      ["Building loads.", "EnergyPlus uses the same weather file, building envelope and schedules to determine the heat demand."],
      ["Plant loop.", "EnergyPlus supplies the load and inlet conditions. The plugin sets outlet temperature and flow, and reports electricity including the fan."],
      ["TMHP heat pump.", "Set TMHP_ASHPB_REF before each run to change the refrigerant. Select a bar to inspect compressor and outdoor fan power."],
    ];
    const buttons = [];
    for (const [topic, role, title, subtitle] of [
      ["building", "host", "Building loads", "Schedules"],
      ["loop", "host", "Plant loop", "Storage tank"],
      ["plugin", "core", "TMHP", "Heat pump"],
    ]) {
      const button = node("button", "tid-stage tid-" + role);
      button.type = "button";
      button.dataset.topic = topic;
      button.append(node("span", "", title), node("span", "", subtitle));
      flow.append(button);
      buttons.push(button);
    }
    // Two equal tracks with a 16px gap. Only the height of the wire scales with the tracks.
    const wires = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    wires.setAttribute("viewBox", "0 0 40 144");
    wires.setAttribute("preserveAspectRatio", "none");
    wires.setAttribute("aria-hidden", "true");
    wires.innerHTML = `<path fill="none" stroke="currentColor" stroke-width="1.4"
      d="M0 32 H12 Q20 32 20 40 V64 Q20 72 28 72 H34 M0 112 H12 Q20 112 20 104 V80 Q20 72 28 72"/>
      <path fill="currentColor" d="M33 68 L40 72 L33 76 Z"/>`;
    flow.append(wires);

    const maximum = Math.max(...data.map(row => Number(row[4])));
    for (const [ref, compressor, fan, total, cop] of data) {
      const button = node("button", "tid-bar");
      button.type = "button";
      button.dataset.ref = ref;
      button.setAttribute("aria-label", `${ref}, system COP ${cop}, ${total} W including the outdoor fan`);
      const bar = node("span", "tid-column");
      bar.style.height = (100 * Number(cop) / maximum) + "%";
      bar.append(node("span", "", cop));
      button.append(bar, node("span", "tid-ref", ref));
      bars.append(button);
      buttons.push(button);
      descriptions.push([`${ref} · System COP ${cop}.`, `System power is ${total} W, including ${compressor} W for the compressor and ${fan} W for the outdoor fan.`]);
    }
    const show = notes(detail, descriptions);
    const select = index => {
      buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(i === index)));
      show(index);
    };
    buttons.forEach((button, index) => button.addEventListener("click", () => select(index)));
    select(2);
    plant.append(flow);
    plot.append(bars);
    panels.append(plant, plot);
    el.append(panels, detail);
    (table.closest(".table-wrapper") || table).hidden = true;
  }

  /** Keep the FMU's scalar inputs distinct from equipment parameters fixed at startup. */
  function fmuExample(el) {
    example(el, "One co-simulation interval", [
      ["FMI master", "Weather and DHW draw", "The master supplies outdoor temperature, humidity, domestic hot-water draw and mains water temperature for the interval."],
      ["Boiler FMU", "Tank and cycle state", "The FMU advances the air-source boiler with step(). It keeps the new tank state for the next interval."],
      ["Host model", "Power, heat and diagnostics", "The host reads average power and heat rates, the final tank temperature and the step diagnostics before scheduling the next exchange."],
    ]);
  }

  /** Compare the adapter contracts and name the common model underneath both. */
  function fmiCompare(el) {
    heading(el, "Two FMI adapters, one boiler model");
    const versions = node("div", "tid-versions");
    for (const [version, tool, scalar, result] of [
      ["FMI 2.0", "pythonfmu", "Real", "bool"],
      ["FMI 3.0", "pythonfmu3", "Float64", "Fmi3StepResult"],
    ]) {
      const adapter = block(version, tool);
      adapter.append(node("span", "tid-attr", "Numeric type"), node("span", "tid-code", scalar),
        node("span", "tid-attr", "do_step result"), node("span", "tid-code", result));
      versions.append(adapter);
    }
    el.append(versions, block("AirSourceHeatPumpBoiler.step()", "Both adapters pass the same inputs and preserve tank state between calls."));
  }

  /** Run one finite sequence. Manual navigation, leaving the page and hiding the tab pause it. */
  function sequence(el, title, actors, steps, lifelines) {
    heading(el, title);
    const toolbar = node("div", "tid-ctl");
    toolbar.setAttribute("role", "group");
    toolbar.setAttribute("aria-label", "Sequence controls");
    const actions = {};
    for (const [key, label] of Object.entries({ play: "Play", back: "Back", step: "Step", reset: "Reset" })) {
      const button = node("button", "", label);
      button.type = "button";
      button.dataset.act = key;
      actions[key] = button;
      toolbar.append(button);
    }
    const hint = node("span", "tid-hint");
    toolbar.append(hint);
    const participants = actors.map((name, i) => lifelines
      ? stage(lifelines[i][0], [name, lifelines[i][1]])
      : node("span", "tid-actor", name));
    const route = lifelines ? node("div", "tid-heads") : path(participants);
    if (lifelines) route.append(...participants);
    route.setAttribute("aria-hidden", "true");
    route.classList.add("tid-route");
    const detail = node("div", "tid-detail");
    detail.setAttribute("role", "status");
    detail.setAttribute("aria-atomic", "true");
    const list = node("div", "tid-steps");
    const overview = "Choose a step to inspect the exchange, or play the sequence from the beginning.";
    const exchange = (from, to) => actors[from] + (from === to ? "" : " to " + actors[to]);
    const showNote = lifelines && notes(detail, [
      ["Plant solver.", "EnergyPlus advances the loop and tank. Follow each exchange to see how the plugin returns a steady heat pump response."],
      ...steps.map(([from, to, , , text], i) => [`Step ${i + 1} · ${exchange(from, to)}.`, text]),
    ]);
    let current = -1;
    let timer = null;

    /** Announce step changes and show the sender and receiver on the route. */
    function render() {
      const step = steps[current];
      const position = step ? "Step " + (current + 1) + " of " + steps.length : steps.length + " steps";
      hint.textContent = position;
      actions.play.textContent = timer === null ? "Play" : "Pause";
      actions.play.setAttribute("aria-pressed", String(timer !== null));
      actions.back.disabled = current < 0;
      actions.step.disabled = current === steps.length - 1;
      for (const [i, button] of [...list.children].entries()) {
        if (current === i) button.setAttribute("aria-current", "step");
        else button.removeAttribute("aria-current");
      }
      participants.forEach((actor, i) => {
        actor.classList.toggle("tid-active", !!step && (step[0] === i || step[1] === i));
      });
      if (showNote) {
        showNote(current + 1);
        return;
      }
      route.querySelectorAll(".tid-link").forEach((link, i) => {
        const active = step && Math.min(step[0], step[1]) === i && step[0] !== step[1];
        link.textContent = active && step[0] > step[1] ? "←" : "→";
        link.classList.toggle("tid-active", !!active);
        link.classList.toggle("tid-inactive", !!step && !active);
      });
      if (step) {
        const [from, to, label, , explanation] = step;
        detail.replaceChildren(node("strong", "", position + " · " + exchange(from, to)), node("span", "", label + ". " + explanation));
      } else {
        detail.textContent = overview;
      }
    }

    /** Clear playback before user navigation, including a reset to the overview. */
    function pause() {
      if (timer !== null) clearInterval(timer);
      timer = null;
    }

    /** Select an existing exchange or the overview, without wrapping at the boundaries. */
    function select(i) {
      pause();
      current = i;
      render();
    }

    /** Keep the final step visible until the reader resets or replays the sequence. */
    function advance() {
      current++;
      if (current === steps.length - 1) pause();
      render();
    }

    steps.forEach(([from, to, label, message], i) => {
      const button = node("button", "tid-msg");
      button.type = "button";
      button.append(node("span", "tid-no", String(i + 1)), node("span", "tid-name", label), node("span", "tid-code", message));
      if (lifelines) {
        button.setAttribute("aria-label", `${i + 1}. ${exchange(from, to)}. ${label}. ${message}`);
        button.dataset.direction = from === to ? "self" : from < to ? "right" : "left";
        button.style.setProperty("--tid-source", from + 2);
        button.style.setProperty("--tid-track", Math.min(from, to) + 2);
        button.append(node("span", "tid-signal"));
      }
      button.addEventListener("click", () => select(i));
      list.append(button);
    });
    actions.step.addEventListener("click", () => select(current + 1));
    actions.back.addEventListener("click", () => select(current - 1));
    actions.reset.addEventListener("click", () => select(-1));
    actions.play.addEventListener("click", () => {
      if (timer !== null) {
        select(current);
        return;
      }
      if (current === steps.length - 1) current = -1;
      timer = setInterval(advance, 4500);
      advance();
    });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && timer !== null) select(current);
    });
    window.addEventListener("pagehide", () => select(current));
    if (lifelines) {
      const trace = node("div", "tid-trace");
      for (let i = 0; i < actors.length; i++) trace.append(node("span", "tid-lifeline"));
      trace.append(list);
      el.append(toolbar, route, trace, detail);
    } else el.append(toolbar, route, detail, list);
    render();
  }

  /** Describe a valid step common to the two FMI Co-Simulation adapters. */
  function fmuSequence(el) {
    sequence(el, "FMU communication step", ["FMI master", "FMU adapter", "TMHP"], [
      [0, 1, "Set inputs", "T0, RH_out, dhw_draw, T_sup_w", "The master sets outdoor conditions, water draw and supply temperature."],
      [0, 1, "Request a step", "do_step(t, dt)", "The adapter checks time, step size and inputs before advancing."],
      [1, 2, "Advance the boiler", "step(state, inputs, dt)", "The adapter maps the draw to dV_mix_w_out and supplies the previous state."],
      [2, 1, "Return the result", "new_state, res", "The model returns the next tank state and results for this interval."],
      [1, 1, "Store state", "DynamicState", "The adapter retains the new state and replaces nonfinite numeric outputs with zero."],
      [1, 0, "Read outputs", "E_tot, Q_ref_tank, T_tank_w", "The master reads heat and power, tank temperature and diagnostics including converged and failure_reason."],
    ]);
  }

  /** Trace a heating dispatch through the actual actuator and electricity boundaries. */
  function epSequence(el) {
    sequence(el, "EnergyPlus heating call", ["EnergyPlus", "Plugin", "TMHP"], [
      [0, 1, "Inputs", "T_in, mdot, cp, load, T0, RH_out", "The plugin reads the loop and weather inputs, converting outdoor humidity from percent to a fraction."],
      [1, 2, "Cycle solve", "analyze_steady()", "The plugin solves the requested duty up to nominal capacity. Repeated rounded inputs reuse a stored result."],
      [2, 1, "Results", "Q_ref_tank, E_tot, failure_reason", "TMHP supplies the heating rate, system power and diagnostics for the requested conditions."],
      [1, 1, "Scaling", "E_tot × q_loop / Q_cycle", "The plugin scales power to the heat delivered within the load and outlet limits. Below minimum duty, both heat and power are zero."],
      [1, 0, "Actuators", "T_out, mdot", "The plugin sets water flow and raises the inlet temperature by the delivered heat rate divided by mass flow and specific heat."],
      [1, 0, "Electricity", "tmhp_E_cmp_J, tmhp_E_cmp_W", "Despite their historical names, these variables record system energy in joules and optional power in watts. Both include the outdoor fan."],
    ], [["host", "Plant solver"], ["api", "TmhpPlantSurrogate"], ["core", "analyze_steady()"]]);
  }

  const diagrams = {
    hero, "ep-example": epExample, "ep-seq": epSequence,
    "fmi-compare": fmiCompare, "fmu-example": fmuExample, "fmu-seq": fmuSequence,
  };
  document.querySelectorAll(".tmhp-diagram[data-diagram]").forEach(el => {
    diagrams[el.dataset.diagram]?.(el);
  });
})();
