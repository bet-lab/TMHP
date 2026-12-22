<svelte:options namespace="svg" />
<!-- What draws hot water: the pipe from the top of the tank, the valve that mixes it with cold water, a shower, and the
     mains with their meter. The mains also refill the tank. With `preheat` a collector stands in the refill line: the
     mains then go up along the edge to it, and `preheat` is the level where they enter. -->
<script>
  import { FLOOR } from "../kit/grid.js";
  import Pipe from "../kit/Pipe.svelte";
  import Meter from "./Meter.svelte";
  import MixingValve from "./MixingValve.svelte";
  import Shower from "./Shower.svelte";
  let { outlet, inlet, preheat = null, depth } = $props();
  const tap = $derived(preheat === null ? 752 : 734);
  const mains = $derived(preheat === null ? 752 : 787);
  const valve = $derived(preheat === null ? 218 : 226);
</script>

<g>
  {#if preheat === null}
    <Pipe medium="mains" points={[[mains, 376], [inlet, 376]]} arrows={[[722, 376, "left"]]} />
    <Pipe medium="mains" points={[[mains, depth], [mains, valve + 20]]} arrows={[[mains, 308, "up"]]} />
  {:else}
    <Pipe medium="mains" points={[[mains, 334], [tap, 334], [tap, valve + 20]]} arrows={[[tap, 292, "up"]]} />
    <Pipe medium="mains" points={[[mains, depth], [mains, preheat], [mains - 40, preheat]]} arrows={[[mains, 170, "up"]]} />
  {/if}
  <Pipe medium="water" points={[[outlet, 184], [outlet, 128], [tap, 128], [tap, valve - 20]]} arrows={[[(outlet + tap) / 2 + 2, 128, "right"]]} />
  <Pipe medium="water" thin points={[[tap + 18, valve], [tap + 27, valve], [tap + 27, valve + 28]]} radius={8} />
  <MixingValve x={tap} y={valve} />
  <Shower x={tap + 27} y={valve + 30} />
  <Meter x={mains} y={preheat === null ? 345 : 372} />
</g>
