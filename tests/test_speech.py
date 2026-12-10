"""Tests for client.speech (mocked transport)."""

import httpx
import pytest

from whizurai import APIError, ClientConfig, SpeechReference, WhizuraiClient

REFERENCE = {
    "artifactId": "art_1",
    "sha256": "a" * 64,
    "durationMs": 4000,
    "sampleRate": 24000,
    "sizeBytes": 5,
    "created": True,
}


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
        if b"not a wav" in request.content:
            return httpx.Response(400, json={"error": {"code": "REFERENCE_NOT_WAV", "message": "reference is not a PCM s16le mono WAV"}})
        return httpx.Response(201, json={"reference": REFERENCE})

    c.client = httpx.AsyncClient(
        base_url="http://localhost:3000",
        headers={"X-API-Key": "k", "Content-Type": "application/json"},
        transport=httpx.MockTransport(handler),
    )
    return c


async def test_register_reference_sends_one_wav_and_its_name(client, seen):
    reference = await client.speech.register_reference(b"RIFF1", "FeFe, kept audition")
    assert isinstance(reference, SpeechReference)
    assert (reference.artifact_id, reference.duration_ms, reference.sample_rate, reference.created) == ("art_1", 4000, 24000, True)
    request = seen[0]
    assert (request.method, request.url.path) == ("POST", "/v1/speech/references")
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b'name="file"; filename="reference.wav"' in request.content and b"RIFF1" in request.content
    assert b'name="name"' in request.content and b"FeFe, kept audition" in request.content


async def test_a_refused_recording_raises_with_the_platform_message(client):
    with pytest.raises(APIError) as refused:
        await client.speech.register_reference(b"not a wav", "x")
    assert refused.value.status_code == 400
