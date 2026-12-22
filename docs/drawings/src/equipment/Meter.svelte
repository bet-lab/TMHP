<svelte:options namespace="svg" />
<!-- The water meter where the mains enter; the origin is on the pipe. -->
<script>
  let { x, y } = $props();
</script>

<g transform="translate({x} {y})">
  <path class="sd-edge" fill="url(#sd-stem)" d="M-7-17h14v34h-14z" />
  <path class="sd-hair" d="M-7-12.500h14M-7 12.500h14" />
  <circle class="sd-edge" fill="url(#sd-brass)" r="12.500" />
  <circle class="sd-dial" r="8.500" />
  <path class="sd-dial-mark" d="M0-6.500v2M6.500 0h-2M0 6.500v-2M-6.500 0h2M0 0l3.500-3.500" />
</g>
