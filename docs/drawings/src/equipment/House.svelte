<svelte:options namespace="svg" />
<!-- The room the indoor unit serves, in section: walls, roof, floor, a window and a sofa. -->
<script>
  import { FLOOR } from "../kit/grid.js";
  const left = 500;
  const right = 796;
  const eaves = 152;
  const ridge = 82;
  const middle = (left + right) / 2;
</script>

<g>
  <path class="sd-indoors" d="M{left + 4} {FLOOR}V{eaves - 2}L{middle} {ridge + 6}L{right - 4} {eaves - 2}V{FLOOR}Z" />
  <path class="sd-wall-section" d="M{left} {FLOOR}V{eaves - 4}h8V{FLOOR}zM{right - 8} {FLOOR}V{eaves - 4}h8V{FLOOR}z" />
  <path class="sd-roof" d="M{left - 12} {eaves + 3}L{middle} {ridge - 6}L{right + 4} {eaves - 1}l-3 9L{middle} {ridge + 9}L{left - 9} {eaves + 12}z" />
  <path class="sd-boards" d="M{left + 8} {FLOOR - 3}H{right - 8}v3H{left + 8}z" />
  <g>
    <rect class="sd-edge" fill="url(#sd-shell)" x="732" y="186" width="50" height="60" rx="3" />
    <path class="sd-pane" d="M736 190h19.500v52H736zM758.500 190H778v52h-19.500z" />
    <path class="sd-pane-shine" d="M740 222l13-26M762 222l13-26" />
    <path class="sd-edge" fill="url(#sd-shell)" d="M728 246h58v4.500h-58z" />
  </g>
  <g class="sd-sofa" transform="translate(716 {FLOOR - 3})">
    <path class="sd-legs" d="M-46-8v8M46-8v8" />
    <path d="M-44-44a8 8 0 0 1 8-8h72a8 8 0 0 1 8 8v26h-88z" />
    <path d="M-40-27a3 3 0 0 1 3-3h34a3 3 0 0 1 3 3v10h-40zM0-27a3 3 0 0 1 3-3h34a3 3 0 0 1 3 3v10h-40z" />
    <path d="M-56-32a6.500 6.500 0 0 1 13 0v14h86v-14a6.500 6.500 0 0 1 13 0v22a4 4 0 0 1-4 4h-104a4 4 0 0 1-4-4z" />
  </g>
</g>
