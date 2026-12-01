"""Tests for client.automations (mocked HTTP)."""

from unittest.mock import AsyncMock

import pytest

from whizurai import ClientConfig, WhizuraiClient

ACTION = {"type": "run_outcome", "outcomeId": "dst", "version": "latest", "inputs": {}}


@pytest.fixture
def client():
    client = WhizuraiClient(ClientConfig(api_key="k", base_url="http://localhost:3000"))
    client._make_request = AsyncMock(
        return_value={
            "automation": {"id": "a"},
            "execution": {"id": "e"},
            "executions": [],
            "targets": [{"slug": "x"}],
            "budget": {"dailyLimitAcu": 5},
        }
    )
    return client


async def test_create_is_not_retried(client):
    source = {"kind": "outcome", "outcomeId": "src", "version": "v1", "output": "plan"}
    await client.automations.create("n", source, ACTION, app_id="app")
    call = client._make_request.call_args
    assert call[0] == ("POST", "/v1/automations")
    assert call.kwargs["retries"] == 0 and call.kwargs["params"] == {"appId": "app"}
    assert call.kwargs["data"]["source"] == source and call.kwargs["data"]["action"] == ACTION


async def test_one_shot_carries_one_request_id(client):
    await client.automations.one_shot("n", "use_results", "r", ACTION)
    data = client._make_request.call_args.kwargs["data"]
    assert data["clientRequestId"] and data["source"] == {"kind": "outcome_run", "runId": "r"}


async def test_paths(client):
    await client.automations.test("a/b", "r")
    assert client._make_request.call_args[0] == ("POST", "/v1/automations/a%2Fb/test")
    assert (await client.automations.retry("e"))["id"] == "e"
    assert await client.automations.executions(source_run_id="r") == []
    assert client._make_request.call_args.kwargs["params"] == {"sourceRunId": "r"}
    assert (await client.automations.set_budget(5))["dailyLimitAcu"] == 5
    await client.automations.delete("a")
    await client.automations.get("a")
    await client.automations.update("a", {"enabled": False})
    await client.automations.list()
    await client.automations.budget()


async def test_targets(client):
    assert (await client.automations.targets("workflow", target="x"))[0]["slug"] == "x"
    call = client._make_request.call_args
    assert call[0] == ("GET", "/v1/automations/targets")
    assert call.kwargs["params"] == {"kind": "workflow", "target": "x"}


async def test_create_event_follows_the_source(client):
    saved = {"kind": "saved_asset", "outcomeId": "o", "version": "any"}
    await client.automations.create("n", saved, ACTION)
    assert client._make_request.call_args.kwargs["data"]["event"] == "asset.saved"
    await client.automations.create("n", {"kind": "outcome", "outcomeId": "o", "version": "v1"}, ACTION)
    assert client._make_request.call_args.kwargs["data"]["event"] == "run.succeeded"
