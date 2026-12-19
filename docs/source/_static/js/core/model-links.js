/** Follow only the fragments that moved from this page: a guide's to theory or the API, a section's to its new page. */
(function () {
  "use strict";

  function followBookmark() {
    const target = document.getElementById(location.hash.slice(1))?.closest(".moved-anchor");
    if (!target) return;
    const link = target.parentElement;
    const destination = new URL(link.href);
    // A moved section names the anchor of its new page, or "" for the top of it.
    destination.hash = target.dataset.hash ?? target.id;
    location.replace(destination);
  }

  window.addEventListener("hashchange", followBookmark);
  followBookmark();
})();
