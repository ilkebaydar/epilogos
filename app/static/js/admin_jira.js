// UI-07 Jira connection settings page (Admin only). Owner: İlke (WBS-10.1).
'use strict';

// The project's type that matches the saved one (any case), or '' when there is none. Then the
// Admin picks one on purpose; the first type is often Epic ("Epik"), which items must not become.
function matchingIssueType(names, current) {
  const wanted = (current || '').toLowerCase();
  return names.find((name) => name.toLowerCase() === wanted) || '';
}

// [kind, title, message] of the banner after a connection test. After Save the test replaces the
// "Connection saved" banner, so the title says it: a failed test must not hide that the settings
// were stored.
function testBanner(result, savedTypeFound, afterSave) {
  const saved = afterSave ? 'Connection saved. ' : '';
  if (result.ok) return ['success', `${saved}Connection test succeeded.`, result.message];
  const hint = savedTypeFound ? '' : ' Pick one in "Issue type" and save.';
  return ['error', `${saved}Connection test failed.`, `${result.message}${hint}`];
}

// Body of PUT /api/jira/connection. An issue type is sent only once one is picked: before the
// first save the project's types cannot be listed yet, and the server keeps its default.
function connectionBody(fields) {
  const body = {
    site_url: (fields.site_url || '').trim(),
    account_email: (fields.account_email || '').trim(),
    project_key: (fields.project_key || '').trim().toUpperCase(),
  };
  if (fields.issue_type) body.issue_type = fields.issue_type;
  const token = (fields.api_token || '').trim();
  if (token) body.api_token = token;
  return body;
}

