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

  /** Filter entire routes instead of muting labels below readable contrast. */
  function hero(el) {
    heading(el, "Choose an integration path");
    const lanes = {
      py: [["Python", "Operating points or schedules"], ["Native model", "analyze_steady() or analyze_dynamic()"], ["Study results", "State points or time series"]],
      ep: [["EnergyPlus", "Loop conditions and load"], ["ASHPB plugin", "analyze_steady()"], ["Plant response", "Outlet, flow and electricity"]],
      fm: [["FMI master", "Weather and water draws"], ["ASHPB FMU", "step()"], ["Step results", "Tank state, power and heat"]],
    };
    const controls = node("div", "tid-ctl");
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", "Show integration paths");
    el.append(controls);
    const rows = node("div", "tid-lanes");
    rows.setAttribute("aria-live", "polite");
    for (const [id, stages] of Object.entries(lanes)) {
      const lane = path(stages.map(([title, desc]) => block(title, desc)));
      lane.dataset.lane = id;
      rows.append(lane);
    }
    el.append(rows);
    for (const [id, title] of Object.entries({ all: "All paths", py: "Python", ep: "EnergyPlus", fm: "FMI master" })) {
      const control = node("button", "", title);
      control.type = "button";
      control.dataset.lane = id;
      control.setAttribute("aria-pressed", String(id === "all"));
      control.addEventListener("click", () => {
        for (const item of controls.children) item.setAttribute("aria-pressed", String(item === control));
        for (const row of rows.children) row.hidden = id !== "all" && row.dataset.lane !== id;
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
