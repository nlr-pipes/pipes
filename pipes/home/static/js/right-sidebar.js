document.addEventListener('DOMContentLoaded', function () {
  const rightSidebarToggle = document.getElementById('right-sidebar-toggle');
  const rightSidebar = document.getElementById('right-sidebar');
  const rightSidebarClose = document.getElementById('right-sidebar-close');
  const rightSidebarCloseIcon = document.getElementById('right-sidebar-close-icon');
  const rightSidebarCollapse = document.getElementById('right-sidebar-collapse');
  const rightSidebarResizeHandle = document.getElementById('resize-handle');
  const mainContent = document.getElementById('main-content');
  let rightSidebarSavedWidth = null;

  const NARROW_BREAKPOINT = 992;
  let wasNarrow = window.innerWidth < NARROW_BREAKPOINT;

  function rightSidebarUpdateCloseIcon(collapsed) {
    if (rightSidebarCollapse) rightSidebarCollapse.style.display = collapsed ? 'none' : 'flex';
  }

  function rightSidebarUpdateResizeHandleVisibility() {
    if (rightSidebarResizeHandle && rightSidebar) {
      rightSidebarResizeHandle.style.display = rightSidebar.classList.contains('collapsed') ? 'none' : 'flex';
    }
  }

  function setRightSidebarCollapsed(collapsed) {
    if (collapsed) {
      if (rightSidebar.style.flexBasis) rightSidebarSavedWidth = rightSidebar.style.flexBasis;
      rightSidebar.style.flexBasis = '';
      rightSidebar.style.maxWidth = '';
      rightSidebar.classList.add('collapsed');
      localStorage.setItem('rightSidebarCollapsed', '1');
    } else {
      if (rightSidebarSavedWidth) {
        rightSidebar.style.flexBasis = rightSidebarSavedWidth;
        rightSidebar.style.maxWidth = rightSidebarSavedWidth;
      }
      rightSidebar.classList.remove('collapsed');
      localStorage.setItem('rightSidebarCollapsed', '0');
    }
    rightSidebarUpdateCloseIcon(collapsed);
    rightSidebarUpdateResizeHandleVisibility();
  }

  function rightSidebarUpdateHeight() {
    if (rightSidebar && mainContent) {
      rightSidebar.style.maxHeight = mainContent.offsetHeight + 'px';
    }
  }

  document.documentElement.classList.remove('right-sidebar-pre-collapsed');

  if (rightSidebar) {
    if (localStorage.getItem('rightSidebarCollapsed') === '1') {
      rightSidebar.classList.add('collapsed');
    }
    rightSidebarUpdateCloseIcon(rightSidebar.classList.contains('collapsed'));
    rightSidebarUpdateResizeHandleVisibility();
  }

  if (rightSidebarToggle && rightSidebar) {
    rightSidebarToggle.addEventListener('click', function (e) {
      e.preventDefault();
      setRightSidebarCollapsed(!rightSidebar.classList.contains('collapsed'));
    });
  }

  if (rightSidebarClose && rightSidebar) {
    rightSidebarClose.addEventListener('click', function (e) {
      e.preventDefault();
      setRightSidebarCollapsed(!rightSidebar.classList.contains('collapsed'));
    });
  }

  if (rightSidebarCollapse && rightSidebar) {
    rightSidebarCollapse.addEventListener('click', function (e) {
      e.preventDefault();
      setRightSidebarCollapsed(true);
    });
  }

  rightSidebarUpdateHeight();

  if (mainContent) {
    const rightSidebarContentObserver = new MutationObserver(rightSidebarUpdateHeight);
    rightSidebarContentObserver.observe(mainContent, { childList: true, subtree: true, attributes: true });
  }

  const leftSidebar = document.getElementById('left-sidebar');

  function rightSidebarApplyResponsiveCollapse() {
    const narrow = window.innerWidth < NARROW_BREAKPOINT;
    if (narrow && !wasNarrow) {
      if (rightSidebar && !rightSidebar.classList.contains('collapsed')) {
        rightSidebar.dataset.autoCollapsed = '1';
        setRightSidebarCollapsed(true);
      }
      if (leftSidebar && !leftSidebar.classList.contains('collapsed')) {
        leftSidebar.dataset.autoCollapsed = '1';
        leftSidebar.classList.add('collapsed');
        localStorage.setItem('leftSidebarCollapsed', '1');
      }
    } else if (!narrow && wasNarrow) {
      if (rightSidebar && rightSidebar.dataset.autoCollapsed === '1') {
        delete rightSidebar.dataset.autoCollapsed;
        setRightSidebarCollapsed(false);
      }
      if (leftSidebar && leftSidebar.dataset.autoCollapsed === '1') {
        delete leftSidebar.dataset.autoCollapsed;
        leftSidebar.classList.remove('collapsed');
        localStorage.setItem('leftSidebarCollapsed', '0');
      }
    }
    wasNarrow = narrow;
  }

  if (window.innerWidth < NARROW_BREAKPOINT) {
    if (rightSidebar) setRightSidebarCollapsed(true);
    if (leftSidebar) leftSidebar.classList.add('collapsed');
    wasNarrow = true;
  }

  window.addEventListener('resize', rightSidebarUpdateHeight);
  window.addEventListener('resize', rightSidebarApplyResponsiveCollapse);

  if (rightSidebarResizeHandle && rightSidebar && mainContent) {
    let rightSidebarResizing = false;
    let rightSidebarResizeStartX = 0;
    let rightSidebarResizeStartWidth = 0;

    rightSidebarResizeHandle.addEventListener('mousedown', function (e) {
      rightSidebarResizing = true;
      rightSidebarResizeStartX = e.clientX;
      rightSidebarResizeStartWidth = rightSidebar.offsetWidth;
      rightSidebarResizeHandle.classList.add('resizing');
      rightSidebar.classList.add('resizing');
      document.body.style.cursor = 'col-resize';
      document.body.style.userSelect = 'none';
      e.preventDefault();
    });

    document.addEventListener('mousemove', function (e) {
      if (!rightSidebarResizing) return;
      const rightSidebarNewWidth = rightSidebarResizeStartWidth + (rightSidebarResizeStartX - e.clientX);
      if (rightSidebarNewWidth >= 300 && rightSidebarNewWidth <= 1096) {
        rightSidebar.style.flexBasis = rightSidebarNewWidth + 'px';
        rightSidebar.style.maxWidth = rightSidebarNewWidth + 'px';
      }
    });

    document.addEventListener('mouseup', function () {
      if (!rightSidebarResizing) return;
      rightSidebarResizing = false;
      rightSidebarResizeHandle.classList.remove('resizing');
      rightSidebar.classList.remove('resizing');
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    });
  }

  // Re-highlight code blocks in right sidebar after HTMX swaps
  document.body.addEventListener('htmx:afterSwap', function (evt) {
    if (evt.target && evt.target.id === 'right-sidebar-body') {
      evt.target.querySelectorAll('pre code').forEach(function (block) {
        hljs.highlightElement(block);
      });
    }
  });
});
