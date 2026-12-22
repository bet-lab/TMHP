// What each machine is made of: its parts in the order heat reaches them, and its labels.
//
// A part has a key (docs/source/_ext/system_parts.py explains each), a name, the place of the number that stands for it
// on a phone, and the names written on the drawing. A label's `key` is a result key of the library or an argument of
// the call, and `of` is the part it belongs to.
import { AXIS, BOTTOM, DEMAND, EXCHANGER, FLOOR, LEFT, LOWER, RIGHT, SOURCE, UPPER } from "./kit/grid.js";

/** Where names are written: under the floor for what stands on it, under an exchanger for an exchanger. */
const CAPTION = FLOOR + 18;
const FOOT = EXCHANGER.top + EXCHANGER.height + 19;

const part = (key, name, badge, ...names) => ({
  key,
  name,
  badge,
  names: names.map((place) => (typeof place[0] === "string" ? place : [name, ...place])),
});

const SOLAR = {
  STC_tank: [part("collector", "Collector", [498, -56], [498, -106, "middle"])],
  STC_preheat: [part("collector", "Collector", [704, -56], [704, -10, "middle"])],
  STC_ground: [part("collector", "Collector", [98, -56], [98, -106, "middle"])],
  STC_routed: [part("collector", "Collector", [98, -56], [98, -106, "middle"], ["Router", 308, -98, "start"])],
  PV_ESS: [
    part("array", "PV array", [100, -102], [100, -44, "middle"], ["Controller", 290, -140, "middle"]),
    part("battery", "Battery", [420, -54], [420, -8, "middle"]),
    part("inverter", "Inverter and grid", [560, -108], ["Inverter", 560, -140, "middle"]),
  ],
};

function pieces({ source, demand, heating, variant }) {
  const [absorber, emitter] = heating ? ["Evaporator", "Condenser"] : ["Condenser", "Evaporator"];
  const loop = [
    part("loop", "Loop pump", [178, UPPER], [178, UPPER + 36, "middle"]),
    part("source-hx", absorber, [SOURCE, 280], [SOURCE, FOOT, "middle"]),
  ];
  return [
    ...{
      air: [part("outdoor", "Outdoor unit", [152, 303], [194, CAPTION, "middle"])],
      ground: [part("boreholes", "Boreholes", [112, 474], [226, FLOOR + 62, "start"]), ...loop],
      water: [part("source-coil", "Submerged coil", [160, 480], [262, FLOOR + 62, "start"]), ...loop],
    }[source],
    part("compressor", "Compressor", [AXIS, 128], [AXIS, 205, "middle"]),
    demand === "tank"
      ? part("tank-hx", emitter, [DEMAND, 280], [DEMAND, FOOT, "middle"])
      : part("indoor", "Indoor unit", [600, 282], [574, 388, "middle"]),
    part("expansion", "Expansion valve", [AXIS, BOTTOM], [AXIS, CAPTION, "middle"]),
    ...(demand === "tank"
      ? [
          part("tank", "Tank", [652, 280], [652, CAPTION, "middle"]),
          part("draw", "Tap", [752, 250], ["Mains", variant === "STC_preheat" ? 772 : 741, 398, "end"]),
        ]
      : [part("room", "Room", [716, 300], [648, 142, "middle"])]),
    ...(SOLAR[variant] ?? []),
  ];
}

/** Name and key of a result in W, whose name is its key without the unit. */
const power = (name) => ({ name, key: `${name} [W]` });
const warmth = (name) => ({ name, key: `${name} [°C]` });

const SOLAR_LABELS = {
  STC_tank: [
    { x: 672, y: 34, ...power("Q_solar_tank"), of: "collector" },
    { x: 602, y: -132, ...power("E_stc_pump"), of: "collector", anchor: "middle" },
  ],
  STC_preheat: [{ x: 636, y: 34, ...power("Q_solar_tank"), of: "collector", anchor: "end" }],
  STC_ground: [
    { x: 62, y: 66, ...power("Q_solar_ground"), of: "collector" },
    { x: 212, y: -132, ...power("E_stc_pump"), of: "collector", anchor: "middle" },
  ],
  STC_routed: [
    { x: 672, y: 34, ...power("Q_solar_tank"), of: "collector" },
    { x: 62, y: 66, ...power("Q_solar_ground"), of: "collector" },
    { x: 212, y: -132, ...power("E_stc_pump"), of: "collector", anchor: "middle" },
  ],
  PV_ESS: [
    { x: 182, y: -138, ...power("E_pv_out"), of: "array" },
    { x: 280, y: -56, ...power("E_dump"), of: "array", anchor: "end" },
    { x: 476, y: -138, ...power("E_pv_to_inv"), of: "inverter", anchor: "middle" },
    { x: 388, y: -56, ...power("E_ess_chg"), of: "battery", anchor: "end" },
    { x: 452, y: -56, ...power("E_ess_dis"), of: "battery" },
    { x: 572, y: -56, ...power("E_inv_out"), of: "inverter" },
    { x: 46, y: 46, ...power("E_grid_import"), of: "inverter" },
  ],
};

