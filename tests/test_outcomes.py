"""Tests for client.outcomes (mocked HTTP)."""

import re
from unittest.mock import AsyncMock, MagicMock

import pytest

import whizurai
from whizurai import APIError, ClientConfig, OutcomeRun, OutcomeRunEvent, WhizuraiClient
from whizurai.client import SDK_VERSION


@pytest.fixture
def client():
    return WhizuraiClient(
        ClientConfig(api_key="k", base_url="http://localhost:3000", max_retries=0, retry_delay=0.0)
    )


def test_version_in_lockstep():
    assert SDK_VERSION == whizurai.__version__


async def test_run_sends_execution_policy(client):
    client._make_request = AsyncMock(
        return_value={"outcomeRun": {"id": "or_1", "status": "PENDING", "statusUrl": "/v1/outcomes/runs/or_1"}}
    )
    handle = await client.outcomes.run("five shot", {"idea": "a fox"}, execution_policy="review")
    method, path = client._make_request.call_args[0]
    assert (method, path) == ("POST", "/v1/outcomes/five%20shot/runs")
    assert client._make_request.call_args.kwargs["data"] == {
        "inputs": {"idea": "a fox"},
        "executionPolicy": "review",
    }
    assert handle.id == "or_1" and handle.status_url == "/v1/outcomes/runs/or_1"


async def test_quote_sends_body_and_parses_quote(client):
    client._make_request = AsyncMock(
        return_value={
            "quote": {
                "estimatedACU": 12,
                "source": "quoted",
                "unlimited": False,
                "availableACU": 40.5,
                "canStart": True,
                "refusal": None,
            }
        }
    )
    q = await client.outcomes.quote("product shot", {"prompt": "a bike"}, variant="square", app_id="app_1")
    method, path = client._make_request.call_args[0]
    assert (method, path) == ("POST", "/v1/outcomes/product%20shot/quote")
    assert client._make_request.call_args.kwargs["data"] == {
        "inputs": {"prompt": "a bike"},
        "variant": "square",
        "appId": "app_1",
    }
    assert q.estimated_acu == 12 and q.source == "quoted" and q.available_acu == 40.5
    assert q.can_start is True and q.refusal is None


async def test_list_get_and_versions_read_the_catalog(client):
    summary = {
        "slug": "poster",
        "name": "Poster",
        "tagline": None,
        "description": None,
        "category": None,
        "tags": [],
        "visibility": "private",
        "owned": True,
        "latestVersion": "v2",
        "publishedAt": "2026-12-01T00:00:00.000Z",
        "estimatedACU": 3,
    }
    client._make_request = AsyncMock(return_value={"outcomes": [summary], "nextCursor": "c1"})
    page = await client.outcomes.list(scope="marketplace", search="post", limit=5)
    assert client._make_request.call_args.args == ("GET", "/v1/outcomes")
    assert client._make_request.call_args.kwargs["params"] == {"scope": "marketplace", "search": "post", "limit": 5}
    assert page.next_cursor == "c1" and page.outcomes[0].latest_version == "v2"

    detail = {
        **summary,
        "version": "v2",
        "longDescription": None,
        "estimatedDuration": None,
        "inputs": {"fields": [{"fieldKey": "title", "type": "text", "required": True}], "satisfied": [], "executionValues": {}},
        "results": [{"key": "image", "label": "Image"}],
        "variants": [],
    }
    client._make_request = AsyncMock(return_value={"outcome": detail})
    got = await client.outcomes.get("poster")
    assert client._make_request.call_args.args == ("GET", "/v1/outcomes/poster")
    assert got.inputs.fields[0]["fieldKey"] == "title" and got.results[0]["key"] == "image"

    await client.outcomes.get("poster", "v1")
    assert client._make_request.call_args.args == ("GET", "/v1/outcomes/poster/versions/v1")

    client._make_request = AsyncMock(return_value={"versions": [{"version": "v2", "publishedAt": "2026-12-01T00:00:00.000Z"}]})
    versions = await client.outcomes.versions("poster")
    assert client._make_request.call_args.args == ("GET", "/v1/outcomes/poster/versions")
    assert versions[0].version == "v2" and versions[0].published_by_id is None



