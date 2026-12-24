"""WBS-11.1 guest mode, register consent and the KVKK privacy notice (UI redesign, part B).

A visitor without an account may look at the upload page; pressing Upload asks them to log in or
register in a dialog, and the chosen file and title stay. Registering needs the privacy notice
(and, in cloud mode, consent to processing outside Türkiye) ticked; nothing about the consent is
sent to the API. The notice text lives in one partial, used by the register form and the footer.
"""

import json
import re
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest

from app.core.config import get_settings
from tests.unit.test_ui_polish import (
    APP_PAGES,
    JS_DIR,
    NODE,
    TEMPLATES,
    _Page,
    classes,
    page,
    run_js,
    text_of,
)

LOGIN_JS = JS_DIR / "login.js"


@pytest.fixture
def mode(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Render pages with another INFERENCE_MODE: ``mode("cloud")`` then ``page(...)``."""

    def use(name: str) -> None:
        monkeypatch.setenv("INFERENCE_MODE", name)
        get_settings.cache_clear()

    yield use
    get_settings.cache_clear()


def run_js_async(files: list[str], setup: str, expression: str) -> Any:
    """Like ``run_js`` but runs ``setup`` first (fake window/fetch) and awaits ``expression``."""
    if NODE is None:
        pytest.skip("node is not installed")
    loads = "".join(
        f"vm.runInThisContext(fs.readFileSync({json.dumps(str(JS_DIR / f))}, 'utf8'));"
        for f in files
    )
    script = (
        "const vm = require('vm'), fs = require('fs');"
        + f"vm.runInThisContext({json.dumps(setup)});"
        + loads
        + "(async () => { let out;"
        + f"try {{ out = {{ value: await vm.runInThisContext({json.dumps(expression)}) }}; }}"
        + " catch (e) { out = { error: String(e.message || e) }; }"
        + " out.assigned = globalThis.assigned || null; out.calls = globalThis.calls || [];"
        + " process.stdout.write(JSON.stringify(out)); })();"
    )
    done = subprocess.run(
        [NODE, "-e", script], capture_output=True, check=False, encoding="utf-8", timeout=30
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def fake_browser(pathname: str) -> str:
    """A window at ``pathname`` whose every request answers 401 (no session)."""
    return (
        "globalThis.calls = []; globalThis.assigned = null;"
        f"globalThis.window = {{ location: {{ pathname: {json.dumps(pathname)},"
        " search: '', hash: '', origin: 'http://test',"
        " assign: (u) => { globalThis.assigned = u; } } };"
        "globalThis.fetch = async (path) => { globalThis.calls.push(String(path));"
        " return { status: 401, ok: false, json: async () => ({}) }; };"
    )


# --- 10. login page: look around first ------------------------------------------------------


def test_login_page_offers_to_look_around_without_an_account() -> None:
    html, p = page("/login")
    link = p.by_id["guest-link"]
    assert link["_tag"] == "a" and link["href"] == "/upload"
    assert text_of(p, "guest-link") == "Look around first, without an account"
    assert {"border-stone-300", "bg-white"} <= classes(link)  # a secondary button
    assert text_of(p, "auth-or") == "or"
    # Under the form: after the login form, before the end of the column.
    assert html.index('id="login-form"') < html.index('id="auth-or"') < html.index('id="guest-link"')


# --- 11. guest mode: api.js, top bar, upload dialog -----------------------------------------


def test_only_the_upload_page_allows_guests() -> None:
    assert run_js(["api.js"], "['/upload', '/', '/login', '/admin/users', '/upload/x']"
                  ".map(allowsGuest)") == [True, False, False, False, False]


def test_on_the_upload_page_a_401_from_me_means_guest_not_a_redirect() -> None:
    out = run_js_async(["api.js"], fake_browser("/upload"), "getCurrentUser()")
    assert out.get("error") is None
    assert out["value"] is None  # null user = guest
    assert out["assigned"] is None  # no redirect to /login
    assert out["calls"] == ["/api/auth/me", "/api/auth/refresh"]  # refresh still tried first


@pytest.mark.parametrize("pathname", ["/", "/admin/users", "/meetings/abc/progress"])
def test_every_other_page_still_redirects_to_login(pathname: str) -> None:
    out = run_js_async(["api.js"], fake_browser(pathname), "getCurrentUser()")
    assert out["error"] == "Not logged in"
    assert out["assigned"].startswith("/login?next=")


def test_other_api_calls_on_the_upload_page_still_redirect() -> None:
    out = run_js_async(["api.js"], fake_browser("/upload"), "apiFetch('/api/meetings')")
    assert out["error"] == "Not logged in"
    assert out["assigned"] == "/login?next=%2Fupload"


def test_the_user_can_be_loaded_again_after_logging_in() -> None:
    out = run_js_async(
        ["api.js"], fake_browser("/upload"),
        "getCurrentUser().then(() => { resetCurrentUser(); return getCurrentUser(); })",
    )
    assert out["value"] is None
    assert out["calls"].count("/api/auth/me") == 2


def test_top_bar_has_hidden_guest_parts() -> None:
    html, p = page("/")
    chip = p.by_id["guest-chip"]
    assert "hidden" in chip and text_of(p, "guest-chip") == "Guest"
    assert {"bg-stone-100", "text-stone-700", "rounded-full"} <= classes(chip)  # the queued chip
    assert "hidden" in p.by_id["guest-actions"]
    login = p.by_id["guest-login"]
    assert login["href"] == "/login?next=%2Fupload" and text_of(p, "guest-login") == "Log in"
    register = p.by_id["guest-register"]
    assert register["href"] == "/login?next=%2Fupload#register"
    assert text_of(p, "guest-register") == "Register"
    assert {"bg-brand-700", "text-white"} <= classes(register)
    # The signed-in parts sit in one box that guest mode hides.
    start = html.index('id="user-box"')
    assert start < html.index('id="user-avatar"') < html.index('id="logout"')
    assert p.by_id["main-nav"]["_tag"] == "nav"


def test_top_bar_script_turns_a_missing_user_into_guest_mode() -> None:
    src = (JS_DIR / "topbar.js").read_text(encoding="utf-8")
    assert "if (!user)" in src
    for part in ("guest-chip", "guest-actions", "user-box", "main-nav"):
        assert part in src
    assert "renderTopbar" in src  # called again after the guest logs in


def test_upload_page_says_the_guest_keeps_the_file() -> None:
    _, p = page("/upload")
    notice = p.by_id["guest-notice"]
    assert "hidden" in notice
    assert text_of(p, "guest-notice") == (
        "You are looking around as a guest. Pick a recording and press Upload: we will ask you "
        "to log in or register first, and your file stays here."
    )


def test_upload_page_has_the_guest_login_dialog() -> None:
    html, p = page("/upload")
    dialog = p.by_id["guest-dialog"]
    assert dialog["_tag"] == "dialog" and dialog["aria-labelledby"] == "guest-dialog-title"
    assert text_of(p, "guest-dialog-title") == "Log in to start processing"
    assert text_of(p, "guest-dialog-text") == (
        "Your file and title stay on this page. After you log in, the upload starts."
    )
    assert p.by_id["guest-dialog-close"]["aria-label"] == "Close"
    for part in ("guest-login-form", "guest-login-email", "guest-login-password",
                 "guest-register-form", "guest-register-email", "guest-register-password",
                 "guest-register-privacy", "guest-login-error", "guest-register-error"):
        assert part in p.by_id, part
    assert text_of(p, "guest-login-submit") == "Log in and upload"
    assert text_of(p, "guest-register-submit") == "Register and upload"
    # login.js (the shared form logic) loads before upload.js.
    assert html.index("/static/js/login.js") < html.index("/static/js/upload.js")


def test_login_page_and_dialog_use_one_forms_partial() -> None:
    assert (TEMPLATES / "partials" / "auth_forms.html").is_file()
    for name in ("login.html", "upload.html"):
        assert '"partials/auth_forms.html"' in (TEMPLATES / name).read_text(encoding="utf-8")
    assert 'id="login-form"' not in (TEMPLATES / "login.html").read_text(encoding="utf-8")


def test_upload_js_asks_a_guest_to_log_in_instead_of_uploading() -> None:
    src = (JS_DIR / "upload.js").read_text(encoding="utf-8")
    assert "setupAuthForms({" in src and "prefix: 'guest-'" in src
    assert "showModal()" in src
    assert "startUpload()" in src  # after logging in the upload starts directly
    assert "resetCurrentUser()" in src


# --- 12. register: privacy notice and consent -----------------------------------------------

PRIVACY_TEXT = (
    "I have read the Privacy Notice (KVKK Aydınlatma Metni) and I understand how my recordings "
    "and data are processed."
)
ABROAD_TEXT = (
    "I agree that my recordings are processed by a cloud speech service outside Türkiye "
    "(explicit consent, details). Required in cloud mode."
)


def _consent_box(p: _Page, box_id: str) -> dict[str, str]:
    box = p.by_id[box_id]
    assert box["_tag"] == "input" and box["type"] == "checkbox"
    assert "data-consent" in box
    assert "name" not in box  # never sent with a form
    return box


@pytest.mark.parametrize("name", ["stub", "local", "cloud"])
def test_register_asks_to_read_the_privacy_notice(mode: Any, name: str) -> None:
    mode(name)
    html, p = page("/login")
    _consent_box(p, "register-privacy")
    assert text_of(p, "register-privacy-label") == PRIVACY_TEXT
    label = html.split('id="register-privacy-label"', 1)[1].split("</div>", 1)[0]
    assert "data-open-privacy" in label
    assert p.by_id["register-privacy"]["aria-labelledby"] == "register-privacy-label"
    assert "disabled" in p.by_id["register-submit"]
    # The box comes after the password and before the button.
    assert (html.index('id="register-password"') < html.index('id="register-privacy"')
            < html.index('id="register-submit"'))


def test_cloud_mode_asks_for_consent_to_processing_abroad(mode: Any) -> None:
    mode("cloud")
    html, p = page("/login")
    _consent_box(p, "register-abroad")
    assert text_of(p, "register-abroad-label") == ABROAD_TEXT
    label = html.split('id="register-abroad-label"', 1)[1].split("</div>", 1)[0]
    assert "data-open-privacy" in label
    assert p.by_id["register-abroad"]["aria-labelledby"] == "register-abroad-label"


@pytest.mark.parametrize("name", ["stub", "local"])
def test_other_modes_do_not_show_the_abroad_consent(mode: Any, name: str) -> None:
    mode(name)
    _, p = page("/login")
    assert "register-abroad" not in p.by_id


def test_create_account_waits_for_every_shown_box() -> None:
    cases = [
        {"emailOk": True, "pwOk": True, "consents": [True]},
        {"emailOk": True, "pwOk": True, "consents": [True, True]},
        {"emailOk": True, "pwOk": True, "consents": [True, False]},
        {"emailOk": True, "pwOk": True, "consents": [False]},
        {"emailOk": False, "pwOk": True, "consents": [True]},
        {"emailOk": True, "pwOk": False, "consents": [True]},
    ]
    assert run_js(["login.js"], "a.map(registerReady)", *cases) == [
        True, True, False, False, False, False,
    ]


def test_the_hint_says_which_boxes_are_missing() -> None:
    assert run_js(["login.js"], "[consentHint(1, 1), consentHint(2, 2)]") == ["", ""]
    assert run_js(["login.js"], "consentHint(1, 0)") == "Tick the box above to create an account."
    assert run_js(["login.js"], "[consentHint(2, 0), consentHint(2, 1)]") == [
        "Tick both boxes above to create an account.",
        "Tick both boxes above to create an account.",
    ]


def test_the_consent_is_not_sent_to_the_api() -> None:
    src = LOGIN_JS.read_text(encoding="utf-8")
    assert re.search(
        r"apiFetch\('/api/auth/register', \{ method: 'POST', body: \{ email, password \} \}\)", src
    )
    assert "consent" not in src.split("/api/auth/register", 1)[1].split("\n", 1)[0].lower()
    assert "localStorage" not in src and "document.cookie" not in src


def test_login_page_scripts_load_without_a_page() -> None:
    # Pure helpers at the top, page setup only when a document exists (as in progress.js).
    assert run_js(["login.js"], "typeof setupAuthForms") == "function"


# --- the privacy notice: one partial, used by the register form and the footer --------------


def test_the_notice_text_lives_in_one_partial() -> None:
    notice = (TEMPLATES / "partials" / "privacy_notice.html").read_text(encoding="utf-8")
    for heading in ("1. Data controller", "2. Data we process", "3. Why we process it",
                    "4. Sensitive information is masked", "5. Transfer abroad",
                    "6. How long we keep it", "7. Your rights (KVKK Art. 11)"):
        assert heading in notice, heading
    assert notice.count("[CONTACT E-MAIL]") == 2  # left for the team to fill in
    others = [f.name for f in TEMPLATES.rglob("*.html")
              if f.name != "privacy_notice.html" and "KVKK Art. 11" in f.read_text("utf-8")]
    assert others == []


@pytest.mark.parametrize("path", ["/login", *APP_PAGES])
def test_every_page_has_the_notice_dialog_once(path: str) -> None:
    html, p = page(path)
    assert html.count('id="privacy-dialog"') == 1
    dialog = p.by_id["privacy-dialog"]
    assert dialog["_tag"] == "dialog" and dialog["aria-labelledby"] == "privacy-title"
    assert text_of(p, "privacy-title") == "Privacy Notice"
    assert text_of(p, "privacy-read") == "I have read it"
    assert p.by_id["privacy-close"]["aria-label"] == "Close"
    assert "/static/js/privacy.js" in html


@pytest.mark.parametrize("path", APP_PAGES)
def test_the_footer_link_opens_the_notice(path: str) -> None:
    html, _ = page(path)
    link = re.search(r'<a [^>]*>Privacy notice \(KVKK\)</a>', html)
    assert link and "data-open-privacy" in link.group(0)
    assert "/login#register" not in link.group(0)


def test_privacy_script_opens_the_dialog_and_ticks_the_box() -> None:
    src = (JS_DIR / "privacy.js").read_text(encoding="utf-8")
    assert "showModal()" in src
    assert "data-privacy-check" in src or "privacyCheck" in src


# --- review points (Gemini, checked) ----------------------------------------------------------


def test_no_button_inside_a_label() -> None:
    # A <button> inside a <label> is invalid HTML and confuses screen readers.
    src = (TEMPLATES / "partials" / "auth_forms.html").read_text(encoding="utf-8")
    for label in re.findall(r"<label\b.*?</label>", src, re.DOTALL):
        assert "<button" not in label, label[:80]


def test_the_notice_text_can_be_scrolled_with_the_keyboard() -> None:
    _, p = page("/login")
    body = p.by_id["privacy-body"]
    assert body["tabindex"] == "0" and "overflow-auto" in classes(body)


def test_the_guest_button_may_wrap_on_narrow_screens() -> None:
    _, p = page("/login")
    assert {"min-h-12", "text-center"} <= classes(p.by_id["guest-link"])
    assert "h-12" not in classes(p.by_id["guest-link"])


def test_upload_js_locks_the_form_while_the_user_is_loaded_after_login() -> None:
    src = (JS_DIR / "upload.js").read_text(encoding="utf-8")
    after = src.split("async function afterGuestLogin()", 1)[1].split("\n  }\n", 1)[0]
    assert after.index("setState({ isBusy: true })") < after.index("await getCurrentUser()")
    assert "if (!$('guest-dialog').open)" in src  # never showModal() on an open dialog
    expired = src.split("if (me.status === 401) {", 1)[1].split("return openGuestDialog()", 1)[0]
    assert "resetCurrentUser()" in expired and "renderTopbar" in expired


def test_register_cannot_be_sent_twice_and_the_hint_is_written_only_when_it_changes() -> None:
    src = LOGIN_JS.read_text(encoding="utf-8")
    assert "registerBusy" in src
    assert "disabled = registerBusy || !registerReady(" in src
    assert "if (hint.textContent !== text)" in src
