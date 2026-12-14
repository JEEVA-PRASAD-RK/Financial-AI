/**
 * finace-engage.js — streak card, invite link and one-time celebrations,
 * shared by Home and the Challenges page.
 *
 *   finaceEngage.streakCard(streak, { compact })  → HTML
 *   finaceEngage.inviteLink(code)                  → https://…/auth.html?ref=CODE
 *   finaceEngage.shareInvite(code, text)           → share sheet / WhatsApp / copy
 *   finaceEngage.celebrateNew(streak, challenges)  → confetti for new badges and wins (once each)
 */
(function () {
  'use strict';
  var esc = function (v) { return (window.finaceUI && window.finaceUI.escapeHtml ? window.finaceUI.escapeHtml : String)(v); };
  var inr = function (n) { return '₹' + Math.round(Math.abs(Number(n) || 0)).toLocaleString('en-IN'); };
  var BADGE_NAMES = { 7: 'Spark', 30: 'Steady', 100: 'Legend' };
  var BADGE_ICONS = { 7: '🔥', 30: '🏅', 100: '🏆' };

  function dayLabel(iso) {
    return new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
  }

  function streakCard(s, opts) {
    opts = opts || {};
    if (!s || !s.has_data) {
      return '<div class="sk-card sk-empty"><div class="sk-flame" aria-hidden="true">🔥</div><div><div class="sk-num">0<span> days</span></div>' +
        '<p>Add a bank statement and set budgets. Every day you stay inside your daily allowance grows your streak.</p></div></div>';
    }
    var status = s.status === 'cooling' ? 'Cooling: one big day halved it. Keep going and it warms up again.'
      : s.status === 'frozen' ? 'A streak freeze saved you on the last over-budget day.'
      : 'Growing. Stay under ' + inr(s.allowance) + ' a day' + (s.basis === 'usual' ? ' (a little under your usual day)' : '') + '.';
    var dots = (s.days || []).map(function (d) {
      var label = dayLabel(d.date) + ': ' + (d.state === 'unknown' ? 'no statement for this day' : d.state === 'under' ? 'inside budget' : d.state === 'frozen' ? 'freeze used' : 'over budget') + (d.state === 'unknown' ? '' : ' (' + inr(d.spent) + ')');
      return '<i class="sk-dot ' + d.state + '" title="' + esc(label) + '" aria-label="' + esc(label) + '"></i>';
    }).join('');
    var next = s.next_badge;
    var badgeProgress = next ? Math.min(100, Math.round(s.current / next * 100)) : 100;
    var badges = (s.badges || []).map(function (b) {
      return '<span class="sk-badge' + (b.earned ? ' earned' : '') + '" title="' + b.days + '-day badge: ' + BADGE_NAMES[b.days] + (b.earned ? ' (earned)' : '') + '">' +
        '<b aria-hidden="true">' + BADGE_ICONS[b.days] + '</b>' + b.days + 'd</span>';
    }).join('');
    return '<div class="sk-card sk-' + esc(s.status) + (opts.compact ? ' compact' : '') + '">' +
      '<div class="sk-flame" style="--grow:' + (s.current < 7 ? .8 : s.current < 30 ? 1 : s.current < 100 ? 1.2 : 1.4) + '" aria-hidden="true">' + (s.status === 'cooling' ? '🧊' : '🔥') + '</div>' +
      '<div class="sk-body">' +
        '<div class="sk-top"><div class="sk-num"><b data-countup>' + s.current + '</b><span> day streak</span></div>' +
          '<div class="sk-freezes" title="Streak freezes: each one protects one over-budget day">❄️ ' + s.freezes_left + '</div></div>' +
        '<p class="sk-status">' + esc(status) + '</p>' +
        '<div class="sk-dots" aria-label="Last 14 days">' + dots + '</div>' +
        '<div class="sk-meta">As of ' + esc(dayLabel(s.as_of)) + (s.lag_days > 1 ? ' · add a newer statement to keep it moving' : '') + ' · best ' + s.best + ' days</div>' +
        (s.missing ? '<div class="sk-missing"><span>Days without a statement are not counted: </span><b>' + esc(dayLabel(s.missing.from)) + ' – ' + esc(dayLabel(s.missing.to)) + '</b><a href="transactions.html">Add it</a></div>' : '') +
        (opts.compact ? '' :
          '<div class="sk-badges">' + badges + '</div>' +
          (next ? '<div class="sk-next"><span>' + (next - s.current) + ' days to the ' + next + '-day ' + BADGE_NAMES[next] + ' badge</span><div class="sk-track"><div class="sk-fill" style="width:' + badgeProgress + '%"></div></div></div>'
                : '<div class="sk-next"><span>Every badge earned. Legend.</span></div>')) +
      '</div></div>';
  }

  function inviteLink(code) {
    var base = location.origin + location.pathname.replace(/[^/]*$/, '');
    return base + 'auth.html?ref=' + encodeURIComponent(code);
  }

  function shareInvite(code, text, toast) {
    var link = inviteLink(code);
    var message = (text || 'I track my money with Finace. Join with my link: we both get a streak freeze and you start with a savings challenge.') + ' ' + link;
    if (navigator.share) {
      navigator.share({ title: 'Join me on Finace', text: message }).catch(function () {});
      return;
    }
    window.open('https://wa.me/?text=' + encodeURIComponent(message), '_blank', 'noopener');
    if (toast) toast('💬', 'Opening WhatsApp with your invite.');
  }

  function celebrateNew(streak, challenges) {
    var ui = window.finaceUI;
    if (!ui || !ui.celebrate || !window.finaceAuth) return;
    var key = window.finaceAuth.userKey('finace_engage_seen');
    var seen = {};
    try { seen = JSON.parse(localStorage.getItem(key) || '{}'); } catch (_) {}
    var messages = [];
    (streak && streak.badges || []).forEach(function (b) {
      if (b.earned && !seen['badge' + b.days]) { seen['badge' + b.days] = 1; messages.push(b.days + '-day streak badge: ' + BADGE_NAMES[b.days] + '!'); }
    });
    (challenges && challenges.history || []).forEach(function (c) {
      if (c.status === 'completed' && !seen['ch' + c.id]) { seen['ch' + c.id] = 1; messages.push('Challenge done: ' + c.title); }
    });
    try { localStorage.setItem(key, JSON.stringify(seen)); } catch (_) {}
    if (messages.length) ui.celebrate(messages.length === 1 ? messages[0] : messages.length + ' new wins!');
  }

  window.finaceEngage = { streakCard: streakCard, inviteLink: inviteLink, shareInvite: shareInvite, celebrateNew: celebrateNew, inr: inr, dayLabel: dayLabel };
})();
