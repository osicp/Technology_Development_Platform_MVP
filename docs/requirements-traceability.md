# Requirements Traceability Matrix

Chain: **problem -> requirement -> design element -> implementation -> test evidence -> status**.
Design elements (E1-E12) refer to the Solution Architecture Report v2. This file describes the **implemented prototype**; the
Day-0 plan it replaced claimed more than was built, and every difference is stated here.

Status values: **Implemented** = built and tested as described. **Partial** = built with the stated gap.
**Mock-up** = screen or sample data only, no real behavior. **Designed** = documented in the architecture, not built.
Test files are under `tests/unit` (no database) and `tests/integration` (MySQL).

## 1. Functional requirements

| ID | Requirement (short) | Status | Where it lives | Test evidence | Gap or note |
|---|---|---|---|---|---|
| FR-Registration-01 | Plain-language concept intake | Implemented | `intake.py`, `templates/intake.html` | `test_intake.py`, `test_web.py`, `test_intake_db.py` | Portal channel only; mentor upload not built |
| FR-Registration-02 | Immutable key, read-only `YEAR-FACUL-ZZZZ`, Wellspring ID only via sync | Implemented | `tracking.py`, migrations 0002-0003 | `test_tracking.py`, `test_schema.py` (immutability even for root, app user cannot write `wellspring_id`, concurrent allocation) | Faculty code comes from the signed-in user, not real SSO attributes |
| FR-Registration-03 | Block Level 1 data; isolate restricted records | Partial | `level1.py`, `rbac.py`, `review.can_view` | `test_level1.py`, `test_intake_db.py` (nothing stored), `test_review.py` (restricted matters) | Level 1 block and role isolation are built. `otd_vault` and its role exist but hold no records; restricted matters are hidden by the app layer |
| FR-Registration-04 | Pre-market repository with versions | Mock-up | `static/upload-mock.js` | none (browser-only) | Nothing is uploaded or stored |
| FR-Extraction-01 | Fail-closed 3-signal sanitizer | Partial | `review.dispatch_blocked_reasons`, `config.effective_ai_mode`, `ai.py` | `test_review.py` (dispatch lock cases), `test_ai.py` | The three disclosure signals drive the dispatch lock on each deliverable, not the AI call. The AI call is gated by attestation flag, key and a Level 1 re-scan. The legal-verification step has no screen |
| FR-Extraction-02 | Sanitized AI draft, manual fallback | Implemented | `ai.py`, `workflow.generate_ai_deliverable` | `test_ai.py`, `test_ai_db.py`, `test_web.py` | Tested with a fake provider. **A live provider call is unverified** |
| FR-Extraction-03 | One-way read-only CRM sync, throttled | Implemented against a mock | `sync.py`, `sfdc_mock.py`, migration 0006 | `test_sync.py`, `test_sfdc_mock.py`, `test_sync_db.py` | Never run against a live Salesforce org |
| FR-Compliance-01 | Completeness check and pre-disclosure warning | Implemented | `intake.validate_form`, intake page banners | `test_intake.py`, `test_web.py` | Warning is a page banner, not a client-side script |
| FR-Compliance-02 | Duplicate and ambiguous-contact screening | Designed | none | none | Only the contact cache that screening would use is built |
| FR-Compliance-03 | 14-day IRB and stall timers, 365-day review, audited suppression | Designed | `STALL_DAYS` etc. are read in `config.py` | `test_config.py` (settings only) | No timer engine |
| FR-FLAG-04 | Disclosure conflict and pending-sync flags | Partial | `sync.py` (`sync_flag`), `review.dispatch_blocked_reasons` | `test_sync.py`, `test_sync_db.py`, `test_review.py` | Sync raises flags for bad or duplicate Wellspring IDs and Level 1 CRM records; "disclosure conflict" appears as a dispatch-lock reason, not as a raised flag |
| FR-FLAG-05 | MTA/DUA and export-control isolation | Partial | `workflow.set_export_status`, `review.can_view` | `test_review.py`, `test_review_db.py`, `test_web.py` | Restricted matters are visible only to the two authorized roles. Intake captures MTA/DUA flags; no vault records |
| FR-CORRECTION-01 | Role-tailored views, one-click legal gate | Implemented | `rbac.py`, `/queue`, matter page | `test_rbac.py`, `test_web.py` | The legal gate is the IP Lawyer tier of the chain; its queue shows only items awaiting that tier |
| FR-CORRECTION-02 | Multi-tier review with backward loops | Implemented, with deviations | `review.py`, `workflow.apply_decision` | `test_review.py` (40 tests), `test_review_db.py` | Deviations D1-D3 below |
| FR-CORRECTION-03 | Immutable audit log, badge elevation | Implemented | migration 0002, `review.badge` | `test_schema.py` (UPDATE and DELETE fail), `test_review.py` (badges stay unverified until every sign-off) | No 30-day retention job |
| FR-REPORTING-01 | Marketing deliverable tracking | Partial | `status.py` status cards, matter progress | `test_status.py`, `test_web.py` | Stage, owner and last action per matter are built. The Marketing pipeline view and "Ready for BD" handoff are not |
| FR-REPORTING-02 | BD tracker, Red/Yellow/Green, objective rollups | Mock-up | `dashboard.py`, `/dashboard` | `test_dashboard.py`, `test_web.py` | Charts and the faculty table use labelled synthetic data; only the last card is live. No Red/Yellow/Green, no CSV export |
| FR-REPORTING-03 | Dispatch and export hard-lock | Partial | `review.dispatch_blocked_reasons`, matter page banner | `test_review.py` | The lock is computed and shown. The platform has no outbound dispatch or export function, so nothing can be sent |
| FR-COMMUNICATION-01 | Interaction log, e-mail intake, blind triage | Partial | `intake._blocked` | `test_intake_db.py` (ticket proves zero bytes persisted) | A blind triage ticket is saved on a Level 1 block from the portal. No e-mail endpoint and no ticket list screen (`/triage` is a placeholder) |

