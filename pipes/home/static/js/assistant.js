(function () {
  var assistantFab = document.getElementById('assistant-fab');
  var assistantFooterTop = document.querySelector('footer .footer-top');

  function assistantUpdateFabPosition() {
    if (!assistantFab || !assistantFooterTop) return;
    var rect = assistantFooterTop.getBoundingClientRect();
    var viewportHeight = window.innerHeight;
    if (rect.top < viewportHeight) {
      // footer-top is visible — vertically centre the FAB within it
      var fabHeight = assistantFab.offsetHeight;
      var visibleTop = Math.max(rect.top, 0);
      var visibleBottom = Math.min(rect.bottom, viewportHeight);
      var centre = (visibleTop + visibleBottom) / 2;
      assistantFab.style.bottom = (viewportHeight - centre - fabHeight / 2) + 'px';
    } else {
      assistantFab.style.bottom = '16px';
    }
  }

  if (assistantFab && assistantFooterTop) {
    assistantUpdateFabPosition();
    window.addEventListener('scroll', assistantUpdateFabPosition, { passive: true });
    window.addEventListener('resize', assistantUpdateFabPosition, { passive: true });
  }

  var assistantResizeHandle = document.getElementById('assistant-resize-handle');
  var assistantPanel = document.getElementById('assistant-panel');
  if (!assistantResizeHandle || !assistantPanel) return;

  function assistantSavePanelGeometry() {
    try {
      sessionStorage.setItem('assistant_geometry', JSON.stringify({
        width: assistantPanel.style.width,
        top: assistantPanel.style.top,
      }));
    } catch (e) {}
  }

  function assistantClampPanelToViewport() {
    var top = parseInt(assistantPanel.style.top || getComputedStyle(assistantPanel).top, 10);
    var minTop = 85;
    var maxTop = window.innerHeight - 200;
    top = Math.min(Math.max(top, minTop), maxTop);
    assistantPanel.style.top = top + 'px';
    assistantPanel.style.height = (window.innerHeight - top) + 'px';
  }

  // Expose so Alpine toggle handler can re-clamp every time the panel opens.
  window.assistantClampPanelToViewport = assistantClampPanelToViewport;

  try {
    var assistantSavedGeometry = sessionStorage.getItem('assistant_geometry');
    if (assistantSavedGeometry) {
      var assistantGeometry = JSON.parse(assistantSavedGeometry);
      if (assistantGeometry.width) assistantPanel.style.width = assistantGeometry.width;
      // Restore top position only — do NOT set height here.
      // Height will be computed correctly when the panel opens via assistantClampPanelToViewport().
      if (assistantGeometry.top)   assistantPanel.style.top   = assistantGeometry.top;
    }
  } catch (e) {}

  window.addEventListener('resize', function () {
    if (assistantPanel.classList.contains('assistant-panel-open')) {
      assistantClampPanelToViewport();
    }
  }, { passive: true });

  var assistantResizeDragging = false;
  var assistantResizeStartX, assistantResizeStartY, assistantResizeStartW, assistantResizeStartH, assistantResizeStartTop;

  assistantResizeHandle.addEventListener('mousedown', function (e) {
    assistantResizeDragging = true;
    assistantResizeStartX   = e.clientX;
    assistantResizeStartY   = e.clientY;
    assistantResizeStartW   = assistantPanel.offsetWidth;
    assistantResizeStartH   = assistantPanel.offsetHeight;
    assistantResizeStartTop = parseInt(assistantPanel.style.top || getComputedStyle(assistantPanel).top, 10);
    assistantResizeHandle.classList.add('resizing');
    document.body.style.cursor = 'nwse-resize';
    document.body.style.userSelect = 'none';
    e.preventDefault();
    e.stopPropagation();
  });

  document.addEventListener('mousemove', function (e) {
    if (!assistantResizeDragging) return;
    var assistantResizeDx = assistantResizeStartX - e.clientX;
    var assistantResizeDy = assistantResizeStartY - e.clientY;
    var assistantNewWidth = assistantResizeStartW + assistantResizeDx;
    var assistantNewTop   = assistantResizeStartTop - assistantResizeDy;
    if (assistantNewWidth >= 300 && assistantNewWidth <= 1096) {
      assistantPanel.style.width = assistantNewWidth + 'px';
    }
    if (assistantNewTop >= 85 && assistantNewTop <= window.innerHeight - 200) {
      assistantPanel.style.top    = assistantNewTop + 'px';
      assistantPanel.style.height = (window.innerHeight - assistantNewTop) + 'px';
    }
  });

  document.addEventListener('mouseup', function () {
    if (!assistantResizeDragging) return;
    assistantResizeDragging = false;
    assistantResizeHandle.classList.remove('resizing');
    document.body.style.cursor = '';
    document.body.style.userSelect = '';
    assistantSavePanelGeometry();
  });
})();
