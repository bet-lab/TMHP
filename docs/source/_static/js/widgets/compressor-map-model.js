/**
 * Pure evaluator for TMHP's default compressor efficiency maps (#253).
 *
 * No DOM: imported by the docs widget (`compressor-map.js`) and by the
 * agreement test, which runs it under `node`.
 * The rules follow `docs/notes/compressor-map-widget-contract.md`; the
 * Python library (`tmhp.compressor_efficiency`) is the reference. With S the
 * sum of a map's coefficients times its terms (`data.terms`):
 *
 *   eta_v  = S,     terms [1, PR, PR/n]
 *   f_loss = S,     terms [1, PR, PR/n]
 *   eta_ov = w / S, terms [w, p_c, p_c/n, n^2]
 *
 * n is the speed over `data.N_ref_rps`, p_c the discharge pressure [bar] and
 * w the isentropic compression work of 1 m3 of suction gas [bar]. The last
 * two depend on the refrigerant and on the evaporating temperature
 * (`stateAt`); a measured point brings its own.
 *
 * Values are returned raw: the cycle's range rule (a value outside its range
 * makes the operating point infeasible) is not applied here.
 */

function finite(x) {
    return typeof x === "number" && Number.isFinite(x);
}

/** The value of each term name of `data.terms`. */
const TERM = {
    "1": () => 1.0,
    "PR": (v) => v.PR,
    "PR/n": (v) => v.PR / v.n,
    "w": (v) => v.w,
    "p_c": (v) => v.p_c,
    "p_c/n": (v) => v.p_c / v.n,
    "n^2": (v) => v.n * v.n,
};

/** The sum of a map's coefficients times its terms. A term name this file does not know throws. */
function termSum(data, quantity, vars) {
    const names = data.terms[quantity], c = data.coefficients[quantity];
    if (c.length !== names.length) {
        throw new Error(`coefficient/term length mismatch: ${c.length} vs ${names.length}`);
    }
    return names.reduce((sum, name, i) => {
        if (!(name in TERM)) throw new Error(`unknown map term ${JSON.stringify(name)}`);
        return sum + c[i] * TERM[name](vars);
    }, 0);
}

/**
 * Value at `t` in [0, 1] of the polynomial through `values` at the Chebyshev
 * points (1 - cos(pi k / (n - 1))) / 2, by the barycentric formula.
 */
function chebyshev(values, t) {
    const last = values.length - 1;
    let above = 0, below = 0;
    for (let k = 0; k <= last; k++) {
        const away = t - (1 - Math.cos((Math.PI * k) / last)) / 2;
        if (away === 0) return values[k];
        const weight = ((k % 2 ? -1 : 1) * (k === 0 || k === last ? 0.5 : 1)) / away;
        above += weight * values[k];
        below += weight;
    }
    return above / below;
}

/**
 * Discharge pressure and compression work [bar] of a refrigerant at r_p and a
 * whole-degree T_evap [degC] of `data.states`. Null where there is no value:
 * r_p not above 1, or a discharge pressure above the critical pressure.
 * @returns {{p_c: number, w: number} | null}
 */
export function stateAt(data, refrigerant, PR, T_evap_C) {
    const gas = data.states.refrigerants[refrigerant];
    const i = data.states.T_evap_C.indexOf(T_evap_C);
    if (i < 0) throw new Error(`no states at T_evap ${T_evap_C}`);
    if (!(finite(PR) && PR > 1 && PR <= gas.PR_max[i])) return null;
    return { p_c: PR * gas.p_evap_bar[i], w: chebyshev(gas.w_bar[i], Math.log(PR) / Math.log(gas.PR_max[i])) };
}

/** Where eta_ov is highest over r_p and N for a refrigerant at a whole-degree T_evap [degC]: {PR, N_rps}. */
export function peakAt(data, refrigerant, T_evap_C) {
    return data.states.refrigerants[refrigerant].peak_eta_ov[data.states.T_evap_C.indexOf(T_evap_C)];
}

/**
 * Point-in-convex-polygon test, the same arithmetic as the library's
 * `HullDomain._inside`: an edge whose cross product is exactly zero is
 * skipped, so points on the boundary count as inside.
 */
