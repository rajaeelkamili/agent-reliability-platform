# ADR 0005 — Routing and controlled experiments

- Status: Accepted, routing/budgets implemented; controlled experiments (canary, shadow, rollback,
  approval) implemented at the core level with sequential A/B and human-in-the-loop workflow open.
- Date: 2026-11-30

## Context

Routing must choose a model from measured evidence under constraints, and must explain the choice.
Optimizations must be auditable and reversible. The original router used a hardcoded quality map and
silently relaxed constraints when nothing matched.

## Decision

### Routing

- Quality comes from completed benchmark results for the tenant/model, latest run first. If no
  measurement exists, quality is `null` and the decision says `quality_source: unmeasured`.
- Simulated benchmark results are never evidence: they are excluded from quality and latency
  (`routing-v2`; `routing-v1` counted them as measured).
- Score weights are policy preferences, not measurements. Each decision stores them in
  `evidence.score_policy`.
- A quality floor with no measurement makes a model ineligible; it is never guessed.
- Constraints are never silently relaxed. If no candidate is eligible, the decision has no chosen
  model and lists every rejection reason.
- Each decision stores `policy_version` and `evidence.candidates` with score, cost, latency,
  quality source, and rejection reasons.
- Hard-stop budgets are checked before selection. A breach makes every candidate ineligible and is
  recorded in `evidence.budget`; constraints are never relaxed to bypass it.
- Fallback chains are explicit ordered policies, not an afterthought (pending).

### Experiments

- Every experiment has an immutable manifest: hypothesis, baseline, candidate, dataset version,
  metrics, guardrails, sample size, and approval.
- Modes: baseline comparison, canary (traffic split), shadow (mirrored traffic, no user impact).
- Guardrails are evaluated on a schedule; a breach triggers rollback.
- Rollback and promotion are audited actions requiring an approver.
- No experiment may mutate production routing without an approval record.

## Consequences

- Routing quality is only as good as the benchmark coverage; missing coverage is visible.
- Experiments need assignment logs and a controller/worker, not just database rows.
- The audit log becomes a product surface, not an internal log file.
