// Small UI helpers shared by the pages (Yunus, WBS-11.1). Load after api.js.
//
//   el('a', { href: '/', class: 'text-sm' }, 'Meetings')   // builds DOM; text is never parsed as HTML
//   statusChip(job)                                        // chip for a job status (UI-02, UI-04)
//   getMeeting(id)                                         // cached GET /api/meetings/{id}
//   showToast(toastFor(meeting, job)); browserNotify(...)   // a job ended (WBS-11.1 part C)
'use strict';

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key.startsWith('on') && typeof value === 'function') {
      node.addEventListener(key.slice(2), value);
    } else node.setAttribute(key, value === true ? '' : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

// Job statuses from CONTRACTS §1, in pipeline order.
const RUNNING_STAGES = ['preprocessing', 'transcribing', 'diarizing', 'masking', 'extracting'];
const FINAL_STATUSES = ['completed', 'failed'];

function stageLabel(stage) {
  return stage ? stage.charAt(0).toUpperCase() + stage.slice(1) : '';
}

function isActive(status) {
  return !FINAL_STATUSES.includes(status);
}

// Rough overall progress for a running job: the stage's position among the stages this job runs
// (JobStatusOut.stages: cloud mode diarizes only with remote speakers). Without that list, e.g.
// when only a bare status is known, all five stages are counted.
function progressPercent(status, jobStages) {
  if (status === 'completed') return 100;
  const stages = Array.isArray(jobStages) && jobStages.length ? jobStages : RUNNING_STAGES;
  const i = stages.indexOf(status);
  return i < 0 ? 0 : Math.round(((i + 0.5) / stages.length) * 100);
}

const CHIP = 'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1 text-sm font-semibold';

// Colors and mark of a status chip. Failed is red with a cross, so it never reads as the brand
// crimson; a running stage gets a dot, completed a check, queued no mark.
function chipStyle(status) {
  if (status === 'completed') return { class: CHIP + ' bg-emerald-50 text-emerald-800', mark: 'check' };
  if (status === 'failed') return { class: CHIP + ' bg-red-50 text-red-700', mark: 'cross' };
  if (status === 'queued') return { class: CHIP + ' bg-stone-100 text-stone-700', mark: null };
  return { class: CHIP + ' bg-blue-50 text-blue-700', mark: 'dot' };
}

const CHIP_MARKS = {
  check: () => el('span', { 'aria-hidden': 'true' }, '✓'),
  cross: () => el('span', { 'aria-hidden': 'true' }, '✕'),
  dot: () => el('span', { class: 'h-[7px] w-[7px] rounded-full bg-current', 'aria-hidden': 'true' }),
};

// job: {status, queue_position?, failed_stage?} (JobStatusOut or just a status).
function statusChip(job) {
  const status = job.status;
  let text = stageLabel(status);
  if (status === 'failed' && job.failed_stage) text += ' · ' + job.failed_stage;
  if (status === 'queued' && Number.isInteger(job.queue_position)) {
    text += ' · position ' + job.queue_position;
  }
  const style = chipStyle(status);
  return el('span', { class: style.class }, style.mark ? CHIP_MARKS[style.mark]() : null, text);
}

// Several files dropped at once: only the last one is kept (one recording per upload).
function droppedFilesNote(count) {
  if (count <= 1) return '';
  return `One recording at a time. You dropped ${count} files, so we kept the last one. `
    + 'Upload the others one by one.';
}

function progressBar(percent, extraClass = '') {
  return el('div', { class: 'h-2 w-full rounded-full bg-[#F0EAE8] ' + extraClass },
    el('div', { class: 'h-2 rounded-full bg-brand-700', style: 'width:' + percent + '%' }));
}

function formatDate(iso) {
  return iso ? String(iso).slice(0, 10) : '—';
}

// "1 decision", "3 decisions"
function plural(n, word) {
  return `${n} ${word}${n === 1 ? '' : 's'}`;
}

function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// Error text for a failed response: FastAPI's {"detail": "..."} or a status line.
async function errorMessage(res) {
  try {
    const body = await res.json();
    if (typeof body.detail === 'string') return body.detail;
    if (Array.isArray(body.detail) && body.detail[0]?.msg) return body.detail[0].msg;
  } catch {
    // not JSON
  }
  return 'Request failed (HTTP ' + res.status + ').';
}

const meetingPromises = new Map();

function getMeeting(id) {
  if (!meetingPromises.has(id)) {
    const p = apiFetch('/api/meetings/' + encodeURIComponent(id)).then(async (res) => {
      if (!res.ok) throw new Error(await errorMessage(res));
      return res.json();
    });
    p.catch(() => meetingPromises.delete(id));
    meetingPromises.set(id, p);
  }
  return meetingPromises.get(id);
}

// Can this user manage (share, delete) the meeting? Owner or Admin (FR-41–FR-43). A Viewer never
// sees these controls, even for a meeting they uploaded before being made a Viewer; the API decides.
function canManage(user, meeting) {
  if (!user || user.role === 'Viewer') return false;
  return user.role === 'Admin' || Boolean(meeting && user.email === meeting.owner_email);
}

// User-facing text for a rejected apiFetch (network error). '' when apiFetch already redirected.
function networkError(err) {
  return err && err.message === 'Not logged in' ? '' : 'The server could not be reached. Please try again.';
}

// --- job ended: toast and browser notification (WBS-11.1 part C) ------------------------------
// Both work only while the meeting list or that meeting's progress page is open: those two pages
// learn about the job by polling.

// The meetings whose job was running at the last load (`before`: {id: status}) and has now ended.
// Nothing on the first load (`before` is null), so old results are not announced.
function endedJobs(before, meetings) {
  if (!before) return [];
  return meetings.filter((m) => m.id in before && isActive(before[m.id])
    && FINAL_STATUSES.includes(m.job_status));
}

// Title, text and link of the toast for a meeting whose job ended.
function toastFor(meeting, job) {
  if (job.status === 'completed') {
    return {
      kind: 'ok',
      title: `${meeting.title} is ready`,
      text: 'Processing finished. The transcript and the items are waiting for your review.',
      href: `/meetings/${meeting.id}`,
      linkText: 'Open meeting',
    };
  }
  return {
    kind: 'fail',
    title: `${meeting.title} failed`,
    text: job.failed_stage ? `Processing stopped at ${job.failed_stage}.` : 'Processing stopped.',
    href: `/meetings/${meeting.id}/progress`,
    linkText: 'See what happened',
  };
}

const TOAST_ICONS = {
  ok: ['bg-[#2E5E3F]', 'M5 12l5 5 9-10'],
  fail: ['bg-red-700', 'M6 6l12 12M18 6L6 18'],
};

// The corner the toasts appear in; made when the page loads, so it is there before any toast.
function ensureToastRegion() {
  let region = document.getElementById('toast-region');
  if (!region) {
    region = el('div', {
      id: 'toast-region',
      class: 'fixed bottom-4 right-4 z-50 flex max-h-[calc(100vh-2rem)] w-[min(380px,calc(100vw-2rem))] flex-col gap-3 overflow-y-auto',
    });
    document.body.append(region);
  }
  return region;
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensureToastRegion);
  else ensureToastRegion();
}

