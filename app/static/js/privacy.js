// Opens the KVKK privacy notice (Yunus, WBS-11.1) from any [data-open-privacy] link or button:
// the footer link and the links in the register form. An opener with
// data-privacy-check="<checkbox id>" lets "I have read it" tick that box; from the footer the
// button only closes the dialog. Closing returns the focus to the opener (native <dialog>).
'use strict';

(function initPrivacy() {
  const dialog = document.getElementById('privacy-dialog');
  if (!dialog) return;
  let checkId = null; // the box "I have read it" ticks, if any

  document.addEventListener('click', (e) => {
    const opener = e.target.closest('[data-open-privacy]');
    if (!opener) return;
    e.preventDefault();
    checkId = opener.dataset.privacyCheck || null;
    if (!dialog.open) dialog.showModal();
  });

  const close = () => dialog.close();
  document.getElementById('privacy-close').addEventListener('click', close);
  document.getElementById('privacy-dismiss').addEventListener('click', close);
  document.getElementById('privacy-read').addEventListener('click', () => {
    const box = checkId && document.getElementById(checkId);
    if (box && !box.checked) {
      box.checked = true;
      box.dispatchEvent(new Event('change', { bubbles: true })); // updates Create account
    }
    close();
  });
  // A click on the backdrop (outside the dialog box) closes it, like Escape.
  dialog.addEventListener('click', (e) => { if (e.target === dialog) close(); });
})();
