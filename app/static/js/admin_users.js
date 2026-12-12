// UI-08 users and roles (Yunus, WBS-11.1). FR-03, FR-05, FR-06.
// GET /api/users → [UserOut] (id, email, role, created_at; users have no display name, so the
// e-mail is shown); PATCH /api/users/{id}/role {role} → UserOut. Admin only (the API
// answers 403 to everyone else). A change is confirmed in a second step; while that step is open
// or a change is saving, the table is locked so the confirmation always matches what is saved.
'use strict';

(function initUsers() {
  const $ = (id) => document.getElementById(id);
  const ROLES = ['Admin', 'Member', 'Viewer'];
  let me = null;
  let pending = null; // {user, role, row}

  function showError(text) {
    $('users-error').textContent = text;
    $('users-error').hidden = !text;
  }

  function lockTable(locked) {
    $('users-rows').querySelectorAll('select, button').forEach((c) => { c.disabled = locked; });
  }

  function changeCell(row, user, select) {
    const cell = row.querySelector('[data-change]');
    if (select.value === user.role) return cell.replaceChildren();
    const save = el('button', {
      type: 'button',
      class: 'rounded-lg bg-indigo-700 px-3 py-1 text-sm font-medium text-white hover:bg-indigo-800 disabled:opacity-50',
    }, 'Save');
    save.addEventListener('click', () => confirmChange(user, select.value, row));
    cell.replaceChildren(el('span', { class: 'mr-3 text-sm text-slate-500' }, `${user.role} → ${select.value}`), save);
  }

  function row(user) {
    const select = el('select', {
      class: 'rounded-lg border border-slate-300 px-3 py-2 disabled:opacity-60', 'aria-label': `Role of ${user.email}`,
    }, ...ROLES.map((r) => el('option', { value: r, selected: r === user.role }, r)));
    const tr = el('tr', { 'data-user-id': user.id },
      el('td', { class: 'px-4 py-4' },
        el('span', { class: 'font-medium' }, user.email),
        user.id === me.id ? el('span', { class: 'ml-2 text-sm text-slate-500' }, '(you)') : null),
      el('td', { class: 'px-4 py-4' }, select),
      el('td', { class: 'px-4 py-4 text-slate-500' }, formatDateTime(user.created_at).slice(0, 10)),
      el('td', { class: 'px-4 py-4', 'data-change': '' }));
    select.addEventListener('change', () => changeCell(tr, user, select));
    return tr;
  }

  function confirmChange(user, role, rowEl) {
    pending = { user, role, row: rowEl };
    $('role-confirm-text').replaceChildren('ℹ Change the role of ', el('strong', {}, user.email),
      ' from ', el('strong', {}, user.role), ' to ', el('strong', {}, role),
      '? The new role applies to the user\'s next request.');
    $('role-confirm').hidden = false;
    lockTable(true);
    $('role-confirm-cancel').focus();
  }

  function closeConfirm() {
    const select = pending?.row.querySelector('select');
    pending = null;
    $('role-confirm').hidden = true;
    lockTable(false);
    select?.focus();
  }

  function cancel() {
    if (!pending) return;
    const select = pending.row.querySelector('select');
    select.value = pending.user.role;
    changeCell(pending.row, pending.user, select);
    closeConfirm();
  }

  $('role-confirm-cancel').addEventListener('click', cancel);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && pending && !$('role-confirm-ok').disabled) cancel();
  });

  $('role-confirm-ok').addEventListener('click', async () => {
    if (!pending) return;
    const { user, role, row: tr } = pending;
    $('role-confirm-ok').disabled = true;
    $('role-confirm-cancel').disabled = true;
    try {
      const res = await apiFetch(`/api/users/${user.id}/role`, { method: 'PATCH', body: { role } });
      if (!res.ok) {
        showError(await errorMessage(res));
        cancel();
        return;
      }
      const updated = await res.json();
      user.role = updated.role;
      tr.querySelector('select').value = updated.role;
      showError('');
      tr.querySelector('[data-change]').replaceChildren(
        el('span', { class: 'rounded-full bg-emerald-50 px-3 py-1 text-sm font-medium text-emerald-700' }, '✓ Saved'));
      closeConfirm();
    } catch (err) {
      showError(networkError(err));
      cancel();
    } finally {
      $('role-confirm-ok').disabled = false;
      $('role-confirm-cancel').disabled = false;
    }
  });

  async function load() {
    const res = await apiFetch('/api/users');
    if (!res.ok) {
      showError('The users could not be loaded: ' + await errorMessage(res));
      return;
    }
    const users = await res.json();
    users.sort((a, b) => a.email.localeCompare(b.email));
    $('users-rows').replaceChildren(...users.map(row));
  }

  getCurrentUser().then((user) => {
    me = user;
    if (me.role !== 'Admin') {
      $('admin-only').hidden = false;
      return;
    }
    load().catch((err) => showError(networkError(err)));
  }).catch((err) => showError(networkError(err)));
})();
