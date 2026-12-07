# Demo guide

How to run the prototype locally and walk through it: first the normal path, then the exception paths. Plan for about 15
minutes. Everything uses synthetic data. The script follows the order in which a concept moves through the office.

## 0. Before the demo

Follow README sections 5 and 6. For a clean demo, reset the database first so the first concept gets the code
`2026-ENGR-0001`:

```bash
docker compose down -v && docker compose up -d      # wait until `docker compose ps` shows healthy
set -a; source .env; set +a; export PYTHONPATH=src
python -m otd.migrate                                # applied: 0001 ... 0006
rm -f sfdc_mock_data.json                            # forget any earlier mock Salesforce edits
```

Open three terminals in the repository (virtual environment active, settings exported in each):

| Terminal | Command |
|---|---|
| 1 | `uvicorn otd.main:app --env-file .env --port 8000` |
| 2 | `python -m otd.sfdc_mock serve --port 8081` |
| 3 | spare, for the Wellspring command and the database check |

`.env` needs `SFDC_API_TOKEN=mock-token` for the sync steps, and `AI_MODE=manual`, `AI_ATTESTATION_VERIFIED=false`.

Check: http://localhost:8000/health shows `{"status":"ok","database":"up"}`. Then open http://localhost:8000/login.
Sign-in is a picker (no password): it stands in for FAU single sign-on. To switch role, press **Sign out** and pick another
user.

## 1. Normal path

Story: a researcher submits a concept, student staff draft marketing material, five reviewers approve it in order, and the
office keeps track of who it is waiting on.

| # | Sign in as | Do | Expect |
|---|---|---|---|
| 1 | Synthetic PI | **Submit concept**. Fill every field with plain invented text, for example title "Synthetic water sensor", solution brief "A low-cost sensor that reports pipe pressure". Leave disclosure at *pre-disclosure*. Submit. | "Concept submitted" and a tracking code `2026-ENGR-0001`. Home now shows "Your matters: 1". |
| 2 | Synthetic BD Student | **All matters**, open `2026-ENGR-0001`. Left column shows tracking code, description, **Waiting on**, **Last action**, **Wellspring ID: Pending Wellspring API Sync**. Under *Add a draft deliverable* write a Commercial summary and add it. | The deliverable appears with the badge **[AI-Generated Draft] [Unverified]**, "Waiting on: Staff review (BD)", and an orange box "External dispatch and export are blocked" listing why. |
| 3 | Synthetic BD Student | In the deliverable press **Approve and advance**. | Waiting on moves to "Lead review (BD Lead)". The progress bar advances one step. |
| 4 | Synthetic BD Lead, then Research Commercialization Specialist (synthetic), then IP Lawyer (synthetic) | Open **Review queue**, open the item, press **Approve and advance** each time. | Each person sees the item only when it is their turn. The review history lists each decision with role. |
| 5 | Synthetic PI | **My matters**, open the matter, approve the last step. | Badge becomes **[Human-Approved]** and "Waiting on: Complete". Dispatch is still blocked: "Export-control status is not verified clear". |
| 6 | Research Commercialization Specialist (synthetic) | On the matter page set **Export status** to *clear* and update. | The dispatch box turns green: "External dispatch is allowed for this deliverable." (The platform sends nothing; this shows the lock a real dispatch would need.) |

Now the CRM sync (read-only):

| # | Do | Expect |
|---|---|---|
| 7 | Terminal 3: `python -m otd.sfdc_mock set-wellspring 2026-ENGR-0001 WS-2026-0001` | This edits only the mock's own data file, simulating the IP Lawyer entering an ID in the real systems. |
| 8 | Sign in as Synthetic Salesforce Specialist, open **Salesforce sync**, press **Refresh now**. | "Sync finished". Contacts cached: 3. Matters updated: 1. Two open flags (see X8). Open the matter: **Wellspring ID WS-2026-0001**. |
| 9 | Sign in as Synthetic Leadership, open **Dashboard**. | Banner "Mock-up: synthetic sample data", four colored charts with legends (opportunities and account activity bars; revenue vs legal cost and output vs input scatters), the faculty table, and a last card "Live from this database" with real counts. The IP Lawyer and Commercialization Specialist can open the same page. |
| 10 | Synthetic Leadership or IT Support, open **AI pipelines**. | Five pipelines, each marked Partial, Designed or Mock-up with what is built and what is not. |

## 2. Exception paths

Each shows the system refusing safely. Run them in any order.

