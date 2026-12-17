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

  /** Explain only values exposed by the plant plugin and the host that owns the tank. */
  function epExample(el) {
    example(el, "EnergyPlus plant connection", [
      ["Plant loop", "Weather, load and inlet", "EnergyPlus advances the building and tank. The plant solver supplies the requested load, water conditions and outdoor weather."],
      ["TMHP plugin", "Steady boiler cycle", "Set TMHP_ASHPB_REF before starting EnergyPlus to change the refrigerant. Keep the building, weather and dispatch schedule fixed between runs."],
      ["EnergyPlus", "Outlet, flow and meters", "The plugin writes the outlet temperature and mass flow. The meter records system electricity for the delivered heat, including the outdoor fan."],
    ]);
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
  function sequence(el, title, actors, steps) {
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
    const participants = actors.map(name => node("span", "tid-actor", name));
    const route = path(participants);
    route.setAttribute("aria-hidden", "true");
    route.classList.add("tid-route");
    const detail = node("div", "tid-detail");
    detail.setAttribute("role", "status");
    detail.setAttribute("aria-atomic", "true");
    const list = node("div", "tid-steps");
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
      route.querySelectorAll(".tid-link").forEach((link, i) => {
        const active = step && Math.min(step[0], step[1]) === i && step[0] !== step[1];
        link.textContent = active && step[0] > step[1] ? "←" : "→";
        link.classList.toggle("tid-active", !!active);
        link.classList.toggle("tid-inactive", !!step && !active);
      });
      if (step) {
        const [from, to, label, , explanation] = step;
        const exchange = actors[from] + (from === to ? "" : " to " + actors[to]);
        detail.replaceChildren(node("strong", "", position + " · " + exchange), node("span", "", label + ". " + explanation));
      } else {
        detail.textContent = "Choose a step to inspect the exchange, or play the sequence from the beginning.";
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

    steps.forEach(([, , label, message], i) => {
      const button = node("button", "tid-msg");
      button.type = "button";
      button.append(node("span", "tid-no", String(i + 1)), node("span", "tid-name", label), node("span", "tid-code", message));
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
    el.append(toolbar, route, detail, list);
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
      [0, 1, "Read the loop", "T_in, mdot, cp, load, T0, RH_out", "The plugin reads the loop and weather inputs, converting outdoor humidity from percent to a fraction."],
      [1, 2, "Solve the cycle", "analyze_steady()", "The plugin solves the requested duty up to nominal capacity. Repeated rounded inputs reuse a stored result."],
      [2, 1, "Return the result", "Q_ref_tank, E_tot, failure_reason", "TMHP supplies the heating rate, system power and diagnostics for the requested conditions."],
      [1, 1, "Match delivered heat", "E_tot × q_loop / Q_cycle", "Below the minimum continuous duty, the plugin reports zero heat and power. While running, it scales power to the heat delivered within the request and outlet temperature limits."],
      [1, 0, "Set actuators", "T_out, mdot", "The plugin sets water flow and raises the inlet temperature by the delivered heat rate divided by mass flow and specific heat."],
      [1, 0, "Report electricity", "tmhp_E_cmp_J, tmhp_E_cmp_W", "The historical names record system energy in joules and optional power in watts. Both include the fan."],
    ]);
  }

  const diagrams = {
    hero, "ep-example": epExample, "ep-seq": epSequence,
    "fmi-compare": fmiCompare, "fmu-example": fmuExample, "fmu-seq": fmuSequence,
  };
  document.querySelectorAll(".tmhp-diagram[data-diagram]").forEach(el => {
    diagrams[el.dataset.diagram]?.(el);
  });
})();
