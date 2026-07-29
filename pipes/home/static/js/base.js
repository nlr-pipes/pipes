document.body.addEventListener('htmx:configRequest', function (evt) {
  const token = document.cookie.match(/csrftoken=([^;]+)/);
  if (token) evt.detail.headers['X-CSRFToken'] = token[1];
});

marked.use({ breaks: true, gfm: true });
