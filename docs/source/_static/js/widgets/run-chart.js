/**
 * A simulation run over time: one plot per quantity on a shared time axis, with a cursor that reads them all.
 *
 * The data file gives `time` ({start, step, count, unit, ticks, name, clock, at}) and `panels`. A panel has a name,
 * a unit and series; a series holds one value per step, or one more when `ends` says it is read at the steps' ends.
 * A panel may have `limits`, dashed lines with a label at the right or, with `left`, at the left. `bands` shade a
 * stretch of time and `events` mark a moment.
 */
(() => {
  "use strict";
  const { define, svg, html, number, line, steps, frame, follow } = window.tmhpCharts;
  const MARGIN = { left: 46, right: 12 };

  /** A range that holds every value and limit, with a little room above the highest curve. */
  function domain(panel) {
    if (panel.domain) return panel.domain;
    const values = panel.series.flatMap(series => series.values).filter(value => value !== null);
    const all = values.concat((panel.limits ?? []).map(limit => limit.value));
    const high = Math.max(...all);
    const low = Math.min(...all, panel.zero === false ? Infinity : 0);
    const room = (high - low || 1) * 0.08;
    return [panel.zero === false ? low - room : low, high + room];
  }

  define("run-chart", (view, data) => {
    const time = data.time;
    const edge = i => time.start + i * time.step;
    const clock = hours => {
      const minutes = Math.round(hours * 60);
      return String(Math.floor(minutes / 60)).padStart(2, "0") + ":" + String(minutes % 60).padStart(2, "0");
    };
    const long = time.clock && time.step * 60 >= 5;
    const readTime = i => long ? clock(edge(i)) + "–" + clock(edge(i + 1))
      : time.clock ? clock(edge(i)) : number(edge(i), time.digits ?? 0) + " " + time.unit;
    let selected = time.at ?? 0;
    let update = () => {};

    const now = html("output", { class: "rc-now" });
    const slider = html("input", { type: "range", min: 0, max: time.count - 1, step: 1, "aria-label": time.name });
    const panels = data.panels.map(panel => {
      const readings = panel.series.map(series => html("b", {}));
      const head = html("p", { class: "rc-head" }, html("span", { class: "rc-name" }, panel.name),
        panel.series.map((series, i) => html("span", { class: "rc-reading" },
          html("i", { class: "tc-key", style: "--tc: var(--tc-" + series.role + ")" }),
          panel.series.length > 1 || series.name !== panel.name ? series.name + " " : null, readings[i])));
      const holder = html("div", { class: "rc-plot" });
      return { panel, readings, holder, node: html("div", { class: "rc-panel" }, head, holder), range: domain(panel) };
    });
    view.replaceChildren(html("p", { class: "rc-time" }, now), ...panels.map(item => item.node),
      html("div", { class: "rc-slider" }, slider));

    slider.addEventListener("input", () => select(slider.valueAsNumber));

    /** Move the cursor to one step and write what every series has there. */
    function select(step) {
      selected = Math.max(0, Math.min(time.count - 1, step));
      slider.value = String(selected);
      now.textContent = readTime(selected);
      const spoken = panels.flatMap(({ panel, readings }) => panel.series.map((series, i) => {
        const value = series.values[series.ends ? selected + 1 : selected];
        readings[i].textContent = value === null ? series.missing ?? "–" : number(value, panel.digits ?? 1) + " " + panel.unit;
        return series.name + " " + readings[i].textContent;
      }));
      slider.setAttribute("aria-valuetext", [now.textContent, ...spoken].join(", "));
      update();
    }

    return width => {
      const cursors = panels.map(({ panel, holder, range }, index) => {
        const last = index === panels.length - 1;
        const plot = frame({
          width,
          height: (width < 480 ? 104 : 124) + (last ? 20 : 0),
          x: { domain: [edge(0), edge(time.count)], ticks: time.ticks, bare: !last, format: time.clock ? clock : undefined },
          y: { domain: range },
          margin: MARGIN,
        });
        const edges = Array.from({ length: time.count + 1 }, (_, i) => plot.x(edge(i)));
        for (const band of data.bands ?? []) {
          const [from, to] = [plot.x(band.from), plot.x(band.to)];
          plot.plot.append(svg("rect", { class: "rc-band", x: from, y: plot.top, width: to - from, height: plot.bottom - plot.top }));
          if (!index && band.label) {
            plot.over.append(svg("text", { class: "tc-note tc-note-back", x: to - 6, y: plot.bottom - 8, "text-anchor": "end" }, band.label));
          }
        }
        for (const limit of panel.limits ?? []) {
          const y = plot.y(limit.value);
          plot.plot.append(svg("line", { class: "tc-limit", x1: plot.left, x2: plot.right, y1: y, y2: y }));
          plot.over.append(svg("text", {
            class: "tc-note tc-note-back", x: limit.left ? plot.left + 8 : plot.right - 4, y: y + (limit.below ? 15 : -5), "text-anchor": limit.left ? "start" : "end",
          }, limit.label));
        }
        for (const series of panel.series) {
          const heights = series.values.map(value => value === null ? null : plot.y(value));
          const path = series.ends ? line(heights.map((y, i) => y === null ? null : [edges[i], y]))
            : series.draw === "line" ? line(heights.map((y, i) => y === null ? null : [(edges[i] + edges[i + 1]) / 2, y]))
              : steps(edges, heights);
          plot.plot.append(svg("path", { class: "tc-series", d: path, style: "--tc: var(--tc-" + series.role + ")" }));
        }
        if (!index) {
          for (const event of data.events ?? []) {
            const x = plot.x(event.at);
            plot.over.append(svg("text", {
              class: "tc-note tc-note-back", x: x + (event.left ? -6 : 6), y: plot.top + 12, "text-anchor": event.left ? "end" : "start",
            }, event.label));
            plot.plot.append(svg("line", { class: "rc-event", x1: x, x2: x, y1: plot.top, y2: plot.bottom }));
          }
        }
        // The cursor is a line, or a shaded step where the steps are wide enough to see.
        const wide = edges[1] - edges[0] >= 6;
        const rule = svg("rect", { class: wide ? "rc-step" : "rc-rule", y: plot.top - 4, height: plot.bottom - plot.top + 4, width: wide ? edges[1] - edges[0] : 1 });
        const dots = panel.series.map(series => svg("circle", { class: "tc-dot", r: 4.5, style: "--tc: var(--tc-" + series.role + ")" }));
        plot.over.append(rule, ...dots);
        follow(plot.root, x => select(Math.floor((plot.x.invert(x) - edge(0)) / time.step)));
        holder.replaceChildren(plot.root);
        return () => {
          rule.setAttribute("x", wide ? edges[selected] : (edges[selected] + edges[selected + 1] - 1) / 2);
          panel.series.forEach((series, i) => {
            const value = series.values[series.ends ? selected + 1 : selected];
            const x = series.ends ? edges[selected + 1] : (edges[selected] + edges[selected + 1]) / 2;
            dots[i].setAttribute("visibility", value === null ? "hidden" : "visible");
            if (value !== null) {
              dots[i].setAttribute("cx", x);
              dots[i].setAttribute("cy", plot.y(value));
            }
          });
        };
      });
      update = () => cursors.forEach(move => move());
      select(selected);
    };
  });
})();
