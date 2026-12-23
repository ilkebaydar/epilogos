// UI-05 transcript and playback tab (Yunus, WBS-11.2). FR-19, FR-38–FR-40, NFR-09.
// GET /api/meetings/{id}/transcript → [SegmentOut], PATCH /api/meetings/{id}/speakers/{speaker_id}
// {display_name} → SpeakerOut, GET /api/meetings/{id}/media (HTTP 206; the player sends the
// login cookie). The meeting header (GET /api/meetings/{id}) tells the job status and whether
// the recording still exists. The API decides about roles; this is only the UI.
'use strict';

// --- Rules without DOM access (tests/unit/test_transcript_page.py runs them in Node) ---------

// The placeholders of masking.py (CONTRACTS §2.2), shown as chips (UI-05 note 5).
const MASK_PATTERN = /\[(?:e-mail|API key|token|password) masked\]/g;

// 760000 → "12:40", 3725000 → "1:02:05"
function formatTime(ms) {
  const total = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

// Index of the segment playing at `ms` (start ≤ ms < end), or -1 in a pause between segments.
// Segments come ordered by start time, so a binary search finds the last one that has started
// (FR-40). When that one has already ended, an earlier, longer segment may still be playing
// (two speakers at once), so the search looks back for one that covers `ms`.
function activeIndex(segments, ms) {
  let lo = 0;
  let hi = segments.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (segments[mid].start_ms <= ms) {
      found = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  for (let i = found; i >= 0; i -= 1) {
    if (ms < segments[i].end_ms) return i;
  }
  return -1;
}

// FR-39: selecting a line plays from its start.
function seekSeconds(segment) {
  return segment.start_ms / 1000;
}

// "Mail [e-mail masked]." → text and chip parts, in order.
function textParts(text) {
  const parts = [];
  let last = 0;
  for (const match of String(text).matchAll(MASK_PATTERN)) {
    if (match.index > last) parts.push({ text: text.slice(last, match.index), masked: false });
    parts.push({ text: match[0], masked: true });
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push({ text: text.slice(last), masked: false });
  return parts;
}

// The speakers of the transcript, once each, in order of first appearance.
function speakerList(segments) {
  const seen = new Map();
  for (const s of segments) {
    if (s.speaker_id && !seen.has(s.speaker_id)) seen.set(s.speaker_id, { id: s.speaker_id, name: s.speaker_name });
  }
  return [...seen.values()];
}

// FR-19, UI-05 note 2: Admins and Members rename (a Viewer never does, FR-05), and only when the
// transcript has speakers: local mode, or cloud mode with remote speakers (otherwise none, FR-18).
function canRename(role, segments) {
  return (role === 'Admin' || role === 'Member') && speakerList(segments || []).length > 0;
}

// FR-38, AC-34: after the recording is deleted the transcript stays, the player does not.
function recordingNotice(meeting) {
  if (meeting && meeting.has_recording === false) {
    return 'The recording was deleted, so playback is no longer available. The transcript stays readable.';
  }
  return null;
}

// Why the transcript area is empty: "ready" | "empty" | "processing" | "failed" | "unknown"
// (the meeting header could not be loaded, so the job status is not known).
function transcriptState(jobStatus, segmentCount) {
  if (segmentCount > 0) return 'ready';
  if (!jobStatus) return 'unknown';
  if (jobStatus === 'completed') return 'empty';
  if (jobStatus === 'failed') return 'failed';
  return 'processing';
}

// What the tab sets up from the meeting header (null when it could not be loaded) and the user.
// Without the header the player is still tried (its error notice covers a missing recording),
// but nothing is claimed about the job. Renaming depends on the role and the transcript only.
function pageSetup(meeting, user) {
  const notice = recordingNotice(meeting);
  return {
    player: !notice,
    notice,
    warning: meeting ? null : 'The meeting details could not be loaded. Reload the page to try again.',
    jobStatus: meeting ? meeting.job_status : null,
    role: user ? user.role : null,
  };
}

// A media error worth one retry: 2 (network) or 4 (source not supported). An expired session
// makes /media answer 401, which the browser reports as one of these; after a refresh the same
// URL plays again. One retry per error, so a file the browser really cannot play (some MKV)
// still ends in the notice instead of a loop.
function playbackRetry(code, retried) {
  return !retried && (code === 2 || code === 4);
}

// −10 / +10 buttons: stay between 0 and the end of the recording.
function skipTo(now, delta, duration) {
  const t = Math.max(0, now + delta);
  return Number.isFinite(duration) ? Math.min(t, duration) : t;
}

const SPEAKER_COLORS = [
  ['text-indigo-700', 'bg-indigo-500'], ['text-sky-700', 'bg-sky-500'],
  ['text-amber-700', 'bg-amber-500'], ['text-emerald-700', 'bg-emerald-500'],
  ['text-rose-700', 'bg-rose-500'], ['text-violet-700', 'bg-violet-500'],
];

function speakerColor(index) {
  return SPEAKER_COLORS[index % SPEAKER_COLORS.length];
}

const TRANSCRIPT_MESSAGES = {
  empty: 'This meeting has no transcript: no speech was found in the recording.',
  processing: 'The transcript appears here when processing has finished.',
  failed: 'Processing failed before the transcript was ready.',
  unknown: 'No transcript lines to show.',
};

// --- Page ---------------------------------------------------------------------------------------

function initTranscript() {
  const $ = (id) => document.getElementById(id);
  const meetingId = $('meeting').dataset.meetingId;
  const base = '/api/meetings/' + encodeURIComponent(meetingId);
  const ACTIVE = ['bg-indigo-50', 'ring-1', 'ring-indigo-200'];

  let segments = [];
  let colors = new Map(); // speaker id → [text class, dot class]
  let role = null; // the user's role: renaming needs Admin or Member (and speakers)
  let player = null;
  let current = -1;
  let jobStatus = null;

  async function getJson(path) {
    const res = await apiFetch(path);
    if (!res.ok) throw new Error(await errorMessage(res));
    return res.json();
  }

  function showNotice(text) {
    const box = $('player-notice');
    box.textContent = text;
    box.hidden = false;
  }

  // --- player (FR-38, FR-39) ---
  function buildPlayer() {
    const video = el('video', {
      controls: true, preload: 'metadata', playsinline: true,
      class: 'w-full rounded-xl bg-slate-900', src: base + '/media',
      'aria-label': 'Meeting recording',
    });
    video.addEventListener('loadedmetadata', () => {
      if (!video.videoWidth) video.className = 'h-14 w-full'; // audio only: just the controls
    });
    // Where playback was and whether it ran, to come back to after a reload.
    let position = 0;
    let wasPlaying = false;
    let retried = false;
    const remember = () => {
      if (Number.isFinite(video.currentTime)) position = video.currentTime;
    };
    video.addEventListener('seeking', remember);
    video.addEventListener('play', () => { wasPlaying = true; });
    video.addEventListener('pause', () => { if (!video.error) wasPlaying = false; });
    video.addEventListener('loadeddata', () => { retried = false; }); // playing again: next error may retry

    function giveUp() {
      $('player-box').replaceChildren();
      player = null;
      showNotice('The recording could not be played in this browser. The transcript stays readable.');
      renderTranscript(); // the lines become plain text, nothing left to seek
    }

    video.addEventListener('error', async () => {
      if (!playbackRetry(video.error && video.error.code, retried)) {
        giveUp();
        return;
      }
      retried = true;
      const at = position;
      const resume = wasPlaying;
      try {
        // Refreshes the session on 401 (and goes to the login if that fails too).
        const res = await apiFetch(base + '/media', { method: 'HEAD' });
        if (!res.ok) throw new Error(String(res.status));
      } catch {
        giveUp();
        return;
      }
      video.addEventListener('loadedmetadata', () => {
        video.currentTime = skipTo(at, 0, video.duration);
        if (resume) video.play().catch(() => {});
      }, { once: true });
      video.load();
    });
    video.addEventListener('timeupdate', () => {
      remember();
      highlight(video.currentTime * 1000, !video.paused);
    });
    video.addEventListener('seeked', () => highlight(video.currentTime * 1000, false));

    const skip = (delta) => () => { video.currentTime = skipTo(video.currentTime, delta, video.duration); };
    const button = 'rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50';
    $('player-box').replaceChildren(
      video,
      el('div', { class: 'mt-3 flex gap-2' },
        el('button', { type: 'button', class: button, onclick: skip(-10), 'aria-label': 'Back 10 seconds' }, '−10 s'),
        el('button', { type: 'button', class: button, onclick: skip(10), 'aria-label': 'Forward 10 seconds' }, '+10 s')),
    );
    return video;
  }

  // --- transcript (FR-16–FR-18, FR-40) ---
  function lineFor(segment, index) {
    const [textClass] = colors.get(segment.speaker_id) || ['text-slate-700'];
    const text = textParts(segment.masked_text).map((part) => (part.masked
      ? el('span', { class: 'mx-0.5 rounded border border-dashed border-amber-400 bg-amber-50 px-1.5 text-amber-900' }, part.text)
      : part.text));
    const body = [
      el('span', { class: 'font-mono text-sm text-slate-500' },
        formatTime(segment.start_ms) + ' – ' + formatTime(segment.end_ms)),
      el('span', {},
        segment.speaker_name ? el('span', { class: 'block font-semibold ' + textClass }, segment.speaker_name) : null,
        el('span', { class: 'block' }, text)),
    ];
    const layout = 'grid w-full grid-cols-[7.5rem_1fr] gap-4 rounded-xl px-3 py-2 text-left';
    if (!player) return el('li', { 'data-index': index }, el('div', { class: layout }, body));
    return el('li', { 'data-index': index },
      el('button', {
        type: 'button', class: layout + ' hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500',
        onclick: () => {
          if (!player) return;
          player.currentTime = seekSeconds(segment);
          highlight(segment.start_ms, false);
          player.play().catch(() => {}); // autoplay rules may refuse; the seek still happened
        },
      }, body));
  }

  function renderTranscript() {
    const state = transcriptState(jobStatus, segments.length);
    $('transcript-status').hidden = state === 'ready';
    $('transcript-status').textContent = TRANSCRIPT_MESSAGES[state] || '';
    $('transcript-hint').hidden = !player || state !== 'ready';
    $('transcript-list').replaceChildren(...segments.map(lineFor));
    current = -1;
    if (player) highlight(player.currentTime * 1000, false);
  }

  function highlight(ms, follow) {
    const next = activeIndex(segments, ms);
    if (next === current) return;
    const items = $('transcript-list').children;
    if (current >= 0 && items[current]) {
      items[current].firstChild.classList.remove(...ACTIVE);
      items[current].removeAttribute('aria-current');
    }
    current = next;
    if (current >= 0 && items[current]) {
      items[current].firstChild.classList.add(...ACTIVE);
      items[current].setAttribute('aria-current', 'true');
      if (follow) items[current].scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
  }

  // --- speaker rename (FR-19, AC-13) ---
  function renderSpeakers() {
    const speakers = speakerList(segments);
    const editable = canRename(role, segments);
    $('speaker-panel').hidden = !editable;
    $('speaker-list').replaceChildren(...speakers.map((speaker) => speakerRow(speaker, editable)));
  }

  function speakerRow(speaker, editable) {
    const [, dotClass] = colors.get(speaker.id);
    const row = el('li', { class: 'flex flex-wrap items-center gap-3 py-3' });
    const dot = el('span', { class: 'h-3 w-3 shrink-0 rounded-sm ' + dotClass, 'aria-hidden': 'true' });
    const button = 'rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50';

    function view() {
      row.replaceChildren(dot,
        el('span', { class: 'min-w-0 flex-1 truncate font-semibold' }, speaker.name),
        el('button', { type: 'button', class: button, onclick: edit }, 'Rename'));
    }

    function edit() {
      const input = el('input', {
        type: 'text', value: speaker.name, maxlength: '100', 'aria-label': 'New name for ' + speaker.name,
        class: 'min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-1.5 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200',
      });
      const error = el('p', { class: 'w-full text-sm text-rose-700', role: 'alert', hidden: true });
      const saveButton = el('button', { type: 'button', class: 'rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50' }, 'Save');
      const cancelButton = el('button', { type: 'button', class: button + ' disabled:opacity-50' }, 'Cancel');
      let saving = false;
      const lock = (on) => {
        saving = on;
        for (const control of [input, saveButton, cancelButton]) control.disabled = on;
      };
      const save = async () => {
        if (saving) return; // a second Enter or click while the first request runs
        lock(true);
        error.hidden = true;
        try {
          const res = await apiFetch(`${base}/speakers/${encodeURIComponent(speaker.id)}`, {
            method: 'PATCH', body: { display_name: input.value },
          });
          if (!res.ok) throw new Error(await errorMessage(res));
          const out = await res.json();
          const name = out.display_name ?? out.generated_label;
          segments = segments.map((s) => (s.speaker_id === speaker.id ? { ...s, speaker_name: name } : s));
          renderTranscript();
          renderSpeakers();
        } catch (err) {
          lock(false);
          error.textContent = err.message === 'Not logged in' ? '' : 'The name could not be saved: ' + err.message;
          error.hidden = !error.textContent;
        }
      };
      saveButton.addEventListener('click', save);
      cancelButton.addEventListener('click', view);
      input.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') save();
        if (event.key === 'Escape' && !saving) view();
      });
      row.replaceChildren(dot, input, saveButton, cancelButton, error);
      input.focus();
      input.select();
    }

    view();
    return row;
  }

  async function start() {
    const [meeting, user, loaded] = await Promise.all([
      getMeeting(meetingId).catch(() => null),
      getCurrentUser().catch(() => null),
      getJson(base + '/transcript'),
    ]);
    segments = loaded;
    colors = new Map(speakerList(segments).map((speaker, i) => [speaker.id, speakerColor(i)]));
    const setup = pageSetup(meeting, user);
    jobStatus = setup.jobStatus;
    if (setup.notice || setup.warning) showNotice(setup.notice || setup.warning);
    if (setup.player) player = buildPlayer();
    renderTranscript();
    role = setup.role;
    renderSpeakers();
  }

  start().catch((err) => {
    $('transcript-status').textContent = err.message === 'Not logged in'
      ? '' : 'The transcript could not be loaded: ' + err.message;
  });
}

if (typeof document !== 'undefined') initTranscript();
