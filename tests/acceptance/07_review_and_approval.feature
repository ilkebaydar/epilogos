# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-08
Feature: Review and approval

  @AC-18 @FR-25 @FR-28
  Scenario: Decisions are listed separately and are not exportable
    Given a completed meeting with action items and decisions
    When a Member opens the review screen
    Then the action items and the decisions are shown in separate lists
    And decisions cannot be selected for export

  @AC-19 @FR-26 @FR-27
  Scenario: A Member edits and approves an item
    Given a pending action item with assignee "Speaker 2"
    When a Member changes the assignee to "Furkan" and approves the item
    Then the item is "approved" with assignee "Furkan"
    And the state is still "approved" after the page is reloaded

  @AC-20 @FR-26 @FR-27
  Scenario: A Member rejects an item
    Given a pending action item
    When a Member rejects the item
    Then the item is "rejected"

  @AC-51 @FR-27
  Scenario: An exported item cannot be edited
    Given an action item in state "exported"
    When a Member tries to change its title
    Then the change is refused
    And the item stays "exported"

  @AC-52 @FR-27
  Scenario: Editing an approved item requires a new approval
    Given an action item in state "approved"
    When a Member changes its description
    Then the item is "pending" again
