/** Follow only the fragments Sphinx moved from this guide to theory or the API. */
(function () {
  "use strict";

  function followBookmark() {
    const target = document.getElementById(location.hash.slice(1))?.closest(".moved-anchor");
    if (!target) return;
    const link = target.parentElement;
    const destination = new URL(link.href);
    destination.hash = target.id;
    location.replace(destination);
  }

  window.addEventListener("hashchange", followBookmark);
  followBookmark();
})();
