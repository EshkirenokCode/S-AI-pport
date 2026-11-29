# Test strategy

Business policy is checked with deterministic assertions. Integration tests use real PostgreSQL and a real synthetic SaaS HTTP process. A deterministic model provider drives the same tool contracts and is labelled in the UI; it is not evidence of live-model quality.

Critical checks cover all three families, exact action targets, approval integrity, tenant isolation, role enforcement, receipts/idempotency, competing decisions, stale state, recovery, cancellation, provider errors, unknown tools, and verification failure. Browser tests cover the billing approval path plus integration, documentation, and analyst restrictions.

Evaluation cases are versioned and split into development and holdout sets. Reports separate correct disposition, correct action, final business effect, source grounding, forbidden effects, latency, calls, tokens, and cost. Live results identify the exact returned model and sample count. Offline results must never be presented as measured LLM accuracy.

CI runs backend checks with PostgreSQL, frontend type/build checks, integration tests, and browser end-to-end checks. Live evaluation is explicit and never part of ordinary PR CI.

## Release regressions

`backend/tests/test_release.py` covers terminal ticket synchronization, declined conclusions, terminal cancellation, early draft writes, stale/malformed delegation, expired-workspace cleanup, actionable provider errors wrapped by MCP task groups, and missing, malformed, or timezone-free retry timestamps. Invalid retry times must require review without creating an action or changing the account. `frontend/tests/release.spec.ts` covers unsaved draft recovery, decline, keyboard modal behavior, outage recovery, account context at 320–1024px, unavailable Live provider feedback, and axe WCAG A/AA checks. Delayed-response cases check that draft writes cannot overlap, newer edits stay unsaved, old ticket errors do not leak into the selected ticket, and an old poll cannot undo a completed operator decision. The checks cover their defined screens and do not establish complete accessibility conformance.
