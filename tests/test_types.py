"""Tests for the capability-first Pydantic types."""

import pytest
from pydantic import ValidationError as PydanticValidationError

from whizurai import (
    Artifact,
    Capability,
    CapabilityStatus,
    ClientConfig,
    DryRunResult,
    ExecuteCapabilityResponse,
    HealthResponse,
    ListArtifactsResponse,
    ListCapabilitiesResponse,
    ListRunsResponse,
    ListTriggersResponse,
    Run,
    RunStatus,
    StatusResponse,
    Trigger,
)


class TestClientConfig:
    def test_defaults(self):
        cfg = ClientConfig(api_key="sk_test")
        assert cfg.base_url == "https://api.whizur.ai"
        assert cfg.timeout == 30.0
        assert cfg.max_retries == 3

    def test_custom(self):
        cfg = ClientConfig(api_key="k", base_url="http://localhost:3000/", timeout=5.0)
        assert cfg.base_url.endswith("3000/")
        assert cfg.timeout == 5.0

    def test_invalid_timeout(self):
        with pytest.raises(PydanticValidationError):
            ClientConfig(api_key="k", timeout=0)

    def test_invalid_max_retries(self):
        with pytest.raises(PydanticValidationError):
            ClientConfig(api_key="k", max_retries=-1)


class TestCapability:
    def test_minimal(self):
        cap = Capability(id="c1", slug="image.generate", name="Generate")
        assert cap.status == CapabilityStatus.PUBLISHED
        assert cap.tags == []

    def test_alias_fields_and_extra(self):
        cap = Capability(
            id="c1",
            slug="s",
            name="n",
            status="published",
            inputSchema={"properties": {}},
            somethingNew="ok",
        )
        assert cap.input_schema == {"properties": {}}

    def test_list_envelope(self):
        resp = ListCapabilitiesResponse(
            capabilities=[{"id": "c1", "slug": "s", "name": "n"}],
            total=1,
            nextCursor="abc",
        )
        assert resp.total == 1
        assert resp.next_cursor == "abc"
        assert resp.capabilities[0].id == "c1"


class TestRun:
    def test_status_enum(self):
        run = Run(id="r1", status="succeeded")
        assert run.status == RunStatus.SUCCEEDED

    def test_execute_wrapper(self):
        wrapper = ExecuteCapabilityResponse(run={"id": "r1", "status": "pending"})
        assert wrapper.run.id == "r1"
        assert wrapper.run.status == RunStatus.PENDING

    def test_list_runs(self):
        resp = ListRunsResponse(runs=[{"id": "r1", "status": "running"}], total=1)
        assert resp.runs[0].status == RunStatus.RUNNING


class TestArtifact:
    def test_aliases(self):
        art = Artifact(id="a1", type="image", mimeType="image/png", runId="r1")
        assert art.mime_type == "image/png"
        assert art.run_id == "r1"

    def test_list(self):
        resp = ListArtifactsResponse(artifacts=[{"id": "a1"}], count=1, total=1)
        assert resp.total == 1


class TestTrigger:
    def test_aliases(self):
        t = Trigger(
            id="t1",
            name="T",
            eventType="artifact.created",
            actionType="execute_capability",
            actionConfig={"capabilityId": "c1"},
        )
        assert t.event_type == "artifact.created"
        assert t.action_config == {"capabilityId": "c1"}

    def test_list(self):
        resp = ListTriggersResponse(triggers=[], count=0)
        assert resp.count == 0


class TestMisc:
    def test_dry_run(self):
        r = DryRunResult(valid=True, status="valid", estimatedCost=2.5)
        assert r.valid is True
        assert r.estimated_cost == 2.5

    def test_health_and_status(self):
        h = HealthResponse(status="healthy")
        assert h.status == "healthy"
        s = StatusResponse(status="operational", version="0.2.0")
        assert s.version == "0.2.0"