(async function initAdminJira() {
  const layout = document.getElementById('jira-layout');
  const notice = document.getElementById('non-admin-notice');
  const form = document.getElementById('jira-form');
  const siteUrlInput = document.getElementById('site-url');
  const emailInput = document.getElementById('account-email');
  const tokenInput = document.getElementById('api-token');
  const tokenBadge = document.getElementById('token-stored-badge');
  const replaceTokenBtn = document.getElementById('replace-token-btn');
  const projectKeyInput = document.getElementById('project-key');
  const issueTypeSelect = document.getElementById('issue-type');
  const banner = document.getElementById('status-banner');
  const lastTestMeta = document.getElementById('last-test-meta');
  const testBtn = document.getElementById('test-btn');
  const saveBtn = document.getElementById('save-btn');

  let hasStoredToken = false;
  let replacingToken = false;

  try {
    const user = await getCurrentUser();
    if (user.role !== 'Admin') {
      layout.hidden = true;
      notice.hidden = false;
      return;
    }
  } catch {
    return;
  }

  function showBanner(kind, title, message) {
    banner.hidden = false;
    if (kind === 'error') {
      banner.className = 'rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800';
    } else if (kind === 'success') {
      banner.className = 'rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800';
    } else {
      banner.className = 'rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700';
    }
    banner.textContent = title ? `${title} ${message}` : message;
  }

  function clearBanner() {
    banner.hidden = true;
    banner.textContent = '';
  }

  function setTokenState(stored, editing) {
    hasStoredToken = stored;
    replacingToken = editing;

    if (stored && !editing) {
      tokenInput.value = '';
      tokenInput.placeholder = '••••••••••••••••••••';
      tokenInput.disabled = true;
      tokenInput.required = false;
      tokenBadge.hidden = false;
      replaceTokenBtn.hidden = false;
      replaceTokenBtn.textContent = 'Replace';
    } else if (stored && editing) {
      tokenInput.value = '';
      tokenInput.placeholder = 'Enter new Atlassian API token';
      tokenInput.disabled = false;
      tokenInput.required = false;
      tokenBadge.hidden = true;
      replaceTokenBtn.hidden = false;
      replaceTokenBtn.textContent = 'Keep stored';
      tokenInput.focus();
    } else {
      tokenInput.placeholder = 'Paste Atlassian API token';
      tokenInput.disabled = false;
      tokenInput.required = true;
      tokenBadge.hidden = true;
      replaceTokenBtn.hidden = true;
    }
  }

  function ensureIssueTypeOption(issueType) {
    const target = issueType;
    const exists = Array.from(issueTypeSelect.options).some((opt) => opt.value === target);
    if (!exists) {
      const opt = document.createElement('option');
      opt.value = target;
      opt.textContent = target;
      issueTypeSelect.appendChild(opt);
    }
    issueTypeSelect.value = target;
  }

  // Fill "Issue type" with the connected project's own issue types: every Jira names them itself
  // (e.g. "Task" or "Görev"). Returns true if the saved type is among them; otherwise nothing is
  // selected and the form cannot be saved until one is picked.
  function fillIssueTypeOptions(names) {
    if (!Array.isArray(names) || names.length === 0) return true;
    const match = matchingIssueType(names, issueTypeSelect.value);
    issueTypeSelect.innerHTML = '';
    const placeholder = document.createElement('option');
    placeholder.value = '';
    placeholder.textContent = 'Select a type…';
    placeholder.disabled = true;
    issueTypeSelect.appendChild(placeholder);
    names.forEach((name) => {
      const opt = document.createElement('option');
      opt.value = name;
      opt.textContent = name;
      issueTypeSelect.appendChild(opt);
    });
    issueTypeSelect.required = true;
    issueTypeSelect.value = match;
    return Boolean(match);
  }

  function formatTimestamp(isoString) {
    if (!isoString) return '';
    const dt = new Date(isoString);
    if (Number.isNaN(dt.getTime())) return isoString;
    return dt.toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
  }

  function applyConnectionState(data) {
    siteUrlInput.value = data.site_url || '';
    emailInput.value = data.account_email || '';
    projectKeyInput.value = data.project_key || '';
    // The saved type is shown until the project's list arrives; with nothing saved, the
    // placeholder stays.
    if (data.has_token && data.issue_type) ensureIssueTypeOption(data.issue_type);
    setTokenState(Boolean(data.has_token), false);
    testBtn.disabled = !data.has_token;

    if (data.last_tested_at && data.last_test_result === 'ok') {
      lastTestMeta.textContent =
        `Last successful test: ${formatTimestamp(data.last_tested_at)} · ` +
        `project ${data.project_key} · account ${data.account_email}`;
    } else if (data.last_tested_at && data.last_test_result) {
      lastTestMeta.textContent = `Last test: ${formatTimestamp(data.last_tested_at)} (failed)`;
      showBanner('error', 'Connection test failed.', data.last_test_result);
    } else {
      lastTestMeta.textContent = 'Not tested yet.';
    }
  }

  async function extractErrorDetail(res) {
    try {
      const err = await res.json();
      if (typeof err.detail === 'string') return err.detail;
      if (Array.isArray(err.detail) && err.detail.length > 0) {
        return err.detail.map((item) => item.msg || JSON.stringify(item)).join('; ');
      }
    } catch {
      // ignore non-JSON error body
    }
    return `HTTP ${res.status}`;
  }

  replaceTokenBtn.addEventListener('click', () => {
    if (!hasStoredToken) return;
    setTokenState(true, !replacingToken);
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    clearBanner();
    saveBtn.disabled = true;

    const body = connectionBody({
      site_url: siteUrlInput.value,
      account_email: emailInput.value,
      project_key: projectKeyInput.value,
      issue_type: issueTypeSelect.value,
      api_token: !tokenInput.disabled ? tokenInput.value : '',
    });

    let saved = false;
    try {
      const res = await apiFetch('/api/jira/connection', { method: 'PUT', body });
      if (!res.ok) {
        showBanner('error', 'Could not save connection.', await extractErrorDetail(res));
        return;
      }
      applyConnectionState(await res.json());
      showBanner('success', 'Connection saved.', 'Loading the project\'s issue types...');
      saved = true;
    } catch (err) {
      showBanner('error', 'Could not save connection.', err.message || 'Request failed.');
    } finally {
      saveBtn.disabled = false;
    }
    // Test right away: it checks the new settings and fills the list from the connected project.
    if (saved) await runConnectionTest(true);
  });

  testBtn.addEventListener('click', () => runConnectionTest());

  // Checks the stored connection and fills "Issue type" with the project's own types.
  // afterSave: run right after Save, so the banner also says the connection was saved.
  async function runConnectionTest(afterSave = false) {
    const saved = afterSave ? 'Connection saved. ' : '';
    clearBanner();
    testBtn.disabled = true;
    const originalLabel = testBtn.textContent;
    testBtn.textContent = 'Testing...';

    try {
      const res = await apiFetch('/api/jira/connection/test', { method: 'POST' });
      if (!res.ok) {
        showBanner('error', `${saved}Connection test failed.`, await extractErrorDetail(res));
        return;
      }
      const result = await res.json();
      const savedTypeFound = fillIssueTypeOptions(result.issue_types);
      showBanner(...testBanner(result, savedTypeFound, afterSave));

      const refreshed = await apiFetch('/api/jira/connection');
      if (refreshed.ok) {
        const data = await refreshed.json();
        if (data.last_tested_at && data.last_test_result === 'ok') {
          lastTestMeta.textContent =
            `Last successful test: ${formatTimestamp(data.last_tested_at)} · ` +
            `project ${data.project_key} · account ${data.account_email}`;
        } else if (data.last_tested_at) {
          lastTestMeta.textContent = `Last test: ${formatTimestamp(data.last_tested_at)} (failed)`;
        }
      }
    } catch (err) {
      showBanner('error', `${saved}Connection test failed.`, err.message || 'Request failed.');
    } finally {
      testBtn.textContent = originalLabel;
      testBtn.disabled = !hasStoredToken;
    }
  }

  try {
    const res = await apiFetch('/api/jira/connection');
    if (res.ok) {
      const data = await res.json();
      applyConnectionState(data);
      // A stored connection: show the connected project's types without pressing the button.
      if (data.has_token) await runConnectionTest();
    } else if (res.status === 403) {
      layout.hidden = true;
      notice.hidden = false;
    }
  } catch {
    // 401 redirect already handled by apiFetch
  }
})();
