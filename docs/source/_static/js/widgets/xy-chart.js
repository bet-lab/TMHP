/**
 * Curves and points over one quantity, in one plot or in several that share its axis.
 *
 * The data file gives `x` ({name, unit, digits, domain, ticks, log, duration, title}), `panels` (name, unit, digits,
 * domain, ticks, zero, log, height and limits of each) and `series` ({name, role, panel, x, y}). A series is a line, `dash` dashes it,
 * `dashed` ([from, to] pairs of `x`) dashes stretches of it, `open: "start"` or `"end"` puts an open point where it stops,
 * `base` fills it down to a second curve and `label` names it at its end. `draw: "dots"` makes it points instead, each
 * with a `text` that says what it is; `labels` writes a word at each, on the side `sides` names (left, right, above,
 * below). `choices` ({name, options, at}) are switches above the plots; a panel, series, limit, band or mark with
 * `when` is shown for those options alone, one entry per switch and null for any. `x` can be a list of axes with
 * `when`, each with its `domain` and the `at` its cursor starts at, where a switch changes what the curves are drawn over.
 * `notes` ({text, when}) say above the plots what the chosen options come to.
 */
(() => {
  "use strict";
  const { define, whole, svg, html, number, line, frame, follow, color, annotate, longest, extremes, reading, head, closest, slider, switches } = window.tmhpCharts;

  /** A range that holds a panel's values whatever the switches say, so that the axis stays put. */
  function domain(panel, series) {
    if (panel.domain) return panel.domain;
    const values = series.flatMap(item => item.y.concat(item.base ?? [])).filter(value => value !== null)
      .concat((panel.limits ?? []).map(limit => limit.value));
    const low = Math.min(...values, panel.zero ? 0 : Infinity);
    const high = Math.max(...values);
    if (panel.log) return [low / 1.15, high * 1.15];
    const room = (high - low || 1) * 0.08;
    return [panel.zero ? low : low - room, high + room];
  }

  /** The height of a curve at `x`, between the points on either side; null where it has none. */
  function read({ x: xs, y: ys }, x) {
    const i = xs.findIndex(value => value >= x);
    if (i < 0) return null;
    if (xs[i] === x) return ys[i];
    if (!i || ys[i] === null || ys[i - 1] === null) return null;
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1]);
  }

  /** The points of a curve in pixels, cut into stretches that are drawn solid or dashed. */
  function stretches(points, xs, dashed = []) {
    const parts = [];
    for (let i = 1; i < points.length; i++) {
      const dash = dashed.some(([from, to]) => xs[i - 1] >= from && xs[i] <= to);
      if (parts.at(-1)?.dash !== dash) parts.push({ dash, points: [points[i - 1]] });
      parts.at(-1).points.push(points[i]);
    }
    return parts;
  }

  /** Seconds as people say them. */
  function duration(seconds) {
    const [size, one, many = one] = [[31536000, "year", "years"], [86400, "day", "days"], [3600, "h"], [60, "min"]]
      .find(([size]) => seconds >= size * 0.999) ?? [1, "s"];
    const value = seconds / size;
    const text = number(value, value < 10 && Math.abs(value - Math.round(value)) > 0.04 ? 1 : 0);
    return text + " " + (text === "1" ? one : many);
  }

  /** Heights for labels that want to stand at `wanted`, sorted, moved apart as little as a line's height needs. */
  function spread(wanted, gap = 15) {
    const groups = [];
    wanted.forEach(height => {
      groups.push({ sum: height, count: 1 });
      for (let i = groups.length - 1; i > 0; i--) {
        const [above, below] = [groups[i - 1], groups[i]];
        const reach = (above.count + below.count) / 2 * gap;
        if (below.sum / below.count - above.sum / above.count >= reach) break;
        above.sum += below.sum;
        above.count += below.count;
        groups.pop();
      }
    });
    return groups.flatMap(({ sum, count }) => Array.from({ length: count }, (_, i) => sum / count + (i - (count - 1) / 2) * gap));
  }

  /** Where the word at a point stands: its offset and the end it is anchored at. */
  const SIDES = { left: [-9, -4, "end"], right: [9, -5, "start"], above: [0, -10, "middle"], below: [3, 19, "start"] };

  define("xy-chart", (view, data) => {
    const controls = switches(data.choices, () => render(drawn));
    const shown = controls.shown;
    const inPanel = (index, items = data.series) => items.filter(item => (item.panel ?? 0) === index);
    const withUnit = (value, { digits = 1, unit }) => value === null ? "–" : number(value, digits) + (unit ? " " + unit : "");
    const axes = [].concat(data.x);
    let axis = axes.find(shown);
    const readX = value => axis.duration ? duration(value) : withUnit(value, axis);
    const ranges = data.panels.map((panel, i) => domain(panel, inPanel(i)));
    /** The axis covers every point; points, unlike curves, keep off its ends. */
    const xDomain = () => axis.domain ?? (() => {
      const xs = data.series.flatMap(item => item.x);
      const [low, high] = [Math.min(...xs), Math.max(...xs)];
      const room = data.series.some(item => item.draw === "dots") ? 0.04 : 0;
      return axis.log ? [low * (low / high) ** room, high * (high / low) ** room] : [low - (high - low) * room, high + (high - low) * room];
    })();
    const note = data.notes && html("p", { class: "tc-now-line" });
    const now = reading("output", "tc-now");
    const picked = reading("span", "tc-picked");
    const plots = html("div", { class: "tc-plots" });
    const cursor = slider(axis.name, i => select(i));
    view.replaceChildren(...[controls.node, note, html("p", { class: "tc-now-line" }, now.node, picked.node), plots, cursor.node].filter(Boolean));

    let drawn = 0;
    let at = axis.at ?? data.at;
    let select = () => {};

    function render(width) {
      drawn = width;
      const chosen = axes.find(shown);
      if (chosen !== axis) at = chosen.at ?? at;
      axis = chosen;
      const title = axis.title !== undefined ? axis.title : axis.name + (axis.unit ? " [" + axis.unit + "]" : "");
      if (note) note.textContent = whole(data.notes.filter(shown).map(item => item.text).join(" "));
      const visible = data.series.filter(shown);
      const curves = visible.filter(item => item.draw !== "dots");
      const dots = visible.filter(item => item.draw === "dots").flatMap(item => item.x.map((x, i) => ({ item, x, y: item.y[i], text: item.text?.[i], label: item.labels?.[i], side: item.sides?.[i] })))
        .filter(dot => dot.y !== null).sort((a, b) => a.x - b.x).map((dot, order) => ({ ...dot, order }));
      // The cursor stops where the curves have points or, on a chart of points alone, at each of them.
      const stops = curves.length ? [...new Set(curves.flatMap(item => item.x))].sort((a, b) => a - b) : dots.map(dot => dot.x);
      const place = x => axis.name + " " + readX(x);
      /** What a point says: beside curves, whose reading is above the plot, its own value too. */
      const about = dot => curves.length ? [dot.text, withUnit(dot.y, data.panels[dot.item.panel ?? 0]) + " at " + readX(dot.x)].filter(Boolean).join(": ") : dot.text ?? "";
      now.keep(longest(stops.map(place)));
      picked.keep(longest(dots.map(about)));
      const columns = width >= 560 ? data.columns ?? 1 : 1;
      const each = Math.floor((width - 24 * (columns - 1)) / columns);
      plots.style.gridTemplateColumns = "repeat(" + columns + ", minmax(0, 1fr))";

      const panels = data.panels.map((panel, index) => ({ panel, index })).filter(({ panel }) => shown(panel));
      const drawings = panels.map(({ panel, index }, place) => {
        const mine = inPanel(index, curves);
        // Points that carry their own words need no entry in the line above the plot.
        const named = inPanel(index, visible).filter(item => !item.labels);
        const top = head(panel.name, named.map(item => ({
          ...item,
          mark: item.draw === "dots" ? "dot" : item.dash ? "dash" : "line",
          // Points beside curves have no reading.
          longest: item.draw === "dots" && curves.length ? "" : longest(extremes(item.y).map(value => withUnit(value, panel))),
        })));
        const foot = columns > 1 || place === panels.length - 1;
        const plot = frame({
          width: each,
          height: (panel.height ?? (panels.length > 1 ? 150 : 240)) + (foot ? 34 : 0),
          x: { domain: xDomain(), ticks: axis.ticks, log: axis.log, bare: !foot, format: axis.duration ? duration : undefined, name: foot ? title : null },
          y: { domain: ranges[index], ticks: panel.ticks, log: panel.log },
          margin: { right: data.right ?? 12 },
        });
        annotate(plot, {
          limits: (panel.limits ?? []).filter(shown),
          bands: (data.bands ?? []).filter(shown).map(band => place ? { ...band, label: null } : band),
          marks: inPanel(index, data.marks ?? []).filter(shown),
        });
        const ends = [];
        for (const item of mine) {
          const points = item.x.map((x, i) => item.y[i] === null ? null : [plot.x(x), plot.y(item.y[i])]);
          if (item.base) {
            const back = item.x.map((x, i) => [plot.x(x), plot.y(item.base[i])]).reverse();
            plot.plot.append(svg("path", { class: "tc-area", d: line(points) + line(back).replace("M", "L") + "Z", style: color(item.role) }));
          }
          for (const part of item.dashed ? stretches(points, item.x, item.dashed) : [{ dash: item.dash, points }]) {
            plot.plot.append(svg("path", { class: "tc-series" + (part.dash ? " tc-dash" : ""), d: line(part.points), style: color(item.role) }));
          }
          const stop = item.open && (item.open === "start" ? points.find(Boolean) : points.findLast(Boolean));
          if (stop) plot.over.append(svg("circle", { class: "tc-open", cx: stop[0], cy: stop[1], r: 4.5, style: color(item.role) }));
          const last = points.findLast(Boolean);
          if (item.label && last) ends.push({ text: item.label === true ? item.name : item.label, x: last[0], y: last[1] });
        }
        const heights = spread(ends.sort((a, b) => a.y - b.y).map(end => end.y));
        plot.over.append(...ends.map((end, i) => svg("text", {
          class: "tc-note tc-note-back", x: data.right ? end.x + 7 : end.x, y: heights[i] + (data.right ? 4 : -7), "text-anchor": data.right ? "start" : "end",
        }, end.text)));
        const points = dots.filter(dot => (dot.item.panel ?? 0) === index).map(dot => ({ ...dot, px: plot.x(dot.x), py: plot.y(dot.y) }));
        plot.plot.append(...points.map(dot => svg("circle", { class: "tc-point", cx: dot.px, cy: dot.py, r: 3.5, style: color(dot.item.role) })));
        plot.over.append(...points.filter(dot => dot.label).map(dot => {
          const [across, down, anchor] = SIDES[dot.side ?? "above"];
          return svg("text", { class: "tc-note tc-note-back", x: dot.px + across, y: dot.py + down, "text-anchor": anchor }, dot.label);
        }));

        const rule = svg("rect", { class: "tc-cursor", y: plot.top - 4, width: 1, height: plot.bottom - plot.top + 4, visibility: curves.length ? null : "hidden" });
        const handles = mine.map(item => svg("circle", { class: "tc-dot", r: 4.5, style: color(item.role) }));
        const ring = svg("circle", { class: "tc-ring", r: 7, visibility: "hidden" });
        plot.over.append(rule, ...handles, ring);

        /** Ring a point if it is of this plot, and no other. */
        const mark = dot => {
          const mine = dot && points.find(point => point.order === dot.order);
          ring.setAttribute("visibility", mine ? "visible" : "hidden");
          if (mine) { ring.setAttribute("cx", mine.px); ring.setAttribute("cy", mine.py); }
        };
        follow(plot.root, (px, py) => {
          const distances = points.map(dot => Math.hypot(dot.px - px, dot.py - py));
          const near = distances.length ? closest(distances) : -1;
          if (curves.length) {
            select(closest(stops.map(stop => Math.abs(plot.x(stop) - px))), distances[near] < 14 ? points[near] : null);
          } else if (distances[near] < 30) {
            select(points[near].order);
          }
        });
        return {
          plot,
          node: html("div", { class: "tc-panel" }, top.node, html("div", { class: "tc-holder" }, plot.root)),
          move(x, dot) {
            rule.setAttribute("x", plot.x(x) - 0.5);
            const values = mine.map(item => read(item, x));
            handles.forEach((handle, i) => {
              handle.setAttribute("visibility", values[i] === null ? "hidden" : "visible");
              if (values[i] !== null) { handle.setAttribute("cx", plot.x(x)); handle.setAttribute("cy", plot.y(values[i])); }
            });
            mark(dot);
            const texts = named.map(item => item.draw !== "dots" ? withUnit(values[mine.indexOf(item)], panel)
              : !curves.length && item === dot?.item ? withUnit(dot.y, panel) : "");
            top.show(texts);
            return named.map((item, i) => texts[i] && item.name + " " + texts[i]).filter(Boolean);
          },
        };
      });
      plots.replaceChildren(...drawings.map(drawing => drawing.node));
      cursor.place(drawings[0].plot, stops.map(drawings[0].plot.x));

      // Beside curves a point is picked by the pointer alone, and let go when the cursor moves on or a switch changes.
      select = (i, near = null) => {
        const stop = Math.max(0, Math.min(stops.length - 1, i));
        at = stops[stop];
        now.show(place(at));
        const dot = curves.length ? near : dots[stop];
        picked.show(dot ? about(dot) : "");
        const spoken = drawings.flatMap(drawing => drawing.move(at, dot));
        cursor.set(stop, [dot && about(dot), place(at), ...spoken].filter(Boolean).join(", "));
      };
      select(at === undefined ? Math.floor(stops.length / 2) : closest(stops.map(stop => Math.abs(stop - at))));
    }
    return render;
  });
})();
