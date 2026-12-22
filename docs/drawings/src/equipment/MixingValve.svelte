<svelte:options namespace="svg" />
<!-- A thermostatic mixing valve: hot water from above, cold from below, mixed water to the right. The origin is where
     the three meet. -->
<script>
  let { x, y } = $props();
</script>

<g transform="translate({x} {y})">
  <path class="sd-edge" fill="url(#sd-steel)" d="M-22-7h8v14h-8a3 3 0 0 1-3-3v-8a3 3 0 0 1 3-3z" />
  <path class="sd-hair" d="M-22-3.500h5M-22 0h5M-22 3.500h5" />
  <path class="sd-edge" fill="url(#sd-stem)" d="M-8-21h16v42h-16z" />
  <path class="sd-edge" fill="url(#sd-brass)" d="M0-8h20v16h-20z" />
  <circle class="sd-edge" fill="url(#sd-brass)" r="13" />
  <path class="sd-hair" d="M-8-16.500h16M-8 16.500h16M15.500-8v16" />
  <path class="sd-mark-hot" d="M-4.500-8.500l4.500 5 4.500-5z" />
  <path class="sd-mark-cold" d="M-4.500 8.500l4.500-5 4.500 5z" />
</g>
