# AI assistance record

Generative AI (an AI coding assistant, Claude) was used as an assistant throughout the project. This file records what it was
used for, what was wrong or rejected, and how the work was checked. The developer set the scope, made the design decisions,
ran every test suite on his own machine and is responsible for the result.

## 1. How it was used

| Area | What the assistant did | What the developer did |
|---|---|---|
| Planning | Proposed vertical slices from the architecture package (skeleton, scanner, intake, review chain, AI adapter, sync, dashboard) | Chose and ordered the slices, cut scope that would not fit (see README section 10) |
| Code | Drafted modules and templates one slice at a time, after explaining the step | Read each change, ran it, corrected or rejected it |
| Tests | Wrote failing tests first for each slice (red commit), then the code to pass them (green commit) | Ran unit and integration suites against a real MySQL in Docker and reported failures back |
| Debugging | Diagnosed failures from pasted output | Confirmed fixes by re-running |
| Documentation | Drafted README, contributing guide, traceability matrix and report text from the code | Checked every claim against the code and removed or corrected overstatements |

## 2. Defects in AI-proposed work that testing caught

These show why output was treated as a candidate, not as an answer.

| # | What went wrong | How it was found | Fix |
|---|---|---|---|
| 1 | An integration test expected new deliverables to start in `ai_draft`; the design starts them at Staff Review | Failing integration test | Test corrected to match deviation D3 |
| 2 | A template context key named `status` collided with the page helper's `status` argument, breaking six `/sync` page tests | Failing unit tests | Key renamed to `sync` |
| 3 | A SQL `LIKE '%...'` with no parameters raised a formatting error in the database driver | Failing integration test | Replaced with `LOCATE` |
| 4 | Sync integration tests reused fixed Wellspring IDs; the unique key made later runs fail | Four failing integration tests on a repeat run | Run-unique IDs and far-future per-run dates |
| 5 | The mock Salesforce command line crashed with a traceback on a mistyped tracking code | Developer ran it by hand | Friendly error messages, tested |
| 6 | A first AI-adapter design assumed the Anthropic wire format only; the campus provider uses an OpenAI-compatible format and returned HTTP 403 | Developer's manual try with a real key | Provider switch added (`AI_PROVIDER`), https required. The live call is **still unverified**; AI stays in manual mode |

## 3. Suggestions rejected or changed

- The 9-stage marketing document chain described in stakeholder messages was **not** adopted; the 5-tier chain from the
  architecture was kept and a BD Lead role added (deviations D1-D2).
- A dashboard scatter plot of idle days against deliverables was dropped in favour of revenue against patent legal costs and
  commercialization output against innovation input, which match what leadership asked to see.
- Real-time AI calls on page load, JavaScript chart libraries and an in-app password system were not used: they widened the
  attack surface or the scope without serving the demonstrated workflow.
- Features that could not be finished with evidence (duplicate screening, stall timers, semantic search, CSV export, mentor
  portal) are labelled Designed or Mock-up instead of being faked.

## 4. Controls on AI inside the product

AI is off by default. It can run only when `AI_MODE=real`, `AI_ATTESTATION_VERIFIED=true` and a key are all set. Only five
project-description fields are sent, never the inventor biography. Input and output are scanned for Level 1 data; failures fall
back to manual drafting with a fixed message. Every AI draft is saved as `[AI-Generated Draft] [Unverified]` and must pass the
human review chain.

## 5. Validation

- Unit tests (no database) and integration tests (real MySQL 8.4) run by the developer; see README section 7.
- The database itself rejects forbidden writes (immutable tracking codes and audit rows, no write to `wellspring_id` for the
  app user), so those rules do not depend on application code being correct.
- Pages were checked by running the app and by rendering templates with screenshots.
- Not validated: a live AI provider call, a live Salesforce org, performance under load, usability with real staff.

## 6. Developer notes
This is an early, stripped-down version used to test core ideas, workflows, and value propositions with minimal time and risk before building the full product. I provided the ai assisstant with context and directives on how to accomplish them, but verified, tested and commited each step manually. This allowed for a fluent continuation of the project, avoiding going back for corrections or adding extra features. Nonetheless, if I could do something differently, is that I would plan the UI design in advance since this was the area that took the longest.
