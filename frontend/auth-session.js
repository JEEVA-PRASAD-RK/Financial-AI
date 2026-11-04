(function () {
  const nativeFetch = window.fetch.bind(window);

  function getUser() {
    try {
      const stored = localStorage.getItem('ft_user');
      if (stored) return JSON.parse(stored);

      const legacyStored = sessionStorage.getItem('ft_user');
      if (!legacyStored) return null;
      const user = JSON.parse(legacyStored);
      if (user) {
        localStorage.setItem('ft_user', JSON.stringify(user));
        sessionStorage.removeItem('ft_user');
      }
      return user;
    } catch (_) {
      return null;
    }
  }

  function clearUser() {
    localStorage.removeItem('ft_user');
    sessionStorage.removeItem('ft_user');
  }

  let activeUserId = getUser()?.id ?? null;

  function setUser(user) {
    localStorage.setItem('ft_user', JSON.stringify(user));
    sessionStorage.removeItem('ft_user');
    activeUserId = user?.id ?? null;
  }

  function logout() {
    clearUser();
    ['ft_ob', 'ft_P'].forEach(function (key) {
      localStorage.removeItem(key);
      sessionStorage.removeItem(key);
    });
    window.location.replace('auth.html');
  }

  function revalidatePageSession() {
    const user = getUser();
    const userId = user?.id ?? null;
    if (activeUserId != null && String(userId) !== String(activeUserId)) {
      window.location.replace('auth.html');
      return;
    }
    if (userId != null) activeUserId = userId;
  }

  window.addEventListener('storage', function (event) {
    if (event.key !== 'ft_user') return;
    if (event.newValue === null) {
      sessionStorage.removeItem('ft_user');
      if (activeUserId != null) window.location.replace('auth.html');
      return;
    }
    revalidatePageSession();
  });
  window.addEventListener('pageshow', function (event) {
    if (event.persisted) revalidatePageSession();
  });

  window.finaceAuth = { getUser, setUser, clearUser, logout };

  window.fetch = function (input, init) {
    let requestUrl;
    try {
      requestUrl = new URL(
        typeof input === 'string' ? input : input.url,
        window.location.href
      );
    } catch (_) {
      return nativeFetch(input, init);
    }

    if (!['localhost', '127.0.0.1'].includes(requestUrl.hostname) || requestUrl.port !== '8000') {
      return nativeFetch(input, init);
    }

    const token = getUser()?.token || '';
    if (!token) return nativeFetch(input, init);

    const headers = new Headers(input instanceof Request ? input.headers : undefined);
    new Headers(init?.headers).forEach((value, key) => headers.set(key, value));
    if (!headers.has('Authorization')) headers.set('Authorization', `Bearer ${token}`);

    return nativeFetch(input, { ...init, headers });
  };
})();
