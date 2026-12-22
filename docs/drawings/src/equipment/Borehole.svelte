<svelte:options namespace="svg" />
<!-- A borehole in section: the grouted hole and the U-tube in it, whose legs stand 30 apart. `x` is its middle, `bottom`
     its foot. The flow goes down one leg, `down` ("left" or "right"), and up the other; a borehole without it is a
     neighbour in the field, drawn paler. -->
<script>
  import { FLOOR } from "../kit/grid.js";
  import Pipe from "../kit/Pipe.svelte";
  let { x, bottom, down = "" } = $props();
  const side = $derived(down === "left" ? -15 : 15);
  const foot = $derived(bottom - 10);
</script>

<g class:sd-behind={!down}>
  <path class="sd-grout" d="M{x - 24} {FLOOR}h48v{bottom - FLOOR - 5}a5 5 0 0 1-5 5h-38a5 5 0 0 1-5-5z" />
  <Pipe
    medium="brine"
    radius={15}
    points={[[x + side, FLOOR + (down ? 0 : 4)], [x + side, foot], [x - side, foot], [x - side, FLOOR + (down ? 0 : 4)]]}
    arrows={down ? [[x + side, FLOOR + 42, "down"], [x - side, FLOOR + 74, "up"]] : []}
  />
</g>
