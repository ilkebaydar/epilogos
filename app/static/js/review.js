// UI-06 review and export tab (Abdul, WBS-9.2). FR-25–FR-28, FR-31–FR-36.
// GET /api/meetings/{id}/items, GET .../decisions, PATCH /api/items/{id} (only the changed fields;
// null clears a field), POST /api/items/{id}/approve | /reject (all three answer ActionItemOut),
// GET /api/jira/users?q=, POST /api/meetings/{id}/export → {"results": [ExportItemResult]}.
//
// Pending items: priority, assignee and parent are saved as soon as they change. Title and
// description are changed with Edit, and so is every field of an approved item, because saving
// sets it back to pending (FR-27). The API decides about roles and states; this is only the UI.
'use strict';

// --- Rules without DOM access (tests/unit/test_review_page.py runs them in Node) ---------------

// Buttons per item state. Approve on a rejected item undoes a mis-click; only exported is final (FR-27).
const REVIEW_ACTIONS = {
  pending: ['edit', 'reject', 'approve'],
  approved: ['edit', 'reject'],
  rejected: ['approve'],
  exported: [],
};

function reviewActions(state, role) {
  return role === 'Admin' || role === 'Member' ? REVIEW_ACTIONS[state] || [] : [];
}

function countStates(items) {
  const counts = { exported: 0, approved: 0, pending: 0, rejected: 0 };
  for (const item of items) counts[item.state] += 1;
  return counts;
}

function exportLabel(approved) {
  if (!approved) return 'No approved items to export';
  return `Export ${approved} approved item${approved === 1 ? '' : 's'} to Jira`;
}

// PATCH body for an edit: only what differs from `item`. Empty optional fields become null.
function changedFields(item, draft) {
  const patch = {};
  for (const [key, raw] of Object.entries(draft)) {
    let value = typeof raw === 'string' ? raw.trim() : raw;
    if (value === '' && key !== 'title' && key !== 'description') value = null;
    if (value !== item[key]) patch[key] = value;
  }
  return patch;
}

// '' → no parent (task); 'epi-12' → sub-task of EPI-12. At most 32 characters (DB column).
function parseParentKey(text) {
  const key = text.trim().toUpperCase();
  if (!key) return { ok: true, key: null };
  const ok = key.length <= 32 && /^[A-Z][A-Z0-9_]*-[1-9]\d*$/.test(key);
  return { ok, key: ok ? key : null };
}

// 'Elif Yılmaz' → ['elif', 'yilmaz']; [] for a generated label such as "Speaker 2".
function spokenNameParts(name) {
  const plain = (name || '').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/ı/g, 'i');
  if (/^\s*speaker\s+\d+\s*$/.test(plain)) return [];
  return plain.split(/[\s.]+/).filter(Boolean);
}

// Is this Jira user probably the person named in the meeting? The first name must match in full;
// the other parts may be shortened ("Furkan K." → "Furkan Kaya").
function matchesSpokenName(spoken, displayName) {
  const [first, ...rest] = spokenNameParts(spoken);
  const [userFirst, ...userRest] = spokenNameParts(displayName);
  if (!first || first !== userFirst) return false;
  return rest.every((part) => userRest.some((u) => u.startsWith(part)));
}

// Search text used before the user types: the first name, or '' to list the project users.
function spokenNameQuery(name) {
  return spokenNameParts(name).length ? name.trim().split(/\s+/)[0] : '';
}

function assigneeNote(item) {
  return item.assignee_name && !item.jira_account_id ? 'No Jira user chosen: exported unassigned.' : '';
}

// The API also lists items exported earlier (already_exported); only this export is reported.
function summarizeExport(results, items) {
  const titles = new Map(items.map((i) => [i.id, i.title]));
  return {
    created: results.filter((r) => r.status === 'created').map((r) => r.jira_issue_key),
    failed: results.filter((r) => r.status === 'failed').map((r) => ({
      title: titles.get(r.item_id) || 'Unknown item',
      error: (r.error || 'Unknown error').replace(/\.$/, ''),
    })),
  };
}

function issueUrl(siteUrl, key) {
  return /^https:\/\//.test(siteUrl || '')
    ? `${siteUrl.replace(/\/+$/, '')}/browse/${encodeURIComponent(key)}` : null;
}

// --- Page --------------------------------------------------------------------------------------

