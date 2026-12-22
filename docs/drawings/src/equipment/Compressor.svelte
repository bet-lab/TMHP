<svelte:options namespace="svg" />
<!-- A hermetic scroll compressor, cut open: gas enters the shell at the side, is squeezed between the two scrolls
     towards their middle and leaves through the dome; the motor stands below. The default efficiency map was measured
     on a scroll. The orbiting scroll is a group of its own, so that a page can move it. The origin is the top of the
     dome; the shell is 74 wide and 124 high with its feet. `mirrored` turns it round, for a cycle that runs the other
     way. -->
<script>
  import { series } from "../kit/grid.js";
  let { x, y, mirrored = false } = $props();
  const fixed = series(-21.6, 10.8, 5);
  const orbiting = series(-16.2, 10.8, 4);
  const laminations = series(69, 3, 5);
</script>

<g transform="translate({x} {y}){mirrored ? ' scale(-1 1)' : ''}">
  <path class="sd-edge" fill="url(#sd-bar)" d="M-46 114h92v5h-92z" />
  <path class="sd-rubber" d="M-42 119h10v6h-10zM32 119h10v6h-10z" />
  <path class="sd-edge" fill="url(#sd-steel)" d="M-44 61h9v22h-9z" />
  <!-- the terminal box, where the electricity line ends -->
  <path class="sd-edge" fill="url(#sd-shell)" d="M-36 28v24h-13a3 3 0 0 1-3-3v-18a3 3 0 0 1 3-3z" />
  <path class="sd-bolt" d="M-43 31l-5 9.500h4l-1.500 8 6-10.500h-4l1.500-7z" />
  <path class="sd-edge" fill="url(#sd-iron)" d="M-37 28C-37 9-19 1 0 1S37 9 37 28V100C37 112 19 118 0 118S-37 112-37 100Z" />
  <path class="sd-seam" d="M-37 27.500h74M-37 100.500h74" />
  <path class="sd-gloss" d="M-29 23C-26 13-15 8-4 7" />
  <path class="sd-edge" fill="url(#sd-steel)" d="M-7-3h14v7h-14z" />

  <!-- the window: scrolls, frame, motor, oil -->
  <path class="sd-recess" d="M-26 34a3 3 0 0 1 3-3h46a3 3 0 0 1 3 3v57a3 3 0 0 1-3 3h-46a3 3 0 0 1-3-3z" />
  <path fill="url(#sd-pockets)" d="M-25 36h50v14h-50z" />
  <path class="sd-hot-gas" d="M-2.200 31h4.400v8h-4.400z" />
  <g class="sd-fine" fill="url(#sd-steel)">
    <path d="M-26 32h23.500v4.500h-23.500zM2.500 32h23.500v4.500h-23.500z" />
    {#each fixed as at}<path d="M{at - 1.7} 36h3.400v11.500h-3.400z" />{/each}
    <g class="sd-orbit">
      {#each orbiting as at}<path d="M{at - 1.7} 38.500h3.400v11.500h-3.400z" />{/each}
      <path d="M-23.500 49.500h47v4.200h-47z" />
    </g>
    <path d="M-26 54.500h16l4 4h12l4-4h16v5h-52z" />
    <path d="M-3 57h6v34h-6z" />
    <path d="M-11 66h7.600v19h-7.600zM3.400 66h7.600v19h-7.600z" />
    <path d="M-25 67h11.500v17h-11.500zM13.500 67h11.500v17h-11.500z" />
  </g>
  <path class="sd-hair" d={laminations.map((at) => `M-25 ${at}h11.5M13.500 ${at}h11.5`).join("")} />
  <path class="sd-fine" fill="url(#sd-copper)" d="M-24 62.500h9.500a2 2 0 0 1 2 2v2.500h-13.500v-2.500a2 2 0 0 1 2-2zM14.500 62.500h9.500a2 2 0 0 1 2 2v2.500h-13.500v-2.500a2 2 0 0 1 2-2zM-26 84h13.500v2.500a2 2 0 0 1-2 2h-9.500a2 2 0 0 1-2-2zM12.500 84h13.500v2.500a2 2 0 0 1-2 2h-9.500a2 2 0 0 1-2-2z" />
  <path class="sd-oil" d="M-26 90.500h52v.500a3 3 0 0 1-3 3h-46a3 3 0 0 1-3-3z" />
  <path class="sd-cut" d="M-26 34a3 3 0 0 1 3-3h46a3 3 0 0 1 3 3v57a3 3 0 0 1-3 3h-46a3 3 0 0 1-3-3z" />
</g>