async def test_drafts_create_change_validate_publish(client):
    composition = {
        "steps": [{"id": "render", "capabilityId": "image:generate", "bindings": {"prompt": {"kind": "creator", "fieldKey": "title"}}}],
        "fields": [{"fieldKey": "title", "label": "Title", "uiControl": "text", "required": True}],
        "results": [{"key": "poster", "label": "Poster", "stepId": "render", "outputKey": "image"}],
    }
    draft = {"id": "d1", "slug": "poster", "name": "Poster", "version": "v1", "status": "draft", "revision": 1, "composition": composition}

    client._make_request = AsyncMock(return_value={"draft": draft})
    created = await client.outcomes.create_draft("Poster", composition, metadata={"tagline": "A poster"})
    assert client._make_request.call_args.args == ("POST", "/v1/outcome-drafts")
    assert client._make_request.call_args.kwargs["data"] == {"name": "Poster", "composition": composition, "metadata": {"tagline": "A poster"}}
    assert created.revision == 1 and created.composition == composition

    client._make_request = AsyncMock(return_value={"draft": {**draft, "revision": 2}})
    changed = await client.outcomes.update_draft("d1", 1, name="Poster 2")
    assert client._make_request.call_args.args == ("PATCH", "/v1/outcome-drafts/d1")
    assert client._make_request.call_args.kwargs["data"] == {"expectedRevision": 1, "name": "Poster 2"}
    assert changed.revision == 2

    client._make_request = AsyncMock(return_value={"revision": 2, "publishable": False, "issues": [{"code": "missing_source", "message": "Prompt has no source", "stepId": "render"}]})
    checked = await client.outcomes.validate_draft("d1")
    assert client._make_request.call_args.args == ("POST", "/v1/outcome-drafts/d1/validate")
    assert not checked.publishable and checked.issues[0].step_id == "render"

    client._make_request = AsyncMock(return_value={"published": {"slug": "poster", "version": "v1", "publishedAt": "2026-12-16T00:00:00.000Z", "outcomeId": "d1", "revision": 2}})
    published = await client.outcomes.publish_draft("d1", 2)
    assert client._make_request.call_args.args == ("POST", "/v1/outcome-drafts/d1/publish")
    assert client._make_request.call_args.kwargs["data"] == {"expectedRevision": 2}
    assert published.version == "v1" and published.outcome_id == "d1"

    client._make_request = AsyncMock(return_value={"draft": {**draft, "id": "d2", "version": "v2"}})
    assert (await client.outcomes.draft_next_version("poster")).version == "v2"
    assert client._make_request.call_args.args == ("POST", "/v1/outcomes/poster/drafts")

    client._make_request = AsyncMock(return_value={"drafts": [draft], "nextCursor": None})
    page = await client.outcomes.list_drafts(limit=5)
    assert client._make_request.call_args.kwargs["params"] == {"limit": 5}
    assert page.drafts[0].id == "d1" and page.next_cursor is None

    client._make_request = AsyncMock(return_value={})
    await client.outcomes.delete_draft("d2")
    assert client._make_request.call_args.args == ("DELETE", "/v1/outcome-drafts/d2")


async def test_run_and_quote_pin_an_outcome_version(client):
    client._make_request = AsyncMock(
        return_value={"outcomeRun": {"id": "or_9", "status": "PENDING", "outcomeVersion": "v2", "statusUrl": "/v1/outcomes/runs/or_9"}}
    )
    await client.outcomes.run("poster", {"title": "x"}, outcome_version="v2")
    assert client._make_request.call_args.kwargs["data"] == {"inputs": {"title": "x"}, "outcomeVersion": "v2"}

    client._make_request = AsyncMock(
        return_value={
            "quote": {
                "outcomeVersion": "v2",
                "estimatedACU": 3,
                "source": "quoted",
                "unlimited": False,
                "availableACU": 10,
                "canStart": True,
                "refusal": None,
            }
        }
    )
    q = await client.outcomes.quote("poster", outcome_version="v2")
    assert client._make_request.call_args.kwargs["data"] == {"outcomeVersion": "v2"}
    assert q.outcome_version == "v2"


