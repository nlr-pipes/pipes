document.body.addEventListener('htmx:configRequest', function (evt) {
  const token = document.cookie.match(/csrftoken=([^;]+)/);
  if (token) evt.detail.headers['X-CSRFToken'] = token[1];
});

marked.use({ breaks: true, gfm: true });

// Server renders every timestamp in UTC (TIME_ZONE="UTC", USE_TZ=True); <time
// data-localize="date|datetime" datetime="...ISO..."> elements are rewritten here to the
// viewer's own local time/locale. The UTC-rendered text stays as a no-JS fallback until this
// runs. Re-run on every HTMX swap so partial-loaded content (e.g. group membership panels)
// gets localized too.
(function () {
  var DATE_OPTS = { month: 'short', day: 'numeric', year: 'numeric' };
  var DATETIME_OPTS = { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' };

  function pipesLocalizeTimestamps(root) {
    (root || document).querySelectorAll('time[data-localize]').forEach(function (el) {
      var iso = el.getAttribute('datetime');
      if (!iso) return;
      var opts = el.dataset.localize === 'datetime' ? DATETIME_OPTS : DATE_OPTS;
      el.textContent = new Date(iso).toLocaleString(undefined, opts);
    });
  }

  document.addEventListener('DOMContentLoaded', function () { pipesLocalizeTimestamps(document); });
  document.body.addEventListener('htmx:load', function (evt) { pipesLocalizeTimestamps(evt.target); });
  window.pipesLocalizeTimestamps = pipesLocalizeTimestamps;
})();
