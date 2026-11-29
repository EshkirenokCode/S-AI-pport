# sAIpport

A support desk for SaaS tickets. It reads account data and product documentation, proposes a repair, and checks the result after an operator approves it.

[![checks](https://github.com/EshkirenokCode/S-AI-pport/actions/workflows/ci.yml/badge.svg)](https://github.com/EshkirenokCode/S-AI-pport/actions/workflows/ci.yml)

[Open the demo](https://saipport.gulevskii.dev) · [Watch the walkthrough](docs/media/walkthrough.webm) · [Architecture](docs/architecture.md) · [Evaluation results](docs/evaluations.md)

![The support workspace: inbox, incident, investigation, and account context](docs/media/workspace.png)

## What it does

The investigator reads the account, event history, and documentation for the customer's product version. If it finds a repair, the operator reviews the event and expected change before approving it. The worker then runs that operation and reads the account again to check the result.

| Workflow | Investigation | Possible outcome |
| --- | --- | --- |
| Paid subscription, missing access | Payment, entitlement, failed event, recovery procedure | Approve reprocessing; verify Pro access |
| Integration stopped delivering | Configuration, attempts, cooldown, destination response | Approve one eligible retry; verify acknowledgement |
| Product setup question | Account version and applicable documentation | Documented instructions, a question, or manual review |

Permanent credential errors, conflicting payment records, stale state, missing evidence, and a repair without the expected effect require human review. Customer replies remain editable drafts; the application does not send them.

The demo connects to a sample SaaS service with its own HTTP API and database. Repairs change those sample records, and the worker checks them through the API. There are no real customers or payments.

## Try the demo

Open [saipport.gulevskii.dev](https://saipport.gulevskii.dev). Each visitor receives an isolated workspace with 14 sample tickets. No registration is required.

1. Select **Paid for Pro, still on Free** and choose **Start investigation**.
2. Review the findings and open **Recover a paid subscription v2.1**.
3. Check the proposed event and effect, then choose **Approve & execute**.
4. Confirm **Outcome verified** and the account's **Pro** plan. Edit and save the reply.
5. Try an integration incident or setup question. In **Settings**, create an analyst workspace to test approval restrictions.

The hosted demo runs in **Offline** mode: OpenRouter rejects requests from the demonstration server network with HTTP 403, so Live is disabled there. A locally configured installation can use Live.

Offline follows a fixed investigation script. Live uses a free OpenRouter model to choose tools and write the findings. Both use the same MCP tools, approval checks, worker, and verification. Live requires a configured key and an available free route. Provider errors appear in the run, and the app does not switch to a paid model.

[Approval screen](docs/media/approval.png) · [Verified repair](docs/media/repair-verified.png) · [Mobile workspace](docs/media/mobile.png)

## Run locally

With Docker and Docker Compose:

```sh
python3 scripts/configure.py
docker compose up --build --wait
```

Open [localhost:8000](http://127.0.0.1:8000). Configuration generates random private secrets in an ignored `.env`. PostgreSQL and the laboratory have no published ports.

Native development requires Python 3.12+, Node 24+, and PostgreSQL 17:

```sh
make setup
make dev
```

Open [localhost:5173](http://127.0.0.1:5173). The development script uses its own PostgreSQL cluster on port 55432. See [operations](docs/operations.md) for configuration and recovery.

To enable live investigation, set `OPENROUTER_API_KEY` in `.env` and restart API/worker. `OPENROUTER_MODEL` defaults to `openrouter/free`; a pinned `:free` model can also be configured. Each call checks the current zero-price catalog and requires a zero-price provider route. The run records returned model IDs, token usage, reported cost, tool evidence, and outcome. Free-router selection can change between calls.

## Implementation

**Python 3.12 · FastAPI · PostgreSQL 17 · React · TypeScript · Vite · MCP · Docker Compose**

The API stores jobs in PostgreSQL. A worker claims each job with a renewable lease and records its progress so interrupted execution can resume. Cancellation stops further work; if an operation already returned a receipt, recovery checks that receipt before attempting anything again.

Seven typed tools run through a stdio MCP adapter. Each delegated token identifies the tenant, actor, run, and current worker lease. Documentation search uses PostgreSQL full-text search and filters by ticket family and product version.

The backend creates repair proposals with a fixed payload, checksum, and expected account version. Only an operator can approve one. The worker rechecks the account, uses an idempotency key for the operation, and verifies its effect with another API read.

The workspace receives progress over SSE with a polling fallback. Draft edits survive ticket switches and reloads. The public demo limits requests and runs per workspace and expires unused sample workspaces.

The model cannot approve its own action, execute arbitrary code, choose another tenant, issue refunds, or change credentials. Search is lexical; semantic embeddings are a documented future option, not an implemented feature.

## Verification

```sh
make check
make test
cd frontend && npx playwright install chromium && npm run test:e2e
```

Integration/browser tests use separate PostgreSQL databases and do not call a live model. CI runs the application suite and an independent container workflow.

```sh
make eval  # keep the local API, lab, and worker running
PYTHONPATH=backend .venv/bin/python scripts/evaluate_retrieval.py
PYTHONPATH=backend .venv/bin/python scripts/compare_retrieval.py
make live  # explicit calls to the configured free model
```

Observed development results:

| Check | Result | Scope |
| --- | --- | --- |
| Backend | 48 passing tests | Real PostgreSQL, HTTP laboratory, MCP, permissions, cancellation, recovery, and retention |
| Browser | 18 passing scenarios | Workflows, delayed saves and status updates, ticket switches, roles, recovery, keyboard dialogs, responsive layouts, automated WCAG A/AA checks |
| Workflow evaluation | 36/36 expected outcomes; zero duplicate effects | Deterministic driver; 24 development and 12 holdout cases |
| Retrieval | 20/24 baseline → 21/24; long queries 0/6 → 6/6 | Four applicable synthetic documents; lexical retrieval |
| Live development checks | Three canonical families completed; billing also checked on a pinned free model | Stored model/tool traces; provider-reported cost $0 |

These are small synthetic checks, not general LLM accuracy, a complete accessibility audit, or measured production impact. Historical live failures are retained alongside successful runs. See [methodology and raw reports](docs/evaluations.md), the [release audit](docs/release-audit.md), [15 November follow-up](docs/audit-2026-11-15.md), and [29 November review](docs/audit-2026-11-29.md).

## Deployment and boundaries

[Public demo deployment](deploy/README.md) describes the separate Compose stack, reverse proxy, HTTPS, quotas, backup, and rollback. Runtime secrets remain outside Git. The demo is separate from the author's portfolio and other server applications.

This release is a runnable portfolio demonstration. Production adoption requires real business connectors, production identity and access management, organization-specific policies, and validation against real support cases. The laboratory's destination acknowledgement is simulated state, not a request to an external receiver. See [limitations](docs/limitations.md).

## Project notes

[Product plan](docs/plan.md) · [API/tool contracts](docs/contracts.md) · [Security model](docs/security.md) · [Test strategy](docs/testing.md) · [Execution ADR](docs/adr/001-execution.md) · [Retrieval ADR](docs/adr/002-retrieval.md) · [Engineering decisions](docs/engineering.md)

Ilia Gulevskii · [gulevskii.dev](https://gulevskii.dev/)
