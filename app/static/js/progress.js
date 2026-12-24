// UI-04 job progress (Yunus, WBS-11.1). FR-10–FR-14, FR-45, FR-46.
// Polls GET /api/meetings/{id}/job (JobStatusOut) until the job is completed or failed.
// stage_attempts counts attempts made (at most 4 per stage: first try + 3 retries, CONTRACTS §2.7);
// checkpoints lists the stages whose checkpoint is saved (FR-45).
// Re-submit: POST /api/meetings/{id}/job/resubmit → 202 JobStatusOut (Admin, Member).
// The rules at the top are pure (tested in Node); the page code runs only in a browser.
'use strict';

// What the running stage does, in one sentence (the "now running" card).
const STAGE_SENTENCES = {
  preprocessing: 'Extracting the audio from the recording',
  transcribing: 'Turning speech into text',
  diarizing: 'Telling the speakers apart',
  masking: 'Hiding e-mail addresses, keys and passwords',
  extracting: 'Finding the action items and decisions',
};

function stageSentence(stage) {
  return STAGE_SENTENCES[stage] || stageLabel(stage);
}

// What the next stage will do, as the line under the sentence.
const NEXT_LINES = {
  preprocessing: 'preprocessing extracts the audio from the recording',
  transcribing: 'transcribing turns speech into timestamped text',
  diarizing: 'diarizing tells the speakers apart',
  masking: 'masking removes e-mail addresses, keys and tokens before anything is stored',
  extracting: 'extracting finds the action items and decisions',
};

// jobStages: JobStatusOut.stages (the stages this job runs, in order).
function nextStageLine(jobStages, current) {
  const stages = Array.isArray(jobStages) && jobStages.length ? jobStages : RUNNING_STAGES;
  const at = stages.indexOf(current);
  const next = at < 0 ? undefined : stages[at + 1];
  return next
    ? `Next: ${NEXT_LINES[next] || next}.`
    : 'Next: the transcript and the items are ready for your review.';
}

// "Started just now" for the first minute, then "Running for N min": never seconds, so the text
// changes at most once a minute (İlke's review: a counter ticking every second looks restless).
function runningText(ms) {
  const min = Number.isFinite(ms) ? Math.floor(Math.max(0, ms) / 60000) : 0;
  return min < 1 ? 'Started just now' : `Running for ${min} min`;
}

// How long the current stage has been running, from the job's last update (clock skew → just now).
function runningFor(updatedAtIso, nowMs) {
  return runningText(nowMs - Date.parse(updatedAtIso));
}

// The line under the stages: calm while the polls succeed; the age of the last answer only once
// it is older than two polls (İlke's review on #99), while the page keeps asking again.
const STALE_AFTER_MS = 6000;
function refreshText(ageMs) {
  if (!Number.isFinite(ageMs)) return '';
  if (ageMs <= STALE_AFTER_MS) return 'Status refreshed automatically';
  return `Status refreshed automatically · last update ${Math.round(ageMs / 1000)} s ago, retrying`;
}

// The line that changes in the card while the job runs (not under prefers-reduced-motion).
const ROTATING_LINES = [
  "The meeting was long enough. Waiting for its notes shouldn't be.",
  "We're doing the boring part so you don't have to.",
  "You can leave this page. We'll let you know when it's ready.",
  'AI does the first draft. You get the final say on every item.',
];
const ROTATE_MS = 6000;

function nextLineIndex(i, count) {
  return (i + 1) % count;
}

