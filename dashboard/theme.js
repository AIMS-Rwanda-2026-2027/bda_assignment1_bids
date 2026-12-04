'use strict';

(() => {
  const storageKey = 'group7-tender-theme';
  const preference = matchMedia('(prefers-color-scheme: dark)');
  let chosen;
  try {
    chosen = localStorage.getItem(storageKey);
  } catch {
    // The dashboard can also be opened from a file or a private browser session.
  }
  const update = () => {
    const dark = chosen === 'dark' || (chosen !== 'light' && preference.matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.querySelector('meta[name="theme-color"]').content = dark ? '#101915' : '#f2f5ef';
    const toggle = document.getElementById('theme-toggle');
    if (!toggle) return;
    toggle.setAttribute('aria-pressed', String(dark));
    toggle.title = dark ? 'Switch to light theme' : 'Switch to dark theme';
    toggle.firstElementChild.textContent = dark ? '☀' : '☾';
  };
  update();
  preference.addEventListener('change', update);
  document.addEventListener('DOMContentLoaded', update, {once: true});
  document.addEventListener('click', (event) => {
    if (!event.target.closest('#theme-toggle')) return;
    chosen = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    try {
      localStorage.setItem(storageKey, chosen);
    } catch {
      // The selected theme already applies to the current view.
    }
    update();
  });
})();
