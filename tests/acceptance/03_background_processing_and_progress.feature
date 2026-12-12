# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-04
Feature: Background processing and progress

  @AC-07 @FR-10 @FR-11
  Scenario: The user follows the job status
    Given a Member uploaded a valid recording
    When the Member opens the meeting
    Then the current job status is shown
    And the status changes until it is "completed" or "failed"

  @AC-08 @FR-11 @FR-12
  Scenario: Several uploads wait in the queue
    Given one job is being processed
    When a Member uploads two more valid recordings
    Then both new jobs are "queued" with queue positions 1 and 2
    And all three jobs end as "completed"

  @AC-09 @FR-13
  Scenario: A stage that keeps failing marks the job as failed
    Given the transcription stage fails on every attempt
    When the job is processed
    Then the stage is attempted at most 3 more times
    And the job becomes "failed"
    And the error message names the "transcribing" stage

  @AC-10 @FR-14
  Scenario: A failed job is re-submitted
    Given a job in status "failed"
    When a Member re-submits the job
    Then the job is "queued" again without a new upload

  @AC-53 @FR-45 @NFR-13
  Scenario: An interrupted job continues after its last checkpoint
    Given a job whose masked transcript has been saved
    And the processing worker stopped while the job was "extracting"
    When the processing worker is restarted
    Then the job continues with the "extracting" stage
    And audio extraction, transcription and masking are not run again
    And the job ends as "completed"

  @AC-54 @FR-45 @FR-20
  Scenario: A job interrupted before masking keeps no unmasked text
    Given the processing worker stopped while a job was "diarizing"
    When the processing worker is restarted
    Then audio extraction is not run again
    And transcription is run again
    And no unmasked transcript text is saved at any point

  @AC-55 @FR-46
  Scenario: An interrupted job is continued before queued jobs
    Given two jobs are "queued" at positions 1 and 2
    And the processing worker stopped while a third job was "transcribing"
    When the processing worker is restarted
    Then the interrupted job is continued first
    And the two queued jobs are processed after it in their order

  @AC-56 @FR-45 @FR-13
  Scenario: A job that stops the worker on every attempt does not block the queue
    Given the processing worker stops on every attempt of a job's "diarizing" stage
    And another job is "queued"
    When the processing worker is restarted after each stop
    Then the "diarizing" stage is attempted at most 3 more times
    And the job becomes "failed" with an error message that names the "diarizing" stage
    And the queued job is processed after it
