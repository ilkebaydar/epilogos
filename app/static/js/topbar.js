// Fills the top bar with the current user and wires Log out (Yunus, WBS-3.1).
// Sets document.body.dataset.role so page scripts and CSS can react to the role.
// Role-dependent links start `hidden` and are shown here once the role is known.
// Guest mode (WBS-11.1): on a guest page getCurrentUser() gives null; then the nav and the user
// box stay hidden and the Guest chip with Log in / Register is shown. renderTopbar() runs again
// after the guest logs in on the same page.
'use strict';

async function renderTopbar() {
  const $ = (id) => document.getElementById(id);
  let user;
  try {
    user = await getCurrentUser();
  } catch {
    return; // 401 already redirected to /login; other errors leave the bar empty
  }
  const guest = !user;
  $('guest-chip').hidden = !guest;
  $('guest-actions').hidden = !guest;
  $('user-box').hidden = guest;
  $('main-nav').hidden = guest;
  if (!user) {
    document.body.dataset.role = 'Guest';
    return; // the role-only links stay hidden
  }
  document.body.dataset.role = user.role;
  $('user-name').textContent = user.email;
  $('user-role').textContent = user.dev ? user.role + ' (dev)' : user.role;
  $('user-avatar').textContent = user.email.slice(0, 2).toUpperCase();

  document.querySelectorAll('[data-only-for]').forEach((el) => {
    el.hidden = el.dataset.onlyFor !== user.role;
  });
  document.querySelectorAll('[data-hide-for]').forEach((el) => {
    el.hidden = el.dataset.hideFor === user.role;
  });
}

(function initTopbar() {
  document.getElementById('logout')?.addEventListener('click', async () => {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' });
    } catch {
      // Logged out locally anyway; the server session expires on its own.
    }
    window.location.assign('/login');
  });
  renderTopbar();
})();
