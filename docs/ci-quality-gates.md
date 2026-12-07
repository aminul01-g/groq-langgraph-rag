# CI quality gates and branch protection

What runs where, what the benchmark regression gate tolerates, and the one
manual step the repo owner enables in GitHub settings.

## Workflows

| Workflow | Trigger | Jobs / checks |
|---|---|---|
| `CI` (`.github/workflows/ci.yml`) | Pull requests; pushes to `main` and `flagship/**` | `quality`: ruff check, ruff format check, mypy (strict), pytest with coverage gate (`--cov-fail-under=60`), hashing-embedder SciFact smoke (25 queries). `docker`: image build + smoke run (health, readiness, one cited answer). |
| `Nightly benchmark` (`.github/workflows/nightly.yml`) | Daily 03:17 UTC (09:17 Asia/Dhaka); manual `workflow_dispatch` | Full SciFact benchmark with the real embedder (300 queries), regression gate against the committed baseline, SQuAD template benchmark (report only). Fresh result files are uploaded as the `nightly-benchmark-results` artifact (30-day retention). |

The PR smoke run deliberately uses the hashing stand-in embedder: it is a
harness check (fast, no model download), never a quality number, and it
cannot enter the regression gate (see below).

## Benchmark regression gate

- Compares a fresh full SciFact run against the committed baseline in
  `benchmarks/results/scifact-results.json`, per method (`bm25`, `dense`,
  `hybrid`), on the primary metric **nDCG@10**.
- **Tolerance: 0.02 absolute.** A drop of exactly 0.02 passes; a drop beyond
  0.02 fails the nightly job. Improvements always pass.
- The gate is fail-closed: embedder-name mismatch, dataset SHA-256 checksum
  mismatch, differing document/query counts, a missing method, or a
  missing/non-numeric metric fails the comparison instead of passing
  silently. Smoke/mock runs (hashing embedder, partial query sets) are
  rejected by these checks by construction.
- Implementation: `src/grounded/benchmarks/regression.py`; boundary cases
  are unit-tested in `tests/test_regression_gate.py` (hand-computed:
  hybrid 0.7029 → 0.6829 passes, → 0.6828 fails at tolerance 0.02).
- Exit codes: `0` pass, `1` regression/invalid comparison, `2` unreadable
  input file.

Local reproduction (identical commands to CI):

```bash
python -m grounded.cli benchmark scifact --embedder fastembed --out /tmp/bench-full
python -m grounded.benchmarks.regression \
  --baseline benchmarks/results/scifact-results.json \
  --current /tmp/bench-full/scifact-results.json \
  --tolerance 0.02
```

## Required checks — owner action in GitHub settings

Branch protection cannot be set from this repo; the owner enables it once:

1. Open a pull request (or run CI once) so the checks exist, then go to
   **Settings → Branches → Add rule** for `main`.
2. Enable **Require status checks to pass before merging** and select:
   - `quality`
   - `docker`
3. Recommended: enable **Require a pull request before merging** and
   **Do not allow bypassing the above settings** off (owner bypass stays
   available for emergencies).

Until this is enabled, the checks are advisory only — a red `quality` or
`docker` job does not block merging.

## Updating the committed baseline

Only after a full fastembed run whose dataset checksums match the current
baseline and whose diff has been reviewed:

1. Re-run the full benchmark command above (nightly does this too; its
   artifact carries the fresh `scifact-results.json`).
2. Copy the fresh result files over `benchmarks/results/scifact-results.*`
   in the same PR, with a commit message stating the old → new nDCG@10 per
   method and why the shift is expected (e.g. dependency/model change).
3. Never edit result numbers by hand; the gate compares files, and a
   hand-edited baseline silently redefines "regression".

## Local CI reproduction

```bash
uv tool run ruff check src tests
uv tool run ruff format --check src tests
python -m mypy
python -m pytest tests -q --cov=grounded --cov-report=term-missing --cov-fail-under=60
python -m grounded.cli benchmark scifact --embedder hashing --max-queries 25 --out /tmp/bench-smoke
docker build -t grounded-rag:ci .
```
