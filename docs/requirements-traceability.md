# Requirements Traceability Matrix (DRAFT, Day 0)

Chain: **problem -> requirement -> design element -> first failing test -> status**.
Design elements (E1-E12) refer to the Solution Architecture Report v2. Scope values:
**Full** = implemented and tested; **Partial** = implemented with a stated gap;
**Simulated** = external system replaced by an adapter or mock; **Documented** = described only, not built.

## 1. Functional requirements

| ID | Requirement (short) | Scope | Element | First failing test (TDD) | Day |
|---|---|---|---|---|---|
| FR-Registration-01 | Plain-language concept intake form | Full (mentor upload: stretch) | E2, E9 | Valid concept creates a matter and shows confirmation; missing field returns a field error | 1 |
| FR-Registration-02 | Immutable key, read-only `YEAR-FACUL-ZZZZ`, Wellspring ID only via sync | Full | E2, E8, E10 | Tracking code matches format; the app DB user cannot UPDATE `wellspring_id` | 1 |
| FR-Registration-03 | Block Level 1; isolate restricted records | Full | E1, E4, Vault | SSN pattern is rejected and nothing is stored; student role is denied a vault record | 1-3 |
| FR-Registration-04 | Pre-market repository with version history | Full | E3 | Re-upload creates version 2 with uploader and timestamp | 2 |
| FR-Extraction-01 | Fail-closed 3-signal sanitizer | Full | E4 | Unverified post-disclosure is blocked and a manual task is created; export status unknown is blocked | 2 |
| FR-Extraction-02 | Sanitized AI draft, manual fallback | Full (real-model adapter, synthetic data) | E5 | Adapter receives only sanitized fields; output is badged `[AI-Generated Draft]` | 2 |
| FR-Extraction-03 | One-way read-only CRM sync, throttled | Full against a mock service | E10 | Sync issues only GET calls, stops at the call budget, enforces the manual-refresh cooldown | 3 |
| FR-Compliance-01 | Completeness check and pre-disclosure warning | Full | E2 | Short text is blocked with a field error; pre-disclosure form shows the warning | 1 |
| FR-Compliance-02 | Duplicate and ambiguous-contact screening | Full (lexical + semantic) | E6 | Same title and inventor raises `[Existing Match Found]`; two matching contacts create a review task | 4 |
| FR-Compliance-03 | 14-day IRB and stall timers, 365-day review, audited suppression | Full (test clock) | E7 | Clock +14 days creates an IRB task; suppression without a reason is rejected | 3 |
| FR-FLAG-04 | Disclosure conflict and pending-sync flags | Full | E4, E7 | Declared post-disclosure without verification raises `[Disclosure Status Conflict]` | 2 |
| FR-FLAG-05 | MTA/DUA and export-control isolation | Full | E7, Vault | Flag creates a vault record visible only to the two authorized roles | 3 |
| FR-CORRECTION-01 | Role-tailored views, one-click legal gate | Full | E9 | Legal role sees only the gate queue and decides in one request | 3 |
| FR-CORRECTION-02 | Multi-tier review with backward loops | Full (5-tier chain per architecture report) | E7 | Return requires notes and sets `[Returned for Revision]` | 3 |
| FR-CORRECTION-03 | Immutable audit log, badge elevation | Full | E11 | UPDATE and DELETE on the audit table fail; sign-off elevates the badge | 2 |
| FR-REPORTING-01 | Marketing deliverable tracking | Full | E7, E9 | Project reads "Marketing Complete" only after all three deliverables have faculty approval | 4 |
| FR-REPORTING-02 | BD tracker, Red/Yellow/Green, objective rollups | Full | E9, E11 | Each Red/Yellow/Green rule case passes; no subjective score field appears in any response | 4 |
| FR-REPORTING-03 | Dispatch and export hard-lock | Full | E7 | Export of an AI-draft record is blocked and logged | 3 |
| FR-COMMUNICATION-01 | Interaction log, thread, email intake, pending classification | Partial: simulated email-alias endpoint; no real SMTP gateway or Outlook add-in | E2 | Email containing an SSN pattern returns a `550`, creates a blind ticket and persists zero rows | 1-2 |

