# Changelog

## 2.33.0

### Added

- `response_format=` on `generate_text()` and `describe_image()`: `{ "type": "json_object" }` or a JSON schema, forwarded
  to the fleet runtime. Use it when the answer is parsed. Needs a platform with the matching gateway change;
  an older gateway ignores it. Matches sdk-js 3.32.0.

## 2.32.0

### Added

- `client.detect_audio_events(file, timeout=)` calls model-router's `POST /v1/audio/events`: when the
  audience laughed in one recording. Types `AudioEvent` and `AudioEventsResponse`. Matches sdk-js 3.31.0.

## 2.31.0

### Added

- `client.outcomes.generate_draft(description, idempotency_key=)` starts planning a draft from a
  description and returns the `OutcomeOperation` at once. `get_operation(id)` reads it and
  `wait_for_operation(id, interval=, timeout=)` polls it until it is `succeeded`, `failed` or
  `cancelled`. Matches sdk-js 3.29.0 (whizai-platform Stage 2d).
- A `succeeded` operation carries `result.draft` (`id`, `slug`, `revision`, `publishable`),
  `result.problems` and `result.missing`. The platform never publishes or runs the draft. A
  `failed` operation is returned with `error`, not raised.
- `OutcomeRun.output_contract` (`OutcomeOutputContract`): which declared results a finished run
  delivered. `status` is `satisfied`, `partial` (`missing` names the results with no value; the
  run still succeeded), `unsatisfied` or `undeclared`. A run that produced none of its declared
  results is now `FAILED` with `error_code == "OUTPUT_CONTRACT_UNSATISFIED"` (Stage 2e).
- Too many unfinished operations is a 429 (`PLANNING_LIMIT`), raised as `RateLimitError`; a key
  reused with another description is a 409 `APIError` (`IDEMPOTENCY_KEY_REUSED`).

## 2.30.0

### Added

