# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-05
Feature: Transcript and speakers

  @AC-11 @FR-15 @FR-16
  Scenario: A video recording produces a timestamped transcript
    Given a job for an MP4 recording
    When the job completes
    Then the transcript is a list of segments in time order
    And every segment has a start time, an end time and text

  @AC-12 @FR-17
  Scenario: Speaker labels in local mode
    Given the system runs in local mode
    And a recording with two speakers
    When the job completes
    Then every segment has a speaker label such as "Speaker 1" or "Speaker 2"

  @AC-43 @FR-18
  Scenario: No speaker labels in cloud mode
    Given the system runs in cloud mode
    When a job completes
    Then the transcript segments are stored without speaker labels

  @AC-13 @FR-19
  Scenario: Renaming a speaker updates every segment of that speaker
    Given a completed meeting with segments labelled "Speaker 1"
    When a Member renames "Speaker 1" to "Ayşe"
    Then every segment that was labelled "Speaker 1" in this meeting shows "Ayşe"
    And no other meeting is changed
