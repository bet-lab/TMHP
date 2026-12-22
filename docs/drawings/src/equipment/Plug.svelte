<svelte:options namespace="svg" />
<!-- The plug at the start of the electricity line; the origin is where the cable leaves it, to the right. -->
<script>
  let { x, y } = $props();
</script>

<g transform="translate({x} {y})">
  <path class="sd-fine" fill="url(#sd-bar)" d="M-30-6.500h9v3.500h-9zM-30 3h9v3.500h-9z" />
  <path class="sd-edge" fill="url(#sd-iron)" d="M-22-10h8c7 0 9 5 14 7v6c-5 2-7 7-14 7h-8z" />
</g>
