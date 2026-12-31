"""
Whizurai Python SDK Client

Capability-first async client for the Whizurai Platform. The client exposes
resources — ``capabilities``, ``runs``, ``artifacts``, ``outcomes``, ``automations``,
``files``, ``speech`` — mirroring the platform's public REST surface (``/v1/capabilities/:id/execute``,
``/v1/workflow-runs``, ``/v1/artifacts``, ``/v1/outcomes``, ``/v1/automations``,
``/v1/files``, ``/v1/speech/references``). ``triggers`` is deprecated: the platform removed ``/v1/triggers``.
"""

import asyncio
import json
import logging
import uuid
import warnings
from typing import Any, AsyncIterator, Dict, List, Literal, Optional, Union
from urllib.parse import quote, urljoin, urlsplit

import httpx
from httpx import ConnectError, HTTPError, TimeoutException

from .types import (
    TERMINAL_OUTCOME_OPERATION_STATUSES,
    TERMINAL_OUTCOME_RUN_STATUSES,
    TERMINAL_RUN_STATUSES,
    APIError,
    Artifact,
    AudioEventsResponse,
    AudioTranscriptionResponse,
    AuthenticationError,
    Capability,
    ClientConfig,
    DescribeImageResponse,
    DryRunResult,
    EmbeddingsResponse,
    ExecuteCapabilityResponse,
    GenerateTextResponse,
    HealthResponse,
    ListArtifactsResponse,
    ListCapabilitiesResponse,
    ListRunsResponse,
    ListTriggersResponse,
    ModelCatalog,
    NetworkError,
    NotFoundError,
    OutcomeDetail,
    OutcomeDraft,
    OutcomeDraftList,
    OutcomeDraftValidation,
    OutcomeExecutionPolicy,
    OutcomeList,
    OutcomeOperation,
    OutcomeRun,
    OutcomeRunEvent,
    OutcomeRunHandle,
    OutcomeRunQuote,
    OutcomeRunResult,
    OutcomeVersionSummary,
    PrivateStoragePolicy,
    ProviderCatalog,
    PublishedOutcomeVersion,
    RateLimitError,
    RerankResponse,
    RerankResult,
    Run,
    RunLogEntry,
    SavedOutcomeResult,
    SpeechReference,
    StatusResponse,
    StoredFile,
    TimeoutError,
    TranscriptionPendingError,
    Trigger,
    ValidationError,
    VideoRouteTable,
    WhizuraiError,
)

logger = logging.getLogger(__name__)

SDK_VERSION = "2.33.0"


