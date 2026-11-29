import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import jwt
import psycopg
import pytest
from conftest import approve, investigate
from psycopg.types.json import Jsonb

from app.db import Database
from app.maintenance import expire_workspaces
from app.services import LabClient


def test_completed_answer_resolves_ticket(client):
    ticket, run = investigate(client, "configuration")
    assert run["status"] == "completed"
    assert client.get("/api/tickets/" + ticket["id"]).json()["ticket"]["status"] == "resolved"


def test_decline_rewrites_pending_conclusion(client):
    ticket, run = investigate(client, "billing_recoverable")
    a = run["actions"][0]
    client.post(
        "/api/actions/" + a["id"] + "/decision", json={"decision": "reject", "digest": a["digest"]}
    ).raise_for_status()
    declined = client.get("/api/runs/" + run["id"]).json()
    assert declined["status"] == "needs_human"
    assert declined["finished_at"]
    assert declined["result"]["disposition"] == "needs_human"
    assert "declined" in declined["result"]["summary"]
    assert "awaiting" not in declined["result"]["reply"]
    detail = client.get("/api/tickets/" + ticket["id"]).json()
    assert detail["ticket"]["status"] == "needs_human"
    assert detail["account"]["plan"] == "Free"


def test_finished_cancel_is_noop(client):
    _, run = investigate(client, "billing_recoverable")
    run = approve(client, run)
    response = client.post("/api/runs/" + run["id"] + "/cancel")
    assert response.json()["status"] == "completed"
    current = client.get("/api/runs/" + run["id"]).json()
    assert current["events"] == run["events"]
    assert current["actions"][0]["status"] == "succeeded"


def test_draft_rejected_before_conclusion(client, stack):
    stack.stop_worker()
    try:
        ticket = client.get("/api/tickets").json()[0]
        rid = client.post("/api/tickets/" + ticket["id"] + "/runs", json={}).json()["id"]
        assert client.patch("/api/runs/" + rid + "/draft", json={"reply": "premature"}).status_code == 409
        client.post("/api/runs/" + rid + "/cancel").raise_for_status()
    finally:
        stack.start_worker()


def test_stale_or_malformed_delegation_is_rejected(client, stack):
    stack.stop_worker()
    try:
        ticket = client.get("/api/tickets").json()[0]
        rid = client.post("/api/tickets/" + ticket["id"] + "/runs", json={}).json()["id"]
        actor = client.get("/api/session").json()
        with psycopg.connect(stack.env["DATABASE_URL"], autocommit=True) as c:
            c.execute(
                "UPDATE runs SET status='running',lease_owner=%s,lease_until=now()+interval '30 seconds' WHERE id=%s",
                (uuid4(), rid),
            )
        claims = {
            "scope": "tools",
            "run": rid,
            "tenant": actor["tenant_id"],
            "actor": actor["id"],
            "lease": str(uuid4()),
            "exp": 4102444800,
        }
        for lease in (str(uuid4()), "malformed"):
            token = jwt.encode({**claims, "lease": lease}, stack.env["APP_SECRET"], algorithm="HS256")
            response = client.post(
                "/api/internal/tools",
                headers={"Authorization": "Bearer " + token},
                json={"name": "get_account_context", "arguments": {}},
            )
            assert response.status_code in (401, 404)
        client.post("/api/runs/" + rid + "/cancel").raise_for_status()
    finally:
        stack.start_worker()


def test_expired_synthetic_workspace_retention(client, stack):
    actor = client.get("/api/session").json()
    tenant = actor["tenant_id"]
    with psycopg.connect(stack.env["DATABASE_URL"], autocommit=True) as c:
        c.execute("UPDATE sessions SET expires_at=now()-interval '1 second' WHERE tenant_id=%s", (tenant,))
        # Put the test workspace first even when a reused test DB contains an expired backlog.
        c.execute(
            "UPDATE tenants SET created_at=(SELECT min(created_at) FROM tenants)-interval '1 day' WHERE id=%s",
            (tenant,),
        )

    async def clean_expired():
        # Maintenance uses the test services, never the local development tenant.
        db = Database(stack.env["DATABASE_URL"])
        lab = LabClient()
        await lab.close()
        import httpx

        lab.client = httpx.AsyncClient(
            base_url=stack.env["SANDBOX_URL"],
            headers={"Authorization": "Bearer " + stack.env["SANDBOX_TOKEN"]},
        )
        await db.open()
        try:
            await expire_workspaces(db, lab)
        finally:
            await db.close()
            await lab.close()

    asyncio.run(clean_expired())
    assert client.get("/api/session").status_code == 401
    with psycopg.connect(stack.env["DATABASE_URL"]) as c:
        assert not c.execute("SELECT id FROM tenants WHERE id=%s", (tenant,)).fetchone()
    with psycopg.connect(stack.env["SANDBOX_DATABASE_URL"]) as c:
        assert not c.execute("SELECT id FROM accounts WHERE tenant_id=%s", (tenant,)).fetchone()


