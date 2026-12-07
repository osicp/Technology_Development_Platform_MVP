# Technology Development Platform MVP

A bounded, test-driven prototype of a **work management and automation platform for a university Office of Technology Development (OTD)**.

- Demo walkthrough (normal and exception paths): [`docs/demo.md`](docs/demo.md)
- Requirements traceability: [`docs/requirements-traceability.md`](docs/requirements-traceability.md)

> **Synthetic data only.** Every record, name, e-mail address and Salesforce ID in this project is invented. Do not enter real research disclosures, personal data, credentials or API keys.

## 1. Purpose and problem

A technology-transfer office turns faculty research concepts into licensable products. The work crosses many hands: faculty submit concepts, business development (BD) and marketing staff draft market material, a commercialization specialist guides strategy, an IP lawyer decides what may be disclosed, and leadership wants objective numbers. Today that work is spread over e-mail, spreadsheets, Salesforce and a separate invention-disclosure system, so nobody can answer "where is this concept, who is it waiting on, and is it safe to send outside?" without asking around.

The prototype addresses three risks that appear in that workflow:

1. **Sensitive data entering the system.** University Policy 10.7 forbids Level 1 data (SSNs, health records, passport and financial numbers) in this kind of tool.
2. **Unreviewed AI output reaching outsiders.** AI may draft marketing material, but a human chain of review must approve it before it can be used.
3. **Lost visibility.** Staff and faculty need to see status, owner and next step for every concept at a glance.

## 2. What the prototype demonstrates

One end-to-end slice, from concept to approved marketing deliverable:

| Step | What happens | Control that is demonstrated |
|---|---|---|
| Intake | A PI submits a concept through a plain-language form | Validation, honest pre/post-disclosure declaration, immutable tracking code `YEAR-FACUL-ZZZZ` |
| Level 1 screen | The text is scanned before anything is saved | A match is rejected, **nothing is stored**, a blind triage ticket is filed, and the page never echoes what was typed |
| Draft | Staff write a deliverable by hand, or ask the AI adapter for a draft | AI is **off by default** (fail-closed); input and output are scanned; only five project fields are sent, never the inventor biography |
| Review chain | Staff, Lead, Commercialization Specialist, IP Lawyer, PI | Each tier is role-bound and team-scoped; a return needs a written note and goes back exactly one tier |
| Export control | The Commercialization Specialist or IP Lawyer marks a matter restricted | Restricted matters disappear for every other role |
| Dispatch lock | Each deliverable shows whether it could leave the office | Blocked unless fully approved, export status is clear, and post-disclosure matters have a Wellspring ID and legal verification |
| CRM sync | A read-only job reads contacts and Wellspring IDs from Salesforce | GET-only client, call budget, cooldown, single-flight lock; the app can never write the Wellspring ID |
| Visibility | Status cards, progress bar, review queue, leadership dashboard | Server-side authorization on every page; dashboard shows synthetic sample data plus live counts |

