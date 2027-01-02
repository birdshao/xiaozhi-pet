// Confirmation prompts for destructive forms; the panel works without JavaScript.
document.addEventListener("submit", function (event) {
  var message = event.target.getAttribute("data-confirm");
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

// Gentle auto-refresh while background AI picture books are still generating.
(function () {
  var el = document.querySelector("[data-auto-refresh]");
  if (!el) return;
  var sec = parseInt(el.getAttribute("data-auto-refresh") || "6", 10);
  if (isNaN(sec) || sec < 4) sec = 4;
  if (sec > 30) sec = 30;
  window.setInterval(function () {
    if (document.visibilityState !== "visible") return;
    var active = document.activeElement;
    var tag = active && active.tagName ? active.tagName.toUpperCase() : "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    window.location.reload();
  }, sec * 1000);
})();

// Mobile-first 4-Tab console, NL preset chips & live SSE telemetry updates.
(function () {
  var root = document.querySelector("[data-hub-console]");
  if (!root) return;

  var tabs = Array.prototype.slice.call(root.querySelectorAll("[data-hub-tab]"));
  var panes = Array.prototype.slice.call(root.querySelectorAll("[data-hub-pane]"));
  var STORAGE_KEY = "tuantuan_hub_tab";

  function activateTab(name) {
    if (!name) name = "live";
    var matched = false;
    tabs.forEach(function (btn) {
      var on = btn.getAttribute("data-hub-tab") === name;
      if (on) matched = true;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    if (!matched && tabs.length) {
      name = tabs[0].getAttribute("data-hub-tab");
      tabs[0].classList.add("on");
      tabs[0].setAttribute("aria-selected", "true");
    }
    panes.forEach(function (pane) {
      pane.classList.toggle("on", pane.getAttribute("data-hub-pane") === name);
    });
    try {
      window.sessionStorage.setItem(STORAGE_KEY, name);
    } catch (_) {}
  }

  root.classList.add("js-tabs");
  var initial = "live";
  if (window.location.hash && window.location.hash.indexOf("#tab-") === 0) {
    initial = window.location.hash.slice(5);
  } else {
    try {
      initial = window.sessionStorage.getItem(STORAGE_KEY) || "live";
    } catch (_) {}
  }
  activateTab(initial);

  tabs.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var target = btn.getAttribute("data-hub-tab");
      activateTab(target);
      try {
        window.history.replaceState(null, "", "#tab-" + target);
      } catch (_) {}
    });
  });

  var nlInput = root.querySelector("[data-nl-input]");
  if (nlInput) {
    root.querySelectorAll("[data-nl-preset]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        nlInput.value = chip.getAttribute("data-nl-preset") || "";
        nlInput.focus();
      });
    });
  }

  var liveUrl = root.getAttribute("data-live-url");
  if (!liveUrl || typeof window.EventSource !== "function") return;
  var statusEl = root.querySelector("[data-live-status]");
  var wakeWrap = root.querySelector("[data-live-wake]");

  var es = new window.EventSource(liveUrl);
  es.addEventListener("open", function () {
    if (statusEl) {
      statusEl.textContent = "实时已连";
      statusEl.className = "badge ok";
    }
  });
  es.addEventListener("error", function () {
    if (statusEl) {
      statusEl.textContent = "自动重连中";
      statusEl.className = "badge warn";
    }
  });
  es.addEventListener("snapshot", function (evt) {
    try {
      var data = JSON.parse(evt.data || "{}");
      ["total_stars", "books_finished", "games_completed", "eye_care_stars", "revision"].forEach(function (k) {
        if (typeof data[k] === "undefined") return;
        root.querySelectorAll('[data-live-kpi="' + k + '"]').forEach(function (el) {
          el.textContent = String(data[k]);
        });
      });
      if (wakeWrap) {
        var span = wakeWrap.querySelector(".badge");
        if (span) {
          span.textContent = data.tv_foreground ? "电视优先" : "墨水屏优先";
          span.className = data.tv_foreground ? "badge wait" : "badge ok";
        }
      }
    } catch (_) {}
  });
})();
