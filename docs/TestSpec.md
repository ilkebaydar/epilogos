# Software Engineering — Test Specification

> **Template instructions:** Replace text in `[square brackets]` with project information. Repeat rows and subsections as needed. Reuse requirement (`FR-##`, `NFR-##`) and use case (`UC-##`) IDs from the **Requirements Specification** and component IDs (`CMP-##`) from the **Design Specification**. Keep each test ID consistent from planning through execution. The sample IDs and rows illustrate the format, not completed tests.
>
> **Course guideline note:** Check the strategy, equivalence partitions, and unit test documentation against the course slides, which were not supplied. Complete Sections 2 and 3 when planning tests. In Section 4, report only observed results; mark unexecuted tests **Not run** rather than assuming an outcome.

## Cover Page

Only one person from each group should submit this report. Under each heading or subheading, explain every item shown in its tables, charts, and diagrams.

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Test Specification |
| **Project title** | [Project title] |
| **Group name / number** | [Group name] |
| **Group members** | [Name — Student ID], [Name — Student ID], ... |
| **Instructor** | [Instructor's name] |
| **Submission date** | [YYYY-MM-DD] |
| **Document version** | [e.g., 1.0] |

---

## Change Log

Record which parts were added, removed, or updated in each revision. Use the lecture-slide example if the course specifies a format.

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| [Version] | [YYYY-MM-DD] | [Name(s)] | [Section number and title] | [Added / Removed / Updated] | [What changed and why] |

---

## 1. Introduction

---

## 2. Test Plan

### 2.1 Testing Strategy

**Selected strategy:**

**Rationale:** 

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit |  | [Test runner, fixtures, mocks] | [What must be ready] | [How to decide whether to proceed] |
| Integration | | [Real dependencies or test doubles] | [Prerequisites] | [Expected evidence] |
| System | | [Build, configuration, data set] | [Prerequisites] | [Acceptance criteria] |

[Describe the planned execution order, how test data will be reset, and which tests will be repeated after changes or defect fixes.]

### 2.2 Test Subjects

### 2.3 Black Box Testing

#### 2.3.1 Equivalence Partitioning

For each input, use the rules in the Requirements Specification to group values that should produce the same behavior. Define **valid and invalid equivalence classes**. Use separate classes for distinct failure rules, such as a missing required value and an incorrectly formatted value.

[Explain the partition boundaries. Check that classes for the same rule do not overlap and that every relevant value belongs to a class. Include boundary values where applicable.]

#### 2.3.2 Black Box Test Cases

Map each test case to its use case and flow in **Requirements Specification Section 3.4**. Test each class with at least one representative value. When isolating an invalid input, keep the other inputs valid.

### 2.4 White Box Testing

#### 2.4.1 Source Code Structure

List the packages, modules, classes, and functions in the build under test. Map them to the design components and identify the logic that needs verification.

#### 2.4.2 Unit Tests and Required Mocks

List **every unit test** and link it to the source artifact it exercises.

[Explain why each dependency is replaced and how the test isolates the code under examination. If no mocks are required, explain why.]

#### 2.4.3 Testing Tools

---

## 3. Additional Tests (Plan)

For each applicable test type, describe the cases, tools, setup, and pass criteria. If a test type does not apply, write **Not applicable** and explain why.

### 3.1 Security Testing

### 3.2 Performance Testing

### 3.3 Load/Stress Testing

### 3.4 User Acceptance Testing

---

## 4. Test Results

### 4.1 Implementation Summary and Test Coverage

**Build:** [Version or commit identifier]  
**Test environment:** [Platform, configuration, dependency versions, and data set]  
**Execution period and tester(s):** [Dates and names]

Count each distinct test ID once using its latest status for the reported build. A test is **implemented** when its automated code or executable manual procedure is ready. Count blocked tests separately from tests that were simply not run. Do not count unimplemented cases as executed.

| Test group | Planned | Implemented | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|---:|
| Integration | [#] | [#] | [#] | [#] | [#] | [#] |
| Black box | [#] | [#] | [#] | [#] | [#] | [#] |
| Unit | [#] | [#] | [#] | [#] | [#] | [#] |
| Additional tests | [#] | [#] | [#] | [#] | [#] | [#] |
| **Total** | [#] | [#] | [#] | [#] | [#] | [#] |

**Coverage method:** Choose **one** of the following options and remove the unused subsection. Report the numerator, denominator, and percentage. If the denominator is zero, report **N/A** and explain why. A coverage percentage measures what was exercised, not how many tests passed.

#### Option 1 — Code Coverage Using a Test Tool

**Tool, version, and command:** [Tool and reproducible command]  
**Metric and scope:** [Select one metric, such as line or branch coverage. Identify included packages and justify exclusions.]

**Code coverage (%) = covered items ÷ total measurable items × 100**

[Insert the coverage tool's report as a figure or table. Calculate overall coverage from totals, not the average of package percentages.]

#### Option 2 — Use Case Path Coverage

List every distinct main, alternative, and exception path from the Requirements Specification, including paths with no test. Define the step sequence for each path and state how repeated steps are handled.

**Path coverage (%) = distinct paths exercised ÷ all defined paths × 100**

**Calculation:** [Number of distinct paths exercised] ÷ [Total number of defined paths] × 100 = [Coverage]%

[Count each path once even if several tests exercise it. Mark it covered only when execution evidence shows the path was exercised. Identify uncovered paths and explain why they were missed.]

### 4.2 Test Execution Results

Record the observed outcome of each test. Reference the planned case rather than rewriting the procedure. Retain separate run IDs for retests and use only the latest applicable result in Section 4.1.

| Run ID | Test ID | Expected result | Actual result | Status | Evidence / defect ID |
|---|---|---|---|---|---|
| RUN-01 | [IT-##] | [Expected data or state] | [Observed data or state] | [Passed / Failed / Blocked / Not run] | [Log, screenshot, or issue] |
| RUN-02 | [BB-##] | [Expected response] | [Observed response] | [Status] | [Evidence] |
| RUN-03 | [UNIT-##] | [Expected assertion] | [Observed result] | [Status] | [Test runner output] |

**Failures, blockers, and retests:**

| Defect / issue ID | Affected test ID(s) | Observed problem and impact | Corrective action | Retest build / run | Current status |
|---|---|---|---|---|---|
| [Issue ID] | [Test IDs] | [Difference from expected behavior or reason blocked] | [Fix or next action] | [Build and run ID] | [Open / Resolved / Pending retest] |

[Summarize failures and outstanding risks. Explain any tests that could not be executed and how this limits the conclusions.]

### 4.3 Additional Test Results

Report the results of each applicable test planned in Section 3. Use the same test and run IDs as in Section 4.2. Compare measured values or observed behavior with the original criteria. Do not count these tests twice in Section 4.1.

**Interpretation and next steps:**  
