/* Small polling-based chat client: no external service, no HTML insertion. */
(function () {
  'use strict';
  const panel = document.getElementById('chat-panel');
  if (!panel || panel.dataset.older === 'yes') return;
  const log = document.getElementById('chat-history');
  const form = document.getElementById('chat-compose');
  const body = document.getElementById('chat-body');
  const send = form.querySelector('button');
  const error = document.getElementById('chat-error');
  const status = document.getElementById('chat-status');
  const paused = document.getElementById('chat-paused');
  const older = document.getElementById('chat-older');
  const block = document.querySelector('#chat-block-form button');
  const csrf = document.querySelector('meta[name=csrf-token]').content;
  let latestRead = 0;
  let lastSignature = Array.from(log.querySelectorAll('[data-message-id]')).map(node => node.dataset.messageId).join(',');
  let loading = false;
  let sending = false;

  async function call(url, method, data) {
    const res = await fetch(url, {
      method: method || 'GET', credentials:'same-origin', cache:'no-store',
      headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
      body: data === undefined ? undefined : JSON.stringify(data)
    });
    const result = await res.json();
    if (!res.ok) throw new Error(result.error || 'Unable to load conversation.');
    return result;
  }

  function scrollEnd() { log.scrollTop = log.scrollHeight; }
  function renderMessages(messages) {
    const signature = messages.map(m => m.id).join(',');
    if (signature === lastSignature) return;
    const nearEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 100;
    const previousTop = log.scrollTop;
    const fragment = document.createDocumentFragment();
    if (!messages.length) {
      const empty = document.createElement('div');
      empty.className = 'chat-empty'; empty.textContent = 'No messages yet.';
      fragment.append(empty);
    }
    messages.forEach(m => {
      const row = document.createElement('div');
      row.className = 'chat-message ' + (m.mine ? 'mine' : 'theirs');
      row.dataset.messageId = String(m.id);
      const bubble = document.createElement('div'); bubble.className = 'chat-bubble';
      const text = document.createElement('p'); text.textContent = m.body;
      const time = document.createElement('small'); time.textContent = m.time;
      bubble.append(text,time); row.append(bubble); fragment.append(row);
    });
    log.replaceChildren(fragment); lastSignature = signature;
    if (nearEnd || sending) scrollEnd(); else log.scrollTop = previousTop;
  }
  function renderState(state) {
    status.textContent = state.can_send ? 'Messaging available' : 'Messaging paused';
    form.hidden = !state.can_send;
    paused.hidden = state.can_send;
    paused.textContent = state.blocked_by_me ? 'You have blocked this conversation.' : 'Messaging is paused. You can still read past messages.';
    block.value = state.blocked_by_me ? 'unblock' : 'block';
    block.textContent = state.blocked_by_me ? 'Unblock' : 'Block chat';
  }
  async function refresh() {
    if (loading || document.hidden) return;
    loading = true;
    try {
      const result = await call(panel.dataset.url);
      renderMessages(result.messages); renderState(result.state);
      older.hidden = !result.more || !result.messages.length;
      if (!older.hidden) older.href = '?before=' + result.messages[0].id;
      const lastIncoming = result.messages.filter(m => !m.mine).at(-1);
      if (lastIncoming && lastIncoming.id > latestRead) {
        const read = await call(panel.dataset.readUrl,'POST',{through:lastIncoming.id});
        latestRead = lastIncoming.id;
        const badge = document.getElementById('chat-unread');
        if (badge) { badge.textContent = String(read.unread); badge.hidden = read.unread === 0; }
      }
    } catch (e) { error.textContent = e.message; }
    finally { loading = false; }
  }
  form.addEventListener('submit', async event => {
    event.preventDefault(); if (sending) return;
    const text = body.value.trim(); if (!text) return;
    sending = true; send.disabled = true; error.textContent = '';
    try {
      await call(panel.dataset.url,'POST',{body:text});
      body.value = ''; await refresh(); scrollEnd();
    } catch (e) { error.textContent = e.message; }
    finally { sending = false; send.disabled = false; body.focus(); }
  });
  document.getElementById('chat-block-form').addEventListener('submit', e => {
    if (block.value === 'block' && !window.confirm('Pause messages in both directions? You can unblock later.')) e.preventDefault();
  });
  scrollEnd(); refresh(); window.setInterval(refresh, 4000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
})();