async def test_quote_empty_body_and_refusal(client):
    client._make_request = AsyncMock(
        return_value={
            "quote": {
                "estimatedACU": 12,
                "source": "declared",
                "unlimited": False,
                "availableACU": None,
                "canStart": False,
                "refusal": {"code": "BILLING_NOT_PROVISIONED", "message": "No billing."},
            }
        }
    )
    q = await client.outcomes.quote("product-shot")
    assert client._make_request.call_args.kwargs["data"] == {}
    assert q.can_start is False and q.available_acu is None
    assert q.refusal is not None and q.refusal.code == "BILLING_NOT_PROVISIONED"


async def test_get_run_reads_interactive(client):
    client._make_request = AsyncMock(
        return_value={"outcomeRun": {"id": "or_1", "status": "RUNNING", "interactive": True, "acuConsumed": None}}
    )
    run = await client.outcomes.get_run("or_1")
    assert run.interactive is True
    assert client._make_request.call_args[0] == ("GET", "/v1/outcomes/runs/or_1")


async def test_workspace(client):
    client._make_request = AsyncMock(return_value={"runId": "or_1", "controlRevision": 3})
    ws = await client.outcomes.workspace("or/1")
    assert ws["controlRevision"] == 3
    assert client._make_request.call_args[0] == ("GET", "/v1/outcomes/runs/or%2F1/workspace")


async def test_command_with_client_action_id(client):
    client._make_request = AsyncMock(return_value={"result": {"dispatch": True}, "workspace": {}})
    command = {"action": "generate", "operation": "image", "targets": [{"itemId": "it_1"}]}
    out = await client.outcomes.command("or_1", command, client_action_id="action-0001")
    assert out["result"]["dispatch"] is True
    assert client._make_request.call_args[0] == ("POST", "/v1/outcomes/runs/or_1/commands")
    assert client._make_request.call_args.kwargs["data"] == {
        "command": command,
        "clientActionId": "action-0001",
    }


async def test_command_generates_uuid(client):
    client._make_request = AsyncMock(return_value={"result": {}, "workspace": {}})
    await client.outcomes.command("or_1", {"action": "pause", "expectedControlRevision": 3})
    sent = client._make_request.call_args.kwargs["data"]["clientActionId"]
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", sent)


async def test_preview_sends_no_client_action_id(client):
    client._make_request = AsyncMock(return_value={"result": {"preview": {}}, "workspace": {}})
    command = {"action": "finish_remaining", "expectedControlRevision": 3, "preview": True}
    await client.outcomes.command("or_1", command)
    assert client._make_request.call_args.kwargs["data"] == {"command": command}


async def test_create_revision_posts_without_body(client):
    body = {
        "outcomeRun": {
            "id": "or_2",
            "status": "RUNNING",
            "outcomeSlug": "five-shot",
            "outcomeVersion": "3",
            "interactive": True,
            "revisionOfRunId": "or/1",
            "startedAt": "2026-12-15T00:00:00Z",
        },
        "statusUrl": "/v1/outcomes/runs/or_2",
        "workspace": {"runId": "or_2", "revisionOfRunId": "or/1", "plan": None, "assembly": None},
    }
    client._make_request = AsyncMock(return_value=body)
    out = await client.outcomes.create_revision("or/1")
    assert out == body
    assert client._make_request.call_args[0] == ("POST", "/v1/outcomes/runs/or%2F1/revisions")
    assert client._make_request.call_args.kwargs == {}


REVISE = {
    "action": "revise",
    "edits": [
        {"itemId": "it_1", "slot": "description", "expectedRevisionId": "rev_1", "fields": {"description": "dusk"}}
    ],
    "expectedControlRevision": 7,
}


