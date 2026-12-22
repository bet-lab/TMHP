<svelte:options namespace="svg" />
<!-- A solar collector and the loop that carries its heat to where the variant sends it: into the tank, into the mains
     line, into the borehole field, or to one of the two behind a router. -->
<script>
  import Collar from "./equipment/Collar.svelte";
  import Collector from "./equipment/Collector.svelte";
  import LoopPump from "./equipment/LoopPump.svelte";
  import Router from "./equipment/Router.svelte";
  import Sun from "./equipment/Sun.svelte";
  import { FLOOR, POWER } from "./kit/grid.js";
  import Pipe from "./kit/Pipe.svelte";
  import Wire from "./kit/Wire.svelte";
  let { variant, edge } = $props();
  // The levels of the collector's two headers: water enters the lower one and leaves the upper one, to its pump.
  const [low, high] = [edge - 9, edge - 49];
  const [cold, hot] = [632, 654];
</script>

{#if variant === "STC_tank"}
  <Wire points={[[352, POWER], [602, POWER], [602, high]]} joints={[[352, POWER]]} />
  <Pipe medium="water" points={[[cold, 366], [cold, low], [510, low]]} arrows={[[cold, 118, "up"]]} />
  <Pipe medium="water" points={[[550, high], [hot, high], [hot, 206]]} arrows={[[hot, 118, "down"]]} />
  <LoopPump x={602} y={high} liquid="water" />
  <Collector x={498} y={edge} />
  <Sun x={416} y={edge - 72} />
{:else if variant === "STC_preheat"}
  <Pipe medium="water" points={[[hot, high], [hot, 366]]} arrows={[[hot, 90, "down"]]} />
  <Collector x={704} y={edge} mirrored />
  <Sun x={588} y={edge - 58} />
{:else}
  {@const routed = variant === "STC_routed"}
  <Wire points={[[212, POWER], [212, high]]} joints={[[212, POWER]]} />
  <Pipe medium="brine" points={[[47, FLOOR], [47, low]]} arrows={[[47, 330, "up"]]} />
  {#if routed}
    <Pipe medium="water" points={[[cold, 366], [cold, low], [120, low]]} arrows={[[cold, 118, "up"], [440, low, "left"]]} />
  {/if}
  <Pipe
    medium="brine"
    points={[...(routed ? [[282, high + 18]] : [[150, high], [282, high]]), [282, -8], [17, -8], [17, FLOOR]]}
    arrows={[[190, -8, "left"], [17, 270, "down"]]}
  />
  {#if routed}
    <Pipe medium="water" points={[[150, high], [hot, high], [hot, 206]]} arrows={[[440, high, "right"], [hot, 118, "down"]]} />
  {/if}
  <LoopPump x={212} y={high} liquid={routed ? "water" : "brine"} />
  {#if routed}<Router x={282} y={high} />{/if}
  <Collector x={98} y={edge} liquid={routed ? "water" : "brine"} />
  <Sun x={26} y={edge - 72} />
  <Collar x={17} y={FLOOR - 3} /><Collar x={47} y={FLOOR - 3} />
{/if}
