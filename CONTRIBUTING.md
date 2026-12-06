# Contributing

This is a course project maintained by one developer, but it is organized the way a team project would be, so the history stays readable and every claim can be traced to evidence. The same rules apply to anyone who sends a change.

## 1. Set up

Follow README sections 4 to 7 (virtual environment, `.env`, Docker MySQL, migrations). Use synthetic data only.

## 2. Workflow: test first

1. Pick a backlog item and name its requirement ID (for example `FR-CORRECTION-02`; see `docs/requirements-traceability.md`).
2. **Red.** Write the failing test and commit it alone. Run it and read the failure: it must fail for the reason you expect.
3. **Green.** Write the smallest change that passes, and commit it.
4. **Refactor.** Clean up while the tests stay green.
5. Before opening a pull request run both suites:
   ```bash
   python -m pytest -q tests/unit
   set -a; source .env; set +a; python -m pytest -q tests/integration
   ```

Put logic in pure functions where you can (see `level1.py`, `review.py`, `status.py`): they are tested without a database. Use integration tests for anything the database must enforce (privileges, triggers, uniqueness, locks).

## 3. Branches, commits, pull requests

- One branch per slice, named `feat/slice-NN-short-name` (or `fix/...`, `docs/...`). Never commit directly to `main`.
- Commits follow Conventional Commits with the requirement ID in the scope: `test(FR-Extraction-03): sync refuses a second run inside the cooldown`, then `feat(FR-Extraction-03): ...`. Types: `test`, `feat`, `fix`, `refactor`, `docs`, `chore`.
- Pull requests use the template in `.github/pull_request_template.md`. Merge only when the unit suite passes in CI and the integration suite passes locally.

## 4. Rules that protect the design

These are the decisions the tests defend. Do not weaken one without a documented reason.

- **Fail closed.** An unknown role, state, setting or error means deny or fall back to manual work, never allow.
- **Access rules live in `src/otd/rbac.py`.** Add the permission, the path mapping and the menu entry there, and write the denied-case test for every other role. Pages must not decide access on their own.
- **Level 1 data (Policy 10.7) is rejected before anything is stored.** Never log, echo, store or send submitted text in an error message, a ticket or an audit row. Error pages show a short fixed phrase and an incident reference only.
- **Escape every value.** Templates use autoescaping; SVG labels go through `html.escape`. Do not add inline scripts or loosen the Content Security Policy.
- **The sync is read-only.** The Salesforce client may only issue GET. Nothing in the platform writes to a CRM or sends e-mail.
- **Migrations.** Add a new numbered file in `db/migrations/` (statements separated by `-- @@`). Applied migrations are checksummed: never edit one, add the next number. Grant only the columns a role needs.
- **AI is a drafting aid.** Its output must enter the review chain as an unverified draft. Only the five project fields are sent to a model, never the inventor biography. Changes to prompts, scanning or dispatch need tests with a fake provider, not a live key.
- **Secrets.** Never commit `.env`, keys or tokens. If one is committed, rotate it: deleting the file does not remove it from history.
- **Public documents use role titles** ("IP Lawyer", "Research Commercialization Specialist"), not individual staff names.

## 5. Using generative AI

AI may propose plans, code, tests and wording. Treat every output as a candidate: read it, run it, and keep the parts you can explain and defend. You remain responsible for correctness, security, privacy and fit with the requirements.

- Record material help, rejected or revised output and what you validated in `docs/ai-assistance.md`.
- Commits that AI helped write carry a `Co-Authored-By` trailer.
- Do not paste generated text into the report or docs without rewriting it so it matches what the code actually does.

## 6. Definition of done

- [ ] Red and green commits exist for the change
- [ ] Both test suites pass
- [ ] Denied and error paths have tests, not just the happy path
- [ ] README limitations and `docs/requirements-traceability.md` still match reality
- [ ] No secrets, real data or individual staff names added

## 7. Reporting security problems

See `SECURITY.md`. Report a committed secret or sensitive data privately to the repository owner, not in a public issue.
