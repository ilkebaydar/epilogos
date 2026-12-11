// Meeting page (UI-05): tab switching between transcript and review (Yunus).
'use strict';

(function initTabs() {
  const ON = ['border-indigo-600', 'text-indigo-700'];
  const OFF = ['border-transparent', 'text-slate-600'];
  const tabs = document.querySelectorAll('[role="tab"][data-tab]');
  function show(name) {
    tabs.forEach((tab) => {
      const active = tab.dataset.tab === name;
      tab.setAttribute('aria-selected', String(active));
      tab.classList.remove(...(active ? OFF : ON));
      tab.classList.add(...(active ? ON : OFF));
      document.getElementById(tab.dataset.tab + '-tab').hidden = !active;
    });
  }
  tabs.forEach((tab) => tab.addEventListener('click', () => show(tab.dataset.tab)));
  show(window.location.hash === '#review' ? 'review' : 'transcript');
})();
