/**
 * Where a machine runs: the duties it delivers over the source temperature, their COP, and what ends the range.
 *
 * The colour is the COP. Below the coloured region the unit is off, above it a request is reduced, and the edge is
 * labelled with the limit that holds it. The reading follows the pointer; a click keeps it until the pointer
 * returns, so that the link in it can be reached. The two sliders do the same from the keyboard.
 *
 * A data file gives `bands` (the limits between the six colours), `limits` and `reasons` (the words and the section
 * of each) and `machines`: {name, title, source, top, step, nameplate, switch, at, cases}. A case is {name, start,
 * columns} with the source temperature its reading starts at. A column {at, runs, held, off} has what each step of
 * the request comes to at one source temperature, so that a reading is a solved row and not a value between two:
 *   `runs`  the stretches that are met: {steps: [first, last], kW: [least, largest], cop, rps, limit}, with the COP
 *           and the speed at the least duty, at each step and at the largest, and the limit that holds the largest
 *   `held`  the stretches that are reduced: {steps, kW, cop, rps, by}; a list has a value for each step, or one for all
 *   `off`   the stretches that leave the machine off: [first, last, reason]
 *
 * A file with `maps` draws the machines of the files it names. Its own `machines` replace their switches: {name, switch,
 * at, cases}. A case is {name, from} for a case of the map or brings its own `columns`, and has `points` (name, at, kW,
 * status, cop, rps, says).
 */