function initProgress() {
  const $ = (id) => document.getElementById(id);
  const root = $('progress');
  const meetingId = root.dataset.meetingId;
  const POLL_MS = 3000;
  const ORDER = ['queued', ...RUNNING_STAGES, 'completed'];
  const MAX_ATTEMPTS = Number($('attempt-info').dataset.maxAttempts);
  const lessMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  let lastUpdate = null; // null while not polling
  let timer = null;
  let pollSeq = 0; // only the newest poll may write state
  let runningSince = null; // JobStatusOut.updated_at of the running stage
  let lineIndex = 0;
  let meetingTitle = null;
  let lastStatus = null; // the job status of the previous poll, to see the job end

  function setDot(li, state, number) {
    const dot = li.querySelector('[data-dot]');
    const label = li.querySelector('[data-label]');
    dot.className = 'flex h-10 w-10 items-center justify-center rounded-full border-2 font-semibold ';
    label.className = 'mt-2 font-medium ';
    if (state === 'done') {
      dot.className += 'border-brand-700 bg-brand-700 text-white';
      dot.textContent = '✓';
    } else if (state === 'current') {
      dot.className += 'stage-pulse border-brand-700 bg-white text-brand-700';
      dot.textContent = number;
      label.className += 'font-semibold text-brand-700';
    } else if (state === 'failed') {
      dot.className += 'border-red-700 bg-red-700 text-white';
      dot.textContent = '✕';
      label.className += 'text-red-700';
    } else {
      dot.className += 'border-stone-300 text-stone-500';
      dot.textContent = number;
      label.className += 'text-stone-600';
    }
  }

  // A finished stage shows whether its checkpoint was saved. Stages that hold unmasked text
  // (transcribing) save none, so after a restart they run again (CONTRACTS §2.7).
  function renderCheckpoint(li, state, job) {
    const slot = li.querySelector('[data-checkpoint]');
    if (!slot) return;
    const saved = (job.checkpoints || []).includes(li.dataset.stage);
    slot.textContent = state !== 'done' ? '' : saved ? 'checkpoint saved' : 'no checkpoint';
    slot.className = 'text-sm ' + (saved ? 'font-medium text-emerald-800' : 'text-stone-600');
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

  // Writes only when the line changed: #now-line is aria-live, and the poll runs every 3 s.
  function renderLine() {
    const text = `“${ROTATING_LINES[lineIndex]}”`;
    if ($('now-line').textContent === text) return;
    $('now-line').textContent = text;
    $('now-dots').replaceChildren(...ROTATING_LINES.map((_, i) => el('span', {
      class: 'h-1.5 w-1.5 rounded-full ' + (i === lineIndex ? 'bg-brand-700' : 'bg-stone-300'),
    })));
  }

  // Both lines are checked every second but written only when their text changes.
  function setText(id, text) {
    if ($(id).textContent !== text) $(id).textContent = text;
  }

  function showRunningFor() {
    setText('now-running-for', runningSince ? runningFor(runningSince, Date.now()) : '');
  }

  // The one card on top: running stage, queue position, or how the job ended.
  function renderNow(job, attempts) {
    const running = RUNNING_STAGES.includes(job.status);
    $('now-card').hidden = !running;
    runningSince = running ? job.updated_at : null;
    if (running) {
      $('now-sentence').textContent = stageSentence(job.status);
      $('now-attempt').textContent = `attempt ${attempts || 1} of ${MAX_ATTEMPTS}`;
      $('now-next').textContent = nextStageLine(job.stages, job.status);
      showRunningFor();
      renderLine();
    }

    $('queued-panel').hidden = job.status !== 'queued';
    $('queue-position').textContent = Number.isInteger(job.queue_position) ? job.queue_position : '–';

    $('failed-panel').hidden = job.status !== 'failed';
    if (job.status === 'failed') {
      $('failed-title').textContent = job.failed_stage
        ? `Processing stopped at ${job.failed_stage}` : 'Processing stopped';
      const used = attempts > 1 ? ` after ${retries(attempts - 1)}` : '';
      const message = (job.error_message || '').trim();
      const what = message
        ? message.charAt(0).toUpperCase() + message.slice(1) + (/[.!?]$/.test(message) ? '' : '.')
        : (job.failed_stage ? `The ${job.failed_stage} stage failed${used}.` : 'The job failed.');
      $('failed-message').textContent = what
        + ' The upload is kept, so you can try again without uploading.';
    }

    $('completed-panel').hidden = job.status !== 'completed';
    $('completed-title').textContent = (meetingTitle || 'The meeting') + ' is ready';
  }

  function render(job) {
    $('status-chip').replaceChildren(statusChip(job));
    renderStepper(job);

    const percent = job.status === 'failed' ? progressPercent(job.failed_stage, job.stages)
      : progressPercent(job.status, job.stages);
    $('overall-percent').textContent = percent;
    $('overall-progress').style.width = percent + '%';
    $('overall-track').setAttribute('aria-valuenow', String(percent));
    $('overall-progress').classList.toggle('bg-red-700', job.status === 'failed');
    $('overall-progress').classList.toggle('bg-brand-700', job.status !== 'failed');
    $('overall-progress').classList.toggle('progress-stripes', RUNNING_STAGES.includes(job.status));

    const stage = job.status === 'failed' ? job.failed_stage : job.status;
    const attempts = (job.stage_attempts || {})[stage];
    if (RUNNING_STAGES.includes(stage) && attempts) {
      $('attempt-info').replaceChildren('Stage ', el('strong', {}, stage),
        ` · attempt ${attempts} of ${MAX_ATTEMPTS} (${retries(attempts - 1)} used, up to ${retries(MAX_ATTEMPTS - 1)})`);
    } else {
      $('attempt-info').replaceChildren();
    }
    renderNow(job, attempts);
  }

  function showRefreshInfo() {
    setText('refresh-info', lastUpdate === null ? '' : refreshText(Date.now() - lastUpdate));
  }
  setInterval(() => {
    showRefreshInfo();
    showRunningFor();
  }, 1000);

  // The line changes every 6 s while the card is shown, unless less motion is asked for.
  setInterval(() => {
    if ($('now-card').hidden || lessMotion.matches) return;
    lineIndex = nextLineIndex(lineIndex, ROTATING_LINES.length);
    renderLine();
  }, ROTATE_MS);

  function showError(text) {
    $('load-error').textContent = text;
    $('load-error').hidden = !text;
  }

  // The job ended while this page was open: a toast, and a browser notification if allowed.
  // Only while this page or the meeting list is open (they learn it by polling).
  function announceEnd(job) {
    if (lastStatus && isActive(lastStatus) && FINAL_STATUSES.includes(job.status)) {
      const meeting = { id: meetingId, title: meetingTitle || 'The meeting' };
      showToast(toastFor(meeting, job));
      browserNotify(toastFor(meeting, job));
    }
    lastStatus = job.status;
    renderNotify(isActive(job.status));
  }

  function renderNotify(active) {
    const supported = typeof Notification !== 'undefined';
    const state = notifyState(supported ? Notification.permission : 'default', supported);
    $('notify-row').hidden = !active;
    $('notify-me').hidden = !state.button;
    if ($('notify-state').textContent !== state.text) $('notify-state').textContent = state.text;
  }

  $('notify-me').addEventListener('click', async () => {
    try {
      await Notification.requestPermission();
    } catch {
      // Old browsers without the promise form: the state below stays as it was.
    }
    renderNotify(isActive(lastStatus));
    if ($('notify-me').hidden) $('notify-state').focus(); // the button is gone: keep the focus
  });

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
        announceEnd(job);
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
    meetingTitle = m.title;
    $('meeting-title').textContent = m.title;
    $('crumb-title').textContent = m.title;
    $('completed-title').textContent = m.title + ' is ready';
    document.title = m.title + ' · Epilogos';
  }).catch(() => {}).finally(poll);
}

if (typeof document !== 'undefined') initProgress();