def test_mcp_wrapped_provider_errors_preserve_actionable_outcome():
    import httpx

    from app.policy import PolicyError
    from app.worker import run_failure

    for code in (401, 403, 429):
        request = httpx.Request("GET", "https://openrouter.ai/api/v1/models")
        cause = httpx.HTTPStatusError(
            "untrusted upstream body", request=request, response=httpx.Response(code, request=request)
        )
        wrapped = ExceptionGroup("MCP transport", [ExceptionGroup("Task group", [cause])])
        status, message = run_failure(wrapped)
        assert status == "needs_human"
        assert str(code) in message
        assert "Offline" in message
        assert "untrusted upstream body" not in message
    assert run_failure(ExceptionGroup("MCP", [PolicyError("Model call budget exhausted")])) == (
        "needs_human",
        "Model call budget exhausted",
    )



def test_concurrent_starts_share_one_run(client, stack):
    ticket = client.get("/api/tickets").raise_for_status().json()[0]
    path = "/api/tickets/" + ticket["id"] + "/runs"
    start = Barrier(4)
    stack.stop_worker()
    try:
        def request():
            start.wait(timeout=5)
            return client.post(path, json={}).raise_for_status().json()["id"]

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(request) for _ in range(4)]
            ids = {f.result(timeout=10) for f in futures}
        assert len(ids) == 1
        client.post("/api/runs/" + ids.pop() + "/cancel").raise_for_status()
    finally:
        stack.start_worker()


def test_approval_respects_workspace_capacity_and_can_be_retried(client, stack):
    _, pending = investigate(client, "billing_recoverable")
    action = pending["actions"][0]
    decision = "/api/actions/" + action["id"] + "/decision"
    body = {"decision": "approve", "digest": action["digest"]}
    queued = []
    stack.stop_worker()
    try:
        tickets = client.get("/api/tickets").raise_for_status().json()
        for ticket in tickets[1:4]:
            queued.append(client.post("/api/tickets/" + ticket["id"] + "/runs", json={}).raise_for_status().json()["id"])
        assert client.post(decision, json=body).status_code == 429
        run = client.get("/api/runs/" + pending["id"]).raise_for_status().json()
        assert run["status"] == "waiting_for_approval"
        assert run["actions"][0]["status"] == "pending"
        assert not any(e["kind"] == "approval" for e in run["events"])
    finally:
        for run_id in queued:
            client.post("/api/runs/" + run_id + "/cancel").raise_for_status()
        stack.start_worker()
    run = approve(client, pending)
    assert run["result"]["verification"]["verified"]
    assert sum(e["kind"] == "approval" for e in run["events"]) == 1


def test_investigating_a_repaired_delivery_does_not_reopen_it(client):
    ticket, first = investigate(client, "delivery_transient")
    verified = approve(client, first)
    assert verified["result"]["verification"]["verified"] is True
    _, second = investigate(client, "delivery_transient")
    assert second["id"] != first["id"]
    assert second["status"] == "completed"
    assert second["actions"] == []
    assert "already acknowledged" in second["result"]["summary"]
    detail = client.get("/api/tickets/" + ticket["id"]).raise_for_status().json()
    assert detail["ticket"]["status"] == "resolved"
    assert detail["account"]["version"] == 2


@pytest.mark.parametrize("retry_after", [None, "not-a-date", "2026-01-01T00:00:00"])
def test_invalid_retry_time_requires_review_instead_of_failing(client, stack, retry_after):
    ticket = next(t for t in client.get("/api/tickets").json() if t["scenario"] == "delivery_transient")
    with psycopg.connect(stack.env["SANDBOX_DATABASE_URL"], autocommit=True) as connection:
        connection.execute(
            "UPDATE accounts SET state=jsonb_set(state,'{delivery,event,retry_after}',%s) WHERE id=%s",
            (Jsonb(retry_after), ticket["account_id"]),
        )
    _, run = investigate(client, "delivery_transient")
    assert run["status"] == "needs_human"
    assert run["error"] is None
    assert run["actions"] == []
    assert any("cooldown is unknown" in item for item in run["result"]["missing_information"])
    account = client.get("/api/tickets/" + ticket["id"]).raise_for_status().json()["account"]
    assert account["version"] == 1
    assert len(account["delivery"]["event"]["attempts"]) == 1
