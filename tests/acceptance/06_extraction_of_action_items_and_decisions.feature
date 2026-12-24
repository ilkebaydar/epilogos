# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-07
Feature: Extraction of action items and decisions
  @AC-16 @FR-22 @FR-23
  Scenario: Items are extracted from a completed transcript
    Given a masked transcript in which "Speaker 1" says "Mehmet will update the CI pipeline by Friday"
    And the team agrees to "use PostgreSQL"
    When the extraction stage completes
    Then an action item with a title, an assignee, a description and a priority is listed
    And a decision about "use PostgreSQL" is listed

  @AC-48 @FR-22
  Scenario: The priority is Medium when it cannot be determined
    Given a masked transcript in which an action item is agreed without any sign of urgency
    When the extraction stage completes
    Then the action item has the priority "Medium"

  @AC-17 @FR-24
  Scenario: An item that fails schema validation is not presented
    Given the LLM returns an item without a title
    When the item is validated
    Then the item is not presented as a valid action item
