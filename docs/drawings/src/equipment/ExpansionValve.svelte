<svelte:options namespace="svg" />
<!-- An electronic expansion valve: a brass body cut open at the throat, the needle, and the stepping motor that lifts
     it. The origin is the middle of the throat. The refrigerant arrives warm on one side and leaves cold on the other;
     `mirrored` swaps the sides. -->
<script>
  let { x, y, mirrored = false } = $props();
</script>

<g transform="translate({x} {y}){mirrored ? ' scale(-1 1)' : ''}">
  <path class="sd-edge" fill="url(#sd-steel)" d="M-6-44v-3a6 6 0 0 1 12 0v3z" />
  <path class="sd-edge" fill="url(#sd-stem)" d="M-5.500-24h11v14h-11z" />
  <rect class="sd-edge" fill="url(#sd-iron)" x="-15" y="-44" width="30" height="21" rx="4" />
  <path class="sd-seam" d="M-14-37h28M-14-30h28" />
  <path class="sd-edge" fill="url(#sd-brass)" d="M-24-8.500h7v-3a2 2 0 0 1 2-2h30a2 2 0 0 1 2 2v3h7v17h-7v3a2 2 0 0 1-2 2h-30a2 2 0 0 1-2-2v-3h-7z" />
  <path class="sd-hair" d="M-20.500-8.500v17M20.500-8.500v17M-17-8.500v17M17-8.500v17" />
  <path class="sd-recess" d="M-14-9h28v18h-28z" />
  <path class="sd-warm-liquid" d="M14-7.500L1.800-2.200V2.200L14 7.500Z" />
  <path class="sd-cold-spray" d="M-14-7.500L-1.800-2.200V2.200L-14 7.500Z" />
  <path class="sd-spray" d="M-4-1.200l-8-3M-4 0h-8.500M-4 1.200l-8 3" />
  <path class="sd-fine" fill="url(#sd-steel)" d="M-2.200-13.500h4.400v9.500l-2.200 4.500l-2.200-4.500z" />
  <path class="sd-cut" d="M-14-9h28v18h-28z" />
</g>
