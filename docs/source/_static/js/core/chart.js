/** Shared parts of the documentation's charts: loading a figure, scales, axes, controls and number formats. */
window.tmhpCharts = (() => {
  "use strict";
  const SVG = "http://www.w3.org/2000/svg";

  /** A number stays on the line of the word after it, which is mostly its unit. */
  const whole = text => text.replace(/(\d) /g, "$1\u00a0");

  /** Set the attributes that have a value and append the children; strings become text. */
  function build(node, attributes, children) {
    for (const [name, value] of Object.entries(attributes ?? {})) {
      if (value !== null && value !== undefined && value !== false) node.setAttribute(name, value === true ? "" : value);
    }
    node.append(...children.flat().filter(child => child !== null && child !== undefined)
      .map(child => typeof child === "string" ? whole(child) : child));
    return node;
  }
  const svg = (tag, attributes, ...children) => build(document.createElementNS(SVG, tag), attributes, children);
  const html = (tag, attributes, ...children) => build(document.createElement(tag), attributes, children);

  /** Group thousands and write a true minus sign; a missing value is a dash. */
  function number(value, digits = 0) {
    if (value === null || value === undefined || !Number.isFinite(value)) return "–";
    const text = value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    return (/[1-9]/.test(text) ? text : text.replace("-", "")).replace("-", "−");
  }

  /** Round values that cover a range in about `count` steps. */
  function ticks([low, high], count = 5) {
    const rough = (high - low || 1) / count;
    const power = 10 ** Math.floor(Math.log10(rough));
    const step = power * ([1, 2, 5].find(factor => factor * power >= rough * 0.999) ?? 10);
    const first = Math.ceil(low / step - 1e-9);
    const last = Math.floor(high / step + 1e-9);
    return Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => Number(((first + i) * step).toPrecision(12)));
  }

  /** The digits the ticks need so that no two read alike. */
  function tickDigits(values) {
    const step = Math.min(...values.slice(1).map((value, i) => value - values[i]));
    return Number.isFinite(step) ? Math.max(0, Math.min(3, -Math.floor(Math.log10(step) + 1e-9))) : 0;
  }

  /** About how wide a label is: a character takes some 7 px. */
  const wide = label => label.length * 7;

  /** Map data to pixels; `invert` maps back. */
  function scale(domain, range, log = false) {
    const to = log ? Math.log10 : value => value;
    const from = log ? value => 10 ** value : value => value;
    const [d0, d1] = domain.map(to);
    const [r0, r1] = range;
    const map = value => r0 + (r1 - r0) * (to(value) - d0) / (d1 - d0 || 1);
    map.invert = pixel => from(d0 + (d1 - d0) * (pixel - r0) / (r1 - r0 || 1));
    return Object.assign(map, { domain, range });
  }

  /** Path data through points in pixels, broken wherever a point is missing. */
  function line(points) {
    let open = false;
    return points.map(point => {
      if (!point) { open = false; return ""; }
      const command = open ? "L" : "M";
      open = true;
      return command + point.map(value => value.toFixed(1)).join(" ");
    }).join("");
  }

  /** Path data for values that each hold from one edge to the next; there is one edge more than values. */
  function steps(edges, values) {
    let open = false;
    return values.map((value, i) => {
      if (value === null) { open = false; return ""; }
      const start = open ? "V" + value.toFixed(1) : "M" + edges[i].toFixed(1) + " " + value.toFixed(1);
      open = true;
      return start + "H" + edges[i + 1].toFixed(1);
    }).join("");
  }

  /**
   * Where the labels under an axis stand, given as [place, label] from left to right. One at an edge of the drawing
   * starts or ends there instead of being cut, and one that would touch the label before it is left out.
   */
  function tickLabels(ticks, width) {
    let end = -Infinity;
    return ticks.map(([at, label]) => {
      const half = wide(label) / 2;
      const [x, anchor, from] = at < half ? [0, "start", 0] : at + half > width ? [width, "end", width - 2 * half] : [at, "middle", at - half];
      if (from < end) return { at };
      end = from + 2 * half;
      return { at, x, anchor, label };
    });
  }

  /**
   * A plot area with its axes. `x` and `y` take a domain and optionally ticks, a tick format, a name and `log`.
   * Marks go into `plot`, which is clipped to the area; `over` lies above it and is not clipped.
   */
  function frame({ width, height, x, y, margin }) {
    const m = { top: y.name ? 26 : 10, right: 12, bottom: x.name ? 44 : x.bare ? 8 : 26, left: 46, ...margin };
    const across = scale(x.domain, [m.left, width - m.right], x.log);
    const up = scale(y.domain, [height - m.bottom, m.top], y.log);
    const xTicks = x.ticks ?? ticks(x.domain, Math.max(3, Math.round(width / 110)));
    const yTicks = y.ticks ?? ticks(y.domain, Math.max(2, Math.round((height - m.top - m.bottom) / 38)));
    const xFormat = x.format ?? (value => number(value, tickDigits(xTicks)));
    const yFormat = y.format ?? (value => number(value, tickDigits(yTicks)));
    const id = "tc-clip-" + (frame.count = (frame.count ?? 0) + 1);
    const plot = svg("g", { "clip-path": "url(#" + id + ")" });
    const over = svg("g", {});
    const root = svg("svg", { class: "tc-plot", viewBox: "0 0 " + width + " " + height, width, height, "aria-hidden": "true" },
      svg("clipPath", { id }, svg("rect", {
        x: m.left, y: m.top - 1, width: width - m.left - m.right, height: height - m.top - m.bottom + 2,
      })),
      yTicks.map(value => svg("g", { class: "tc-grid" },
        svg("line", { x1: m.left, x2: width - m.right, y1: up(value), y2: up(value) }),
        svg("text", { x: m.left - 8, y: up(value), dy: "0.34em", "text-anchor": "end" }, yFormat(value)))),
      svg("line", { class: "tc-axis", x1: m.left, x2: width - m.right, y1: height - m.bottom, y2: height - m.bottom }),
      x.bare ? null : tickLabels(xTicks.map(value => [across(value), xFormat(value)]), width).map(({ at, x, anchor, label }) =>
        svg("g", { class: "tc-tick" },
          svg("line", { x1: at, x2: at, y1: height - m.bottom, y2: height - m.bottom + 4 }),
          label ? svg("text", { x, y: height - m.bottom + 17, "text-anchor": anchor }, label) : null)),
      y.name ? svg("text", { class: "tc-name", x: 0, y: 12 }, y.name) : null,
      x.name ? svg("text", { class: "tc-name", x: width - m.right, y: height - 6, "text-anchor": "end" }, x.name) : null,
      plot, over);
    return { root, plot, over, width, x: across, y: up, left: m.left, right: width - m.right, top: m.top, bottom: height - m.bottom };
  }

  /** Report the pointer over a plot. A mouse needs no button; a finger drags sideways and still scrolls the page. */
  function follow(target, move, leave) {
    target.style.touchAction = "pan-y";
    const report = event => {
      const box = target.getBoundingClientRect();
      move(event.clientX - box.left, event.clientY - box.top);
    };
    target.addEventListener("pointerdown", report);
    target.addEventListener("pointermove", event => {
      if (event.pointerType === "mouse" || event.pressure > 0) report(event);
    });
    if (leave) target.addEventListener("pointerleave", leave);
  }

  /** The style that gives a mark the colour of what it stands for. */
  const color = role => "--tc: var(--tc-" + role + ")";

  /**
   * Lines and shades that explain a plot. `limits` are dashed lines at a value, with their label at the right end or,
   * with `left`, at the left; `bands` shade a stretch of the axis; `marks` are dashed lines at one place on it, with
   * their label on the right, or on the left with `left` or where the right has no room. The label is at the top of the
   * plot, or at the bottom with `low`.
   */
  function annotate(plot, { limits = [], bands = [], marks = [] }) {
    const placed = [];
    /** Whether a label at a height is inside the drawing and clear of the labels before it and of every mark's line. */
    const free = (from, to, y) => from >= 0 && to <= plot.width && marks.every(({ at }) => plot.x(at) < from || plot.x(at) > to) &&
      placed.every(other => to + 4 < other.from || from - 4 > other.to || Math.abs(y - other.y) > 14);
    const note = (x, y, anchor, label) => {
      placed.push(anchor === "end" ? { from: x - wide(label), to: x, y } : { from: x, to: x + wide(label), y });
      plot.over.append(svg("text", { class: "tc-note tc-note-back", x, y, "text-anchor": anchor }, label));
    };
    for (const band of bands) {
      const [from, to] = [band.from, band.to].map(plot.x);
      plot.plot.append(svg("rect", { class: "tc-band", x: from, y: plot.top, width: Math.max(0, to - from), height: plot.bottom - plot.top }));
      if (band.label) note(to - 6, plot.bottom - 8, "end", band.label);
    }
    for (const limit of limits) {
      const y = plot.y(limit.value);
      plot.plot.append(svg("line", { class: "tc-limit", x1: plot.left, x2: plot.right, y1: y, y2: y }));
      if (limit.label) note(limit.left ? plot.left + 8 : plot.right - 4, y + (limit.below ? 15 : -5), limit.left ? "start" : "end", limit.label);
    }
    // From the right end: a label that goes to the left of its line there leaves the next one to find its side.
    for (const mark of [...marks].sort((a, b) => b.at - a.at)) {
      const x = plot.x(mark.at);
      const y = mark.low ? plot.bottom - 12 : plot.top + 12;
      plot.plot.append(svg("line", { class: "tc-mark", x1: x, x2: x, y1: plot.top, y2: plot.bottom }));
      if (!mark.label) continue;
      const right = free(x + 6, x + 6 + wide(mark.label), y);
      const left = free(x - 6 - wide(mark.label), x - 6, y);
      if (mark.left ? left || !right : left && !right) note(x - 6, y, "end", mark.label);
      else note(x + 6, y, "start", mark.label);
    }
  }

  /** The longest of some texts. */
  const longest = texts => texts.reduce((best, text) => text.length > best.length ? text : best, "");

  /** The lowest and the highest value, and null where one is missing: written with as many digits, one of them is longest. */
  function extremes(values) {
    const known = values.filter(value => value !== null);
    return [...known.length ? [Math.min(...known), Math.max(...known)] : [], ...known.length < values.length ? [null] : []];
  }

  /**
   * A text that changes with the cursor. `keep` gives it the room of the longest it can be, so that nothing around it
   * moves, and `show` writes it.
   */
  function reading(tag, name) {
    const text = html(tag, {});
    const node = html("span", { class: "tc-room " + name }, text);
    return { node, keep: longest => { node.dataset.longest = whole(longest); }, show: value => { text.textContent = whole(value); } };
  }

  /**
   * The line above a plot: its name, and every series with its reading at the cursor. `show` writes the readings, and
   * a series says with `longest` which of its own takes the most room.
   */
  function head(name, series) {
    const values = series.map(item => {
      const value = reading("b", "");
      value.keep(item.longest ?? "");
      return value;
    });
    const node = html("p", { class: "tc-head" }, name ? html("span", { class: "tc-head-name" }, name) : null, series.map((item, i) =>
      html("span", { class: "tc-reading" }, html("i", { class: "tc-key tc-key-" + (item.mark ?? "line"), style: color(item.role) }),
        series.length > 1 || item.name !== name ? item.name + " " : null, values[i].node)));
    return { node, show: texts => texts.forEach((text, i) => values[i].show(text)) };
  }

  /** The place of the smallest distance. */
  const closest = distances => distances.reduce((best, distance, i) => distance < distances[best] ? i : best, 0);

  /**
   * Whether a finger or a mouse button moves a slider. That lasts until its release is over, since Firefox moves the
   * slider once more with it, or until a key is pressed: a browser can put the timer off until after that key.
   */
  let held = false;
  addEventListener("pointerdown", () => { held = true; }, true);
  for (const end of ["pointerup", "pointercancel"]) addEventListener(end, () => setTimeout(() => { held = false; }), true);
  addEventListener("keydown", () => { held = false; }, true);

  /**
   * The slider under a chart moves its cursor from the keyboard and with a finger. It counts in the pixels of the plot,
   * so that its thumb stands under the cursor however unevenly the stops lie: `place` takes the plot over it and the x
   * of every stop there, and `set` moves the thumb to one of them.
   */
  function slider(name, change) {
    const input = html("input", { type: "range", step: 0.01, "aria-label": name });
    const node = html("div", { class: "tc-slider" }, input);
    const half = 8; // of the thumb, whose middle keeps that far from the ends of the input
    let stops = [];
    let at = 0;
    input.addEventListener("input", () => {
      const x = input.valueAsNumber;
      // Of the stops at one place it is the one nearest to the last, so that a drag from either side reaches its own.
      const near = closest(stops.map((stop, i) => Math.abs(stop - x) + Math.abs(i - at) * 1e-6));
      // An arrow key and a screen reader move the thumb by one step, which asks for the next stop.
      change(near === at && !held ? at + Math.sign(x - stops[at]) : near);
    });
    return {
      node,
      place(plot, places) {
        stops = places;
        input.min = plot.left;
        input.max = plot.right;
        node.style.paddingInline = plot.left - half + "px " + (plot.width - plot.right - half) + "px";
      },
      set(stop, spoken) {
        at = stop;
        input.value = stops[stop];
        input.setAttribute("aria-valuetext", spoken);
      },
    };
  }

  /** A set of radio buttons drawn as one segmented control. */
  function choice({ label, options, value, change }) {
    const name = "tc-choice-" + (choice.count = (choice.count ?? 0) + 1);
    return html("fieldset", { class: "tc-choice" }, html("legend", {}, label), html("div", {}, options.map(option => {
      const input = html("input", { type: "radio", name, value: option.value, checked: option.value === value });
      input.addEventListener("change", () => change(option.value));
      return html("label", {}, input, html("span", {}, option.label));
    })));
  }

  /**
   * The switches above a chart, each {name, options, at}. An item with `when` is shown for those options alone: one
   * entry per switch, an option's place or a list of them, and null for any.
   */
  function switches(choices = [], change) {
    const chosen = choices.map(item => item.at ?? 0);
    return {
      node: choices.length ? html("div", { class: "tc-controls" }, choices.map((item, i) => choice({
        label: item.name, value: chosen[i], options: item.options.map((label, value) => ({ label, value })),
        change: value => { chosen[i] = value; change(); },
      }))) : null,
      shown: item => !item.when || item.when.every((wanted, i) => wanted === null || [].concat(wanted).includes(chosen[i])),
    };
  }

  /** The series of a chart with their marks; `mark` is line, dash, fill or dot. */
  function legend(items) {
    return html("ul", { class: "tc-legend" }, items.map(item => html("li", {},
      html("i", { class: "tc-key tc-key-" + (item.mark ?? "line"), style: color(item.role) }), item.label)));
  }

  /** Draw every figure of one kind, and again whenever its width changes. `render` returns the drawing function. */
  function define(kind, render) {
    for (const figure of document.querySelectorAll('.tmhp-chart[data-chart="' + kind + '"]')) {
      const view = figure.querySelector(".tc-view");
      fetch(new URL(figure.dataset.src, document.baseURI)).then(response => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      }).then(data => {
        const draw = render(view, data, figure);
        let drawn = 0;
        new ResizeObserver(([entry]) => {
          const width = Math.floor(entry.contentRect.width);
          if (width && width !== drawn) draw(drawn = width);
        }).observe(view);
        figure.classList.add("is-ready");
      }).catch(error => {
        // The table under the chart still has the values.
        console.error("Chart " + figure.dataset.src + ": " + error.message);
        view.replaceChildren(html("p", { role: "status" }, "The chart did not load. Its values are in the table below."));
        figure.classList.add("has-failed");
      });
    }
  }

  return { define, whole, svg, html, number, ticks, scale, line, steps, frame, follow, color, annotate, longest, extremes, reading, head, closest, slider, choice, switches, legend };
})();
