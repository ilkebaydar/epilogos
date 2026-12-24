"""End to end (WBS-12.3): upload → job completes → review → export, in one run.

Everything goes through the real API, worker and PostgreSQL:
- FFmpeg makes an MP4, and it goes through the upload endpoint with the real ``probe``.
- The worker runs the real stages (``PIPELINE_RUNNERS``): FFmpeg preprocessing, the stub
  transcription and diarization, masking, and extraction through the real LLM client.
- The review endpoints edit, approve and reject, and the export endpoint sends to Jira.

Only the network is replaced: ``FakeLLM`` answers the LLM client (tests/acceptance/steps/
extraction.py), and ``FakeJira`` answers the Jira client (tests/acceptance/steps/jira.py). The
acceptance scenarios check each step on its own; this test checks that they fit together.
"""

import shutil
import subprocess
import types
from pathlib import Path

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.api import meetings
from app.core.config import get_settings
from app.services import jira_client, llm_client
from app.workers.runners import PIPELINE_RUNNERS
from app.workers.tasks import drain_queue
from tests.acceptance.steps.extraction import FakeLLM
from tests.acceptance.steps.jira import GOOD_TOKEN, SITE, FakeJira

FFMPEG = shutil.which("ffmpeg")
SECONDS = 22  # the stub transcript runs to 21 s
STUB_EMAIL = "alice@example.com"  # said in the stub transcript; must be masked everywhere

pytestmark = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg is not installed")


@pytest.fixture
def recording(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    get_settings.cache_clear()
    monkeypatch.setattr(meetings, "kick_worker", lambda: None)  # the test drains the queue
    path = tmp_path / "sprint-review.mp4"
    subprocess.run(
        [FFMPEG, "-nostdin", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"color=c=black:s=64x64:d={SECONDS}",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={SECONDS}",
         "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(path)],
        check=True, capture_output=True, timeout=60,
    )
    yield path
    get_settings.cache_clear()


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    fake = FakeLLM()
    fake.answer = {
        "action_items": [
            {"title": "Fix the login bug", "description": "On the payment page, by Friday.",
             "priority": "High", "assignee_name": "Speaker 2"},
            {"title": "Send the release notes", "description": "After the meeting.",
             "priority": "Low", "assignee_name": None},
        ],
        "decisions": [{"statement": "Move the demo to next Tuesday.", "rationale": None}],
    }

    def settings():
        return get_settings().model_copy(update={
            "inference_mode": "cloud",
            "inference_api_key": SecretStr("fake-llm-key"),
            "inference_api_base": "http://fake-llm.test/v1",
            "llm_model": "fake-model",
        })

    def client(timeout: float) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(fake.handle), timeout=timeout)

    monkeypatch.setattr(llm_client, "get_settings", settings)
    monkeypatch.setattr(llm_client, "httpx", types.SimpleNamespace(Client=client))
    return fake


def _use_fake_jira(monkeypatch: pytest.MonkeyPatch) -> FakeJira:
    """Jira goes to FakeJira. Switched on after processing: it sets INFERENCE_MODE=cloud, which
    the Jira client needs to send requests and which must not reach the pipeline stages."""
    jira = FakeJira(users=[{"accountId": "acc-furkan", "displayName": "Furkan K.",
                            "active": True}])

    def build_client(cfg):
        return httpx.Client(base_url=cfg.site_url.rstrip("/"),
                            auth=httpx.BasicAuth(cfg.account_email, cfg.api_token),
                            transport=httpx.MockTransport(jira.handle))

    monkeypatch.setattr(jira_client, "_build_client", build_client)
    monkeypatch.setattr(jira_client, "_sleep", lambda _seconds: None)
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("JIRA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    return jira


async def test_upload_process_review_and_export(
    db, db_client, make_user, auth_headers, recording: Path, fake_llm: FakeLLM,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    member = auth_headers(await make_user("Member"))
    admin = auth_headers(await make_user("Admin"))

    # 1. Upload: a meeting and a queued job.
    with recording.open("rb") as file:
        upload = await db_client.post(
            "/api/meetings", data={"title": "Sprint review"},
            files={"file": (recording.name, file, "video/mp4")}, headers=member,
        )
    assert upload.status_code == 201, upload.text
    base = f"/api/meetings/{upload.json()['id']}"
    assert (await db_client.get(f"{base}/job", headers=member)).json()["status"] == "queued"

    # 2. Processing: the worker runs every stage.
    await drain_queue(db, runners=PIPELINE_RUNNERS)
    job = (await db_client.get(f"{base}/job", headers=member)).json()
    assert job["status"] == "completed", job

    # 3. Transcript: masked, in order, with speakers; nothing unmasked reached the LLM.
    segments = (await db_client.get(f"{base}/transcript", headers=member)).json()
    assert [s["start_ms"] for s in segments] == sorted(s["start_ms"] for s in segments)
    assert {s["speaker_name"] for s in segments} == {"Speaker 1", "Speaker 2"}
    text = " ".join(s["masked_text"] for s in segments)
    assert STUB_EMAIL not in text and "[e-mail masked]" in text
    assert fake_llm.requests and STUB_EMAIL not in fake_llm.sent_text()

    # 4. Review: choose a Jira user and approve one item, reject the other.
    jira = _use_fake_jira(monkeypatch)
    connection = {"site_url": SITE, "account_email": "admin@example.com",
                  "api_token": GOOD_TOKEN, "project_key": "EPI"}
    saved = await db_client.put("/api/jira/connection", json=connection, headers=admin)
    assert saved.status_code == 200, saved.text

    items = {i["title"]: i for i in (await db_client.get(f"{base}/items", headers=member)).json()}
    assert set(items) == {"Fix the login bug", "Send the release notes"}
    assert all(i["state"] == "pending" for i in items.values())
    (furkan,) = (await db_client.get("/api/jira/users", params={"q": "Fur"},
                                     headers=member)).json()
    fix, notes = items["Fix the login bug"]["id"], items["Send the release notes"]["id"]
    edit = await db_client.patch(f"/api/items/{fix}", headers=member, json={
        "assignee_name": furkan["display_name"], "jira_account_id": furkan["account_id"]})
    assert edit.status_code == 200, edit.text
    assert (await db_client.post(f"/api/items/{fix}/approve", headers=member)).status_code == 200
    assert (await db_client.post(f"/api/items/{notes}/reject", headers=member)).status_code == 200
    decisions = (await db_client.get(f"{base}/decisions", headers=member)).json()
    assert [d["statement"] for d in decisions] == ["Move the demo to next Tuesday."]

    # 5. Export: one Jira issue, for the approved item only.
    export = await db_client.post(f"{base}/export", headers=member)
    assert export.status_code == 200, export.text
    (result,) = export.json()["results"]
    assert result["item_id"] == fix and result["status"] == "created"
    (issue,) = jira.created
    assert issue["fields"]["summary"] == "Fix the login bug"
    assert issue["fields"]["assignee"] == {"accountId": "acc-furkan"}

    after = {i["id"]: i for i in (await db_client.get(f"{base}/items", headers=member)).json()}
    assert after[fix]["state"] == "exported"
    assert after[fix]["jira_issue_key"] == result["jira_issue_key"] == issue["key"]
    assert after[notes]["state"] == "rejected" and after[notes]["jira_issue_key"] is None
