// UI-01 login and register (Yunus, WBS-11.1). FR-01, FR-02, FR-06, NFR-17.
// Login: POST /api/auth/login sets the httpOnly cookies, then go to ?next= (same-origin only).
// Register: POST /api/auth/register (new users are Members), then log in the same way.
'use strict';

(function initLogin() {
  const $ = (id) => document.getElementById(id);
  const TAB_ON = ['border-indigo-600', 'text-indigo-700'];
  const TAB_OFF = ['border-transparent', 'text-slate-500'];
  const MIN_PASSWORD = 8;

  function showTab(name) {
    document.querySelectorAll('[role="tab"][data-auth-tab]').forEach((tab) => {
      const on = tab.dataset.authTab === name;
      tab.setAttribute('aria-selected', String(on));
      tab.classList.remove(...(on ? TAB_OFF : TAB_ON));
      tab.classList.add(...(on ? TAB_ON : TAB_OFF));
    });
    $('login-form').hidden = name !== 'login';
    $('register-form').hidden = name !== 'register';
    if (name === 'register') updateRegister(); // fields may be autofilled without an input event
    $(name === 'login' ? 'login-email' : 'register-email').focus();
  }

  document.querySelectorAll('[data-auth-tab]').forEach((t) => t.addEventListener('click', (e) => {
    e.preventDefault();
    showTab(t.dataset.authTab);
  }));

  function goNext() {
    const next = new URLSearchParams(window.location.search).get('next');
    window.location.assign(safeNextPath(next));
  }

  async function logIn(email, password) {
    return apiFetch('/api/auth/login', { method: 'POST', body: { email, password } });
  }

  $('login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const email = $('login-email').value.trim();
    const password = $('login-password').value;
    $('login-error').hidden = true;
    $('login-password').classList.remove('border-rose-500');
    if (!email || !password) {
      $('login-error').hidden = false;
      return;
    }
    $('login-submit').disabled = true;
    try {
      const res = await logIn(email, password);
      if (res.ok) return goNext();
      // One generic message for every failure: it must not reveal whether the e-mail exists.
      $('login-error').hidden = false;
      $('login-password').classList.add('border-rose-500');
    } catch {
      $('login-error').hidden = false;
    } finally {
      $('login-submit').disabled = false;
    }
  });

  function registerValid() {
    const pwOk = $('register-password').value.length >= MIN_PASSWORD;
    const emailOk = $('register-email').checkValidity() && $('register-email').value.trim() !== '';
    return { pwOk, emailOk };
  }

  function updateRegister() {
    const { pwOk, emailOk } = registerValid();
    const typed = $('register-password').value.length > 0;
    const emailTyped = $('register-email').value.trim() !== '';
    $('register-email-error').hidden = emailOk || !emailTyped;
    $('register-password-error').hidden = pwOk || !typed;
    $('register-password').classList.toggle('border-rose-500', typed && !pwOk);
    $('register-submit').disabled = !(pwOk && emailOk);
  }
  ['input', 'change'].forEach((type) => {
    $('register-password').addEventListener(type, updateRegister);
    $('register-email').addEventListener(type, updateRegister);
  });
  window.addEventListener('pageshow', updateRegister); // form restored from the back/forward cache

  $('register-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const { pwOk, emailOk } = registerValid();
    if (!pwOk || !emailOk) return updateRegister();
    const email = $('register-email').value.trim();
    const password = $('register-password').value;
    const error = $('register-error');
    error.hidden = true;
    $('register-submit').disabled = true;
    try {
      const res = await apiFetch('/api/auth/register', { method: 'POST', body: { email, password } });
      if (!res.ok) {
        error.textContent = await errorMessage(res);
        error.hidden = false;
        return;
      }
      const login = await logIn(email, password);
      if (login.ok) return goNext();
      showTab('login');
    } catch {
      error.textContent = 'The server could not be reached. Please try again.';
      error.hidden = false;
    } finally {
      updateRegister();
    }
  });

  showTab(window.location.hash === '#register' ? 'register' : 'login');
})();
