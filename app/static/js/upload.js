// UI-03 upload (Yunus, WBS-11.1). FR-07, FR-08, FR-09.
// Checks format, file size and (when the browser can read it) duration before sending, naming
// the rule that failed. The server checks again: its message is shown as it is.
// POST /api/meetings (multipart: file, title, meeting_date?, speaker_count_hint?) → 201 MeetingOut,
// then the job progress page. XMLHttpRequest is used because fetch() reports no upload progress.
// The form starts locked and is unlocked once the role is known (Viewers cannot upload).
// Guest mode (no account): the form is unlocked; Upload opens #guest-dialog with the Log in /
// Register forms (login.js, setupAuthForms). After logging in the chosen file and title are
// still here and the upload starts directly.
'use strict';

(function initUpload() {
  const $ = (id) => document.getElementById(id);
  const form = $('upload-form');
  const zone = $('drop-zone');
  const MAX_MB = Number(form.dataset.maxUploadMb);
  const MAX_MIN = Number(form.dataset.maxDurationMin);
  const FORMATS = ['mp4', 'mkv', 'wav'];
  const sizeLimit = MAX_MB % 1024 === 0 ? `${MAX_MB / 1024} GB` : `${MAX_MB} MB`;

  let locked = true; // until the role is known, and for Viewers
  let busy = false; // checking files or uploading
  let selected = null; // the valid File to send
  let xhr = null;
  let pickSeq = 0; // only the newest file pick may update the form
  let guest = false; // no account: Upload asks to log in first
  let auth = null; // the dialog's forms, wired on first use

  const extension = (name) => (name.includes('.') ? name.split('.').pop().toLowerCase() : '');
  const sizeText = (bytes) => (bytes >= 1024 ** 3
    ? (bytes / 1024 ** 3).toFixed(1) + ' GB'
    : Math.max(1, Math.round(bytes / 1024 ** 2)) + ' MB');
  const durationText = (s) => `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;

  function setState({ isLocked = locked, isBusy = busy } = {}) {
    locked = isLocked;
    busy = isBusy;
    const off = locked || busy;
    $('upload-fields').disabled = off;
    $('submit').disabled = off;
    zone.tabIndex = off ? -1 : 0;
    zone.setAttribute('aria-disabled', String(off));
  }

  // Resolves to the duration in seconds, or null if this browser cannot read it (e.g. some MKV).
  function readDuration(file) {
    return new Promise((resolve) => {
      const media = document.createElement(extension(file.name) === 'wav' ? 'audio' : 'video');
      const url = URL.createObjectURL(file);
      const done = (value) => {
        clearTimeout(timeout);
        URL.revokeObjectURL(url);
        media.removeAttribute('src');
        resolve(value);
      };
      const timeout = setTimeout(() => done(null), 8000);
      media.preload = 'metadata';
      media.onloadedmetadata = () => done(Number.isFinite(media.duration) ? media.duration : null);
      media.onerror = () => done(null);
      media.src = url;
    });
  }

  // Returns {ok, rule?, message?, details?}.
  async function check(file) {
    const ext = extension(file.name);
    if (!FORMATS.includes(ext)) {
      return { ok: false, rule: 'format', message: 'only MP4, MKV or WAV files are accepted.' };
    }
    if (file.size > MAX_MB * 1024 * 1024) {
      return { ok: false, rule: 'file size', message: `the file is ${sizeText(file.size)}; at most ${sizeLimit} is accepted.` };
    }
    const seconds = await readDuration(file);
    if (seconds !== null && seconds > MAX_MIN * 60) {
      return { ok: false, rule: 'duration', message: `the recording is ${durationText(seconds)}; at most ${MAX_MIN} minutes is accepted.` };
    }
    const details = [sizeText(file.size)];
    details.push(seconds === null ? 'duration is checked by the server' : durationText(seconds));
    return { ok: true, details: details.join(' · ') };
  }

  function card(file, result) {
    const ext = extension(file.name).toUpperCase() || '?';
    const bad = !result.ok;
    return el('div', {
      class: 'flex items-center gap-4 rounded-xl border bg-white px-4 py-3 '
        + (bad ? 'border-red-200 bg-red-50/60' : 'border-stone-200'),
    },
    el('span', {
      class: 'flex h-12 w-12 shrink-0 items-center justify-center rounded-lg text-sm font-semibold '
        + (bad ? 'bg-red-100 text-red-700' : 'bg-brand-50 text-brand-700'),
    }, ext.slice(0, 4)),
    el('div', { class: 'min-w-0 flex-1' },
      el('p', { class: 'truncate font-medium' }, file.name),
      bad
        ? el('p', { class: 'text-sm text-red-700' }, 'Rejected — ', el('strong', {}, result.rule), ': ', result.message)
        : el('p', { class: 'text-sm text-stone-600' }, result.details)),
    el('span', {
      class: 'rounded-full px-3 py-1 text-sm font-medium '
        + (bad ? 'bg-red-100 text-red-700' : 'bg-emerald-50 text-emerald-800'),
    }, bad ? 'Rejected' : '✓ Valid'));
  }

  function showDropNote(text) {
    $('drop-note').textContent = text ? 'ⓘ ' + text : '';
    $('drop-note').hidden = !text;
  }

  async function takeFiles(files) {
    const list = Array.from(files);
    if (!list.length || locked || xhr) return;
    const seq = ++pickSeq;
    selected = null;
    $('form-error').hidden = true;
    // One recording per upload: of several dropped files only the last one is kept.
    showDropNote(droppedFilesNote(list.length));
    const file = list[list.length - 1];
    $('file-list').replaceChildren(el('p', { class: 'text-sm text-stone-600' }, 'Checking the file…'));
    setState({ isBusy: true });
    let result;
    try {
      result = await check(file);
    } finally {
      if (seq === pickSeq) setState({ isBusy: false });
    }
    if (seq !== pickSeq) return; // a newer pick replaced this one
    selected = result.ok ? file : null;
    $('file-list').replaceChildren(card(file, result));
    if (selected && !$('title').value.trim()) {
      $('title').value = selected.name.replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' ');
    }
  }

  const canPick = () => !locked && !busy && !xhr;
  zone.addEventListener('click', () => { if (canPick()) $('file-input').click(); });
  zone.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && canPick()) {
      e.preventDefault();
      $('file-input').click();
    }
  });
  zone.addEventListener('dragover', (e) => {
    e.preventDefault();
    if (canPick()) zone.classList.add('bg-brand-50');
  });
  zone.addEventListener('dragleave', () => zone.classList.remove('bg-brand-50'));
  zone.addEventListener('drop', (e) => {
    e.preventDefault();
    zone.classList.remove('bg-brand-50');
    if (canPick()) takeFiles(e.dataTransfer.files);
  });
  $('file-input').addEventListener('change', (e) => {
    takeFiles(e.target.files);
    e.target.value = '';
  });

  function fail(message) {
    $('form-error').textContent = message;
    $('form-error').hidden = !message;
  }

  function setProgress(percent) {
    $('upload-percent').textContent = percent;
    $('upload-bar').style.width = percent + '%';
    $('upload-progress').setAttribute('aria-valuenow', String(percent));
  }

  function uploadDone() {
    xhr = null;
    $('upload-progress').hidden = true;
    setState({ isBusy: false });
  }

  // Field checks the browser skips because of `novalidate`; returns an error text or ''.
  function fieldError() {
    if ($('meeting-date').validity.badInput) return 'Enter a valid meeting date or leave it empty.';
    const speakers = $('speaker-count');
    if (speakers && (speakers.validity.badInput || (speakers.value && !speakers.checkValidity()))) {
      speakers.focus();
      return 'The number of speakers must be a whole number from 1 to 20.';
    }
    return '';
  }

  function enterGuestMode() {
    guest = true;
    $('guest-notice').hidden = false;
    setState({ isLocked: false });
  }

  function openGuestDialog() {
    if (!auth) {
      auth = setupAuthForms({ prefix: 'guest-', onDone: afterGuestLogin, focusOnStart: false });
    }
    if (!$('guest-dialog').open) $('guest-dialog').showModal();
    auth.showTab('login');
  }

  // Logged in (or registered) in the dialog: load the user again, then upload what is chosen.
  async function afterGuestLogin() {
    $('guest-dialog').close();
    // Locked until the user is known: the form cannot be changed or sent twice meanwhile.
    setState({ isBusy: true });
    resetCurrentUser();
    if (typeof renderTopbar === 'function') renderTopbar();
    let user;
    try {
      user = await getCurrentUser();
    } catch (err) {
      setState({ isBusy: false });
      return fail(networkError(err));
    }
    setState({ isBusy: false });
    if (!user) return openGuestDialog(); // the session did not stick: ask again
    guest = false;
    $('guest-notice').hidden = true;
    if (user.role === 'Viewer') {
      $('viewer-notice').hidden = false;
      zone.classList.add('opacity-50');
      return setState({ isLocked: true });
    }
    startUpload();
  }

  $('guest-dialog-close').addEventListener('click', () => $('guest-dialog').close());

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    if (xhr || locked || busy) return;
    fail('');
    if (!selected) return fail('Choose a valid MP4, MKV or WAV recording first.');
    if (!$('title').value.trim()) {
      $('title').focus();
      return fail('Enter a title: it is required.');
    }
    const invalid = fieldError();
    if (invalid) return fail(invalid);
    if (guest) return openGuestDialog(); // the file and title stay; the upload starts after login
    startUpload();
  });

  async function startUpload() {
    if (xhr || busy || !selected) return;
    const title = $('title').value.trim();
    // Renew an expired access token first (apiFetch refreshes on 401), so a long upload is not
    // rejected at the end. On this guest page a lost session answers 401 instead of redirecting:
    // then ask to log in again in the dialog, keeping the file.
    setState({ isBusy: true });
    try {
      const me = await apiFetch('/api/auth/me');
      if (me.status === 401) {
        setState({ isBusy: false });
        resetCurrentUser();
        if (typeof renderTopbar === 'function') renderTopbar(); // the bar turns to guest mode
        enterGuestMode();
        return openGuestDialog();
      }
    } catch (err) {
      setState({ isBusy: false });
      return fail(networkError(err));
    }

    const data = new FormData();
    data.append('file', selected, selected.name);
    data.append('title', title);
    if ($('meeting-date').value) data.append('meeting_date', $('meeting-date').value);
    const speakers = $('speaker-count');
    if (speakers && speakers.value) data.append('speaker_count_hint', speakers.value);

    xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/meetings');
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) setProgress(Math.floor((ev.loaded / ev.total) * 100));
    };
    xhr.onload = () => {
      const req = xhr;
      uploadDone();
      let body = null;
      try { body = JSON.parse(req.responseText); } catch { /* not JSON */ }
      if (req.status === 201 && body && body.id) {
        window.location.assign(`/meetings/${body.id}/progress`);
      } else if (req.status === 401) {
        redirectToLogin();
      } else if (req.status === 413) {
        // The server names the rule itself ("Rejected by the file size rule: ..."), AC-06.
        fail(body && typeof body.detail === 'string' && body.detail
          ? body.detail
          : `Rejected — file size: at most ${sizeLimit} is accepted.`);
      } else {
        const detail = body && typeof body.detail === 'string' ? body.detail
          : body && Array.isArray(body.detail) && body.detail[0]?.msg ? body.detail[0].msg
            : `Upload failed (HTTP ${req.status}).`;
        fail(detail);
      }
    };
    xhr.onerror = () => {
      uploadDone();
      fail('The upload was interrupted. Check your connection and try again.');
    };
    xhr.onabort = () => {
      uploadDone();
      setProgress(0);
    };
    setProgress(0);
    $('upload-progress').hidden = false;
    xhr.send(data);
  }

  $('title').addEventListener('input', () => fail(''));

  $('cancel').addEventListener('click', () => {
    if (xhr) xhr.abort();
    else window.location.assign('/');
  });

  getCurrentUser().then((user) => {
    if (!user) return enterGuestMode();
    if (user.role === 'Viewer') {
      $('viewer-notice').hidden = false;
      zone.classList.add('opacity-50');
      return; // stays locked; Cancel still works
    }
    setState({ isLocked: false });
  }).catch((err) => fail(networkError(err)));
})();
