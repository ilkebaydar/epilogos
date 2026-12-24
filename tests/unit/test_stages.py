"""WBS-3.2: job state rules without database (CONTRACTS §2.7; FR-13, FR-45, FR-46).

Acceptance scenarios covered here at the rule level: AC-09, AC-53, AC-54, AC-55, AC-56.
The database part (next_job, queue_position, process_job) follows once WBS-1.1 lands.
"""

import pytest

from app.workers.stages import (
    MAX_ATTEMPTS,
    RUNNING_STATUSES,
    JobRef,
    after_failure,
    is_interrupted,
    on_worker_start,
    processing_order,
    resume_stage,
    stages_for_mode,
    start_attempt,
)

# --- stage order (§2.7) ---


@pytest.mark.parametrize("mode", ["local", "stub"])
def test_local_and_stub_modes_run_every_stage_in_order(mode: str) -> None:
    # Stub mode runs diarizing too, so CI covers transcribe -> diarize -> align (PR #13).
    assert stages_for_mode(mode) == [
        "preprocessing", "transcribing", "diarizing", "masking", "extracting",
    ]


def test_cloud_mode_skips_diarizing() -> None:
    assert stages_for_mode("cloud") == ["preprocessing", "transcribing", "masking", "extracting"]


def test_cloud_mode_with_remote_diarization_runs_diarizing() -> None:
    # WBS-12.4: speakers from scripts/diarize_server.py on another computer (DIARIZATION_URL).
    assert stages_for_mode("cloud", remote_diarization=True) == [
        "preprocessing", "transcribing", "diarizing", "masking", "extracting",
    ]


@pytest.mark.parametrize("mode", ["local", "stub"])
@pytest.mark.parametrize("remote", [True, False])
def test_remote_diarization_does_not_change_local_and_stub_modes(mode: str, remote: bool) -> None:
    assert stages_for_mode(mode, remote_diarization=remote) == stages_for_mode(mode)


def test_unknown_mode_is_an_error() -> None:
    with pytest.raises(ValueError):
        stages_for_mode("gpu")


def test_running_statuses_are_the_stages() -> None:
    assert RUNNING_STATUSES == (
        "preprocessing", "transcribing", "diarizing", "masking", "extracting",
    )


# --- attempts: at most 4 per stage, counted from 1 (FR-13, AC-09) ---


def test_max_attempts_is_first_try_plus_three_retries() -> None:
    assert MAX_ATTEMPTS == 4


def test_first_attempt_is_counted_as_one() -> None:
    assert start_attempt({}, "transcribing") == {"transcribing": 1}


def test_attempts_are_counted_per_stage_without_changing_the_input() -> None:
    before = {"preprocessing": 1, "transcribing": 2}
    after = start_attempt(before, "transcribing")
    assert after == {"preprocessing": 1, "transcribing": 3}
    assert before == {"preprocessing": 1, "transcribing": 2}


@pytest.mark.parametrize("attempts", [1, 2, 3])
def test_failed_attempt_is_retried_while_attempts_remain(attempts: int) -> None:
    assert after_failure({"transcribing": attempts}, "transcribing") == "retry"


def test_fourth_failed_attempt_fails_the_job() -> None:
    assert after_failure({"transcribing": 4}, "transcribing") == "failed"


def test_stage_that_always_fails_is_tried_four_times_in_total() -> None:
    # AC-09: "attempted at most 3 more times" after the first try.
    attempts: dict[str, int] = {}
    tries = 0
    while True:
        attempts = start_attempt(attempts, "transcribing")
        tries += 1
        if after_failure(attempts, "transcribing") == "failed":
            break
    assert tries == 4


# --- resume after the last checkpoint (FR-45, AC-53, AC-54) ---


LOCAL = stages_for_mode("local")


def test_job_without_checkpoints_starts_at_the_first_stage() -> None:
    assert resume_stage(set(), LOCAL) == "preprocessing"


def test_stopped_while_extracting_resumes_with_extracting() -> None:
    # AC-53: masked transcript saved, so preprocessing, transcription and masking are not rerun.
    saved = {"preprocessing", "masking"}
    assert resume_stage(saved, LOCAL) == "extracting"


def test_stopped_while_diarizing_runs_transcription_again() -> None:
    # AC-54: audio is kept, but no unmasked text was saved, so transcription runs again.
    saved = {"preprocessing", "diarizing"}
    assert resume_stage(saved, LOCAL) == "transcribing"


def test_transcribing_checkpoint_is_never_a_resume_point() -> None:
    assert resume_stage({"preprocessing", "transcribing"}, LOCAL) == "transcribing"


def test_all_checkpoints_saved_means_completed() -> None:
    saved = {"preprocessing", "masking", "extracting"}
    assert resume_stage(saved, LOCAL) == "completed"


def test_cloud_mode_resumes_after_preprocessing_with_transcribing() -> None:
    assert resume_stage({"preprocessing"}, stages_for_mode("cloud")) == "transcribing"


# --- interrupted jobs at worker start (FR-45, FR-46, AC-56) ---


@pytest.mark.parametrize("status", RUNNING_STATUSES)
def test_running_status_at_worker_start_means_interrupted(status: str) -> None:
    assert is_interrupted(status)


@pytest.mark.parametrize("status", ["queued", "completed", "failed"])
def test_other_statuses_are_not_interrupted(status: str) -> None:
    assert not is_interrupted(status)


@pytest.mark.parametrize("attempts", [1, 2, 3])
def test_interrupted_job_is_resumed_while_attempts_remain(attempts: int) -> None:
    assert on_worker_start("diarizing", {"diarizing": attempts}) == "resume"


def test_interrupted_fourth_attempt_fails_the_job() -> None:
    # AC-56: the interrupted attempt counts, so a 4th interruption fails the job.
    assert on_worker_start("diarizing", {"diarizing": 4}) == "failed"


def test_worker_start_ignores_jobs_that_are_not_interrupted() -> None:
    assert on_worker_start("queued", {}) == "ignore"


# --- order: interrupted jobs first, then queued by queue_seq (FR-46, AC-55) ---


def test_interrupted_job_is_processed_before_queued_jobs() -> None:
    jobs = [
        JobRef(id="q1", status="queued", queue_seq=1),
        JobRef(id="q2", status="queued", queue_seq=2),
        JobRef(id="run", status="transcribing", queue_seq=0),
    ]
    assert processing_order(jobs) == ["run", "q1", "q2"]


def test_queued_jobs_keep_their_order_and_finished_jobs_are_left_out() -> None:
    jobs = [
        JobRef(id="b", status="queued", queue_seq=7),
        JobRef(id="done", status="completed", queue_seq=1),
        JobRef(id="a", status="queued", queue_seq=3),
        JobRef(id="bad", status="failed", queue_seq=2),
    ]
    assert processing_order(jobs) == ["a", "b"]


def test_several_interrupted_jobs_keep_their_queue_order() -> None:
    jobs = [
        JobRef(id="late", status="masking", queue_seq=9),
        JobRef(id="early", status="preprocessing", queue_seq=4),
    ]
    assert processing_order(jobs) == ["early", "late"]