| # | Sign in as | Do | Expect | What it proves |
|---|---|---|---|---|
| X1 | Synthetic PI | **Submit concept**, and type the fake pattern `123-45-6789` into any text box. Submit. | A red box: "This submission could not be accepted. Sensitive data was detected in: *field name*. Nothing you typed was stored. Reference: *incident id*." The form is empty again. No new matter appears in **My matters**. | Level 1 data is rejected before storage; the page never echoes it |
| X1b | (terminal 3) | `docker compose exec mysql mysql -uroot -p"$MYSQL_ROOT_PASSWORD" otd_core -e "SELECT incident_id, ingress_channel, rule_category FROM blind_triage_ticket; SELECT COUNT(*) FROM matter;"` | One ticket with the category (for example `ssn`) and a matter count unchanged by the blocked attempt. No text from the form anywhere. | The blind ticket holds no content |
| X2 | Synthetic BD Student | Open http://localhost:8000/intake directly. Then, as Synthetic PI, open /dashboard. | "Not permitted: Your role (bd_student) does not have access to this page." and the same for the PI on the dashboard. The server refuses, not just the menu. | Access control is enforced on the server |
| X3 | Synthetic BD Student | On a matter press **Generate AI draft**. | "AI drafting is not available (AI drafting is switched off), so write the draft by hand below." Nothing is saved. | AI is off by default and fails closed |
| X4 | Synthetic BD Lead | On a deliverable waiting for Lead review press **Return for revision** with the note left empty. | "A note is required when returning a deliverable for revision." Repeat with a note: the item goes back exactly one step and shows **[Returned for Revision]**. | A return needs a reason and moves one tier back |
| X5 | Synthetic Marketing Lead | Open the same BD deliverable while it waits for Lead review. | No approve or return buttons. Review is scoped to the owning team. | Team scoping |
| X6 | Research Commercialization Specialist (synthetic) | On a matter set **Export status** to *restricted*. Then sign in as Synthetic BD Student. | The matter is gone from **All matters**; opening its URL gives "That item was not found." The Specialist and IP Lawyer still see it. | Export-restricted matters are hidden from everyone else |
| X7 | Salesforce Specialist | Press **Refresh now** twice within two minutes. | "Wait *N* seconds before refreshing again." | Sync cooldown |
| X8 | Salesforce Specialist | Read the flags on the sync page after a refresh. | Two flags. Record `003SYN0004`: "Contained Level 1 data, so it was discarded. Fix the record in Salesforce." (that contact is not cached). Record `a01SYN0001`: "No matter here has that tracking code." (the mock's built-in sample points at a matter that does not exist here). | Level 1 data in the CRM is discarded and flagged |
| X9 | Salesforce Specialist | Stop terminal 2 (Ctrl+C), wait two minutes, press **Refresh now**. | "Salesforce could not be reached." The run is recorded as failed and the earlier data is unchanged. Restart terminal 2 afterwards. | The sync fails safely |
| X10 | any | Run `docker compose stop mysql`, then reload /health. Start it again with `docker compose start mysql`. | `{"status":"degraded","database":"down"}` with HTTP 503. | Health check reports an outage |

Optional: submit a second concept declared **post-disclosure** and take it through every approval and set export to clear.
The dispatch box stays orange ("Disclosure status conflict") because the IP Lawyer's disclosure verification has no screen
yet. This is a known gap, shown on purpose as fail-closed behavior.

## 3. Show the evidence

```bash
python -m pytest -q tests/unit
python -m pytest -q tests/integration      # needs the database and exported settings
```

Mention what the integration tests prove that the application alone cannot: the database refuses to let the app user write
`wellspring_id`, rejects UPDATE and DELETE on the audit log even for the root user, and never hands out the same tracking
code twice under concurrent load.

## 4. If something goes wrong

| Symptom | Fix |
|---|---|
| App exits with "Replace placeholder values" | A secret in `.env` still says `change-me` |
| Migration cannot connect | `docker compose ps` must show `healthy`; port 3307 must be free; settings exported in this shell |
| Sync page says "not configured" | Set `SFDC_API_TOKEN=mock-token` in `.env` and restart the app |
| Sync says "could not be reached" | Start terminal 2 (mock Salesforce on port 8081) |
| Tracking code is not `2026-ENGR-0001` | The database was not reset; the code simply continues the sequence |
| Anything odd after a failed run | Repeat section 0 to reset |

## 5. Not shown, and why

Real AI drafting (switched off until an institution attests it; the live provider call is unverified), real FAU sign-in,
document upload (mock-up only), duplicate screening, stall timers, search, CSV export and the mentor portal (designed, not
built). See README section 10 and `docs/requirements-traceability.md`.