class TestSpeechSynthesize:
    def test_slug_and_wire_names(self):
        from whizurai import SPEECH_SYNTHESIZE, SpeechSynthesizeInput

        assert SPEECH_SYNTHESIZE == "speech:synthesize"
        body = SpeechSynthesizeInput(
            text="hi", engine="chatterbox", referenceAudioArtifactId="a1", cfg_weight=0.5
        ).model_dump(by_alias=True, exclude_none=True)
        assert body == {
            "text": "hi",
            "engine": "chatterbox",
            "referenceAudioArtifactId": "a1",
            "cfgWeight": 0.5,
        }

    def test_input_rejects_unknown_and_out_of_range(self):
        import pytest
        from pydantic import ValidationError as PydanticValidationError

        from whizurai import SpeechSynthesizeInput

        with pytest.raises(PydanticValidationError):
            SpeechSynthesizeInput(text="x", engine="kokoro", exagerration=1)
        with pytest.raises(PydanticValidationError):
            SpeechSynthesizeInput(text="x", engine="kokoro", speed=3)
        with pytest.raises(PydanticValidationError):
            SpeechSynthesizeInput(text="x", engine="kokoro", priority="interactive")
        with pytest.raises(PydanticValidationError):
            SpeechSynthesizeInput(text="", engine="kokoro")

    def test_result_parses(self):
        from whizurai import SpeechSynthesizeResult

        r = SpeechSynthesizeResult(
            url="https://s/a.wav", storageKey="k", contentType="audio/wav",
            sizeBytes=10, sha256="0" * 64, durationMs=1000, sampleRate=24000,
            channels=1, bitDepth=16, servedEngine="kokoro", servedVoice="af_heart",
            servedModel="kokoro-82m", modelRevision=None, runtime="tts",
            deviceObserved=None, watermark=None, seedApplied=None,
            attributable=False, jobId="j", inputChars=2, wallMs=None, warnings=[],
        )
        assert r.sample_rate == 24000 and r.attributable is False

    def test_qwen3_tts_input_wire_names(self):
        from whizurai import SpeechSynthesizeInput

        body = SpeechSynthesizeInput(
            text="Chapter one.",
            engine="qwen3-tts",
            reference_audio_artifact_id="art-ref",
            reference_text="The exact words spoken in the reference.",
            seed=7,
        ).model_dump(by_alias=True, exclude_none=True)
        assert body == {
            "text": "Chapter one.",
            "engine": "qwen3-tts",
            "referenceAudioArtifactId": "art-ref",
            "referenceText": "The exact words spoken in the reference.",
            "seed": 7,
        }

    def test_qwen3_tts_design_input_wire_names(self):
        import pytest
        from pydantic import ValidationError as PydanticValidationError

        from whizurai import SpeechSynthesizeInput

        body = SpeechSynthesizeInput(
            text="Good morning.",
            engine="qwen3-tts-design",
            voice_description="A deep, slow, gravelly older man.",
            seed=7,
        ).model_dump(by_alias=True, exclude_none=True)
        assert body == {
            "text": "Good morning.",
            "engine": "qwen3-tts-design",
            "voiceDescription": "A deep, slow, gravelly older man.",
            "seed": 7,
        }
        with pytest.raises(PydanticValidationError):
            SpeechSynthesizeInput(
                text="x", engine="qwen3-tts-design", voice_description="d" * 601
            )

    def test_chatterbox_vc_input_wire_names(self):
        from whizurai import SpeechSynthesizeInput

        body = SpeechSynthesizeInput(
            text="Not the vacuum again.",
            engine="chatterbox-vc",
            performance_audio_artifact_id="art_take",
            reference_audio_artifact_id="art_voice",
        ).model_dump(by_alias=True, exclude_none=True)
        assert body == {
            "text": "Not the vacuum again.",
            "engine": "chatterbox-vc",
            "performanceAudioArtifactId": "art_take",
            "referenceAudioArtifactId": "art_voice",
        }

    def test_reference_text_bounds(self):
        import pytest
        from pydantic import ValidationError as PydanticValidationError

        from whizurai import SpeechSynthesizeInput

        with pytest.raises(PydanticValidationError):
            SpeechSynthesizeInput(text="x", engine="qwen3-tts", referenceText="")
        with pytest.raises(PydanticValidationError):
            SpeechSynthesizeInput(text="x", engine="qwen3-tts", referenceText="a" * 2001)

    def test_result_reference_hashes(self):
        from whizurai import SpeechSynthesizeResult

        base = {
            "url": "https://s/a.wav", "storageKey": "k", "contentType": "audio/wav",
            "sizeBytes": 10, "sha256": "0" * 64, "durationMs": 1000, "sampleRate": 24000,
            "channels": 1, "bitDepth": 16, "servedVoice": "reference",
            "modelRevision": "qwen-tts==0.1.1", "runtime": "tts", "deviceObserved": "mps",
            "watermark": None, "seedApplied": None, "attributable": True, "jobId": "j",
            "inputChars": 2, "wallMs": None, "warnings": [],
        }
        r = SpeechSynthesizeResult(
            **base, servedEngine="qwen3-tts", servedModel="qwen3-tts-1.7b-base",
            referenceAudioSha256="a" * 64, referenceTextSha256="b" * 64,
        )
        assert r.served_engine == "qwen3-tts" and r.watermark is None
        assert r.reference_audio_sha256 == "a" * 64 and r.reference_text_sha256 == "b" * 64
        # An older worker reports neither: they parse as None.
        old = SpeechSynthesizeResult(**base, servedEngine="kokoro", servedModel="kokoro-82m")
        assert old.reference_audio_sha256 is None and old.reference_text_sha256 is None

    def test_result_word_timing(self):
        from whizurai import SpeechSynthesizeResult

        base = {
            "url": "https://s/a.wav", "storageKey": "k", "contentType": "audio/wav",
            "sizeBytes": 10, "sha256": "0" * 64, "durationMs": 1000, "sampleRate": 24000,
            "channels": 1, "bitDepth": 16, "servedEngine": "kokoro", "servedVoice": "af_heart",
            "servedModel": "kokoro-82m", "runtime": "tts", "attributable": True, "jobId": "j",
            "inputChars": 9, "warnings": [],
        }
        r = SpeechSynthesizeResult(
            **base,
            words=[
                {"startMs": 0, "endMs": 400, "charStart": 0, "charEnd": 4},
                {"startMs": 450, "endMs": 900, "charStart": 5, "charEnd": 9},
            ],
            timing={"source": "aligned", "model": "facebook/wav2vec2-base-960h", "confidence": 0.91},
        )
        assert [(w.start_ms, w.char_end) for w in r.words] == [(0, 4), (450, 9)]
        assert r.timing.source == "aligned" and r.timing.confidence == 0.91
        # An older platform sends neither; explicit nulls parse the same way.
        assert SpeechSynthesizeResult(**base).words is None
        none = SpeechSynthesizeResult(**base, words=None, timing=None)
        assert none.words is None and none.timing is None


