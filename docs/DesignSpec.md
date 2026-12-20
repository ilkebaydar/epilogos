# Software Engineering — Design Specification

> **Template instructions:** Replace all text in `[square brackets]` with your project's information. Add or remove rows and repeatable subsections as needed. Keep task (`T-##`), deliverable (`D-##`), and work-breakdown (`WBS-#.#`) IDs consistent with your **Project Plan**, and reuse the functional requirement (`FR-##`), non-functional requirement (`NFR-##`), and use case (`UC-##`) IDs from your **Requirements Specification**. Assign unique component (`CMP-##`) IDs in this document, if not already assigned. **Provide a class diagram for each designed component, a sequence or collaboration diagram for each use case, and a Level 2 DFD for at least one subtask or use case.** The diagrams and table entries below are illustrative placeholders, not finalized project design decisions.
>
> **Course guideline note:** The outline refers to the Software Design lecture's explanations of DFDs. Those notes were not provided. Check the final diagrams and their notation against your instructor's lecture guidelines before submission.

## Cover Page

Only one person from each group should submit this report. Under each heading or subheading, explain every item shown in its tables, charts, and diagrams.

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Design Specification |
| **Project title** | [Project title] |
| **Group name / number** | [Group name] |
| **Group members** | [Name — Student ID], [Name — Student ID], ... |
| **Instructor** | [Instructor's name] |
| **Submission date** | [YYYY-MM-DD] |
| **Document version** | [e.g., 1.0] |

---

## Change Log

Record which parts were added, removed, or updated in each revision.

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| [Version] | [YYYY-MM-DD] | [Name(s)] | [Section number and title] | [Added / Removed / Updated] | [What changed and why] |

---

## 1. Introduction
---

## 2. System Architecture

### 2.1 System Architecture Diagram

Include a **high-level system architecture diagram** showing the internal and external components of the software, together with their communication paths.

- **Internal components:** 
- **External components:** 

```mermaid
flowchart LR
    User["User"]

    subgraph System["Project title / system boundary"]
        FE["Frontend App / User Interface"]
        BE["Backend App"]
        DB[("Database")]
    end

    LB["Letterboxd"]
    FB["Firebase"]

    User -->|User actions| FE
    FE -->|Requests| BE
    BE -->|Responses| FE
    BE -->|Data queries or updates| DB
    DB -->|Query results| BE
    BE <-->|External data exchange| LB
    BE <-->|External service exchange| FB
```

#### Internal Components

#### External Components


**System architecture notes:**  
[Explain each component and connection in the diagram, the direction of communication, the location of the database, and how the system uses Letterboxd and Firebase.]

**Architectural decisions and constraints:**  
[Explain key design decisions and how they address relevant requirements such as security, performance, usability, reliability, or maintainability. Identify assumptions and any external service limitations relevant to the proposed design.]

### 2.2 Component (Package) Diagram


```mermaid
flowchart TB
    FE["Frontend App / UI"]

    subgraph Backend["Backend App"]
        API["Request handling / service entry point"]
        AUTH["CMP-01: Auth Service"]
        REC["CMP-02: Recommendation Service"]
        MOV["CMP-03: Movie Service"]
    end

    DB[("Database")]
    LB["Letterboxd"]
    FB["Firebase"]

    FE -->|Requests| API
    API -->|Auth interface| AUTH
    API -->|Recommendation interface| REC
    API -->|Movie interface| MOV
    AUTH -.->|Example dependency| FB
    REC -.->|Example dependency| MOV
    MOV -.->|Example dependency| DB
    MOV -.->|Example dependency| LB
```

**Component diagram notes:**  

#### Component and Service Responsibilities

---

## 3. Low Level Design

Describe how the components defined in Section 2 are implemented and how they collaborate to realize the use cases from the Requirements Specification.

### 3.1 Class Diagrams

Provide **one class diagram for each designed software component**. Show major classes and interfaces, important attributes with data types and visibility, operations with parameters and return types, and relationships between classes. Indicate multiplicities where appropriate.

### 3.2 Sequence or Collaboration Diagrams

Provide **a sequence diagram or a collaboration (communication) diagram for each use case** defined in the Requirements Specification. Show how the actor, UI, backend, relevant services, and data stores or external integrations interact to realize the use case. Use actual classes/interfaces and operations from Sections 2.2 and 3.1.

#### 3.2.1 Use Case Design Coverage Matrix

| Use case ID | Use case name | Related functional requirement ID(s) | Participating component ID(s) | Diagram reference |
|---|---|---|---|---|
| UC-01 | [Use case name] | FR-01, [FR-##] | [CMP-##] | Section 3.2.2 |
| UC-02 | [Use case name] | FR-02, [FR-##] | [CMP-##] | Section 3.2.3 |
| UC-03 | [Use case name] | FR-03, [FR-##] | [CMP-##] | Section 3.2.4 |

[Add rows until every use case from the Requirements Specification is covered. Include indirect or supporting use cases if they are defined separately in that document.]

#### 3.2.2 UC-01 — [Use Case Name]

| Field | Description |
|---|---|
| **Use case ID** | UC-01 |
| **Use case name** | [Name from the Requirements Specification] |
| **Related Project Plan task(s)** | [T-## / WBS-#.#] |
| **Related functional requirement(s)** | FR-01, [FR-##] |
| **Actor(s)** | [UT-## — Actor name] |
| **Participating components** | [CMP-## — Component name(s)] |
| **Pre-condition(s)** | [Conditions from the corresponding use case] |
| **Post-condition(s)** | [Expected system state after successful completion] |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor Actor as User / Actor
    participant UI as Frontend / UI
    participant Entry as Backend Entry Point
    participant S as Relevant Service
    participant DS as Data Store / Dependency

    Actor->>UI: Perform action
    UI->>Entry: Request(input)
    Entry->>S: operation(input)
    alt Valid input
        S->>DS: requiredOperation(data)
        alt Dependency operation succeeds
            DS-->>S: Result
            S-->>Entry: Success result
            Entry-->>UI: Success response
            UI-->>Actor: Present result
        else Dependency operation fails
            DS-->>S: Failure
            S-->>Entry: Failure result
            Entry-->>UI: Error response
            UI-->>Actor: Display recovery feedback
        end
    else Invalid input
        S-->>Entry: Validation error
        Entry-->>UI: Error response
        UI-->>Actor: Display feedback
    end
```

**Main success flow:**  
[Explain the messages in order, describing which component performs each operation, what information is exchanged, and how the interactions implement the main flow of the use case.]

**Alternative / exception flows:**  
[Explain each relevant branch and its condition, the system response or recovery behavior, and the resulting system state. Keep the flows consistent with the corresponding use case in the Requirements Specification.]

#### 3.2.3 UC-02 — [Use Case Name]

[Repeat the use case information table, sequence or collaboration diagram, main success flow, and alternative/exception flow notes from Section 3.2.2 for UC-02.]

#### 3.2.4 UC-03 — [Use Case Name]

[Repeat the same structure for UC-03. Add a subsection for **every additional use case** in the Requirements Specification.]

### 3.3 Data Flow Diagram

Update and extend the DFDs submitted in **Requirements Specification Section 5.3**, where necessary, based on the detailed software design and the explanations in the Software Design lecture.

#### 3.3.1 Level 0 — Context Diagram

[Insert the revised Level 0 DFD or retain the original diagram if the design has not changed its external data exchanges. Show the entire software system as a single process and identify all external entities and the data exchanged with them.]

<!-- Replace the placeholder above with your exported diagram, e.g.:
![DFD Level 0](images/dfd_level_0.png)
-->

**Diagram notes:**  
[Explain each external entity, the data entering and leaving the system, and the system boundary. Identify changes from the Requirements Specification, if any.]

#### 3.3.2 Level 1 — Main System Processes

[Insert the revised Level 1 DFD. Decompose the system into its main data-processing functions, showing the external entities, processes, data stores, and labeled data flows.]

<!-- Replace the placeholder above with your exported diagram, e.g.:
![DFD Level 1](images/dfd_level_1.png)
-->

| Process ID | Process name | Input data flows | Output data flows | Related data store(s) | Related FR / UC ID(s) |
|---|---|---|---|---|---|
| 1.0 | [Process name] | [Named incoming data] | [Named outgoing data] | [Store ID / name, if applicable] | [FR-## / UC-##] |
| 2.0 | [Process name] | [Named incoming data] | [Named outgoing data] | [Store ID / name, if applicable] | [FR-## / UC-##] |
| 3.0 | [Process name] | [Named incoming data] | [Named outgoing data] | [Store ID / name, if applicable] | [FR-## / UC-##] |

**Diagram notes:**  
[Explain each process, its input and output data, the use of each data store, and how the processes support the system requirements. Verify that the external inputs and outputs balance with Level 0.]

#### 3.3.3 Level 2 — [Subtask / Use Case Name]

Select at least one Level 1 process that requires a more detailed design. Decompose it into subprocesses and show the movement and transformation of data within that process.

| Field | Description |
|---|---|
| **Parent process ID and name** | [e.g., 2.0 — Process name from Level 1] |
| **Related Project Plan subtask** | [T-## / WBS-#.#] |
| **Related use case(s)** | [UC-##] |
| **Related functional requirement(s)** | [FR-##] |
| **Reason for decomposition** | [Why the process needs more detailed modeling] |

[Insert the Level 2 DFD showing the subprocesses of the selected parent process, relevant data stores, and labeled data flows.]

<!-- Replace the placeholder above with your exported diagram, e.g.:
![DFD Level 2](images/dfd_level_2.png)
-->

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
|---|---|---|---|---|
| 2.1 | [Subprocess name] | [Incoming data] | [Outgoing data] | [Transformation performed] |
| 2.2 | [Subprocess name] | [Incoming data] | [Outgoing data] | [Transformation performed] |
| 2.3 | [Subprocess name] | [Incoming data] | [Outgoing data] | [Transformation performed] |

[Adjust the example subprocess numbering to match the chosen parent process.]

**Diagram notes:**  
[Explain each subprocess and how data flows between them. Verify that all data flows crossing the Level 2 diagram boundary account for the inputs and outputs of the corresponding Level 1 process. Repeat this subsection for additional subtasks or use cases where further detail is needed.]

#### DFD Updates from Requirements Analysis

| Diagram / process affected | Change from Requirements Specification | Reason for change | Related requirement or design component |
|---|---|---|---|
| [DFD level / process ID] | [Added / removed / modified data flow, entity, process, or data store] | [Reason based on the detailed design] | [FR-## / UC-## / CMP-##] |

[Record the changes made to the original DFDs. If no revisions are needed, explain why the original diagrams remain consistent with the design.]

<!--
Before submission:
- Replace all placeholders and remove illustrative-only connections and notes.
- Explain every table and diagram.
- Ensure the architecture and component diagrams agree and that each service has defined inputs and outputs.
- Include a class diagram for each designed component.
- Include a sequence or collaboration diagram for every use case.
- Verify that DFDs balance across levels and include at least one Level 2 DFD.
- Check traceability to the Project Plan and Requirements Specification.
- Verify course-specific UML and DFD notation requirements.
-->
