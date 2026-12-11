# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-09, US-10
Feature: Jira integration
  @AC-21 @FR-29
  Scenario: The Admin tests a wrong Jira connection
    Given a logged-in Admin
    When the Admin saves a Jira connection with an invalid API token and tests it
    Then the test reports a failure with its reason

  @AC-22 @FR-30
  Scenario: The Jira API token is not stored in plain text
    Given an Admin saved a Jira connection
    When the stored connection data is inspected
    Then the API token does not appear in plain text

  @AC-23 @FR-31 @FR-34
  Scenario: Only approved items are exported
    Given a meeting with 2 approved, 1 pending and 1 rejected action item
    When a Member exports the meeting to Jira
    Then exactly 2 Jira issues are created
    And the Jira issue key of each exported item is stored

  @AC-24 @FR-33
  Scenario: An unknown assignee leads to an unassigned issue
    Given an approved item whose assignee "Speaker 3" matches no Jira user and for which no Jira user was chosen
    When the item is exported
    Then the Jira issue is created without an assignee

  @AC-25 @FR-35
  Scenario: Exporting again creates no duplicates
    Given a meeting whose 2 approved items were already exported
    When a Member exports the meeting again
    Then no new Jira issues are created for those 2 items

  @AC-26 @FR-36
  Scenario: A failing export is reported
    Given Jira answers every request with a server error
    When a Member exports the meeting
    Then the system retries the export
    And the user is told which items were not exported

  @AC-46 @FR-32
  Scenario: An item without a parent becomes a Jira task
    Given an approved action item with priority "High" and no parent
    When the item is exported
    Then a Jira task with priority "High" is created

  @AC-47 @FR-32
  Scenario: An item with a parent becomes a Jira sub-task
    Given the Jira issue "EPI-12" exists
    And an approved action item whose parent was set to "EPI-12" during review
    When the item is exported
    Then a Jira sub-task of "EPI-12" is created

  @AC-41 @FR-33
  Scenario: The assignee is chosen from the Jira project users
    Given the target Jira project has a user "Furkan K."
    When a Member searches "Fur" in the assignee list of an item and chooses "Furkan K."
    And the Member approves and exports the item
    Then the Jira issue is assigned to "Furkan K."

  @AC-42 @FR-35
  Scenario: An export that stopped after Jira created an issue creates no duplicate
    Given Jira created an issue for an approved item but the system stopped before storing its key
    When a Member exports the meeting again
    Then no second Jira issue is created for that item
    And the key of the existing issue is stored
