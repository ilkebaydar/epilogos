"""WBS-12.4: after a full run, no spoken secret and no Jira token is left in the database, the logs,
the LLM request or Jira (FR-20, FR-21, NFR-02, NFR-04).

The whole chain runs on PostgreSQL: the real stages, the review API, the Jira connection and the
export. Replaced: FFmpeg, the transcription (so the test decides what was "said"), and the network
(``FakeLLM``, ``FakeJira``). Then **every row of every table** and every log record is scanned, so a
new table or column is covered without changing this file.
"""

import logging
import types
import wave
from pathlib import Path

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.base import Base
from app.db.models import Job, MediaFile
from app.pipeline.types import AudioChunk, RawSegment
from app.services import jira_client, llm_client
from app.workers import runners
from app.workers.tasks import run_job
from tests.acceptance.steps.extraction import FakeLLM
from tests.acceptance.steps.jira import GOOD_TOKEN, SITE, FakeJira

# What is said in the meeting, and the part of it that must not be found anywhere afterwards.
SAID = [
    ("Please send the notes to alice.kaya@example.org today.", "alice.kaya@example.org"),
    ("You can also ask team lead at example dot net.", "team lead at example dot net"),
    ("The staging password is, hunter2, please change it.", "hunter2"),
    ("Password, Kedi2024! for the demo.", "Kedi2024"),
    ("The token is, abc123def456ghi.", "abc123def456ghi"),
    ("The API key is s k dash demo1234567890abcdef.", "demo1234567890abcdef"),
    ("And the other key is sk-FAKEz9y8x7w6v5u4t3s2r1q0.", "sk-FAKEz9y8x7w6v5u4t3s2r1q0"),
    ("Furkan fixes the login bug by Friday.", None),
    # One sentence that speech-to-text cut at a pause: cue and value in two segments.
    ("The database password is", None),
    ("Harbor42, write it down.", "Harbor42"),
]
SPOKEN_SECRETS = [secret for _, secret in SAID if secret]
EDIT_SECRET = "Edit3dSecret77"  # typed by a reviewer


def _write_wav(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16_000)
        out.writeframes(b"\x00\x00" * 16_000)


def _fake_extract_audio(_: Path, work_dir: Path, *, chunk_for_cloud: bool) -> list[AudioChunk]:
    _write_wav(Path(work_dir) / "audio.wav")
    return [AudioChunk(path=Path(work_dir) / "audio.wav", offset_ms=0)]


@pytest.fixture
def transcription(monkeypatch: pytest.MonkeyPatch) -> None:
    """Says ``SAID``; the first attempt fails with an error that quotes a secret."""
    calls = {"n": 0}

    def transcribe(_: list[AudioChunk]) -> list[RawSegment]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError(f"cannot parse: {SAID[2][0]}")
        return [
            RawSegment(start_ms=i * 3000, end_ms=i * 3000 + 2500, text=line)
            for i, (line, _) in enumerate(SAID)
        ]

    monkeypatch.setattr(runners, "extract_audio", _fake_extract_audio)
    monkeypatch.setattr(runners, "transcribe", transcribe)


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    """An LLM that puts secrets in its answer (AC-39)."""
    fake = FakeLLM()
    fake.answer = {
        "action_items": [
            {"title": "Fix the login bug", "description": f"Log in first: {SAID[2][0]}",
             "priority": "High", "assignee_name": "Furkan"},
        ],
        "decisions": [{"statement": "Rotate the demo key", "rationale": SAID[5][0]}],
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
    jira = FakeJira()

    def build_client(cfg):
        return httpx.Client(
            base_url=cfg.site_url.rstrip("/"),
            auth=httpx.BasicAuth(cfg.account_email, cfg.api_token),
            transport=httpx.MockTransport(jira.handle),
        )

    monkeypatch.setattr(jira_client, "_build_client", build_client)
    monkeypatch.setattr(jira_client, "_sleep", lambda _seconds: None)
    monkeypatch.setenv("INFERENCE_MODE", "cloud")  # the stub mode would not send to Jira
    monkeypatch.setenv("JIRA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    return jira


async def _database_text(db: AsyncSession) -> dict[str, str]:
    """Every row of every table as PostgreSQL prints it, per table."""
    dump = {}
    for table in Base.metadata.sorted_tables:
        rows = (await db.execute(text(f'select t::text from "{table.name}" t'))).scalars()
        dump[table.name] = "\n".join(rows)
    return dump


def _log_text(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(f"{r.getMessage()} {r.args!r} {r.exc_text or ''}" for r in caplog.records)


async def test_no_secret_is_left_after_a_full_run(
    db: AsyncSession, db_client: httpx.AsyncClient, make_user, make_meeting, auth_headers,
    transcription: None, llm: FakeLLM, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    owner, admin = await make_user("Member"), await make_user("Admin")
    meeting = await make_meeting(owner)
    recording = tmp_path / str(meeting.id) / "original.wav"
    _write_wav(recording)
    job = Job(meeting_id=meeting.id, status="queued", stage_attempts={})
    db.add_all([job, MediaFile(
        meeting_id=meeting.id, kind="original", storage_path=str(recording), format="wav",
        size_bytes=recording.stat().st_size, duration_s=1.0,
    )])
    await db.flush()

    # Process, with one failed attempt on the way.
    assert await run_job(db, job.id, runners=runners.PIPELINE_RUNNERS) == "completed"
    assert job.stage_attempts["transcribing"] == 2

    # Review and export.
    jira = _use_fake_jira(monkeypatch)
    member = auth_headers(owner)
    saved = await db_client.put(
        "/api/jira/connection", headers=auth_headers(admin),
        json={"site_url": SITE, "account_email": "admin@example.com", "api_token": GOOD_TOKEN,
              "project_key": "EPI"},
    )
    assert saved.status_code == 200, saved.text
    (item,) = (await db_client.get(f"/api/meetings/{meeting.id}/items", headers=member)).json()
    edit = await db_client.patch(
        f"/api/items/{item['id']}", headers=member,
        json={"title": f"Fix the login bug, password, {EDIT_SECRET}"},
    )
    assert edit.status_code == 200, edit.text
    approved = await db_client.post(f"/api/items/{item['id']}/approve", headers=member)
    assert approved.status_code == 200, approved.text
    export = await db_client.post(f"/api/meetings/{meeting.id}/export", headers=member)
    assert [r["status"] for r in export.json()["results"]] == ["created"]

    places = {f"table {name}": dump for name, dump in (await _database_text(db)).items()}
    places["logs"] = _log_text(caplog)
    places["LLM request"] = llm.sent_text()
    places["Jira issue"] = str(jira.created)

    # The scan sees real data: the run left its traces in each of these places.
    assert "login bug" in places["table transcript_segments"]
    assert "[password masked]" in places["table action_items"]
    assert "[API key masked]" in places["table decisions"]
    assert "[e-mail masked]" in places["table checkpoints"]
    assert "transcribing failed on attempt 1" in places["logs"]
    assert "login bug" in places["LLM request"] and "login bug" in places["Jira issue"]

    secrets = [*SPOKEN_SECRETS, EDIT_SECRET, GOOD_TOKEN, GOOD_TOKEN.encode().hex()]
    leaks = [(secret, place) for place, dump in places.items() for secret in secrets
             if secret.lower() in dump.lower()]
    assert leaks == []