export function insideHull(vertices, x, y) {
    if (!(finite(x) && finite(y))) return false;
    const n = vertices.length;
    let sign = 0.0;
    for (let i = 0; i < n; i++) {
        const [x1, y1] = vertices[i];
        const [x2, y2] = vertices[(i + 1) % n];
        const cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1);
        if (cross === 0.0) continue;
        if (sign === 0.0) sign = cross;
        else if ((cross > 0.0) !== (sign > 0.0)) return false;
    }
    return true;
}

/** `MapDomain.contains(PR, N, T_evap)` with rtol = 0. */
export function inDomain(data, PR, N_rps, T_evap_C) {
    const [lo, hi] = data.domain.N_rps;
    if (!(finite(N_rps) && lo <= N_rps && N_rps <= hi)) return false;
    return insideHull(data.domain.hull_PR_Te, PR, T_evap_C);
}

/**
 * Evaluate the three maps at (r_p, N [rev/s], T_evap [degC]) and a state
 * {p_c, w} (`stateAt`, or the one of a measured point); without a state
 * eta_ov has no value. T_evap enters the data domain only.
 * @returns {{eta_v: number|null, eta_ov: number|null, f_loss: number|null, in_domain: boolean}}
 */
export function evaluate(data, PR, N_rps, T_evap_C, state) {
    const in_domain = inDomain(data, PR, N_rps, T_evap_C);
    if (!(finite(PR) && PR > 0 && finite(N_rps) && N_rps > 0)) {
        return { eta_v: null, eta_ov: null, f_loss: null, in_domain };
    }
    const vars = { PR, n: N_rps / data.N_ref_rps, ...state };
    return {
        eta_v: termSum(data, "eta_v", vars),
        eta_ov: state ? state.w / termSum(data, "eta_ov", vars) : null,
        f_loss: termSum(data, "f_loss", vars),
        in_domain,
    };
}

/**
 * An edge `x` of the hull section at `y`, moved towards the section's other
 * edge until `insideHull` takes it as the boundary it is: the intersection is
 * rounded, and often lies a few units in the last place outside.
 */
function onHull(vertices, x, other, y) {
    let at = x;
    for (let ulps = 1; ulps <= 1024 && !insideHull(vertices, at, y); ulps *= 2) {
        at = x + Math.sign(other - x) * ulps * Number.EPSILON * Math.abs(x);
    }
    return at;
}

/**
 * The r_p interval inside the (r_p, T_evap) hull at one T_evap, or null when
 * that T_evap lies outside the hull's temperature span. The hull is convex,
 * so the section is one interval. Both ends count as inside, as every point
 * of the boundary does (`insideHull`).
 * @returns {[number, number] | null}
 */
export function rpRangeAt(data, T_evap_C) {
    const v = data.domain.hull_PR_Te;
    const n = v.length;
    let lo = Infinity;
    let hi = -Infinity;
    for (let i = 0; i < n; i++) {
        const [x1, y1] = v[i];
        const [x2, y2] = v[(i + 1) % n];
        const ymin = Math.min(y1, y2);
        const ymax = Math.max(y1, y2);
        if (T_evap_C < ymin || T_evap_C > ymax) continue;
        if (y1 === y2) {
            lo = Math.min(lo, x1, x2);
            hi = Math.max(hi, x1, x2);
        } else {
            const x = x1 + ((T_evap_C - y1) * (x2 - x1)) / (y2 - y1);
            lo = Math.min(lo, x);
            hi = Math.max(hi, x);
        }
    }
    return lo <= hi ? [onHull(v, lo, hi, T_evap_C), onHull(v, hi, lo, T_evap_C)] : null;
}

/** The (r_p, T_evap) extents of the hull: {PR: [min, max], T_evap: [min, max]}. */
export function hullExtent(data) {
    const v = data.domain.hull_PR_Te;
    const xs = v.map((p) => p[0]);
    const ys = v.map((p) => p[1]);
    return {
        PR: [Math.min(...xs), Math.max(...xs)],
        T_evap: [Math.min(...ys), Math.max(...ys)],
    };
}
