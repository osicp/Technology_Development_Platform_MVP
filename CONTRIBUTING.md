# Contributing

This is a course project maintained by one developer. These conventions keep the history readable and the evidence traceable.

## Workflow (test-driven)
1. Pick a backlog item tied to a requirement ID (for example `FR-Extraction-01`).
2. **Red:** write a failing test first.
3. **Green:** write the smallest code that passes.
4. **Refactor:** clean up while tests stay green.

## Branches and commits
- Short-lived branches such as `feat/fr-extraction-01-sanitizer`.
- Commit messages follow Conventional Commits and cite the requirement ID, for example `test(FR-Extraction-01): block SSN pattern in intake`.
- Use `test:`, `feat:`, `refactor:`, `docs:`, `chore:` types.
- Commits that AI helped write carry the attribution trailer.

## Rules
- Synthetic data only. No real disclosures, personal data, credentials, or keys.
- Never commit `.env`. If a secret is committed, rotate it; deleting the file does not remove it from history.
- Public docs use role titles, not individual staff names.