- `client.get_provider_catalog(use_case=None, host=None, status=None)` for
  `GET /v1/model-router/provider-catalog` (whizai-platform #1336): every kie.ai and Wivy model
  WhizAI synced from the providers' lists, with use cases, status, input fields per mode and
  prices. Without `status`, only runnable models (`candidate`, `validated`) are listed. Models
  `ProviderCatalog`, `ProviderCatalogModel`, `ProviderCatalogMode`, `ProviderCatalogPrice`;
  aliases `ProviderCatalogUseCase`, `ProviderCatalogHost`, `ProviderCatalogStatus`. Mirrors
  `@whizurai/types` 1.33.0 and sdk-js 3.30.0.

## 2.29.0

### Added

- Outcome drafts on `client.outcomes`: `create_draft(name, composition, slug=, metadata=)`,
  `list_drafts()`, `get_draft(id)`, `update_draft(id, expected_revision, ...)`,
  `delete_draft(id)`, `validate_draft(id)`, `publish_draft(id, expected_revision)` and
  `draft_next_version(slug)`. Models `OutcomeDraft`, `OutcomeDraftList`,
  `OutcomeDraftValidation`, `OutcomeDraftIssue`, `PublishedOutcomeVersion`. Matches sdk-js
  3.28.0 (whizai-platform Stage 2c).
- A stale `expected_revision` raises `APIError` with `status_code == 409` and the body in
  `response` (`response["error"] == "REVISION_CONFLICT"`).
- `ValidationError` now carries `status_code` and `response`, so a draft that does not pass the
  publish check (422 `VALIDATION_FAILED`) exposes `response["details"]["issues"]`. Its message
  is unchanged.
- A composition field may carry `type`, `validation` and `semanticHints`. A draft the dashboard
  builder wrote reads back with a composition; it is `None` only when the draft holds something
  a composition cannot carry.

## 2.28.0

### Added

- `client.outcomes.list(scope=, search=, visibility=, limit=, cursor=)`: published outcomes the
  key can run, its organization's or the marketplace's (`GET /v1/outcomes`).
- `client.outcomes.get(slug, version=None)`: one outcome's inputs (`inputs.fields`) and declared
  results, at the latest published version or at the one named.
- `client.outcomes.versions(slug)`: every published version, newest first.
- Models `OutcomeSummary`, `OutcomeList`, `OutcomeDetail`, `OutcomeInputs`,
  `OutcomeVersionSummary`. Matches sdk-js 3.27.0 (whizai-platform Stage 2b). `list` and `get`
  need the `catalog.read` scope; `versions` and `get` with a version need `outcomes.read`.

## 2.27.0

### Added

- `client.outcomes.run(..., outcome_version="v3")` and
  `client.outcomes.quote(..., outcome_version="v3")`: run or quote an exact published version
  instead of the latest. A version that was never published is 404
  `OUTCOME_VERSION_NOT_FOUND`.
- `OutcomeRunQuote.outcome_version`: the version a quote priced. Matches sdk-js 3.26.0
  (whizai-platform Stage 2a).

## 2.26.0

### Added

- `client.outcomes.create_revision(run_id)` (`POST /v1/outcomes/runs/{id}/revisions`): opens a
  revision run of a finished interactive run. The revision starts from everything the finished
  run chose, starts no work and reserves nothing; the finished run is never changed. Returns the
  body as a dict (`outcomeRun`, `statusUrl`, `workspace`); an open revision of the same run is
  returned again rather than duplicated.
- `client.outcomes.command` documents the `revise` command: several edits, their effect and
  their authorization as one step. A `revise` preview sends no `client_action_id`, like the
  other previews.
- `OutcomeRun` gains `revision_of_run_id`, `revisions` (a list of the new
  `OutcomeRunRevisionRef`: `run_id`, `status`, `created_at`) and `revisable`. All three default
  (`None`, `[]`, `False`) against a platform that does not send them.
- The workspace dict may now carry `plan: None` and `assembly: None` (a definition that declares
  its items and returns named results), plus `results`, `revisionOfRunId` and
  `features["revisions"]`; it is returned as sent, so read `plan` and `assembly` defensively
  (whizai-platform #1301).

## 2.25.0

### Added

- The model catalogue covers `text`: `CatalogOperation` gains `text`, whose default `local-text` runs
  on WhizAI's own hardware (whizai-platform #1269).

## 2.24.0

### Added

- `speech:synthesize@v4`: `SpeechEngine` gains `chatterbox-vc` (speech to speech) and
  `SpeechSynthesizeInput` gains `performance_audio_artifact_id` (wire
  `performanceAudioArtifactId`): a recorded performance re-spoken in the voice of
  `reference_audio_artifact_id`. `text` is then the words of the performance
  (whizai-platform #1249).

## 2.23.0

### Added

- `client.outcomes.quote(slug, inputs=None, *, variant=None, app_id=None)`
  (`POST /v1/outcomes/{slug}/quote`): what a run would hold from the balance and whether it
  would start now, without starting it. Returns `OutcomeRunQuote` (`estimated_acu`, `source`,
  `unlimited`, `available_acu`, `can_start`, `refusal`); also `OutcomeQuoteRefusal`,
  `OutcomeQuoteSource` (whizai-platform #1246).

## 2.22.0

### Added

- `client.speech.register_reference(data, name)` (`POST /v1/speech/references`): register a PCM
  WAV as an Artifact of the key's application and get the id to send as
  `reference_audio_artifact_id`. Idempotent per application and per recording; the Artifact
  does not expire. New type `SpeechReference`.

## 2.21.0

### Added

- `speech:synthesize@v3`: `SpeechEngine` gains `qwen3-tts-design` and `SpeechSynthesizeInput`
  gains `voice_description` (wire `voiceDescription`): a voice made from a description;
  `served_voice` is `designed` (whizai-platform #1244).

## 2.19.0

### Added

- `client.automations.create` takes the `saved_asset` source; its event defaults to `asset.saved`.
- `client.automations.create` takes the `step`, `schedule` and `primitive` sources; the event
  defaults to `step.succeeded`, `schedule.fired` and `primitive.created`. Mappings may read
  `{"from": "schedule"}` and `{"from": "primitive"}`; an automation carries `nextRunAt`.
- `client.automations.one_shot(..., kind=)`: one exact `capability_run` or `workflow_run`, not
  only an outcome run. `client.automations.run_source(run_id)`
  (`GET /v1/automations/run-source/:runId`) says which a run page is.

### Deprecated

- `client.triggers`: the platform removed `/v1/triggers` (whizai-platform #1205); each call now
  emits a `DeprecationWarning`. Use `client.automations`. Removed in the next major version.

## 2.18.0

### Added

- `client.automations.targets(kind)`: the capabilities or workflows an automation may run.
  Actions may be `run_capability` or `run_workflow`, and sources `capability` or `workflow`
  (`/v1/automations`).

## 2.17.0

### Added

- `client.automations`: rules that start an outcome when another finishes, one-shots over
  one exact run, executions, retry, test and the app's daily budget (`/v1/automations`).

## 2.16.0

### Added

- `client.files`: `upload(data, filename, content_type)` (`POST /v1/files`), `get(file_id)` and
  `download(file_id)`. Pass an uploaded file's `id` or `url` as a file or image input of a run.
  Matches sdk-js 3.15.0 `client.files`.

## 2.15.0

### Added

- `outcomes.results(run_id)` and `outcomes.save_result(run_id, key)`; `OutcomeRunResult`,
  `SavedOutcomeResult`, `OutcomeRun.app_id`.

### Fixed

- `OutcomeRun.acu_consumed` is a float: the platform returns decimal ACU, which failed validation.

## 2.14.0

### Added

- `outcomes.poll_until_done(run_id, interval=2.0, timeout=600.0) -> OutcomeRun`: polls
  `GET /v1/outcomes/runs/{id}` until the run is `SUCCEEDED`, `FAILED` or `CANCELLED`.
  A `FAILED` run is returned, not raised; `TimeoutError` when `timeout` seconds pass
  first. Matches sdk-js `outcomes.pollUntilDone`.

## 2.13.0

### Added

- `client.get_model_catalog(operation=None)` for `GET /v1/model-router/catalog`:
  every model a caller may pass as `model`, per operation (`image_generate`,
  `image_edit`), with the operation's default, each model's lifecycle, reach,
  quality and dated provider price. Types: `ModelCatalog`,
  `CatalogOperationView`, `CatalogModel`, `CatalogPrice`, `CatalogLimits`
  (snake_case attributes over the camelCase wire; mirrors `@whizurai/types` 1.16.0).

## 2.12.0

### Added

- `capabilities.run_events(run_id, after=None, max_reconnects=5)`: an async iterator over a
  capability run's live events (`GET /v1/capabilities/capability-runs/:runId/events`, SSE).
  Yields `{"type": "chunk", "seq", "chunks"}` in order, then `{"type": "end", "status"}`;
  resumes after the last `seq` on a dropped connection; 4xx refusals are not retried.
  Matches sdk-js 3.12.0 `capabilities.runEvents`.

## 2.11.0

### Added

- `capabilities.get_run(run_id)`: reads a capability run
  (`GET /v1/capabilities/capability-runs/:runId`) by the id `capabilities.run()` returned.
  `runs.get()` reads workflow runs and answers 404 for that id. Matches sdk-js 3.11.0.

## 2.10.0

### Added

- `ExecutionPolicy` gains `"hosted-first"` (whizai-platform#1040): under the same opt-in as
  `fleet-then-hosted`, the app's hosted chain answers first and the fleet runs only if it does not.

## 2.9.1

- Add the canonical run-list capability slug selector, matching the JS SDK and CLI.

## 2.9.0

### Changed

- Docs: `fleet-then-hosted` is honoured by `describe_image()` under its own opt-in
  (whizai-platform#996); hosted attribution adds `provider_credits` and a hosted provider may be
  `kieai` (Gemini through kie.ai, whizai-platform#995). Mirrors `@whizurai/types` 1.11.0.

## 2.8.0

### Added

- `ExecutionPolicy` (`Literal`), including `"fleet-then-hosted"` (whizai-platform#993):
  the fleet first, as `fleet-required`; after a fleet decline, an app opted in on WhizAI's
  side may have an `interactive` text request answered by a hosted model. Send it as
  `generate_text(..., metadata={"executionPolicy": "fleet-then-hosted", "priority": "interactive"})`.
- `GenerateTextResponse.execution` documents `execution: "hosted"` and the hosted attribution
  fields. Mirrors `@whizurai/types` 1.10.0.

## 2.7.0

### Added

- `client.outcomes` (`OutcomesResource`) for interactive outcome runs
  (whizai-platform#905): `run(slug, inputs, execution_policy=..., app_id=...,
  variant=..., idempotency_key=..., customer_id=...)`, `get_run(id)`
  (`OutcomeRun.interactive`), `workspace(id)`, `command(id, command,
  client_action_id=None)` (UUID4 generated when omitted, none sent for a
  `preview` command), `invocation(id, invocation_id)` and `events(id)`.
  Types: `OutcomeExecutionPolicy`, `OutcomeRunHandle`, `OutcomeRun`,
  `OutcomeRunEvent` (mirroring `@whizurai/types` 1.9.0). The workspace,
  command response and invocation detail are plain dicts.

### Fixed

- `SDK_VERSION` (the `User-Agent` version) read 2.5.0 in 2.6.0; it now matches
  the package version, and a test keeps them equal.

## 2.6.0

### Added

- Typed `image:generate@v4` input: `IMAGE_GENERATE`, `ImageGenerateInput`,
  `ImageGenerateReference` (mirroring `@whizurai/types` 1.6.0). v4 adds an
  optional reference image (`reference_image_url` | `reference_image_artifact_id`
  | `reference_image_base64` + `reference_image_content_type`, with
  `reference_strength` 0.05-0.95), honoured on the local fleet as img2img. The
  model refuses two sources, a reference without a strength and a strength
  without a reference. No new method: `client.capabilities.run(IMAGE_GENERATE, ...)`.

## 2.5.0

### Added

- `client.get_video_routes()` for `GET /v1/model-router/video-routes`: which
  video models a requirements-routed shot can land on, per route tier, and
  whether the router picks each automatically or only when named. Types:
  `VideoRouteTable`, `VideoRouteTableEntry`, `VideoRouteTierSummary`
  (snake_case attributes over the camelCase wire; mirrors `@whizurai/types` 1.5.0).

## 2.4.0

### Added

- `client.generate_text(prompt, ...)` for the gateway's `POST /v1/generate/text`
  and `client.describe_image(image=... | image_url=..., ...)` for
  `POST /v1/images/describe`. Both go to `base_url` (the api-gateway), not
  model-router: the gateway takes the app from the key, rate-limits, and leases
  the work on the fleet under that app's policy. Declare
  `metadata={"priority": ...}`. Keyword arguments are snake_case and map to the
  camelCase wire; `timeout` (seconds) bounds the HTTP call. Neither is retried
  by the client, so one call is at most one inference. Types:
  `GenerateTextResponse`, `GenerateTextChoice`, `DescribeImageResponse`
  (mirroring `@whizurai/types/gateway-inference` 1.4.0 and sdk-js 3.3.0).

## 2.3.1

### Fixed

- The default `base_url` (and the `WHIZURAI_BASE_URL` fallback) is now
  `https://api.whizur.ai`. It was `https://api.whizurai.com`, which does not
  resolve, so a client created without `base_url` could not connect.

## 2.3.0

### Added

- `speech:synthesize` third engine `qwen3-tts` (Qwen3-TTS 1.7B Base, voice
  cloning). `SpeechEngine` gains `"qwen3-tts"`; `SpeechSynthesizeInput` gains
  `reference_text` (wire `referenceText`, 1-2000 chars). For `qwen3-tts`,
  `reference_audio_artifact_id` and `reference_text` are required and `voice`,
  `speed`, `exaggeration`, `cfg_weight` are refused; `reference_text` is refused
  for the other engines. The platform enforces this (400 `invalid_option`).
- `SpeechSynthesizeResult` gains `reference_audio_sha256` and
  `reference_text_sha256` (`Optional[str]`, default `None` so older results
  still parse). Never `None` for `qwen3-tts`.
- `client.transcribe(...)` for model-router's `POST /v1/audio/transcriptions`
  (needs `inference_base_url`), returning `AudioTranscriptionResponse`
  (`text`, `language`, `duration`, `segments`, `provider`, `model`,
  `request_id`). A `202` pending answer raises `TranscriptionPendingError`.
  New exports: `AudioTranscriptionResponse`, `TranscriptionSegment`,
  `TranscriptionResponseFormat`, `TranscriptionPendingError`.
- `SpeechSynthesizeResult` gains `words` (`List[SpeechWordTiming]`:
  `start_ms`, `end_ms`, `char_start`, `char_end` in the text as sent; no word
  text) and `timing` (`SpeechTimingProvenance`: `source` `engine` or `aligned`,
  the aligner `model`, a `confidence`) for read-along. Both default to `None`,
  so results from older platforms still parse. New exports: `SpeechWordTiming`,
  `SpeechTimingProvenance`.

## 2.2.0

### Added

- Typed `speech:synthesize` shapes: `SPEECH_SYNTHESIZE`, `SpeechSynthesizeInput`,
  `SpeechSynthesizeResult`, `SpeechWarning`, `SpeechEngine`, `SpeechPriority`.
  No new endpoint: run it with `client.capabilities.run(SPEECH_SYNTHESIZE, ...)`
  and serialize the input with `model_dump(by_alias=True, exclude_none=True)`.
  The capability is flag-gated on the platform and ships as draft.
- `client.capabilities.cancel(run_id)` for the existing
  `POST /v1/capabilities/capability-runs/:runId/cancel`. It marks the run and
  cancels its workflow run best-effort; stopping work already on a worker is a
  platform follow-up.
- `client.artifacts.download(artifact_id)` returning the artifact's bytes.
  Credentials go to the gateway only: an absolute URL on another origin, and any
  redirect off the gateway, is fetched without `Authorization` or `X-API-Key`.

## 2.1.1

### Fixed

- Runtime dependencies are compatible ranges instead of exact pins:
  `httpx>=0.25,<1`, `pydantic>=2.5,<3`, `python-dotenv>=1.0,<2`. They were
  `httpx==0.25.2`, `pydantic==2.5.0` and `python-dotenv==1.0.0`. Because
  `setup.py` installs `requirements.txt` as `install_requires`, the pins made the
  SDK impossible to install beside any application that needs a newer patch
  release, for example `httpx>=0.27`.

## 2.1.0

### Added

- `client.embed()` and `client.rerank()` for model-router's `POST /v1/embeddings`
  and `POST /v1/rerank`, with `whizai` provenance (`embedding_space`) and the
  `inference_base_url` option they require (#4).
- `rerank(..., fallback="original-order", timeout=...)` degradation mode.
- `assert_same_embedding_space()`, `embedding_space_of()`, `EmbeddingSpaceError`.