// Bottom-right notice with a link and a close button; stays until closed or the page changes.
// The empty status box goes into the page first and gets its text a moment later: screen readers
// announce text that appears in a live region, not a region that arrives with its text.
function showToast(t) {
  const region = ensureToastRegion();
  const [iconBg, path] = TOAST_ICONS[t.kind] || TOAST_ICONS.ok;
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('class', 'h-4 w-4');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '3');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  const line = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  line.setAttribute('d', path);
  svg.append(line);
  const close = el('button', {
    type: 'button', 'aria-label': 'Close',
    class: '-mt-1 text-xl leading-none text-stone-300 hover:text-white',
  }, el('span', { 'aria-hidden': 'true' }, '×'));
  const toast = el('div', {
    role: 'status',
    class: 'flex items-start gap-3.5 rounded-[14px] bg-ink px-[18px] py-4 text-[#F4EEEC] shadow-2xl',
  });
  const content = [el('span', {
    'aria-hidden': 'true',
    class: `flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] text-white ${iconBg}`,
  }, svg),
  el('div', { class: 'flex min-w-0 flex-1 flex-col gap-0.5' },
    el('strong', { class: 'break-words font-semibold text-white' }, t.title),
    el('span', { class: 'break-words text-sm text-stone-300' }, t.text),
    el('a', { href: t.href, class: 'mt-1.5 text-sm font-semibold text-[#F3C9D1] underline hover:text-white' }, t.linkText)),
  close];
  close.addEventListener('click', () => {
    // Keep the keyboard focus on the page: the next toast, else the main content.
    const next = toast.nextElementSibling || toast.previousElementSibling;
    toast.remove();
    const main = document.querySelector('main');
    if (next) next.querySelector('button')?.focus();
    else if (main) {
      main.tabIndex = -1;
      main.focus({ preventScroll: true });
    }
  });
  region.append(toast);
  setTimeout(() => toast.append(...content), 100);
  return toast;
}

