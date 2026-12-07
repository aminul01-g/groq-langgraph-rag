# Contributing

## Ground rules

1. **Preserve the frozen core.** `src/grounded/` and `benchmarks/results/` are
   historical measurement evidence. Do not edit them to change numbers;
   run new experiments as new artifacts (see `docs/EVALUATION_METHODOLOGY.md`).
2. **Inspect before modifying.** Read the surrounding code and tests first;
   keep changes minimal and consistent with existing style.
3. **No fake functionality.** Every visible control must execute through the
   backend. No placeholder buttons, no hardcoded analytics, no mock data
   presented as real.
4. **Never commit secrets.** `.env` is gitignored; use `.env.example` values
   only. Provider keys entered in the UI are encrypted at rest — never log them.

## Development setup

```bash
pip install -e ".[platform,dev]"     # backend + tests
cd apps/web && npm install           # frontend
JWT_SECRET=dev APP_ENCRYPTION_KEY=$(python -c "from rag_studio.config import generate_encryption_key; print(generate_encryption_key())") rag-studio
npm --prefix apps/web run dev        # UI on :5173
```

## Quality gates (must pass before merging)

```bash
python -m pytest -q                                            # full suite (mock providers; no real keys needed)
python -m ruff check src tests && python -m ruff format --check src tests
python -m mypy                                                 # strict on src/grounded per repo config
npm --prefix apps/web run build                                # frontend type-check + build
```

Note: 4 pre-existing mypy `type-arg` warnings in `src/grounded/evidence.py`
and one format nit in the owner's uncommitted `tests/test_evidence.py` are
known and tracked in `docs/IMPLEMENTATION_REPORT.md` — don't add new ones.

## Conventions

- Python: type annotations, `ruff` style (line length 100), small single-purpose
  functions, explicit error handling (no bare swallow), `??`-style defaults
  where applicable in TS.
- Frontend: TypeScript, API contracts only via `apps/web/src/api.ts`
  (which transparently refreshes expired access tokens), no business logic
  duplicated from the backend.
- Commits: imperative mood, `type(scope): description`, atomic logical changes.
  Never rewrite existing history or commit other people's uncommitted work.
- Docs: update `docs/IMPLEMENTATION_REPORT.md` status lists and `CHANGELOG.md`
  with behaviour changes; measured claims need a reproducible command.
