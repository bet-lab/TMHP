// Every drawing of the documentation, by file name. `variant` is what a solar and battery subclass adds to its boiler.
const machine = (title, source, demand, more = {}) => ({ title, source, demand, heating: true, variant: "", ...more });

const BOILERS = {
  ashpb: ["Air-source heat pump boiler", "air", "tank"],
  gshpb: ["Ground-source heat pump boiler", "ground", "tank"],
  wshpb: ["Water-source heat pump boiler", "water", "tank"],
};
const ADDITIONS = {
  STC_tank: "with a solar collector on the tank",
  STC_preheat: "with a solar collector in the mains line",
  STC_ground: "with a solar collector on the borehole field",
  STC_routed: "with a solar collector routed to the tank or the borehole field",
  PV_ESS: "with a photovoltaic array and a battery",
};
const VARIANTS = {
  ashpb: ["STC_tank", "STC_preheat", "PV_ESS"],
  gshpb: ["STC_tank", "STC_preheat", "STC_ground", "STC_routed", "PV_ESS"],
};

export const machines = {
  ashp: machine("Air-source heat pump, heating a room", "air", "room"),
  "ashp-cooling": machine("Air-source heat pump, cooling a room", "air", "room", { heating: false }),
  gshp: machine("Ground-source heat pump, heating a room", "ground", "room"),
  "gshp-cooling": machine("Ground-source heat pump, cooling a room", "ground", "room", { heating: false }),
};
for (const [name, base] of Object.entries(BOILERS)) {
  machines[name] = machine(...base);
  for (const variant of VARIANTS[name] ?? []) {
    const file = `${name}-${variant.toLowerCase().replace("_", "-")}`;
    machines[file] = machine(`${base[0]} ${ADDITIONS[variant]}`, base[1], base[2], { variant });
  }
}
