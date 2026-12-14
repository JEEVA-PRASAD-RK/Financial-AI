/* The script of challenges.html. */
(function () {
  'use strict';
  const API = window.FINACE_API_BASE;
  const $ = id => document.getElementById(id);
  let E, esc, ui;
  let data = { streak: null, ch: null, invite: null };

  function toast(icon, text) {
    $('toast-icon').textContent = icon; $('toast-text').textContent = text;
    $('toast').classList.add('show');
    clearTimeout(toast.t); toast.t = setTimeout(() => $('toast').classList.remove('show'), 2800);
  }
  async function api(path, method, body) {
    const res = await fetch(API + path, method ? { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) } : undefined);
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof out.detail === 'string' ? out.detail : 'Something went wrong.');
    return out;
  }
  const when = c => {
    const s = E.dayLabel(c.start_date), e = E.dayLabel(c.end_date);
    return s === e ? s : s + ' – ' + e;
  };

  function challengeCard(c, kind) {
    const pct = Math.round((c.progress || 0) * 100);
    const capType = /under|cap/i.test(c.title) || /^(?:delivery_)?cap_/.test(c.template);
    const statusLine = {
      active: 'In progress', upcoming: 'Starts ' + E.dayLabel(c.start_date),
      awaiting: 'Ended. Add a statement covering ' + when(c) + ', or check in yourself.',
      completed: 'Done' + (c.self_reported ? ' (checked in)' : ''), failed: 'Not this time', abandoned: 'Stopped'
    }[c.status] || c.status;
    const members = c.members ? '<div class="ch-members">' + c.members.map(m =>
      `<span class="ch-member ${esc(m.status)}">${esc(m.name)}${m.is_you ? ' (you)' : ''} · ${esc(m.status)}</span>`).join('') + '</div>' : '';
    let actions = '';
    if (kind === 'invite') actions = `<button class="upload-btn" data-join="${c.id}">Join</button><button class="edit-btn" data-decline="${c.id}">Not now</button>`;
    else if (c.status === 'awaiting') actions = `<button class="upload-btn" data-done="${c.id}">I did it</button><button class="edit-btn" data-abandon="${c.id}">Didn't make it</button>`;
    else if (['active', 'upcoming'].includes(c.status)) actions = `<button class="edit-btn" data-abandon="${c.id}">Give up</button>`;
    return `<article class="ch-card active">
      <div class="ch-head"><div class="ch-title">${esc(c.title)} ${c.household ? '<span class="ch-pill">Household</span>' : ''}</div>${c.saving ? `<span class="ch-save">Save ~${E.inr(c.saving)}</span>` : ''}</div>
      <div class="ch-when">${esc(when(c))} · ${esc(statusLine)}</div>
      ${kind === 'invite' ? '' : `<div class="ch-track" aria-label="Progress"><div class="ch-fill${capType && pct >= 100 ? ' bad' : ''}" style="width:${pct}%"></div></div>
      <div class="ch-detail">${esc(c.note)}${c.covered_until ? ' · statement data up to ' + esc(E.dayLabel(c.covered_until)) : ''}</div>`}
      ${members}
      <div class="ch-actions">${actions}</div>
    </article>`;
  }

  function suggestionCard(s, inHousehold) {
    return `<article class="ch-card">
      <div class="ch-head"><div class="ch-title">${esc(s.title)}</div>${s.saving ? `<span class="ch-save">Save ~${E.inr(s.saving)}</span>` : ''}</div>
      <div class="ch-detail">${esc(s.detail)}</div>
      <div class="ch-when">${esc(when(s))}</div>
      <div class="ch-actions"><button class="upload-btn" data-accept="${esc(s.template)}">Accept challenge</button>
        ${inHousehold ? `<label class="cg-hh"><input type="checkbox" data-with="${esc(s.template)}" /> with my household</label>` : ''}</div>
    </article>`;
  }

  function render() {
    const { streak, ch, invite } = data;
    const link = invite ? E.inviteLink(invite.code) : '';
    const section = (title, body) => `<div class="cg-section">${title}</div>${body}`;
    const cards = list => `<div class="cg-grid">${list.join('')}</div>`;
    const summary = ch.completed_count ? ` <span class="cg-summary">· ${ch.completed_count} completed${ch.saved_total ? ' · about ' + E.inr(ch.saved_total) + ' saved' : ''}</span>` : '';
    const history = ch.history.map(h => `<div class="cg-hrow"><span>${h.status === 'completed' ? '✅' : h.status === 'failed' ? '❌' : '⏹️'} ${esc(h.title)}</span><small>${esc(when(h))}</small></div>`).join('')
      || ui.emptyState('goal', 'No finished challenges yet', 'Accept one above. Each win adds to your Wrapped.');
    // What you can act on comes first: invitations, the challenges you are in, new ones to take.
    $('cg-content').innerHTML = `
      ${ch.invites.length ? section('Household invitations', cards(ch.invites.map(c => challengeCard(c, 'invite')))) : ''}
      ${section('Picked for you', ch.suggestions.length ? cards(ch.suggestions.map(s => suggestionCard(s, ch.in_household)))
        : `<div class="card">${ui.emptyState('goal', 'Nothing new to pick right now', 'New challenges come from your own spending. Add a newer statement to get more.')}</div>`)}
      ${ch.active.length ? section('Your challenges' + summary, cards(ch.active.map(c => challengeCard(c)))) : ''}
      <div class="cg-section">Your streak</div>
      <div class="cg-top">
        <section class="card" aria-label="Streak">${E.streakCard(streak)}</section>
        <section class="card cg-invite" aria-labelledby="cg-inv-title">
          <h3 id="cg-inv-title">Invite friends, both get a freeze</h3>
          <p>When a friend signs up with your link, you each get a ❄️ streak freeze and they start with a savings challenge.</p>
          <div class="cg-link"><input id="cg-link" value="${esc(link)}" readonly aria-label="Your invite link" /><button class="edit-btn" type="button" id="cg-copy">Copy</button></div>
          <div class="ch-actions"><button class="upload-btn" type="button" id="cg-share">Share invite</button>
            <a class="edit-btn" id="cg-wa" target="_blank" rel="noopener" href="https://wa.me/?text=${encodeURIComponent('I track my money with Finace. Join with my link and we both get a streak freeze: ' + link)}">WhatsApp</a></div>
          <div class="cg-stats"><span><b>${invite ? invite.invited : 0}</b> friends joined</span><span>·</span><span><b>${streak && streak.has_data ? streak.freezes_left : (invite ? invite.freezes : 0)}</b> freezes ready</span></div>
        </section>
      </div>
      <a class="cg-wrapped" href="wrapped.html"><div><b>✨ Your Finace Wrapped</b><small>Your month in percentages, ready to share. No amounts, ever.</small></div><span class="edit-btn">Open</span></a>
      ${section('History' + (ch.active.length ? '' : summary), `<div class="card cg-history">${history}</div>`)}`;
    ui.watchCounters($('cg-content'));
    E.celebrateNew(streak, ch);
  }

  async function refresh(after) {
    const [streak, ch, invite] = await Promise.all([api('/streak'), api('/challenges'), api('/invite')]);
    data = { streak, ch, invite };
    render();
    if (after) after();
  }

  function wire() {
    $('cg-content').addEventListener('click', async e => {
      const t = e.target.closest('button, a');
      if (!t) return;
      try {
        if (t.id === 'cg-copy') { await navigator.clipboard.writeText($('cg-link').value); toast('📋', 'Invite link copied.'); }
        else if (t.id === 'cg-share') E.shareInvite(data.invite.code, null, toast);
        else if (t.dataset.accept) {
          const box = document.querySelector(`[data-with="${CSS.escape(t.dataset.accept)}"]`);
          t.disabled = true;
          data.ch = { ...(await api('/challenges', 'POST', { template: t.dataset.accept, with_household: !!(box && box.checked) })), };
          render(); toast('🎯', box && box.checked ? 'Challenge accepted. Your household is invited.' : 'Challenge accepted. You can do it!');
        }
        else if (t.dataset.join) { data.ch = await api(`/challenges/${t.dataset.join}/join`, 'POST'); render(); toast('🤝', 'You joined the household challenge.'); }
        else if (t.dataset.decline) { data.ch = await api(`/challenges/${t.dataset.decline}/decline`, 'POST'); render(); }
        else if (t.dataset.done) { data.ch = await api(`/challenges/${t.dataset.done}/done`, 'POST'); render(); }
        else if (t.dataset.abandon) {
          if (!confirm('Stop this challenge?')) return;
          data.ch = await api(`/challenges/${t.dataset.abandon}/abandon`, 'POST'); render();
        }
      } catch (err) { toast('⚠️', err.message); t.disabled = false; }
    });
  }

  function start() {
    E = window.finaceEngage; ui = window.finaceUI; esc = ui.escapeHtml;
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) {
      ui.showGuestBanner('Sign in to start a streak, take on challenges and invite friends.');
      $('cg-content').innerHTML = `<div class="card">${ui.emptyState('goal', 'Streaks and challenges', '<a href="auth.html">Sign in</a> to build a daily budget streak, take on weekly challenges picked from your own spending, and earn freezes by inviting friends.')}</div>`;
      return;
    }
    wire();
    refresh().catch(err => { $('cg-content').innerHTML = `<div class="card">${ui.emptyState('goal', "Can't load your challenges", esc(err.message))}</div>`; });
  }
  document.addEventListener('DOMContentLoaded', start);
})();
