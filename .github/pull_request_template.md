## What and why
Name the requirement ID(s), for example FR-CORRECTION-02.

## Evidence
- [ ] Failing test committed first (red), then the code (green)
- [ ] `python -m pytest -q tests/unit` passes
- [ ] `python -m pytest -q tests/integration` passes (when the database or a migration changed)

## Checks
- [ ] Synthetic data only; no secrets or real names
- [ ] Access rules live in `src/otd/rbac.py` with a denied-case test
- [ ] Error pages and logs never echo submitted text
- [ ] Traceability matrix and README limitations still tell the truth
- [ ] AI help recorded in `docs/ai-assistance.md`
