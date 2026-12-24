// Small UI helpers shared by the pages (Yunus, WBS-11.1). Load after api.js.
//
//   el('a', { href: '/', class: 'text-sm' }, 'Meetings')   // builds DOM; text is never parsed as HTML
//   statusChip(job)                                        // chip for a job status (UI-02, UI-04)
//   getMeeting(id)                                         // cached GET /api/meetings/{id}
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

const CHIP = 'inline-flex items-center gap-1 rounded-full px-3 py-1 text-sm font-medium';

// job: {status, queue_position?, failed_stage?} (JobStatusOut or just a status).
function statusChip(job) {
  const status = job.status;
  if (status === 'completed') return el('span', { class: CHIP + ' bg-emerald-50 text-emerald-700' }, '✓ Completed');
  if (status === 'failed') {
    const where = job.failed_stage ? ' at ' + job.failed_stage : '';
    return el('span', { class: CHIP + ' bg-rose-50 text-rose-700' }, '✕ Failed' + where);
  }
  if (status === 'queued') {
    const pos = Number.isInteger(job.queue_position) ? ' · position ' + job.queue_position : '';
    return el('span', { class: CHIP + ' bg-slate-100 text-slate-700' }, '⏳ Queued' + pos);
  }
  return el('span', { class: CHIP + ' bg-sky-50 text-sky-700' }, '⟳ ' + stageLabel(status));
}

function progressBar(percent, extraClass = '') {
  return el('div', { class: 'h-2 w-full rounded-full bg-slate-200 ' + extraClass },
    el('div', { class: 'h-2 rounded-full bg-indigo-600', style: 'width:' + percent + '%' }));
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
