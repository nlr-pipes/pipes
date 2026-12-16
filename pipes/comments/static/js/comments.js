(function() {
  'use strict';

  function escapeHtml(s) {
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  var OWN_AVATAR_COLOR = '#0079C2';
  var AVATAR_COLORS = ['#6c8ebf', '#7c5cbf', '#2a9470', '#b87333', '#b55a7a', '#5a8a5a'];

  function getInitials(name) {
    var parts = name.trim().split(/\s+/);
    if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
    return name.slice(0, 2).toUpperCase();
  }

  function formatLocalTime(iso) {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short', day: 'numeric', year: 'numeric',
      hour: 'numeric', minute: '2-digit'
    });
  }

  function initTimestamps(panel) {
    panel.querySelectorAll('time.comment-time[datetime]').forEach(function(el) {
      el.textContent = formatLocalTime(el.getAttribute('datetime'));
    });
    panel.querySelectorAll('.comment-edited[data-edited-at]').forEach(function(el) {
      el.title = 'Edited ' + formatLocalTime(el.dataset.editedAt);
    });
  }

  function initAvatars(panel) {
    panel.querySelectorAll('.comment-avatar').forEach(function(el) {
      var name = el.dataset.name || '?';
      var pk = parseInt(el.dataset.pk, 10) || 0;
      el.textContent = getInitials(name);
      el.style.background = el.classList.contains('comment-avatar--own')
        ? OWN_AVATAR_COLOR
        : AVATAR_COLORS[pk % AVATAR_COLORS.length];
    });
  }

  function renderCommentBodies(panel) {
    panel.querySelectorAll('.comment-body').forEach(function(el) {
      var raw = el.textContent;
      var lines = raw.split('\n');
      var html = '';
      var quoteLines = [];
      var authorLine = null;
      function flushQuote() {
        if (!authorLine && !quoteLines.length) return;
        if (authorLine && !quoteLines.length) {
          html += '<span class="comment-text-line">' + escapeHtml(authorLine) + '</span>';
          authorLine = null;
          return;
        }
        var authorHtml = '';
        if (authorLine) {
          var m = authorLine.match(/^\*\*(.+?)\*\* wrote:$/);
          var name = m ? m[1] : authorLine;
          authorHtml = '<div class="comment-quote-author">' + escapeHtml(name) + ' wrote:</div>';
        }
        html += '<div class="comment-quote-block">' + authorHtml + '<code>' +
          quoteLines.map(function(l) {
            return '<span>' + escapeHtml(l.replace(/^>\s?/, '')) + '</span>';
          }).join('') +
          '</code></div>';
        quoteLines = [];
        authorLine = null;
      }
      lines.forEach(function(line) {
        if (/^>\s?/.test(line)) {
          quoteLines.push(line);
        } else if (/^\*\*.+?\*\* wrote:$/.test(line)) {
          flushQuote();
          authorLine = line;
        } else {
          flushQuote();
          html += '<span class="comment-text-line">' + escapeHtml(line) + '</span>';
        }
      });
      flushQuote();
      el.innerHTML = html;
    });
  }

  function initComments(panel) {
    if (!panel || panel._commentsInitialized) return;
    panel._commentsInitialized = true;
    var panelId = panel.dataset.panelId;
    var deleteUrlPrefix = panel.dataset.deleteUrlPrefix;

    initTimestamps(panel);
    initAvatars(panel);
    renderCommentBodies(panel);

    // Open a long thread at the newest comment, unless one is being edited.
    var list = panel.querySelector('.comment-list');
    if (list && !panel.querySelector('.comment--editing')) list.scrollTop = list.scrollHeight;

    // Quote-reply: fill new-comment textarea from comment content
    panel.querySelectorAll('.comment-quote-btn').forEach(function(btn) {
      btn.addEventListener('click', function() {
        var author = this.dataset.author;
        var content = this.dataset.content;
        var lines = content.split('\n').map(function(l) { return '> ' + l; }).join('\n');
        var input = panel.querySelector('.comment-new-input');
        if (!input) return;
        input.value = '**' + author + '** wrote:\n' + lines + '\n\n';
        input.focus();
        input.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      });
    });

    // Delete modal: set hx-post on the delete form when modal opens
    var deleteModal = document.getElementById('deleteCommentModal-' + panelId);
    if (deleteModal) {
      deleteModal.addEventListener('show.bs.modal', function(event) {
        var pk = event.relatedTarget.dataset.commentPk;
        var form = deleteModal.querySelector('.comment-delete-form');
        form.setAttribute('hx-post', deleteUrlPrefix + pk + '/delete/');
        htmx.process(form);
      });
    }

    // Edit toggle: show/hide inline edit form
    panel.querySelectorAll('.comment-edit-trigger').forEach(function(btn) {
      btn.addEventListener('click', function() {
        var pk = this.dataset.commentPk;
        var commentEl = panel.querySelector('.comment[data-comment-pk="' + pk + '"]');
        if (!commentEl) return;
        commentEl.classList.add('comment--editing');
        var ta = commentEl.querySelector('.comment-edit textarea');
        if (ta) {
          ta.focus();
          ta.setSelectionRange(ta.value.length, ta.value.length);
        }
      });
    });

    // Cancel edit: restore view state, reset textarea to original server value
    panel.querySelectorAll('.comment-edit-cancel').forEach(function(btn) {
      btn.addEventListener('click', function() {
        var commentEl = this.closest('.comment');
        if (!commentEl) return;
        commentEl.classList.remove('comment--editing');
        var ta = commentEl.querySelector('.comment-edit textarea');
        if (ta) ta.value = ta.defaultValue;
      });
    });
  }

  // Expose for external call after HTMX swap
  window.initComments = initComments;

  // Auto-init on load for each panel on the page
  document.querySelectorAll('[data-panel-id]').forEach(function(panel) {
    initComments(panel);
  });

  // Re-init when HTMX inserts new content. htmx:load fires on the newly added
  // element itself, so it works correctly with hx-swap="outerHTML" where the
  // triggering element is detached before htmx:afterSettle reaches document.body.
  document.body.addEventListener('htmx:load', function(e) {
    var el = e.detail && e.detail.elt;
    if (!el) return;
    if (el.dataset && el.dataset.panelId) {
      initComments(el);
    } else {
      el.querySelectorAll('[data-panel-id]').forEach(initComments);
    }
  });
})();
