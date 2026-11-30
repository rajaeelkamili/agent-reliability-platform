# ADR 0004 — Evaluation and benchmarking

- Status: Accepted, core implemented (calibration workflow and extra evaluators pending)
- Date: 2026-11-30

## Context

The original evaluation was substring matching, reported as "accuracy", with provider errors
silently skipped. Benchmarking used one run, no seeds, no confidence intervals, and a p95 index
that was off by one. Routing then used a hardcoded quality table.

## Decision

### Evaluation

- Evaluators are first-class, versioned records: `evaluator_id`, `version`, `kind`
  (`deterministic`, `reference`, `judge`), rubric, model, seed, temperature, and code/config hash.
- Results are stored per item with score, confidence (when available), and error information.
- Judge evaluators must be calibrated against a labelled set; calibration results are part of the
  evaluator version.
- Aggregate metrics include sample count, coverage, error rate, and bootstrap confidence intervals.
- Human feedback is an evaluator input, not a separate spreadsheet.

### Benchmarking

- Datasets are immutable versions identified by content hash.
- A run manifest records dataset version, model ids, evaluator versions, seeds, temperatures,
  repetitions, and provider mode (`real` or `simulation`).
- Repeated trials are required for reported intervals. Single-run numbers are labelled as such.
- Latency percentiles use nearest-rank; cost is computed from token counts and registry prices.
- Provider errors are counted; accuracy is reported over scored items and coverage separately.

### Mock provider

When no provider key is configured, a deterministic mock returns fixed answers for known prompts
and labels every result `simulation: true`. Mock results must never be presented as production
measurements.

## Consequences

- More tables and a runner/worker; evaluation no longer fits in one request handler.
- Reports are larger but auditable.
- The current `substring_match_v1` evaluator remains for smoke tests only and says so in its
  limitations field.
