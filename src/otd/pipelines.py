"""Overview of the five AI pipelines from the architecture package (v2), with an honest build status.

Static content on purpose: it describes the prototype, so it must be edited when the prototype changes.
Statuses: partial (some parts built), mock-up (look-and-feel only or sample data), designed (documented only).
"""
STATUSES = {"partial": "Partial", "mock-up": "Mock-up", "designed": "Designed"}

PIPELINES = [
    {"number": 1, "name": "Document Intelligence", "status": "partial",
     "purpose": "Validates intake, blocks Level 1 data before anything is stored, and produces AI commercial "
                "drafts from sanitized input only.",
     "built": ["Concept intake with validation and a generated tracking code",
               "Level 1 (Policy 10.7) scanner: rejects before persisting and files a blind triage ticket",
               "Fail-closed AI drafting adapter: manual unless attested and keyed, input and output scanned",
               "AI drafts enter the review chain badged [AI-Generated Draft] [Unverified]"],
     "not_built": ["Pre-market document upload and versioning (screen mock-up only)",
                   "Classical NLP PII stripping beyond the dispatch lock",
                   "Email, Outlook add-in and Qualtrics intake channels",
                   "A verified live AI provider call (tested with a fake provider only)"],
     "requirements": ["FR-Compliance-01", "FR-Extraction-01", "FR-Registration-02", "NFR-SEC-01"]},
    {"number": 2, "name": "Knowledge Intelligence", "status": "designed",
     "purpose": "Matter-scoped search, duplicate concept and Salesforce contact matching, and source grounding for "
                "every AI-generated fact.",
     "built": ["Read-only Salesforce contact cache, the input that matching will use"],
     "not_built": ["Duplicate and ambiguous contact screening", "Lexical and semantic search",
                   "SourceReference grounding for AI-generated facts"],
     "requirements": ["FR-Compliance-02"]},
    {"number": 3, "name": "Data Intelligence", "status": "mock-up",
     "purpose": "A deterministic telemetry sidecar: quota use, latency, dwell times and block counts, with no raw "
                "text and no machine learning.",
     "built": ["Sync run history, daily call budget and manual-refresh cooldown (the real quota data)",
               "Leadership dashboard showing synthetic sample data"],
     "not_built": ["PII-scrubbed telemetry event bus and sidecar", "AI latency and page-load monitoring",
                   "Dwell-time and human-override metrics from live data"],
     "requirements": ["NFR-PERF-01", "NFR-PERF-03"]},
    {"number": 4, "name": "Decision Intelligence", "status": "partial",
     "purpose": "Deterministic compliance rules, five-tier review routing, dispatch hard-locks and SLA timers.",
     "built": ["Five-tier review chain with return loops and mandatory return notes",
               "Dispatch hard-lock: not approved, export unverified, disclosure conflict",
               "Export-control status held by Chris and Dana; restricted matters hidden from everyone else"],
     "not_built": ["14-day stall and 365-day annual review timers",
                   "IRB follow-up alert and audited alert suppression", "Dana's dedicated Legal Gate view"],
     "requirements": ["FR-FLAG-04", "FR-FLAG-05", "FR-REPORTING-03", "FR-CORRECTION-02"]},
    {"number": 6, "name": "Case & Workflow Intelligence", "status": "partial",
     "purpose": "The orchestration backbone: matter state, role-scoped workspaces, read-only Salesforce sync and "
                "an immutable audit trail.",
     "built": ["Matters with an immutable UUID and YEAR-FACUL-ZZZZ tracking code",
               "Role-scoped workspaces with server-side access checks",
               "Status cards, progress and a required-items checklist",
               "One-way read-only Salesforce sync with call budget, cooldown and single-flight lock",
               "Append-only audit log"],
     "not_built": ["Inbound email quarantine", "Isolated mentor portal", "Staff assignment to campaigns"],
     "requirements": ["FR-Registration-02", "FR-Extraction-03", "IS-POL-6"]},
]
