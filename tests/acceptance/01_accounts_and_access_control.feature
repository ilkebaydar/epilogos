# Source: docs/RequirementsSpec.md (branch docs/requirements-spec), Appendix A. Copied verbatim;
# only the user-story reference moved from the Feature line into this comment.
# US-01, US-02
Feature: Accounts and access control

  @AC-01 @FR-01
  Scenario: A registered user logs in
    Given a user registered with "dev@example.com" and a valid password
    When the user logs in with the same e-mail and password
    Then the system issues an access token

  @AC-02 @FR-02 @FR-06
  Scenario: An expired token is rejected
    Given a user whose access token has expired
    When the user requests the meeting list
    Then the system answers "401 Unauthorized"

  @AC-50 @FR-02
  Scenario: A refresh token gives a new access token
    Given a user whose access token expired and whose refresh token was issued 2 days ago
    When the user asks for a new access token with the refresh token
    Then the system issues a new access token

  @AC-03 @FR-03 @FR-05 @FR-06
  Scenario: A Viewer cannot approve an item
    Given a logged-in user with role "Viewer"
    And a meeting with a pending action item
    When the user tries to approve the action item
    Then the system answers "403 Forbidden"
    And the item stays "pending"

  @AC-04 @FR-04 @FR-06
  Scenario: A Member cannot change the Jira connection
    Given a logged-in user with role "Member"
    When the user tries to save a Jira connection
    Then the system answers "403 Forbidden"

  @AC-44 @FR-01
  Scenario: A newly registered user becomes a Member
    Given no account exists for "new@example.com"
    When a person registers with "new@example.com" and a valid password
    Then an account with the role "Member" is created

  @AC-45 @FR-03 @FR-06
  Scenario: Only an Admin can change a role
    Given a Member "M" and an Admin "A"
    When "M" tries to change the role of another user to "Admin"
    Then the system answers "403 Forbidden"
    When "A" changes the role of "M" to "Viewer"
    Then "M" has the role "Viewer"

  @AC-37 @FR-01
  Scenario: A wrong password is refused
    Given a user registered with "dev@example.com"
    When someone logs in with "dev@example.com" and a wrong password
    Then no access token is issued

  @AC-38 @NFR-17
  Scenario: A password that is too short is refused
    Given a person registering with a password shorter than the minimum length
    When the person submits the registration
    Then the registration is refused
    And no account is created
