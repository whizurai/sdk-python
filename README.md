# whizurai-sdk

Official Python SDK for the Whizurai Platform.

## Installation

```bash
pip install whizurai-sdk
```

## Quick Start

The SDK is **capability-first**: you execute published capabilities, track their
runs, and read the resulting artifacts.

```python
import asyncio
from whizurai import WhizuraiClient, ClientConfig

async def main():
    config = ClientConfig(
        api_key='your-api-key',
        base_url='https://api.whizur.ai',  # Optional
    )

    async with WhizuraiClient(config) as client:
        # 1. List published capabilities
        caps = await client.capabilities.list(status='published')

        # 2. Execute a capability
        run = await client.capabilities.run(
            'image.generate',
            {'prompt': 'a red bicycle'},
            idempotency_key='req-123',
        )

        # 3. Poll the run to completion
        done = await client.runs.poll_until_done(run.id)

        # 4. Read the produced artifacts
        artifacts = await client.runs.artifacts(done.id)
        for art in artifacts:
            print(art.url)

asyncio.run(main())
```

## Resources

| Resource | Methods |
|---|---|
| `client.capabilities` | `list`, `get`, `run`, `dry_run` |
| `client.runs` | `get`, `list`, `logs`, `artifacts`, `poll_until_done` |
| `client.artifacts` | `list`, `get` |
| `client.outcomes` | `run`, `get_run`, `poll_until_done`, `workspace`, `command`, `create_revision`, `invocation`, `events` |
| `client.automations` | `list`, `get`, `create`, `update`, `delete`, `test`, `one_shot`, `run_source`, `targets`, `executions`, `retry`, `budget`, `set_budget` |
| `client.files` | `upload`, `get`, `download` |
| `client.triggers` | **Deprecated** — the platform removed `/v1/triggers`; use `client.automations` |

Plus `client.health_check()`, `client.get_status()`, `client.ping()`, the
catalogue reads `client.get_model_catalog()` / `client.get_video_routes()` /
`client.get_provider_catalog()` below, and the direct-inference methods
`client.embed()` / `client.rerank()` / `client.transcribe()` below.

## Provider catalogue

`client.get_provider_catalog(use_case=, host=, status=)` reads
`GET /v1/model-router/provider-catalog` (permission `catalog.read`): every
kie.ai and Wivy model WhizAI synced from the providers' own model lists, with
its use cases, status, input fields per mode and published prices. Without
`status`, only runnable models are listed: `candidate` runs only when named,
`validated` may be routed to. List models and prices from here rather than
keeping a table in the app.

```python
catalog = await client.get_provider_catalog(use_case="talking-picture")
for m in catalog.models:
    print(m.id, [(p.label, p.usd, p.unit) for mode in m.modes for p in mode.prices])
```

An unknown `use_case` raises a 400 error; 503 `CATALOG_UNAVAILABLE` means the
platform could not read the catalogue.

## Automations

An automation starts an outcome, capability or workflow when a run finishes, a step
succeeds, a schedule comes round, a result is saved to Assets or a primitive is created.
Sources, actions and mappings are the platform's JSON (whizai-platform `docs/automations.md`);
`create` picks the event from the source's kind unless you pass `event`.

```python
action = {
    "type": "run_workflow",
    "workflow": "daily-digest",
    "version": "latest",
    "inputs": {"day": {"from": "schedule", "field": "date"}},
}
schedule = {"kind": "schedule", "cron": "0 9 * * 1-5", "timezone": "America/Los_Angeles", "missed": "skip"}
created = await client.automations.create("Morning digest", schedule, action)
print(created["automation"]["nextRunAt"])

# One downstream run from one exact capability or workflow run.
found = await client.automations.run_source("run_abc123")
await client.automations.one_shot(
    "Digest this run", "use_results", found["source"]["runId"], action, kind=found["source"]["kind"]
)
```

## Quoting an outcome run

