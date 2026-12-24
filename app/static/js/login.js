// UI-01 login and register (Yunus, WBS-11.1). FR-01, FR-02, FR-06, NFR-17.
// Login: POST /api/auth/login sets the httpOnly cookies, then go to ?next= (same-origin only).
// Register: POST /api/auth/register (new users are Members), then log in the same way.
// The forms come from partials/auth_forms.html; setupAuthForms() wires them on the login page
// and, with prefix 'guest-', in the guest dialog on the upload page.
// Register stays disabled until every shown consent box is ticked (the privacy notice, and in
// cloud mode processing outside Türkiye). The consent is not sent to the API and not stored.
'use strict';

const MIN_PASSWORD = 8;

// True when the register form may be sent: valid e-mail, long enough password, all boxes ticked.
function registerReady({ emailOk, pwOk, consents }) {
  return Boolean(emailOk && pwOk && consents.every(Boolean));
}

// The line under Create account while a consent box is missing ('' when all are ticked).
function consentHint(total, ticked) {
  if (ticked >= total) return '';
  return total > 1
    ? 'Tick both boxes above to create an account.'
    : 'Tick the box above to create an account.';
}

function goNext() {
  const next = new URLSearchParams(window.location.search).get('next');
  window.location.assign(safeNextPath(next));
}

// Wires one set of tabs and forms. `onDone` runs after a successful log in (or register + log in).
// Returns { showTab } so a dialog can start on the login tab and focus it when it opens.
function setupAuthForms({
  prefix = '', onDone, startTab = 'login', focusOnStart = true, onTab = () => {},
}) {
  const $ = (id) => document.getElementById(prefix + id);
  const root = $('auth');
  const TAB_ON = ['border-brand-700', 'text-brand-700'];
  const TAB_OFF = ['border-transparent', 'text-stone-500'];
  const consents = () => Array.from($('register-form').querySelectorAll('input[data-consent]'));
  let registerBusy = false; // while registering and logging in: no second submit

  function showTab(name, focus = true) {
    root.querySelectorAll('[role="tab"][data-auth-tab]').forEach((tab) => {
      const on = tab.dataset.authTab === name;
      tab.setAttribute('aria-selected', String(on));
      tab.classList.remove(...(on ? TAB_OFF : TAB_ON));
      tab.classList.add(...(on ? TAB_ON : TAB_OFF));
    });
    $('login-form').hidden = name !== 'login';
    $('register-form').hidden = name !== 'register';
    if (name === 'register') updateRegister(); // fields may be autofilled without an input event
    onTab(name);
    if (focus) $(name === 'login' ? 'login-email' : 'register-email').focus();
  }

  root.querySelectorAll('[data-auth-tab]').forEach((t) => t.addEventListener('click', (e) => {
    e.preventDefault();
    showTab(t.dataset.authTab);
  }));

  async function logIn(email, password) {
    return apiFetch('/api/auth/login', { method: 'POST', body: { email, password } });
  }

  $('login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const email = $('login-email').value.trim();
    const password = $('login-password').value;
    $('login-error').hidden = true;
    $('login-password').classList.remove('border-red-500');
    if (!email || !password) {
      $('login-error').hidden = false;
      return;
    }
    $('login-submit').disabled = true;
    try {
      const res = await logIn(email, password);
      if (res.ok) return await onDone();
      // One generic message for every failure: it must not reveal whether the e-mail exists.
      $('login-error').hidden = false;
      $('login-password').classList.add('border-red-500');
    } catch {
      $('login-error').hidden = false;
    } finally {
      $('login-submit').disabled = false;
    }
  });

  function registerState() {
    const pwOk = $('register-password').value.length >= MIN_PASSWORD;
    const emailOk = $('register-email').checkValidity() && $('register-email').value.trim() !== '';
    return { pwOk, emailOk, consents: consents().map((box) => box.checked) };
  }

  function updateRegister() {
    const state = registerState();
    const typed = $('register-password').value.length > 0;
    const emailTyped = $('register-email').value.trim() !== '';
    $('register-email-error').hidden = state.emailOk || !emailTyped;
    $('register-password-error').hidden = state.pwOk || !typed;
    $('register-password').classList.toggle('border-red-500', typed && !state.pwOk);
    const hint = $('register-consent-hint'); // aria-live: write only when the text changes
    const text = consentHint(state.consents.length, state.consents.filter(Boolean).length);
    if (hint.textContent !== text) hint.textContent = text;
    $('register-submit').disabled = registerBusy || !registerReady(state);
  }
  ['input', 'change'].forEach((type) => {
    $('register-password').addEventListener(type, updateRegister);
    $('register-email').addEventListener(type, updateRegister);
  });
  consents().forEach((box) => box.addEventListener('change', updateRegister));
  window.addEventListener('pageshow', updateRegister); // form restored from the back/forward cache

  $('register-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (registerBusy) return;
    if (!registerReady(registerState())) return updateRegister();
    const email = $('register-email').value.trim();
    const password = $('register-password').value;
    const error = $('register-error');
    error.hidden = true;
    registerBusy = true;
    $('register-submit').disabled = true;
    try {
      const res = await apiFetch('/api/auth/register', { method: 'POST', body: { email, password } });
      if (!res.ok) {
        error.textContent = await errorMessage(res);
        error.hidden = false;
        return;
      }
      const login = await logIn(email, password);
      if (login.ok) return await onDone();
      showTab('login');
    } catch {
      error.textContent = 'The server could not be reached. Please try again.';
      error.hidden = false;
    } finally {
      registerBusy = false;
      updateRegister();
    }
  });

  showTab(startTab, focusOnStart);
  return { showTab };
}

// The login page's heading follows the tab (the texts for Register are in data-register-text).
function headingFor(tab) {
  ['login-heading', 'login-subheading'].forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.dataset.loginText ??= el.textContent;
    el.textContent = tab === 'register' ? el.dataset.registerText : el.dataset.loginText;
  });
}

if (typeof document !== 'undefined' && document.getElementById('login-form')) {
  setupAuthForms({
    onDone: goNext,
    startTab: window.location.hash === '#register' ? 'register' : 'login',
    onTab: headingFor,
  });
}
