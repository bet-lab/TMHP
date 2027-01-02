/**
 * Compressor efficiency map explorer (#253).
 *
 * Draws TMHP's default compressor maps (η_v, η_ov, f_loss) from
 * `_static/data/compressor-maps.json`, evaluated by the pure module
 * `compressor-map-model.js` (the same rules the agreement test checks).
 * Contract: docs/notes/compressor-map-widget-contract.md.
 *
 * No D3: the self-hosted bundle has no contours or colour interpolators,
 * and the widget only needs a log/linear axis, a marching-squares contour
 * pass and a piecewise colour ramp, all written here in plain SVG/canvas.
 *
 * Usage: `mount(rootElement, data)`.
 */
import { evaluate as evaluateMaps, stateAt, peakAt, rpRangeAt, hullExtent } from "./compressor-map-model.js";

const SVG_NS = "http://www.w3.org/2000/svg";

const QUANTITIES = ["eta_ov", "eta_v", "f_loss"];
const PANEL_ORDER = ["eta_v", "eta_ov", "f_loss"];
const SYMBOL = { eta_v: "η_{v}", eta_ov: "η_{ov}", f_loss: "f_{loss}" };
const NAME = {
    eta_v: "Volumetric efficiency",
    eta_ov: "Overall efficiency",
    f_loss: "Heat-loss share",
};
const SPEEDS = [30, 50, 70, 90, 110];
const T_DEFAULT = 0;
const N_AXIS = [15, 120];
const MEASURED_BAND_K = 2.5;

// Single-hue ordinal ramps, low speed -> high speed (light / dark page).
const RAMP = {
    violet: {
        light: ["#a78bfa", "#8b5cf6", "#7c3aed", "#6d28d9", "#4c1d95"],
        dark: ["#7c3aed", "#8b5cf6", "#a78bfa", "#c4b5fd", "#ede9fe"],
    },
    teal: {
        light: ["#2dd4bf", "#14b8a6", "#0d9488", "#0f766e", "#134e4a"],
        dark: ["#0d9488", "#14b8a6", "#2dd4bf", "#5eead4", "#ccfbf1"],
    },
};
// Blue sequential heat ramp, low -> high.
const HEAT = {
    light: ["#f0f6ff", "#dbeafe", "#bfdbfe", "#93c5fd", "#60a5fa", "#3b82f6", "#2563eb", "#1d4ed8", "#1e40af", "#1e3a8a"],
    dark: ["#0f1a3a", "#172554", "#1e3a8a", "#1e40af", "#1d4ed8", "#2563eb", "#3b82f6", "#60a5fa", "#93c5fd", "#c7defe"],
};

// ---------------------------------------------------------------- helpers

function el(tag, attrs = {}, parent = null) {
    const node = tag.startsWith("svg:")
        ? document.createElementNS(SVG_NS, tag.slice(4))
        : document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined) continue;
        if (k === "text") node.textContent = v;
        else if (k === "class") node.setAttribute("class", v);
        else node.setAttribute(k, v);
    }
    if (parent) parent.appendChild(node);
    return node;
}

function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/** `r_{p}` -> `r<sub>p</sub>` (input escaped first). */
function rich(s) {
    return escapeHtml(s).replace(/_\{([^}]*)\}/g, "<sub>$1</sub>");
}

/** Fill an SVG <text> with `r_{p}`-style markup as tspans. */
function svgRich(textNode, s) {
    const parts = s.split(/(_\{[^}]*\})/);
    for (const part of parts) {
        if (!part) continue;
        const m = part.match(/^_\{([^}]*)\}$/);
        if (m) {
            el("svg:tspan", { "baseline-shift": "sub", "font-size": "0.78em", text: m[1] }, textNode);
        } else {
            el("svg:tspan", { text: part }, textNode);
        }
    }
    return textNode;
}

function axisLabel(q) {
    return `${NAME[q]} (${SYMBOL[q]})`;
}

const MINUS = "−";
function fmt(v, digits = 3) {
    if (v === null || v === undefined || !Number.isFinite(v)) return "—";
    const s = v.toFixed(digits);
    return s.startsWith("-") ? MINUS + s.slice(1) : s;
}
function fmtSigned(v, digits = 3) {
    if (!Number.isFinite(v)) return "—";
    const s = Math.abs(v).toFixed(digits);
    return (v < 0 ? MINUS : "+") + s;
}
function fmtT(t) {
    return t < 0 ? MINUS + Math.abs(t) : String(t);
}

function niceStep(span, count) {
    const raw = span / Math.max(1, count);
    const mag = 10 ** Math.floor(Math.log10(raw));
    const r = raw / mag;
    const m = r < 1.5 ? 1 : r < 2.25 ? 2 : r < 3.5 ? 2.5 : r < 7.5 ? 5 : 10;
    return m * mag;
}
function ticksBetween(lo, hi, step) {
    const out = [];
    const start = Math.ceil(lo / step - 1e-9);
    for (let k = start; k * step <= hi + step * 1e-9; k++) out.push(+(k * step).toPrecision(12));
    return out;
}
/** The decimals a tick needs to be written in full: 0.05 -> 2, 0.025 -> 3. */
export function decimalsOf(value) {
    let decimals = 0;
    const cut = (v) => Math.abs(v - Math.round(v)) > 1e-9 * Math.abs(v);
    while (decimals < 12 && cut(value * 10 ** decimals)) decimals++;
    return decimals;
}

/**
 * The pointer in the units an SVG is drawn in. They are not client pixels
 * where the page is narrower than the drawing: the CSS shrinks it to its box.
 */
function pointerIn(svg, ev) {
    const p = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(svg.getScreenCTM().inverse());
    return [p.x, p.y];
}

/** The place of a mark of the drawing in the window. */
function clientAt(svg, x, y) {
    const p = new DOMPoint(x, y).matrixTransform(svg.getScreenCTM());
    return [p.x, p.y];
}

