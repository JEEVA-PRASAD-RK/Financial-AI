/**
 * ai-chat.js — Finace AI Advisor
 *
 * - Streams replies from POST /chat/stream (server-sent events) and falls
 *   back to POST /chat on older backends.
 * - Renders Markdown safely: everything is HTML-escaped first, then a small,
 *   fixed set of formatting is applied (headings, lists, tables, code, links).
 * - Conversation history: signed-in users' chats are saved on the account
 *   (/chat/conversations) and listed under "Past chats"; guests keep one
 *   chat in sessionStorage (cleared on sign-out). Chats saved in the browser
 *   by older versions are uploaded to the account once.
 */
(function () {
  'use strict';

  var API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
  var MAX_FILE_BYTES = 5 * 1024 * 1024;
  var MAX_IMAGE_BYTES = 10 * 1024 * 1024;
  var IMAGE_TYPES = ['.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif'];
  var FILE_TYPES = ['.pdf', '.txt', '.csv', '.md', '.docx'].concat(IMAGE_TYPES);
  function extOf(name) { var i = String(name || '').lastIndexOf('.'); return i === -1 ? '' : String(name).slice(i).toLowerCase(); }
  function isImageName(name) { return IMAGE_TYPES.indexOf(extOf(name)) !== -1; }
  // Browsers other than Safari can't draw HEIC, so no thumbnail for those.
  function canPreview(name) { var e = extOf(name); return isImageName(name) && e !== '.heic' && e !== '.heif'; }
  var MAX_STORED_MESSAGES = 60;
  var MAX_CHARS = 4000;
  var SUGGESTIONS_PAGE = 'suggestions.html';

  var $ = function (id) { return document.getElementById(id); };
  var els = {
    scroll: $('chat-scroll'), thread: $('chat-thread'), empty: $('chat-empty'), hello: $('chat-hello'),
    emptySub: $('chat-empty-sub'), prompts: $('chat-prompts'), insight: $('chat-insight'),
    insightBtn: $('insight-btn'), insightBody: $('insight-body'), insightActions: $('insight-actions'),
    insightSave: $('insight-save'), insightAsk: $('insight-ask'), nudge: $('profile-nudge'),
    composer: $('composer'), input: $('chat-input'), send: $('send-btn'), attach: $('attach-btn'),
    file: $('file-input'), attachment: $('attachment'), attachmentName: $('attachment-name'),
    attachmentSize: $('attachment-size'), attachmentRemove: $('attachment-remove'), count: $('chat-count'),
    jump: $('chat-jump'), newChat: $('new-chat-btn'), mode: $('chat-mode'), toast: $('toast'),
    historyBtn: $('history-btn'), historyPanel: $('chat-history'), historyList: $('history-list'), historyClose: $('history-close'),
    toastIcon: $('toast-icon'), toastText: $('toast-text'), toastAction: $('toast-action')
  };

  var auth = window.finaceAuth || { getUser: function () { return null; } };
  var state = {
    user: auth.getUser(),
    messages: [],
    file: null,
    streaming: false,
    controller: null,
    stickToBottom: true,
    insightText: '',
    conversationId: null,
    conversations: []
  };

  /* ══════════════════════════ Markdown ══════════════════════════ */
  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  function inline(text) {
    var codes = [];
    var out = String(text).replace(/`([^`\n]+)`/g, function (_, code) {
      codes.push(code);
      return '\u0000' + (codes.length - 1) + '\u0000';
    });
    out = esc(out);
    out = out.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, function (_, label, url) {
      return '<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + label + '</a>';
    });
    out = out.replace(/(^|[\s(])(https?:\/\/[^\s<]+[^\s<.,;:!?)])/g, function (_, lead, url) {
      return lead + '<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + url + '</a>';
    });
    out = out.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>').replace(/__([^_\n]+)__/g, '<strong>$1</strong>');
    out = out.replace(/(^|[^*\w])\*([^*\n]+)\*(?!\*)/g, '$1<em>$2</em>');
    out = out.replace(/(^|[^_\w])_([^_\n]+)_(?!\w)/g, '$1<em>$2</em>');
    out = out.replace(/~~([^~\n]+)~~/g, '<del>$1</del>');
    return out.replace(/\u0000(\d+)\u0000/g, function (_, n) { return '<code>' + esc(codes[Number(n)]) + '</code>'; });
  }

  var LIST_RE = /^(\s*)([-*+•]|\d{1,3}[.)])\s+(.*)$/;
  var TABLE_SEP_RE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

  function indentOf(line) {
    var match = /^[ \t]*/.exec(line)[0];
    return match.replace(/\t/g, '    ').length;
  }

  function isBlockStart(line, next) {
    return /^\s*```/.test(line) || /^#{1,6}\s/.test(line) || /^\s*>/.test(line) || LIST_RE.test(line) ||
      /^\s*([-*_])(\s*\1){2,}\s*$/.test(line) || (line.indexOf('|') !== -1 && next !== undefined && TABLE_SEP_RE.test(next));
  }

  function splitRow(line) {
    var cells = line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|');
    return cells.map(function (cell) { return cell.trim(); });
  }

  function parseList(lines, start, baseIndent) {
    var first = LIST_RE.exec(lines[start]);
    var ordered = /\d/.test(first[2]);
    var startNumber = ordered ? parseInt(first[2], 10) : 1;
    var html = ordered ? '<ol' + (startNumber !== 1 ? ' start="' + startNumber + '"' : '') + '>' : '<ul>';
    var i = start;
    var hasItem = false;
    while (i < lines.length) {
      var line = lines[i];
      var match = LIST_RE.exec(line);
      if (!match) {
        if (!line.trim()) {
          var j = i + 1;
          while (j < lines.length && !lines[j].trim()) j++;
          if (j < lines.length && LIST_RE.test(lines[j]) && indentOf(lines[j]) >= baseIndent) { i = j; continue; }
          break;
        }
        if (hasItem && indentOf(line) > baseIndent) {
          html = html.replace(/<\/li>$/, '') + '<br>' + inline(line.trim()) + '</li>';
          i++;
          continue;
        }
        break;
      }
      var indent = indentOf(line);
      if (indent < baseIndent) break;
      if (indent > baseIndent && hasItem) {
        var nested = parseList(lines, i, indent);
        html = html.replace(/<\/li>$/, '') + nested.html + '</li>';
        i = nested.next;
        continue;
      }
      if (/\d/.test(match[2]) !== ordered) break;
      html += '<li>' + inline(match[3]) + '</li>';
      hasItem = true;
      i++;
    }
    return { html: html + (ordered ? '</ol>' : '</ul>'), next: i };
  }

  function renderMarkdown(source) {
    var lines = String(source || '').replace(/\r\n?/g, '\n').split('\n');
    var out = [];
    var i = 0;
    while (i < lines.length) {
      var line = lines[i];
      if (!line.trim()) { i++; continue; }

      var fence = /^\s*```\s*([\w+-]*)\s*$/.exec(line);
      if (fence) {
        var code = [];
        i++;
        while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) { code.push(lines[i]); i++; }
        i++;
        out.push('<pre><code' + (fence[1] ? ' data-lang="' + esc(fence[1]) + '"' : '') + '>' + esc(code.join('\n')) + '</code></pre>');
        continue;
      }

      var heading = /^(#{1,6})\s+(.*)$/.exec(line);
      if (heading) {
        var level = heading[1].length <= 2 ? 3 : heading[1].length === 3 ? 4 : 5;
        out.push('<h' + level + '>' + inline(heading[2].replace(/\s+#+\s*$/, '')) + '</h' + level + '>');
        i++;
        continue;
      }

      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { out.push('<hr>'); i++; continue; }

      if (line.indexOf('|') !== -1 && i + 1 < lines.length && TABLE_SEP_RE.test(lines[i + 1])) {
        var header = splitRow(line);
        var aligns = splitRow(lines[i + 1]).map(function (cell) {
          return /^:-+:$/.test(cell) ? 'center' : /-:$/.test(cell) ? 'right' : '';
        });
        var alignAttr = function (k) { return aligns[k] ? ' style="text-align:' + aligns[k] + '"' : ''; };
        i += 2;
        var rows = [];
        while (i < lines.length && lines[i].indexOf('|') !== -1 && lines[i].trim()) { rows.push(splitRow(lines[i])); i++; }
        out.push('<div class="md-table"><table><thead><tr>' +
          header.map(function (cell, k) { return '<th' + alignAttr(k) + '>' + inline(cell) + '</th>'; }).join('') +
          '</tr></thead><tbody>' +
          rows.map(function (row) {
            return '<tr>' + header.map(function (_, k) { return '<td' + alignAttr(k) + '>' + inline(row[k] || '') + '</td>'; }).join('') + '</tr>';
          }).join('') + '</tbody></table></div>');
        continue;
      }

      if (/^\s*>/.test(line)) {
        var quote = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) { quote.push(lines[i].replace(/^\s*>\s?/, '')); i++; }
        out.push('<blockquote>' + renderMarkdown(quote.join('\n')) + '</blockquote>');
        continue;
      }

      if (LIST_RE.test(line)) {
        var list = parseList(lines, i, indentOf(line));
        out.push(list.html);
        i = list.next;
        continue;
      }

      var paragraph = [line.trim()];
      i++;
      while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i], lines[i + 1])) { paragraph.push(lines[i].trim()); i++; }
      out.push('<p>' + paragraph.map(inline).join('<br>') + '</p>');
    }
    return out.join('');
  }

  window.finaceMarkdown = { render: renderMarkdown, escape: esc };

  /* ══════════════════════════ Helpers ══════════════════════════ */
  function uid() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

  function formatBytes(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  }

  function firstName(user) {
    var name = (user && (user.fullName || user.name)) || '';
    return String(name).trim().split(/\s+/)[0] || '';
  }

  function greeting() {
    var hour = new Date().getHours();
    return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  }

  function icon(id) { return '<svg aria-hidden="true"><use href="#' + id + '"/></svg>'; }

  var toastTimer = null;
  function showToast(message, options) {
    var opts = options || {};
    els.toastIcon.textContent = opts.icon || '';
    els.toastText.textContent = message;
    els.toastAction.hidden = !opts.actionLabel;
    els.toastAction.textContent = opts.actionLabel || '';
    els.toastAction.onclick = opts.onAction ? function () { hideToast(); opts.onAction(); } : null;
    els.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(hideToast, opts.duration || 3600);
  }
  function hideToast() { els.toast.classList.remove('show'); }

  function profileIncome() {
    var profile = (state.user && state.user.profile) || {};
    var income = Number(profile.monthly_income);
    return Number.isFinite(income) && income > 0 ? income : null;
  }

  function inr(value) { return '₹' + Math.round(value).toLocaleString('en-IN'); }

  /* ══════════════════════════ Storage ══════════════════════════ */
  function historyStore() { return state.user ? localStorage : sessionStorage; }
  function historyKey() { return state.user && state.user.id != null ? 'chat_history_' + state.user.id : 'chat_history_guest'; }

  function loadHistory() {
    try {
      var parsed = JSON.parse(historyStore().getItem(historyKey()) || '[]');
      if (!Array.isArray(parsed)) return [];
      return parsed.filter(function (m) {
        return m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string' && (m.content.trim() || m.file);
      }).slice(-MAX_STORED_MESSAGES).map(function (m) {
        return { id: uid(), role: m.role, content: m.content, ts: m.ts || null, file: m.file || null, saved: !!m.saved };
      });
    } catch (_) {
      return [];
    }
  }

  function activeKey() { return 'chat_active_' + state.user.id; }
  function rememberConversation() {
    try {
      if (state.conversationId) localStorage.setItem(activeKey(), String(state.conversationId));
      else localStorage.removeItem(activeKey());
    } catch (_) {}
  }

  function saveHistory() {
    // Signed in: the server saves every turn; only remember which chat is open.
    if (state.user && state.user.id != null) { rememberConversation(); return; }
    try {
      var keep = state.messages.filter(function (m) { return !m.pending && !m.error && (m.content.trim() || m.file); })
        .slice(-MAX_STORED_MESSAGES)
        .map(function (m) { return { role: m.role, content: m.content, ts: m.ts, file: m.file ? { name: m.file.name, size: m.file.size } : undefined, saved: m.saved || undefined }; });
      historyStore().setItem(historyKey(), JSON.stringify(keep));
    } catch (_) { /* storage full or blocked: keep chatting without persistence */ }
  }

  /* ══════════════════════════ Rendering ══════════════════════════ */
  function nearBottom() {
    var el = els.scroll;
    return el.scrollHeight - el.scrollTop - el.clientHeight < 90;
  }

  function scrollToBottom(smooth) {
    var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (smooth && !reduce) els.scroll.scrollTo({ top: els.scroll.scrollHeight, behavior: 'smooth' });
    else els.scroll.scrollTop = els.scroll.scrollHeight;
  }

  function updateJumpButton() {
    els.jump.hidden = state.messages.length === 0 || nearBottom();
  }

  function setEmptyState() {
    var empty = state.messages.length === 0;
    els.empty.hidden = !empty;
    els.newChat.hidden = empty && !state.streaming;
  }

  function userNode(msg) {
    var row = document.createElement('div');
    row.className = 'msg msg--user';
    row.dataset.id = msg.id;
    var stack = document.createElement('div');
    stack.className = 'msg-user-stack';
    if (msg.file && msg.file.preview) {
      var pic = document.createElement('img');
      pic.className = 'msg-image';
      pic.alt = 'Attached picture: ' + msg.file.name;
      pic.src = msg.file.preview;
      pic.onerror = function () { pic.remove(); };
      stack.appendChild(pic);
    } else if (msg.file) {
      var file = document.createElement('div');
      file.className = 'msg-file';
      file.innerHTML = icon(isImageName(msg.file.name) ? 'i-image' : 'i-file') + '<span></span>';
      file.querySelector('span').textContent = msg.file.name + (msg.file.size ? ' · ' + formatBytes(msg.file.size) : '');
      stack.appendChild(file);
    }
    if (msg.content.trim()) {
      var bubble = document.createElement('div');
      bubble.className = 'msg-bubble';
      bubble.textContent = msg.content;
      stack.appendChild(bubble);
    }
    row.appendChild(stack);
    return row;
  }

  function assistantNode(msg) {
    var row = document.createElement('div');
    row.className = 'msg msg--assistant';
    row.dataset.id = msg.id;
    row.innerHTML =
      '<div class="msg-avatar">' + icon('i-spark') + '</div>' +
      '<div class="msg-body">' +
        '<div class="msg-name">Finace AI</div>' +
        '<div class="md"></div>' +
        '<div class="msg-extra"></div>' +
      '</div>';
    paintAssistant(msg, row);
    return row;
  }

  function paintAssistant(msg, row) {
    var md = row.querySelector('.md');
    var extra = row.querySelector('.msg-extra');
    if (msg.pending && !msg.content) {
      md.innerHTML = '<span class="typing" role="status" aria-label="Finace AI is thinking"><i></i><i></i><i></i></span>';
      md.classList.remove('is-streaming');
    } else {
      md.innerHTML = renderMarkdown(msg.content);
      md.classList.toggle('is-streaming', !!msg.pending);
    }
    extra.innerHTML = '';
    if (msg.pending) return;

    if (msg.error) {
      var error = document.createElement('div');
      error.className = 'msg-error';
      error.setAttribute('role', 'alert');
      var text = document.createElement('span');
      text.textContent = msg.error;
      var retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'msg-action';
      retry.innerHTML = icon('i-retry') + '<span>Try again</span>';
      retry.addEventListener('click', function () { regenerate(msg.id); });
      error.append(text, retry);
      extra.appendChild(error);
      return;
    }
    if (msg.stopped) {
      var note = document.createElement('div');
      note.className = 'msg-note';
      note.textContent = msg.content ? 'Response stopped.' : 'Stopped before Finace AI replied.';
      extra.appendChild(note);
    }
    if (!msg.content.trim()) return;

    var actions = document.createElement('div');
    actions.className = 'msg-actions';
    actions.setAttribute('aria-label', 'Message actions');

    var copy = document.createElement('button');
    copy.type = 'button';
    copy.className = 'msg-action';
    copy.innerHTML = icon('i-copy') + '<span>Copy</span>';
    copy.addEventListener('click', function () { copyText(msg.content, copy); });

    var save = document.createElement('button');
    save.type = 'button';
    save.className = 'msg-action' + (msg.saved ? ' is-saved' : '');
    save.innerHTML = icon('i-star') + '<span>' + (msg.saved ? 'Saved' : 'Save') + '</span>';
    save.title = state.user ? 'Save to Suggestions' : 'Sign in to save answers';
    save.disabled = !!msg.saved;
    save.addEventListener('click', function () { saveToSuggestions(msg, save); });

    actions.append(copy, save);

    if (isLastAssistant(msg) && previousUserMessage(msg)) {
      var again = document.createElement('button');
      again.type = 'button';
      again.className = 'msg-action';
      again.innerHTML = icon('i-retry') + '<span>Regenerate</span>';
      again.addEventListener('click', function () { regenerate(msg.id); });
      actions.appendChild(again);
    }
    extra.appendChild(actions);
  }

  function renderThread() {
    els.thread.textContent = '';
    state.messages.forEach(function (msg) {
      els.thread.appendChild(msg.role === 'user' ? userNode(msg) : assistantNode(msg));
    });
    markLast();
    setEmptyState();
  }

  function markLast() {
    var rows = els.thread.querySelectorAll('.msg--assistant');
    rows.forEach(function (row, index) { row.classList.toggle('is-last', index === rows.length - 1); });
  }

  function rowFor(msg) { return els.thread.querySelector('.msg[data-id="' + msg.id + '"]'); }

  var paintQueued = false;
  function queuePaint(msg) {
    if (paintQueued) return;
    paintQueued = true;
    requestAnimationFrame(function () {
      paintQueued = false;
      var stick = state.stickToBottom;
      var row = rowFor(msg);
      if (row) paintAssistant(msg, row);
      if (stick) scrollToBottom(false);
    });
  }

  function isLastAssistant(msg) {
    for (var i = state.messages.length - 1; i >= 0; i--) {
      if (state.messages[i].role === 'assistant') return state.messages[i] === msg;
    }
    return false;
  }

  function previousUserMessage(msg) {
    var index = state.messages.indexOf(msg);
    for (var i = index - 1; i >= 0; i--) {
      if (state.messages[i].role === 'user') return state.messages[i];
    }
    return null;
  }

  /* ══════════════════════════ Composer ══════════════════════════ */
  function autosize() {
    els.input.style.height = 'auto';
    els.input.style.height = Math.min(els.input.scrollHeight, 220) + 'px';
  }

  function updateComposer() {
    var length = els.input.value.length;
    els.count.hidden = length < MAX_CHARS * 0.8;
    els.count.textContent = length + ' / ' + MAX_CHARS;
    els.count.classList.toggle('is-near', length > MAX_CHARS * 0.95);
    if (state.streaming) {
      els.send.disabled = false;
      els.send.classList.add('is-stop');
      els.send.setAttribute('aria-label', 'Stop generating');
      els.send.type = 'button';
    } else {
      els.send.classList.remove('is-stop');
      els.send.setAttribute('aria-label', 'Send message');
      els.send.type = 'submit';
      els.send.disabled = !els.input.value.trim() && !state.file;
    }
    els.attach.disabled = state.streaming;
  }

  function setFile(file) {
    if (!file) {
      state.file = null;
      if (state.previewUrl) { URL.revokeObjectURL(state.previewUrl); state.previewUrl = null; }
      els.attachment.hidden = true;
      els.file.value = '';
      updateComposer();
      return;
    }
    var name = file.name || 'file';
    var ext = extOf(name);
    if (FILE_TYPES.indexOf(ext) === -1) {
      showToast('Attach a picture (JPG, PNG, HEIC) or a PDF, DOCX, CSV or TXT file.', { icon: '!' });
      els.file.value = '';
      return;
    }
    var image = isImageName(name);
    if (file.size > (image ? MAX_IMAGE_BYTES : MAX_FILE_BYTES)) {
      showToast(image ? 'That picture is larger than 10 MB.' : 'That file is larger than 5 MB.', { icon: '!' });
      els.file.value = '';
      return;
    }
    state.file = file;
    if (state.previewUrl) { URL.revokeObjectURL(state.previewUrl); state.previewUrl = null; }
    if (canPreview(name)) state.previewUrl = URL.createObjectURL(file);
    var iconBox = els.attachment.querySelector('.chat-attachment-icon');
    iconBox.classList.toggle('is-thumb', !!state.previewUrl);
    iconBox.innerHTML = state.previewUrl ? '<img alt="" src="' + state.previewUrl + '">' : '<svg><use href="#' + (image ? 'i-image' : 'i-file') + '"/></svg>';
    els.attachmentName.textContent = name;
    els.attachmentSize.textContent = formatBytes(file.size) + (image ? ' · picture' : '');
    els.attachment.hidden = false;
    updateComposer();
    els.input.focus();
  }

  /* ══════════════════════════ Network ══════════════════════════ */
  function apiError(status, detail) {
    var error = new Error(typeof detail === 'string' && detail ? detail : messageForStatus(status));
    error.status = status;
    return error;
  }

  function messageForStatus(status) {
    if (status === 429) return 'You are sending messages quickly. Please wait a moment and try again.';
    if (status === 413) return 'That attachment is too large.';
    if (status >= 500) return 'Finace AI is unavailable right now. Please try again shortly.';
    return 'Something went wrong. Please try again.';
  }

  function historyForApi(beforeMsg) {
    var cut = state.messages.indexOf(beforeMsg);
    return state.messages.slice(0, cut === -1 ? state.messages.length : cut)
      .filter(function (m) { return !m.pending && !m.error; })
      .map(function (m) {
        var content = m.content.trim() || (m.file ? '[Attached file: ' + m.file.name + ']' : '');
        return { role: m.role, content: content };
      })
      .filter(function (m) { return m.content; })
      .slice(-20);
  }

  function readEvents(response, onEvent) {
    var reader = response.body.getReader();
    var decoder = new TextDecoder();
    var buffer = '';
    function pump() {
      return reader.read().then(function (chunk) {
        if (chunk.done) return;
        buffer += decoder.decode(chunk.value, { stream: true }).replace(/\r\n/g, '\n');
        var boundary;
        while ((boundary = buffer.indexOf('\n\n')) !== -1) {
          var raw = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          var data = raw.split('\n').filter(function (l) { return l.indexOf('data:') === 0; })
            .map(function (l) { return l.slice(5).trim(); }).join('\n');
          if (!data) continue;
          var event;
          try { event = JSON.parse(data); } catch (_) { continue; }
          if (onEvent(event) === false) { reader.cancel().catch(function () {}); return; }
        }
        return pump();
      });
    }
    return pump();
  }

  function requestReply(form, msg, signal) {
    return fetch(API + '/chat/stream', { method: 'POST', body: form, signal: signal }).then(function (response) {
      if (response.status === 404 || response.status === 405) {
        // Older backend without streaming: ask for the full reply instead.
        return fetch(API + '/chat', { method: 'POST', body: form, signal: signal }).then(function (res) {
          return res.json().catch(function () { return {}; }).then(function (data) {
            if (!res.ok) throw apiError(res.status, data.detail);
            msg.content = String(data.reply || '');
          });
        });
      }
      if (!response.ok) {
        return response.json().catch(function () { return {}; }).then(function (data) { throw apiError(response.status, data.detail); });
      }
      var failure = null;
      return readEvents(response, function (event) {
        if (typeof event.delta === 'string') { msg.content += event.delta; queuePaint(msg); }
        else if (event.conversation_id) { state.conversationId = event.conversation_id; rememberConversation(); }
        else if (event.error) { failure = apiError(event.status || 502, event.error); return false; }
        else if (event.done) { return false; }
      }).then(function () {
        if (failure) throw failure;
        if (!msg.content.trim()) throw apiError(502, 'Finace AI returned an empty reply. Please try again.');
      });
    });
  }

  function ask(text, options) {
    var opts = options || {};
    if (state.streaming) return;
    var file = opts.reuseFile === undefined ? state.file : null;
    var content = String(text || '').trim().slice(0, MAX_CHARS);
    if (!content && !file) return;

    var userMsg = opts.userMsg;
    if (!userMsg) {
      userMsg = { id: uid(), role: 'user', content: content, ts: Date.now(), file: file ? { name: file.name, size: file.size, preview: state.previewUrl || null } : null };
      state.previewUrl = null;  // now owned by the message
      state.messages.push(userMsg);
      els.thread.appendChild(userNode(userMsg));
    }
    var assistant = { id: uid(), role: 'assistant', content: '', ts: Date.now(), pending: true };
    state.messages.push(assistant);
    els.thread.appendChild(assistantNode(assistant));
    markLast();

    els.input.value = '';
    autosize();
    setFile(null);
    state.streaming = true;
    state.stickToBottom = true;
    setEmptyState();
    updateComposer();
    scrollToBottom(false);

    var form = new FormData();
    form.append('message', content);
    var history = historyForApi(userMsg);
    if (history.length) form.append('chat_history', JSON.stringify(history));
    if (file) form.append('file', file);
    if (state.user && state.user.id != null) form.append('user_id', state.user.id);
    if (state.conversationId) form.append('conversation_id', state.conversationId);
    if (opts.regenerate && state.conversationId) form.append('regenerate', 'true');

    var controller = new AbortController();
    state.controller = controller;

    requestReply(form, assistant, controller.signal).catch(function (error) {
      if (error && error.name === 'AbortError') {
        assistant.stopped = true;
        return;
      }
      if (error && error.status === 401) return; // auth-session.js redirects to sign in
      assistant.error = error && error.status ? error.message
        : "Can't reach Finace AI right now. Check your connection and try again.";
    }).then(function () {
      assistant.pending = false;
      state.streaming = false;
      state.controller = null;
      var row = rowFor(assistant);
      if (row) paintAssistant(assistant, row);
      // Earlier answers lose their "Regenerate" button.
      state.messages.forEach(function (m) {
        if (m.role === 'assistant' && m !== assistant && !m.pending) {
          var r = rowFor(m);
          if (r) paintAssistant(m, r);
        }
      });
      markLast();
      updateComposer();
      setEmptyState();
      saveHistory();
      if (state.user) loadConversations();
      if (state.stickToBottom) scrollToBottom(false);
      if (!matchMedia('(hover: none)').matches) els.input.focus();
    });
  }

  function stopStreaming() {
    if (state.controller) state.controller.abort();
  }

  function regenerate(assistantId) {
    if (state.streaming) return;
    var index = state.messages.findIndex(function (m) { return m.id === assistantId; });
    if (index === -1) return;
    var userMsg = previousUserMessage(state.messages[index]);
    if (!userMsg) return;
    state.messages.splice(index, 1);
    var row = els.thread.querySelector('.msg[data-id="' + assistantId + '"]');
    if (row) row.remove();
    var content = userMsg.content.trim() ||
      (userMsg.file ? 'I attached ' + userMsg.file.name + ' earlier. Summarise what you can from our conversation so far.' : '');
    ask(content, { userMsg: userMsg, reuseFile: false, regenerate: true });
  }

  /* ══════════════════════════ Actions ══════════════════════════ */
  function copyText(text, button) {
    var done = function () {
      var label = button.querySelector('span');
      button.querySelector('use').setAttribute('href', '#i-check');
      label.textContent = 'Copied';
      setTimeout(function () { button.querySelector('use').setAttribute('href', '#i-copy'); label.textContent = 'Copy'; }, 1600);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text) && done(); });
    } else if (fallbackCopy(text)) {
      done();
    }
  }

  function fallbackCopy(text) {
    var area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (_) {}
    area.remove();
    if (!ok) showToast('Copy failed. Select the text and copy it manually.', { icon: '!' });
    return ok;
  }

  function postSuggestion(text, type) {
    var form = new FormData();
    form.append('user_id', state.user.id);
    form.append('suggestion_text', text);
    form.append('suggestion_type', type);
    form.append('source', 'ai_chat');
    return fetch(API + '/save-suggestion', { method: 'POST', body: form }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) throw apiError(res.status, data.detail);
        return data;
      });
    });
  }

  function saveToSuggestions(msg, button) {
    if (!state.user) {
      showToast('Sign in to save answers to your Suggestions.', {
        icon: '!', actionLabel: 'Sign in', onAction: function () { location.href = 'auth.html'; }
      });
      return;
    }
    button.disabled = true;
    postSuggestion(msg.content, 'starred_chat').then(function () {
      msg.saved = true;
      saveHistory();
      var row = rowFor(msg);
      if (row) paintAssistant(msg, row);
      showToast('Saved to Suggestions.', { icon: '★', actionLabel: 'View', onAction: function () { location.href = SUGGESTIONS_PAGE; } });
    }).catch(function (error) {
      button.disabled = false;
      if (error.status === 401) return;
      showToast(error.message, error.status === 409
        ? { icon: '!', actionLabel: 'Manage', onAction: function () { location.href = SUGGESTIONS_PAGE; }, duration: 5200 }
        : { icon: '!' });
    });
  }

  function newChat() {
    if (state.streaming) stopStreaming();
    if (!state.messages.length) return;
    var previous = state.messages.slice();
    var previousId = state.conversationId;
    state.messages = [];
    state.conversationId = null;
    saveHistory();
    paintHistory();
    renderThread();
    updateJumpButton();
    els.input.focus();
    showToast('Started a new chat.', {
      actionLabel: 'Undo',
      duration: 6000,
      onAction: function () {
        if (state.messages.length) return;
        state.messages = previous;
        state.conversationId = previousId;
        saveHistory();
        paintHistory();
        renderThread();
        scrollToBottom(false);
      }
    });
  }

  /* ══════════════════════════ Past chats ══════════════════════════ */
  function getJSON(url, init) {
    return fetch(url, init).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) throw apiError(res.status, data.detail);
        return data;
      });
    });
  }

  function relativeTime(iso) {
    var t = Date.parse(iso || '');
    if (!isFinite(t)) return '';
    var mins = Math.max(0, Math.round((Date.now() - t) / 60000));
    if (mins < 1) return 'Just now';
    if (mins < 60) return mins + ' min ago';
    var hours = Math.round(mins / 60);
    if (hours < 24) return hours + ' hr' + (hours === 1 ? '' : 's') + ' ago';
    var days = Math.round(hours / 24);
    if (days < 7) return days + ' day' + (days === 1 ? '' : 's') + ' ago';
    return new Date(t).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  function paintHistory() {
    if (!state.user) return;
    els.historyBtn.hidden = false;
    var list = els.historyList;
    list.textContent = '';
    if (!state.conversations.length) {
      list.innerHTML = '<div class="chat-history-empty">Your saved chats show up here.</div>';
      return;
    }
    state.conversations.forEach(function (c) {
      var item = document.createElement('div');
      item.className = 'chat-history-item' + (c.id === state.conversationId ? ' is-active' : '');
      item.setAttribute('role', 'listitem');
      var open = document.createElement('button');
      open.type = 'button';
      open.className = 'chat-history-open';
      if (c.id === state.conversationId) open.setAttribute('aria-current', 'true');
      open.innerHTML = '<span class="chat-history-name"></span><span class="chat-history-time"></span>';
      open.querySelector('.chat-history-name').textContent = c.title || 'New chat';
      open.querySelector('.chat-history-time').textContent = relativeTime(c.updated_at);
      open.addEventListener('click', function () { openConversation(c.id); });
      var del = document.createElement('button');
      del.type = 'button';
      del.className = 'chat-history-del';
      del.setAttribute('aria-label', 'Delete chat: ' + (c.title || 'New chat'));
      del.innerHTML = icon('i-trash');
      del.addEventListener('click', function () { deleteConversation(c); });
      item.append(open, del);
      list.appendChild(item);
    });
  }

  function loadConversations() {
    return getJSON(API + '/chat/conversations').then(function (data) {
      state.conversations = data.conversations || [];
      paintHistory();
    }).catch(function () { paintHistory(); });
  }

  function openConversation(id) {
    if (state.streaming) return Promise.resolve();
    return getJSON(API + '/chat/conversations/' + encodeURIComponent(id)).then(function (data) {
      state.conversationId = data.id;
      state.messages = (data.messages || []).map(function (m) {
        return { id: uid(), role: m.role, content: m.content || '', ts: Date.parse(m.ts) || null, file: m.file || null };
      });
      rememberConversation();
      renderThread();
      setEmptyState();
      paintHistory();
      toggleHistory(false);
      requestAnimationFrame(function () { scrollToBottom(false); updateJumpButton(); });
    }).catch(function (error) {
      if (error.status === 404) {
        state.conversationId = null;
        rememberConversation();
        loadConversations();
        return;
      }
      if (error.status !== 401) showToast(error.message || 'Could not open that chat.', { icon: '!' });
    });
  }

  function deleteConversation(c) {
    if (!window.confirm('Delete "' + (c.title || 'this chat') + '"? This cannot be undone.')) return;
    getJSON(API + '/chat/conversations/' + encodeURIComponent(c.id), { method: 'DELETE' }).then(function () {
      state.conversations = state.conversations.filter(function (x) { return x.id !== c.id; });
      if (state.conversationId === c.id) {
        state.conversationId = null;
        state.messages = [];
        rememberConversation();
        renderThread();
        setEmptyState();
      }
      paintHistory();
      showToast('Chat deleted.');
    }).catch(function (error) {
      if (error.status !== 401) showToast(error.message || 'Could not delete that chat.', { icon: '!' });
    });
  }

  function toggleHistory(open) {
    var show = open === undefined ? els.historyPanel.hidden : open;
    els.historyPanel.hidden = !show;
    els.historyBtn.setAttribute('aria-expanded', show ? 'true' : 'false');
    if (show) {
      loadConversations().then(function () {
        var first = els.historyList.querySelector('.chat-history-open');
        (first || els.historyClose).focus();
      });
    }
  }

  // Chats saved in this browser by older versions become one conversation on the account.
  function importBrowserHistory() {
    var key = 'chat_history_' + state.user.id;
    var legacy = [];
    try { legacy = JSON.parse(localStorage.getItem(key) || '[]'); } catch (_) {}
    if (!Array.isArray(legacy) || !legacy.length) return Promise.resolve(null);
    var messages = legacy.filter(function (m) {
      return m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string' && (m.content.trim() || m.file);
    }).slice(-MAX_STORED_MESSAGES).map(function (m) {
      return { role: m.role, content: m.content.slice(0, 20000), file_name: m.file && m.file.name ? String(m.file.name).slice(0, 120) : null };
    });
    if (!messages.length) { try { localStorage.removeItem(key); } catch (_) {} return Promise.resolve(null); }
    return getJSON(API + '/chat/conversations', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: 'New chat', messages: messages })
    }).then(function (conv) {
      try { localStorage.removeItem(key); } catch (_) {}
      return conv.id;
    }).catch(function () { return null; });
  }

  function restoreSignedInChat() {
    els.historyBtn.hidden = false;
    importBrowserHistory().then(function (importedId) {
      var active = importedId;
      if (!active) { try { active = Number(localStorage.getItem(activeKey())) || null; } catch (_) {} }
      loadConversations();
      if (active && !state.messages.length) openConversation(active);
    });
  }

  /* ══════════════════════════ Empty state ══════════════════════════ */
  function buildPrompts() {
    var income = profileIncome();
    var prompts = [
      {
        icon: 'i-budget', title: 'Plan my monthly budget', sub: 'Split income with the 50/30/20 rule',
        text: income
          ? 'My monthly take-home income is ' + inr(income) + '. Build me a monthly budget using the 50/30/20 rule and show it as a table.'
          : 'Help me build a monthly budget with the 50/30/20 rule for a ₹60,000 take-home salary. Show it as a table.'
      },
      {
        icon: 'i-score', title: 'Raise my CIBIL score', sub: 'What moves the score fastest',
        text: 'What are the fastest practical ways to improve my CIBIL score, and roughly how long does each take to show results?'
      },
      {
        icon: 'i-sip', title: 'Start investing with SIPs', sub: 'Fund types and a monthly amount',
        text: income
          ? 'I earn ' + inr(income) + ' a month and want to start a SIP. Which fund categories suit a beginner, and how much should I invest each month?'
          : 'I want to start a SIP as a beginner. Which mutual fund categories should I consider, and how do I choose a monthly amount?'
      },
      {
        icon: 'i-tax', title: 'Old vs new tax regime', sub: 'Which one saves me more this year',
        text: 'Compare the old and new income tax regimes for this financial year. What should I check to decide which one saves me more tax?'
      }
    ];
    els.prompts.textContent = '';
    prompts.forEach(function (prompt) {
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'chat-prompt';
      button.innerHTML =
        '<span class="chat-prompt-icon">' + icon(prompt.icon) + '</span>' +
        '<span><span class="chat-prompt-title"></span><span class="chat-prompt-sub"></span></span>';
      button.querySelector('.chat-prompt-title').textContent = prompt.title;
      button.querySelector('.chat-prompt-sub').textContent = prompt.sub;
      button.addEventListener('click', function () { ask(prompt.text); });
      els.prompts.appendChild(button);
    });
  }

  function hasProfile() {
    var p = (state.user && state.user.profile) || {};
    return Number(p.monthly_income) > 0 || Number(p.monthly_expense) > 0;
  }

  function loadInsight() {
    if (!state.user) return;
    els.insightBtn.disabled = true;
    els.insightBtn.textContent = 'Thinking…';
    els.insightBody.hidden = false;
    els.insightBody.innerHTML = '<span class="typing" role="status" aria-label="Loading recommendation"><i></i><i></i><i></i></span>';
    var form = new FormData();
    form.append('user_id', state.user.id);
    fetch(API + '/generate-suggestion', { method: 'POST', body: form }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) throw apiError(res.status, data.detail);
        return data;
      });
    }).then(function (data) {
      state.insightText = String(data.suggestion || '');
      els.insightBody.innerHTML = renderMarkdown(state.insightText);
      els.insightActions.hidden = false;
      els.insightBtn.textContent = 'Refresh';
      try { sessionStorage.setItem('ai_suggestion_shown', 'true'); } catch (_) {}
    }).catch(function (error) {
      if (error.status === 401) return;
      els.insightBody.innerHTML = '';
      els.insightBody.hidden = true;
      els.insightBtn.textContent = 'Get recommendation';
      showToast(error.message || 'Could not load a recommendation.', { icon: '!' });
    }).then(function () {
      els.insightBtn.disabled = false;
    });
  }

  function setupEmptyState() {
    var name = firstName(state.user);
    els.hello.textContent = name ? greeting() + ', ' + name : 'How can I help with your money today?';
    els.emptySub.textContent = state.user
      ? 'Ask about budgeting, saving, loans, tax or investing. Answers use Indian rules, ₹ figures and your saved profile.'
      : 'Ask about budgeting, saving, loans, tax or investing. Answers use Indian rules and ₹ figures.';
    buildPrompts();
    if (state.user) {
      els.insight.hidden = false;
      els.nudge.hidden = hasProfile();
      var autoPopup = true;
      try { autoPopup = localStorage.getItem('finace_popup_enabled') !== 'false'; } catch (_) {}
      var shown = false;
      try { shown = sessionStorage.getItem('ai_suggestion_shown') === 'true'; } catch (_) {}
      // Honour the "Auto Popup" switch on the Suggestions page.
      if (autoPopup && !shown && !state.messages.length) loadInsight();
    }
  }

  /* ══════════════════════════ Session UI ══════════════════════════ */
  function renderSidebarUser() {
    var user = state.user;
    var name = user ? (user.fullName || user.name || (user.email || '').split('@')[0] || 'You') : 'Guest';
    $('sb-uname').textContent = name;
    $('sb-uemail').textContent = user ? (user.email || '') : 'Not logged in';
    $('sb-av').textContent = (user ? (user.initials || name) : 'G').trim().charAt(0).toUpperCase() || 'G';
    var logout = $('sb-logout-btn');
    logout.hidden = !user;
    logout.addEventListener('click', function () { auth.logout(); });
    els.mode.textContent = user ? 'Personalised to your profile' : 'Guest mode';
    if (!user && window.finaceUI) {
      window.finaceUI.showGuestBanner("You're chatting as a guest. Sign in to keep your conversations and get advice tailored to your profile.");
    }
  }

  /* ══════════════════════════ Wire up ══════════════════════════ */
  els.composer.addEventListener('submit', function (event) {
    event.preventDefault();
    if (state.streaming) { stopStreaming(); return; }
    ask(els.input.value);
  });
  els.send.addEventListener('click', function (event) {
    if (state.streaming) { event.preventDefault(); stopStreaming(); }
  });
  els.input.addEventListener('keydown', function (event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!state.streaming) ask(els.input.value);
    } else if (event.key === 'Escape' && state.streaming) {
      stopStreaming();
    }
  });
  els.input.addEventListener('input', function () { autosize(); updateComposer(); });
  // Paste a screenshot straight into the message box (Ctrl+V / long-press Paste).
  els.input.addEventListener('paste', function (event) {
    var items = (event.clipboardData && event.clipboardData.files) || [];
    var picture = Array.prototype.find.call(items, function (f) { return /^image\//.test(f.type); });
    if (!picture || state.streaming) return;
    event.preventDefault();
    var ext = (picture.type.split('/')[1] || 'png').replace('jpeg', 'jpg');
    setFile(picture.name && picture.name !== 'image.png' ? picture : new File([picture], 'screenshot-' + new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-') + '.' + ext, { type: picture.type }));
    showToast('Screenshot attached. Add a question, or just press Enter.', { icon: '📎' });
  });
  els.attach.addEventListener('click', function () { els.file.click(); });
  els.file.addEventListener('change', function () { setFile(els.file.files[0] || null); });
  els.attachmentRemove.addEventListener('click', function () { setFile(null); els.input.focus(); });
  els.newChat.addEventListener('click', newChat);
  els.historyBtn.addEventListener('click', function () { toggleHistory(); });
  els.historyClose.addEventListener('click', function () { toggleHistory(false); els.historyBtn.focus(); });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && !els.historyPanel.hidden) { toggleHistory(false); els.historyBtn.focus(); }
  });
  document.addEventListener('click', function (event) {
    if (els.historyPanel.hidden) return;
    if (els.historyPanel.contains(event.target) || els.historyBtn.contains(event.target)) return;
    toggleHistory(false);
  });
  els.jump.addEventListener('click', function () { state.stickToBottom = true; scrollToBottom(true); });
  els.scroll.addEventListener('scroll', function () {
    state.stickToBottom = nearBottom();
    updateJumpButton();
  }, { passive: true });
  els.insightBtn.addEventListener('click', loadInsight);
  els.insightAsk.addEventListener('click', function () {
    els.input.value = 'About your recommendation: ';
    autosize();
    updateComposer();
    els.input.focus();
  });
  els.insightSave.addEventListener('click', function () {
    if (!state.insightText) return;
    els.insightSave.disabled = true;
    postSuggestion(state.insightText, 'ai_recommendation').then(function () {
      els.insightSave.querySelector('span').textContent = 'Saved';
      showToast('Saved to Suggestions.', { icon: '★', actionLabel: 'View', onAction: function () { location.href = SUGGESTIONS_PAGE; } });
    }).catch(function (error) {
      els.insightSave.disabled = false;
      if (error.status !== 401) showToast(error.message, { icon: '!' });
    });
  });

  ['dragenter', 'dragover'].forEach(function (type) {
    els.composer.addEventListener(type, function (event) {
      if (!event.dataTransfer || Array.prototype.indexOf.call(event.dataTransfer.types, 'Files') === -1) return;
      event.preventDefault();
      els.composer.classList.add('is-dragging');
    });
  });
  ['dragleave', 'drop'].forEach(function (type) {
    els.composer.addEventListener(type, function () { els.composer.classList.remove('is-dragging'); });
  });
  els.composer.addEventListener('drop', function (event) {
    if (!event.dataTransfer || !event.dataTransfer.files.length) return;
    event.preventDefault();
    if (!state.streaming) setFile(event.dataTransfer.files[0]);
  });

  window.addEventListener('beforeunload', function () { if (state.controller) state.controller.abort(); });

  renderSidebarUser();
  state.messages = state.user ? [] : loadHistory();
  if (state.user && state.user.id != null) restoreSignedInChat();
  renderThread();
  setupEmptyState();
  updateComposer();
  autosize();
  requestAnimationFrame(function () { scrollToBottom(false); updateJumpButton(); });

  // Deep link: index.html?q=... starts a chat (used by "Ask AI" buttons elsewhere).
  var initial = new URLSearchParams(location.search).get('q');
  if (initial) {
    history.replaceState(null, '', location.pathname);
    ask(initial);
  } else if (!matchMedia('(hover: none)').matches) {
    els.input.focus();
  }
})();