## 2. Non-functional requirements

| ID | Target (short) | Status | How it is evidenced |
|---|---|---|---|
| NFR-PERF-01 | AI draft under 1 minute, UI not blocked | Partial | Provider call has a 60-second timeout and runs off the request thread; no timing test |
| NFR-PERF-02 | Boards and dashboards under 2 seconds | Not measured | No timing evidence |
| NFR-PERF-03 | Sync within 25 sessions and 25,000 calls/day | Implemented against mock | `test_sync.py`, `test_sync_db.py` (budget, cooldown, single-flight lock) |
| NFR-TRC-01 | Trace a deliverable in 2 clicks | Implemented | Home or queue -> matter page shows deliverables, history and audit (`test_web.py`) |
| NFR-TRC-02 | Immutable audit log, 30-day retention | Partial | Immutability tested; retention not implemented |
| NFR-PRV-01 | Mentor portal with TOTP | Designed | Not built |
| NFR-PRV-02 | Encryption in transit and at rest | Designed | Local Docker run is HTTP and unencrypted |
| NFR-SEC-01 | AI traffic only through the policy gate | Implemented | `ai.py` is the only caller; fake-provider tests prove sensitive input never leaves (`test_ai.py`) |
| NFR-SEC-02 | Role and attribute access control | Implemented | `rbac.py`; every protected path returns 403 for every role without permission (`test_rbac.py`, `test_web.py`). Session cookie is not `Secure` and there are no CSRF tokens |
| NFR-VIS-01/02 | Badges, owners, progress | Implemented | `test_status.py`, `test_web.py`. Red/Yellow/Green not built |
| NFR-USE-01 | Clutter-free, objective dashboards | Mock-up | Dashboard has no subjective score fields; no usability study |
| NFR-USE-02 | 90% unassisted task completion | Not measured | Informal walkthrough only |
| NFR-CTX-01 | Version-controlled rules and prompts | Implemented | Scanner rules, prompts and templates are in the repository history |
| NFR-CTX-02 | Leak regression suite | Partial | `test_level1.py` and `test_ai.py` cover patterns and sensitive output; no large corpus |
| NFR-GOV-01 | No autonomous CRM write or external dispatch | Implemented | GET-only client and database grants (`test_sync.py`, `test_schema.py`); no outbound e-mail code exists |
| NFR-GOV-02 | Legal gate bound to legal role; pathway to commercialization role | Implemented | `review.TIER_ROLES` and tests in `test_review.py` |

## 3. Deviations from the architecture package

| # | Deviation | Reason |
|---|---|---|
| D1 | The review chain applies to **deliverables**, not to the matter (the 9-stage marketing chain from stakeholder discovery, R-01, was also not adopted) | Different deliverables move at different speeds; matter status is derived from the least advanced one |
| D2 | A **BD Lead** role was added | The BD team has a lead who must approve before the specialist, as the Marketing team does |
| D3 | New deliverables start at Staff Review; `ai_draft` is used only after a return | A hand-written deliverable has no AI step; an AI draft is saved already in review, badged unverified |
| D4 | The three disclosure signals drive the dispatch lock, not the AI call | The AI call is gated by an attestation flag, a key and a Level 1 re-scan, which fail closed on their own |
| D5 | Staff assignment to campaigns deferred; "handled by" shows a team role label | Needs a staffing model that was out of scope |
| D6 | Sign-in is a demo picker, not FAU SSO | SSO is an institutional integration; the picker lets every role be shown |

## 4. Refinements from stakeholder discovery

Evidence comes from messages with the Business Development team, the Marketing team and the Research Commercialization Specialist (anonymized by role).

| ID | Evidence | Refinement | Affects |
|---|---|---|---|
| R-01 | Marketing described a 9-stage document chain | **Not adopted** as stated; the prototype keeps the architecture's 5-tier chain (deviation D1) | FR-CORRECTION-02 |
| R-02 | BD asked for per-technology phases with owner, last-updated date and Red/Yellow/Green | Designed; not built | FR-REPORTING-02 |
| R-03 | Marketing wants project statuses and a "Marketing Complete / Ready for BD" handoff | Designed; not built | FR-REPORTING-01 |
| R-04 | BD wants emails sent, opened, replies and meetings booked | The platform sends no e-mail, so these would be read one-way from CRM campaign engagement; designed | FR-Extraction-03, FR-REPORTING-02 |
| R-05 | The Research Commercialization Specialist confirmed a Wellspring-to-CRM API is feasible | Supports the Wellspring -> CRM -> platform read-only path, which the sync implements against a mock | FR-Registration-02 |
