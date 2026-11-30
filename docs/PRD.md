# Product Requirements Document

## Problem

Teams shipping AI agents cannot answer, with evidence, why an execution failed, whether a change
improved quality, what a model call actually cost, or whether a routing decision was justified.
Existing dashboards show latency and tokens but do not connect traces to evaluation, deployment
changes, experiments, and budgets in one auditable system.

## Users

| Persona | Job to be done |
|---|---|
| Agent developer | Reproduce a failed run, find the failing span/tool/model, fix it |
| LLMOps engineer | Compare models/prompts on a fixed dataset with uncertainty |
| Platform engineer | Enforce tenancy, budgets, retention, and SLOs |
| Product owner | Decide whether a candidate policy is safe to roll out |
| Security reviewer | Understand where prompts, keys, and tenant data live |

## Product principles

1. **Evidence over decoration.** Every score links to a dataset, evaluator version, and run.
2. **Reproducibility.** Fixed dataset versions, seeds, temperatures, and repeated trials.
3. **Explainability.** Routing and experiments record candidates, constraints, and decisions.
4. **Tenant isolation by default.** Every row and query is tenant scoped.
5. **Failures are data.** Provider errors, partial traces, and timeouts are recorded, not hidden.
6. **No fabricated measurements.** Simulations are labelled; unmeasured quality is reported as
   unmeasured.

## Functional requirements and acceptance criteria

### R1 — Ingestion and tracing

- Accept nested traces/spans with tool, model, retrieval, retry, token, cost, and error fields.
- Reconstruct parent/child trees, identify the critical path, and attribute latency.
- Accept partial traces and late spans without data loss.
- **Acceptance:** duplicate delivery of the same span yields one row; a trace with an orphan parent
  is still readable; critical path sums to the trace wall-clock time within tolerance.

### R2 — Evaluation

- Deterministic, reference-based, and LLM-judge evaluators with versioned rubrics.
- Dimensions: correctness, groundedness, retrieval quality, tool correctness, safety, format.
- Human feedback ingestion.
- **Acceptance:** the same dataset version + evaluator version + seed reproduces identical scores;
  judge calibration is reported against a labelled set; uncertainty is reported.

### R3 — Benchmarking

- Fixed datasets, repeated runs, confidence intervals, p50/p95/p99, tokens, cost, quality.
- Real providers when keys exist; deterministic mock provider otherwise, labelled `simulation`.
- **Acceptance:** a report can be regenerated from its manifest; no metric lacks a source.

### R4 — Routing

- Route by task type, context size, measured quality, latency objective, availability, and budget.
- Fallback chain and explicit decision record.
- **Acceptance:** every decision lists candidates, rejection reasons, policy version, and whether
  constraints were relaxed (never silently).

### R5 — Root-cause analysis

- Correlate failures with model versions, prompt versions, tools, retrieval sources, and config
  changes.
- **Acceptance:** an RCA report links each hypothesis to trace/span/config evidence and states
  confidence; no causal claim without an experiment.

### R6 — Experiments

- Baseline vs candidate, canary, shadow, guardrail metrics, regression detection, rollback,
  human approval.
- **Acceptance:** every experiment has an immutable manifest, assignment log, guardrail result, and
  approval record; rollback is one audited action.

### R7 — Budgets and reliability

- Per-tenant/project/agent budgets, token limits, spend alerts, rate-limit handling, SLOs.
- **Acceptance:** a hard budget blocks or degrades routing with an audited reason; SLO burn is
  computed from traces, not estimates.

### R8 — Security and operations

- Scoped API keys, tenant isolation, redaction, retention, audit log, migrations, health, metrics.
- **Acceptance:** cross-tenant reads return 404; keys are stored hashed; logs contain no raw keys
  or prompt bodies; retention deletes expired payloads.

## Non-goals for v1

- A general-purpose APM replacement.
- A prompt IDE or agent builder.
- Automatic production mutation without human approval.
- Storing chain-of-thought or provider secrets.

## Success metrics (to be measured, not assumed)

- Ingest-to-query p95 latency.
- Percentage of traces with complete parent/child reconstruction.
- Evaluation reproducibility rate across reruns.
- Routing decision explainability coverage (candidates with reasons / decisions).
- Budget enforcement accuracy.
- Cross-tenant isolation test coverage.

## Current status

Phase 1 (foundations: tenancy/auth, migrations, health, packaging, CI, mock provider, honest
metrics) is implemented and tested. See `docs/IMPLEMENTATION_PLAN.md`.
