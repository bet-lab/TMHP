<svelte:options namespace="svg" />
<!-- The refrigerant cycle: compressor above, expansion valve below, and the four pipes that lead to the two heat
     exchangers. In heating the source exchanger on the left is the evaporator; in cooling the flow turns round.
     `source` and `demand` are where the pipes end: the x of each exchanger's side and the levels of its two ports. -->
<script>
  import Compressor from "./equipment/Compressor.svelte";
  import ExpansionValve from "./equipment/ExpansionValve.svelte";
  import { AXIS, BOTTOM, LEFT, RIGHT, SUCTION, TOP } from "./kit/grid.js";
  import Part from "./kit/Part.svelte";
  import Pipe from "./kit/Pipe.svelte";
  let { heating, source, demand, parts } = $props();
  const dome = TOP + 14;
  // The side the compressor sucks from and the side it feeds, each with its riser and its exchanger.
  const suction = $derived(heating ? { riser: LEFT, side: -1, ...source } : { riser: RIGHT, side: 1, ...demand });
  const discharge = $derived(heating ? { riser: RIGHT, side: 1, ...demand } : { riser: LEFT, side: -1, ...source });
  const inward = (side) => (side < 0 ? "right" : "left");
  const outward = (side) => (side < 0 ? "left" : "right");
</script>

<Part part={parts.compressor}>
  <Pipe
    medium="hot"
    points={[[AXIS, dome], [AXIS, TOP], [discharge.riser, TOP], [discharge.riser, discharge.upper], [discharge.x, discharge.upper]]}
    arrows={[[discharge.riser, 150, "down"]]}
  />
  <Pipe
    medium="cool"
    points={[[suction.x, suction.upper], [suction.riser, suction.upper], [suction.riser, SUCTION], [AXIS + suction.side * 40, SUCTION]]}
    arrows={[[suction.riser, 186, "up"]]}
  />
  <Compressor x={AXIS} y={dome} mirrored={!heating} />
</Part>
<Part part={parts.expansion}>
  <Pipe
    medium="warm"
    points={[[discharge.x, discharge.lower], [discharge.riser, discharge.lower], [discharge.riser, BOTTOM], [AXIS + discharge.side * 22, BOTTOM]].filter(
      ([, y], i) => !(discharge.lower === BOTTOM && (i === 1 || i === 2)),
    )}
    arrows={[[AXIS + discharge.side * 50, BOTTOM, inward(discharge.side)]]}
  />
  <Pipe
    medium="cold"
    points={[[AXIS + suction.side * 22, BOTTOM], [suction.riser, BOTTOM], [suction.riser, suction.lower], [suction.x, suction.lower]].filter(
      ([, y], i) => !(suction.lower === BOTTOM && (i === 1 || i === 2)),
    )}
    arrows={[[AXIS + suction.side * 50, BOTTOM, outward(suction.side)]]}
  />
  <ExpansionValve x={AXIS} y={BOTTOM} mirrored={!heating} />
</Part>
