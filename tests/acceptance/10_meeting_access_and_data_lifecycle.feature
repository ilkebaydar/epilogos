# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-12, US-13
Feature: Meeting access and data lifecycle

  @AC-30 @FR-37 @FR-44 @NFR-18
  Scenario: A user cannot open another user's meeting
    Given a Member "A" and a meeting uploaded by Member "B" that is not shared with "A"
    When "A" requests that meeting by its identifier
    Then the system answers "404 Not Found"
    And the meeting is not listed for "A"

  @AC-31 @FR-41
  Scenario: A shared meeting becomes readable
    Given a meeting owned by Member "B" and a Viewer "V"
    When "B" shares the meeting with "V"
    Then "V" sees the meeting in the list and can read its transcript and items

  @AC-32 @FR-41
  Scenario: Stopping a share removes access
    Given a meeting shared with Viewer "V"
    When the owner stops sharing it
    Then "V" no longer sees the meeting

  @AC-33 @FR-37
  Scenario: An Admin sees all meetings
    Given meetings uploaded by two different Members
    When an Admin opens the meeting list
    Then both meetings are listed

  @AC-34 @FR-42 @FR-38 @NFR-20
  Scenario: Deleting the recording keeps the transcript
    Given a completed meeting whose recording exists
    When the owner deletes the recording
    Then the recording and any audio extracted from it are deleted
    And the transcript, the items and the Jira issue keys remain
    And the playback area tells the user that the recording is no longer available

  @AC-35 @FR-42
  Scenario: Only the owner or an Admin can delete the recording
    Given a meeting owned by Member "B" and shared with Member "A"
    When "A" tries to delete the recording
    Then the deletion is refused
    And the recording remains

  @AC-36 @FR-43
  Scenario: Deleting a meeting removes its data
    Given a completed meeting with a transcript, items and a recording
    When the owner deletes the meeting
    Then the recording, transcript, items and decisions are removed
    And the Jira issues that were already created are not changed
