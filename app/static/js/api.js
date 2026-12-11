// Shared REST helper for every page (Yunus, WBS-3.1). Plain script, no build step.
//
//   const res = await apiFetch('/api/meetings');               // GET, sends the auth cookie
//   const res = await apiFetch('/api/items/' + id, { method: 'PATCH', body: { title } });
//   const me  = await getCurrentUser();                         // {id, email, role}
//
// A plain-object body is sent as JSON; strings, FormData, Blob, URLSearchParams, binary data and
// streams are sent as they are. A Content-Type given by the caller is kept.
// On 401 the helper tries POST /api/auth/refresh once and repeats the request; if that fails it
// redirects to /login?next=<current page> and throws. The login page sends the user back with
// `safeNextPath(params.get('next'))` (never follow `next` without it: open redirect).
'use strict';

// Auth endpoints answer 401 themselves (wrong password, expired session): never refresh/redirect.
const AUTH_NO_REDIRECT = new Set([
  '/api/auth/login', '/api/auth/register', '/api/auth/refresh', '/api/auth/logout',
]);
let refreshInFlight = null;

// Returns a same-origin path (with query and hash) or '/'. Rejects '//host', '/\host', 'http:…'.
function safeNextPath(raw) {
  if (typeof raw !== 'string' || !/^\/(?![/\\])/.test(raw)) return '/';
  try {
    const url = new URL(raw, window.location.origin);
    return url.origin === window.location.origin ? url.pathname + url.search + url.hash : '/';
  } catch {
    return '/';
  }
}

function redirectToLogin() {
  if (window.location.pathname === '/login') return;
  const here = window.location.pathname + window.location.search + window.location.hash;
  window.location.assign('/login?next=' + encodeURIComponent(safeNextPath(here)));
}

function refreshSession() {
  // One refresh at a time, shared by parallel requests.
  if (!refreshInFlight) {
    refreshInFlight = fetch('/api/auth/refresh', { method: 'POST', credentials: 'same-origin' })
      .then((res) => res.ok)
      .catch(() => false)
      .finally(() => { refreshInFlight = null; });
  }
  return refreshInFlight;
}

function isRawBody(body) {
  return body === undefined || body === null || typeof body === 'string'
    || body instanceof FormData || body instanceof Blob || body instanceof URLSearchParams
    || body instanceof ArrayBuffer || ArrayBuffer.isView(body)
    || (typeof ReadableStream !== 'undefined' && body instanceof ReadableStream);
}

async function apiFetch(path, opts = {}) {
  const init = { credentials: 'same-origin', ...opts, headers: new Headers(opts.headers || {}) };
  if (!isRawBody(opts.body)) {
    init.body = JSON.stringify(opts.body);
    if (!init.headers.has('Content-Type')) init.headers.set('Content-Type', 'application/json');
  }
  if (!init.headers.has('Accept')) init.headers.set('Accept', 'application/json');

  const pathname = new URL(path, window.location.origin).pathname;
  const mayRedirect = !AUTH_NO_REDIRECT.has(pathname);
  let res = await fetch(path, init);
  if (res.status === 401 && mayRedirect && await refreshSession()) {
    res = await fetch(path, init);
  }
  if (res.status === 401 && mayRedirect) {
    redirectToLogin();
    throw new Error('Not logged in');
  }
  return res;
}

// TODO(WBS-1.2): remove DEV_USER and the 404 branch below when Abdul's GET /api/auth/me is merged.
// Until then the endpoint answers 404 and this development user lets pages be built. It only
// affects the UI: every API endpoint checks the role on the server.
const DEV_USER = { id: null, email: 'dev@epilogos.local', role: 'Admin', dev: true };
let currentUserPromise = null;

function getCurrentUser() {
  if (!currentUserPromise) {
    currentUserPromise = apiFetch('/api/auth/me')
      .then((res) => {
        if (res.status === 404) return DEV_USER;
        if (!res.ok) throw new Error('GET /api/auth/me failed: ' + res.status);
        return res.json();
      })
      .catch((err) => {
        currentUserPromise = null; // let the next call retry
        throw err;
      });
  }
  return currentUserPromise;
}
