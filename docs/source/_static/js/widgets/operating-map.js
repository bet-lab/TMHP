/**
 * Where a machine runs: the duties it delivers over the source temperature, their COP, and what ends the range.
 *
 * The colour is the COP. Below the coloured region the unit is off, above it a request is held at the edge, and
 * the edge is labelled with the limit that holds it. The reading follows the pointer; a click keeps it until the
 * pointer returns, so that the link in it can be reached. The two sliders do the same from the keyboard.
 *
 * The data file gives `bands` (the limits between the six colours), `limits` and `reasons` (the words and the section
 * of each) and `machines`: {name, title, source, top, step, nameplate, switch, at, cases}. A case is {name, start,
 * columns} with the source temperature its reading starts at, a column {at, runs, off, held, reduced}: at one source
 * temperature `runs` has the solved points (kW, cop, rps) of each running stretch, `off` the stretches [from, to,
 * reason] it stays off in, `held` what holds its largest duty, and `reduced` what a request above that comes to
 * where it is less than the largest duty.
 *
 * A file with `map` draws the machines of the file it names instead of its own:
 *   `machine`   shows that machine alone, without the switch between machines
 *   `machines`  replaces the switch of the machines it names: {name, switch, at, cases}. A case is {name, from} for a
 *               case of the map or brings its own `columns`, and has `points` (name, at, kW, status, cop, rps, says).
 */
