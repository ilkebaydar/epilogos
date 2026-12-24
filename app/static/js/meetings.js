// UI-02 meeting list (Yunus, WBS-11.1). FR-11, FR-14, FR-37, FR-44.
// GET /api/meetings returns what this user may see (owned + shared; Admin: all), with the
// action item and decision counts of each meeting (MeetingOut, CONTRACTS §2.8).
// Queued and failed rows also load GET /api/meetings/{id}/job for the queue position / failed stage.
// While any job is active the list reloads every few seconds.
'use strict';

(function initMeetingList() {
  const $ = (id) => document.getElementById(id);
  const POLL_MS = 5000;
  const TAB_ON = ['border-brand-700', 'text-brand-700'];
  const TAB_OFF = ['border-transparent', 'text-stone-600'];

  let me = null;
  let meetings = [];
  let jobs = new Map();
  let filter = 'all';
  let timer = null;
  let loadSeq = 0; // only the newest load() may write state

  const isOwned = (m) => me && m.owner_email === me.email;
  const matches = (m) => {
    const q = $('search').value.trim().toLowerCase();
    if (q && !m.title.toLowerCase().includes(q)) return false;
    if (filter === 'owned') return isOwned(m);
    if (filter === 'shared') return !isOwned(m);
    return true;
  };

  function showMessage(text) {
    $('list-message').textContent = text;
    $('list-message').hidden = !text;
  }

  async function resubmit(meeting, button) {
    button.disabled = true;
    try {
      const res = await apiFetch(`/api/meetings/${meeting.id}/job/resubmit`, { method: 'POST' });
      if (!res.ok) {
        showMessage('Re-submit failed: ' + await errorMessage(res));
        return;
      }
      await load();
    } catch (err) {
      showMessage(networkError(err));
    } finally {
      button.disabled = false;
    }
  }

  function statusCell(m) {
    const job = jobs.get(m.id) || { status: m.job_status };
    const cell = el('div', { class: 'flex flex-wrap items-center gap-3' }, statusChip(job));
    if (RUNNING_STAGES.includes(job.status)) {
      cell.append(progressBar(progressPercent(job.status, job.stages), 'max-w-[10rem]'));
    }
    if (job.status === 'failed' && me.role !== 'Viewer') {
      const button = el('button', {
        type: 'button',
        class: 'rounded-lg border border-stone-300 px-3 py-1 text-sm font-medium hover:bg-stone-50 disabled:opacity-50',
      }, '↻ Re-submit');
      button.addEventListener('click', (e) => {
        e.stopPropagation();
        resubmit(m, button);
      });
      cell.append(button);
    }
    return cell;
  }

  // Items exist only after extraction, so other jobs show a dash.
  function itemsText(m) {
    if (m.job_status !== 'completed') return '—';
    return `${plural(m.action_item_count ?? 0, 'action item')} · ${plural(m.decision_count ?? 0, 'decision')}`;
  }

  function row(m) {
    const href = m.job_status === 'completed' ? `/meetings/${m.id}` : `/meetings/${m.id}/progress`;
    const owner = isOwned(m)
      ? 'You'
      : el('span', { class: 'flex flex-wrap items-center gap-2' }, m.owner_email,
        me.role === 'Admin' ? null
          : el('span', { class: 'rounded-full bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700' }, 'Shared'));
    const tr = el('tr', { class: 'cursor-pointer hover:bg-stone-50', 'data-meeting-id': m.id },
      el('td', { class: 'px-4 py-4 font-medium' }, el('a', { href, class: 'hover:underline' }, m.title)),
      el('td', { class: 'whitespace-nowrap px-4 py-4' }, formatDate(m.meeting_date)),
      el('td', { class: 'whitespace-nowrap px-4 py-4 text-stone-600' }, formatDateTime(m.uploaded_at)),
      el('td', { class: 'px-4 py-4' }, owner),
      el('td', { class: 'px-4 py-4 text-stone-500' }, itemsText(m)),
      el('td', { class: 'px-4 py-4' }, statusCell(m)));
    tr.addEventListener('click', (e) => {
      if (!e.target.closest('a, button')) window.location.assign(href);
    });
    return tr;
  }

  function render() {
    if (!me) return;
    document.querySelectorAll('[data-filter]').forEach((tab) => {
      const on = tab.dataset.filter === filter;
      tab.setAttribute('aria-selected', String(on));
      tab.classList.remove(...(on ? TAB_OFF : TAB_ON));
      tab.classList.add(...(on ? TAB_ON : TAB_OFF));
    });
    const owned = meetings.filter(isOwned).length;
    document.querySelector('[data-count="all"]').textContent = meetings.length;
    document.querySelector('[data-count="owned"]').textContent = owned;
    document.querySelector('[data-count="shared"]').textContent = meetings.length - owned;

    const shown = meetings.filter(matches);
    $('meetings-rows').replaceChildren(...shown.map(row));
    if (meetings.length === 0) {
      showMessage(me.role === 'Viewer'
        ? 'No meetings have been shared with you yet.'
        : 'No meetings yet. Upload a recording to start.');
    } else {
      showMessage(shown.length ? '' : 'No meetings match this filter.');
    }
    $('list-footer').textContent = meetings.length
      ? `Showing ${shown.length} meeting${shown.length === 1 ? '' : 's'}. Select a completed meeting to open its transcript, or a queued, running or failed meeting to see its progress.`
      : '';
  }

  async function fetchJob(m) {
    const res = await apiFetch(`/api/meetings/${m.id}/job`);
    return res.ok ? [m.id, await res.json()] : null;
  }

  function schedule(active) {
    clearTimeout(timer);
    $('auto-refresh').hidden = !active;
    if (active) timer = setTimeout(load, POLL_MS);
  }

  async function load() {
    const seq = ++loadSeq;
    clearTimeout(timer);
    try {
      const res = await apiFetch('/api/meetings');
      if (seq !== loadSeq) return;
      if (!res.ok) {
        showMessage('The meetings could not be loaded: ' + await errorMessage(res));
      } else {
        const list = await res.json();
        // Queued: its position; running: the stages it runs (progress bar); failed: where.
        const fetched = await Promise.all(list
          .filter((m) => isActive(m.job_status) || m.job_status === 'failed')
          .map((m) => fetchJob(m).catch(() => null)));
        if (seq !== loadSeq) return;
        meetings = list.sort((a, b) => String(b.uploaded_at).localeCompare(String(a.uploaded_at)));
        jobs = new Map(fetched.filter(Boolean).filter(([id, j]) => {
          const m = meetings.find((x) => x.id === id);
          return m && j.status === m.job_status;
        }));
        render();
      }
    } catch (err) {
      if (seq !== loadSeq) return;
      const text = networkError(err);
      if (text) showMessage('The meetings could not be loaded. ' + text);
    }
    // Keep polling while jobs run, also after a failed request (the next one may work).
    schedule(meetings.some((m) => isActive(m.job_status)));
  }

  document.querySelectorAll('[data-filter]').forEach((tab) => tab.addEventListener('click', () => {
    filter = tab.dataset.filter;
    render();
  }));
  $('search').addEventListener('input', render);

  getCurrentUser().then((user) => {
    me = user;
    if (me.role === 'Admin') {
      $('list-subtitle').textContent = 'All meetings (you are an Admin).';
      // An Admin's list holds every meeting, not only the ones shared with them.
      $('shared-label').textContent = 'Other users';
    }
    load();
  }).catch((err) => {
    const text = networkError(err);
    if (text) showMessage(text);
  });
})();