function labels({ source, demand, heating, variant }) {
  // Where something else stands at the plug, the machine's input is written over the line that feeds its parts.
  const crowded = ["STC_ground", "STC_routed", "PV_ESS"].includes(variant);
  const list = [
    { x: AXIS, y: 256, name: "cop_sys", key: "cop_sys [-]", of: "machine", anchor: "middle", large: true },
    { ...(crowded ? { x: 300, y: -6 } : { x: 46, y: 46 }), ...power("E_tot"), of: "machine" },
    { x: AXIS - (heating ? 60 : -60), y: 56, ...power("E_cmp"), of: "compressor", anchor: heating ? "end" : "start" },
    // What the shell gives off closes the balance of the two exchangers and the compressor.
    { x: AXIS - (heating ? 60 : -60), y: 100, ...power("Q_cmp_loss"), of: "compressor", anchor: heating ? "end" : "start" },
  ];
  // The refrigerant's temperatures stand inside the loop beside their pipes, those of the valve below them.
  const sides = [{ x: LEFT + 11, anchor: "start" }, { x: RIGHT - 11, anchor: "end" }];
  const [suction, discharge] = heating ? sides : sides.toReversed();
  const [cold, warm] = heating ? [LEFT + 24, RIGHT - 24] : [RIGHT - 24, LEFT + 24];
  list.push(
    { ...suction, y: 229, key: "T_ref_cmp_in [°C]", of: "compressor" },
    { ...discharge, y: 229, key: "T_ref_cmp_out [°C]", of: "compressor" },
    { x: warm, y: BOTTOM + 21, key: "T_ref_exp_in [°C]", of: "expansion", anchor: "middle" },
    { x: cold, y: BOTTOM + 21, key: "T_ref_exp_out [°C]", of: "expansion", anchor: "middle" },
  );
  if (source === "air") {
    list.push(
      { x: 42, y: 368, name: "T0", key: "T0", of: "outdoor", anchor: "middle", given: true },
      { x: 6, y: 206, ...warmth("T_ou_a_out"), of: "outdoor" },
      { x: 162, y: 96, ...power("E_ou_fan"), of: "outdoor" },
      { x: 258, y: 160, ...power("Q_ref_ou"), of: "outdoor", anchor: "middle" },
    );
  } else {
    list.push(
      { x: 190, y: variant ? 116 : 96, ...power("E_pmp"), of: "loop" },
      { x: 128, y: 184, name: "T_source", key: "T_source", of: "loop", anchor: "middle", given: true },
      { x: 90, y: 196, ...warmth("T_bhe_f_out"), of: "loop" },
      { x: 142, y: LOWER - 32, ...warmth("T_bhe_f_in"), of: "loop" },
      source === "ground"
        ? { x: SOURCE, y: 172, ...power("Q_ref_ground"), of: "source-hx", anchor: "middle" }
        : { x: SOURCE, y: 172, ...power("Q_ref_water"), of: "source-hx", anchor: "middle" },
    );
    if (source === "ground") list.push({ x: 226, y: FLOOR + 86, ...warmth("Ts"), of: "boreholes" });
  }
  if (demand === "tank") {
    list.push(
      { x: DEMAND, y: 170, name: "Q_ref_tank", key: "Q_ref_tank", of: "tank-hx", anchor: "middle", given: true },
      { x: DEMAND, y: 172, ...power("Q_ref_tank"), of: "tank-hx", anchor: "middle" },
      { x: 652, y: 274, name: "T_tank_w", key: "T_tank_w", of: "tank", anchor: "middle", given: true },
    );
  } else {
    list.push(
      { x: 612, y: 44, ...power("E_iu_fan"), of: "indoor" },
      { x: 520, y: 174, ...power("Q_ref_iu"), of: "indoor" },
      { x: 652, y: 190, ...warmth("T_iu_a_out"), of: "indoor" },
      { x: 734, y: 274, name: "T_a_room", key: "T_a_room", of: "room", anchor: "middle", given: true },
      { x: 734, y: 322, name: "Q_r_iu", key: "Q_r_iu", of: "room", anchor: "middle", given: true },
    );
  }
  return [...list, ...(SOLAR_LABELS[variant] ?? [])];
}

export function layout(machine) {
  return {
    parts: Object.fromEntries(pieces(machine).map((piece, i) => [piece.key, { ...piece, number: i + 1 }])),
    labels: labels(machine),
  };
}
