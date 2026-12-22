<svelte:options namespace="svg" />
<!-- A battery; the origin is the middle of its top. -->
<script>
  let { x, y } = $props();
</script>

<g transform="translate({x} {y})">
  <path class="sd-edge" fill="url(#sd-steel)" d="M-14-5h9v6h-9zM5-5h9v6h-9z" />
  <rect class="sd-edge" fill="url(#sd-side)" x="-24" width="48" height="58" rx="5" />
  <rect class="sd-recess" x="-17" y="9" width="34" height="40" rx="3" />
  <path class="sd-charge" d="M-14 38.500h28v7.500h-28zM-14 29h28v7.500h-28zM-14 19.500h28v7.500h-28z" />
  <path class="sd-charge-empty" d="M-14 12h28v5.500h-28z" />
</g>
