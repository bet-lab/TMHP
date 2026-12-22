<svelte:options namespace="svg" />
<!-- A machine: source on the left, refrigerant cycle in the middle, demand on the right, electricity along the top. A
     solar or battery variant adds its equipment above. -->
<script>
  import Cycle from "./Cycle.svelte";
  import Electric from "./Electric.svelte";
  import Air from "./equipment/Air.svelte";
  import Borehole from "./equipment/Borehole.svelte";
  import Collar from "./equipment/Collar.svelte";
  import Ground from "./equipment/Ground.svelte";
  import House from "./equipment/House.svelte";
  import IndoorUnit from "./equipment/IndoorUnit.svelte";
  import LoopPump from "./equipment/LoopPump.svelte";
  import OutdoorUnit from "./equipment/OutdoorUnit.svelte";
  import PlateExchanger from "./equipment/PlateExchanger.svelte";
  import Plug from "./equipment/Plug.svelte";
  import SourceWater from "./equipment/SourceWater.svelte";
  import Tank from "./equipment/Tank.svelte";
  import Tap from "./equipment/Tap.svelte";
  import Defs from "./kit/Defs.svelte";
  import { AXIS, BOTTOM, DEMAND, EXCHANGER, FLOOR, LOWER, POWER, SOURCE, UPPER, WIDTH } from "./kit/grid.js";
  import Label from "./kit/Label.svelte";
  import Part from "./kit/Part.svelte";
  import Pipe from "./kit/Pipe.svelte";
  import Wire from "./kit/Wire.svelte";
  import { layout } from "./layout.js";
  import Solar from "./Solar.svelte";

  let { title, source, demand, heating, variant, version } = $props();
  const { parts, labels } = $derived(layout({ source, demand, heating, variant }));
  const solar = $derived(variant.startsWith("STC"));
  const top = $derived({ "": 0, PV_ESS: -170 }[variant] ?? -150);
  const depth = FLOOR + 128;
  const bottom = $derived(source === "air" ? FLOOR + 28 : depth);

  // Where the cycle's pipes end on each side, what flows in the two exchangers, and which way heat goes.
  const reach = EXCHANGER.width / 2 + 4;
  const sourceSide = $derived(source === "air" ? { x: 283, upper: UPPER, lower: BOTTOM } : { x: SOURCE + reach, upper: UPPER, lower: LOWER });
  const demandSide = $derived({ x: demand === "room" ? 526 : DEMAND - reach, upper: UPPER, lower: LOWER });
  const [absorbing, giving] = $derived(heating ? ["cold-run", "hot-run"] : ["hot-run", "cold-run"]);
  const heat = $derived(heating ? "right" : "left");

  // The loop between the source and its exchanger: up at `supply`, down at `back`.
  const [supply, back] = [97, 127];
  const collected = $derived(variant === "STC_ground" || variant === "STC_routed");

  // The supply line: from the plug to the last consumer, with a drop to each of the others.
  const plug = $derived(collected ? 106 : 34);
  const mover = $derived(source === "air" ? [152, 199] : [178, UPPER - 18]);
  const compressor = $derived([AXIS + (heating ? -44 : 44), 94]);
  const last = $derived(demand === "room" ? [600, 150] : compressor);
  // Where a second line joins from the right, the last drop is a branch as well, not the line's end.
  const joined = $derived(variant === "STC_tank" || variant === "PV_ESS");
  const others = $derived([mover, ...(demand === "room" ? [compressor] : []), ...(joined ? [last] : [])]);
</script>

<svg
  class="sd-drawing"
  xmlns="http://www.w3.org/2000/svg"
  viewBox="0 {top} {WIDTH} {bottom - top}"
  role="img"
  aria-label={title}
  data-sources={version}
>
  <Defs />
  {#if source === "air"}<rect class="sd-floor" x="0" y={FLOOR} width={WIDTH} height="1.500" />
  {:else}<Ground left={0} right={WIDTH} {depth} />{/if}

  <Wire points={[[plug, POWER], [last[0], POWER], ...(joined ? [] : [last])]} />
  {#each others as [x, y]}<Wire points={[[x, POWER], [x, y]]} joints={[[x, POWER]]} />{/each}
  <Plug x={plug} y={POWER} />

  {#if source === "air"}
    <Part part={parts.outdoor}>
      <OutdoorUnit stream={absorbing} heat={heat} />
      <Air x={80} y={LOWER} length={66} />
      <Air x={14} y={UPPER + 24} length={66} turn={180} />
    </Part>
  {:else}
    {#if source === "ground"}
      <Part part={parts.boreholes}>
        <Borehole x={32} bottom={depth - 14} down={collected ? "left" : ""} />
        <Borehole x={192} bottom={depth - 14} />
        <Borehole x={(supply + back) / 2} bottom={depth - 14} down="right" />
      </Part>
    {:else}
      <Part part={parts["source-coil"]}><SourceWater left={24} right={244} {depth} {supply} {back} /></Part>
    {/if}
    <Part part={parts.loop}>
      <Pipe medium="brine" points={[[supply, FLOOR], [supply, UPPER], [SOURCE - reach, UPPER]]} arrows={[[supply, 330, "up"]]} />
      <Pipe medium="brine" points={[[SOURCE - reach, LOWER], [back, LOWER], [back, FLOOR]]} arrows={[[178, LOWER, "left"]]} />
      <Collar x={supply} y={FLOOR - 3} /><Collar x={back} y={FLOOR - 3} />
      <LoopPump x={178} y={UPPER} />
    </Part>
    <Part part={parts["source-hx"]}>
      <PlateExchanger x={SOURCE} inner={absorbing} outer="brine-run" innerDown={!heating} {heat} />
    </Part>
  {/if}

  {#if demand === "room"}
    <Part part={parts.room}><House /></Part>
    <Wire points={[[600, 112], [600, 202]]} />
    <Part part={parts.indoor}>
      <IndoorUnit stream={giving} {heat} />
      <Air x={712} y={UPPER} length={64} />
      <Air x={650} y={LOWER + 2} length={36} turn={180} />
    </Part>
  {:else}
    <Part part={parts.tank}><Tank x={652} top={158} /></Part>
    <Part part={parts.draw}><Tap outlet={677} inlet={684} depth={FLOOR + 24} preheat={variant === "STC_preheat" ? -47 : null} /></Part>
    <Part part={parts["tank-hx"]}>
      <Pipe medium="water" points={[[DEMAND + reach, UPPER], [618, UPPER]]} arrows={[[588, UPPER, "right"]]} />
      <Pipe medium="water" points={[[618, LOWER], [DEMAND + reach, LOWER]]} arrows={[[584, LOWER, "left"]]} />
      <PlateExchanger x={DEMAND} inner="water-run" outer={giving} innerDown={false} heat="right" />
    </Part>
  {/if}

  <Cycle {heating} source={sourceSide} demand={demandSide} {parts} />
  {#if solar}<Part part={parts.collector}><Solar {variant} edge={-38} /></Part>{/if}
  {#if variant === "PV_ESS"}<Electric {parts} />{/if}

  <g class="sd-labels">
    {#each labels as label}<Label {...label} />{/each}
  </g>
  <g class="sd-badges" aria-hidden="true">
    {#each Object.values(parts) as { key, name, badge: [x, y], number }}
      <g data-badge={key} data-name={name}><circle cx={x} cy={y} r="20" /><text {x} y={y + 9} text-anchor="middle">{number}</text></g>
    {/each}
  </g>
</svg>
