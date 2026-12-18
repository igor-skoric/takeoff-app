(function () {
  var stamp = document.body.getAttribute("data-sync-stamp") || "";
  var script = document.currentScript;
  var pollMs = parseInt((script && script.getAttribute("data-poll-ms")) || "15000", 10);
  var fallbackSec = parseInt((script && script.getAttribute("data-fallback-sec")) || "300", 10);
  if (!(pollMs > 0)) pollMs = 15000;
  if (!(fallbackSec > 0)) fallbackSec = 300;

  function reloadPage() {
    window.location.reload();
  }

  function checkStamp() {
    fetch("/quickmanage/last-sync/", {
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" },
    })
      .then(function (response) {
        if (response.redirected || response.status === 401 || response.status === 403) {
          reloadPage();
          return null;
        }
        if (!response.ok) return null;
        return response.json();
      })
      .then(function (data) {
        if (!data) return;
        var next = data.last_sync_at || "";
        if (next !== stamp) reloadPage();
      })
      .catch(function () {});
  }

  setInterval(checkStamp, pollMs);
  setTimeout(reloadPage, fallbackSec * 1000);
})();
