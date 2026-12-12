# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-11
Feature: Meeting dashboard and synchronized playback

  @AC-27 @FR-37
  Scenario: The meeting list shows status
    Given a Member with one completed and one queued meeting
    When the Member opens the meeting list
    Then both meetings are listed with upload date and status

  @AC-28 @FR-38 @FR-39
  Scenario: Selecting a segment moves playback
    Given a completed meeting is open with its recording and transcript
    When the Member selects the segment that starts at 12:40
    Then playback continues from 12:40

  @AC-29 @FR-40
  Scenario: The current segment is highlighted
    Given a completed meeting is playing
    When playback reaches a segment
    Then that segment is highlighted in the transcript
