/**
 * onboarding.js — the short "tell us about yourself" questionnaire.
 *
 * auth.html sends brand-new accounts to Home.html?onboard=1. Nothing handled
 * that flag before, so new users never filled in their profile and the AI had
 * no income/expense context. This module shows the questionnaire when the
 * flag is present (or when called via window.finaceOnboarding.open()).
 * Uses the app-shell modal styles; saves through POST /onboarding.
 */
(function () {
  'use strict';

  var API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
  var auth = window.finaceAuth;
  var STEPS = [
    [
      { id: 'monthly_income', label: 'What is your monthly take-home income?', type: 'money', placeholder: 'e.g. 60000' },
      { id: 'monthly_expense', label: 'Roughly how much do you spend each month?', type: 'money', placeholder: 'e.g. 35000' },
      { id: 'gender', label: 'Gender (optional)', type: 'options', options: ['Male', 'Female', 'Non-binary', 'Prefer not to say'] }
    ],
    [
      { id: 'work_field', label: 'Your field of work', type: 'options', options: ['IT / Tech', 'Finance', 'Healthcare', 'Education', 'Business', 'Government', 'Student', 'Other'] },
      { id: 'has_insurance', label: 'Do you have insurance?', type: 'options', options: ['Yes — Health', 'Yes — Life', 'Both', 'No'] }
    ],
    [
      { id: 'emergency_fund', label: 'Do you have an emergency fund?', type: 'options', options: ['Yes, 3-6 months', 'Yes, 6+ months', 'Working on it', 'Not yet'] }
    ]
  ];

  var CSS = '' +
    '.ob-overlay{position:fixed;inset:0;z-index:12000;display:flex;align-items:center;justify-content:center;padding:16px;background:var(--modal-scrim,rgba(3,5,8,.72));-webkit-backdrop-filter:blur(9px);backdrop-filter:blur(9px)}' +
    '.ob-box{width:min(100%,520px);max-height:min(90vh,760px);overflow:auto;padding:24px;border:1px solid var(--border2);border-radius:18px;background:var(--card-bg);box-shadow:0 28px 80px rgba(0,0,0,.4),inset 0 1px 0 rgba(255,255,255,.08);color:var(--tx-pri);animation:popIn .24s var(--ease)}' +
    '.ob-top{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}' +
    '.ob-title{margin:0;font-size:1.15rem;font-weight:600}' +
    '.ob-sub{margin:4px 0 0;color:var(--tx-muted);font-size:.8rem}' +
    '.ob-skip{flex:0 0 auto;padding:6px 10px;border:1px solid var(--border);border-radius:7px;background:transparent;color:var(--tx-sec);cursor:pointer;font-size:.74rem}' +
    '.ob-skip:hover{border-color:var(--border2);color:var(--tx-pri)}' +
    '.ob-progress{height:4px;margin:18px 0 20px;overflow:hidden;border-radius:4px;background:color-mix(in srgb,var(--tx-pri) 8%,transparent)}' +
    '.ob-bar{height:100%;border-radius:inherit;background:var(--tx-sec);transition:width .3s var(--ease)}' +
    '.ob-q{margin-bottom:18px}' +
    '.ob-label{display:block;margin-bottom:8px;color:var(--tx-pri);font-size:.86rem;font-weight:500}' +
    '.ob-money{position:relative}' +
    '.ob-money span{position:absolute;top:50%;left:12px;color:var(--tx-muted);font-size:.86rem;transform:translateY(-50%)}' +
    '.ob-input{width:100%;padding:10px 12px 10px 28px;border:1px solid var(--border2);border-radius:9px;background:var(--bg-card2);color:var(--tx-pri);font:inherit;font-size:.9rem}' +
    '.ob-input:focus{border-color:var(--tx-muted);outline:none;box-shadow:0 0 0 3px var(--teal-dim)}' +
    '.ob-options{display:flex;flex-wrap:wrap;gap:8px}' +
    '.ob-opt{padding:8px 12px;border:1px solid var(--border);border-radius:999px;background:transparent;color:var(--tx-sec);cursor:pointer;font:inherit;font-size:.8rem}' +
    '.ob-opt:hover{border-color:var(--border2);color:var(--tx-pri)}' +
    '.ob-opt[aria-pressed="true"]{border-color:var(--tx-muted);background:var(--bg-card2);color:var(--tx-pri);box-shadow:inset 0 1px 0 rgba(255,255,255,.08)}' +
    '.ob-nav{display:flex;gap:9px;margin-top:22px}' +
    '.ob-nav button{flex:1;min-height:40px;padding:9px 12px;border-radius:10px;cursor:pointer;font:inherit;font-size:.82rem;font-weight:600}' +
    '.ob-back{border:1px solid var(--border);background:var(--bg-hover);color:var(--tx-sec)}' +
    '.ob-next{border:1px solid var(--btn-border);background:var(--btn-bg);color:var(--theme-on-accent);box-shadow:inset 0 1px 0 rgba(255,255,255,.35)}' +
    '.ob-next:disabled{opacity:.6;cursor:wait}' +
    '.ob-error{margin-top:12px;color:var(--red);font-size:.78rem}' +
    '.ob-done{padding:12px 0 4px;text-align:center}' +
    '.ob-done h2{margin:0 0 8px;font-size:1.2rem;font-weight:600}' +
    '.ob-done p{margin:0 0 18px;color:var(--tx-muted);font-size:.86rem;line-height:1.5}';

  var answers = {};
  var step = 0;
  var overlay = null;

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function ensureStyles() {
    if (document.getElementById('ob-styles')) return;
    var style = document.createElement('style');
    style.id = 'ob-styles';
    style.textContent = CSS;
    document.head.appendChild(style);
  }

  function close() {
    if (overlay) overlay.remove();
    overlay = null;
    document.removeEventListener('keydown', onKey);
  }

  function onKey(event) { if (event.key === 'Escape') close(); }

  function collectMoney() {
    STEPS[step].forEach(function (q) {
      if (q.type !== 'money') return;
      var input = overlay.querySelector('[data-q="' + q.id + '"]');
      var value = Number(input && input.value);
      if (Number.isFinite(value) && value >= 0 && input.value !== '') answers[q.id] = value;
    });
  }

  function render() {
    var box = overlay.querySelector('.ob-box');
    box.textContent = '';
    var top = el('div', 'ob-top');
    var heading = el('div');
    var title = el('h2', 'ob-title', 'Tell us about yourself');
    title.id = 'ob-title';
    heading.append(title, el('p', 'ob-sub', 'Step ' + (step + 1) + ' of ' + STEPS.length + ' · helps the AI give answers that fit your situation'));
    var skip = el('button', 'ob-skip', 'Skip for now');
    skip.type = 'button';
    skip.addEventListener('click', close);
    top.append(heading, skip);

    var progress = el('div', 'ob-progress');
    var bar = el('div', 'ob-bar');
    bar.style.width = Math.round((step / STEPS.length) * 100) + '%';
    progress.appendChild(bar);
    box.append(top, progress);

    STEPS[step].forEach(function (q) {
      var wrap = el('div', 'ob-q');
      var label = el('label', 'ob-label', q.label);
      wrap.appendChild(label);
      if (q.type === 'money') {
        var money = el('div', 'ob-money');
        money.appendChild(el('span', '', '₹'));
        var input = el('input', 'ob-input');
        input.type = 'number'; input.min = '0'; input.inputMode = 'numeric';
        input.placeholder = q.placeholder; input.dataset.q = q.id; input.id = 'ob-' + q.id;
        if (answers[q.id] != null) input.value = answers[q.id];
        label.htmlFor = input.id;
        money.appendChild(input);
        wrap.appendChild(money);
      } else {
        var options = el('div', 'ob-options');
        options.setAttribute('role', 'group');
        q.options.forEach(function (option) {
          var btn = el('button', 'ob-opt', option);
          btn.type = 'button';
          btn.setAttribute('aria-pressed', String(answers[q.id] === option));
          btn.addEventListener('click', function () {
            answers[q.id] = option;
            options.querySelectorAll('.ob-opt').forEach(function (b) { b.setAttribute('aria-pressed', String(b === btn)); });
          });
          options.appendChild(btn);
        });
        wrap.appendChild(options);
      }
      box.appendChild(wrap);
    });

    var error = el('div', 'ob-error');
    error.setAttribute('role', 'alert');
    error.hidden = true;
    var nav = el('div', 'ob-nav');
    if (step > 0) {
      var back = el('button', 'ob-back', 'Back');
      back.type = 'button';
      back.addEventListener('click', function () { collectMoney(); step--; render(); });
      nav.appendChild(back);
    }
    var next = el('button', 'ob-next', step === STEPS.length - 1 ? 'Finish' : 'Next');
    next.type = 'button';
    next.addEventListener('click', function () {
      collectMoney();
      if (step < STEPS.length - 1) { step++; render(); return; }
      save(next, error);
    });
    nav.appendChild(next);
    box.append(error, nav);
    var first = box.querySelector('input, .ob-opt');
    if (first) first.focus();
  }

  function save(button, error) {
    var user = auth && auth.getUser();
    if (!user || user.id == null) { close(); return; }
    button.disabled = true;
    button.textContent = 'Saving…';
    var form = new FormData();
    form.append('user_id', user.id);
    form.append('monthly_income', answers.monthly_income || 0);
    form.append('monthly_expense', answers.monthly_expense || 0);
    ['gender', 'work_field', 'has_insurance', 'emergency_fund'].forEach(function (key) { form.append(key, answers[key] || ''); });
    fetch(API + '/onboarding', { method: 'POST', body: form }).then(function (res) {
      if (!res.ok) return res.json().catch(function () { return {}; }).then(function (data) { throw new Error(data.detail || 'Could not save your answers.'); });
      user.profile = Object.assign({}, user.profile || {}, {
        monthly_income: answers.monthly_income || null,
        monthly_expense: answers.monthly_expense || null,
        gender: answers.gender || '', work_field: answers.work_field || '',
        has_insurance: answers.has_insurance || '', emergency_fund: answers.emergency_fund || ''
      });
      auth.setUser(user);
      showDone();
    }).catch(function (err) {
      button.disabled = false;
      button.textContent = 'Finish';
      error.textContent = err.message === 'Failed to fetch' ? "Can't reach the server. Please try again." : err.message;
      error.hidden = false;
    });
  }

  function showDone() {
    var box = overlay.querySelector('.ob-box');
    box.textContent = '';
    var done = el('div', 'ob-done');
    done.append(
      el('h2', '', "You're all set"),
      el('p', '', 'Finace AI will now tailor answers to your income, spending and safety net. You can change these any time in your profile.')
    );
    var nav = el('div', 'ob-nav');
    var later = el('button', 'ob-back', 'Explore Finace');
    later.type = 'button';
    later.addEventListener('click', function () { close(); location.reload(); });
    var chat = el('button', 'ob-next', 'Ask the AI Advisor');
    chat.type = 'button';
    chat.addEventListener('click', function () { location.href = 'index.html'; });
    nav.append(later, chat);
    done.appendChild(nav);
    box.appendChild(done);
    chat.focus();
  }

  function open() {
    var user = auth && auth.getUser();
    if (!user || overlay) return;
    ensureStyles();
    var profile = user.profile || {};
    answers = {
      monthly_income: profile.monthly_income || null,
      monthly_expense: profile.monthly_expense || null,
      gender: profile.gender || '', work_field: profile.work_field || '',
      has_insurance: profile.has_insurance || '', emergency_fund: profile.emergency_fund || ''
    };
    step = 0;
    overlay = el('div', 'ob-overlay');
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-labelledby', 'ob-title');
    overlay.appendChild(el('div', 'ob-box'));
    overlay.addEventListener('click', function (event) { if (event.target === overlay) close(); });
    document.body.appendChild(overlay);
    document.addEventListener('keydown', onKey);
    render();
  }

  window.finaceOnboarding = { open: open };

  var params = new URLSearchParams(location.search);
  if (params.get('onboard') === '1') {
    params.delete('onboard');
    history.replaceState(null, '', location.pathname + (params.toString() ? '?' + params : '') + location.hash);
    open();
  }
})();