// The same message as a browser notification, once the user allowed it (progress page button).
function browserNotify(t) {
  const allowed = typeof Notification !== 'undefined' && Notification.permission === 'granted';
  if (!allowed) return;
  try {
    const n = new Notification(t.title, { body: t.text, tag: t.href });
    n.onclick = () => {
      window.focus();
      window.location.assign(t.href);
      n.close();
    };
  } catch {
    // Some browsers allow notifications only from a service worker; the toast is enough then.
  }
}

// What the progress page shows for the browser's notification permission.
function notifyState(permission, supported) {
  if (!supported) return { button: false, text: 'This browser cannot show notifications.' };
  if (permission === 'granted') {
    return {
      button: false,
      text: 'Notifications are on. You get one when this job ends, while the meeting list or '
        + "this meeting's progress page is open.",
    };
  }
  if (permission === 'denied') {
    return { button: false, text: 'Notifications are blocked for this site in the browser settings.' };
  }
  return { button: true, text: '' };
}

// --- "needs review" in the meeting list (WBS-11.1 part C) -----------------------------------

// Only completed meetings with action items can have items waiting for review.
function needsItemsCheck(m) {
  return m.job_status === 'completed' && (m.action_item_count ?? 0) > 0;
}

function pendingCount(items) {
  return items.filter((item) => item.state === 'pending').length;
}

function reviewSummary(n) {
  if (!n) return '';
  return n === 1
    ? '1 meeting has items waiting for your review.'
    : `${n} meetings have items waiting for your review.`;
}

const ITEMS_TIMEOUT_MS = 10000; // one GET /items attempt is aborted after this
const ITEMS_RETRY_MS = [1000, 2000, 4000]; // waits before the 1st, 2nd and 3rd retry

// The number of pending items of one meeting. fetchItems(signal) does the GET /items request.
// A network error, a timeout or a server error is retried after longer and longer waits, at most
// ITEMS_RETRY_MS.length times. Resolves to {count}, or {failed: true} once the retries are used
// up. No access or gone (403/404) count as 0 and are not retried, nor is any other 4xx.
async function loadPendingCount(fetchItems, opts = {}) {
  const timeoutMs = opts.timeoutMs ?? ITEMS_TIMEOUT_MS;
  const sleep = opts.sleep || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  for (let attempt = 0; ; attempt += 1) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await fetchItems(ctrl.signal);
      if (res.ok) return { count: pendingCount(await res.json()) };
      if (res.status === 403 || res.status === 404) return { count: 0 };
      if (res.status < 500 && res.status !== 408 && res.status !== 429) return { failed: true };
    } catch (err) {
      if (err && err.message === 'Not logged in') throw err; // apiFetch went to the login page
    } finally {
      clearTimeout(timer);
    }
    if (attempt >= ITEMS_RETRY_MS.length) return { failed: true };
    await sleep(ITEMS_RETRY_MS[attempt]);
  }
}

function itemsError(n) {
  if (!n) return '';
  return `The review marks of ${n === 1 ? '1 meeting' : `${n} meetings`} could not be loaded. `
    + 'Reload the page to try again.';
}