async def test_revise_preview_sends_no_client_action_id(client):
    plan = {"affected": [], "retained": [], "work": [], "generate": {}, "blocked": [], "estimateAcu": 4}
    client._make_request = AsyncMock(return_value={"result": {"preview": plan}, "workspace": {}})
    command = {**REVISE, "preview": True}
    out = await client.outcomes.command("or_2", command)
    assert out["result"]["preview"]["estimateAcu"] == 4
    assert client._make_request.call_args[0] == ("POST", "/v1/outcomes/runs/or_2/commands")
    assert client._make_request.call_args.kwargs["data"] == {"command": command}


async def test_revise_sends_client_action_id(client):
    client._make_request = AsyncMock(return_value={"result": {"preview": {}}, "workspace": {}})
    command = {**REVISE, "budgetAcu": 4}
    await client.outcomes.command("or_2", command)
    sent = client._make_request.call_args.kwargs["data"]
    assert sent["command"] == command
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", sent["clientActionId"])
    await client.outcomes.command("or_2", command, client_action_id="action-0002")
    assert client._make_request.call_args.kwargs["data"] == {"command": command, "clientActionId": "action-0002"}


async def test_get_run_reads_revision_fields(client):
    client._make_request = AsyncMock(
        return_value={
            "outcomeRun": {
                "id": "or_1",
                "status": "SUCCEEDED",
                "interactive": True,
                "revisionOfRunId": None,
                "revisions": [{"runId": "or_2", "status": "RUNNING", "createdAt": "2026-12-15T00:00:00Z"}],
                "revisable": True,
            }
        }
    )
    run = await client.outcomes.get_run("or_1")
    assert run.revision_of_run_id is None and run.revisable is True
    assert [(r.run_id, r.status, r.created_at) for r in run.revisions] == [
        ("or_2", "RUNNING", "2026-12-15T00:00:00Z")
    ]

    revision = OutcomeRun.model_validate({"id": "or_2", "status": "RUNNING", "revisionOfRunId": "or_1"})
    assert revision.revision_of_run_id == "or_1"


def test_outcome_run_without_revision_fields():
    run = OutcomeRun.model_validate({"id": "or_1", "status": "RUNNING"})
    assert run.revision_of_run_id is None
    assert run.revisions == []
    assert run.revisable is False


async def test_state_changed_carries_workspace(client):
    resp = MagicMock()
    resp.status_code = 409
    resp.content = b"{}"
    resp.headers = {}
    resp.reason_phrase = "Conflict"
    resp.json.return_value = {
        "error": "STATE_CHANGED",
        "message": "Refresh.",
        "workspace": {"controlRevision": 4},
    }
    client.client.request = AsyncMock(return_value=resp)
    with pytest.raises(APIError) as info:
        await client.outcomes.command("or_1", {"action": "retry", "invocationId": "inv_1"})
    assert info.value.status_code == 409
    assert info.value.response["workspace"]["controlRevision"] == 4


async def test_invocation(client):
    client._make_request = AsyncMock(return_value={"acceptance": "submitted"})
    detail = await client.outcomes.invocation("or_1", "inv_1")
    assert detail["acceptance"] == "submitted"
    assert client._make_request.call_args[0] == ("GET", "/v1/outcomes/runs/or_1/invocations/inv_1")


async def test_events(client):
    client._make_request = AsyncMock(
        return_value={
            "events": [
                {
                    "id": "ev_1",
                    "outcomeRunId": "or_1",
                    "type": "edit_applied",
                    "actorType": "api_key",
                    "actorId": "k1",
                    "itemId": None,
                    "data": None,
                    "createdAt": "2026-11-11T00:00:00.000Z",
                }
            ]
        }
    )
    events = await client.outcomes.events("or_1")
    assert isinstance(events[0], OutcomeRunEvent)
    assert events[0].actor_type == "api_key"
    client._make_request = AsyncMock(return_value={})
    assert await client.outcomes.events("or_1") == []