(() => {
  "use strict";
  const { define, svg, html, number, scale, frame, follow, choice, line } = window.tmhpCharts;
  /** Heights at which the solved points of a column are read, from its lower to its upper edge. */
  const LEVELS = 24;

  /** Value of `ys` at `x` between the sorted `xs`; the end values outside them. */
  function read(xs, ys, x) {
    const i = xs.findIndex(value => value >= x);
    if (i === 0) return ys[0];
    if (i < 0) return ys[ys.length - 1];
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1] || 1);
  }
  const low = run => run.kW[0];
  const high = run => run.kW[run.kW.length - 1];
  const last = run => ({ kW: high(run), cop: run.cop.at(-1), rps: run.rps.at(-1) });
  const mix = (a, b, share) => a + (b - a) * share;

  /** A running stretch cut in two at `at`, with nothing between, where the next column has a hole. */
  function cut(run, at) {
    const middle = Math.max(low(run), Math.min(high(run), at));
    const part = keep => {
      const kept = run.kW.map((_, i) => i).filter(i => keep(run.kW[i]));
      const end = [middle, read(run.kW, run.cop, middle), read(run.kW, run.rps, middle)];
      const pick = (values, value, first) => first ? [value, ...kept.map(i => values[i])] : [...kept.map(i => values[i]), value];
      return first => ({ kW: pick(run.kW, end[0], first), cop: pick(run.cop, end[1], first), rps: pick(run.rps, end[2], first) });
    };
    return [part(kW => kW < middle)(false), part(kW => kW > middle)(true)];
  }

  /** The running stretches of two neighbouring columns, paired from the smallest duty up. */
  function pairs(left, right) {
    let [a, b] = [left.runs, right.runs];
    if (!a.length || !b.length) return [];
    if (a.length === 1 && b.length === 2) a = cut(a[0], (high(b[0]) + low(b[1])) / 2);
    if (b.length === 1 && a.length === 2) b = cut(b[0], (high(a[0]) + low(a[1])) / 2);
    return a.slice(0, b.length).map((run, i) => [run, b[i]]);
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

  /** What a request [kW] at a source temperature comes to, read between the solved columns. */
  function ask(columns, at, kW) {
    const i = Math.max(1, columns.findIndex(column => column.at >= at));
    const [left, right] = [columns[i - 1], columns[i]];
    const share = Math.max(0, Math.min(1, (at - left.at) / (right.at - left.at)));
    const near = share < 0.5 ? left : right;
    const runs = share === 0 || share === 1 ? [] : pairs(left, right);
    const here = (runs.length ? runs : near.runs.map(run => [run, run])).map(([a, b]) => ({
      a, b, from: mix(low(a), low(b), share), to: mix(high(a), high(b), share),
    }));
    const point = (run, t) => {
      const [cop, rps] = ["cop", "rps"].map(key => mix(...[run.a, run.b].map(side => read(side.kW, side[key], mix(low(side), high(side), t))), share));
      return { kW: mix(run.from, run.to, t), cop, rps };
    };
    const span = here.length ? [here[0].from, here[here.length - 1].to] : null;
    const inside = here.find(run => kW >= run.from - 1e-9 && kW <= run.to + 1e-9);
    if (inside) return { ...point(inside, (kW - inside.from) / (inside.to - inside.from || 1)), span, state: "runs" };
    // An off stretch above the largest duty is one a request falls into instead of being reduced.
    const refused = near.off.find(([from, to]) => (!near.runs.length || from > high(near.runs.at(-1))) && kW >= from && kW <= to);
    if (span && kW > span[1] && !refused && near.held) {
      const [a, b] = (runs.length ? [left, right] : [near, near]).map(column => column.reduced ?? last(column.runs.at(-1)));
      const reduced = Object.fromEntries(["kW", "cop", "rps"].map(key => [key, mix(a[key], b[key], share)]));
      return { ...reduced, span, state: "held", why: near.held };
    }
    const below = here.filter(run => run.from > kW).length;
    const off = refused ?? (near.runs.length ? near.off.filter(([, to]) => to < high(near.runs.at(-1)))[here.length - below]
      : near.off.reduce((best, item) => kW >= item[0] ? item : best, near.off[0]));
    return { span, state: "off", why: off?.[2] ?? "compressor_min_speed" };
  }

  /** Neighbouring columns whose largest duty is held by the same limit, as the points of that edge. */
  function edges(columns) {
    const found = [];
    columns.forEach((column, i) => {
      const top = column.runs.length ? high(column.runs.at(-1)) : null;
      const last = found.at(-1);
      if (top === null) { if (last) last.open = false; return; }
      if (last?.open && last.held === column.held) last.points.push([column.at, top]);
      else {
        const before = columns[i - 1];
        const start = last?.open && before ? [[before.at, high(before.runs.at(-1))]] : [];
        if (last) last.open = false;
        found.push({ held: column.held, points: [...start, [column.at, top]], open: true });
      }
    });
    return found.filter(edge => edge.held);
  }

  /** Lay the labels of the edges out along the plot: above their edge, inside the plot, clear of one another. */
  function place(labels, plot) {
    const placed = [];
    for (const label of labels.sort((a, b) => b.reach - a.reach)) {
      const half = label.width / 2;
      const x = Math.max(plot.left + half + 2, Math.min(plot.right - half, label.x));
      const ends = [x - half - 6, x + half + 6];
      // Clear of its own edge and of every other one it reaches over.
      const top = Math.min(...labels.flatMap(({ points }) => {
        const [xs, ys] = [0, 1].map(axis => points.map(point => point[axis]));
        const reached = ends.filter(end => end >= xs[0] && end <= xs.at(-1)).map(end => read(xs, ys, end));
        return [...ys.filter((_, i) => xs[i] > ends[0] && xs[i] < ends[1]), ...reached];
      }));
      const free = y => y > plot.top + 10 && y < plot.bottom && placed.every(other => Math.abs(other.x - x) > (other.width + label.width) / 2 + 6 || Math.abs(other.y - y) > 15);
      const y = [top - 8, top - 24, top - 40, label.y + 18, label.y + 34].find(free);
      if (y !== undefined) placed.push({ ...label, x, y });
    }
    return placed;
  }

  /** The machines a file shows, after a file that names a map has put its own switches over them. */
  function resolve(data, map) {
    const machines = map.machines.filter(machine => !data.machine || machine.name === data.machine);
    if (data === map || !data.machines) return machines;
    return data.machines.map(own => {
      const machine = machines.find(item => item.name === own.name);
      const cases = own.cases.map(item => ({ ...item, columns: item.columns ?? machine.cases.find(other => other.name === item.from).columns }));
      return { ...machine, ...own, cases };
    });
  }

  function build(view, data, map, figure) {
    const site = new URL("../../../", new URL(figure.dataset.src, document.baseURI));
    const machines = resolve(data, map);
    const chosen = new Map(machines.map(machine => [machine.name, machine.at]));
    let machine = machines.find(item => item.name === map.start) ?? machines[0];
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
    const digits = () => machine.top < 10 ? 2 : 1;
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
      [...map.bands, null].map((limit, i) => html("i", { style: "--tc: var(--tc-ramp-" + (i + 1) + ")" }, limit === null ? null : html("b", {}, String(limit))))),
      html("span", {}, html("i", { class: "om-held-key" }), "Reduced to the edge"), html("span", {}, html("i", { class: "om-off-key" }), "Off"),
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
      // Off everywhere, then what runs and, above it, the requests that are held at the edge.
      plot.plot.append(svg("rect", { class: "om-off", x: plot.left, y: plot.top, width: plot.right - plot.left, height: plot.bottom - plot.top }));
      const heldAbove = [];
      // A request far above the edge can fall into an off stretch instead of being reduced.
      const ceiling = column => column.off.find(([from]) => from > high(column.runs.at(-1)))?.[0] ?? machine.top;
      const levels = map.bands.map(() => []);
      const all = [];
      columns.slice(1).forEach((right, i) => {
        const left = columns[i];
        const joined = pairs(left, right);
        joined.forEach(([a, b]) => {
          const [ax, bx] = [plot.x(left.at), plot.x(right.at)];
          const points = [[a, ax], [b, bx]].map(([run, x]) => Array.from({ length: LEVELS + 1 }, (_, level) => {
            const kW = mix(low(run), high(run), level / LEVELS);
            return [x, plot.y(kW), read(run.kW, run.cop, kW)];
          }));
          all.push(outline([points[0][0], points[1][0], points[1][LEVELS], points[0][LEVELS]]));
          for (let level = 0; level < LEVELS; level++) {
            const [p, q, r, s] = [points[0][level], points[1][level], points[1][level + 1], points[0][level + 1]];
            map.bands.forEach((limit, band) => levels[band].push(above([p, q, r], limit), above([p, r, s], limit)));
          }
        });
        if (joined.length && left.held && right.held) {
          const [a, b] = joined.at(-1).map(high);
          heldAbove.push(outline([[plot.x(left.at), plot.y(a)], [plot.x(right.at), plot.y(b)], [plot.x(right.at), plot.y(ceiling(right))], [plot.x(left.at), plot.y(ceiling(left))]]));
        }
      });
      plot.plot.append(svg("path", { class: "om-held", d: heldAbove.join("") }));
      [all, ...levels].forEach((parts, i) => plot.plot.append(svg("path", { class: "om-cop", d: parts.join(""), style: "--tc: var(--tc-ramp-" + (i + 1) + ")" })));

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
      const labels = long.map(edge => {
        const reach = edge.pixels.at(-1)[0] - edge.pixels[0][0];
        const x = edge.pixels[0][0] + reach / 2;
        const text = map.limits[edge.held].label;
        return { ...edge, reach, x, text, width: text.length * 6.9 + 4, y: read(edge.pixels.map(p => p[0]), edge.pixels.map(p => p[1]), x), points: edge.pixels };
      });
      for (const label of place(labels, plot)) {
        plot.over.append(svg("a", { href: new URL(map.limits[label.held].section ?? "", site).href, tabindex: -1, class: "om-label" },
          svg("text", { class: "tc-note tc-note-back", x: label.x, y: label.y, "text-anchor": "middle" }, label.text)));
      }
      // The switch gives the load side, so the name on the map is the source side. It stands above its point, or in
      // the first row below that a near neighbour leaves free.
      const rows = [[-10, -Infinity], [20, -Infinity], [34, -Infinity]];
      for (const point of [...points].sort((a, b) => a.at - b.at)) {
        const x = plot.x(point.at), y = plot.y(point.kW);
        const row = rows.find(([, last]) => x - last >= 38) ?? rows[0];
        row[1] = x;
        plot.over.append(svg("circle", { class: "om-point is-" + point.status, cx: x, cy: y, r: 5 }),
          svg("text", { class: "tc-note tc-note-back om-point-name", x, y: y + row[0], "text-anchor": "middle" }, point.name.split("/")[0]));
      }
      const upright = svg("line", { class: "om-cross", y1: plot.top, y2: plot.bottom });
      const drop = svg("line", { class: "om-drop" });
      const asked = svg("circle", { class: "om-asked", r: 5.5 });
      const given = svg("circle", { class: "om-given", r: 5.5 });
      plot.over.append(upright, drop, given, asked);
      holder.replaceChildren(legend(), plot.root);

      for (const [control, name, from, to, step, text] of [
        [across, machine.source, ...domain(), 1, "°C"], [up, "Request", 0, machine.top, machine.step, "kW"],
      ]) {
        Object.assign(control.input, { min: from, max: to, step });
        control.label.textContent = name;
        control.input.setAttribute("aria-label", name + " [" + text + "]");
      }

      show = () => {
        const result = ask(columns, at, request);
        const point = points.find(item => Math.abs(item.at - at) < 0.5 && Math.abs(item.kW - request) <= machine.step);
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
          : result.state === "held" ? ["Held by ", link(map.limits[result.why], map.limits[result.why].words), "."]
            : ["Off: ", link(map.reasons[result.why], map.reasons[result.why].words), "."];
        const open = result.span && result.span[1] > machine.top * 0.998;
        const span = result.span
          ? " At " + degrees(at) + " it runs from " + number(result.span[0], digits()) + " to " + (open ? "at least " : "") + kilowatts(result.span[1]) + "."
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
        request = near ? near.kW : clamp(Math.round(plot.y.invert(py) / machine.step) * machine.step, [0, machine.top]);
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
    if (!data.map) return build(view, data, data, figure);
    let width = 0;
    let draw = null;
    fetch(new URL(data.map + ".json", new URL(figure.dataset.src, document.baseURI)), { cache: "no-cache" }).then(response => {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.json();
    }).then(map => {
      draw = build(view, data, map, figure);
      if (width) draw(width);
    }).catch(error => {
      console.error("Chart " + data.map + ": " + error.message);
      view.replaceChildren(html("p", { role: "status" }, "The chart did not load. Its values are in the table below."));
      figure.classList.add("has-failed");
    });
    return value => { width = value; draw?.(width); };
  });
})();
