/* suggest.js — the search box's ranked suggestions.

   The server ranks (`/suggest` is `view.suggestions` over the same read-model
   document `/search` renders) and this script only draws what it is told. No
   index ships to the browser, no template is copied from the server, and the
   list holds only rows the server would also draw on the results page.

   Without this script the form is the plain GET it has always been: typing and
   pressing Enter searches exactly as before, because Enter is only intercepted
   while a suggestion is highlighted. `prefers-reduced-motion` has nothing to
   turn off — the list moves nothing.

   120 ms of debounce is the whole timing: every keystroke restarts it, a stale
   response is dropped by ticket number, and an in-flight request is aborted. */
(function () {
  "use strict";

  var DEBOUNCE = 120;
  var MIN = 3;
  var form = document.querySelector('form.search[action="/go"]');
  if (!form) return;
  var box = form.elements.q;
  if (!box) return;

  // A guess, never a submitted value. Restore the native hint on leaving an
  // empty field; the permanent label still names it while the hint is quiet.
  var hint = box.getAttribute("placeholder");
  box.addEventListener("focus", function () { box.placeholder = ""; });
  box.addEventListener("blur", function () { box.placeholder = hint; });
  if (typeof window.fetch !== "function") return;

  var list = document.createElement("div");
  list.className = "suggest";
  list.id = "suggest-list";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "Suggestions");
  list.hidden = true;
  form.appendChild(list);

  box.setAttribute("aria-autocomplete", "list");
  box.setAttribute("aria-controls", list.id);
  box.setAttribute("aria-expanded", "false");

  var rows = [];
  var active = -1;
  var timer = null;
  var controller = null;
  var asked = 0;

  function close() {
    rows = [];
    active = -1;
    list.innerHTML = "";
    list.hidden = true;
    box.setAttribute("aria-expanded", "false");
    box.removeAttribute("aria-activedescendant");
  }

  function highlight(index) {
    if (!rows.length) return;
    if (active >= 0 && rows[active]) {
      rows[active].setAttribute("aria-selected", "false");
    }
    active = Math.max(-1, Math.min(index, rows.length - 1));
    if (active < 0) {
      box.removeAttribute("aria-activedescendant");
      return;
    }
    rows[active].setAttribute("aria-selected", "true");
    box.setAttribute("aria-activedescendant", rows[active].id);
  }

  function paint(payload) {
    var found = payload && Array.isArray(payload.rows) ? payload.rows : [];
    close();
    for (var i = 0; i < found.length; i += 1) {
      var row = found[i];
      if (!row || typeof row.href !== "string" || typeof row.name !== "string") {
        continue;
      }
      var link = document.createElement("a");
      link.className = "suggest__row";
      link.id = list.id + "-" + rows.length;
      link.href = row.href;
      link.setAttribute("role", "option");
      link.setAttribute("aria-selected", "false");
      var kind = document.createElement("span");
      kind.className = "suggest__kind";
      kind.textContent = row.label || "";
      var name = document.createElement("span");
      name.className = "suggest__name";
      // The server computed this row's tier class name (view.quality_class);
      // the box wears it under the site's `q-` convention and invents no tier
      // of its own. An empty value is the honest absence of a tier, so the
      // name is left unpainted rather than borrowed as a neighbour's.
      if (typeof row.class === "string" && row.class !== "") {
        name.classList.add("q-" + row.class);
      }
      name.textContent = row.name;
      link.appendChild(kind);
      link.appendChild(name);
      // Keep the box focused so the click lands on the link, not on a blur.
      link.addEventListener("pointerdown", function (event) {
        event.preventDefault();
      });
      (function (slot) {
        link.addEventListener("pointerenter", function () { highlight(slot); });
      })(rows.length);
      list.appendChild(link);
      rows.push(link);
    }
    list.hidden = rows.length === 0;
    box.setAttribute("aria-expanded", rows.length ? "true" : "false");
  }

  function ask(term) {
    var ticket = ++asked;
    if (controller) controller.abort();
    controller = typeof window.AbortController === "function"
      ? new window.AbortController() : null;
    var options = { headers: { Accept: "application/json" } };
    if (controller) options.signal = controller.signal;
    window.fetch("/suggest?q=" + encodeURIComponent(term), options)
      .then(function (response) {
        if (!response.ok) throw new Error("suggest " + response.status);
        return response.json();
      })
      .then(function (payload) {
        if (ticket === asked) paint(payload);
      })
      .catch(function () {
        if (ticket === asked) close();
      });
  }

  box.addEventListener("input", function () {
    var term = box.value.trim();
    if (timer) {
      window.clearTimeout(timer);
      timer = null;
    }
    if (term.length < MIN) {
      asked += 1;
      if (controller) controller.abort();
      close();
      return;
    }
    timer = window.setTimeout(function () {
      timer = null;
      ask(term);
    }, DEBOUNCE);
  });

  box.addEventListener("keydown", function (event) {
    if (event.key === "ArrowDown") {
      if (!rows.length) return;
      event.preventDefault();
      highlight(active < 0 ? 0 : active + 1);
      return;
    }
    if (event.key === "ArrowUp") {
      if (!rows.length) return;
      event.preventDefault();
      highlight(active <= 0 ? -1 : active - 1);
      return;
    }
    if (event.key === "Escape") {
      if (list.hidden) return;
      event.preventDefault();
      close();
      return;
    }
    if (event.key === "Enter") {
      if (active < 0 || !rows[active]) return;
      event.preventDefault();
      window.location.assign(rows[active].href);
      return;
    }
    if (event.key === "Tab") close();
  });

  box.addEventListener("blur", function () {
    window.setTimeout(close, 150);
  });

  form.addEventListener("submit", close);
})();