async def test_poll_until_done_returns_failed_run(client):
    client._make_request = AsyncMock(
        side_effect=[
            {"outcomeRun": {"id": "or_1", "status": "RUNNING"}},
            {"outcomeRun": {"id": "or_1", "status": "FAILED", "errorMessage": "boom"}},
        ]
    )
    run = await client.outcomes.poll_until_done("or_1", interval=0)
    assert run.status == "FAILED" and run.error_message == "boom"
    assert client._make_request.call_count == 2
    assert client._make_request.call_args[0] == ("GET", "/v1/outcomes/runs/or_1")


async def test_poll_until_done_stops_on_succeeded(client):
    client._make_request = AsyncMock(return_value={"outcomeRun": {"id": "or_1", "status": "SUCCEEDED"}})
    run = await client.outcomes.poll_until_done("or_1", interval=0)
    assert run.status == "SUCCEEDED" and client._make_request.call_count == 1


async def test_poll_until_done_times_out(client):
    client._make_request = AsyncMock(return_value={"outcomeRun": {"id": "or_1", "status": "RUNNING"}})
    with pytest.raises(whizurai.TimeoutError):
        await client.outcomes.poll_until_done("or_1", interval=0, timeout=0)


@pytest.mark.asyncio
async def test_generate_draft_is_an_operation_that_is_waited_for(client):
    pending = {"id": "op1", "kind": "outcome_draft_generation", "status": "pending", "createdAt": "2026-12-16T00:00:00.000Z"}
    client._make_request = AsyncMock(
        return_value={"operationId": "op1", "statusUrl": "/v1/operations/op1", "operation": pending}
    )
    started = await client.outcomes.generate_draft("A poster from a product photo", idempotency_key="k-12345678")
    assert client._make_request.call_args.args == ("POST", "/v1/outcome-drafts/generate")
    assert client._make_request.call_args.kwargs["data"] == {
        "description": "A poster from a product photo",
        "idempotencyKey": "k-12345678",
    }
    assert started.id == "op1" and started.status == "pending" and started.result is None

    done = {
        **pending,
        "status": "succeeded",
        "completedAt": "2026-12-16T00:01:00.000Z",
        "result": {
            "draft": {"id": "d1", "slug": "poster", "revision": 1, "publishable": False},
            "problems": ["The result is not connected."],
            "missing": "",
        },
    }
    client._make_request = AsyncMock(
        side_effect=[{"operation": {**pending, "status": "running"}}, {"operation": done}]
    )
    operation = await client.outcomes.wait_for_operation("op1", interval=0)
    assert client._make_request.call_args.args == ("GET", "/v1/operations/op1")
    assert operation.status == "succeeded"
    assert operation.result.draft.id == "d1" and operation.result.draft.publishable is False
    assert operation.result.problems == ["The result is not connected."]


@pytest.mark.asyncio
async def test_a_failed_operation_is_returned_and_a_slow_one_times_out(client):
    failed = {"id": "op2", "kind": "outcome_draft_generation", "status": "failed", "createdAt": "x", "error": {"code": "PLANNING_FAILED", "message": "No plan."}}
    client._make_request = AsyncMock(return_value={"operation": failed})
    assert (await client.outcomes.wait_for_operation("op2", interval=0)).error.code == "PLANNING_FAILED"

    client._make_request = AsyncMock(return_value={"operation": {**failed, "status": "running", "error": None}})
    with pytest.raises(whizurai.TimeoutError):
        await client.outcomes.wait_for_operation("op2", interval=0, timeout=0)


def test_a_run_carries_its_output_contract():
    run = OutcomeRun.model_validate(
        {
            "id": "r1",
            "status": "SUCCEEDED",
            "result": {"summary": "s", "document": None},
            "outputContract": {"status": "partial", "declared": ["summary", "document"], "produced": ["summary"], "missing": ["document"]},
        }
    )
    assert run.output_contract.status == "partial" and run.output_contract.missing == ["document"]
    assert OutcomeRun.model_validate({"id": "r2", "status": "RUNNING"}).output_contract is None
