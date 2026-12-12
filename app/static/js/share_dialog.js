// UI-09 share and delete dialog (Yunus, WBS-11.1). FR-41–FR-44, NFR-20.
// Shares: GET/POST /api/meetings/{id}/shares (ShareOut: user_id, email, role),
// DELETE .../shares/{user_id} (owner or Admin). Sharing needs the exact e-mail; unknown → 404.
// Delete: DELETE /api/meetings/{id}/recording, DELETE /api/meetings/{id} → 204 (owner or Admin).
// Opener buttons ([data-opens="share-dialog"]) are shown only to the owner and Admins.
'use strict';

(function initShareDialog() {
  const $ = (id) => document.getElementById(id);
  const dialog = $('share-dialog');
  const meetingId = document.getElementById('meeting')?.dataset.meetingId;
  if (!dialog || !meetingId) return;
  const base = `/api/meetings/${meetingId}`;
  let me = null;
  let meeting = null;

  const initials = (email) => email.slice(0, 2).toUpperCase();
  const avatar = (email) => el('span', {
    class: 'flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-sm font-semibold text-indigo-700',
  }, initials(email));

  function showShareError(text) {
    $('share-error').textContent = text;
    $('share-error').hidden = !text;
  }

  function person(email, extra, action) {
    return el('li', { class: 'flex items-center gap-4 py-3' }, avatar(email),
      el('span', { class: 'flex-1' }, el('span', { class: 'font-medium' }, email), extra), action);
  }

  const roleText = (role) => (role ? el('span', { class: 'text-slate-500' }, ` · ${role}`) : null);

  function shareRow(share) {
    const stop = el('button', {
      type: 'button',
      class: 'rounded-lg border border-slate-300 px-3 py-1 text-sm font-medium hover:bg-slate-50 disabled:opacity-50',
    }, 'Stop sharing');
    stop.addEventListener('click', async () => {
      stop.disabled = true;
      try {
        const res = await apiFetch(`${base}/shares/${share.user_id}`, { method: 'DELETE' });
        if (res.ok) {
          showShareError('');
          await loadShares();
          return;
        }
        showShareError(await errorMessage(res));
      } catch (err) {
        showShareError(networkError(err));
      }
      stop.disabled = false;
    });
    return person(share.email, roleText(share.role), stop);
  }

  async function loadShares() {
    // MeetingOut has no owner role, so the owner's role is shown only to the owner.
    const isMe = meeting.owner_email === me.email;
    const owner = person(meeting.owner_email,
      isMe ? el('span', { class: 'text-slate-500' }, ' (you) · ', me.role) : null,
      el('span', { class: 'rounded-full bg-slate-100 px-3 py-1 text-sm text-slate-600' }, 'Owner'));
    const res = await apiFetch(`${base}/shares`);
    if (!res.ok) {
      $('share-list').replaceChildren(owner);
      showShareError('The list could not be loaded: ' + await errorMessage(res));
      return;
    }
    const shares = await res.json();
    $('share-list').replaceChildren(owner, ...shares.map(shareRow));
  }

  $('share-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('share-email');
    const email = input.value.trim();
    if (!email || !input.checkValidity()) return showShareError('Enter the e-mail address of a registered user.');
    if (email === meeting.owner_email) return showShareError('The owner already has access.');
    showShareError('');
    $('share-submit').disabled = true;
    try {
      const res = await apiFetch(`${base}/shares`, { method: 'POST', body: { email } });
      if (res.status === 404) return showShareError('No registered user has this e-mail address.');
      if (!res.ok) return showShareError(await errorMessage(res));
      input.value = '';
      await loadShares();
    } catch (err) {
      showShareError(networkError(err));
    } finally {
      $('share-submit').disabled = false;
    }
  });

  // Two-step delete: the first click arms the button, the second one deletes.
  function twoStep(button, action) {
    const label = button.textContent;
    let armed = false;
    let disarm = null;
    button.addEventListener('click', async () => {
      if (!armed) {
        armed = true;
        button.textContent = button.dataset.confirm;
        disarm = setTimeout(() => { armed = false; button.textContent = label; }, 6000);
        return;
      }
      clearTimeout(disarm);
      armed = false;
      button.disabled = true;
      try {
        await action();
      } catch (err) {
        $('delete-message').textContent = networkError(err);
      } finally {
        if (!button.dataset.gone) {
          button.disabled = false;
          button.textContent = label;
        }
      }
    });
  }

  twoStep($('delete-recording'), async () => {
    const res = await apiFetch(`${base}/recording`, { method: 'DELETE' });
    $('delete-message').textContent = res.ok
      ? 'The recording was deleted. The transcript and items remain.'
      : await errorMessage(res);
    if (res.ok) document.dispatchEvent(new CustomEvent('epilogos:recording-deleted'));
  });

  twoStep($('delete-meeting'), async () => {
    const res = await apiFetch(base, { method: 'DELETE' });
    if (res.ok) window.location.assign('/');
    else $('delete-message').textContent = await errorMessage(res);
  });

  function markRecordingGone() {
    const button = $('delete-recording');
    button.disabled = true;
    button.textContent = 'Recording deleted';
    button.dataset.gone = 'true';
  }

  dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });

  async function open() {
    showShareError('');
    dialog.showModal();
    $('share-email').focus();
    await loadShares().catch(() => showShareError('The list could not be loaded.'));
  }

  Promise.all([getCurrentUser(), getMeeting(meetingId)]).then(([user, m]) => {
    me = user;
    meeting = m;
    $('share-dialog-meeting').textContent = m.title;
    const manage = canManage(me, meeting);
    $('danger-zone').hidden = !manage;
    if (!meeting.has_recording) markRecordingGone();
    document.addEventListener('epilogos:recording-deleted', markRecordingGone);
    document.querySelectorAll('[data-opens="share-dialog"]').forEach((b) => {
      b.hidden = !manage;
      b.addEventListener('click', open);
    });
  }).catch(() => {});
})();
