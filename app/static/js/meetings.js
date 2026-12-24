// UI-02 meeting list (Yunus, WBS-11.1). FR-11, FR-14, FR-37, FR-44.
// GET /api/meetings returns what this user may see (owned + shared; Admin: all), with the
// action item and decision counts of each meeting (MeetingOut, CONTRACTS §2.8).
// Queued and failed rows also load GET /api/meetings/{id}/job for the queue position / failed stage.
// While any job is active the list reloads every few seconds.
// WBS-11.1 part C: when a job ends while the list is open, a toast (and a browser notification, if
// allowed) links to the meeting. Completed meetings with action items load
// GET /api/meetings/{id}/items once per page load, to mark those with pending items ("needs review").
// A pending_count in MeetingOut would replace these requests later.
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
  let lastStatuses = null; // {id: job_status} of the last load, to see which jobs just ended
  let pending = new Map(); // meeting id -> number of pending action items
  const pendingCache = new Map(); // meeting id -> Promise of that number (once per page load)

  const isOwned = (m) => me && m.owner_email === me.email;
  const toReview = (m) => pending.get(m.id) || 0;
  const matches = (m) => {
    const q = $('search').value.trim().toLowerCase();
    if (q && !m.title.toLowerCase().includes(q)) return false;
    if (filter === 'owned') return isOwned(m);
    if (filter === 'shared') return !isOwned(m);
    if (filter === 'review') return toReview(m) > 0;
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
    const open = toReview(m); // pending action items: the row is marked "needs review"
    const owner = isOwned(m)
      ? 'You'
      : el('span', { class: 'flex flex-wrap items-center gap-2' }, m.owner_email,
        me.role === 'Admin' ? null
          : el('span', { class: 'rounded-full bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700' }, 'Shared'));
    const title = el('a', {
      href, class: 'inline-flex items-center gap-2.5 hover:underline' + (open ? ' font-bold' : ''),
    },
    open ? el('span', { 'aria-hidden': 'true', class: 'h-[9px] w-[9px] shrink-0 rounded-full bg-[#D92D4A]' }) : null,
    m.title,
    open ? el('span', { class: 'sr-only' }, ' (needs review)') : null);
    const items = el('td', { class: 'px-4 py-4 ' + (open ? 'text-ink' : 'text-stone-500') }, itemsText(m),
      open ? el('span', {
        class: 'ml-1.5 inline-flex h-[22px] items-center whitespace-nowrap rounded-full bg-brand-700 px-2.5 text-xs font-semibold text-white',
      }, `${open} to review`) : null);
    const tr = el('tr', {
      class: 'cursor-pointer ' + (open ? 'bg-[#FDF5F7] hover:bg-brand-50' : 'hover:bg-stone-50'),
      'data-meeting-id': m.id,
      'data-needs-review': open ? 'true' : null,
    },
      el('td', { class: 'px-4 py-4 font-medium' }, title),
      el('td', { class: 'whitespace-nowrap px-4 py-4' }, formatDate(m.meeting_date)),
      el('td', { class: 'whitespace-nowrap px-4 py-4 text-stone-600' }, formatDateTime(m.uploaded_at)),
      el('td', { class: 'px-4 py-4' }, owner),
      items,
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
    const needing = meetings.filter((m) => toReview(m) > 0).length;
    const badge = document.querySelector('[data-count="review"]');
    badge.textContent = needing;
    badge.classList.toggle('bg-[#D92D4A]', needing > 0);
    badge.classList.toggle('text-white', needing > 0);
    badge.classList.toggle('bg-stone-100', !needing);
    badge.classList.toggle('text-stone-700', !needing);
    $('review-summary').textContent = reviewSummary(needing);
    $('review-summary').hidden = !needing;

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

  // Pending action items of each completed meeting with items, loaded once per page load and in
  // parallel. Viewers cannot approve or reject, so their list has no "needs review".
  async function loadPending(list) {
    if (me.role === 'Viewer') return new Map();
    const wanted = list.filter((m) => needsItemsCheck(m));
    const counts = await Promise.all(wanted.map((m) => {
      if (!pendingCache.has(m.id)) {
        pendingCache.set(m.id, apiFetch(`/api/meetings/${m.id}/items`)
          .then((res) => {
            if (res.ok) return res.json().then((items) => pendingCount(items));
            // No access or gone: keep the answer; a server error: try again on the next load.
            if (res.status !== 403 && res.status !== 404) pendingCache.delete(m.id);
            return null;
          })
          .catch(() => {
            pendingCache.delete(m.id); // network error: try again on the next load
            return null;
          }));
      }
      return pendingCache.get(m.id);
    }));
    return new Map(wanted.map((m, i) => [m.id, counts[i] || 0]));
  }

  // Jobs that ended since the last load: a toast, and a browser notification if allowed.
  function announceEnded(list) {
    for (const m of endedJobs(lastStatuses, list)) {
      const job = jobs.get(m.id) || { status: m.job_status };
      showToast(toastFor(m, job));
      browserNotify(toastFor(m, job));
    }
    lastStatuses = Object.fromEntries(list.map((m) => [m.id, m.job_status]));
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
        announceEnded(meetings);
        render();
        // The "needs review" marks follow without holding up the list.
        const counts = await loadPending(meetings);
        if (seq !== loadSeq) return;
        pending = counts;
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
