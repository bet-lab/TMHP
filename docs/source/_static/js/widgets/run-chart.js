/**
 * A simulation run over time: one plot per quantity on a shared time axis, with a cursor that reads them all.
 *
 * The data file gives `time` ({start, step, count, unit, ticks, name, clock, each, at}) and `panels`. `each` names a
 * step by its number ("Day" reads "Day 1", "Day 2"), where a clock time or an amount of time would not. A panel has a name,
 * a unit and series; a series holds one value per step, or one more when `ends` says it is read at the steps' ends.
 * A panel may have `domain`, `ticks` and `limits`; `bands` shade a stretch of time and `events` mark a moment, both in
 * the time's unit.
 * `choices` ({name, options, at}) are switches above the plots; a panel, series, limit, band or event with `when` is
 * shown for those options alone, one entry per switch and null for any.
 */
(() => {
  "use strict";
  const { define, svg, html, number, line, steps, frame, follow, color, annotate, longest, extremes, reading, head, slider, switches } = window.tmhpCharts;
  const MARGIN = { left: 46, right: 12 };

  /** A range that holds a panel's values and limits whatever the switches say, with a little room above the highest. */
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
    const readTime = i => time.each ? time.each + " " + (i + 1) : long ? clock(edge(i)) + "–" + clock(edge(i + 1))
      : time.clock ? clock(edge(i)) : number(edge(i), time.digits ?? 0) + " " + time.unit;
    const ranges = new Map(data.panels.map(panel => [panel, domain(panel)]));
    const now = reading("output", "tc-now");
    now.keep(longest([0, time.count - 1].map(readTime)));
    const plots = html("div", { class: "tc-plots" });
    const cursor = slider(time.name, step => select(step));
    const { node: controls, shown } = switches(data.choices, () => render(drawn));
    view.replaceChildren(...[controls, html("p", { class: "tc-now-line" }, now.node), plots, cursor.node].filter(Boolean));

    let drawn = 0;
    let selected = time.at ?? 0;
    let select = () => {};

    function render(width) {
      drawn = width;
      const panels = data.panels.filter(shown);
      const drawings = panels.map((panel, index) => {
        const mine = panel.series.filter(shown);
        const last = index === panels.length - 1;
        const write = series => value => value === null ? series.missing ?? "–" : number(value, panel.digits ?? 1) + " " + panel.unit;
        const top = head(panel.name, mine.map(series => ({ ...series, longest: longest(extremes(series.values).map(write(series))) })));
        const plot = frame({
          width,
          height: (width < 480 ? 104 : 124) + (last ? 20 : 0),
          x: { domain: [edge(0), edge(time.count)], ticks: time.ticks, bare: !last, format: time.clock ? clock : undefined },
          y: { domain: ranges.get(panel), ticks: panel.ticks },
          margin: MARGIN,
        });
        const edges = Array.from({ length: time.count + 1 }, (_, i) => plot.x(edge(i)));
        annotate(plot, {
          bands: (data.bands ?? []).filter(shown).map(band => index ? { ...band, label: null } : band),
          limits: (panel.limits ?? []).filter(shown),
          marks: index ? [] : (data.events ?? []).filter(shown),
        });
        for (const series of mine) {
          const heights = series.values.map(value => value === null ? null : plot.y(value));
          const path = series.ends ? line(heights.map((y, i) => y === null ? null : [edges[i], y]))
            : series.draw === "line" ? line(heights.map((y, i) => y === null ? null : [(edges[i] + edges[i + 1]) / 2, y]))
              : steps(edges, heights);
          plot.plot.append(svg("path", { class: "tc-series" + (series.dash ? " tc-dash" : ""), d: path, style: color(series.role) }));
        }
        // The cursor is a line, or a shaded step where the steps are wide enough to see.
        const wide = edges[1] - edges[0] >= 6;
        const rule = svg("rect", {
          class: wide ? "tc-cursor-step" : "tc-cursor", y: plot.top - 4, height: plot.bottom - plot.top + 4, width: wide ? edges[1] - edges[0] : 1,
        });
        const dots = mine.map(series => svg("circle", { class: "tc-dot", r: 4.5, style: color(series.role) }));
        plot.over.append(rule, ...dots);
        follow(plot.root, x => select(Math.floor((plot.x.invert(x) - edge(0)) / time.step)));
        return {
          plot,
          node: html("div", { class: "tc-panel" }, top.node, html("div", { class: "tc-holder" }, plot.root)),
          /** Move the cursor to the selected step and write what every series has there. */
          move() {
            rule.setAttribute("x", wide ? edges[selected] : (edges[selected] + edges[selected + 1] - 1) / 2);
            const texts = mine.map((series, i) => {
              const value = series.values[series.ends ? selected + 1 : selected];
              dots[i].setAttribute("visibility", value === null ? "hidden" : "visible");
              if (value !== null) {
                dots[i].setAttribute("cx", series.ends ? edges[selected + 1] : (edges[selected] + edges[selected + 1]) / 2);
                dots[i].setAttribute("cy", plot.y(value));
              }
              return write(series)(value);
            });
            top.show(texts);
            return texts.map((text, i) => mine[i].name + " " + text);
          },
        };
      });
      plots.replaceChildren(...drawings.map(drawing => drawing.node));
      cursor.place(drawings[0].plot, Array.from({ length: time.count }, (_, i) => drawings[0].plot.x(edge(i + 0.5))));

      select = step => {
        selected = Math.max(0, Math.min(time.count - 1, step));
        now.show(readTime(selected));
        const spoken = drawings.flatMap(drawing => drawing.move());
        cursor.set(selected, [readTime(selected), ...spoken].join(", "));
      };
      select(selected);
    }
    return render;
  });
})();
