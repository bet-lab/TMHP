<svelte:options namespace="svg" />
<!-- A circulating pump between two flanges, its volute cut open onto the impeller. The origin is the shaft; the flow is
     to the right, `turn` degrees round. -->
<script>
  import { blade } from "../kit/grid.js";
  let { x, y, turn = 0, liquid = "brine" } = $props();
  const vane = blade({ hub: 3.5, tip: 11.5, sweep: 70, root: 26, width: 20 });
</script>

<g transform="translate({x} {y}) rotate({turn})">
  <path class="sd-edge" fill="url(#sd-bar)" d="M-28-7h56v14h-56z" />
  <path class="sd-edge" fill="url(#sd-steel)" d="M-29-11h5.500v22h-5.500zM23.500-11h5.500v22h-5.500z" />
  <circle class="sd-edge" fill="url(#sd-iron)" r="19.500" />
  <circle class="sd-volute sd-{liquid}" r="13.500" />
  <g class="sd-rotor">
    {#each [0, 60, 120, 180, 240, 300] as angle}
      <path class="sd-vane" d={vane} transform="rotate({angle})" />
    {/each}
    <circle class="sd-fine" fill="url(#sd-steel)" r="4.500" />
  </g>
</g>
