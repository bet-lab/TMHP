<svelte:options namespace="svg" />
<!-- A coupling where a pipe meets the ground, or another pipe. -->
<script>
  let { x, y } = $props();
</script>

<path class="sd-edge" fill="url(#sd-steel)" d="M{x - 8} {y - 5}h16v10h-16z" />