class WhizuraiClient:
    """
    Capability-first async client for the Whizurai Platform.

    Features:
    - Async/await support for all operations
    - Automatic retry with exponential backoff for transient failures
    - Typed error hierarchy (Authentication/NotFound/Validation/RateLimit/...)
    - Context manager support for resource cleanup
    """

    def __init__(self, config: ClientConfig):
        self.config = config
        self.base_url = config.base_url.rstrip("/")
        self.api_key = config.api_key
        self.timeout = config.timeout
        self.max_retries = config.max_retries
        self.retry_delay = config.retry_delay
        self.inference_base_url = (
            config.inference_base_url.rstrip("/") if config.inference_base_url else None
        )

        # The gateway accepts either header; send both so the same client works
        # for API-key auth regardless of which the deployment prefers.
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            headers={
                "X-API-Key": self.api_key,
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": f"whizurai-sdk-python/{SDK_VERSION}",
                "Accept": "application/json",
            },
        )

        # Resource accessors.
        self.capabilities = CapabilitiesResource(self)
        self.runs = RunsResource(self)
        self.artifacts = ArtifactsResource(self)
        self.triggers = TriggersResource(self)
        self.outcomes = OutcomesResource(self)
        self.automations = AutomationsResource(self)
        self.files = FilesResource(self)
        self.speech = SpeechResource(self)

        logger.info("Initialized Whizurai client for %s", self.base_url)

    # typing.Self needs typing_extensions on 3.8; the concrete name is accurate here.
    async def __aenter__(self) -> "WhizuraiClient":  # noqa: PYI034
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self.client.aclose()
        logger.debug("Client closed")

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        files: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        retries: Optional[int] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        """
        Make an HTTP request with retry logic and typed error handling.

        Returns the decoded JSON body (dict or list).
        """
        if retries is None:
            retries = self.max_retries

        last_exception: Optional[Exception] = None

        for attempt in range(retries + 1):
            try:
                response = await self.client.request(
                    method=method,
                    url=endpoint,
                    json=data,
                    files=files,
                    params={k: v for k, v in (params or {}).items() if v is not None}
                    or None,
                    headers=headers,
                    timeout=timeout if timeout is not None else self.timeout,
                )

                if 200 <= response.status_code < 300:
                    if not response.content:
                        return {}
                    return response.json()

                error_data = self._safe_json(response)
                message = self._error_message(error_data, response.reason_phrase)

                if response.status_code in (401, 403):
                    raise AuthenticationError(
                        message or "Authentication failed - check your API key"
                    )
                if response.status_code == 404:
                    raise NotFoundError(message or "Resource not found")
                if response.status_code == 429:
                    retry_after = response.headers.get("Retry-After", "60")
                    raise RateLimitError(
                        f"Rate limit exceeded. Retry after {retry_after} seconds"
                    )
                if response.status_code in (400, 422):
                    raise ValidationError(
                        f"Validation error: {message or 'invalid request data'}",
                        status_code=response.status_code,
                        response=error_data if isinstance(error_data, dict) else None,
                    )
                if 400 <= response.status_code < 500:
                    raise APIError(
                        f"Client error {response.status_code}: {message}",
                        status_code=response.status_code,
                        response=error_data,
                    )
                # 5xx — retry with backoff.
                if attempt < retries:
                    logger.warning(
                        "Server error %s, retrying in %ss...",
                        response.status_code,
                        self.retry_delay,
                    )
                    await asyncio.sleep(self.retry_delay * (2**attempt))
                    continue
                raise APIError(
                    f"Server error {response.status_code}: {message}",
                    status_code=response.status_code,
                    response=error_data,
                )

            except TimeoutException as e:
                last_exception = TimeoutError(f"Request timeout: {e}")
            except ConnectError as e:
                last_exception = NetworkError(f"Connection error: {e}")
            except (
                AuthenticationError,
                NotFoundError,
                RateLimitError,
                ValidationError,
                APIError,
            ):
                # Already-typed, non-retryable errors propagate immediately.
                raise
            except HTTPError as e:
                last_exception = APIError(f"HTTP error: {e}")
            except Exception as e:  # noqa: BLE001 - normalize anything unexpected
                last_exception = WhizuraiError(f"Unexpected error: {e}")

            if attempt < retries:
                logger.warning("Request failed, retrying in %ss...", self.retry_delay)
                await asyncio.sleep(self.retry_delay * (2**attempt))
                continue
            raise last_exception

        raise last_exception or WhizuraiError("Request failed after all retries")

    @staticmethod
    def _safe_json(response: httpx.Response) -> Dict[str, Any]:
        try:
            return response.json() if response.content else {}
        except Exception:  # noqa: BLE001
            return {}

    @staticmethod
    def _error_message(error_data: Any, fallback: str) -> str:
        """Server message from any platform error body.

        Handles ``{"error": {"code", "message"}}``, ``{"error": "...", "message"}``,
        ``{"message"}`` and FastAPI's ``{"detail": "..."}``,
        ``{"detail": {"error", "message"}}`` and ``{"detail": [{"loc", "msg"}]}``.
        """
        if isinstance(error_data, str):
            return error_data or fallback
        if not isinstance(error_data, dict):
            return fallback
        error = error_data.get("error")
        if isinstance(error, dict) and error.get("message"):
            return error["message"]
        if error_data.get("message"):
            return error_data["message"]
        detail = error_data.get("detail")
        if isinstance(detail, str) and detail:
            return detail
        if isinstance(detail, dict):
            nested = detail.get("error")
            if detail.get("message"):
                return detail["message"]
            if isinstance(nested, dict) and nested.get("message"):
                return nested["message"]
            if isinstance(nested, str) and nested:
                return nested
        if isinstance(detail, list):
            parts = []
            for item in detail:
                if isinstance(item, dict) and (item.get("msg") or item.get("message")):
                    loc = item.get("loc")
                    msg = item.get("msg") or item.get("message")
                    parts.append(f"{'.'.join(str(x) for x in loc)}: {msg}" if loc else msg)
            if parts:
                return "; ".join(parts)
        if isinstance(error, str) and error:
            return error
        return fallback

    # ─── Direct inference: embeddings + rerank ─────────────────────────────

    def _inference_url(self, path: str) -> str:
        """Absolute model-router URL; embed/rerank are not served by the gateway."""
        if not self.inference_base_url:
            raise WhizuraiError(
                "embed()/rerank()/transcribe() require inference_base_url (the model-router "
                "URL, e.g. 'https://model-router.staging.whizur.ai'; env WHIZAI_INFERENCE_URL "
                "with create_client_from_env). The gateway base_url does not serve "
                "/v1/embeddings, /v1/rerank or /v1/audio/transcriptions."
            )
        return f"{self.inference_base_url}{path}"

    async def _inference_request(self, path: str, body: Dict[str, Any], **kwargs: Any) -> Any:
        """POST to model-router. 401/403/404 there usually mean a wrong host."""
        url = self._inference_url(path)
        try:
            return await self._make_request("POST", url, data=body, **kwargs)
        except (AuthenticationError, NotFoundError) as exc:
            raise type(exc)(
                f"{exc} (check inference_base_url: {self.inference_base_url})"
            ) from exc

    @staticmethod
    def _require_model(model: Any, method: str) -> str:
        if not isinstance(model, str) or not model.strip():
            raise ValidationError(
                f"{method} requires an explicit model (e.g. 'embedding-qwen3-0.6b-v1'). "
                "There is no default: the vector space must be a deliberate choice."
            )
        return model

    async def embed(
        self,
        model: str,
        input: Union[str, List[str]],
        input_type: Optional[str] = None,
        instruction: Optional[str] = None,
    ) -> EmbeddingsResponse:
        """Embed text (``POST /v1/embeddings``).

        ``model`` is required — there is no default, because the model fixes
        the vector space. ``input_type`` is ``"query"`` or ``"document"``
        (server default ``"document"``) — retrieval queries MUST pass
        ``"query"``: Qwen3-Embedding applies its instruction only to queries.
        Served by model-router: requires ``inference_base_url``. The response carries
        ``whizai.embedding_space``; never compare vectors across spaces (see
        :func:`assert_same_embedding_space`).
        """
        body: Dict[str, Any] = {
            "model": self._require_model(model, "embed()"),
            "input": input,
        }
        if input_type:
            body["input_type"] = input_type
        if instruction:
            body["instruction"] = instruction
        data = await self._inference_request("/v1/embeddings", body)
        return EmbeddingsResponse(**data)

    async def rerank(
        self,
        model: str,
        query: str,
        documents: List[str],
        top_n: Optional[int] = None,
        instruction: Optional[str] = None,
        fallback: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> RerankResponse:
        """Rerank ``documents`` against ``query`` (``POST /v1/rerank``).

        With ``fallback="original-order"`` this never raises on timeout,
        network error, 408, 429 or 5xx: it returns ``degraded=True`` with the
        documents in their original order (``relevance_score=None``,
        truncated to ``top_n``) and makes a single attempt (no retries) so
        ``timeout`` (seconds) bounds the call. Other 4xx errors always raise
        (401/403/404 messages name ``inference_base_url``).

        Served by model-router: requires ``inference_base_url``.
        """
        if fallback not in (None, "original-order"):
            raise ValueError("fallback must be None or 'original-order'")
        body: Dict[str, Any] = {
            "model": self._require_model(model, "rerank()"),
            "query": query,
            "documents": documents,
        }
        if top_n is not None:
            body["top_n"] = top_n
        if instruction:
            body["instruction"] = instruction

        # A missing inference_base_url is a config bug: raise even in fallback mode.
        self._inference_url("/v1/rerank")
        try:
            data = await self._inference_request(
                "/v1/rerank",
                body,
                timeout=timeout,
                retries=0 if fallback else None,
            )
        except WhizuraiError as exc:
            reason = _rerank_degrade_reason(exc) if fallback else None
            if reason is None:
                raise
            n = len(documents or [])
            if top_n is not None and top_n >= 0:
                n = min(n, top_n)
            logger.warning("rerank degraded to original order: %s (%s)", reason, exc)
            return RerankResponse(
                model=model,
                results=[RerankResult(index=i, relevance_score=None) for i in range(n)],
                degraded=True,
                reason=reason,
                error=exc,
            )
        return RerankResponse(**data)

    async def transcribe(
        self,
        *,
        file_url: Optional[str] = None,
        file: Optional[str] = None,
        artifact_id: Optional[str] = None,
        model: Optional[str] = None,
        language: Optional[str] = None,
        prompt: Optional[str] = None,
        response_format: Optional[str] = None,
        temperature: Optional[float] = None,
        timestamp_granularities: Optional[List[str]] = None,
        provider: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        execution_policy: Optional[str] = None,
        priority: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> AudioTranscriptionResponse:
        """Transcribe audio (``POST /v1/audio/transcriptions`` on model-router).

        Exactly one of ``file_url``, ``file`` (base64) or ``artifact_id``.
        ``execution_policy`` and ``priority`` are sent as ``x-execution-policy``
        and ``x-priority``; ``timeout`` (seconds) bounds the call and is sent as
        ``x-request-timeout-ms`` so the router drops the job when you stop
        waiting. Attribution is the response's ``provider`` and ``model``.

        A ``202`` (only with ``metadata={"idempotencyKey": ...}``) raises
        :class:`TranscriptionPendingError`; re-send the same request to re-attach.

        Served by model-router: requires ``inference_base_url``.
        """
        sources = [
            name
            for name, value in (("file_url", file_url), ("file", file), ("artifact_id", artifact_id))
            if isinstance(value, str) and value
        ]
        if len(sources) != 1:
            raise ValidationError(
                "transcribe() requires exactly one of file_url, file (base64) or artifact_id"
                + (f" (got {', '.join(sources)})." if sources else ".")
            )
        body: Dict[str, Any] = {}
        if file_url:
            body["file_url"] = file_url
        if file:
            body["file"] = file
        if artifact_id:
            body["artifact_id"] = artifact_id
        optional = {
            "model": model,
            "language": language,
            "prompt": prompt,
            "response_format": response_format,
            "temperature": temperature,
            "timestamp_granularities": timestamp_granularities,
            "provider": provider,
            "metadata": metadata,
        }
        body.update({k: v for k, v in optional.items() if v is not None})

        headers: Dict[str, str] = {}
        if execution_policy:
            headers["x-execution-policy"] = execution_policy
        if priority:
            headers["x-priority"] = priority
        if timeout is not None:
            headers["x-request-timeout-ms"] = str(int(timeout * 1000))

        data = await self._inference_request(
            "/v1/audio/transcriptions",
            body,
            headers=headers or None,
            timeout=timeout,
        )
        if isinstance(data, dict) and "text" not in data and "jobId" in data:
            raise TranscriptionPendingError(data.get("jobId"), data.get("state"))
        return AudioTranscriptionResponse(**data)

    async def detect_audio_events(self, file: str, *, timeout: Optional[float] = None) -> AudioEventsResponse:
        """When the audience laughed in one recording (``POST /v1/audio/events``).

        ``file`` is base64 audio (or a ``data:`` URL). Synchronous: allow a few
        minutes per hour of audio with ``timeout`` (seconds). An outage raises,
        so an empty ``events`` means no laughs were heard.

        Served by model-router: requires ``inference_base_url``.
        """
        if not isinstance(file, str) or not file:
            raise ValidationError("detect_audio_events() requires file (base64 audio)")
        body: Dict[str, Any] = {"file": file}
        if timeout is not None:
            body["metadata"] = {"timeoutMs": int(timeout * 1000)}
        return AudioEventsResponse(**await self._inference_request("/v1/audio/events", body, timeout=timeout))

    # ─── Gateway inference (POST /v1/generate/text, /v1/images/describe) ────

    async def generate_text(
        self,
        prompt: str,
        *,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        system_prompt: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
        response_format: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> GenerateTextResponse:
        """Generate text through the gateway (``POST /v1/generate/text`` at ``base_url``).

        The gateway takes the app from the key and leases the work on the fleet
        under that app's policy, so declare ``metadata={"priority": ...}``
        (``interactive`` only where a person waits and the policy grants it).
        Omitted ``model`` is ``chat``, fleet-required. ``timeout`` (seconds)
        bounds this HTTP call only. Sent once: a fleet inference is never
        retried by the client. The served model is the response's ``model``.
        Pass ``response_format={"type": "json_object"}`` when the answer is parsed.
        """
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValidationError("generate_text() requires a non-empty prompt.")
        body: Dict[str, Any] = {"prompt": prompt}
        optional = {
            "model": model,
            "provider": provider,
            "maxTokens": max_tokens,
            "temperature": temperature,
            "systemPrompt": system_prompt,
            "reasoningEffort": reasoning_effort,
            "responseFormat": response_format,
            "metadata": metadata,
        }
        body.update({k: v for k, v in optional.items() if v is not None})
        data = await self._make_request(
            "POST", "/v1/generate/text", data=body, retries=0, timeout=timeout
        )
        return GenerateTextResponse(**data)

    async def describe_image(
        self,
        *,
        image: Optional[str] = None,
        image_url: Optional[str] = None,
        prompt: Optional[str] = None,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        detail: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        request_id: Optional[str] = None,
        response_format: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> DescribeImageResponse:
        """Describe an image through the gateway (``POST /v1/images/describe`` at ``base_url``).

        Exactly one of ``image`` (base64) or ``image_url``. Synchronous and
        byte-exact, unlike the ``image:describe`` capability. ``model`` names an
        exact model routed to whichever fleet worker holds it; omitted, the
        ``vision`` alias runs. Declare ``metadata={"priority": ...}``. Local
        vision models can be slow: set ``timeout`` (seconds) above
        ``metadata["timeoutMs"]``. Sent once, never retried by the client.
        Pass ``response_format={"type": "json_object"}`` when the answer is parsed.
        """
        has_image = isinstance(image, str) and bool(image)
        has_url = isinstance(image_url, str) and bool(image_url)
        if has_image == has_url:
            raise ValidationError(
                "describe_image() requires exactly one of image (base64) or image_url."
            )
        body: Dict[str, Any] = {}
        optional = {
            "image": image,
            "imageUrl": image_url,
            "prompt": prompt,
            "model": model,
            "provider": provider,
            "detail": detail,
            "maxTokens": max_tokens,
            "temperature": temperature,
            "requestId": request_id,
            "responseFormat": response_format,
            "metadata": metadata,
        }
        body.update({k: v for k, v in optional.items() if v is not None})
        data = await self._make_request(
            "POST", "/v1/images/describe", data=body, retries=0, timeout=timeout
        )
        return DescribeImageResponse(**data)

    # ─── Health / status ────────────────────────────────────────────────────

    async def health_check(self) -> HealthResponse:
        """Unauthenticated gateway health check (``GET /health``)."""
        data = await self._make_request("GET", "/health")
        return HealthResponse(**data)

    async def get_status(self) -> StatusResponse:
        """Lightweight platform status (``GET /v1/status``)."""
        data = await self._make_request("GET", "/v1/status")
        return StatusResponse(**data)

    async def get_video_routes(self) -> VideoRouteTable:
        """The video route table (``GET /v1/model-router/video-routes``).

        Which video models a requirements-routed shot can land on, per route
        tier, and whether the router picks each automatically or only when
        named. Apps that price video check their price list against it.
        """
        data = await self._make_request("GET", "/v1/model-router/video-routes")
        return VideoRouteTable.model_validate(data)

    async def get_model_catalog(self, operation: Optional[str] = None) -> ModelCatalog:
        """The model catalogue (``GET /v1/model-router/catalog``).

        Every model a caller may pass as ``model``, per operation
        (``image_generate``, ``image_edit``, ``text``), with the operation's default and
        a dated provider price. Pass ``operation`` for one operation only; the
        platform answers 400 for an unknown one.
        """
        params = {"operation": operation} if operation else None
        data = await self._make_request("GET", "/v1/model-router/catalog", params=params)
        return ModelCatalog.model_validate(data)

    async def get_provider_catalog(
        self,
        use_case: Optional[str] = None,
        host: Optional[str] = None,
        status: Optional[str] = None,
    ) -> ProviderCatalog:
        """The provider catalogue (``GET /v1/model-router/provider-catalog``).

        Every kie.ai and Wivy model WhizAI synced from the providers' own
        lists, with its use cases, status, input fields per mode and published
        prices. Filter by ``use_case`` (``talking-picture``, ``image-to-video``,
        ``text-to-video``, ``text-to-image``, ``image-edit``), ``host``
        (``kieai``, ``wivy``) and ``status``. Without ``status``, only runnable
        models (``candidate``, ``validated``) are listed. The platform answers
        400 for an unknown use case and 503 ``CATALOG_UNAVAILABLE`` when it
        cannot read the catalogue.
        """
        params = {
            key: value
            for key, value in (("useCase", use_case), ("host", host), ("status", status))
            if value
        }
        data = await self._make_request(
            "GET", "/v1/model-router/provider-catalog", params=params or None
        )
        return ProviderCatalog.model_validate(data)

    async def ping(self) -> bool:
        """Return ``True`` if the platform is reachable."""
        try:
            await self.health_check()
            return True
        except Exception:  # noqa: BLE001
            return False


def _rerank_degrade_reason(exc: Exception) -> Optional[str]:
    """Reason string if a rerank failure may degrade, else ``None`` (raise)."""
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, NetworkError):
        return "network_error"
    if isinstance(exc, RateLimitError):
        return "http_429"
    if isinstance(exc, APIError):
        status = exc.status_code
        if status is None:
            return "network_error"
        if status >= 500 or status == 408:
            return f"http_{status}"
    # ValidationError / AuthenticationError / NotFoundError / other 4xx: caller bugs.
    return None


class CapabilitiesResource:
    """List, inspect, dry-run, and execute capabilities."""

    def __init__(self, client: WhizuraiClient):
        self._client = client

    async def list(
        self,
        status: Optional[str] = None,
        category: Optional[str] = None,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> ListCapabilitiesResponse:
        """List capabilities, optionally filtered."""
        params = {
            "status": status,
            "category": category,
            "search": search,
            "limit": limit,
            "cursor": cursor,
        }
        data = await self._client._make_request("GET", "/v1/capabilities", params=params)
        return ListCapabilitiesResponse(**data)

    async def get(self, id_or_slug: str) -> Capability:
        """Fetch a single capability by id or slug."""
        data = await self._client._make_request(
            "GET", f"/v1/capabilities/{id_or_slug}"
        )
        if isinstance(data, dict) and "capability" in data:
            data = data["capability"]
        return Capability(**data)

    async def run(
        self,
        id_or_slug: str,
        input: Dict[str, Any],
        idempotency_key: Optional[str] = None,
        webhook_url: Optional[str] = None,
        routing: Optional[Dict[str, str]] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> Run:
        """Execute a capability and return the created run."""
        body: Dict[str, Any] = {"input": input}
        if idempotency_key:
            body["idempotencyKey"] = idempotency_key
        if webhook_url:
            body["webhookUrl"] = webhook_url
        if routing:
            body["routing"] = routing
        if metadata:
            body["metadata"] = metadata

        headers = (
            {"x-idempotency-key": idempotency_key} if idempotency_key else None
        )
        data = await self._client._make_request(
            "POST",
            f"/v1/capabilities/{id_or_slug}/execute",
            data=body,
            headers=headers,
        )
        return ExecuteCapabilityResponse(**data).run

    async def get_run(self, run_id: str) -> Run:
        """Fetch a capability run by the id :meth:`run` returned.

        Calls ``GET /v1/capabilities/capability-runs/:runId``. Poll this for the
        run's status and ``result``. ``client.runs.get`` reads WORKFLOW runs and
        answers 404 for a capability-run id; the underlying workflow run's id,
        when one exists, is this run's ``workflowRunId``.
        """
        data = await self._client._make_request(
            "GET", f"/v1/capabilities/capability-runs/{quote(run_id, safe='')}"
        )
        if isinstance(data, dict) and isinstance(data.get("run"), dict):
            data = data["run"]
        return Run(**data)

    async def run_events(
        self,
        run_id: str,
        after: Optional[int] = None,
        max_reconnects: int = 5,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Follow a capability run's live events (Server-Sent Events).

        Calls ``GET /v1/capabilities/capability-runs/:runId/events`` and yields,
        in order, ``{"type": "chunk", "seq": n, "chunks": [...]}`` for everything
        the worker streams (for a live native coding turn: ``coding_progress`` and
        ``coding_file`` chunks), then one ``{"type": "end", "status": ...}``. A
        dropped connection resumes after the last ``seq`` received
        (``Last-Event-ID``), so no chunk is delivered twice or skipped. 4xx
        refusals are not retried. Matches sdk-js ``capabilities.runEvents``.
        """
        last = -1 if after is None else int(after)
        failures = 0
        path = f"/v1/capabilities/capability-runs/{quote(run_id, safe='')}/events"
        while True:
            ended = False
            try:
                headers = {"Accept": "text/event-stream"}
                params: Dict[str, Any] = {}
                if last >= 0:
                    headers["Last-Event-ID"] = str(last)
                    params["after"] = last
                async with self._client.client.stream(
                    "GET", path, headers=headers, params=params or None,
                    timeout=httpx.Timeout(None, connect=10.0),
                ) as response:
                    if response.status_code in (401, 403):
                        raise AuthenticationError("Authentication failed - check your API key")
                    if response.status_code == 404:
                        raise NotFoundError("Resource not found")
                    if 400 <= response.status_code < 500 and response.status_code not in (408, 429):
                        raise ValidationError(f"Run events refused (HTTP {response.status_code})")
                    if response.status_code >= 300:
                        raise APIError(f"Run events failed (HTTP {response.status_code})", response.status_code)
                    event, data = "", []
                    async for line in response.aiter_lines():
                        if line == "":
                            if data:
                                body = json.loads("\n".join(data))
                                if event == "chunk":
                                    seq = int(body["seq"])
                                    if seq > last:
                                        last = seq
                                        failures = 0
                                        yield {"type": "chunk", "seq": seq, "chunks": list(body.get("chunks") or [])}
                                elif event == "end":
                                    ended = True
                                    yield {"type": "end", "status": str(body.get("status"))}
                                    return
                            event, data = "", []
                            continue
                        if line.startswith(":"):
                            continue
                        field, _, value = line.partition(":")
                        if value.startswith(" "):
                            value = value[1:]
                        if field == "event":
                            event = value
                        elif field == "data":
                            data.append(value)
            except (AuthenticationError, NotFoundError, ValidationError):
                raise
            except (httpx.HTTPError, APIError) as error:
                failures += 1
                if failures > max_reconnects:
                    raise NetworkError(f"Run event stream failed: {error}") from error
                await asyncio.sleep(min(0.5 * 2 ** (failures - 1), 8.0))
                continue
            if ended:
                return
            failures += 1
            if failures > max_reconnects:
                raise NetworkError("Run event stream closed before the run ended")
            await asyncio.sleep(min(0.5 * 2 ** (failures - 1), 8.0))

    async def cancel(self, run_id: str) -> Run:
        """Cancel a capability run.

        Calls ``POST /v1/capabilities/capability-runs/:runId/cancel``; idempotent
        for an already-cancelled run. ``run_id`` is the id returned by
        :meth:`run`. This marks the run and cancels its workflow run
        best-effort; it does not yet stop work already handed to a worker
        (platform follow-up).
        """
        data = await self._client._make_request(
            "POST", f"/v1/capabilities/capability-runs/{run_id}/cancel"
        )
        return Run(**data)

    async def dry_run(
        self, id_or_slug: str, input: Optional[Dict[str, Any]] = None
    ) -> DryRunResult:
        """Validate inputs and estimate cost without executing."""
        data = await self._client._make_request(
            "POST",
            f"/v1/capabilities/{id_or_slug}/dry-run",
            data={"input": input or {}},
        )
        valid = data.get("valid")
        if not isinstance(valid, bool):
            errors = data.get("errors") or []
            data["valid"] = data.get("status") == "valid" or (
                len(errors) == 0 and data.get("status") != "error"
            )
        return DryRunResult(**data)


class RunsResource:
    """Track capability runs, stream logs/artifacts, and poll to completion."""

    def __init__(self, client: WhizuraiClient):
        self._client = client

    async def get(self, run_id: str) -> Run:
        """Fetch a single run by id."""
        data = await self._client._make_request(
            "GET", f"/v1/workflow-runs/{run_id}"
        )
        return Run(**data)

    async def list(
        self,
        capability_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        capability_slug: Optional[str] = None,
    ) -> ListRunsResponse:
        """List runs, optionally filtered by capability/status."""
        params = {
            "capabilityId": capability_id,
            "capabilitySlug": capability_slug,
            "status": status,
            "limit": limit,
            "cursor": cursor,
        }
        data = await self._client._make_request(
            "GET", "/v1/workflow-runs", params=params
        )
        return ListRunsResponse(**data)

    async def logs(self, run_id: str) -> List[RunLogEntry]:
        """Structured logs for a run."""
        data = await self._client._make_request(
            "GET", f"/v1/workflow-runs/{run_id}/logs"
        )
        raw = data if isinstance(data, list) else data.get("logs", [])
        return [RunLogEntry(**entry) for entry in raw]

    async def artifacts(self, run_id: str) -> List[Artifact]:
        """Artifacts produced by a run."""
        data = await self._client._make_request(
            "GET", f"/v1/workflow-runs/{run_id}/artifacts", params={"grouped": "1"}
        )
        if isinstance(data, list):
            raw = data
        else:
            raw = data.get("artifacts")
            if raw is None:
                raw = [*data.get("outputs", []), *data.get("inputs", [])]
        return [Artifact(**a) for a in raw]

    async def poll_until_done(
        self,
        run_id: str,
        interval: float = 2.0,
        timeout: float = 600.0,
    ) -> Run:
        """Poll a run until it reaches a terminal status or ``timeout`` elapses."""
        loop = asyncio.get_event_loop()
        start = loop.time()
        while True:
            run = await self.get(run_id)
            if run.status in TERMINAL_RUN_STATUSES:
                return run
            if loop.time() - start >= timeout:
                raise TimeoutError(
                    f"Run {run_id} did not complete within {timeout}s"
                )
            await asyncio.sleep(interval)


class ArtifactsResource:
    """List and fetch artifacts produced by runs."""

    def __init__(self, client: WhizuraiClient):
        self._client = client

    async def list(
        self,
        run_id: Optional[str] = None,
        type: Optional[str] = None,
        query: Optional[str] = None,
        limit: Optional[int] = None,
        offset: Optional[int] = None,
    ) -> ListArtifactsResponse:
        """List artifacts, optionally scoped to a run/type/query."""
        params = {
            "runId": run_id,
            "type": type,
            "query": query,
            "limit": limit,
            "offset": offset,
        }
        data = await self._client._make_request("GET", "/v1/artifacts", params=params)
        if isinstance(data, dict) and data.get("total") is None:
            data["total"] = data.get("count")
        return ListArtifactsResponse(**data)

    async def get(self, artifact_id: str) -> Artifact:
        """Fetch a single artifact by id."""
        data = await self._client._make_request(
            "GET", f"/v1/artifacts/{artifact_id}"
        )
        return Artifact(**data)

    async def download(self, artifact_id: str) -> bytes:
        """Download an artifact's bytes via its resolved URL.

        Credentials go to the gateway only. A relative URL, or an absolute URL on
        the gateway's own origin, is fetched with the authenticated client. An
        absolute URL on any other origin (object storage, a CDN) is fetched with
        a bare client that sends no ``Authorization`` or ``X-API-Key``: the URL is
        itself the bearer capability. A redirect off the gateway is followed
        without credentials too.
        """
        artifact = await self.get(artifact_id)
        url = artifact.url or (artifact.metadata or {}).get("url")
        if not url:
            raise WhizuraiError(f"Artifact {artifact_id} has no downloadable URL")
        return await self._fetch_bytes(url)

    async def _fetch_bytes(self, url: str) -> bytes:
        client = self._client
        gateway = urlsplit(client.base_url)
        for _ in range(6):
            target = urlsplit(url)
            same_origin = not target.netloc or (
                (target.scheme, target.netloc) == (gateway.scheme, gateway.netloc)
            )
            if same_origin:
                response = await client.client.get(
                    url, follow_redirects=False, timeout=client.timeout
                )
            else:
                async with httpx.AsyncClient(timeout=client.timeout) as bare:
                    response = await bare.get(url, follow_redirects=False)
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("location")
                if not location:
                    raise APIError(
                        "Artifact download redirect had no Location",
                        status_code=response.status_code,
                    )
                url = urljoin(f"{client.base_url}/", urljoin(url, location))
                continue
            if 200 <= response.status_code < 300:
                return response.content
            if response.status_code in (401, 403):
                raise AuthenticationError("Artifact download was refused")
            if response.status_code == 404:
                raise NotFoundError("Artifact content not found")
            raise APIError(
                f"Artifact download failed with {response.status_code}",
                status_code=response.status_code,
            )
        raise APIError("Artifact download followed too many redirects")


class TriggersResource:
    """Manage event-driven triggers that execute capabilities.

    .. deprecated:: 2.19.0
        The platform removed ``/v1/triggers`` (whizai-platform #1205), so every call
        answers 404. Use ``client.automations``. Removed in the next major version.
    """

    def __init__(self, client: WhizuraiClient):
        self._client = client

    @staticmethod
    def _deprecated() -> None:
        warnings.warn(
            "client.triggers is deprecated: the platform removed /v1/triggers. "
            "Use client.automations.",
            DeprecationWarning,
            stacklevel=3,
        )

    async def list(
        self, app_id: Optional[str] = None, enabled: Optional[bool] = None
    ) -> ListTriggersResponse:
        """List triggers, optionally filtered by app/enabled state."""
        self._deprecated()
        params: Dict[str, Any] = {"appId": app_id}
        if enabled is not None:
            params["enabled"] = "true" if enabled else "false"
        data = await self._client._make_request("GET", "/v1/triggers", params=params)
        return ListTriggersResponse(**data)

    async def get(self, trigger_id: str) -> Trigger:
        """Fetch a single trigger by id."""
        self._deprecated()
        data = await self._client._make_request("GET", f"/v1/triggers/{trigger_id}")
        return Trigger(**data)

    async def create(
        self,
        name: str,
        event_type: str,
        action_type: str,
        action_config: Dict[str, Any],
        filters: Optional[Dict[str, Any]] = None,
        enabled: bool = True,
        description: Optional[str] = None,
    ) -> Trigger:
        """Create a new trigger."""
        self._deprecated()
        body: Dict[str, Any] = {
            "name": name,
            "eventType": event_type,
            "actionType": action_type,
            "actionConfig": action_config,
            "enabled": enabled,
        }
        if filters is not None:
            body["filters"] = filters
        if description is not None:
            body["description"] = description
        data = await self._client._make_request("POST", "/v1/triggers", data=body)
        return Trigger(**data)

    async def update(self, trigger_id: str, **changes: Any) -> Trigger:
        """Update an existing trigger (partial). Accepts snake_case kwargs."""
        self._deprecated()
        alias = {
            "event_type": "eventType",
            "action_type": "actionType",
            "action_config": "actionConfig",
        }
        body = {alias.get(k, k): v for k, v in changes.items() if v is not None}
        data = await self._client._make_request(
            "PUT", f"/v1/triggers/{trigger_id}", data=body
        )
        return Trigger(**data)

    async def delete(self, trigger_id: str) -> None:
        """Delete a trigger."""
        self._deprecated()
        await self._client._make_request("DELETE", f"/v1/triggers/{trigger_id}")

    async def test(
        self, trigger_id: str, payload: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Fire a trigger against a sample event payload to validate it."""
        self._deprecated()
        return await self._client._make_request(
            "POST", f"/v1/triggers/{trigger_id}/test", data=payload or {}
        )


def create_client(config: ClientConfig) -> WhizuraiClient:
    """Create a new Whizurai client from an explicit config."""
    return WhizuraiClient(config)


def create_client_from_env() -> WhizuraiClient:
    """
    Create a client using environment variables.

    Reads ``WHIZURAI_API_KEY`` (required), ``WHIZURAI_BASE_URL`` (optional) and
    ``WHIZAI_INFERENCE_URL`` (optional; model-router URL for embed/rerank).
    """
    import os

    from dotenv import load_dotenv

    load_dotenv()

    api_key = os.getenv("WHIZURAI_API_KEY")
    if not api_key:
        raise ValueError("WHIZURAI_API_KEY environment variable is required")

    base_url = os.getenv("WHIZURAI_BASE_URL", "https://api.whizur.ai")
    inference_base_url = os.getenv("WHIZAI_INFERENCE_URL") or None
    return create_client(
        ClientConfig(api_key=api_key, base_url=base_url, inference_base_url=inference_base_url)
    )


class FilesResource:
    """Upload the files a run takes and download files by id."""

    def __init__(self, client: WhizuraiClient):
        self._client = client

    async def upload(self, data: bytes, filename: str, content_type: str, *, storage_access: Optional[Literal["private"]] = None) -> StoredFile:
        """Upload one file, at most 50 MB (``POST /v1/files``, ``write`` scope).

        Pass the returned ``id`` or ``url`` as a file or image input of a run.
        """
        response = await self._client.client.post(
            "/v1/files",
            files={"file": (filename, data, content_type)},
            data={"storageAccess": storage_access} if storage_access else None,
            # Not the client's JSON default: httpx sets the multipart boundary.
            headers=self._multipart_headers(),
            timeout=max(self._client.timeout, 120.0),
        )
        return StoredFile(**self._body(response)["file"])

    async def privacy(self) -> PrivateStoragePolicy:
        """Check private storage before sending inputs or spending processing credits."""
        data = await self._client._make_request("GET", "/v1/files/privacy")
        return PrivateStoragePolicy(**data)

    async def get(self, file_id: str) -> StoredFile:
        """One file's metadata (``GET /v1/files/{id}``, ``read`` scope)."""
        data = await self._client._make_request("GET", f"/v1/files/{quote(file_id, safe='')}")
        return StoredFile(**data["file"])

    async def download(self, file_id: str) -> bytes:
        """A file's bytes (``GET /v1/files/{id}/download``, ``read`` scope)."""
        response = await self._client.client.get(
            f"/v1/files/{quote(file_id, safe='')}/download", timeout=self._client.timeout
        )
        self._check(response)
        return response.content

    def _multipart_headers(self) -> Dict[str, str]:
        return {"Content-Type": f"multipart/form-data; boundary={self._BOUNDARY}"}

    _BOUNDARY = "whizurai-file-upload"

    def _check(self, response: httpx.Response) -> None:
        if 200 <= response.status_code < 300:
            return
        message = self._client._error_message(
            self._client._safe_json(response), response.reason_phrase
        )
        if response.status_code in (401, 403):
            raise AuthenticationError(message)
        if response.status_code == 404:
            raise NotFoundError(message)
        raise APIError(message, status_code=response.status_code)

    def _body(self, response: httpx.Response) -> Dict[str, Any]:
        self._check(response)
        return response.json()


class SpeechResource:
    """Register a recording so cloned speech can name it.

    Speaking a line is the ``speech:synthesize`` capability; this is the step
    before it, for the engines that clone a voice from a recording.
    """

    def __init__(self, client: WhizuraiClient):
        self._client = client

    async def register_reference(self, data: bytes, name: str) -> SpeechReference:
        """Register one recording as an Artifact of the API key's application
        (``POST /v1/speech/references``, ``write`` scope).

        ``data`` is a PCM s16le mono WAV of 1 to 60 seconds, at most 16 MB. Send
        the returned ``artifact_id`` as ``reference_audio_artifact_id`` to
        ``speech:synthesize``. The same application sending the same bytes again
        gets the same Artifact (``created`` is False). The Artifact does not
        expire. The platform checks ownership and format only, never whether the
        speaker agreed to be cloned.
        """
        files = self._client.files
        response = await self._client.client.post(
            "/v1/speech/references",
            files={"file": ("reference.wav", data, "audio/wav")},
            data={"name": name},
            # Not the client's JSON default: httpx sets the multipart boundary.
            headers=files._multipart_headers(),
            timeout=max(self._client.timeout, 120.0),
        )
        return SpeechReference(**files._body(response)["reference"])


class OutcomesResource:
    """Run a published outcome by slug and drive an interactive item run.

    Interactive runs (whizai-platform ``docs/interactive-outcome-runs.md``) are
    read with :meth:`workspace` and changed one idempotent :meth:`command` at a
    time. A stale command raises :class:`APIError` (409, e.g. ``STATE_CHANGED``)
    whose ``response["workspace"]`` is the current workspace. A finished run is
    changed through a revision run: :meth:`create_revision`, then a ``revise``
    :meth:`command` on the revision.
    """

    def __init__(self, client: WhizuraiClient):
        self._client = client

    @staticmethod
    def _run_path(run_id: str, suffix: str = "") -> str:
        return f"/v1/outcomes/runs/{quote(run_id, safe='')}{suffix}"

    async def run(
        self,
        slug: str,
        inputs: Dict[str, Any],
        *,
        execution_policy: Optional[OutcomeExecutionPolicy] = None,
        app_id: Optional[str] = None,
        variant: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        customer_id: Optional[str] = None,
        outcome_version: Optional[str] = None,
    ) -> OutcomeRunHandle:
        """Start a run of the published outcome ``slug`` (``POST /v1/outcomes/{slug}/runs``).

        ``outcome_version`` pins an exact published version (``"v3"``); omitted runs the
        latest. A version that was never published is 404 ``OUTCOME_VERSION_NOT_FOUND``."""
        body: Dict[str, Any] = {"inputs": inputs}
        for key, value in (
            ("executionPolicy", execution_policy),
            ("appId", app_id),
            ("variant", variant),
            ("idempotencyKey", idempotency_key),
            ("customerId", customer_id),
            ("outcomeVersion", outcome_version),
        ):
            if value is not None:
                body[key] = value
        data = await self._client._make_request(
            "POST", f"/v1/outcomes/{quote(slug, safe='')}/runs", data=body
        )
        return OutcomeRunHandle.model_validate(data["outcomeRun"])

    async def quote(
        self,
        slug: str,
        inputs: Optional[Dict[str, Any]] = None,
        *,
        variant: Optional[str] = None,
        app_id: Optional[str] = None,
        outcome_version: Optional[str] = None,
    ) -> OutcomeRunQuote:
        """What a run of ``slug`` with these inputs would hold from the balance, and whether it
        would start now (``POST /v1/outcomes/{slug}/quote``). Nothing is started. ``inputs`` may
        be incomplete: an unset input is priced at its default. ``can_start`` false still
        returns, with ``refusal`` saying why. ``outcome_version`` quotes an exact published
        version; the quote's ``outcome_version`` says which one was priced. Matches sdk-js
        ``outcomes.quote``."""
        body: Dict[str, Any] = {}
        for key, value in (
            ("inputs", inputs),
            ("variant", variant),
            ("appId", app_id),
            ("outcomeVersion", outcome_version),
        ):
            if value is not None:
                body[key] = value
        data = await self._client._make_request(
            "POST", f"/v1/outcomes/{quote(slug, safe='')}/quote", data=body
        )
        return OutcomeRunQuote.model_validate(data["quote"])

    async def list(
        self,
        *,
        scope: Optional[str] = None,
        search: Optional[str] = None,
        visibility: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> OutcomeList:
        """Published outcomes the key can run, cursor-paginated (``GET /v1/outcomes``):
        the organization's own, or the marketplace's with ``scope="marketplace"``. Matches
        sdk-js ``outcomes.list``."""
        params: Dict[str, Any] = {}
        for key, value in (
            ("scope", scope),
            ("search", search),
            ("visibility", visibility),
            ("limit", limit),
            ("cursor", cursor),
        ):
            if value is not None:
                params[key] = value
        data = await self._client._make_request("GET", "/v1/outcomes", params=params or None)
        return OutcomeList.model_validate(data or {})

    async def get(self, slug: str, version: Optional[str] = None) -> OutcomeDetail:
        """One outcome: the inputs a run takes (``inputs.fields``) and the results it returns
        (``GET /v1/outcomes/{slug}``). With ``version``, the outcome as that version published
        it (``GET /v1/outcomes/{slug}/versions/{version}``); without, the latest."""
        path = f"/v1/outcomes/{quote(slug, safe='')}"
        if version:
            path = f"{path}/versions/{quote(version, safe='')}"
        data = await self._client._make_request("GET", path)
        return OutcomeDetail.model_validate(data["outcome"])

    async def versions(self, slug: str) -> List[OutcomeVersionSummary]:
        """Every published version of an outcome, newest first
        (``GET /v1/outcomes/{slug}/versions``)."""
        data = await self._client._make_request(
            "GET", f"/v1/outcomes/{quote(slug, safe='')}/versions"
        )
        return [OutcomeVersionSummary.model_validate(v) for v in (data or {}).get("versions", [])]

    @staticmethod
    def _draft_path(draft_id: str) -> str:
        return f"/v1/outcome-drafts/{quote(draft_id, safe='')}"

    async def create_draft(
        self,
        name: str,
        composition: Dict[str, Any],
        *,
        slug: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> OutcomeDraft:
        """Create a draft from an authored composition (``POST /v1/outcome-drafts``):
        ``{"steps": [...], "fields": [...], "results": [...]}``. The platform compiles it. A
        draft is saved even when it could not be published yet: ask :meth:`validate_draft`.
        Needs the ``outcomes.write`` scope by name. A slug in use is a 409 ``SLUG_TAKEN``
        (:class:`APIError`). Matches sdk-js ``outcomes.createDraft``."""
        body: Dict[str, Any] = {"name": name, "composition": composition}
        if slug is not None:
            body["slug"] = slug
        if metadata is not None:
            body["metadata"] = metadata
        data = await self._client._make_request("POST", "/v1/outcome-drafts", data=body)
        return OutcomeDraft.model_validate(data["draft"])

    async def list_drafts(
        self, *, limit: Optional[int] = None, cursor: Optional[str] = None
    ) -> OutcomeDraftList:
        """The organization's drafts, most recently changed first (``GET /v1/outcome-drafts``)."""
        params: Dict[str, Any] = {}
        if limit is not None:
            params["limit"] = limit
        if cursor is not None:
            params["cursor"] = cursor
        data = await self._client._make_request("GET", "/v1/outcome-drafts", params=params or None)
        return OutcomeDraftList.model_validate(data or {})

    async def get_draft(self, draft_id: str) -> OutcomeDraft:
        """One draft, with the ``revision`` to send back when changing or publishing it."""
        data = await self._client._make_request("GET", self._draft_path(draft_id))
        return OutcomeDraft.model_validate(data["draft"])

    async def update_draft(
        self,
        draft_id: str,
        expected_revision: int,
        *,
        name: Optional[str] = None,
        composition: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> OutcomeDraft:
        """Change a draft (``PATCH /v1/outcome-drafts/{id}``). ``expected_revision`` is the
        revision last read; if the draft has changed since, nothing is written and a 409
        ``REVISION_CONFLICT`` :class:`APIError` is raised
        (``error.response["details"]["currentRevision"]``). Returns the draft at its new
        revision."""
        body: Dict[str, Any] = {"expectedRevision": expected_revision}
        for key, value in (("name", name), ("composition", composition), ("metadata", metadata)):
            if value is not None:
                body[key] = value
        data = await self._client._make_request("PATCH", self._draft_path(draft_id), data=body)
        return OutcomeDraft.model_validate(data["draft"])

    async def delete_draft(self, draft_id: str) -> None:
        """Delete a draft. A published outcome is not deleted here."""
        await self._client._make_request("DELETE", self._draft_path(draft_id))

    async def validate_draft(self, draft_id: str) -> OutcomeDraftValidation:
        """Whether the draft can be published, and what stops it. Writes nothing."""
        data = await self._client._make_request(
            "POST", f"{self._draft_path(draft_id)}/validate", data={}
        )
        return OutcomeDraftValidation.model_validate(data)

    async def publish_draft(self, draft_id: str, expected_revision: int) -> PublishedOutcomeVersion:
        """Publish exactly the revision named (``POST /v1/outcome-drafts/{id}/publish``). Runs
        nothing. Needs the ``outcomes.publish`` scope by name. A draft that has moved on is a
        409 ``REVISION_CONFLICT`` :class:`APIError`; one that does not pass the publish check
        is a 422 :class:`ValidationError` whose ``response["details"]["issues"]`` lists why."""
        data = await self._client._make_request(
            "POST",
            f"{self._draft_path(draft_id)}/publish",
            data={"expectedRevision": expected_revision},
        )
        return PublishedOutcomeVersion.model_validate(data["published"])

    async def draft_next_version(self, slug: str) -> OutcomeDraft:
        """A draft of the next version of an outcome the organization published
        (``POST /v1/outcomes/{slug}/drafts``). Returns the draft already open if there is one."""
        data = await self._client._make_request(
            "POST", f"/v1/outcomes/{quote(slug, safe='')}/drafts", data={}
        )
        return OutcomeDraft.model_validate(data["draft"])

    async def generate_draft(
        self, description: str, idempotency_key: Optional[str] = None
    ) -> OutcomeOperation:
        """Start planning a draft from a description (``POST /v1/outcome-drafts/generate``).
        Returns the operation at once; the draft exists only when the operation has
        ``succeeded``. Nothing is published or run. Needs ``outcomes.write``. Too many
        unfinished operations is a 429 ``PLANNING_LIMIT``; ``idempotency_key`` makes a retry
        return the first operation. Matches sdk-js ``outcomes.generateDraft``."""
        body: Dict[str, Any] = {"description": description}
        if idempotency_key is not None:
            body["idempotencyKey"] = idempotency_key
        data = await self._client._make_request(
            "POST", "/v1/outcome-drafts/generate", data=body
        )
        return OutcomeOperation.model_validate(data["operation"])

    async def get_operation(self, operation_id: str) -> OutcomeOperation:
        """One operation (``GET /v1/operations/{id}``). ``result.draft`` is set once it
        ``succeeded``."""
        data = await self._client._make_request(
            "GET", f"/v1/operations/{quote(operation_id, safe='')}"
        )
        return OutcomeOperation.model_validate(data["operation"])

    async def wait_for_operation(
        self,
        operation_id: str,
        interval: float = 3.0,
        timeout: float = 300.0,
    ) -> OutcomeOperation:
        """Poll :meth:`get_operation` until the operation is ``succeeded``, ``failed`` or
        ``cancelled``. Raises :class:`TimeoutError` after ``timeout`` seconds; the operation
        keeps going on the platform. A ``failed`` operation is returned, not raised."""
        loop = asyncio.get_event_loop()
        start = loop.time()
        while True:
            operation = await self.get_operation(operation_id)
            if operation.status in TERMINAL_OUTCOME_OPERATION_STATUSES:
                return operation
            if loop.time() - start >= timeout:
                raise TimeoutError(
                    f"Operation {operation_id} did not finish within {timeout}s"
                )
            await asyncio.sleep(interval)

    async def get_run(self, run_id: str) -> OutcomeRun:
        """One run's status (``GET /v1/outcomes/runs/{id}``)."""
        data = await self._client._make_request("GET", self._run_path(run_id))
        return OutcomeRun.model_validate(data["outcomeRun"])

    async def poll_until_done(
        self,
        run_id: str,
        interval: float = 2.0,
        timeout: float = 600.0,
    ) -> OutcomeRun:
        """Poll :meth:`get_run` until the run is ``SUCCEEDED``, ``FAILED`` or ``CANCELLED``.

        A ``FAILED`` run is returned, not raised: check ``status`` and
        ``error_message``. Raises :class:`TimeoutError` when ``timeout`` seconds
        pass first. Matches sdk-js ``outcomes.pollUntilDone``.
        """
        loop = asyncio.get_event_loop()
        start = loop.time()
        while True:
            run = await self.get_run(run_id)
            if run.status in TERMINAL_OUTCOME_RUN_STATUSES:
                return run
            if loop.time() - start >= timeout:
                raise TimeoutError(
                    f"Outcome run {run_id} did not finish within {timeout}s"
                )
            await asyncio.sleep(interval)

    async def results(self, run_id: str) -> List[OutcomeRunResult]:
        """Results of a successful run, each with the asset it already is (``GET .../results``)."""
        data = await self._client._make_request("GET", self._run_path(run_id, "/results"))
        return [OutcomeRunResult.model_validate(row) for row in data.get("results", [])]

    async def save_result(self, run_id: str, key: str) -> SavedOutcomeResult:
        """Save one result to Assets (``POST .../results/{key}/save``). Safe to repeat."""
        data = await self._client._make_request(
            "POST", self._run_path(run_id, f"/results/{quote(key, safe='')}/save"), data={}
        )
        return SavedOutcomeResult.model_validate(data)

    async def workspace(self, run_id: str) -> Dict[str, Any]:
        """Server-derived state of an interactive run (``GET .../workspace``), camelCase keys."""
        return await self._client._make_request("GET", self._run_path(run_id, "/workspace"))

    async def command(
        self,
        run_id: str,
        command: Dict[str, Any],
        client_action_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send one command (``POST .../commands``); returns ``{"result", "workspace"}``.

        ``command["action"]`` is one of the ``InteractiveCommand`` union in
        ``@whizurai/types``: ``apply_edit``, ``choose_version``, ``generate``,
        ``regenerate_item``, ``regenerate_plan``, ``replace_plan``,
        ``finish_remaining``, ``revise``, ``pause``, ``cancel`` or ``retry``.

        ``revise`` applies several edits and authorizes their work as one step:
        ``{"action": "revise", "edits": [{"itemId", "slot", "expectedRevisionId",
        "fields"}] (1 to 50), "expectedControlRevision", "budgetAcu"?, "preview"?}``.
        ``result["preview"]`` is its revision plan (``affected``, ``retained``,
        ``work``, ``generate``, ``inProgress``, ``blocked``, ``estimateAcu``) both
        with and without ``preview``. With ``preview`` nothing is written. Without
        it the edits apply only if ``expectedControlRevision`` still matches (409
        ``STATE_CHANGED`` otherwise) and exactly ``work`` is authorized, capped at
        ``budgetAcu`` (400 ``BUDGET_BELOW_ESTIMATE`` below the estimate, nothing
        written). 404 ``not_available`` where revisions are not enabled.

        ``client_action_id`` is generated (UUID4) when omitted, except for a
        preview (``command["preview"] is True``), which takes none. Retries of
        this call reuse the same id, so the platform replays instead of acting
        twice.
        """
        if client_action_id is None and command.get("preview") is not True:
            client_action_id = str(uuid.uuid4())
        body: Dict[str, Any] = {"command": command}
        if client_action_id is not None:
            body["clientActionId"] = client_action_id
        return await self._client._make_request(
            "POST", self._run_path(run_id, "/commands"), data=body
        )

    async def create_revision(self, run_id: str) -> Dict[str, Any]:
        """Open a revision run of a finished interactive run (``POST .../revisions``, no body).

        The revision is a new run that starts from everything the finished
        (``SUCCEEDED``) run chose; it starts no work and reserves nothing, and
        the finished run is never changed. Returns ``{"outcomeRun", "statusUrl",
        "workspace"}`` (camelCase keys); ``outcomeRun["id"]`` is the revision run
        and ``outcomeRun["revisionOfRunId"]`` is ``run_id``. Calling it again
        while that revision is open returns the same revision. Change the
        revision with a ``revise`` :meth:`command`.

        Raises :class:`NotFoundError` (404) for an unknown run or a deployment
        without revisions, and :class:`APIError` (409) with ``NOT_REVISABLE``
        (the run has not succeeded) or ``NOT_INTERACTIVE``.
        """
        return await self._client._make_request("POST", self._run_path(run_id, "/revisions"))

    async def invocation(self, run_id: str, invocation_id: str) -> Dict[str, Any]:
        """One attempt: sources, Whiz-resolved input, steps, acceptance, cost (camelCase keys)."""
        return await self._client._make_request(
            "GET", self._run_path(run_id, f"/invocations/{quote(invocation_id, safe='')}")
        )

    async def events(self, run_id: str) -> List[OutcomeRunEvent]:
        """The durable event trail, oldest first, at most 1000 (``GET .../events``)."""
        data = await self._client._make_request("GET", self._run_path(run_id, "/events"))
        return [OutcomeRunEvent.model_validate(e) for e in (data or {}).get("events", [])]


_DEFAULT_EVENTS = {
    "saved_asset": "asset.saved",
    "step": "step.succeeded",
    "schedule": "schedule.fired",
    "primitive": "primitive.created",
}


class AutomationsResource:
    """When a run finishes, a step succeeds, a schedule comes round, a result is saved or a
    primitive is created, start an outcome, capability or workflow (``/v1/automations``).

    Sources, actions and mappings are the platform's JSON (camelCase), documented in
    whizai-platform ``docs/automations.md``; a setting it does not support is refused.
    An app-bound API key implies the app; any other caller passes ``app_id``.
    """

    def __init__(self, client: WhizuraiClient):
        self._client = client

    async def _call(
        self,
        method: str,
        *parts: str,
        app_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        retries: Optional[int] = None,
    ) -> Dict[str, Any]:
        path = "/v1/automations" + "".join(f"/{quote(part, safe='')}" for part in parts)
        query = {k: v for k, v in {"appId": app_id, **(params or {})}.items() if v is not None}
        kwargs: Dict[str, Any] = {"params": query}
        if data is not None:
            kwargs["data"] = data
        if retries is not None:
            kwargs["retries"] = retries
        return await self._client._make_request(method, path, **kwargs)

    async def list(self, app_id: Optional[str] = None) -> Dict[str, Any]:
        """``{"automations": [...], "budget": {...}}``."""
        return await self._call("GET", app_id=app_id)

    async def get(self, automation_id: str, app_id: Optional[str] = None) -> Dict[str, Any]:
        return (await self._call("GET", automation_id, app_id=app_id))["automation"]

    async def create(
        self,
        name: str,
        source: Dict[str, Any],
        action: Dict[str, Any],
        *,
        event: Optional[str] = None,
        enabled: bool = True,
        daily_limit_acu: Optional[float] = None,
        app_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Save a rule. It acts on runs that finish afterwards. Not retried: a repeat is a second rule.

        ``event`` defaults by the source's kind: ``asset.saved``, ``step.succeeded``,
        ``schedule.fired`` or ``primitive.created`` for those sources, else ``run.succeeded``.
        """
        data = {
            "name": name,
            "event": event or _DEFAULT_EVENTS.get(source.get("kind", ""), "run.succeeded"),
            "source": source,
            "action": action,
            "enabled": enabled,
            "dailyLimitAcu": daily_limit_acu,
        }
        return await self._call("POST", app_id=app_id, data=data, retries=0)

    async def update(
        self, automation_id: str, changes: Dict[str, Any], app_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Change a rule; any change is a new revision."""
        return await self._call("PUT", automation_id, app_id=app_id, data=changes)

    async def delete(self, automation_id: str, app_id: Optional[str] = None) -> None:
        await self._call("DELETE", automation_id, app_id=app_id)

    async def test(
        self, automation_id: str, run_id: str, app_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Would this run have matched, and with what input?"""
        return await self._call("POST", automation_id, "test", app_id=app_id, data={"runId": run_id})

    async def one_shot(
        self,
        name: str,
        mode: str,
        run_id: str,
        action: Dict[str, Any],
        *,
        kind: str = "outcome_run",
        client_request_id: Optional[str] = None,
        app_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """One run from one exact run. The same ``client_request_id`` is the same execution.

        ``kind`` is ``outcome_run``, ``capability_run`` or ``workflow_run``; ``run_source``
        says which a capability or workflow run page is.
        """
        data = {
            "name": name,
            "mode": mode,
            "clientRequestId": client_request_id or str(uuid.uuid4()),
            "source": {"kind": kind, "runId": run_id},
            "action": action,
        }
        return await self._call("POST", "one-shots", app_id=app_id, data=data)

    async def targets(
        self, kind: str, *, target: Optional[str] = None, app_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Capabilities or workflows (``kind``) an automation here may run.

        ``target`` returns one, with each version's inputs.
        """
        params = {"kind": kind, "target": target}
        return (await self._call("GET", "targets", app_id=app_id, params=params))["targets"]

    async def run_source(self, run_id: str, app_id: Optional[str] = None) -> Dict[str, Any]:
        """What a capability or workflow run page can be a one-shot's source as.

        ``{"source": {"kind": "capability_run" | "workflow_run", "runId": ...}, "status": ...,
        "outputs": [...]}``. 404 ``NOT_A_SOURCE`` when it cannot be one here.
        """
        return await self._call("GET", "run-source", run_id, app_id=app_id)

    async def executions(
        self,
        *,
        automation_id: Optional[str] = None,
        source_run_id: Optional[str] = None,
        limit: Optional[int] = None,
        app_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        params = {"automationId": automation_id, "sourceRunId": source_run_id, "limit": limit}
        return (await self._call("GET", "executions", app_id=app_id, params=params))["executions"]

    async def retry(self, execution_id: str, app_id: Optional[str] = None) -> Dict[str, Any]:
        """Resume a blocked or failed execution. It still starts at most one run."""
        data = await self._call("POST", "executions", execution_id, "retry", app_id=app_id, data={})
        return data["execution"]

    async def budget(self, app_id: Optional[str] = None) -> Dict[str, Any]:
        return (await self._call("GET", "budget", app_id=app_id))["budget"]

    async def set_budget(
        self, daily_limit_acu: float, app_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """ACU per UTC day, shared by every automation in the app."""
        data = await self._call(
            "PUT", "budget", app_id=app_id, data={"dailyLimitAcu": daily_limit_acu}
        )
        return data["budget"]
