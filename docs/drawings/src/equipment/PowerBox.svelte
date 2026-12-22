<svelte:options namespace="svg" />
<!-- A wall box of the electrical side: the charge controller shows direct current, the inverter the wave it makes. The
     origin is its middle. -->
<script>
  let { x, y, kind } = $props();
</script>

<g transform="translate({x} {y})">
  <rect class="sd-edge" fill="url(#sd-shell)" x="-29" y="-23" width="58" height="46" rx="6" />
  <path class="sd-hair" d="M-24 17.500h48M-24 14h48" />
  <rect class="sd-display" x="-21" y="-16" width="42" height="24" rx="3" />
  {#if kind === "inverter"}
    <path class="sd-readout" d="M-15-4c5-13 10-13 15 0s10 13 15 0" />
  {:else}
    <path class="sd-readout" d="M-14-8H14M-14 0h7M-3.500 0h7M7 0h7" />
  {/if}
</g>