/** Read an SVG under the pointer. A finger that lifts has not left: what it read stays until the next touch. */
function follow(svg, read, leave) {
    svg.addEventListener("pointermove", read);
    svg.addEventListener("pointerdown", read);
    svg.addEventListener("pointerleave", (ev) => { if (ev.pointerType !== "touch") leave(); });
}

function linear(d0, d1, r0, r1) {
    const f = (v) => r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);
    f.invert = (p) => d0 + ((p - r0) / (r1 - r0)) * (d1 - d0);
    return f;
}
function logScale(d0, d1, r0, r1) {
    const l0 = Math.log(d0), l1 = Math.log(d1);
    const f = (v) => r0 + ((Math.log(v) - l0) / (l1 - l0)) * (r1 - r0);
    f.invert = (p) => Math.exp(l0 + ((p - r0) / (r1 - r0)) * (l1 - l0));
    return f;
}

function hexToRgb(h) {
    const n = parseInt(h.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function makeRamp(stops) {
    const rgb = stops.map(hexToRgb);
    return (t) => {
        const u = Math.min(1, Math.max(0, t)) * (rgb.length - 1);
        const i = Math.min(rgb.length - 2, Math.floor(u));
        const f = u - i;
        const a = rgb[i], b = rgb[i + 1];
        return [0, 1, 2].map((k) => Math.round(a[k] + (b[k] - a[k]) * f));
    };
}
const rgbCss = (c) => `rgb(${c[0]},${c[1]},${c[2]})`;

function isDarkPage() {
    const html = document.documentElement;
    if (html.classList.contains("dark")) return true;
    if (html.classList.contains("light")) return false;
    const mode = html.getAttribute("data-color-mode") || html.getAttribute("data-theme");
    if (mode === "dark") return true;
    if (mode === "light") return false;
    return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
}

/**
 * Marching squares on a row-major grid (values at cell-centre samples).
 * Returns segments [[x0, y0, x1, y1], ...] in grid index units.
 */
function contourSegments(values, nx, ny, level) {
    const segs = [];
    const at = (i, j) => values[j * nx + i];
    const lerp = (a, b) => (level - a) / (b - a);
    for (let j = 0; j < ny - 1; j++) {
        for (let i = 0; i < nx - 1; i++) {
            const v0 = at(i, j), v1 = at(i + 1, j), v2 = at(i + 1, j + 1), v3 = at(i, j + 1);
            if (![v0, v1, v2, v3].every(Number.isFinite)) continue;
            const c = (v0 >= level ? 1 : 0) | (v1 >= level ? 2 : 0) | (v2 >= level ? 4 : 0) | (v3 >= level ? 8 : 0);
            if (c === 0 || c === 15) continue;
            const top = [i + lerp(v0, v1), j];
            const right = [i + 1, j + lerp(v1, v2)];
            const bottom = [i + lerp(v3, v2), j + 1];
            const left = [i, j + lerp(v0, v3)];
            const add = (a, b) => segs.push([a[0], a[1], b[0], b[1]]);
            const centreHigh = (v0 + v1 + v2 + v3) / 4 >= level;
            switch (c) {
                case 1: case 14: add(left, top); break;
                case 2: case 13: add(top, right); break;
                case 3: case 12: add(left, right); break;
                case 4: case 11: add(right, bottom); break;
                case 6: case 9: add(top, bottom); break;
                case 7: case 8: add(left, bottom); break;
                case 5:
                    if (centreHigh) { add(left, bottom); add(top, right); } else { add(left, top); add(right, bottom); }
                    break;
                case 10:
                    if (centreHigh) { add(left, top); add(right, bottom); } else { add(left, bottom); add(top, right); }
                    break;
                default: break;
            }
        }
    }
    return segs;
}

// ------------------------------------------------------------------ mount

export function mount(root, data) {
    const ext = hullExtent(data);
    const [nLo, nHi] = data.domain.N_rps;
    const GASES = Object.keys(data.states.refrigerants);
    const measuredGas = data.measured_refrigerant;
    const T_MIN = data.states.T_evap_C[0], T_MAX = data.states.T_evap_C.at(-1);
    /** The maps at a place of the drawings, for the refrigerant and the evaporating temperature they show. */
    const evaluate = (r, N, T = state.T, gas = state.gas) => evaluateMaps(data, r, N, T, stateAt(data, gas, r, T));
    /** The maps at a measured point, from its own states. */
    const atPoint = (p) => evaluateMaps(data, p.PR, p.N_rps, p.T_evap_C, { p_c: p.p_cond_bar, w: p.w_bar });
    // r_p axis: log scale (η_ov changes fastest at low r_p), wide enough for the whole hull so the axis does not jump as
    // T_evap moves.
    const R_AXIS = [1.4, Math.max(8, Math.ceil(ext.PR[1] + 0.3))];
    const measured = data.measured_points;

    const state = { T: T_DEFAULT, gas: measuredGas, q: "eta_ov", showMeasured: true, hoverR: null, heatAt: null };
    /** The measured points at the temperature shown. They are of one refrigerant, and shown with it alone. */
    const nearPoints = () => (state.gas === measuredGas
        ? measured.filter((p) => Math.abs(p.T_evap_C - state.T) <= MEASURED_BAND_K) : []);

    // Fixed per-quantity value ranges: in-domain values over the slider's
    // whole T_evap span and every refrigerant, so colours and y axes keep
    // their meaning as the two change.
    const ranges = {};
    for (const q of QUANTITIES) ranges[q] = [Infinity, -Infinity];
    for (let T = T_MIN; T <= T_MAX; T++) {
        const rr = rpRangeAt(data, T);
        if (!rr) continue;
        for (let k = 0; k <= 40; k++) {
            const r = rr[0] * (rr[1] / rr[0]) ** (k / 40);
            for (const gas of GASES) {
                const at = stateAt(data, gas, r, T);
                for (let N = nLo; N <= nHi; N += 5) {
                    const v = evaluateMaps(data, r, N, T, at);
                    for (const q of QUANTITIES) {
                        if (v[q] === null) continue;
                        ranges[q][0] = Math.min(ranges[q][0], v[q]);
                        ranges[q][1] = Math.max(ranges[q][1], v[q]);
                    }
                }
            }
        }
    }

    // ---------------------------------------------------------- skeleton
    root.innerHTML = "";
    root.classList.add("cmw-ready");
    const uid = "cmw" + Math.random().toString(36).slice(2, 8);

    const controls = el("div", { class: "cmw-controls" }, root);

    const tField = el("div", { class: "cmw-field cmw-field-t" }, controls);
    const tLabel = el("label", { for: `${uid}-t` }, tField);
    tLabel.innerHTML = 'Evaporating temperature (T<sub>evap</sub>) [°C]';
    const tRow = el("div", { class: "cmw-slider-row" }, tField);
    const tInput = el("input", {
        id: `${uid}-t`, type: "range", min: T_MIN, max: T_MAX, step: 1, value: T_DEFAULT,
        "aria-label": "Evaporating temperature T_evap in degrees Celsius",
    }, tRow);
    const tOut = el("output", { for: `${uid}-t`, class: "cmw-out" }, tRow);

    /** A row of buttons of which one is on: `items` are [value, label for a screen reader, markup]. */
    function choice(name, legend, describe, items, chosen, choose) {
        const field = el("fieldset", { class: "cmw-field cmw-seg" }, controls);
        el("legend", { text: legend }, field);
        const wrap = el("div", { class: "cmw-seg-buttons", role: "radiogroup", "aria-label": describe }, field);
        for (const [value, label, html] of items) {
            const lab = el("label", { class: "cmw-seg-item" }, wrap);
            const input = el("input", { type: "radio", name: `${uid}-${name}`, value, "aria-label": label }, lab);
            if (value === chosen) input.checked = true;
            el("span", {}, lab).innerHTML = html;
            input.addEventListener("change", () => { if (input.checked) { dismiss(); choose(value); } });
        }
    }
    choice("gas", "Refrigerant", "Refrigerant of the overall efficiency", GASES.map((gas) => [gas, gas, escapeHtml(gas)]),
        state.gas, (gas) => { state.gas = gas; renderAll(); });
    choice("q", "Quantity", "Quantity shown in the map",
        QUANTITIES.map((q) => [q, `${NAME[q]} ${SYMBOL[q].replace(/[_{}]/g, "")}`, rich(SYMBOL[q])]),
        state.q, (q) => { state.q = q; renderHeat(); renderReadout(); renderTable(); });

    const mField = el("div", { class: "cmw-field cmw-check" }, controls);
    const mLab = el("label", {}, mField);
    const mInput = el("input", { type: "checkbox", "aria-label": "Show measured points within 2.5 K of T_evap" }, mLab);
    mInput.checked = true;
    el("span", { text: "Show measured points" }, mLab);
    mInput.addEventListener("change", () => { state.showMeasured = mInput.checked; dismiss(); renderHeat(); });

    const status = el("p", { class: "cmw-status", "aria-live": "polite" }, root);

    const heatTitle = el("div", { class: "cmw-title" }, root);
    const heatBox = el("div", { class: "cmw-plot cmw-heat" }, root);
    const heatLegend = el("div", { class: "cmw-legend", role: "group", "aria-label": "Map legend" }, root);

    const lineTitle = el("div", { class: "cmw-title cmw-title-lines" }, root);
    const lineLegend = el("div", { class: "cmw-legend", role: "group", "aria-label": "Speed curves legend" }, root);
    const grid = el("div", { class: "cmw-grid" }, root);
    const panels = {};
    for (const q of PANEL_ORDER) {
        const box = el("div", { class: "cmw-panel" }, grid);
        const head = el("div", { class: "cmw-panel-title" }, box);
        head.innerHTML = rich(axisLabel(q));
        const values = el("div", { class: "cmw-values", "aria-hidden": "true" }, box);
        const plot = el("div", { class: "cmw-plot" }, box);
        panels[q] = { box, values, plot, svg: null, x: null, y: null, m: null, cross: null };
    }

    const details = el("details", { class: "cmw-details" }, root);
    const summary = el("summary", {}, details);
    const tableWrap = el("div", { class: "cmw-table-wrap" }, details);

    const tip = el("div", { class: "cmw-tip", "aria-hidden": "true" }, root);

    // ------------------------------------------------------------ tooltip
    /**
     * Write beside a place [x, y] of the window, inside the frame of the drawing. The text has no box, so it takes the
     * side with the fewest marks under it, and stays on its side while that is as good. The marks it still meets fade
     * while it is there.
     */
    let side = 0;
    function showTip(html, [cx, cy], frame, marks) {
        tip.innerHTML = html;
        tip.style.display = "block";
        const box = root.getBoundingClientRect(), area = frame.getBoundingClientRect(), gap = 12, edge = 5;
        tip.style.maxWidth = `${area.width - 2 * edge}px`;
        const w = tip.offsetWidth, h = tip.offsetHeight;
        const inside = (at, size, from, to) => Math.max(from + edge, Math.min(at, to - edge - size));
        const under = marks.map((mark) => mark.getBoundingClientRect());
        const meets = (r, x, y) => r.left < x + w && r.right > x && r.top < y + h && r.bottom > y;
        const spots = [[1, 1], [-1, 1], [1, -1], [-1, -1]].map(([sx, sy], i) => {
            const x = inside(sx > 0 ? cx + gap : cx - gap - w, w, area.left, area.right);
            const y = inside(sy > 0 ? cy + gap : cy - gap - h, h, area.top, area.bottom);
            const covers = x < cx + 6 && x + w > cx - 6 && y < cy + 6 && y + h > cy - 6;
            return { i, x, y, cost: (covers ? 100 : 0) + under.filter((r) => meets(r, x, y)).length - (i === side ? 0.5 : 0) };
        });
        const { i, x, y } = spots.reduce((a, b) => (b.cost < a.cost ? b : a));
        side = i;
        tip.style.left = `${x - box.left - root.clientLeft}px`;
        tip.style.top = `${y - box.top - root.clientTop}px`;
        marks.forEach((mark, k) => mark.classList.toggle("cmw-under", meets(under[k], x, y)));
    }
    function hideTip() {
        state.heatAt = null;
        tip.style.display = "none";
        for (const read of heatBox.querySelectorAll(".cmw-read")) read.remove();
        for (const mark of heatBox.querySelectorAll(".cmw-under")) mark.classList.remove("cmw-under");
    }
    /** Drop what the pointer read: the drawing changes, a touch starts elsewhere, or Escape is pressed. */
    function dismiss() { clearCross(); hideTip(); }
    document.addEventListener("pointerdown", dismiss, true);
    document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") dismiss(); });

    // -------------------------------------------------------------- theme
    let dark = isDarkPage();
    const palette = () => ({
        heat: makeRamp(dark ? HEAT.dark : HEAT.light),
        violet: dark ? RAMP.violet.dark : RAMP.violet.light,
        teal: dark ? RAMP.teal.dark : RAMP.teal.light,
    });

    function xTicks(width) {
        const all = [1.5, 2, 3, 4, 5, 6, 8, 10, 12];
        const t = width < 300 ? [2, 3, 4, 6, 8, 12] : all;
        return t.filter((v) => v >= R_AXIS[0] && v <= R_AXIS[1]);
    }

    function drawAxes(svg, x, y, m, W, H, opts) {
        const g = el("svg:g", { class: "cmw-axis" }, svg);
        for (const v of opts.yTicks) {
            el("svg:line", { class: "cmw-gridline", x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }, g);
            el("svg:text", { x: m.l - 5, y: y(v) + 3.5, "text-anchor": "end", text: opts.yFmt(v) }, g);
        }
        for (const v of opts.xTicks) {
            el("svg:line", { class: "cmw-gridline", x1: x(v), x2: x(v), y1: m.t, y2: H - m.b }, g);
            el("svg:text", { x: x(v), y: H - m.b + 14, "text-anchor": "middle", text: String(v), class: "cmw-axis-x" }, g);
        }
        const frame = el("svg:rect", { class: "cmw-frame", x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b }, g);
        const xl = el("svg:text", { class: "cmw-axis-label", x: (m.l + W - m.r) / 2, y: H - 6, "text-anchor": "middle" }, g);
        svgRich(xl, "Pressure ratio (r_{p}), log scale");
        if (opts.yLabel) {
            const yl = el("svg:text", {
                class: "cmw-axis-label", transform: `translate(12,${(m.t + H - m.b) / 2}) rotate(-90)`, "text-anchor": "middle",
            }, g);
            svgRich(yl, opts.yLabel);
        }
        return frame;
    }

    /** What the drawings and tables hold: the temperature and the refrigerant. */
    const placeHtml = () => `${escapeHtml(state.gas)} at T<sub>evap</sub> = ${fmtT(state.T)} °C`;

    // ------------------------------------------------------------ heatmap
    function renderHeat() {
        const pal = palette();
        const q = state.q;
        const T = state.T;
        const [lo, hi] = ranges[q];
        const colour = (v) => pal.heat((v - lo) / (hi - lo));
        heatTitle.innerHTML = `${rich(axisLabel(q))} over r<sub>p</sub> and N, ${placeHtml()}`;

        heatBox.innerHTML = "";
        const W = Math.max(280, heatBox.clientWidth || 600);
        const H = Math.round(Math.min(400, Math.max(260, W * 0.56)));
        const m = { l: 50, r: 12, t: 10, b: 40 };
        const x = logScale(R_AXIS[0], R_AXIS[1], m.l, W - m.r);
        const y = linear(N_AXIS[0], N_AXIS[1], H - m.b, m.t);
        const svg = el("svg:svg", {
            width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img",
            "aria-label": `${NAME[q]} map over pressure ratio and speed at T_evap ${T} degrees Celsius, ${state.gas}`,
        }, heatBox);

        // sampled field
        const nx = Math.min(220, Math.round((W - m.l - m.r) / 3));
        const ny = Math.round((H - m.t - m.b) / 3);
        const vals = new Float64Array(nx * ny);
        const lx0 = Math.log(R_AXIS[0]), lx1 = Math.log(R_AXIS[1]);
        const rAt = (gi) => Math.exp(lx0 + ((gi + 0.5) / nx) * (lx1 - lx0));
        const nAt = (gj) => N_AXIS[1] - ((gj + 0.5) / ny) * (N_AXIS[1] - N_AXIS[0]);
        for (let j = 0; j < ny; j++) {
            for (let i = 0; i < nx; i++) {
                const v = evaluate(rAt(i), nAt(j))[q];
                vals[j * nx + i] = v === null ? NaN : v;
            }
        }
        const canvas = document.createElement("canvas");
        canvas.width = nx; canvas.height = ny;
        const ctx = canvas.getContext("2d");
        const img = ctx.createImageData(nx, ny);
        for (let k = 0; k < nx * ny; k++) {
            const v = vals[k];
            // No value, no colour: the page shows through.
            img.data.set(Number.isFinite(v) ? [...colour(v), 255] : [0, 0, 0, 0], 4 * k);
        }
        ctx.putImageData(img, 0, 0);
        const pw = W - m.l - m.r, ph = H - m.t - m.b;
        el("svg:image", {
            href: canvas.toDataURL(), x: m.l, y: m.t, width: pw, height: ph, preserveAspectRatio: "none",
        }, svg);

        // contours at the colour-bar ticks
        const step = niceStep(hi - lo, 6);
        const levels = ticksBetween(lo, hi, step);
        const sx = pw / nx, sy = ph / ny;
        const cg = el("svg:g", { class: "cmw-contour" }, svg);
        for (const level of levels) {
            const segs = contourSegments(vals, nx, ny, level);
            if (!segs.length) continue;
            let d = "";
            for (const s of segs) {
                d += `M${(m.l + (s[0] + 0.5) * sx).toFixed(1)},${(m.t + (s[1] + 0.5) * sy).toFixed(1)}`
                    + `L${(m.l + (s[2] + 0.5) * sx).toFixed(1)},${(m.t + (s[3] + 0.5) * sy).toFixed(1)}`;
            }
            el("svg:path", { d }, cg);
        }

        // data-domain veil and boundary
        const rr = rpRangeAt(data, T);
        const X0 = m.l, X1 = W - m.r, Y0 = m.t, Y1 = H - m.b;
        if (rr) {
            const a = Math.max(X0, x(rr[0])), b = Math.min(X1, x(rr[1]));
            const t = y(nHi), u = y(nLo);
            el("svg:path", {
                class: "cmw-veil", "fill-rule": "evenodd",
                d: `M${X0},${Y0}H${X1}V${Y1}H${X0}Z M${a},${t}V${u}H${b}V${t}Z`,
            }, svg);
            el("svg:rect", { class: "cmw-domain", x: a, y: t, width: Math.max(0, b - a), height: u - t }, svg);
        } else {
            el("svg:rect", { class: "cmw-veil", x: X0, y: Y0, width: X1 - X0, height: Y1 - Y0 }, svg);
        }

        const frame = drawAxes(svg, x, y, m, W, H, {
            xTicks: xTicks(W), yTicks: [20, 40, 60, 80, 100, 120], yFmt: String, yLabel: "Speed (N) [rev/s]",
        });

        // hover target under the measured points
        el("svg:rect", { x: m.l, y: m.t, width: pw, height: ph, fill: "transparent", "aria-hidden": "true" }, svg);

        // measured points (at their own coordinates)
        const shown = [];
        if (state.showMeasured) {
            const mg = el("svg:g", { class: "cmw-measured" }, svg);
            for (const p of nearPoints()) {
                if (p.PR < R_AXIS[0] || p.PR > R_AXIS[1]) continue;
                const v = p[q];
                const cx = x(p.PR), cy = y(p.N_rps);
                const mark = el("svg:g", {}, mg);
                el("svg:circle", { cx, cy, r: 5.4, class: "cmw-ring" }, mark);
                el("svg:circle", {
                    cx, cy, r: 4.2, fill: Number.isFinite(v) ? rgbCss(colour(v)) : "none", class: "cmw-pt",
                }, mark);
                shown.push({ p, cx, cy, v, mapV: atPoint(p)[q], mark });
            }
        }

        // η_ov peak (on top of the measured points)
        const peak = peakAt(data, state.gas, T);
        const px = x(peak.PR), py = y(peak.N_rps);
        const { eta_ov: peakVal, in_domain: peakIn } = evaluate(peak.PR, peak.N_rps);
        const pg = el("svg:g", { class: "cmw-peak" }, svg);
        el("svg:path", { d: `M${px},${py - 7}L${px + 6},${py}L${px},${py + 7}L${px - 6},${py}Z` }, pg);
        if (!peakIn) pg.setAttribute("opacity", "0.45");
        // The label, above the diamond. Where a phone has no room for it beside the peak it takes two lines, and
        // moves back in by what is still past the drawing.
        const room = W - m.r - (px + 9);
        const write = (lines) => lines.map((line, i) => svgRich(
            el("svg:text", { x: px + 9, y: py - 13 - 16 * (lines.length - 1 - i), class: "cmw-halo" }, pg), line,
        ));
        const past = () => Math.max(...labels.map((t) => t.getBBox().width)) - room;
        const value = `η_{ov} peak ${fmt(peakVal)}`, note = "(outside the data here)";
        let labels = write([peakIn ? value : `${value} ${note}`]);
        if (!peakIn && past() > 0) {
            labels[0].remove();
            labels = write([value, note]);
        }
        const shift = Math.max(0, past());
        for (const t of labels) t.setAttribute("x", px + 9 - shift);

        // hover
        const marks = [...shown.map((s) => s.mark), ...pg.children];
        const readAt = ([mx, my]) => {
            hideTip();
            state.heatAt = [mx, my];
            let best = null, bd = 9 * 9;
            for (const s of shown) {
                const d = (s.cx - mx) ** 2 + (s.cy - my) ** 2;
                if (d < bd) { bd = d; best = s; }
            }
            if (best) {
                const { p, cx, cy, v, mapV, mark } = best;
                const res = Number.isFinite(v) && Number.isFinite(mapV) ? v - mapV : NaN;
                el("svg:circle", { cx, cy, r: 8.5, class: "cmw-read cmw-read-back" }, svg);
                el("svg:circle", { cx, cy, r: 8.5, class: "cmw-read" }, svg);
                showTip(
                    `${rich(SYMBOL[q])} measured <b>${fmt(v)}</b>, map ${fmt(mapV)} (${fmtSigned(res)})<br>`
                    + `r<sub>p</sub> ${fmt(p.PR, 2)} · N ${fmt(p.N_rps, 0)} rev/s<br>`
                    + `T<sub>evap</sub> ${fmt(p.T_evap_C, 2)} °C · T<sub>cond</sub> ${fmt(p.T_cond_C, 2)} °C<br>`
                    + escapeHtml(p.id),
                    clientAt(svg, cx, cy), frame, marks.filter((other) => other !== mark),
                );
                return;
            }
            if (mx < m.l || mx > W - m.r || my < m.t || my > H - m.b) return;
            const r = x.invert(mx), N = y.invert(my);
            const e = evaluate(r, N);
            const cross = `M${mx - 6},${my}h12M${mx},${my - 6}v12`;
            el("svg:path", { d: cross, class: "cmw-read cmw-read-back" }, svg);
            el("svg:path", { d: cross, class: "cmw-read" }, svg);
            showTip(
                `r<sub>p</sub> ${fmt(r, 2)} · N ${fmt(N, 0)} rev/s<br>`
                + QUANTITIES.map((k) => `${rich(SYMBOL[k])} ${k === q ? "<b>" + fmt(e[k]) + "</b>" : fmt(e[k])}`).join(" · ")
                + (e.in_domain ? "" : `<div class="cmw-tip-out">Outside the measured data</div>`),
                clientAt(svg, mx, my), frame, marks,
            );
        };
        follow(svg, (ev) => readAt(pointerIn(svg, ev)), hideTip);
        if (state.heatAt) readAt(state.heatAt);

        // legend
        heatLegend.innerHTML = "";
        const cb = el("span", { class: "cmw-leg-item cmw-colourbar" }, heatLegend);
        const cbLab = el("span", { class: "cmw-leg-label" }, cb);
        cbLab.innerHTML = rich(SYMBOL[q]);
        const CBW = 190, CBH = 30;
        const cbs = el("svg:svg", { width: CBW, height: CBH, viewBox: `0 0 ${CBW} ${CBH}`, "aria-hidden": "true" }, cb);
        const gid = `${uid}-grad`;
        const defs = el("svg:defs", {}, cbs);
        const lg = el("svg:linearGradient", { id: gid, x1: "0", x2: "1", y1: "0", y2: "0" }, defs);
        for (let k = 0; k <= 10; k++) {
            el("svg:stop", { offset: `${k * 10}%`, "stop-color": rgbCss(pal.heat(k / 10)) }, lg);
        }
        const cx0 = 6, cx1 = CBW - 6;
        el("svg:rect", { x: cx0, y: 2, width: cx1 - cx0, height: 9, fill: `url(#${gid})`, class: "cmw-cb-rect" }, cbs);
        const cbx = linear(lo, hi, cx0, cx1);
        const every = levels.length > 6 ? 2 : 1;
        const labelled = levels.filter((_, k) => k % every === 0);
        const dec = Math.max(2, ...labelled.map(decimalsOf));
        for (const v of levels) el("svg:line", { x1: cbx(v), x2: cbx(v), y1: 2, y2: 14, class: "cmw-cb-tick" }, cbs);
        for (const v of labelled) el("svg:text", { x: cbx(v), y: 25, "text-anchor": "middle", text: fmt(v, dec) }, cbs);

        const legItem = (html, swatch) => {
            const s = el("span", { class: "cmw-leg-item" }, heatLegend);
            s.innerHTML = swatch + `<span>${html}</span>`;
        };
        legItem("Colours stop at the colour-bar ends: values beyond them, outside the data, show the end colour", "");
        legItem("Contours at the colour-bar ticks", '<svg width="18" height="10" aria-hidden="true"><line x1="0" y1="5" x2="18" y2="5" class="cmw-sw-contour"/></svg>');
        legItem(
            rr
                ? `Data domain: r<sub>p</sub> ${fmt(rr[0], 2)}–${fmt(rr[1], 2)}, N ${nLo}–${nHi} rev/s (veiled outside)`
                : "No measured data at this T<sub>evap</sub>",
            '<svg width="18" height="10" aria-hidden="true"><line x1="0" y1="5" x2="18" y2="5" class="cmw-sw-domain"/></svg>',
        );
        legItem("η<sub>ov</sub> peak", '<svg width="12" height="12" aria-hidden="true"><path d="M6,0L12,6L6,12L0,6Z" class="cmw-sw-peak"/></svg>');
        if (!Number.isFinite(vals[nx - 1]) && q === "eta_ov") {
            legItem(`No value where the discharge pressure is above the critical pressure of ${escapeHtml(state.gas)}`, "");
        }
        if (state.gas !== measuredGas) {
            legItem(`The measured points are of ${escapeHtml(measuredGas)} and are shown with it`, "");
        } else if (state.showMeasured) {
            legItem(
                `Measured, T<sub>evap</sub> within ±${MEASURED_BAND_K} K (${shown.length}); fill = measured value`,
                '<svg width="12" height="12" aria-hidden="true"><circle cx="6" cy="6" r="4.5" class="cmw-sw-point"/></svg>',
            );
        }
    }

    // ------------------------------------------------------ small multiples
    const rSamples = (() => {
        const out = [];
        const n = 180;
        for (let k = 0; k <= n; k++) out.push(R_AXIS[0] * (R_AXIS[1] / R_AXIS[0]) ** (k / n));
        return out;
    })();

    function renderLines() {
        const pal = palette();
        const T = state.T;
        const rr = rpRangeAt(data, T);
        lineTitle.innerHTML = `Map values vs r<sub>p</sub>, one line per speed, ${placeHtml()}`;

        lineLegend.innerHTML = "";
        const head = el("span", { class: "cmw-leg-item" }, lineLegend);
        head.innerHTML = "<span>N [rev/s]</span>";
        SPEEDS.forEach((N, i) => {
            const s = el("span", { class: "cmw-leg-item" }, lineLegend);
            s.innerHTML = `<svg width="26" height="10" aria-hidden="true">`
                + `<line x1="0" y1="5" x2="12" y2="5" stroke="${pal.violet[i]}" stroke-width="3" stroke-linecap="round"/>`
                + `<line x1="14" y1="5" x2="26" y2="5" stroke="${pal.teal[i]}" stroke-width="3" stroke-linecap="round"/></svg>`
                + `<span>${N}</span>`;
        });
        const kinds = el("span", { class: "cmw-leg-item" }, lineLegend);
        kinds.innerHTML = "<span>violet: depends on the refrigerant and T<sub>evap</sub> too · teal: f(r<sub>p</sub>, N)</span>";
        const dash = el("span", { class: "cmw-leg-item" }, lineLegend);
        dash.innerHTML = '<svg width="22" height="10" aria-hidden="true"><line x1="0" y1="5" x2="22" y2="5" class="cmw-sw-extrap"/></svg>'
            + "<span>dashed: outside the measured data</span>";

        for (const q of PANEL_ORDER) {
            const P = panels[q];
            P.plot.innerHTML = "";
            const W = Math.max(240, P.plot.clientWidth || 300);
            const H = 200;
            const m = { l: 44, r: 10, t: 8, b: 38 };
            const x = logScale(R_AXIS[0], R_AXIS[1], m.l, W - m.r);
            let [lo, hi] = ranges[q];
            const pad = (hi - lo) * 0.08;
            lo -= pad; hi += pad;
            const step = niceStep(hi - lo, 4);
            const yTicks = ticksBetween(lo, hi, step);
            const y = linear(lo, hi, H - m.b, m.t);
            const svg = el("svg:svg", {
                width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img",
                "aria-label": `${NAME[q]} versus pressure ratio at T_evap ${T} degrees Celsius for speeds 30 to 110 rev/s`,
            }, P.plot);
            drawAxes(svg, x, y, m, W, H, { xTicks: xTicks(W), yTicks, yFmt: (v) => fmt(v, decimalsOf(step)), yLabel: null });

            const clipId = `${uid}-clip-${q}`;
            el("svg:rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b },
                el("svg:clipPath", { id: clipId }, el("svg:defs", {}, svg)));
            const g = el("svg:g", { "clip-path": `url(#${clipId})` }, svg);

            if (rr) {
                for (const v of rr) {
                    if (v > R_AXIS[0] && v < R_AXIS[1]) {
                        el("svg:line", { class: "cmw-domain-v", x1: x(v), x2: x(v), y1: m.t, y2: H - m.b }, g);
                    }
                }
            }
            const ramp = q === "eta_ov" ? pal.violet : pal.teal;
            const clampY = (v) => Math.max(m.t - 40, Math.min(H - m.b + 40, y(v)));
            const rs = rr ? [...rSamples, rr[0], rr[1]].sort((a, b) => a - b) : rSamples;
            SPEEDS.forEach((N, i) => {
                let dIn = "", dOut = "";
                let prevIn = null, prev = null;
                for (const r of rs) {
                    const v = evaluate(r, N)[q];
                    if (v === null) { prev = null; continue; }
                    const inside = rr ? r >= rr[0] && r <= rr[1] : false;
                    const pt = `${x(r).toFixed(1)},${clampY(v).toFixed(1)}`;
                    // Each segment belongs to the in-domain path only if both ends are inside.
                    if (prev === null) {
                        if (inside) dIn += `M${pt}`; else dOut += `M${pt}`;
                    } else {
                        const segIn = inside && prevIn;
                        if (segIn) dIn += (dIn.endsWith(prev) ? "" : `M${prev}`) + `L${pt}`;
                        else dOut += (dOut.endsWith(prev) ? "" : `M${prev}`) + `L${pt}`;
                    }
                    prev = pt; prevIn = inside;
                }
                if (dOut) el("svg:path", { d: dOut, class: "cmw-line cmw-line-out", stroke: ramp[i] }, g);
                if (dIn) el("svg:path", { d: dIn, class: "cmw-line", stroke: ramp[i] }, g);
            });
            P.cross = el("svg:g", { class: "cmw-cross", style: "display:none" }, svg);
            Object.assign(P, { svg, x, y, m, W, H, ramp });

            const onMove = (ev) => {
                const [mx] = pointerIn(svg, ev);
                if (mx < m.l || mx > W - m.r) { dismiss(); return; }
                state.hoverR = x.invert(mx);
                drawCross();
            };
            follow(svg, onMove, dismiss);
        }
        if (state.hoverR !== null) drawCross(); else writeValues();
    }

    function clearCross() {
        state.hoverR = null;
        for (const q of PANEL_ORDER) if (panels[q].cross) panels[q].cross.style.display = "none";
        writeValues();
        for (const number of grid.querySelectorAll(".cmw-under")) number.classList.remove("cmw-under");
    }

    /** The value of each curve at the pressure ratio read, over its panel: in the drawing it would lie on the curves. */
    function writeValues() {
        for (const q of PANEL_ORDER) {
            const { values, ramp } = panels[q];
            if (!ramp) continue;
            values.innerHTML = SPEEDS.map((N, i) => {
                const v = state.hoverR === null ? null : evaluate(state.hoverR, N)[q];
                return `<span style="border-color:${ramp[i]}">${N}<b>${fmt(v)}</b></span>`;
            }).join("");
        }
    }

    /** The line at the pressure ratio read, in all three panels. */
    function drawCross() {
        const r = state.hoverR, rr = rpRangeAt(data, state.T);
        const outside = !rr || r < rr[0] || r > rr[1];
        writeValues();
        for (const q of PANEL_ORDER) {
            const P = panels[q];
            if (!P.cross) continue;
            P.cross.innerHTML = "";
            P.cross.style.display = "";
            const cx = P.x(r), top = P.m.t, bottom = P.H - P.m.b;
            el("svg:line", { x1: cx, x2: cx, y1: top, y2: bottom, class: "cmw-cross-line" }, P.cross);
            SPEEDS.forEach((N, i) => {
                const v = evaluate(r, N)[q];
                const cy = v === null ? NaN : P.y(v);
                if (!(cy >= top && cy <= bottom)) return;
                el("svg:circle", { cx, cy, r: 3.2, fill: P.ramp[i], class: "cmw-cross-dot" }, P.cross);
            });
            // The pressure ratio, in the row of the axis numbers.
            const x = el("svg:text", {
                y: bottom + 14, "text-anchor": "middle", class: `cmw-halo cmw-cross-at${outside ? " cmw-cross-out" : ""}`,
            }, P.cross);
            svgRich(x, `r_{p} ${fmt(r, 2)}${outside ? ", outside the data" : ""}`);
            const half = x.getBBox().width / 2;
            const middle = Math.max(P.m.l - 8 + half, Math.min(P.W - half, cx));
            x.setAttribute("x", middle);
            for (const number of P.svg.querySelectorAll(".cmw-axis-x")) {
                const away = Math.abs(number.getAttribute("x") - middle) > half + number.getComputedTextLength() / 2 + 2;
                number.classList.toggle("cmw-under", !away);
            }
        }
    }

    // ------------------------------------------------------ readout, table
    function renderReadout() {
        const T = state.T;
        const rr = rpRangeAt(data, T);
        const peak = peakAt(data, state.gas, T);
        const pv = evaluate(peak.PR, peak.N_rps);
        const dom = rr
            ? `r<sub>p</sub> ${fmt(rr[0], 2)}–${fmt(rr[1], 2)} at T<sub>evap</sub> ${fmtT(T)} °C, N ${nLo}–${nHi} rev/s`
            : `no measured data at T<sub>evap</sub> ${fmtT(T)} °C`;
        status.innerHTML = `<span>Coefficients <code>${escapeHtml(data.coefficient_version)}</code></span>`
            + `<span>Data domain: ${dom}</span>`
            + `<span>η<sub>ov</sub> peak of ${escapeHtml(state.gas)} <b>${fmt(pv.eta_ov)}</b> at r<sub>p</sub> ${fmt(peak.PR, 2)}, N ${fmt(peak.N_rps, 0)} rev/s`
            + `${pv.in_domain ? "" : " (outside the data at this T<sub>evap</sub>)"}</span>`;
    }

    function renderTable() {
        const T = state.T;
        const rr = rpRangeAt(data, T);
        const near = nearPoints(), peak = peakAt(data, state.gas, T);
        summary.innerHTML = `Map values${near.length ? " and measured points" : ""}, ${placeHtml()} (table${near.length ? "s" : ""})`;
        // Evaluated at the coordinates the table prints. The edges are rounded into the domain.
        const rps = rr
            ? [Math.ceil(rr[0] * 1000) / 1000, Number(Math.sqrt(rr[0] * rr[1]).toFixed(3)), Math.floor(rr[1] * 1000) / 1000]
            : [2, 4, 8];
        let html = `<table class="cmw-table"><caption>Map values, ${placeHtml()}. `
            + `r<sub>p</sub> rows: low edge, geometric middle and high edge of the data domain at this T<sub>evap</sub>, and the η<sub>ov</sub> peak.</caption>`
            + "<thead><tr><th scope=\"col\">r<sub>p</sub></th><th scope=\"col\">N [rev/s]</th>"
            + QUANTITIES.map((q) => `<th scope="col">${rich(SYMBOL[q])}</th>`).join("")
            + "<th scope=\"col\">In data domain</th></tr></thead><tbody>";
        const rows = [];
        for (const r of rps) for (const N of SPEEDS) rows.push([r, N]);
        rows.push([Number(peak.PR.toFixed(3)), Math.round(peak.N_rps)]);
        for (const [r, N] of rows) {
            const e = evaluate(r, N);
            html += `<tr><td>${fmt(r, 3)}</td><td>${fmt(N, 0)}</td>`
                + QUANTITIES.map((q) => `<td>${fmt(e[q], 4)}</td>`).join("")
                + `<td>${e.in_domain ? "yes" : "no"}</td></tr>`;
        }
        html += "</tbody></table>";

        const q = state.q;
        if (near.length) {
            html += `<table class="cmw-table"><caption>${rich(axisLabel(q))} of the measured points with T<sub>evap</sub> within `
                + `±${MEASURED_BAND_K} K of ${fmtT(T)} °C. The map is evaluated at each point's own measured state.</caption>`
                + "<thead><tr><th scope=\"col\">T<sub>evap</sub> [°C]</th><th scope=\"col\">r<sub>p</sub></th>"
                + "<th scope=\"col\">N [rev/s]</th><th scope=\"col\">Measured</th><th scope=\"col\">Map</th>"
                + "<th scope=\"col\">Measured − map</th></tr></thead><tbody>";
            for (const p of near) {
                const mapV = atPoint(p)[q];
                html += `<tr><td>${fmt(p.T_evap_C, 2)}</td><td>${fmt(p.PR, 3)}</td><td>${fmt(p.N_rps, 0)}</td>`
                    + `<td>${fmt(p[q])}</td><td>${fmt(mapV)}</td><td>${fmtSigned(p[q] - mapV)}</td></tr>`;
            }
            html += "</tbody></table>";
        }
        tableWrap.innerHTML = html;
    }

    function renderAll() {
        tOut.textContent = `${fmtT(state.T)} °C`;
        tInput.setAttribute("aria-valuetext", `${state.T} degrees Celsius`);
        renderReadout();
        renderHeat();
        renderLines();
        renderTable();
    }

    tInput.addEventListener("input", () => {
        state.T = Number(tInput.value);
        dismiss();
        renderAll();
    });

    // re-render on width or theme changes
    let lastW = root.clientWidth;
    let raf = 0;
    const schedule = () => {
        cancelAnimationFrame(raf);
        raf = requestAnimationFrame(() => { dismiss(); renderHeat(); renderLines(); });
    };
    if (window.ResizeObserver) {
        new ResizeObserver(() => {
            const w = root.clientWidth;
            if (w !== lastW) { lastW = w; schedule(); }
        }).observe(root);
    }
    // The label of the peak and a reading that stands are measured in their font.
    document.fonts?.addEventListener("loadingdone", () => { renderHeat(); if (state.hoverR !== null) drawCross(); });
    const themeChanged = () => {
        const d = isDarkPage();
        if (d !== dark) { dark = d; schedule(); }
    };
    new MutationObserver(themeChanged).observe(document.documentElement, {
        attributes: true, attributeFilter: ["class", "data-color-mode", "data-theme"],
    });
    if (window.matchMedia) {
        const mq = window.matchMedia("(prefers-color-scheme: dark)");
        if (mq.addEventListener) mq.addEventListener("change", themeChanged);
    }

    renderAll();
    return { state, rerender: renderAll };
}