Every state change is written to an append-only audit log. What is *not* built is listed in [section 10](#10-known-limitations) and marked as Designed or Mock-up in the app itself (menu: *AI pipelines*).

## 3. Architecture summary

A modular monolith: one Python web process, one MySQL server, and two optional outside services that are replaced by stand-ins in this prototype.

![How the platform works, from idea to campaign](docs/architecture.png)

*Orange arrows are loops back for changes. Dashed boxes (steps 5 and 6) are designed but not built. Tags show build status: Partial = some parts built, Designed = documented only, Mock-up = screen with sample data.*

In plain terms: a researcher shares an idea, an automatic check refuses private data, and students draft marketing text (an optional AI helper can offer a first draft). In the running prototype the draft then goes through a five-step review chain (Student, Lead, Research Commercialization Specialist, IP Lawyer, PI), and any step can send it back with a note. Sending stays locked until the checks are clear. Salesforce and Wellspring are only read. The standalone yes/no disclosure gate for the IP Lawyer and the licensing-or-spin-out choice are the intended next steps and are not built yet. Technical modules: FastAPI app (`src/otd`), MySQL 8.4 with three least-privilege users, and the mock Salesforce service on port 8081.

Design decisions worth knowing before reading the code:

- **Fail closed.** Unknown role, unknown state, scanner error, AI error and sync error all end in denial or manual work, never in a silent pass.
- **One place for access rules.** `src/otd/rbac.py` holds roles, permissions, URL-to-permission mapping and the menu. Pages and the 403 checks both read it.
- **The database enforces what the app promises.** Three MySQL users (`otd_app`, `otd_sync`, `otd_vault`) with least privilege; triggers make the audit log, review decisions and tracking codes immutable; the app user has no `UPDATE` right on `wellspring_id`.
- **Pure rules, thin I/O.** `level1.py`, `review.py`, `status.py` and `tracking.py` are pure functions, which is why most tests need no database.
- **No JavaScript charts.** The dashboard draws SVG on the server, so the Content Security Policy stays `default-src 'self'`.

Source layout:

```text
Technology_Development_Platform_MVP/
├── src/otd/                   application code
│   ├── main.py, app.py        start-up and web routes
│   ├── rbac.py                roles, permissions, menu (one place for access rules)
│   ├── level1.py, intake.py   private-data scanner and concept intake
│   ├── review.py, workflow.py five-step review chain and dispatch lock
│   ├── status.py, tracking.py status cards and tracking codes
│   ├── ai.py                  optional AI drafting helper (off by default)
│   ├── sync.py, sfdc_mock.py  read-only Salesforce sync and its mock server
│   ├── dashboard.py           leadership charts (drawn as SVG on the server)
│   ├── pipelines.py           AI pipelines overview page
│   ├── repo.py, db.py         database access
│   ├── session.py, config.py  sign-in session and settings
│   ├── migrate.py             applies the database migrations
│   ├── templates/             Jinja2 pages
│   └── static/                one small mock-up script
├── db/
│   ├── init/                  creates the three MySQL users on first start
│   └── migrations/            numbered, checksummed schema files 0001-0006
├── tests/
│   ├── unit/                  tests that need no database
│   └── integration/           tests that need MySQL
├── docs/                      traceability matrix, demo guide, AI-assistance record, backlog, diagram
├── docker-compose.yml         MySQL 8.4 for local use
├── requirements*.txt          Python dependencies
├── CONTRIBUTING.md            how to work on the project
└── SECURITY.md                how to report a problem
```

## 4. Prerequisites

- Python **3.11 or newer**
- Docker with Docker Compose v2 (for MySQL 8.4)
- Git
- About 500 MB of free disk for the MySQL image

## 5. Setup and configuration

```bash
git clone https://github.com/osicp/Technology_Development_Platform_MVP.git
cd Technology_Development_Platform_MVP

python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env        # then edit .env (see below)
```

Edit `.env`. The application **refuses to start** while any secret still says `change-me`, so choose real values for `MYSQL_ROOT_PASSWORD`, `DB_APP_PASSWORD`, `DB_SYNC_PASSWORD`, `DB_VAULT_PASSWORD` and `APP_SECRET` (any long random string is fine; this is local development). Leave everything else at its default for the first run.

| Setting | Default | Meaning |
|---|---|---|
| `MYSQL_HOST`, `MYSQL_PORT` | `127.0.0.1`, `3307` | Docker publishes MySQL on host port 3307 |
| `AI_MODE` | `manual` | `manual` always routes to hand drafting. `real` calls a provider **only if** `AI_ATTESTATION_VERIFIED=true` and a key is set |
| `AI_PROVIDER` | `anthropic` | `anthropic` or `openai` (any OpenAI-compatible endpoint, https only) |
| `SFDC_API_TOKEN` | empty | Empty disables the sync. Use `mock-token` with the local mock |
| `SFDC_MOCK_URL` | `http://localhost:8081` | Where the sync looks for Salesforce |
| `SYNC_DAILY_CALL_BUDGET`, `SYNC_MANUAL_COOLDOWN_SECONDS` | `25000`, `120` | Sync throttles |

Start the database and create the schema:

```bash
docker compose up -d                 # first start also creates the three DB users
docker compose ps                    # wait until otd-mysql is "healthy"

set -a; source .env; set +a          # export the settings to this shell
export PYTHONPATH=src
python -m otd.migrate                # prints: applied: 0001, ... 0006
```

To start over with an empty database: `docker compose down -v` and repeat the steps above. (The user-creation script only runs when the data volume is new.)

## 6. Run

Open two terminals in the repository, each with the virtual environment active and the settings exported (`set -a; source .env; set +a; export PYTHONPATH=src`).

```bash
# Terminal 1: the application
uvicorn otd.main:app --env-file .env --port 8000

# Terminal 2: the mock Salesforce (only needed for the sync page)
python -m otd.sfdc_mock serve --port 8081
```

Then open http://localhost:8000/login. There is no password: this page is a stand-in for FAU single sign-on. Pick a synthetic user to see the platform as that role. Health check: http://localhost:8000/health returns `{"status":"ok","database":"up"}`.

Seeded users: Synthetic PI, Synthetic BD Student, Synthetic BD Lead, Synthetic Marketing Student, Synthetic Marketing Lead, Synthetic Salesforce Specialist, Synthetic IT Support, Research Commercialization Specialist (synthetic), IP Lawyer (synthetic), Synthetic Leadership, Synthetic Mentor.

Optional commands:

```bash
python -m otd.sync run                                              # one scheduled read-only sync pass
python -m otd.sfdc_mock set-wellspring 2026-ENGR-0001 WS-2026-0001  # simulate the IP Lawyer entering a Wellspring ID in the real systems
```

`python -m otd.sfdc_mock` creates `sfdc_mock_data.json` in the current directory (git-ignored) so a demo can change Salesforce without the platform ever writing to it.

## 7. Test

```bash
# Unit tests: no database needed (web tests need the packages from requirements-dev.txt)
python -m pytest -q tests/unit

# Integration tests: need `docker compose up -d`, migrations applied and the settings exported
set -a; source .env; set +a
python -m pytest -q tests/integration
```

Unit tests skip nothing except web tests when FastAPI is not installed. Integration tests skip themselves with a clear message when MySQL or the environment is missing. They use run-unique identifiers, so they can be repeated against the same database. Development is test-first: see [`CONTRIBUTING.md`](CONTRIBUTING.md). GitHub Actions runs the unit suite on every push.

What the tests cover, by area:

| Area | Examples of what is proven |
|---|---|
| Level 1 scanner | SSN, card (Luhn), passport, health-record and account patterns; Unicode tricks; oversize input is blocked, not skipped |
| Intake | Field validation, nothing stored on a block, blind ticket proves zero bytes persisted |
| Review chain | Wrong role, wrong team, skipped tier, missing return note and restricted matters are all refused |
| Database | App user cannot write `wellspring_id`; audit log and review decisions reject UPDATE and DELETE even for root; concurrent tracking codes never collide |
| AI adapter | Manual unless attested and keyed; sensitive input never leaves; sensitive output is discarded; failures give a safe message |
| Sync | GET only; budget, cooldown and single-flight; bad Salesforce data is flagged, not stored |
| Web | Every protected path returns 403 for every role that lacks permission; hostile text is escaped |

## 8. Sample data guidance

- All seed data is synthetic (`db/migrations/0004` and `0005`; the mock Salesforce defaults). College names carry the suffix "(synthetic)".
- The dashboard's charts and faculty table are invented and labelled *Mock-up: synthetic sample data*. Only the last card ("Live from this database") shows real counts.
- To try the Level 1 block, type an obviously fake pattern such as `123-45-6789`. Never type a real identifier.
- `.env` and `sfdc_mock_data.json` are git-ignored. Never commit keys.

## 9. AI assistance

Generative AI helped plan slices, write and review code and tests, diagnose failures and draft documentation. The developer reviewed and ran every change, wrote the requirements and decisions, and owns the result. What was asked, what was rejected or revised, and what was validated is recorded in [`docs/ai-assistance.md`](docs/ai-assistance.md) and in the commit history. Inside the product, AI is a **drafting aid only**: its output enters the review chain as `[AI-Generated Draft] [Unverified]` and cannot skip a human tier.

## 10. Known limitations

This is an educational prototype. Do not use it with real data.

**Security and deployment**
- Sign-in is a demo stand-in for FAU SSO. The session cookie is signed and HTTP-only but not `Secure`, and there are no CSRF tokens. Run it on localhost only.
- No TLS or encryption at rest in the local Docker setup.
- Audit-log retention (30 days) is documented, not implemented.

**Built differently from the architecture package** (reasons in the report)
- A BD Lead role was added; the review chain applies to *deliverables*, not to the matter; new deliverables start at Staff Review and `ai_draft` is used only after a return.
- The AI adapter's own gate is: attestation flag, API key and a Level 1 re-scan. The architecture's three disclosure signals (PI declaration, Wellspring ID, IP Lawyer verification) are applied only as the **dispatch lock** shown on each deliverable (together with approval and export status). Nothing in the platform sends anything outside, and the IP Lawyer's disclosure-verification step has no screen yet.
- The live call to a real AI provider is **unverified**; it is tested with a fake provider only.

**Stand-ins and placeholders**
- Salesforce is a local mock. The read-only design is real (GET-only client, database grants), but it has never talked to a live org.
- `otd_vault` exists with its own role but holds no records. *Export holds* and *Blind triage* are placeholder pages; blind tickets are saved but there is no list screen.
- Document upload is a screen mock-up that stays in the browser.

**Designed or mock-up only**: the one-click disclosure gate for the IP Lawyer and the licensing-or-spin-out choice (steps 5 and 6 of the diagram), duplicate screening, 14-day stall and IRB timers, lexical and semantic search, CSV export, marketing pipeline view, BD tracker with Red/Yellow/Green, telemetry, mentor portal with TOTP, e-mail and Qualtrics intake, staff assignment to campaigns.

**Evidence limits**: no load test, no usability study, and the stakeholder discovery behind the requirements is summarized in the report, not reproduced here.

## 11. License and security

This project has no license: it is a course submission and all rights are reserved by the author (Oswaldo Carretero, 2026). Security reports: see [`SECURITY.md`](SECURITY.md).
