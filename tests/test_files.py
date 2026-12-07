"""Tests for client.files (mocked transport)."""

import httpx
import pytest

from whizurai import ClientConfig, NotFoundError, WhizuraiClient


@pytest.fixture
def seen():
    return []


@pytest.fixture
def client(seen):
    c = WhizuraiClient(
        ClientConfig(api_key="k", base_url="http://localhost:3000", max_retries=0, retry_delay=0.0)
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/v1/files/privacy":
            return httpx.Response(200, json={"storage": {"access": "private-signed-v1", "ready": True, "grantSeconds": 604800}})
        if request.method == "POST":
            return httpx.Response(201, json={"file": {"id": "f1", "contentType": "image/svg+xml", "sizeBytes": 6}})
        if request.url.path.endswith("/download"):
            if "missing" in request.url.path:
                return httpx.Response(404, json={"error": {"code": "FILE_NOT_FOUND", "message": "File not found"}})
            return httpx.Response(200, content=b"<svg/>")
        return httpx.Response(200, json={"file": {"id": "f1", "filename": "poster.svg"}})

    c.client = httpx.AsyncClient(
        base_url="http://localhost:3000",
        headers={"X-API-Key": "k", "Content-Type": "application/json"},
        transport=httpx.MockTransport(handler),
    )
    return c


async def test_upload_sends_one_multipart_file(client, seen):
    stored = await client.files.upload(b"<svg/>", "poster.svg", "image/svg+xml")
    assert (stored.id, stored.content_type, stored.size_bytes) == ("f1", "image/svg+xml", 6)
    body = seen[0].content
    boundary = seen[0].headers["content-type"].split("boundary=")[1].encode()
    assert seen[0].headers["content-type"].startswith("multipart/form-data")
    assert body.startswith(b"--" + boundary)
    assert b'name="file"; filename="poster.svg"' in body and b"<svg/>" in body


async def test_get_and_download(client, seen):
    assert (await client.files.get("a/b")).filename == "poster.svg"
    assert seen[0].url.raw_path == b"/v1/files/a%2Fb"
    assert await client.files.download("f1") == b"<svg/>"
    with pytest.raises(NotFoundError):
        await client.files.download("missing")


async def test_private_readiness_and_upload(client, seen):
    assert (await client.files.privacy()).storage.ready is True
    assert seen[-1].url.path == "/v1/files/privacy"
    await client.files.upload(b"<svg/>", "pet.svg", "image/svg+xml", storage_access="private")
    assert b'name="storageAccess"' in seen[-1].content and b'private' in seen[-1].content