## 2. Non-functional requirements

| ID | Target (short) | Scope | How it is evidenced |
|---|---|---|---|
| NFR-PERF-01 | AI draft under 1 minute, UI not blocked | Full | Timed test of the draft job; UI request returns immediately |
| NFR-PERF-02 | Boards and dashboards under 2 seconds | Full | Timed test on seeded data |
| NFR-PERF-03 | Sync within 25 sessions and 25,000 calls/day | Full against mock | Call-counter test |
| NFR-TRC-01 | Any deliverable traced in 2 clicks or fewer | Full | UI route test: brief -> intake record -> source file |
| NFR-TRC-02 | Immutable audit log, 30-day retention | Partial | Immutability tested; retention documented, no purge job |
| NFR-PRV-01 | Mentor portal with TOTP, isolated from SSO | Documented (stretch) | Not demonstrated |
| NFR-PRV-02 | Encryption in transit and at rest | Documented | Local Docker run is not encrypted; production configuration described only |
| NFR-SEC-01 | AI traffic only through the policy gate | Full | Test that only the sanitizer can call the AI adapter |
| NFR-SEC-02 | Role and attribute access control | Full | Role-by-record access matrix test; 24-hour patch SLA documented only |
| NFR-VIS-01/02 | Badges, owners, countdowns, Red/Yellow/Green, revision highlights | Full | Rendered-page assertions |
| NFR-USE-01 | Clutter-free, objective dashboards with filters | Partial | Filters by college and department tested; no stakeholder usability study |
| NFR-USE-02 | 90% unassisted task completion | Documented | Informal walkthrough only, not a measured study |
| NFR-CTX-01 | Version-controlled sanitizer rules and prompts | Full | Rules and templates live in the repo with history |
| NFR-CTX-02 | Leak regression suite | Full | Synthetic PII and technical-claim corpus must produce zero leaks |
| NFR-GOV-01 | No autonomous CRM write or external dispatch | Full | Test that the sync client has no write path; no outbound email code exists |
| NFR-GOV-02 | Legal gate bound to legal role; pathway bound to commercialization role | Full | Permission tests |

## 3. Refinements from stakeholder discovery

Evidence comes from messages with the Business Development team, the Marketing team and the Research Commercialization Specialist (anonymized by role).

| ID | Evidence | Refinement | Affects |
|---|---|---|---|
| R-01 | Marketing described a 9-stage document chain: AI Drafting, Student Review 1, Student Review 2, two Marketing Lead reviews, Research Commercialization Specialist, IP Lawyer, Faculty approval, BD Campaign Ready | **Not adopted.** The prototype keeps the architecture report's 5-tier chain (AI Draft, Student, Lead, Research Commercialization Specialist, IP Lawyer, PI, then BD Campaign Ready). Recorded as stakeholder input for future work | FR-CORRECTION-02 |
| R-02 | BD asked for per-technology phases (market assessment, targeting list, emails) with owner, last-updated date, and Red/Yellow/Green | Red: not started or not updated within the 14-day stall threshold. Yellow: in progress. Green: emails sent and campaign started | FR-REPORTING-02 |
| R-03 | Marketing wants project statuses Active, Pending, On Hold, Completed, plus "Marketing Complete / Ready for BD" | Adds project-level status and handoff state | FR-REPORTING-01 |
| R-04 | BD wants emails sent, opened, replies and meetings booked | The platform sends no email, so these counts are read one-way from CRM campaign engagement | FR-Extraction-03, FR-REPORTING-02 |
| R-05 | Research Commercialization Specialist confirmed a Wellspring-to-CRM API is feasible (REST, standard and custom objects) | Supports the Wellspring -> CRM -> platform read-only path | FR-Registration-02 |
