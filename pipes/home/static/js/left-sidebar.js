document.addEventListener('DOMContentLoaded', function () {
  const leftSidebarItemsList = document.getElementById('left-sidebar-items');
  if (leftSidebarItemsList && document.body.dataset.superuser === '1') {
    Sortable.create(leftSidebarItemsList, {
      handle: '.drag-handle',
      animation: 150,
      onEnd: function () {
        const items = [...leftSidebarItemsList.querySelectorAll('[data-item-id]')];
        const order = items.map(el => el.dataset.itemId);
        fetch(leftSidebarItemsList.dataset.reorderUrl, {
          method: 'PATCH',
          headers: {
            'Content-Type': 'application/json',
            // Not read from document.cookie: production sets CSRF_COOKIE_HTTPONLY.
            'X-CSRFToken': leftSidebarItemsList.dataset.csrfToken,
          },
          body: JSON.stringify({ order }),
        }).then(r => r.text()).then(html => {
          leftSidebarItemsList.innerHTML = html;
        });
      },
    });
  }

  const leftSidebarToggle = document.getElementById('left-sidebar-toggle');
  const leftSidebar = document.getElementById('left-sidebar');
  const leftSidebarClose = document.getElementById('left-sidebar-close');
  const leftSidebarCloseIcon = document.getElementById('left-sidebar-close-icon');
  const leftSidebarMenu = document.getElementById('left-sidebar-menu');

  let leftSidebarTooltips = [];

  function leftSidebarUpdateTooltips() {
    leftSidebarTooltips.forEach(t => t.dispose());
    leftSidebarTooltips = [];
    if (leftSidebar && leftSidebar.classList.contains('collapsed')) {
      leftSidebar.querySelectorAll('a[data-bs-toggle="tooltip"]').forEach(el => {
        leftSidebarTooltips.push(new bootstrap.Tooltip(el, { trigger: 'hover' }));
      });
    }
  }

  function leftSidebarUpdateCloseIcon(collapsed) {
    if (leftSidebarClose) leftSidebarClose.style.display = collapsed ? 'none' : 'flex';
  }

  function setLeftSidebarCollapsed(collapsed) {
    if (collapsed) {
      leftSidebar.classList.add('collapsed');
      localStorage.setItem('leftSidebarCollapsed', '1');
    } else {
      leftSidebar.classList.remove('collapsed');
      localStorage.setItem('leftSidebarCollapsed', '0');
    }
    leftSidebarUpdateCloseIcon(collapsed);
    leftSidebarUpdateTooltips();
  }

  document.documentElement.classList.remove('sidebar-pre-collapsed');

  if (leftSidebar && localStorage.getItem('leftSidebarCollapsed') === '1') {
    leftSidebar.classList.add('collapsed');
    leftSidebarUpdateCloseIcon(true);
  }

  if (leftSidebarToggle && leftSidebar) {
    leftSidebarToggle.addEventListener('click', function (e) {
      e.preventDefault();
      setLeftSidebarCollapsed(!leftSidebar.classList.contains('collapsed'));
    });
  }

  if (leftSidebarMenu && leftSidebar) {
    leftSidebarMenu.addEventListener('click', function (e) {
      e.preventDefault();
      setLeftSidebarCollapsed(!leftSidebar.classList.contains('collapsed'));
    });
  }

  if (leftSidebarClose && leftSidebar) {
    leftSidebarClose.addEventListener('click', function (e) {
      e.preventDefault();
      setLeftSidebarCollapsed(true);
    });
  }

  leftSidebarUpdateTooltips();

  // Highlight active nav link
  const currentPath = window.location.pathname;
  const topNavLinks = document.querySelectorAll('#top-navbar .nav-link, .navbar-light.bg-light .nav-link');
  topNavLinks.forEach(link => link.classList.remove('active'));
  let bestMatch = null;
  let bestMatchLength = 0;
  topNavLinks.forEach(link => {
    const href = link.getAttribute('href');
    if (href && href !== '#') {
      if (currentPath === href) {
        if (href.length > bestMatchLength) { bestMatch = link; bestMatchLength = href.length; }
      } else if (href !== '/' && currentPath.startsWith(href)) {
        if (href.length > bestMatchLength) { bestMatch = link; bestMatchLength = href.length; }
      }
    }
  });
  if (bestMatch) bestMatch.classList.add('active');
});
