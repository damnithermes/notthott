/* chat.js — the conversation column. No framework, no bundler, no model.

   The server draws every turn: this script asks `/chat?...&fragment=1` for the
   newest one and appends the HTML it gets back. Nothing here copies a
   template, and nothing here reads a slot: the history it sends is the
   questions, so the server resolves each turn exactly as it would from a shared
   link. localStorage is where the column survives a refresh; the URL's `t` is
   how it survives being sent to somebody else.

   Without this script the composer is a plain GET to /chat, which answers one
   question with one document — the page's own behaviour, unchanged. */
(function () {
  "use strict";

  var KEY = "notthott.chat.turns";
  var root = document.querySelector("[data-chat]");
  if (!root) return;

  var list = root.querySelector("[data-chat-column]");
  var empty = root.querySelector("[data-chat-empty]");
  var clear = root.querySelector("[data-chat-clear]");
  var confirm_box = root.querySelector("[data-chat-confirm]");
  var form = document.querySelector('form.search[action="/chat"]');
  var box = form ? form.elements.q : null;
  var MAX = parseInt(root.getAttribute("data-cap"), 10) || 20;
  var hint = empty ? empty.textContent : "";
  var busy = false;

  function isTurn(value) {
    return value && typeof value.line === "string" && typeof value.html === "string";
  }

  function read() {
    try {
      var stored = JSON.parse(window.localStorage.getItem(KEY) || "[]");
      return Array.isArray(stored) ? stored.filter(isTurn) : [];
    } catch (error) {
      return [];
    }
  }

  function write(turns) {
    try {
      window.localStorage.setItem(KEY, JSON.stringify(turns.slice(-MAX)));
    } catch (error) {
      /* storage refused (private mode, quota): the column still works for this
         visit, it just will not survive the refresh. */
    }
  }

  function lines(turns) {
    return turns.map(function (turn) { return turn.line; });
  }

  function named() {
    var raw = new URLSearchParams(window.location.search).get("t") || "";
    return raw.split("\n").map(function (line) { return line.trim(); })
              .filter(function (line) { return line; });
  }

  function drawn() {
    return Array.prototype.map.call(list.querySelectorAll(".turn"), function (el) {
      return { line: el.getAttribute("data-line") || "", html: el.outerHTML };
    });
  }

  function paint(turns) {
    list.innerHTML = "";
    turns.forEach(function (turn) { list.insertAdjacentHTML("beforeend", turn.html); });
    empty.hidden = turns.length > 0;
  }

  function address(turns) {
    var history = lines(turns).join("\n");
    var url = "/chat" + (history ? "?t=" + encodeURIComponent(history) : "");
    window.history.replaceState(null, "", url);
  }

  function note(text) {
    empty.textContent = text;
    empty.hidden = false;
  }

  // The one destructive action on the page, in one place: the dialog only
  // decides *whether*, never *how*.
  function clearHistory() {
    try { window.localStorage.removeItem(KEY); } catch (error) { /* nothing kept */ }
    list.innerHTML = "";
    empty.textContent = hint;
    empty.hidden = false;
    address([]);
    box.value = "";
    box.focus();
  }

  // A link that names a conversation is that conversation: the server drew it,
  // so the drawing on the page is the history. Otherwise the history is what
  // this browser kept from last time, and it is put back as it was drawn then.
  var fromUrl = named();
  var turns = fromUrl.length ? drawn() : read();
  if (fromUrl.length || turns.length) write(turns);
  if (turns.length) paint(turns);

  if (clear) clear.hidden = false;
  if (!form || !box) return;

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var line = (box.value || "").trim();
    if (!line || busy) return;
    ask(line);
  });

  function ask(line) {
    var history = lines(read());
    var params = new URLSearchParams({ q: line, fragment: "1" });
    if (history.length) params.set("t", history.join("\n"));
    busy = true;
    var button = form.querySelector("button");
    if (button) button.disabled = true;
    window.fetch("/chat?" + params.toString(), {
      headers: { Accept: "text/html" },
      credentials: "same-origin"
    }).then(function (response) {
      if (!response.ok) throw new Error("chat answered " + response.status);
      return response.text();
    }).then(function (html) {
      var all = read().concat([{ line: line, html: html }]).slice(-MAX);
      write(all);
      paint(all);
      address(all);
      box.value = "";
      var last = list.lastElementChild;
      if (last && last.scrollIntoView) last.scrollIntoView({ block: "start" });
    }).catch(function (error) {
      note("The column could not reach the server (" + error.message +
           "). Nothing was added; the question is still in the box.");
    }).then(function () {
      busy = false;
      if (button) button.disabled = false;
      box.focus();
    });
  }

  if (clear) {
    clear.addEventListener("click", function () {
      // Clearing cannot be undone, so it asks first. The dialog is the
      // platform's: showModal() inerts the page and traps focus, Escape and the
      // buttons close it through `method="dialog"`, and the browser returns
      // focus to this button. Nothing here draws or positions a modal.
      if (confirm_box && typeof confirm_box.showModal === "function") {
        confirm_box.returnValue = "keep";
        confirm_box.showModal();
        return;
      }
      // No native dialog to ask with: the old behaviour, which asks nothing.
      clearHistory();
    });
  }

  if (confirm_box) {
    confirm_box.addEventListener("close", function () {
      if (confirm_box.returnValue === "clear") clearHistory();
    });
  }
})();