(() => {
  "use strict";
  const { define, svg, html, number, scale, frame, follow, choice, line } = window.tmhpCharts;
  /** Equal parts of a column, from its lower to its upper edge, between which the colour is drawn. */
  const LEVELS = 24;

  /** Value of `ys` at `x` between the sorted `xs`; the end values outside them. */
  function read(xs, ys, x) {
    const i = xs.findIndex(value => value >= x);
    if (i === 0) return ys[0];
    if (i < 0) return ys[ys.length - 1];
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1] || 1);
  }
  const mix = (a, b, share) => a + (b - a) * share;

  /** The COP of a stretch at the heights the colour is drawn between, as [duty, COP]. */
  function heights({ steps: [first, last], kW: [least, largest], cop }, step) {
    const duties = [least, ...Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step), largest];
    return Array.from({ length: LEVELS + 1 }, (_, level) => {
      const kW = mix(least, largest, level / LEVELS);
      return [kW, read(duties, cop, kW)];
    });
  }

  /** A closed shape through the points, of which only the position is drawn. */
  const outline = points => line(points.map(([x, y]) => [x, y])) + "Z";

  /** The part of a triangle of [x, y, value] where the value is at least `limit`, as path data. */
  function above(triangle, limit) {
    const kept = [];
    triangle.forEach((point, i) => {
      const next = triangle[(i + 1) % 3];
      if (point[2] >= limit) kept.push(point);
      if (point[2] >= limit !== next[2] >= limit) {
        const share = (limit - point[2]) / (next[2] - point[2]);
        kept.push([mix(point[0], next[0], share), mix(point[1], next[1], share)]);
      }
    });
    return kept.length ? outline(kept) : "";
  }

  /** The strip between two neighbouring columns where the COP is at least `limit`, as path data. */
  function shade(left, right, limit) {
    const parts = [];
    let from = null;
    for (let level = 0; level <= LEVELS; level++) {
      const cell = level < LEVELS ? [left[level], right[level], right[level + 1], left[level + 1]] : [];
      if (cell.length && cell.every(corner => corner[2] >= limit)) { from ??= level; continue; }
      if (from !== null) parts.push(outline([left[from], right[from], right[level], left[level]]));
      from = null;
      const [p, q, r, s] = cell;
      if (cell.some(corner => corner[2] >= limit)) parts.push(above([p, q, r], limit), above([p, r, s], limit));
    }
    return parts.join("");
  }

  /** What a request [kW] at a source temperature comes to: the answer of the column there at that step. */
  function ask(columns, at, kW, step) {
    const { runs, held, off } = columns.reduce((best, column) => Math.abs(column.at - at) < Math.abs(best.at - at) ? column : best);
    const asked = Math.round(kW / step);
    const within = ({ steps: [first, last] }) => asked >= first && asked <= last;
    // Where no step is met, a larger request can still come down to the one duty the machine runs at.
    const only = held.flatMap(less => less.kW);
    const span = runs.length ? [runs[0].kW[0], runs.at(-1).kW[1]] : only.length ? [Math.min(...only), Math.max(...only)] : null;
    const run = runs.find(within);
    if (run) return { state: "runs", span, kW, cop: run.cop[asked - run.steps[0] + 1], rps: run.rps[asked - run.steps[0] + 1] };
    const less = held.find(within);
    if (less) {
      const pick = values => values[values.length > 1 ? asked - less.steps[0] : 0];
      return { state: "held", span, kW: pick(less.kW), cop: pick(less.cop), rps: pick(less.rps), why: pick(less.by) };
    }
    return { state: "off", span, why: off.find(([first, last]) => asked >= first && asked <= last)[2] };
  }

  /** Where the line through the last two points reaches the height `top`, no further than `at`. */
  function exit(points, at, top) {
    const [[x0, y0], [x1, y1]] = [points.at(-2) ?? points[0], points.at(-1)];
    const x = x1 + (top - y1) * (x1 - x0) / (y1 - y0);
    return [x > x1 && x < at ? x : at, top];
  }

  /** Neighbouring columns whose largest duty is held by the same limit, as the points of that edge. */
  function edges(columns) {
    const found = [];
    columns.forEach(({ at, runs }) => {
      const last = found.at(-1);
      if (!runs.length) { if (last) last.open = false; return; }
      const { kW: [, top], limit } = runs.at(-1);
      if (last?.open && last.limit === limit) last.points.push([at, top]);
      else {
        const start = last?.open ? [last.points.at(-1)] : [];
        // A column that meets every request has no limit: the edge leaves the axis on the way to it.
        if (last?.open && !limit) last.points.push(exit(last.points, at, top));
        if (last) last.open = false;
        found.push({ limit, points: [...start, [at, top]], open: true });
      }
    });
    return found.filter(edge => edge.limit);
  }

  /** The highest and the lowest place, in pixels down the plot, that the lines have between two places across it. */
  function reach(lines, from, to) {
    const heights = lines.flatMap(points => {
      const [xs, ys] = [0, 1].map(axis => points.map(point => point[axis]));
      const ends = [from, to].filter(end => end >= xs[0] && end <= xs.at(-1)).map(end => read(xs, ys, end));
      return [...ys.filter((_, i) => xs[i] > from && xs[i] < to), ...ends];
    });
    return [Math.min(...heights), Math.max(...heights)];
  }

  /** A word on the plot with the box it fills, as [left, right, top, bottom]. */
  function word(text, x, y, width, anchor = "middle") {
    const left = x - { start: 0, middle: width / 2, end: width }[anchor];
    return { text, x, y, anchor, box: [left - 3, left + width + 3, y - 12, y + 4] };
  }

  /** Whether a box is clear of the lines and of the boxes that are taken. */
  function clear(box, lines, taken) {
    const [top, low] = reach(lines, box[0], box[1]);
    return (top > box[3] || low < box[2]) && taken.every(other => box[1] <= other[0] || other[1] <= box[0] || box[3] <= other[2] || other[3] <= box[2]);
  }

  /** The labels of the edges, the longest edge first: above the edges, to the right of a steep one, or below them. */
  function place(edges, lines, taken, plot) {
    const placed = [];
    for (const edge of edges.sort((a, b) => b.long - a.long)) {
      const { text, width, middle, third } = edge;
      const inside = x => Math.max(plot.left + width / 2 + 2, Math.min(plot.right - width / 2, x));
      const x = inside(middle);
      const [top, low] = reach(lines, x - width / 2 - 6, x + width / 2 + 6);
      const right = Array.from({ length: 8 }, (_, i) => [inside(third[0] + width / 2 + 8 + 6 * i), third[1] + 4]);
      const found = [[x, top - 10], [x, top - 26], [x, top - 42], ...right, [x, low + 18], [x, low + 34]]
        .filter(([, y]) => y > plot.top + 10 && y < plot.bottom).map(([x, y]) => word(text, x, y, width))
        .find(({ box }) => clear(box, lines, [...taken, ...placed.map(other => other.box)]));
      if (found) placed.push({ ...found, limit: edge.limit });
    }
    return placed;
  }

  /** The names of the points, beside them: on the side that suits the most of them, where that is free. */
  function beside(points, lines, taken) {
    const sides = [[0, -10], [0, 20], [10, 4, "start"], [-10, 4, "end"], [0, 36], [0, 52]];
    const on = ({ x, y, text }, [across, down, anchor]) => word(text, x + across, y + down, text.length * 8.6, anchor);
    const suits = side => points.filter(point => clear(on(point, side).box, lines, taken)).length;
    const order = sides.map(side => ({ side, count: suits(side) })).sort((a, b) => b.count - a.count).map(({ side }) => side);
    return points.reduce((named, point) => {
      const tried = order.map(side => on(point, side));
      const others = [...taken, ...named.map(other => other.box)];
      return [...named, tried.find(({ box }) => clear(box, lines, others)) ?? tried.find(({ box }) => clear(box, [], others)) ?? tried[0]];
    }, []);
  }

  /** The machines of a file that names maps: theirs, or its own switches over them. */
  function resolve(data, maps) {
    const machines = maps.flatMap(map => map.machines);
    return data.machines?.map(own => {
      const machine = machines.find(item => item.name === own.name);
      const cases = own.cases.map(item => ({ ...item, columns: item.columns ?? machine.cases.find(other => other.name === item.from).columns }));
      return { ...machine, ...own, cases };
    }) ?? machines;
  }

  function build(view, data, figure) {
    const site = new URL("../../../", new URL(figure.dataset.src, document.baseURI));
    const { machines } = data;
    const chosen = new Map(machines.map(machine => [machine.name, machine.at]));
    let machine = machines.find(item => item.name === data.start) ?? machines[0];
    let at = null;
    let request = null;
    let drawn = 0;
    let show = () => {};

    const controls = html("div", { class: "tc-controls" });
    const values = Object.fromEntries(["request", "delivered", "cop", "speed"].map(name => [name, html("dd", {})]));
    const says = html("p", { class: "om-says" });
    const reading = html("div", { class: "om-reading" }, html("dl", {}, [["request", "Request"], ["delivered", "Delivered"], ["cop", "COP"], ["speed", "Speed"]]
      .map(([name, label]) => html("div", {}, html("dt", {}, label), values[name]))), says);
    const holder = html("div", { class: "tc-holder" });
    const slider = change => {
      const input = html("input", { type: "range" });
      const label = html("span", {});
      const value = html("b", {});
      input.addEventListener("input", () => change(input.valueAsNumber));
      return { node: html("label", { class: "om-slider" }, html("span", {}, label, " ", value), input), input, label, value };
    };
    const across = slider(value => { at = value; show(); });
    const up = slider(value => { request = value; show(); });
    view.replaceChildren(controls, reading, holder, html("div", { class: "om-sliders" }, across.node, up.node));

    /** The source temperatures the case is solved at, from first to last. */
    const domain = () => [current().columns[0].at, current().columns.at(-1).at];
    const current = () => machine.cases[chosen.get(machine.name)];
    const link = (entry, text) => entry.section ? html("a", { href: new URL(entry.section, site).href }, text) : text;
    const digits = () => machine.step < 0.5 ? 2 : 1;
    const degrees = value => number(value) + "\u00a0°C";
    const kilowatts = value => number(value, digits()) + "\u00a0kW";

    /** The switches; a narrow view has the short names. */
    function switches(width) {
      const wide = width >= 620;
      const options = machines.map(item => ({ value: item.name, label: wide ? item.title : item.name }));
      const focus = document.activeElement?.closest?.(".tc-choice") && controls.contains(document.activeElement);
      const which = focus ? [...controls.children].indexOf(document.activeElement.closest(".tc-choice")) : -1;
      controls.replaceChildren(...[
        machines.length > 1 && choice({ label: "Machine", options, value: machine.name, change: name => {
          machine = machines.find(item => item.name === name);
          at = request = null;
          draw(drawn);
        } }),
        choice({ label: machine.switch, options: machine.cases.map((item, value) => ({ value, label: item.name })), value: chosen.get(machine.name), change: value => {
          chosen.set(machine.name, value);
          if (current().points || at < domain()[0] || at > domain()[1]) at = null;
          draw(drawn);
        } }),
      ].filter(Boolean));
      if (which >= 0) controls.children[which]?.querySelector("input:checked")?.focus();
    }

    /** Six swatches with the limits between them, and the grey of an off request. */
    const legend = () => html("div", { class: "om-legend" }, html("span", {}, "COP"), html("span", { class: "om-ramp" },
      [...data.bands, null].map((limit, i) => html("i", { style: "--tc: var(--tc-ramp-" + (i + 1) + ")" }, limit === null ? null : html("b", {}, String(limit))))),
      html("span", {}, html("i", { class: "om-held-key" }), "Reduced"), html("span", {}, html("i", { class: "om-off-key" }), "Off"),
      current().points ? [["meets", "Rating point"], ["short", "Runs short"], ["off", "Off"]].filter(([status], i) => !i || current().points.some(point => point.status === status))
        .map(([status, label]) => html("span", {}, html("i", { class: "om-point-key is-" + status }), label)) : null);

    function draw(width) {
      drawn = width;
      switches(width);
      const { columns, points = [] } = current();
      at ??= current().start;
      request ??= machine.nameplate;
      const plot = frame({
        width,
        height: width >= 560 ? 400 : 330,
        x: { domain: domain(), name: machine.source + " [°C]" },
        y: { domain: [0, machine.top], name: "Requested duty [kW]" },
        margin: { top: 30, right: 14 },
      });
      // Off everywhere, then what runs and, above it, the requests that are reduced.
      plot.plot.append(svg("rect", { class: "om-off", x: plot.left, y: plot.top, width: plot.right - plot.left, height: plot.bottom - plot.top }));
      const strips = columns.map(({ at, runs, held }) => ({
        x: plot.x(at), held: held.at(-1),
        runs: runs.map(run => heights(run, machine.step).map(([kW, cop]) => [plot.x(at), plot.y(kW), cop])),
      }));
      const bands = [-Infinity, ...data.bands].map(limit => ({ limit, parts: [] }));
      const heldAbove = [];
      strips.slice(1).forEach((right, i) => {
        const left = strips[i];
        const pairs = left.runs.slice(0, right.runs.length).map((run, j) => [run, right.runs[j]]);
        for (const { limit, parts } of bands) parts.push(...pairs.map(pair => shade(...pair, limit)));
        if (!pairs.length || !(left.held || right.held)) return;
        // A request far above the edge can leave the machine off instead of being reduced.
        const [from, to] = [left, right].map(({ x, runs, held }) => {
          const edge = runs.at(-1).at(-1)[1];
          return [[x, edge], [x, held ? plot.y(held.steps[1] * machine.step) : edge]];
        });
        heldAbove.push(outline([from[0], to[0], to[1], from[1]]));
      });
      plot.plot.append(svg("path", { class: "om-held", d: heldAbove.join("") }),
        ...bands.map(({ parts }, i) => svg("path", { class: "om-cop", d: parts.join(""), style: "--tc: var(--tc-ramp-" + (i + 1) + ")" })));

      const found = edges(columns);
      const lines = found.map(edge => ({ ...edge, pixels: edge.points.map(([x, y]) => [plot.x(x), plot.y(y)]) }));
      plot.plot.append(...lines.map(edge => svg("path", { class: "om-edge", d: line(edge.pixels) })));
      // A ring marks where one limit takes over from another, if both stretches are long enough to carry a label.
      const long = lines.filter(edge => edge.pixels.at(-1)[0] - edge.pixels[0][0] > 24);
      plot.plot.append(...long.flatMap(edge => {
        const [x, y] = edge.pixels[0];
        return long.some(other => other !== edge && Math.abs(other.pixels.at(-1)[0] - x) < 24) ? [svg("circle", { class: "om-joint", cx: x, cy: y, r: 3.5 })] : [];
      }));
      const nameplate = plot.y(machine.nameplate);
      plot.plot.append(svg("line", { class: "om-nameplate", x1: plot.left, x2: plot.right, y1: nameplate, y2: nameplate }));
      plot.over.append(svg("text", { class: "tc-note tc-note-back om-quiet", x: plot.right - 4, y: nameplate - 6, "text-anchor": "end" }, "Nameplate"));
      const pixels = lines.map(edge => edge.pixels);
      // The switch gives the load side, so the name on the map is the source side.
      const marks = [...points].sort((a, b) => a.at - b.at).map(point => ({ status: point.status, x: plot.x(point.at), y: plot.y(point.kW), text: point.name.split("/")[0] }));
      const taken = marks.map(({ x, y }) => [x - 5, x + 5, y - 5, y + 5]);
      const labels = place(long.map(({ limit, pixels: points }) => {
        const [from, to] = [points[0][0], points.at(-1)[0]];
        const third = from + (to - from) / 3;
        const text = data.limits[limit].label;
        return { limit, text, width: text.length * 6.7, long: to - from, middle: (from + to) / 2, third: [third, read(points.map(p => p[0]), points.map(p => p[1]), third)] };
      }), pixels, taken, plot);
      plot.over.append(...labels.map(({ limit, text, x, y }) => svg("a", { href: new URL(data.limits[limit].section, site).href, tabindex: -1, class: "om-label" },
        svg("text", { class: "tc-note tc-note-back", x, y, "text-anchor": "middle" }, text))));
      plot.over.append(...marks.map(({ status, x, y }) => svg("circle", { class: "om-point is-" + status, cx: x, cy: y, r: 5 })));
      plot.over.append(...beside(marks, pixels, [...taken, ...labels.map(label => label.box)])
        .map(({ text, x, y, anchor }) => svg("text", { class: "tc-note tc-note-back om-point-name", x, y, "text-anchor": anchor }, text)));
      const upright = svg("line", { class: "om-cross", y1: plot.top, y2: plot.bottom });
      const drop = svg("line", { class: "om-drop" });
      const asked = svg("circle", { class: "om-asked", r: 5.5 });
      const given = svg("circle", { class: "om-given", r: 5.5 });
      plot.over.append(upright, drop, given, asked);
      holder.replaceChildren(legend(), plot.root);

      for (const [control, name, from, to, step, text] of [
        [across, machine.source, ...domain(), 1, "°C"], [up, "Request", machine.step, machine.top, machine.step, "kW"],
      ]) {
        Object.assign(control.input, { min: from, max: to, step });
        control.label.textContent = name;
        control.input.setAttribute("aria-label", name + " [" + text + "]");
      }

      show = () => {
        const result = ask(columns, at, request, machine.step);
        const point = points.find(item => Math.abs(item.at - at) < 0.5 && Math.abs(item.kW - request) < machine.step / 2);
        across.input.value = String(at);
        across.value.textContent = degrees(at);
        up.input.value = String(request);
        up.value.textContent = kilowatts(request);
        const runs = point ? point.status !== "off" : result.state !== "off";
        const read = point ? { kW: point.delivered, cop: point.cop, rps: point.rps } : result;
        values.request.textContent = kilowatts(request);
        values.delivered.textContent = runs ? kilowatts(read.kW) : "0 kW";
        values.cop.textContent = runs ? number(read.cop, 1) : "–";
        values.speed.textContent = runs ? number(read.rps) + " rev/s" : "–";
        const words = point ? [html("b", {}, point.name), ": " + point.says] : result.state === "runs" ? ["Meets the request."]
          : result.state === "held" ? ["Held by ", link(data.limits[result.why], data.limits[result.why].words), "."]
            : ["Off: ", link(data.reasons[result.why], data.reasons[result.why].words), "."];
        const open = result.span && result.span[1] > machine.top * 0.998;
        const single = result.span && number(result.span[0], digits()) === number(result.span[1], digits());
        const span = single ? " At " + degrees(at) + " it runs at " + kilowatts(result.span[1]) + " only."
          : result.span ? " At " + degrees(at) + " it runs from " + number(result.span[0], digits()) + " to " + (open ? "at least " : "") + kilowatts(result.span[1]) + "."
          : " At " + degrees(at) + " it runs at no duty.";
        says.replaceChildren(...words, span);
        const text = machine.source + " " + degrees(at) + ", request " + kilowatts(request) + ": " + says.textContent + (runs ? " COP " + values.cop.textContent : "");
        across.input.setAttribute("aria-valuetext", text);
        up.input.setAttribute("aria-valuetext", text);
        const x = plot.x(at);
        for (const [node, name, value] of [[upright, "x1", x], [upright, "x2", x], [asked, "cx", x], [asked, "cy", plot.y(request)], [given, "cx", x], [drop, "x1", x], [drop, "x2", x]]) node.setAttribute(name, value.toFixed(1));
        given.setAttribute("visibility", result.state === "held" ? "visible" : "hidden");
        drop.setAttribute("visibility", result.state === "held" ? "visible" : "hidden");
        asked.classList.toggle("is-off", !runs);
        asked.classList.toggle("is-held", result.state === "held");
        if (result.state === "held") {
          given.setAttribute("cy", plot.y(result.kW).toFixed(1));
          drop.setAttribute("y1", plot.y(request).toFixed(1));
          drop.setAttribute("y2", plot.y(result.kW).toFixed(1));
        }
      };
      let kept = false;
      const take = (px, py) => {
        const near = points.find(point => Math.hypot(plot.x(point.at) - px, plot.y(point.kW) - py) < 12);
        const clamp = (value, [from, to]) => Math.max(from, Math.min(to, value));
        at = near ? near.at : clamp(Math.round(plot.x.invert(px)), domain());
        request = near ? near.kW : clamp(Math.round(plot.y.invert(py) / machine.step) * machine.step, [machine.step, machine.top]);
        show();
      };
      plot.root.addEventListener("click", () => { kept = true; });
      plot.root.addEventListener("pointerenter", event => { if (event.pointerType === "mouse") kept = false; });
      plot.root.addEventListener("pointerdown", () => { kept = false; });
      follow(plot.root, (px, py) => { if (!kept) take(px, py); });
      show();
    }
    return draw;
  }

  define("operating-map", (view, data, figure) => {
    if (!data.maps) return build(view, data, figure);
    let width = 0;
    let draw = null;
    const load = name => fetch(new URL(name + ".json", new URL(figure.dataset.src, document.baseURI)), { cache: "no-cache" }).then(response => {
      if (!response.ok) throw new Error(name + ": HTTP " + response.status);
      return response.json();
    });
    Promise.all(data.maps.map(load)).then(maps => {
      draw = build(view, { ...maps[0], ...data, machines: resolve(data, maps) }, figure);
      if (width) draw(width);
    }).catch(error => {
      console.error("Chart " + error.message);
      view.replaceChildren(html("p", { role: "status" }, "The chart did not load. Its values are in the table below."));
      figure.classList.add("has-failed");
    });
    return value => { width = value; draw?.(width); };
  });
})();
