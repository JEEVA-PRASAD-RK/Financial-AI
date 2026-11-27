(function () {
  'use strict';

  var STORAGE_KEY = 'finace_cookie_consent';
  var CONSENT_VERSION = 1;
  var OPTIONAL_CATEGORIES = ['analytics', 'preferences', 'marketing'];

  function readConsent() {
    try {
      var saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
      if (!saved || saved.version !== CONSENT_VERSION || saved.essential !== true) return null;
      if (!OPTIONAL_CATEGORIES.every(function (category) {
        return typeof saved[category] === 'boolean';
      })) return null;
      return saved;
    } catch (error) {
      console.warn('Cookie consent could not be read.', error);
      return null;
    }
  }

  function createInterface() {
    var root = document.createElement('section');
    root.id = 'finace-cookie-consent';
    root.setAttribute('aria-labelledby', 'fc-title');
    root.innerHTML = [
      '<div class="fc-content">',
      '  <div class="fc-copy">',
      '  <h2 id="fc-title">Your privacy matters</h2>',
      '  <p class="fc-description">Finace uses essential browser storage for sign-in and core app features. Choose whether to allow optional storage.</p>',
      '  <p class="fc-note">Finace does not currently load analytics or marketing tools. Saved choices record your preference and will not activate services that are not in use.</p>',
      '  </div>',
      '  <div class="fc-actions" data-consent-actions>',
      '    <button class="fc-accept" type="button" data-consent="accept">Accept All</button>',
      '    <button type="button" data-consent="reject">Reject Optional</button>',
      '    <button class="fc-customize" type="button" aria-expanded="false" aria-controls="fc-preferences" data-consent="customize">Customize Preferences</button>',
      '  </div>',
      '  <div class="fc-preferences" id="fc-preferences" hidden>',
      '    <label class="fc-category">',
      '      <span class="fc-category-copy"><strong>Essential Cookies</strong><span>Always on. Needed for sign-in and core application functionality.</span></span>',
      '      <input type="checkbox" checked disabled aria-label="Essential cookies, always enabled">',
      '    </label>',
      '    <label class="fc-category">',
      '      <span class="fc-category-copy"><strong>Analytics Cookies</strong><span>Help understand application usage. No analytics service is currently used.</span></span>',
      '      <input type="checkbox" data-category="analytics">',
      '    </label>',
      '    <label class="fc-category">',
      '      <span class="fc-category-copy"><strong>Preference Cookies</strong><span>Optional convenience settings. Finace stores your theme choice locally so it works across pages; this is separate from optional cookies.</span></span>',
      '      <input type="checkbox" data-category="preferences">',
      '    </label>',
      '    <label class="fc-category">',
      '      <span class="fc-category-copy"><strong>Marketing Cookies</strong><span>Used for marketing. Finace does not currently use marketing cookies or scripts.</span></span>',
      '      <input type="checkbox" data-category="marketing">',
      '    </label>',
      '    <div class="fc-preference-actions">',
      '      <button type="button" data-consent="save">Save Preferences</button>',
      '      <button class="fc-accept" type="button" data-consent="accept">Accept All</button>',
      '      <button type="button" data-consent="reject">Reject Optional</button>',
      '    </div>',
      '  </div>',
      '  <p class="fc-status" role="status" aria-live="polite"></p>',
      '</div>'
    ].join('');
    document.body.appendChild(root);

    var settings = document.createElement('button');
    settings.id = 'finace-cookie-settings';
    settings.type = 'button';
    settings.textContent = 'Privacy settings';
    settings.setAttribute('aria-label', 'Open privacy and cookie settings');
    document.body.appendChild(settings);

    return { root: root, settings: settings };
  }

  // While the banner is open the page gets its height as --fc-reserve (and the
  // html.fc-open class), so the page can shrink and slide up instead of being
  // covered. Back to 0 when it closes, so the page grows back.
  var observer = null;
  function reserveSpace(root) {
    var html = document.documentElement;
    var update = function () {
      var open = !root.hidden;
      html.classList.toggle('fc-open', open);
      html.style.setProperty('--fc-reserve', open ? Math.ceil(root.getBoundingClientRect().height) + 'px' : '0px');
    };
    update();
    if (!observer && 'ResizeObserver' in window) {
      observer = new ResizeObserver(update);
      observer.observe(root);
    }
    return update;
  }

  function init() {
    if (!document.body || document.getElementById('finace-cookie-consent')) return;

    var ui = createInterface();
    var root = ui.root;
    var preferences = root.querySelector('#fc-preferences');
    var customize = root.querySelector('[data-consent="customize"]');
    var status = root.querySelector('.fc-status');
    var consent = readConsent();

    function setPreferences(value) {
      OPTIONAL_CATEGORIES.forEach(function (category) {
        root.querySelector('[data-category="' + category + '"]').checked = Boolean(value && value[category]);
      });
    }

    function closePanel() {
      root.hidden = true;
      ui.settings.hidden = false;
      syncReserve();
      ui.settings.focus();
    }

    function save(value) {
      var record = {
        version: CONSENT_VERSION,
        savedAt: new Date().toISOString(),
        essential: true,
        analytics: Boolean(value.analytics),
        preferences: Boolean(value.preferences),
        marketing: Boolean(value.marketing)
      };

      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(record));
        consent = record;
        status.textContent = 'Your privacy preferences have been saved.';
        closePanel();
      } catch (error) {
        console.error('Cookie consent could not be saved.', error);
        status.textContent = 'Your choice could not be saved. Check your browser storage settings and try again.';
      }
    }

    function selectedPreferences() {
      return OPTIONAL_CATEGORIES.reduce(function (selected, category) {
        selected[category] = root.querySelector('[data-category="' + category + '"]').checked;
        return selected;
      }, {});
    }

    function togglePreferences() {
      var opening = preferences.hidden;
      preferences.hidden = !opening;
      customize.setAttribute('aria-expanded', String(opening));
      if (opening) root.querySelector('[data-category="analytics"]').focus();
    }

    root.addEventListener('click', function (event) {
      var button = event.target.closest('[data-consent]');
      if (!button) return;

      switch (button.dataset.consent) {
        case 'accept':
          save({ analytics: true, preferences: true, marketing: true });
          break;
        case 'reject':
          save({ analytics: false, preferences: false, marketing: false });
          break;
        case 'customize':
          togglePreferences();
          break;
        case 'save':
          save(selectedPreferences());
          break;
      }
    });

    ui.settings.addEventListener('click', function () {
      setPreferences(consent);
      status.textContent = '';
      root.hidden = false;
      ui.settings.hidden = true;
      customize.setAttribute('aria-expanded', 'false');
      preferences.hidden = true;
      syncReserve();
      root.querySelector('[data-consent="customize"]').focus();
    });

    setPreferences(consent);
    root.hidden = Boolean(consent);
    ui.settings.hidden = !consent;
    var syncReserve = reserveSpace(root);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
