/*
 * Lists on every back-office page, in the style of a desktop app
 * (styles: the "Tables" part of admin_glass.css).
 *
 *   - the search field's help line becomes its placeholder; Enter searches;
 *   - a Filters button opens the filter panel as a pop-over, and each filter
 *     in use shows as a chip above the list whose × removes it;
 *   - the actions bar stays hidden until a row is ticked, then floats at the
 *     bottom with the actions as buttons;
 *   - page numbers sit in one switch; long cell text ends in "…" with the
 *     full text on hover.
 *
 * Django still owns every form, link and checkbox: this only moves and
 * restyles them, so with the script off the page is Django's own.
 *
 * Several pages (enquiries, enrolments, workshops, catalog, places) already
 * turn the filter panel into a drawer on a phone; there the pop-over is used
 * only on wide screens, and their drawer is left alone.
 */
(function () {
  "use strict";

  var OWN_DRAWER = "[data-enquiry-filter-panel], [data-enrolment-filter-panel], " +
    "[data-provider-filter-panel], [data-catalog-filter-panel], [data-geography-filter-panel]";
  var OWN_TOGGLE = "[data-enquiry-filter-toggle], [data-enrolment-filter-toggle], " +
    "[data-provider-filter-toggle], [data-catalog-filter-toggle], [data-geography-filter-toggle]";
  var INLINE_TAGS = /^(A|SPAN|STRONG|B|EM|I|TIME|SMALL|CODE)$/;

  function ready(fn) {
    if (document.readyState !== "loading") fn();
    else document.addEventListener("DOMContentLoaded", fn);
  }

  function el(tag, attrs, html) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    if (html) node.innerHTML = html;
    return node;
  }

  function text(node) {
    return (node && node.textContent || "").replace(/\s+/g, " ").trim();
  }

  /* ------------------------------------------------------------ search */
  function search(list) {
    var input = list.querySelector("#searchbar");
    var help = list.querySelector("#searchbar_helptext");
    if (input && help && !input.placeholder) {
      input.placeholder = text(help).replace(/\.$/, "");
    } else if (input && !input.placeholder) {
      input.placeholder = "Search";
    }
  }

  /* ----------------------------------------------- filters and chips */
  function filters(list) {
    var panel = list.querySelector("#changelist-filter");
    if (!panel) return;
    var container = list.querySelector(".changelist-form-container");
    var bar = list.querySelector("#changelist-search > div");
    if (!bar) {
      bar = el("div", { "class": "bo-listbar" });
      container.insertBefore(bar, container.firstChild);
    }

    // What is in use: each group's ticked choice, unless it is the first ("All").
    var chips = [];
    panel.querySelectorAll("details, h3 + ul").forEach(function (group) {
      var items = group.querySelectorAll("li");
      var title = group.tagName === "DETAILS"
        ? text(group.querySelector("summary"))
        : text(group.previousElementSibling);
      items.forEach(function (item, index) {
        if (index === 0 || !item.classList.contains("selected")) return;
        var clear = items[0].querySelector("a");
        if (!clear) return;
        var name = title.replace(/^By\s+/i, "");
        chips.push({ label: name.charAt(0).toUpperCase() + name.slice(1), value: text(item), href: clear.getAttribute("href") });
      });
    });

    var button = el("button", {
      type: "button",
      "class": "bo-filter-button",
      "aria-expanded": "false",
      "aria-controls": "changelist-filter",
    }, '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"/></svg>Filters' +
      (chips.length ? " <b>" + chips.length + "</b>" : ""));
    bar.appendChild(button);

    if (chips.length) {
      var row = el("div", { "class": "bo-chips", "aria-label": "Filters in use" });
      chips.forEach(function (chip) {
        var span = el("span", { "class": "bo-chip" });
        span.appendChild(document.createTextNode(chip.label + ": " + chip.value));
        var x = el("a", { "class": "bo-chip-x", href: chip.href, "aria-label": "Remove filter " + chip.label + ": " + chip.value }, "×");
        span.appendChild(x);
        row.appendChild(span);
      });
      var toolbar = list.querySelector("#toolbar") || bar;
      toolbar.parentNode.insertBefore(row, toolbar.nextSibling);
    }

    var ownDrawer = panel.matches(OWN_DRAWER);
    var wide = window.matchMedia("(min-width: 901px)");
    var open = false;

    function setOpen(value) {
      open = value;
      list.classList.toggle("bo-filter-open", open);
      button.setAttribute("aria-expanded", String(open));
      if (open) {
        panel.hidden = false;
        var first = panel.querySelector("summary, a[href]");
        if (first) first.focus({ preventScroll: true });
      }
    }

    function layout() {
      var pop = !ownDrawer || wide.matches;
      list.classList.toggle("bo-filter-pop", pop);
      button.hidden = !pop;
      list.querySelectorAll(OWN_TOGGLE).forEach(function (toggle) {
        if (pop) toggle.hidden = true;
      });
      if (!pop) setOpen(false);
    }

    button.addEventListener("click", function (event) {
      event.stopPropagation();
      setOpen(!open);
    });
    panel.querySelectorAll("[class$='filter-close']").forEach(function (close) {
      close.addEventListener("click", function () { setOpen(false); button.focus(); });
    });
    document.addEventListener("click", function (event) {
      if (open && !panel.contains(event.target) && event.target !== button) setOpen(false);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && open) {
        setOpen(false);
        button.focus();
      }
    });
    if (wide.addEventListener) wide.addEventListener("change", layout);
    layout();
  }

  /* --------------------------------------- actions in a floating bar */
  function actions(list) {
    var bar = list.querySelector(".actions");
    var form = list.querySelector("#changelist-form");
    var select = bar && bar.querySelector("select[name='action']");
    var go = bar && bar.querySelector("button.button[name='index'], button.button");
    if (!bar || !form || !select || !go) return;

    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", "Actions for the ticked rows");

    // The actions as buttons: up to three, delete last; the rest stay in the menu.
    var options = Array.prototype.filter.call(select.options, function (o) { return o.value; });
    options.sort(function (a, b) {
      return (a.value === "delete_selected") - (b.value === "delete_selected");
    });
    var shown = options.length <= 4 ? options : options.slice(0, 3);
    var counter = bar.querySelector(".action-counter");
    var anchor = el("span", { "class": "bo-bar-sep", "aria-hidden": "true" });
    bar.insertBefore(anchor, bar.firstChild);
    if (counter) bar.insertBefore(counter, anchor);

    // Actions run as soon as they are sent (a refund goes to Paystack at
    // once), so every action but Delete, which has its own confirmation
    // page, asks for a second tap first.
    function actionButton(option) {
      var label = option.textContent.replace(/\bselected\s+/i, "").trim();
      label = label.charAt(0).toUpperCase() + label.slice(1);
      var b = el("button", { type: "button", "class": "bo-action" + (option.value === "delete_selected" ? " danger" : "") });
      b.textContent = label;
      var armed = null;
      b.addEventListener("click", function (event) {
        event.stopPropagation();
        if (option.value !== "delete_selected" && !armed) {
          b.textContent = "Tap again: " + label;
          b.classList.add("is-armed");
          armed = setTimeout(function () {
            armed = null;
            b.textContent = label;
            b.classList.remove("is-armed");
          }, 4000);
          return;
        }
        clearTimeout(armed);
        select.value = option.value;
        if (form.requestSubmit) form.requestSubmit(go);
        else go.click();
      });
      return b;
    }

    var place = select.closest("label") || select;
    shown.forEach(function (option) { bar.insertBefore(actionButton(option), place); });

    // The rest in a "More" menu of the same buttons, instead of the
    // system's drop-down (unreadable in dark mode on some computers).
    var rest = options.filter(function (option) { return shown.indexOf(option) === -1; });
    var label = select.closest("label");
    if (label) label.hidden = true;
    go.hidden = true;
    if (rest.length) {
      var more = el("span", { "class": "bo-more" });
      var toggle = el("button", { type: "button", "class": "bo-action", "aria-haspopup": "true", "aria-expanded": "false" }, "More ▴");
      var menu = el("div", { "class": "bo-more-menu", role: "menu", hidden: "" });
      rest.forEach(function (option) {
        var item = actionButton(option);
        item.setAttribute("role", "menuitem");
        menu.appendChild(item);
      });
      function setMenu(open) {
        menu.hidden = !open;
        toggle.setAttribute("aria-expanded", String(open));
        if (open) menu.querySelector("button").focus();
      }
      toggle.addEventListener("click", function (event) {
        event.stopPropagation();
        setMenu(menu.hidden);
      });
      document.addEventListener("click", function () { if (!menu.hidden) setMenu(false); });
      menu.addEventListener("keydown", function (event) {
        if (event.key === "Escape") {
          event.stopPropagation();
          setMenu(false);
          toggle.focus();
        }
      });
      more.appendChild(toggle);
      more.appendChild(menu);
      bar.insertBefore(more, place);
    }

    var clear = el("button", { type: "button", "class": "bo-clear", "aria-label": "Clear the ticks" }, "×");
    bar.appendChild(clear);
    clear.addEventListener("click", function () {
      var all = list.querySelector("#action-toggle");
      if (all && all.checked) all.click();
      list.querySelectorAll("#result_list input.action-select:checked").forEach(function (box) { box.click(); });
    });

    // Centred on the content, not the window, so the sidebar never covers it.
    function centre() {
      var content = document.getElementById("content") || list;
      var box = content.getBoundingClientRect();
      bar.style.setProperty("--bo-bar-centre", Math.round(box.left + box.width / 2) + "px");
    }

    function sync() {
      var ticked = list.querySelectorAll("#result_list input.action-select:checked").length;
      if (ticked) centre();
      list.classList.toggle("bo-has-selection", ticked > 0);
    }
    window.addEventListener("resize", centre);
    form.addEventListener("change", function () { setTimeout(sync, 0); });
    form.addEventListener("click", function (event) {
      if (event.target.matches("input[type='checkbox']")) setTimeout(sync, 0);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && list.classList.contains("bo-has-selection") &&
          !list.classList.contains("bo-filter-open")) {
        clear.click();
      }
    });
    sync();
  }

  /* ------------------------------------------- pages and long text */
  function pages(list) {
    var paginator = list.querySelector(".paginator");
    if (!paginator) return;
    var links = paginator.querySelectorAll(":scope > a:not(.showall), :scope > .this-page, :scope > span:not(.this-page)");
    var numbers = Array.prototype.filter.call(links, function (node) {
      return !node.matches("input, .showall");
    });
    if (numbers.length < 2) return;
    var group = el("span", { "class": "bo-pages", role: "group", "aria-label": "Pages" });
    paginator.insertBefore(group, numbers[0]);
    numbers.forEach(function (node) { group.appendChild(node); });
  }

  function longText(list) {
    list.querySelectorAll("#result_list tbody td, #result_list tbody th").forEach(function (cell) {
      var words = text(cell);
      if (words.length < 48) return;
      var plain = Array.prototype.every.call(cell.children, function (child) {
        return INLINE_TAGS.test(child.tagName) && !child.querySelector("br, div, p, ul, img, svg, input, select, button");
      });
      if (!plain) return;
      cell.classList.add("bo-trunc");
      if (!cell.title) cell.title = words;
    });
  }

  ready(function () {
    var list = document.querySelector("#changelist");
    if (!list) return;
    list.classList.add("bo-lists");
    search(list);
    filters(list);
    actions(list);
    pages(list);
    longText(list);
  });
})();
