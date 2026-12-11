# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-03
Feature: Recording upload

  @AC-05 @FR-07 @FR-09
  Scenario: A valid recording is accepted
    Given a logged-in Member
    When the Member uploads a 20-minute MP4 file of 300 MB with the title "Sprint 12 planning"
    Then the system creates a meeting linked to the file and to the Member
    And a processing job is started for it

  @AC-49 @FR-09
  Scenario: An upload without a title is rejected
    Given a logged-in Member
    When the Member uploads a valid MP4 file without a title
    Then the upload is rejected
    And the message names the missing title

  @AC-06 @FR-08
  Scenario Outline: An invalid recording is rejected with the reason
    Given a logged-in Member
    When the Member uploads <file>
    Then the upload is rejected
    And the message names the rule "<rule>"

    Examples:
      | file                         | rule        |
      | a PDF file                   | format      |
      | a 1.2 GB MKV file            | file size   |
      | a 95-minute WAV file         | duration    |
