'use strict';

/* Бесшовная навигация между страницами приложения.
   Подменяет <main> и скрипты страницы, не трогая плеер, —
   поэтому музыка продолжает играть при переходах. */

(function () {
  if (window.__pjax) return;

  const MAIN_ID = 'appMain';
  const SCRIPTS_ID = 'pjaxScripts';
  const NAV_SELECTOR = '.navbar-nav.me-auto';

  let controller = null;

  function sameOrigin(url) {
    try {
      return new URL(url, location.href).origin === location.origin;
    } catch (_) {
      return false;
    }
  }

  function isExcludedPath(pathname) {
    return pathname === '/logout' || pathname === '/login' || pathname === '/register';
  }

  function runScripts(container) {
    Array.from(container.querySelectorAll('script')).forEach((old) => {
      const s = document.createElement('script');
      s.async = false;
      Array.from(old.attributes).forEach((a) => s.setAttribute(a.name, a.value));
      s.textContent = old.textContent;
      old.replaceWith(s);
    });
  }

  function cleanupOverlays() {
    document.querySelectorAll('.modal-backdrop').forEach((n) => n.remove());
    document.body.classList.remove('modal-open');
    document.body.style.removeProperty('overflow');
    document.body.style.removeProperty('padding-right');
  }

  async function go(url, opts) {
    const options = opts || {};
    const target = new URL(url, location.href);

    if (!sameOrigin(target.href) || isExcludedPath(target.pathname)) {
      location.href = target.href;
      return;
    }

    if (controller) controller.abort();
    controller = new AbortController();

    let html;
    try {
      const res = await fetch(target.href, {
        credentials: 'same-origin',
        headers: { 'X-PJAX': '1', Accept: 'text/html' },
        signal: controller.signal,
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      html = await res.text();
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      location.href = target.href;
      return;
    }

    const doc = new DOMParser().parseFromString(html, 'text/html');
    const newMain = doc.getElementById(MAIN_ID);
    const curMain = document.getElementById(MAIN_ID);
    if (!newMain || !curMain) {
      location.href = target.href;
      return;
    }

    document.title = doc.title;

    const newNav = doc.querySelector(NAV_SELECTOR);
    const curNav = document.querySelector(NAV_SELECTOR);
    if (newNav && curNav) curNav.innerHTML = newNav.innerHTML;

    curMain.innerHTML = newMain.innerHTML;

    const newScripts = doc.getElementById(SCRIPTS_ID);
    const curScripts = document.getElementById(SCRIPTS_ID);
    if (curScripts) {
      curScripts.innerHTML = newScripts ? newScripts.innerHTML : '';
      runScripts(curScripts);
    }

    cleanupOverlays();

    if (options.replace) history.replaceState({ pjax: true }, '', target.href);
    else if (options.push !== false) history.pushState({ pjax: true }, '', target.href);

    window.scrollTo(0, 0);
  }

  document.addEventListener(
    'click',
    (e) => {
      if (e.defaultPrevented || e.button !== 0) return;
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;

      const a = e.target.closest && e.target.closest('a[href]');
      if (!a) return;
      if (a.target && a.target !== '_self') return;
      if (a.hasAttribute('download')) return;
      if (a.hasAttribute('data-bs-toggle')) return;

      const href = a.getAttribute('href');
      if (!href || href.charAt(0) === '#') return;
      if (/^(mailto|tel|javascript):/i.test(href)) return;

      const url = new URL(href, location.href);
      if (!sameOrigin(url.href) || isExcludedPath(url.pathname)) return;

      e.preventDefault();
      go(url.href);
    },
    true
  );

  document.addEventListener(
    'submit',
    (e) => {
      const form = e.target;
      if (!form || form.tagName !== 'FORM') return;
      if ((form.method || 'get').toLowerCase() !== 'get') return;
      if (form.hasAttribute('data-no-pjax') || form.target === '_blank') return;

      const action = form.getAttribute('action') || location.pathname;
      const url = new URL(action, location.href);
      if (!sameOrigin(url.href) || isExcludedPath(url.pathname)) return;

      e.preventDefault();
      const params = new URLSearchParams(new FormData(form));
      url.search = params.toString();
      go(url.href);
    },
    true
  );

  window.addEventListener('popstate', (e) => {
    if (!e.state || !e.state.pjax) return;
    go(location.href, { push: false });
  });

  window.pjaxReload = function () {
    return go(location.href, { push: false, replace: true });
  };

  window.pjaxGo = function (url) {
    return go(url, { push: true });
  };

  if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
  history.replaceState({ pjax: true }, '', location.href);

  window.__pjax = true;
})();