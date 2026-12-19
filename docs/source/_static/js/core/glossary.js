/**
 * ⑥ Inline glossary popovers.
 *
 * Wraps an existing `<span class="glossary" data-term="xxx">` in any
 * page with hover/focus → small popover showing the term name, a 1-2
 * line definition, and a link to the concept page. Terms come from
 * /_static/data/glossary.json.
 *
 * Hover-bridge: a short hide timer lets the user travel from the
 * underlined term to the popover (to click the "Concepts page" link)
 * without the popover vanishing mid-motion. Either end of the bridge —
 * the span or the popover — cancels a pending hide on mouseenter.
 */
(function () {
  "use strict";

  const HIDE_DELAY_MS = 220;

  const STATE = { terms: null, active: null, pop: null, hideTimer: null };

  const root = new URL("../../../", document.currentScript.src);

  /** Resolve the dictionary against the published script, including a Pages prefix. */
  async function loadTerms() {
    if (STATE.terms) return STATE.terms;
    const response = await fetch(new URL("_static/data/glossary.json", root));
    if (!response.ok) throw new Error(response.statusText);
    STATE.terms = await response.json();
    return STATE.terms;
  }

  /** Keep the definition open while moving between its trigger and link. */
  function cancelHide() {
    if (STATE.hideTimer) {
      clearTimeout(STATE.hideTimer);
      STATE.hideTimer = null;
    }
  }

  /** Leave a short gap for the pointer to cross before dismissal. */
  function scheduleHide() {
    cancelHide();
    STATE.hideTimer = setTimeout(() => {
      STATE.hideTimer = null;
      doHide();
    }, HIDE_DELAY_MS);
  }

  /** Reuse one nonmodal definition with a follow-up link for all terms. */
  function ensurePopover() {
    if (STATE.pop) return STATE.pop;
    const el = document.createElement("div");
    el.className = "glossary-pop";
    el.id = "tmhp-definition";
    el.hidden = true;
    el.innerHTML = '<div class="head"></div><div class="def"></div><a class="link">Read more</a>';
    el.addEventListener("focusin", cancelHide);
    el.addEventListener("focusout", scheduleHide);
    // Either end of the hover bridge cancels a pending hide; leaving the
    // popover reschedules one.
    el.addEventListener("mouseenter", cancelHide);
    el.addEventListener("mouseleave", scheduleHide);
    document.body.appendChild(el);
    STATE.pop = el;
    return el;
  }

  /** Populate the popover and keep it inside the visible viewport. */
  function show(span, entry) {
    cancelHide();
    const pop = ensurePopover();
    pop.hidden = false;
    pop.querySelector(".head").textContent = entry.name;
    pop.querySelector(".def").textContent = entry.def;
    pop.querySelector("a").href = new URL(entry.link, root).href;
    pop.querySelector("a").setAttribute("aria-label", "Read more about " + entry.name);
    // Show invisibly first so the browser computes the real popover size,
    // then position it. 2 px gap (down from 4) closes the dead zone the
    // cursor used to cross when reaching for the link.
    pop.style.visibility = "hidden";
    pop.classList.add("visible");
    const span_r = span.getBoundingClientRect();
    const pop_r = pop.getBoundingClientRect();
    const margin = 8;

    // Horizontal clamp: right-align to the viewport edge if the natural
    // (left-aligned) placement would overflow off-screen.
    let left = span_r.left;
    if (left + pop_r.width > window.innerWidth - margin) {
      left = Math.max(margin, window.innerWidth - pop_r.width - margin);
    }

    // Vertical flip: place above the span if there isn't room below
    // (terms near the bottom of the viewport on short windows / phones).
    let top = span_r.bottom + 2;
    if (top + pop_r.height > window.innerHeight - margin) {
      top = Math.max(margin, span_r.top - pop_r.height - 2);
    }

    pop.style.top = `${window.scrollY + top}px`;
    pop.style.left = `${window.scrollX + left}px`;
    pop.style.visibility = "";
    STATE.active = span;
  }

  /** Hide the link from keyboard navigation as well as pointer interaction. */
  function doHide() {
    if (STATE.pop) {
      STATE.pop.classList.remove("visible");
      STATE.pop.hidden = true;
    }
    STATE.active = null;
  }

  /** Enhance only defined terms, leaving plain text when the dictionary is offline. */
  async function attach() {
    const spans = document.querySelectorAll("span.glossary[data-term]");
    if (!spans.length) return;
    const terms = await loadTerms().catch(() => null);
    if (!terms) return;

    spans.forEach(span => {
      const term = terms[span.dataset.term];
      if (!term) return;
      span.tabIndex = 0;
      span.setAttribute("aria-label", term.name);

      span.addEventListener("mouseenter", () => show(span, term));
      span.addEventListener("mouseleave", scheduleHide);
      span.addEventListener("focus", () => show(span, term));
      span.addEventListener("blur", scheduleHide);
      span.addEventListener("click", () => show(span, term));
      span.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          show(span, term);
          STATE.pop.querySelector("a").focus();
        }
      });
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !STATE.active) return;
      if (STATE.pop.contains(document.activeElement)) STATE.active.focus();
      cancelHide();
      doHide();
    });
    document.addEventListener("click", (e) => {
      if (STATE.active && !STATE.active.contains(e.target) &&
          STATE.pop && !STATE.pop.contains(e.target)) {
        cancelHide();
        doHide();
      }
    });
  }

  window.tmhpGlossary = { attach };
})();
