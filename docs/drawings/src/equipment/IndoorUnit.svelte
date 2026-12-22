<svelte:options namespace="svg" />
<!-- An indoor unit on the wall, in section: the coil that the cycle's pipes reach through the wall, and the cross-flow
     fan that draws room air over it. -->
<script>
  import { LOWER, polar, series, UPPER } from "../kit/grid.js";
  import Heat from "../kit/Heat.svelte";
  import FinnedCoil from "./FinnedCoil.svelte";
  let { stream, heat } = $props();
  const left = 508;
  const right = 640;
  const top = 202;
  const bottom = LOWER + 40;
  const passes = 8;
  const pitch = (LOWER - UPPER) / (passes - 1);
  const radius = 31;
  const vanes = series(0, 18, 20)
    .map((angle) => `M${polar(20, angle).join(" ")}Q${polar(26, angle + 13).join(" ")} ${polar(radius - 1.5, angle + 8).join(" ")}`)
    .join("");
  const body = (by, corner, front) =>
    `M${left + by} ${top + by + corner}a${corner} ${corner} 0 0 1 ${corner} ${-corner}H${right - by - front}a${front} ${front} 0 0 1 ${front} ${front}V${bottom - by - corner}a${corner} ${corner} 0 0 1 ${-corner} ${corner}H${left + by + corner}a${corner} ${corner} 0 0 1 ${-corner} ${-corner}z`;
</script>

<g>
  <path class="sd-edge" fill="url(#sd-side)" d={body(0, 7, 24)} />
  <path class="sd-recess" d={body(8, 5, 18)} />
  <path class="sd-scroll" d="M{left + 76} {UPPER + 12}C{left + 52} {UPPER + 34} {left + 54} {UPPER + 84} {left + 90} {UPPER + 88}" />
  <FinnedCoil x={left + 20} y={UPPER - pitch / 2} width={34} height={pitch * passes} {passes} {stream} side="left" />
  <g transform="translate({left + 92} {(UPPER + LOWER) / 2 + 2})">
    <circle class="sd-fine" fill="url(#sd-well)" r={radius} />
    <g class="sd-rotor">
      <path class="sd-vanes" d={vanes} />
      <circle class="sd-wheel" r={radius - 1.5} /><circle class="sd-wheel" r="20" />
      <circle class="sd-fine" fill="url(#sd-steel)" r="5" />
    </g>
  </g>
  <path class="sd-pan" d="M{left + 14} {LOWER + 17}h46v3a4 4 0 0 1-4 4h-38a4 4 0 0 1-4-4z" />
  <path class="sd-cut" d={body(8, 5, 18)} />
  <path class="sd-louver" d={series(UPPER - 14, 8, 4).map((y) => `M${right - 9} ${y}l9 4`).join("")} />
  <path class="sd-louver" d={series(LOWER - 14, 8, 5).map((y) => `M${right - 9} ${y}h9`).join("")} />
  <Heat x={left + 37} y={(UPPER + LOWER) / 2} to={heat} />
</g>
