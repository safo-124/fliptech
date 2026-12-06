/*
 * Pop-up messages for the back office (the toasts in base_site.html).
 *
 * Django's messages ("The order was changed successfully", "Payout sent")
 * arrive already in the page as a list in the bottom-right corner, so they
 * show even without this script. This adds what makes them feel like an app:
 *
 *   - they stack, newest in front, and spread out on hover or focus;
 *   - success, info and warning fade after a few seconds (paused while the
 *     pointer or keyboard is on them); errors stay until closed;
 *   - the close button and Escape dismiss them.
 */
(function () {
  "use strict";

  var LIFETIME = { success: 5000, info: 5000, debug: 5000, warning: 8000 };
  var GAP = 8;

  function ready(fn) {
    if (document.readyState !== "loading") fn();
    else document.addEventListener("DOMContentLoaded", fn);
  }

  ready(function () {
    var list = document.querySelector(".bo-toasts");
    if (!list) return;
    var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var open = false;

    function toasts() {
      return Array.prototype.filter.call(list.children, function (el) {
        return !el.classList.contains("is-leaving");
      });
    }

    function layout() {
      var items = toasts();
      if (!items.length) {
        list.remove();
        return;
      }
      var offset = 0;
      var newestHeight = items[items.length - 1].offsetHeight;
      for (var i = items.length - 1, depth = 0; i >= 0; i--, depth++) {
        var el = items[i];
        if (open) {
          el.style.setProperty("--y", -offset + "px");
          el.style.setProperty("--s", 1);
          el.style.setProperty("--o", 1);
          offset += el.offsetHeight + GAP;
        } else {
          el.style.setProperty("--y", -Math.min(depth, 2) * 10 + "px");
          el.style.setProperty("--s", 1 - Math.min(depth, 2) * 0.05);
          el.style.setProperty("--o", depth > 2 ? 0 : 1);
        }
        el.style.zIndex = String(100 - depth);
        el.setAttribute("aria-hidden", !open && depth > 2 ? "true" : "false");
      }
      list.style.setProperty(
        "--stack-height",
        (open ? offset - GAP : newestHeight + Math.min(items.length - 1, 2) * 10) + "px"
      );
    }

    function dismiss(el) {
      if (el.classList.contains("is-leaving")) return;
      el.classList.add("is-leaving");
      layout();
      setTimeout(function () {
        el.remove();
        layout();
      }, reduced ? 0 : 300);
    }

    function hovered() {
      return list.matches(":hover") || list.contains(document.activeElement);
    }

    list.classList.add("is-stacked");

    toasts().forEach(function (el, index) {
      var kind = ["success", "info", "debug", "warning", "error"].filter(function (k) {
        return el.classList.contains(k);
      })[0];
      var close = el.querySelector(".bo-toast-close");
      if (close) close.addEventListener("click", function () { dismiss(el); });

      if (!reduced) {
        el.classList.add("is-entering");
        setTimeout(function () { el.classList.remove("is-entering"); }, 40 + index * 70);
      }

      var lifetime = LIFETIME[kind];
      if (!lifetime) return; // errors stay until closed
      var left = lifetime + index * 400;
      var tick = setInterval(function () {
        if (hovered() || document.hidden) return;
        left -= 250;
        if (left <= 0) {
          clearInterval(tick);
          dismiss(el);
        }
      }, 250);
    });

    function setOpen(value) {
      if (open === value) return;
      open = value;
      layout();
    }
    list.addEventListener("mouseenter", function () { setOpen(true); });
    list.addEventListener("mouseleave", function () { if (!list.contains(document.activeElement)) setOpen(false); });
    list.addEventListener("focusin", function () { setOpen(true); });
    list.addEventListener("focusout", function () {
      setTimeout(function () { if (!hovered()) setOpen(false); }, 0);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape" || !list.isConnected) return;
      var items = toasts();
      if (items.length) dismiss(items[items.length - 1]);
    });
    window.addEventListener("resize", layout);

    layout();
  });
})();