function initReview() {
  const $ = (id) => document.getElementById(id);
  const meetingId = $('meeting')?.dataset.meetingId;
  if (!meetingId || !$('review-items')) return;
  const base = `/api/meetings/${encodeURIComponent(meetingId)}`;

  const STATE_CHIP = {
    exported: 'bg-indigo-50 text-indigo-700',
    approved: 'bg-emerald-100 text-emerald-800',
    pending: 'bg-slate-100 text-slate-600',
    rejected: 'bg-rose-100 text-rose-700',
  };
  const PRIORITY_CHIP = {
    High: 'bg-rose-100 text-rose-700', Medium: 'bg-amber-100 text-amber-800', Low: 'bg-sky-100 text-sky-800',
  };
  const LABEL = 'block text-sm font-semibold uppercase tracking-wide text-slate-500';
  const INPUT = 'w-full rounded-lg border border-slate-300 bg-white px-4 py-2 focus:border-indigo-500 '
    + 'focus:outline-none focus:ring-2 focus:ring-indigo-200';
  // Keeps its height when empty: a note that appears on blur must not move the button being clicked.
  const NOTE = 'mt-1 min-h-[1.25rem] text-sm';
  const BUTTON = 'rounded-lg border px-4 py-2 font-medium disabled:opacity-50 ';
  const PLAIN_BUTTON = BUTTON + 'border-slate-300 bg-white hover:bg-slate-50';

  let role;
  let siteUrl = '';
  let jobStatus = 'completed';
  let items = [];
  let exporting = false;
  const cards = new Map(); // item id → {node, editing, state, sync(item, force), valid(), showError(text)}
  const queues = new Map(); // item id → promise of the last request in flight

  const findItem = (id) => items.find((i) => i.id === id);
  const canEdit = (item) => reviewActions(item.state, role).includes('edit');

  function showPageError(text) {
    $('review-error').textContent = text;
    $('review-error').hidden = !text;
  }

  async function getJson(path) {
    const res = await apiFetch(path);
    if (!res.ok) throw new Error(await errorMessage(res));
    return res.json();
  }

  // --- Requests for one item run one after the other: a field that is saved when it loses focus
  // --- must reach the API before the Approve click that took the focus away, or saving would set
  // --- the item back to pending. `task(previousOk)` returns whether it succeeded.
  function enqueue(id, task) {
    const run = (queues.get(id) || Promise.resolve(true)).then(task).catch(() => false);
    queues.set(id, run);
    run.then(() => { if (queues.get(id) === run) queues.delete(id); });
    return run;
  }

  // Sends one change of an item and shows the answer. Returns whether it worked.
  async function send(id, path, opts) {
    cards.get(id)?.showError('');
    let message;
    try {
      const res = await apiFetch(`/api/items/${encodeURIComponent(id)}${path}`, opts);
      if (res.ok) {
        applyItem(await res.json());
        return true;
      }
      message = await errorMessage(res);
      // Changed, exported or deleted by someone else: show the current state.
      if (res.status === 404 || res.status === 409) await loadItems().catch(() => {});
    } catch (err) {
      message = networkError(err);
    }
    const item = findItem(id);
    const card = cards.get(id);
    if (item && card && !card.editing) card.sync(item, true);
    if (card) card.showError(message);
    else showPageError(message);
    return false;
  }

  const patchItem = (id, patch) => send(id, '', { method: 'PATCH', body: patch });

  function act(id, action) { // 'approve' | 'reject'
    if (action === 'approve' && !cards.get(id).valid()) return;
    enqueue(id, (previousOk) => previousOk && send(id, `/${action}`, { method: 'POST' }));
  }

  function applyItem(updated) {
    items = items.map((i) => (i.id === updated.id ? updated : i));
    const card = cards.get(updated.id);
    if (card && !card.editing && card.state === updated.state) card.sync(updated);
    else if (card && !card.editing) rebuildCard(updated);
    renderSummary();
  }

  // --- Cards ------------------------------------------------------------------------------------

  function issueKey(key, text = key) {
    const url = issueUrl(siteUrl, key);
    return url
      ? el('a', { href: url, target: '_blank', rel: 'noopener', class: 'font-medium text-indigo-700 hover:underline' }, text)
      : el('span', { class: 'font-medium text-indigo-700' }, key);
  }

  function labelled(text, control, ...more) {
    return el('div', { class: 'min-w-0' }, el('span', { class: LABEL }, text), el('div', { class: 'mt-1' }, control), ...more);
  }

  const fieldGrid = (...cells) => el('div', { class: 'mt-3 grid gap-4 sm:grid-cols-[8rem_1fr_1fr]' }, ...cells);

  function readOnlyFields(item) {
    const note = item.state === 'rejected' ? '' : assigneeNote(item);
    return fieldGrid(
      labelled('Priority', el('span', { class: `rounded-md px-3 py-1 font-semibold ${PRIORITY_CHIP[item.priority] || ''}` }, item.priority)),
      labelled('Jira assignee', el('span', { class: 'break-words' }, item.assignee_name || (item.jira_account_id ? 'Jira user' : 'Unassigned')),
        note && el('p', { class: 'mt-1 text-sm text-slate-500' }, note)),
      labelled('Parent issue', item.parent_issue_key || '— (task)'));
  }

  // Priority, assignee and parent inputs. `onChange(patch)` is called for every valid change.
  function editableFields(item, onChange) {
    const uid = `item-${item.id}`;
    let saved = item;

    const priority = el('select', { 'aria-label': 'Priority' },
      ...['High', 'Medium', 'Low'].map((p) => el('option', { value: p }, p)));
    const paintPriority = () => {
      priority.className = `rounded-md px-2 py-1 font-semibold ${PRIORITY_CHIP[priority.value] || ''}`;
    };
    priority.addEventListener('change', () => { paintPriority(); onChange({ priority: priority.value }); });

    const assignee = assigneeField(`${uid}-assignee`, item, onChange);

    const parent = el('input', {
      type: 'text', class: INPUT, placeholder: 'None — task', autocomplete: 'off', spellcheck: 'false',
      'aria-label': 'Parent issue', 'aria-describedby': `${uid}-parent-note`,
    });
    const parentNote = el('p', { id: `${uid}-parent-note` });
    function paintParent() {
      const { ok, key } = parseParentKey(parent.value);
      parent.setAttribute('aria-invalid', String(!ok));
      parentNote.className = `${NOTE} ${ok ? 'text-slate-500' : 'text-rose-700'}`;
      if (!ok) parentNote.textContent = 'Enter an issue key such as EPI-12, or leave it empty.';
      else parentNote.textContent = key ? `Created as a sub-task of ${key}.` : '';
      return ok;
    }
    parent.addEventListener('change', () => {
      if (!paintParent()) return;
      const { key } = parseParentKey(parent.value);
      parent.value = key || '';
      if (key !== saved.parent_issue_key) onChange({ parent_issue_key: key });
    });

    // Shows the values of `next`. Leaves the input the user is typing in alone, unless `force`
    // (a change was refused, so the old value comes back).
    function sync(next, force = false) {
      saved = next;
      if (force || document.activeElement !== priority) priority.value = next.priority;
      paintPriority();
      assignee.sync(next, force);
      if (force || (document.activeElement !== parent && parent.getAttribute('aria-invalid') !== 'true')) {
        parent.value = next.parent_issue_key || '';
        paintParent();
      }
    }
    sync(item);

    return {
      node: fieldGrid(labelled('Priority', priority), labelled('Jira assignee', assignee.node, assignee.note),
        labelled('Parent issue', parent, parentNote)),
      sync,
      valid() {
        const ok = parseParentKey(parent.value).ok;
        if (!ok) { paintParent(); parent.focus(); }
        return ok;
      },
    };
  }

  // Search box for Jira users (FR-33), a combobox with a listbox. Text that was typed but not
  // chosen from the list is dropped when the box loses focus.
  function assigneeField(uid, item, onChange) {
    let chosen = item; // {assignee_name, jira_account_id}
    let spoken = item.jira_account_id ? null : item.assignee_name; // name heard in the meeting
    let options = [];
    let active = -1;
    let timer = null;
    let request = 0; // answers of older searches are ignored

    const input = el('input', {
      type: 'text', class: INPUT, role: 'combobox', placeholder: 'Search Jira users…', autocomplete: 'off',
      'aria-label': 'Jira assignee', 'aria-autocomplete': 'list', 'aria-expanded': 'false',
      'aria-controls': `${uid}-list`, 'aria-describedby': `${uid}-note`,
    });
    const list = el('ul', { id: `${uid}-list`, role: 'listbox', 'aria-label': 'Jira users' });
    const status = el('p', { role: 'status', class: 'px-3 py-2 text-sm text-slate-500' });
    const popup = el('div', {
      hidden: true,
      class: 'absolute inset-x-0 top-full z-10 mt-1 max-h-72 overflow-auto rounded-lg border border-slate-200 bg-white p-2 shadow-xl',
    }, status, list);
    popup.addEventListener('mousedown', (e) => e.preventDefault()); // keep the focus in the input
    const note = el('p', { id: `${uid}-note`, class: NOTE + ' text-slate-500' });

    function paint() {
      input.value = chosen.assignee_name || (chosen.jira_account_id ? 'Jira user' : '');
      note.textContent = assigneeNote(chosen);
    }

    function close() {
      clearTimeout(timer);
      request += 1;
      popup.hidden = true;
      active = -1;
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
    }

    function choose(option) {
      close();
      const changed = option.name !== chosen.assignee_name || option.accountId !== chosen.jira_account_id;
      chosen = { assignee_name: option.name, jira_account_id: option.accountId };
      paint();
      if (changed) onChange({ ...chosen });
    }

    function setActive(index) {
      active = index;
      [...list.children].forEach((li, i) => {
        li.setAttribute('aria-selected', String(i === active));
        li.classList.toggle('bg-indigo-50', i === active);
      });
      if (active < 0) return input.removeAttribute('aria-activedescendant');
      input.setAttribute('aria-activedescendant', list.children[active].id);
      list.children[active].scrollIntoView({ block: 'nearest' });
    }

    function showOptions(users, message, typed) {
      const rows = users.map((u) => ({
        name: u.display_name, accountId: u.account_id, email: u.email, suggested: matchesSpokenName(spoken, u.display_name),
      })).sort((a, b) => b.suggested - a.suggested);
      if (typed) rows.push({ name: typed, accountId: null, text: `Use “${typed}” without a Jira user` });
      rows.push({ name: null, accountId: null, text: 'Leave unassigned' });
      options = rows;
      status.textContent = message;
      status.hidden = !message;
      list.replaceChildren(...rows.map((row, i) => {
        const li = el('li', { id: `${uid}-option-${i}`, role: 'option', class: 'cursor-pointer rounded-md px-3 py-2 hover:bg-indigo-50' },
          row.text
            ? el('span', { class: 'text-slate-600' }, row.text)
            : [el('span', { class: row.suggested ? 'font-semibold' : '' }, row.name),
              el('span', { class: 'text-sm text-slate-500' }, row.suggested ? ` · suggested from “${spoken}”` : row.email && ` · ${row.email}`)]);
        li.addEventListener('click', () => choose(row));
        return li;
      }));
      // Enter picks a user only when the choice is clear: a suggestion, or the first search result.
      setActive(users.length && (typed || rows[0].suggested) ? 0 : -1);
    }

    async function search(typed) {
      const current = ++request;
      const query = typed || spokenNameQuery(spoken);
      const find = (q) => getJson(`/api/jira/users?q=${encodeURIComponent(q)}`);
      try {
        let users = await find(query);
        if (!typed && query && !users.length && current === request) users = await find('');
        if (current === request) showOptions(users, users.length ? '' : 'No Jira user found.', typed);
      } catch (err) {
        if (current !== request) return;
        showOptions([], err instanceof TypeError ? networkError(err) : err.message, typed);
      }
    }

    function open(delay) {
      const typed = input.value.trim() === (chosen.assignee_name || '') ? '' : input.value.trim();
      clearTimeout(timer);
      request += 1;
      options = [];
      list.replaceChildren();
      setActive(-1);
      status.textContent = 'Searching…';
      status.hidden = false;
      popup.hidden = false;
      input.setAttribute('aria-expanded', 'true');
      timer = setTimeout(() => search(typed), delay);
    }

    input.addEventListener('focus', () => { input.select(); open(0); });
    input.addEventListener('click', () => { if (popup.hidden) open(0); });
    input.addEventListener('input', () => open(250));
    input.addEventListener('blur', () => { close(); paint(); });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (popup.hidden) return open(0);
        if (!options.length) return;
        const step = e.key === 'ArrowDown' ? 1 : -1;
        const from = active < 0 && step < 0 ? 0 : active;
        setActive((from + step + options.length) % options.length);
      } else if (e.key === 'Enter') {
        e.preventDefault(); // never submits the edit form
        if (!popup.hidden && options[active]) choose(options[active]);
      } else if (e.key === 'Escape' && !popup.hidden) {
        e.preventDefault();
        close();
        paint();
      }
    });

    paint();
    return {
      node: el('div', { class: 'relative' }, input, popup),
      note,
      sync(next, force) {
        chosen = { assignee_name: next.assignee_name, jira_account_id: next.jira_account_id };
        if (!next.jira_account_id) spoken = next.assignee_name;
        if (force || document.activeElement !== input) paint();
        else note.textContent = assigneeNote(chosen);
      },
    };
  }

  function cardShell(item, ...content) {
    const error = el('p', { role: 'alert', hidden: true, class: 'mt-3 text-sm text-rose-700' });
    const faded = item.state === 'rejected';
    const node = el('li', {
      tabindex: '-1', 'data-item-id': item.id, 'data-state': item.state,
      class: `rounded-xl border border-slate-200 p-6 focus:outline-none ${faded ? 'bg-slate-50' : 'bg-white'}`,
    }, ...content, error);
    return {
      node,
      state: item.state,
      editing: false,
      sync() {},
      valid: () => true,
      showError(text) { error.textContent = text; error.hidden = !text; },
    };
  }

  function stateChip(item) {
    const name = item.state.charAt(0).toUpperCase() + item.state.slice(1);
    return el('span', { class: `rounded-full px-3 py-1 text-sm font-medium ${STATE_CHIP[item.state]}` }, name);
  }

  function viewCard(item) {
    const actions = reviewActions(item.state, role);
    const rejected = item.state === 'rejected';
    const fields = item.state === 'pending' && actions.length
      ? editableFields(item, (patch) => enqueue(item.id, () => patchItem(item.id, patch))) : null;
    const title = el('h3', { class: `min-w-0 break-words text-lg font-semibold ${rejected ? 'text-slate-500 line-through' : ''}` }, item.title);
    const description = el('p', { class: 'mt-1 whitespace-pre-line break-words text-slate-600' }, item.description);

    const buttons = {
      edit: () => el('button', { type: 'button', class: PLAIN_BUTTON, onclick: () => openEditor(item.id) }, '✎ Edit'),
      reject: () => el('button', {
        type: 'button', class: BUTTON + 'border-rose-300 bg-white text-rose-700 hover:bg-rose-50', onclick: () => act(item.id, 'reject'),
      }, 'Reject'),
      approve: () => el('button', {
        type: 'button', class: BUTTON + 'border-emerald-700 bg-emerald-700 text-white hover:bg-emerald-800', onclick: () => act(item.id, 'approve'),
      }, '✓ Approve'),
    };

    const card = cardShell(item,
      el('div', { class: 'flex items-start justify-between gap-4' }, title,
        el('div', { class: 'flex shrink-0 items-center gap-3' }, stateChip(item),
          item.jira_issue_key && issueKey(item.jira_issue_key, `${item.jira_issue_key} ↗`))),
      description,
      rejected ? el('p', { class: 'mt-1 text-sm text-slate-500' }, 'Kept in the list, not exported.')
        : fields ? fields.node : readOnlyFields(item),
      actions.length > 0 && el('div', { class: 'mt-4 flex flex-wrap items-center justify-between gap-3' },
        el('p', { class: 'text-sm text-slate-500' }, item.state === 'approved' ? 'Editing an approved item sets it back to pending.' : ''),
        el('div', { class: 'ml-auto flex gap-3' }, ...actions.map((a) => buttons[a]()))));
    card.sync = (next, force) => {
      title.textContent = next.title;
      description.textContent = next.description;
      fields?.sync(next, force);
    };
    if (fields) card.valid = fields.valid;
    return card;
  }

  function editCard(item) {
    const draft = {};
    const uid = `item-${item.id}`;
    const title = el('input', { id: `${uid}-title`, type: 'text', required: true, class: INPUT + ' mt-1' });
    title.value = item.title;
    const description = el('textarea', { id: `${uid}-description`, rows: '3', class: INPUT + ' mt-1' });
    description.value = item.description;
    const fields = editableFields(item, (patch) => Object.assign(draft, patch));
    const save = el('button', { type: 'submit', class: BUTTON + 'border-indigo-700 bg-indigo-700 text-white hover:bg-indigo-800' }, 'Save');
    const cancel = el('button', { type: 'button', class: PLAIN_BUTTON, onclick: () => rebuildCard(findItem(item.id)) }, 'Cancel');

    const form = el('form', { novalidate: true, 'aria-label': `Edit “${item.title}”` },
      el('div', { class: 'flex items-end gap-4' },
        el('div', { class: 'flex-1' }, el('label', { for: title.id, class: LABEL }, 'Title'), title), stateChip(item)),
      el('label', { for: description.id, class: LABEL + ' mt-3' }, 'Description'), description,
      fields.node,
      el('div', { class: 'mt-4 flex flex-wrap items-center justify-between gap-3' },
        el('p', { class: 'text-sm text-slate-500' }, item.state === 'approved' ? 'Saving sets this item back to pending.' : ''),
        el('div', { class: 'ml-auto flex gap-3' }, cancel, save)));
    const card = cardShell(item, form);
    card.editing = true;

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (!title.value.trim()) {
        card.showError('The title must not be empty.');
        title.focus();
        return;
      }
      if (!fields.valid()) return;
      const patch = changedFields(item, { ...draft, title: title.value, description: description.value });
      if (!Object.keys(patch).length) return rebuildCard(findItem(item.id));
      form.inert = true;
      const ok = await enqueue(item.id, () => patchItem(item.id, patch));
      form.inert = false;
      if (ok) rebuildCard(findItem(item.id));
    });
    card.focusFirst = () => title.focus();
    return card;
  }

  async function openEditor(id) {
    await queues.get(id); // start from the values that are being saved
    const item = findItem(id);
    if (!item || !canEdit(item) || exporting) return;
    const card = editCard(item);
    cards.get(id)?.node.replaceWith(card.node);
    cards.set(id, card);
    card.focusFirst();
  }

  function rebuildCard(item) {
    const old = cards.get(item.id);
    const hadFocus = old?.node.contains(document.activeElement);
    const card = viewCard(item);
    old?.node.replaceWith(card.node);
    cards.set(item.id, card);
    if (hadFocus) card.node.focus(); // the clicked button is gone; keep keyboard users in place
  }

  function renderItems() {
    const open = new Map([...cards].filter(([, card]) => card.editing));
    cards.clear();
    for (const item of items) {
      // An open edit form survives a reload unless the item can no longer be edited.
      const editor = open.get(item.id);
      cards.set(item.id, editor && editor.state === item.state ? editor : viewCard(item));
    }
    const empty = jobStatus === 'completed' ? 'No action items were found in this meeting.'
      : 'Action items appear here when the meeting has been processed.';
    $('review-items').replaceChildren(...(items.length
      ? items.map((i) => cards.get(i.id).node) : [el('li', { class: 'text-slate-500' }, empty)]));
    renderSummary();
  }

  function renderSummary() {
    const counts = countStates(items);
    $('review-counts').replaceChildren(...Object.entries(counts).filter(([, n]) => n)
      .map(([state, n]) => el('span', { class: `rounded-full px-3 py-1 text-sm font-medium ${STATE_CHIP[state]}` }, `${n} ${state}`)));
    const tab = document.querySelector('[role="tab"][data-tab="review"]');
    if (tab) tab.textContent = `Review items (${items.length})`;
    $('review-export').textContent = exporting ? 'Exporting…' : exportLabel(counts.approved);
    $('review-export').disabled = exporting || !counts.approved;
    const retry = $('review-retry');
    if (retry) retry.disabled = exporting || !counts.approved;
  }

  function renderDecisions(decisions) {
    $('review-decisions').replaceChildren(...(decisions.length
      ? decisions.map((d) => el('li', { class: 'py-4' },
        el('p', { class: 'break-words font-semibold' }, d.statement),
        el('p', { class: 'mt-1 break-words text-sm text-slate-600' }, d.rationale ? `Rationale: ${d.rationale}` : 'No rationale given.')))
      : [el('li', { class: 'py-4 text-slate-500' }, jobStatus === 'completed'
        ? 'No decisions were found in this meeting.' : 'Decisions appear here when the meeting has been processed.')]));
  }

  async function loadItems() {
    items = await getJson(`${base}/items`);
    renderItems();
  }

  // --- Export (FR-31–FR-36) ---------------------------------------------------------------------

  function showResult(kind, content, withRetry) {
    const box = $('review-result');
    const colours = kind === 'ok' ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : 'border-amber-300 bg-amber-100 text-amber-900';
    box.className = `mb-6 flex flex-wrap items-center justify-between gap-4 rounded-lg border px-5 py-4 ${colours}`;
    const retry = withRetry && el('button', {
      id: 'review-retry', type: 'button', class: PLAIN_BUTTON + ' text-slate-900', onclick: exportApproved,
    }, '↻ Retry the export');
    box.replaceChildren(el('div', { class: 'min-w-0 flex-1 break-words' }, ...content), ...(retry ? [retry] : []));
    box.hidden = false;
  }

  function showExportResult({ created, failed }) {
    if (!created.length && !failed.length) {
      return showResult('warning', ['Nothing was exported: there are no approved items.'], false);
    }
    const content = [el('strong', {}, 'Last export: ')];
    if (created.length) {
      created.forEach((key, i) => content.push(i ? ', ' : null, issueKey(key)));
      content.push(' created. ');
    }
    if (failed.length) {
      content.push(el('strong', {}, `${plural(failed.length, 'item')} ${failed.length === 1 ? 'was' : 'were'} not exported: `));
      failed.forEach((f, i) => content.push(i ? '; ' : null, `“${f.title}” — ${f.error}`));
      content.push(failed.length === 1 ? '. It stays approved.' : '. They stay approved.');
    }
    showResult(failed.length ? 'warning' : 'ok', content, failed.length > 0);
  }

  async function exportApproved() {
    if (exporting) return;
    // An exported item is final, so never export the old text of an item that is being edited.
    const open = items.find((i) => i.state === 'approved' && cards.get(i.id)?.editing);
    if (open) {
      cards.get(open.id).showError('Save or cancel this edit before exporting.');
      cards.get(open.id).focusFirst();
      return;
    }
    exporting = true;
    showPageError('');
    $('review-items').inert = true;
    renderSummary();
    let show;
    try {
      await Promise.all(queues.values());
      const before = items;
      const res = await apiFetch(`${base}/export`, { method: 'POST' });
      if (res.ok) {
        const summary = summarizeExport((await res.json()).results, before);
        show = () => showExportResult(summary);
      } else {
        const message = await errorMessage(res);
        show = () => showResult('warning', [el('strong', {}, 'The export failed: '), message], true);
      }
    } catch (err) {
      // The server may have created some issues before the connection was lost; FR-35 makes
      // exporting again safe.
      const message = networkError(err);
      show = () => message && showResult('warning', [el('strong', {}, 'The connection was lost during the export. '),
        'Items that were already created are shown as exported. Exporting again creates no duplicates.'], true);
    }
    try {
      await loadItems();
    } catch (err) {
      showPageError('The items could not be reloaded: ' + (err.message || ''));
    }
    exporting = false;
    $('review-items').inert = false;
    show();
    renderSummary();
  }

  $('review-export').addEventListener('click', exportApproved);

  // --- Start ------------------------------------------------------------------------------------

  async function start() {
    const user = await getCurrentUser();
    role = user.role;
    // Only Admins may read the connection; other roles see issue keys without a link.
    const [connection, meeting] = await Promise.all([
      role === 'Admin' ? getJson('/api/jira/connection').catch(() => null) : null,
      getMeeting(meetingId).catch(() => null),
    ]);
    siteUrl = connection?.site_url || '';
    jobStatus = meeting?.job_status || 'completed';
    await Promise.all([
      loadItems().catch((err) => {
        $('review-items').replaceChildren();
        showPageError('The action items could not be loaded: ' + err.message);
      }),
      getJson(`${base}/decisions`).then(renderDecisions).catch((err) => {
        $('review-decisions').replaceChildren(el('li', { class: 'py-4 text-rose-700' }, 'The decisions could not be loaded: ' + err.message));
      }),
    ]);
  }

  start().catch((err) => {
    $('review-items').replaceChildren();
    $('review-decisions').replaceChildren();
    showPageError(networkError(err));
  });
}

if (typeof document !== 'undefined') initReview();
