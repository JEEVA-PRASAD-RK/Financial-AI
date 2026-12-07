
import './home-theme-toggle.css';

var ROOT_ID = 'finace-theme-toggle';
var HOME_TOGGLE_SELECTOR = '#theme-toggle.tgl';
var LEGACY_TOGGLE_SELECTOR =
  '#theme-toggle-btn, #theme-btn, .theme-toggle-btn, button.theme-toggle';

function getThemeToggleMount() {
  var homeToggle = document.querySelector(HOME_TOGGLE_SELECTOR);
  if (homeToggle) return homeToggle;

  var mount = document.getElementById(ROOT_ID);
  var legacyToggle = document.querySelector(LEGACY_TOGGLE_SELECTOR);

  if (!mount && legacyToggle) {
    mount = document.createElement('div');
    mount.id = ROOT_ID;
    legacyToggle.parentElement.insertBefore(mount, legacyToggle);
  }

  if (!mount) {
    var authPanel = document.querySelector('.right-panel');
    if (authPanel) {
      mount = document.createElement('div');
      mount.id = ROOT_ID;
      mount.className = 'finace-theme-toggle-slot--auth';
      authPanel.appendChild(mount);
    }
  }

  if (!mount) {
    var header = document.querySelector(
      '.chat-top-nav .nav-right, .top-nav-right, .top-nav, .top-bar, .header-actions'
    );
    if (!header) return null;

    mount = document.createElement('div');
    mount.id = ROOT_ID;
    mount.className = 'finace-theme-toggle-slot--header';
    header.appendChild(mount);
  }

  if (legacyToggle && legacyToggle !== mount) legacyToggle.remove();
  return mount;
}

function mountThemeToggle() {
  if (!window.finaceTheme) {
    console.error('Theme toggle could not mount because the theme controller is unavailable.');
    return;
  }

  var mount = getThemeToggleMount();
  if (!mount) return;

  var isHomeToggle = mount.matches(HOME_TOGGLE_SELECTOR);
  var button = mount.matches('button') ? mount : document.createElement('button');
  if (!isHomeToggle) {
    button.id = 'theme-toggle';
    button.className = 'tgl';
    button.type = 'button';
    button.innerHTML =
      '<svg class="ring" viewBox="0 0 38 38" aria-hidden="true"><circle cx="19" cy="19" r="18"/></svg>' +
      '<svg class="orb" viewBox="0 0 48 48" aria-hidden="true">' +
        '<defs><mask id="eclipse"><rect x="-8" y="-8" width="64" height="64" fill="#fff"/>' +
        '<circle class="shade" cx="31" cy="17" r="9" fill="#000"/></mask></defs>' +
        '<circle class="core" cx="24" cy="24" r="10" fill="currentColor" mask="url(#eclipse)"/>' +
        '<g class="rays" stroke="currentColor" stroke-width="2.4" stroke-linecap="round">' +
        '<path d="M24 4v4M24 40v4M4 24h4M40 24h4M9.9 9.9l2.8 2.8M35.3 35.3l2.8 2.8M9.9 38.1l2.8-2.8M35.3 12.7l2.8-2.8"/></g></svg>';
  }

  function syncThemeState() {
    var dark = window.finaceTheme.getTheme() === 'dark';
    button.setAttribute('aria-pressed', String(dark));
    button.setAttribute(
      'aria-label',
      'Switch to ' + (dark ? 'light' : 'dark') + ' theme'
    );
  }

  if (!isHomeToggle && button.dataset.themeToggleWired !== 'true') {
    button.addEventListener('click', function () {
      window.finaceTheme.setTheme(
        window.finaceTheme.getTheme() === 'dark' ? 'light' : 'dark'
      );
      syncThemeState();
    });
    button.dataset.themeToggleWired = 'true';
  }

  if (!mount.matches('button') && button.parentElement !== mount) mount.replaceChildren(button);
  if (!mount.matches('button')) mount.removeAttribute('aria-label');
  if (!isHomeToggle && button.dataset.themeToggleSync !== 'true') {
    window.addEventListener('finace-theme-external-change', syncThemeState);
    button.dataset.themeToggleSync = 'true';
  }
  syncThemeState();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', mountThemeToggle, { once: true });
} else {
  mountThemeToggle();
}
