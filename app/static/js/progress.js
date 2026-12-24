// UI-04 job progress (Yunus, WBS-11.1). FR-10–FR-14, FR-45, FR-46.
// Polls GET /api/meetings/{id}/job (JobStatusOut) until the job is completed or failed.
// stage_attempts counts attempts made (at most 4 per stage: first try + 3 retries, CONTRACTS §2.7);
// checkpoints lists the stages whose checkpoint is saved (FR-45).
// Re-submit: POST /api/meetings/{id}/job/resubmit → 202 JobStatusOut (Admin, Member).
'use strict';

(function initProgress() {
  const $ = (id) => document.getElementById(id);
  const root = $('progress');
  const meetingId = root.dataset.meetingId;
  const POLL_MS = 3000;
  const ORDER = ['queued', ...RUNNING_STAGES, 'completed'];
  const MAX_ATTEMPTS = Number($('attempt-info').dataset.maxAttempts);

  let lastUpdate = null; // null while not polling
  let timer = null;
  let pollSeq = 0; // only the newest poll may write state

  function setDot(li, state, number) {
    const dot = li.querySelector('[data-dot]');
    const label = li.querySelector('[data-label]');
    dot.className = 'flex h-10 w-10 items-center justify-center rounded-full border-2 font-semibold ';
    label.className = 'mt-2 font-medium ';
    if (state === 'done') {
      dot.className += 'border-indigo-600 bg-indigo-600 text-white';
      dot.textContent = '✓';
    } else if (state === 'current') {
      dot.className += 'border-indigo-600 bg-white text-indigo-700 ring-4 ring-indigo-100';
      dot.textContent = number;
      label.className += 'text-indigo-700';
    } else if (state === 'failed') {
      dot.className += 'border-rose-600 bg-rose-600 text-white';
      dot.textContent = '✕';
      label.className += 'text-rose-700';
    } else {
      dot.className += 'border-slate-300 text-slate-400';
      dot.textContent = number;
      label.className += 'text-slate-500';
    }
  }

  // A finished stage shows whether its checkpoint was saved. Stages that hold unmasked text
  // (transcribing) save none, so after a restart they run again (CONTRACTS §2.7).
  function renderCheckpoint(li, state, job) {
    const slot = li.querySelector('[data-checkpoint]');
    if (!slot) return;
    const saved = (job.checkpoints || []).includes(li.dataset.stage);
    slot.textContent = state !== 'done' ? '' : saved ? 'checkpoint saved' : 'no checkpoint';
    slot.className = 'text-sm ' + (saved ? 'font-medium text-emerald-700' : 'text-slate-500');
  }

  const retries = (n) => `${n} ${n === 1 ? 'retry' : 'retries'}`;

  function renderStepper(job) {
    // A failed job stops at its failed stage; otherwise at its status.
    const at = job.status === 'failed' ? job.failed_stage : job.status;
    const atIndex = ORDER.indexOf(at);
    let number = 0;
    document.querySelectorAll('#stepper [data-stage]').forEach((li) => {
      const stage = li.dataset.stage;
      // A stage this job does not run (diarizing in cloud mode without remote speakers).
      const skipped = RUNNING_STAGES.includes(stage) && Array.isArray(job.stages)
        && !job.stages.includes(stage);
      li.hidden = skipped;
      if (skipped) return;
      number += 1;
      const i = ORDER.indexOf(stage);
      let state = 'todo';
      let note = '';
      if (job.status === 'completed' || i < atIndex) {
        state = 'done';
      } else if (i === atIndex) {
        state = job.status === 'failed' ? 'failed' : 'current';
        note = job.status === 'failed' ? 'failed' : stage === 'queued' ? 'waiting' : 'running';
      }
      setDot(li, state, number);
      li.querySelector('[data-note]').textContent = note;
      renderCheckpoint(li, state, job);
    });
  }

  function render(job) {
    $('status-chip').replaceChildren(statusChip(job));
    renderStepper(job);

    const percent = job.status === 'failed' ? progressPercent(job.failed_stage, job.stages)
      : progressPercent(job.status, job.stages);
    $('overall-percent').textContent = percent;
    $('overall-progress').style.width = percent + '%';
    $('overall-track').setAttribute('aria-valuenow', String(percent));
    $('overall-progress').classList.toggle('bg-rose-500', job.status === 'failed');

    const stage = job.status === 'failed' ? job.failed_stage : job.status;
    const attempts = (job.stage_attempts || {})[stage];
    if (RUNNING_STAGES.includes(stage) && attempts) {
      $('attempt-info').replaceChildren('Stage ', el('strong', {}, stage),
        ` · attempt ${attempts} of ${MAX_ATTEMPTS} (${retries(attempts - 1)} used, up to ${retries(MAX_ATTEMPTS - 1)})`);
    } else {
      $('attempt-info').replaceChildren();
    }

    $('queued-panel').hidden = job.status !== 'queued';
    $('queue-position').textContent = Number.isInteger(job.queue_position) ? job.queue_position : '–';

    $('failed-panel').hidden = job.status !== 'failed';
    if (job.status === 'failed') {
      const used = attempts > 1 ? ` after ${retries(attempts - 1)}` : '';
      const where = job.failed_stage ? `The ${job.failed_stage} stage failed${used}` : 'The job failed';
      $('failed-message').textContent = '⚠ ' + where + (job.error_message ? ': ' + job.error_message : '.');
    }
    $('completed-panel').hidden = job.status !== 'completed';
  }

  function showRefreshInfo() {
    if (lastUpdate === null) {
      $('refresh-info').textContent = '';
      return;
    }
    const s = Math.round((Date.now() - lastUpdate) / 1000);
    $('refresh-info').textContent = `Status refreshed automatically · last update ${s} s ago`;
  }
  setInterval(showRefreshInfo, 1000);

  function showError(text) {
    $('load-error').textContent = text;
    $('load-error').hidden = !text;
  }

  function stopPolling() {
    clearTimeout(timer);
    lastUpdate = null;
    showRefreshInfo();
  }

  async function poll() {
    const seq = ++pollSeq;
    clearTimeout(timer);
    let again = true;
    try {
      const res = await apiFetch(`/api/meetings/${meetingId}/job`);
      if (seq !== pollSeq) return;
      if (!res.ok) {
        showError('The job status could not be loaded: ' + await errorMessage(res));
        // No access or no such meeting: asking again will not help.
        again = res.status !== 403 && res.status !== 404;
      } else {
        showError('');
        const job = await res.json();
        if (seq !== pollSeq) return;
        lastUpdate = Date.now();
        render(job);
        again = isActive(job.status);
      }
    } catch (err) {
      if (seq !== pollSeq) return;
      if (err.message === 'Not logged in') return;
      // Network error: try again on the next tick.
    }
    if (again) {
      clearTimeout(timer);
      timer = setTimeout(poll, POLL_MS);
      showRefreshInfo();
    } else {
      stopPolling();
    }
  }

  $('resubmit').addEventListener('click', async () => {
    $('resubmit').disabled = true;
    pollSeq += 1; // drop any poll answer that is still on its way
    clearTimeout(timer);
    try {
      const res = await apiFetch(`/api/meetings/${meetingId}/job/resubmit`, { method: 'POST' });
      if (!res.ok) {
        $('failed-message').textContent = '⚠ Re-submit failed: ' + await errorMessage(res);
        return;
      }
      render(await res.json());
      poll();
    } catch (err) {
      const text = networkError(err);
      if (text) $('failed-message').textContent = '⚠ ' + text;
    } finally {
      $('resubmit').disabled = false;
    }
  });

  getMeeting(meetingId).then((m) => {
    $('meeting-title').textContent = m.title;
    $('crumb-title').textContent = m.title;
    document.title = m.title + ' · Epilogos';
  }).catch(() => {}).finally(poll);
})();
