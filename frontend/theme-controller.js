(function () {
  'use strict';

  var STORAGE_KEY = 'ft_theme';
  var validThemes = ['light', 'dark'];

  function syncThemeLogos() {
    var theme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
    document.querySelectorAll('img[data-theme-logo]').forEach(function (logo) {
      var source = logo.getAttribute(theme === 'dark' ? 'data-logo-dark' : 'data-logo-light');
      if (!source || logo.getAttribute('src') === source) return;
      if (!canFlip(logo)) { logo.setAttribute('src', source); return; }
      flipLogo(logo);
    });
  }

  // Logos that are a single picture (the sign-in page) turn edge-on, change
  // face, and turn back. The app's own card logo does this in CSS (layout.js).
  function canFlip(logo) {
    return !!(logo.getAttribute('src') && logo.animate && logo.getClientRects().length &&
      !(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches));
  }
  function flipLogo(logo) {
    if (logo.finaceFlipping) return;
    logo.finaceFlipping = true;
    var front = 'perspective(260px) rotateY(0deg)';
    function done() { logo.finaceFlipping = false; syncThemeLogos(); }
    logo.animate([{ transform: front }, { transform: 'perspective(260px) rotateY(90deg)' }], { duration: 240, easing: 'ease-in' })
      .finished.then(function () {
        var dark = document.documentElement.getAttribute('data-theme') === 'dark';
        logo.setAttribute('src', logo.getAttribute(dark ? 'data-logo-dark' : 'data-logo-light'));
        return logo.animate([{ transform: 'perspective(260px) rotateY(-90deg)' }, { transform: front }],
          { duration: 380, easing: 'cubic-bezier(.2,.9,.3,1.2)' }).finished;
      }).then(done, done);
  }

  function readTheme() {
    try {
      var saved = localStorage.getItem(STORAGE_KEY)
        || localStorage.getItem('theme')
        || localStorage.getItem('finace_theme');
      return validThemes.indexOf(saved) !== -1 ? saved : 'dark';
    } catch (error) {
      console.warn('Theme preference could not be read in this browser.', error);
      return 'dark';
    }
  }

  function applyTheme(theme, persist) {
    var next = validThemes.indexOf(theme) !== -1 ? theme : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    document.documentElement.setAttribute('data-scheme', next);
    syncThemeLogos();
    if (persist) {
      try {
        localStorage.setItem(STORAGE_KEY, next);
        localStorage.setItem('theme', next);
        localStorage.setItem('finace_theme', next);
      } catch (error) {
        console.warn('Theme preference could not be saved in this browser.', error);
      }
    }
    return next;
  }

  var initialTheme = applyTheme(readTheme(), true);
  if (window.MutationObserver) {
    var logoObserver = new MutationObserver(syncThemeLogos);
    logoObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme'],
      childList: true,
      subtree: true
    });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', syncThemeLogos, { once: true });
  } else {
    syncThemeLogos();
  }
  window.finaceTheme = {
    getTheme: function () {
      return document.documentElement.getAttribute('data-theme') || initialTheme;
    },
    setTheme: function (theme) {
      initialTheme = applyTheme(theme, true);
      return initialTheme;
    }
  };

  window.addEventListener('storage', function (event) {
    if (event.key === STORAGE_KEY || event.key === 'theme' || event.key === 'finace_theme') {
      var previous = initialTheme;
      initialTheme = applyTheme(readTheme(), false);
      if (initialTheme !== previous) {
        window.dispatchEvent(new CustomEvent('finace-theme-external-change', {
          detail: { theme: initialTheme }
        }));
      }
    }
  });
})();
