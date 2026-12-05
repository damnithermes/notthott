/* Item tooltips: fetch the item-page fragment on hover or focus. */
(function () {
  "use strict";

  var tip = null;
  var hideTimer = null;
  var controller = null;
  var current = null;

  function layer() {
    if (tip) return tip;
    tip = document.createElement("div");
    tip.className = "tooltip-layer";
    tip.hidden = true;
    document.body.appendChild(tip);
    tip.addEventListener("mouseenter", cancelHide);
    tip.addEventListener("mouseleave", scheduleHide);
    return tip;
  }

  function cancelHide() {
    if (hideTimer) {
      clearTimeout(hideTimer);
      hideTimer = null;
    }
  }

  function scheduleHide() {
    cancelHide();
    hideTimer = setTimeout(function () {
      layer().hidden = true;
      current = null;
    }, 120);
  }

  function position(anchor) {
    var box = anchor.getBoundingClientRect();
    var element = layer();
    element.style.visibility = "hidden";
    element.hidden = false;
    var width = element.offsetWidth;
    var height = element.offsetHeight;
    var viewport = document.documentElement.clientWidth;
    var left = box.left + window.scrollX;
    if (left + width > viewport - 8) {
      left = Math.max(8, viewport - width - 8);
    }
    var top = box.bottom + window.scrollY + 8;
    if (window.innerHeight - box.bottom < height + 16 && box.top > height + 16) {
      top = box.top + window.scrollY - height - 8;
    }
    element.style.left = left + "px";
    element.style.top = top + "px";
    element.style.visibility = "";
  }

  function show(anchor) {
    var id = anchor.getAttribute("data-item-id");
    if (!id || current === id) return;
    cancelHide();
    current = id;
    if (controller) controller.abort();
    controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    var options = { headers: { "Accept": "text/html" } };
    if (controller) options.signal = controller.signal;
    fetch("/item/" + encodeURIComponent(id) + "/tooltip", options)
      .then(function (response) {
        if (!response.ok) throw new Error("tooltip " + response.status);
        return response.text();
      })
      .then(function (markup) {
        if (current !== id) return;
        layer().innerHTML = markup;
        position(anchor);
      })
      .catch(function () {
        if (current === id) {
          layer().hidden = true;
          current = null;
        }
      });
  }

  function itemLink(node) {
    return node && node.closest ? node.closest("[data-item-id]") : null;
  }

  document.addEventListener("mouseover", function (event) {
    var anchor = itemLink(event.target);
    if (anchor) show(anchor);
  });

  document.addEventListener("mouseout", function (event) {
    if (itemLink(event.target)) scheduleHide();
  });

  document.addEventListener("focusin", function (event) {
    var anchor = itemLink(event.target);
    if (anchor) show(anchor);
  });

  document.addEventListener("focusout", function () { scheduleHide(); });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      current = null;
      scheduleHide();
    }
  });
})();
