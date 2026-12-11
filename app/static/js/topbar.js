// Fills the top bar with the current user and wires Log out (Yunus, WBS-3.1).
// Sets document.body.dataset.role so page scripts and CSS can react to the role.
// Role-dependent links start `hidden` and are shown here once the role is known.
'use strict';

(async function initTopbar() {
  document.getElementById('logout')?.addEventListener('click', async () => {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' });
    } catch {
      // Logged out locally anyway; the server session expires on its own.
    }
    window.location.assign('/login');
  });

  let user;
  try {
    user = await getCurrentUser();
  } catch {
    return; // 401 already redirected to /login; other errors leave the bar empty
  }
  document.body.dataset.role = user.role;
  document.getElementById('user-name').textContent = user.email;
  document.getElementById('user-role').textContent = user.dev ? user.role + ' (dev)' : user.role;
  document.getElementById('user-avatar').textContent = user.email.slice(0, 2).toUpperCase();

  document.querySelectorAll('[data-only-for]').forEach((el) => {
    el.hidden = el.dataset.onlyFor !== user.role;
  });
  document.querySelectorAll('[data-hide-for]').forEach((el) => {
    el.hidden = el.dataset.hideFor === user.role;
  });
})();