class TestImageGenerate:
    def test_slug_and_wire_names(self):
        from whizurai import IMAGE_GENERATE, ImageGenerateInput

        assert IMAGE_GENERATE == "image:generate"
        body = ImageGenerateInput(
            prompt="a bar", reference_image_base64="AAAA", reference_image_content_type="image/jpeg",
            reference_strength=0.3,
        ).model_dump(by_alias=True, exclude_none=True)
        assert body == {
            "prompt": "a bar", "referenceImageBase64": "AAAA",
            "referenceImageContentType": "image/jpeg", "referenceStrength": 0.3,
        }

    def test_reference_rules(self):
        import pytest
        from pydantic import ValidationError as PydanticValidationError

        from whizurai import ImageGenerateInput, ImageGenerateReference

        for bad in (
            {"reference_image_artifact_id": "a"},
            {"reference_strength": 0.3},
            {"reference_image_artifact_id": "a", "reference_image_url": "https://x", "reference_strength": 0.3},
            {"reference_image_artifact_id": "a", "reference_strength": 0.99},
            {"reference_image_base64": "AAAA", "reference_strength": 0.3},
            {"unknown": 1},
        ):
            with pytest.raises(PydanticValidationError):
                ImageGenerateInput(prompt="x", **bad)
        assert ImageGenerateReference(sha256="c" * 64, strength=0.3).strength == 0.3
