<svelte:options namespace="svg" />
<!-- A flat-plate collector on its stand: absorber, riser tubes between two headers, frame and glass. The origin is the
     middle of its lower edge. The lower header ends at the left, the upper one at the right; `mirrored` turns it
     round. -->
<script>
  import { series } from "../kit/grid.js";
  let { x, y, liquid = "water", mirrored = false } = $props();
  const lean = 20;
  const tubes = series(-34, 13.6, 6).map((at) => `M${at} -9L${at + 14} -49`).join("");
  const headers = "M-52-9H40M-26-49H64";
</script>

<g transform="translate({x} {y}){mirrored ? ' scale(-1 1)' : ''}">
  <path class="sd-stand" d="M-34 0v9M46 0v9M66-30L58 9M-42 9h108" />
  <path class="sd-edge" fill="url(#sd-steel)" d="M-52 0L{-52 + lean}-58H{52 + lean}L52 0Z" />
  <path class="sd-fine" fill="url(#sd-screen)" d="M-46-4L{-46 + lean * 0.86}-54H{46 + lean * 0.86}L46-4Z" />
  <g class="sd-pipe sd-thin sd-{liquid}">
    <path class="sd-wall" d={tubes + headers} />
    <path class="sd-medium" d={tubes + headers} />
  </g>
  <path class="sd-glare" d="M-22-54h20L-20-4h-20zM6-54h9L-3-4h-9z" />
</g>