`client.outcomes.list(scope="marketplace", search="poster")` lists published outcomes (the
organization's own by default); `client.outcomes.get(slug)` returns one outcome's
`inputs.fields` and declared `results`; `client.outcomes.versions(slug)` lists its published
versions and `client.outcomes.get(slug, "v2")` reads one of them.

Author an outcome without the dashboard: `create_draft(name, composition)`,
`validate_draft(id)` (what stops a publish), `update_draft(id, expected_revision, composition=...)`
and `publish_draft(id, expected_revision)`, which returns the `version` to pin with
`outcome_version`. `draft_next_version(slug)` opens a draft of a published outcome's next
version. A stale `expected_revision` raises a 409 `APIError`; the key needs `outcomes.write` and,
to publish, `outcomes.publish`.

Start from a description instead: `generate_draft(description)` returns an operation and
`wait_for_operation(operation.id)` returns it finished. `operation.result.draft` names the draft
and says whether it is `publishable`; `result.problems` says what stops it. Nothing is published
or run.

`run` and `quote` take `outcome_version="v3"` to pin an exact published version (omitted:
the latest); `quote.outcome_version` says which was priced.

`client.outcomes.quote(slug, inputs=None, *, variant=None, app_id=None, outcome_version=None)` says
what a run with these inputs would hold from the balance and whether it would
start now, without starting anything (`POST /v1/outcomes/{slug}/quote`).
`inputs` may be incomplete. One credit is one ACU.

```python
q = await client.outcomes.quote("product-shot", {"prompt": "a red bicycle"})
if q.can_start:
    handle = await client.outcomes.run("product-shot", {"prompt": "a red bicycle"})
else:
    print(q.refusal.code, q.refusal.message)  # e.g. INSUFFICIENT_BALANCE
print(q.estimated_acu, q.source, q.available_acu, q.unlimited)
```

## Interactive outcome runs

An interactive outcome runs as independent item invocations that a person (or
a policy) authorizes one command at a time. `execution_policy="review"`
authorizes only the first operation; `"automatic"` runs everything within the
reservation. Platform doc: whizai-platform `docs/interactive-outcome-runs.md`.

```python
handle = await client.outcomes.run(
    "interactive-five-shot-story", {"idea": "a fox learns to fly"}, execution_policy="review"
)
ws = await client.outcomes.workspace(handle.id)  # dict, camelCase keys
shot = ws["items"][0]

out = await client.outcomes.command(handle.id, {
    "action": "generate",
    "operation": "image",
    "targets": [{"itemId": shot["id"], "sourceRevisionId": shot["description"]["chosen"]["id"]}],
})  # client_action_id generated; pass your own to make a retry replay

preview = await client.outcomes.command(
    handle.id,
    {"action": "finish_remaining", "expectedControlRevision": out["workspace"]["controlRevision"], "preview": True},
)  # previews send no client_action_id

detail = await client.outcomes.invocation(handle.id, out["result"]["invocationIds"][0])
trail = await client.outcomes.events(handle.id)  # List[OutcomeRunEvent], oldest first

# Wait for the run to finish: SUCCEEDED, FAILED or CANCELLED. A FAILED run is
# returned (check run.status / run.error_message); TimeoutError after `timeout` s.
run = await client.outcomes.poll_until_done(handle.id, interval=2.0, timeout=600.0)
```

A stale command raises `APIError` with `status_code == 409` (`STATE_CHANGED`
and friends); `err.response["workspace"]` is the current workspace. The
command shapes are the `InteractiveCommand` union in `@whizurai/types`.

### Revise a finished result

A finished (`SUCCEEDED`) interactive run is never changed. `create_revision`
opens a revision run that starts from everything the finished run chose,
starts no work and reserves nothing; a `revise` command on the revision then
applies several edits and authorizes exactly the work they cause.

```python
run = await client.outcomes.get_run(handle.id)
if run.revisable:  # finished, interactive, and the deployment enables revisions
    rev = await client.outcomes.create_revision(handle.id)  # dict, camelCase keys
    rev_id = rev["outcomeRun"]["id"]  # rev["outcomeRun"]["revisionOfRunId"] == handle.id
    item = rev["workspace"]["items"][0]
    revise = {
        "action": "revise",
        "edits": [{
            "itemId": item["id"],
            "slot": "description",
            "expectedRevisionId": item["description"]["chosen"]["id"],
            "fields": {"description": "the fox at dusk"},  # the item fields the outcome declares
        }],
        "expectedControlRevision": rev["workspace"]["controlRevision"],
    }
    plan = (await client.outcomes.command(rev_id, {**revise, "preview": True}))["result"]["preview"]
    # plan["affected"], plan["retained"], plan["work"], plan["blocked"], plan["estimateAcu"]
    out = await client.outcomes.command(rev_id, {**revise, "budgetAcu": plan["estimateAcu"]})
```

Calling `create_revision` again while that revision is open returns the same
revision. It raises `NotFoundError` for an unknown run or a deployment without
revisions, and `APIError` 409 `NOT_REVISABLE` (the run has not succeeded) or
`NOT_INTERACTIVE`. `revise` without `preview` raises 409 `STATE_CHANGED` when
`expectedControlRevision` is stale and 400 `BUDGET_BELOW_ESTIMATE` when
`budgetAcu` is below the estimate; nothing is written in either case.
`run.revision_of_run_id` and `run.revisions` link a run and its revisions. In
the workspace, `plan` and `assembly` can be `None` (the result is then the
`results` list), and `features["revisions"]` says whether revisions are on.
Not yet in this SDK: `assets` and `list_runs` for outcome runs (the JS SDK has
them).

## Image generation with a reference image

`image:generate@v4` takes an optional reference image. Where your app's images
run on the local fleet, the render starts from it (img2img): about 0.3 borrows
its palette, light and mood for a new picture, about 0.6 keeps its composition.
Anywhere else the platform refuses it rather than ignore it.

```python
from whizurai import IMAGE_GENERATE, ImageGenerateInput

body = ImageGenerateInput(
    prompt="a cozy bar on trivia night, warm light, no people, no text",
    reference_image_base64=base64.b64encode(data).decode(),
    reference_image_content_type="image/jpeg",
    reference_strength=0.3,
).model_dump(by_alias=True, exclude_none=True)
run = client.capabilities.run(IMAGE_GENERATE, body)
```

The image artifact's `metadata.reference` (`{sha256, strength}`) is what the
render started from; a run whose runtime did not confirm it fails
`imagegen/reference_not_applied`.

## Speech synthesis

`speech:synthesize` is a capability: run it with `client.capabilities.run` and
serialize the typed input with `model_dump(by_alias=True, exclude_none=True)`.

| Engine | Voice | Engine-only options | Watermark |
|---|---|---|---|
| `kokoro` | `voice` preset (required) | `speed` | `None` |
| `chatterbox` | default, or `reference_audio_artifact_id` | `exaggeration`, `cfg_weight` | `perth` |
| `qwen3-tts` | `reference_audio_artifact_id` **and** `reference_text` (both required) | none | `None` |
| `qwen3-tts-design` | `voice_description` (required): a voice made from words, no recording | none | `None` |
| `chatterbox-vc` | `performance_audio_artifact_id` **and** `reference_audio_artifact_id` (both required): a recorded performance re-spoken in the reference's voice | none | `perth` |

`seed` and `priority` are accepted for every engine. The platform refuses an
option an engine does not take (400 `invalid_option`); the SDK checks field
ranges only, not per-engine rules.

```python
from whizurai import SPEECH_SYNTHESIZE, SpeechSynthesizeInput

body = SpeechSynthesizeInput(
    text="Chapter one.",
    engine="qwen3-tts",
    reference_audio_artifact_id=ref_artifact_id,
    reference_text="The exact words spoken in the reference recording.",
    priority="production",
).model_dump(by_alias=True, exclude_none=True)
run = await client.capabilities.run(SPEECH_SYNTHESIZE, body)
```

`SpeechSynthesizeResult.reference_audio_sha256` / `reference_text_sha256` are
what the worker actually conditioned on (`None` when no reference was used;
never `None` for `qwen3-tts`).

`qwen3-tts-design` makes a new voice from `voice_description`; another `seed`
gives another speaker and `served_voice` is `designed`. To keep one, clone it:
pass the designed run's audio artifact as `reference_audio_artifact_id` and its
text as `reference_text` to `qwen3-tts`.

`chatterbox-vc` is speech to speech: it takes a recording of the line being
performed (`performance_audio_artifact_id`, a PCM WAV of 1 to 30 seconds) and
returns the same performance in the voice of `reference_audio_artifact_id`.
Timing and delivery stay; the result is as long as the performance. `text` is
the words spoken in the recording: nothing reads it aloud, it is what the
result's word timing is measured against.

`reference_audio_artifact_id` must name an Artifact of your application. The
audio of an earlier speech run is one; register any other recording first:

```python
reference = await client.speech.register_reference(wav_bytes, "FeFe, kept audition")
# reference.artifact_id -> reference_audio_artifact_id
```

The recording is a PCM s16le mono WAV of 1 to 60 seconds, at most 16 MB. The
same application sending the same bytes again gets the same Artifact
(`created` is False). A registered reference does not expire, unlike a run's
audio output (90 days). The platform checks ownership and format only, never
whether the speaker agreed to be cloned.

`SpeechSynthesizeResult.words` and `.timing` give word timing for read-along:
each word's `start_ms` / `end_ms` in the audio and its `[char_start, char_end)`
span in the text as sent. They carry no word text. `timing.source` is `engine`
(the engine's own timestamps) or `aligned` (forced alignment, with the aligner
`model` and a `confidence`). Both are `None` when no timing was established,
including results from older platforms.

## Text generation and image description (gateway)

`generate_text()` and `describe_image()` call the api-gateway at `base_url` (no
`inference_base_url` needed). The gateway takes your app from the API key and
runs the request on the WhizAI fleet under your app's policy, so declare a
scheduling class on every call.

```python
text = await client.generate_text(
    "Suggest a caption for a corgi in a raincoat",
    model="chat",
    reasoning_effort="none",
    max_tokens=200,
    metadata={"priority": "production", "timeoutMs": 60_000},
)
print(text.choices[0].text, text.model, text.execution)

scene = await client.describe_image(
    image=base64_bytes,  # or image_url=..., never both
    prompt="Describe the subject and setting as JSON.",
    model="qwen3-vl:30b-a3b-instruct",  # omitted: the `vision` alias
    metadata={"priority": "interactive", "timeoutMs": 315_000},
    timeout=330.0,  # seconds; keep it above metadata["timeoutMs"]
)
print(scene.description, scene.model)
```

- Read the served model from the response's `model`, never from your request.
- Neither call is retried by the client: one call is at most one inference.

## Embeddings and Rerank

Direct inference against `POST /v1/embeddings` and `POST /v1/rerank`. Field
names match the wire (snake_case), including the optional `whizai` provenance.

These endpoints are served by **model-router**, not the api-gateway at
`base_url`, so set `inference_base_url` (or env `WHIZAI_INFERENCE_URL` with
`create_client_from_env()`). The same API key authenticates there (sent as
`X-API-Key` and `Authorization: Bearer`; model-router verifies it with the
gateway). Without it, `embed()`/`rerank()`/`transcribe()` raise `WhizuraiError`.

```python
client = WhizuraiClient(ClientConfig(
    api_key=os.environ["WHIZURAI_API_KEY"],
    inference_base_url="https://model-router.staging.whizur.ai",
))
```

### Embed

`model` is **required** — there is no default, because the model fixes the
vector space. Use a pinned alias such as `embedding-qwen3-0.6b-v1`.

**Set `input_type` correctly.** Retrieval queries must pass `input_type="query"`;
passages being indexed use `"document"` (the default). Qwen3-Embedding applies
its retrieval instruction only to query inputs — a query embedded as a document
gets no instruction and retrieves worse, with no error.

```python
res = await client.embed(
    "embedding-qwen3-0.6b-v1",
    ["first passage", "second passage"],  # str or up to 128 strings
    input_type="document",                # or "query" (server default "document")
    instruction=None,                     # optional task instruction
)
res.data[0].embedding            # List[float]
res.embedding_space              # shortcut for res.whizai.embedding_space (None if absent)
res.whizai.model_revision        # str | None
res.whizai.worker                # InferenceWorker(id, name) when attributable
```

**Never compare vectors across `embedding_space` values.** Store the space next
to every vector and check it before computing similarity:

```python
from whizurai import assert_same_embedding_space

# Raises EmbeddingSpaceError if the spaces differ, or if either is missing or
# contains "unknown". Accepts strings, EmbeddingsResponse, provenance or dicts.
assert_same_embedding_space(stored_space, res)
```

Older non-fleet models (e.g. `nomic-embed-text`) return no `embedding_space`;
the guard treats that as non-comparable, not as a wildcard.

### Rerank

```python
ranked = await client.rerank(
    "rerank-qwen3-0.6b-v1",
    "live music tonight",
    ["doc a", "doc b", "doc c"],   # 1..64
    top_n=2,
)
ranked.results  # [RerankResult(index, relevance_score)] sorted by score, descending
```

Without `fallback`, `rerank()` raises on any failure (the platform fails fast
with 503/504 when no worker is available or the call times out).

### Rerank fallback mode

A reranker should never be a correctness dependency. With
`fallback="original-order"`, a timeout, network error, 408, 429 or 5xx returns
instead of raising. Fallback mode makes a single attempt (no retries), so
`timeout` (seconds) bounds the call:

```python
out = await client.rerank(model, query, documents, fallback="original-order", timeout=1.5)
if out.degraded:
    # out.results: index 0..n-1 in original order (truncated to top_n), relevance_score=None
    log.warning("rerank degraded: %s (%r)", out.reason, out.error)  # "timeout" | "network_error" | "http_503" | ...
```

Validation and auth errors (400, 401, 403, 404, 422) **always raise**, even in
fallback mode — they are caller bugs, not outages. A 401/403/404 message ends
with `(check inference_base_url: …)`, since pointing at the wrong host (e.g.
the gateway) produces exactly those. A missing `inference_base_url` also raises
in fallback mode.

Error messages are read from any body shape the platform returns:
`{"error": {"code", "message"}}`, `{"error", "message"}`, or FastAPI's
`{"detail": ...}` (string, `{"error", "message"}` object, or validation list).

### Audio events (laughter)

```python
heard = await client.detect_audio_events(base64_audio, timeout=900.0)
for laugh in heard.events:
    print(laugh.start, laugh.end, laugh.confidence)  # seconds, seconds, 0..1
```

For recordings with an audience. An empty `events` means none was heard; an outage raises. Requires
`inference_base_url`. What was measured: whizai-platform `docs/audio-events.md`.

### Transcription

`client.transcribe(...)` calls model-router's `POST /v1/audio/transcriptions`.
Give exactly one of `file_url`, `file` (base64) or `artifact_id`; otherwise it
raises `ValidationError`.

```python
res = await client.transcribe(
    file_url=url,
    language="en",
    response_format="json",
    model="whisper-large-v3-turbo",
    priority="production",
    timeout=120.0,
)
res.text      # full transcript
res.model     # model that served it
res.provider  # provider that served it, e.g. "vllm"
```

- Keyword arguments are already the wire names (`file_url`, `response_format`,
  `timestamp_granularities`, `metadata`, …); unset ones are not sent. The
  server's default `response_format` is `verbose_json` (with `segments`).
- `execution_policy` and `priority` are sent as `x-execution-policy` /
  `x-priority`; `timeout` (seconds) also goes out as `x-request-timeout-ms` so
  the router drops the job when you stop waiting.
- With `metadata={"idempotencyKey": ...}` a transcription still running after
  the router's wait answers `202`; `transcribe()` raises
  `TranscriptionPendingError` (`job_id`, `state`). Re-send the same request to
  re-attach.
- Attribution is `provider` and `model` only.

## Error Handling

All errors extend `WhizuraiError`:

```python
from whizurai import NotFoundError, AuthenticationError, WhizuraiError

try:
    await client.capabilities.run('invalid-id', {})
except NotFoundError:
    print('Capability not found')
except AuthenticationError:
    print('Check your API key')
except WhizuraiError as e:
    print('Platform error:', e)
```

## Documentation

- [Full Documentation](https://github.com/whizurai/docs)
- [API Reference](https://github.com/whizurai/docs/blob/main/api/README.md)
- [Examples](https://github.com/whizurai/examples)

## License

MIT

### Private processing storage

Applications enabled for private processing can verify storage before sending inputs or spending processing credits. `GET /v1/files/privacy` requires the application's API key and read permission; it returns `storage.access = private-signed-v1`, `ready = true`, and `grantSeconds`. Unavailable or unconfigured storage fails with 409/503. Uploads opt in with `storageAccess: private`; capability runs use `runFlags.storageAccess: private`, and synchronous image requests use `metadata.storageAccess: private`. Private URLs are bounded grants: keep identifiers and fetch through authenticated file access rather than publishing grants. Other runs retain their existing storage policy.

```python
await client.files.privacy()
await client.files.upload(data, "pet.png", "image/png", storage_access="private")
```
