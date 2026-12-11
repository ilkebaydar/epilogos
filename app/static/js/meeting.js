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

(function initHeader() {
  const root = document.getElementById('meeting');
  getMeeting(root.dataset.meetingId).then((m) => {
    document.getElementById('meeting-title').textContent = m.title;
    document.getElementById('crumb-title').textContent = m.title;
    document.getElementById('status-chip').replaceChildren(statusChip({ status: m.job_status }));
    document.title = m.title + ' · Epilogos';
  }).catch((err) => {
    const box = document.getElementById('meeting-error');
    box.textContent = 'The meeting could not be loaded: ' + err.message;
    box.hidden = false;
  });
})();
