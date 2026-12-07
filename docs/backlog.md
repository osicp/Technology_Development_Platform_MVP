# Backlog (original Day-0 plan, kept for comparison; see requirements-traceability.md for what was built)

Each item is built test-first: write the failing test, make it pass, refactor. Order is by day.

| # | Slice | Requirements | Day |
|---|---|---|---|
| 1 | Project skeleton, DB connection, test harness, schema migrations | all | 1 |
| 2 | Level 1 scanner (pure function) | FR-Registration-03 | 1 |
| 3 | Concept intake with validation and warnings | FR-Registration-01, FR-Compliance-01 | 1 |
| 4 | Tracking code and immutable key; column-level privilege on Wellspring ID | FR-Registration-02 | 1 |
| 5 | Simulated email-alias endpoint: `550` reject, blind ticket, zero rows | FR-COMMUNICATION-01 | 1 |
| 6 | Audit log (insert-only, trigger-protected) | FR-CORRECTION-03 | 2 |
| 7 | Document repository with versions | FR-Registration-04 | 2 |
| 8 | 3-signal sanitizer and flags | FR-Extraction-01, FR-FLAG-04 | 2 |
| 9 | AI adapter: manual mode, real-model mode, draft badging | FR-Extraction-02, NFR-SEC-01 | 2 |
| 10 | 5-tier review chain (architecture report) with backward returns | FR-CORRECTION-02 | 3 |
| 11 | Legal gate view and role-based access | FR-CORRECTION-01, NFR-SEC-02 | 3 |
| 12 | Vault schema, MTA/DUA and export isolation | FR-FLAG-05, FR-Registration-03 | 3 |
| 13 | Dispatch and export hard-lock | FR-REPORTING-03 | 3 |
| 14 | SLA engine with test clock; audited suppression | FR-Compliance-03 | 3 |
| 15 | Mock Salesforce service and read-only sync | FR-Extraction-03, NFR-PERF-03 | 3 |
| 16 | Duplicate and ambiguous screening, lexical then semantic | FR-Compliance-02 | 4 |
| 17 | Marketing pipeline and project status (R-03) | FR-REPORTING-01 | 4 |
| 18 | BD tracker, Red/Yellow/Green (R-02), engagement metrics (R-04) | FR-REPORTING-02 | 4 |
| 19 | Telemetry events and metrics page | pipeline 3 | 4 |
| 20 | CSV export of objective rollups | FR-REPORTING-02 | 4 |
| 21 | Leak regression suite | NFR-CTX-02 | 4 |
| 22 | Report, README, demo script, presentation | deliverables | 5 |

Stretch, only if time allows: mentor portal with TOTP; Excel file versioning beyond the generic document repository.
Cut order if behind: stretch items, then semantic search (#16 second half), then CSV export (#20).
