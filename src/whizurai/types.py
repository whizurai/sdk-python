"""
Type definitions for the Whizurai Python SDK.

The platform's public surface is capability-first: you list/execute
capabilities, track their runs, and read the resulting artifacts. These
Pydantic models cover that surface plus client configuration and the typed
error hierarchy.

Response models allow extra fields (``extra="allow"``) so forward-compatible
additions from the platform never break deserialization.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ─── Client configuration ───────────────────────────────────────────────────


class ClientConfig(BaseModel):
    """Configuration for the Whizurai client."""

    api_key: str = Field(..., description="API key for authentication")
    base_url: str = Field(
        default="https://api.whizur.ai", description="Base URL for the API"
    )
    timeout: float = Field(default=30.0, description="Request timeout in seconds")
    max_retries: int = Field(
        default=3, description="Maximum number of retries for failed requests"
    )
    retry_delay: float = Field(
        default=1.0, description="Delay between retries in seconds"
    )
    inference_base_url: Optional[str] = Field(
        default=None,
        description=(
            "Base URL of model-router, which serves POST /v1/embeddings and "
            "POST /v1/rerank (e.g. https://model-router.staging.whizur.ai). The "
            "gateway at base_url does not serve them. Required for embed()/rerank(); "
            "create_client_from_env() reads WHIZAI_INFERENCE_URL."
        ),
    )

    @field_validator("timeout")
    @classmethod
    def validate_timeout(cls, v):
        if v <= 0:
            raise ValueError("Timeout must be positive")
        return v

    @field_validator("max_retries")
    @classmethod
    def validate_max_retries(cls, v):
        if v < 0:
            raise ValueError("Max retries must be non-negative")
        return v


# ─── Enums ──────────────────────────────────────────────────────────────────


class CapabilityStatus(str, Enum):
    """Lifecycle status of a capability."""

    DRAFT = "draft"
    PUBLISHED = "published"
    DEPRECATED = "deprecated"


class RunStatus(str, Enum):
    """Lifecycle status of a capability/workflow run."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


#: Statuses at which a run is finished and will not change further.
TERMINAL_RUN_STATUSES = frozenset(
    {RunStatus.SUCCEEDED, RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}
)


# ─── Capabilities ───────────────────────────────────────────────────────────


class Capability(BaseModel):
    """A productized, executable AI capability."""

    model_config = ConfigDict(extra="allow")

    id: str
    slug: str
    name: str
    status: CapabilityStatus = CapabilityStatus.PUBLISHED
    version: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    input_contract: Optional[List[Dict[str, Any]]] = Field(
        default=None, alias="inputContract"
    )
    input_schema: Optional[Dict[str, Any]] = Field(default=None, alias="inputSchema")
    output_schema: Optional[Dict[str, Any]] = Field(default=None, alias="outputSchema")


class ListCapabilitiesResponse(BaseModel):
    """Paginated list of capabilities."""

    model_config = ConfigDict(extra="allow")

    capabilities: List[Capability] = Field(default_factory=list)
    total: Optional[int] = None
    next_cursor: Optional[str] = Field(default=None, alias="nextCursor")


class DryRunResult(BaseModel):
    """Result of validating a capability's inputs without executing."""

    model_config = ConfigDict(extra="allow")

    valid: bool = False
    status: Optional[str] = None
    resolved_inputs: Optional[Dict[str, Any]] = Field(
        default=None, alias="resolvedInputs"
    )
    resolved_artifacts: Optional[Dict[str, Any]] = Field(
        default=None, alias="resolvedArtifacts"
    )
    estimated_cost: Optional[float] = Field(default=None, alias="estimatedCost")
    warnings: List[Any] = Field(default_factory=list)
    errors: List[Any] = Field(default_factory=list)


# ─── Artifacts ──────────────────────────────────────────────────────────────


class Artifact(BaseModel):
    """An artifact produced by a run."""

    model_config = ConfigDict(extra="allow")

    id: str
    type: Optional[str] = None
    name: Optional[str] = None
    filename: Optional[str] = None
    url: Optional[str] = None
    preview_url: Optional[str] = Field(default=None, alias="previewUrl")
    mime_type: Optional[str] = Field(default=None, alias="mimeType")
    size_bytes: Optional[int] = Field(default=None, alias="sizeBytes")
    run_id: Optional[str] = Field(default=None, alias="runId")
    step_id: Optional[str] = Field(default=None, alias="stepId")
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = Field(default=None, alias="createdAt")


class StoredFile(BaseModel):
    """A file stored for the caller's organization (``/v1/files``)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    url: Optional[str] = None
    filename: Optional[str] = None
    content_type: Optional[str] = Field(default=None, alias="contentType")
    size_bytes: Optional[int] = Field(default=None, alias="sizeBytes")
    created_at: Optional[datetime] = Field(default=None, alias="createdAt")


class SpeechReference(BaseModel):
    """A recording registered as a speech reference (``POST /v1/speech/references``).

    Send ``artifact_id`` as ``reference_audio_artifact_id`` to ``speech:synthesize``.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    artifact_id: str = Field(alias="artifactId")
    sha256: str
    duration_ms: int = Field(alias="durationMs")
    sample_rate: int = Field(alias="sampleRate")
    size_bytes: int = Field(alias="sizeBytes")
    # False when this application had already registered these bytes.
    created: bool


class ListArtifactsResponse(BaseModel):
    """List of artifacts."""

    model_config = ConfigDict(extra="allow")

    artifacts: List[Artifact] = Field(default_factory=list)
    count: Optional[int] = None
    total: Optional[int] = None


# ─── Runs ───────────────────────────────────────────────────────────────────


# ─── Run presentation ───────────────────────────────────────────────────────


class PresentedOutput(BaseModel):
    """One presentable value from a run's result.

    ``semantic_type`` is intentionally a plain string, not an enum: an
    unrecognised value must degrade gracefully rather than fail validation.
    Known values: text, markdown, object, collection, image, video, audio,
    file, unknown.
    """

    model_config = ConfigDict(extra="allow")

    key: str
    label: str
    semantic_type: str = Field(alias="semanticType")
    value: Optional[Any] = None
    truncated: Optional[bool] = None
    href: Optional[str] = None
    mime_type: Optional[str] = Field(default=None, alias="mimeType")
    size_bytes: Optional[int] = Field(default=None, alias="sizeBytes")
    artifact_id: Optional[str] = Field(default=None, alias="artifactId")
    item_type: Optional[str] = Field(default=None, alias="itemType")
    item_count: Optional[int] = Field(default=None, alias="itemCount")
    items: Optional[List["PresentedOutput"]] = None
    schema_: Optional[Dict[str, Any]] = Field(default=None, alias="schema")


class PresentedInput(BaseModel):
    """An input echoed alongside the result that it produced."""

    model_config = ConfigDict(extra="allow")

    key: str
    label: str
    semantic_type: Optional[str] = Field(default=None, alias="semanticType")
    value: Optional[Any] = None
    href: Optional[str] = None
    mime_type: Optional[str] = Field(default=None, alias="mimeType")


class PresentedAction(BaseModel):
    """An affordance for a result.

    ``id`` is one of copy | download | open | play | view_raw | save_as_asset |
    reuse, or ``continuation`` for a capability that can consume this result.
    """

    model_config = ConfigDict(extra="allow")

    id: str
    label: str
    output_key: Optional[str] = Field(default=None, alias="outputKey")
    primary: Optional[bool] = None
    capability_slug: Optional[str] = Field(default=None, alias="capabilitySlug")


class RunPresentation(BaseModel):
    """Derived read model for a run's result.

    Present only when the platform has the feature enabled and the run
    succeeded. Never persisted; recomputed per request from the run's canonical
    ``result`` plus its capability's output declarations.

    ``source`` is the honesty field: ``declared`` means the values came from the
    workflow's declared outputs; ``inferred`` means a compatibility adapter
    reconstructed them for a run predating the canonical-result contract.
    """

    model_config = ConfigDict(extra="allow")

    contract_version: int = Field(alias="contractVersion")
    source: str
    #: The run's customer-facing name, taken verbatim from the capability's
    #: ``name``. ``None`` when the run has no capability — a workflow-only run
    #: has no human name anywhere, and formatting ``workflow_slug`` would
    #: substitute a guess for a fact. Fall back to the slug instead.
    title: Optional[str] = None
    primary: Optional[PresentedOutput] = None
    secondary: List[PresentedOutput] = Field(default_factory=list)
    debug: List[PresentedOutput] = Field(default_factory=list)
    inputs: List[PresentedInput] = Field(default_factory=list)
    actions: List[PresentedAction] = Field(default_factory=list)


class Run(BaseModel):
    """A single execution of a capability."""

    model_config = ConfigDict(extra="allow")

    id: str
    status: RunStatus = RunStatus.PENDING
    capability_id: Optional[str] = Field(default=None, alias="capabilityId")
    workflow_run_id: Optional[str] = Field(default=None, alias="workflowRunId")
    input: Optional[Dict[str, Any]] = None
    output: Optional[Dict[str, Any]] = None
    result: Optional[Dict[str, Any]] = None
    presentation: Optional[RunPresentation] = None
    error_message: Optional[str] = Field(default=None, alias="errorMessage")
    progress: Optional[float] = None
    created_at: Optional[datetime] = Field(default=None, alias="createdAt")
    started_at: Optional[datetime] = Field(default=None, alias="startedAt")
    completed_at: Optional[datetime] = Field(default=None, alias="completedAt")


class ExecuteCapabilityResponse(BaseModel):
    """Wrapper returned by ``POST /v1/capabilities/:id/execute``."""

    model_config = ConfigDict(extra="allow")

    run: Run


class ListRunsResponse(BaseModel):
    """List of runs."""

    model_config = ConfigDict(extra="allow")

    runs: List[Run] = Field(default_factory=list)
    total: Optional[int] = None
    next_cursor: Optional[str] = Field(default=None, alias="nextCursor")


class RunLogEntry(BaseModel):
    """A single structured log line for a run."""

    model_config = ConfigDict(extra="allow")

    level: Optional[str] = None
    message: str = ""
    timestamp: Optional[str] = None
    step_id: Optional[str] = Field(default=None, alias="stepId")
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ─── Triggers ───────────────────────────────────────────────────────────────


class Trigger(BaseModel):
    """An event-driven automation that executes a capability."""

    model_config = ConfigDict(extra="allow")

    id: str
    name: str
    enabled: bool = True
    event_type: str = Field(alias="eventType")
    action_type: str = Field(alias="actionType")
    action_config: Dict[str, Any] = Field(default_factory=dict, alias="actionConfig")
    filters: Dict[str, Any] = Field(default_factory=dict)
    app_id: Optional[str] = Field(default=None, alias="appId")
    description: Optional[str] = None
    created_at: Optional[datetime] = Field(default=None, alias="createdAt")
    updated_at: Optional[datetime] = Field(default=None, alias="updatedAt")


class ListTriggersResponse(BaseModel):
    """List of triggers."""

    model_config = ConfigDict(extra="allow")

    triggers: List[Trigger] = Field(default_factory=list)
    count: int = 0


# ─── Health and status ──────────────────────────────────────────────────────


class HealthResponse(BaseModel):
    """Gateway health check response."""

    model_config = ConfigDict(extra="allow")

    status: str
    timestamp: Optional[datetime] = None
    uptime: Optional[float] = None
    version: Optional[str] = None
    checks: Dict[str, Any] = Field(default_factory=dict)


class StatusResponse(BaseModel):
    """Lightweight platform status response."""

    model_config = ConfigDict(extra="allow")

    status: str
    version: str
    timestamp: Optional[datetime] = None


# ─── Video route table (GET /v1/model-router/video-routes) ─────────────────


class VideoRouteTableEntry(BaseModel):
    """A video model a requirements-routed request can reach.

    ``reach`` is ``automatic`` when the router may pick it with no model named
    (lifecycle production / validated) and ``explicit`` when only a request
    naming it reaches it (candidate).
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    model: str
    route_tier: Literal["standard", "directed"] = Field(alias="routeTier")
    lifecycle: Literal["candidate", "validated", "production"]
    reach: Literal["automatic", "explicit"]


class VideoRouteTierSummary(BaseModel):
    """A tier's automatic models; ``default_model`` is None when there are none."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    default_model: Optional[str] = Field(alias="defaultModel")
    automatic_models: List[str] = Field(alias="automaticModels")


class VideoRouteTable(BaseModel):
    """Which video models each route tier can land on. Mirrors ``VideoRouteTable`` in @whizurai/types.

    Check ``version`` before trusting the rest.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    version: int
    tier_order: List[Literal["standard", "directed"]] = Field(alias="tierOrder")
    tiers: Dict[str, VideoRouteTierSummary]
    models: List[VideoRouteTableEntry]


# ─── Model catalogue (GET /v1/model-router/catalog) ────────────────────────

CatalogOperation = Literal["image_generate", "image_edit", "text"]


class CatalogPrice(BaseModel):
    """Provider price at the default size and quality the route sends, with the day it was read.

    ``usd`` 0 with ``unit`` ``none`` is local compute.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    unit: Literal["image", "mtok_in", "none"]
    usd: float
    priced_at: str = Field(alias="pricedAt")
    source: str
    note: Optional[str] = None


class CatalogLimits(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    max_reference_images: Optional[int] = Field(default=None, alias="maxReferenceImages")


class CatalogModel(BaseModel):
    """A model a caller may pass as ``model``.

    ``reach`` is ``automatic`` when it may be the operation's default
    (validated) and ``explicit`` when it runs only when named (candidate).
    Retired models are absent; naming one is refused with ``model_not_available``.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    label: str
    provider: Literal["openai", "kieai", "fleet"]
    lifecycle: Literal["validated", "candidate"]
    reach: Literal["automatic", "explicit"]
    quality: Literal["draft", "standard", "premium"]
    price: CatalogPrice
    limits: Optional[CatalogLimits] = None
    notes: Optional[str] = None


class CatalogOperationView(BaseModel):
    """One operation's models; ``default`` is the model used when a run names none."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    operation: CatalogOperation
    default: str
    models: List[CatalogModel]


class ModelCatalog(BaseModel):
    """Every model a caller may pass as ``model``, per operation. Mirrors ``ModelCatalog`` in @whizurai/types."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    version: str
    operations: List[CatalogOperationView]


# ─── Provider catalogue (GET /v1/model-router/provider-catalog) ────────────

ProviderCatalogUseCase = Literal[
    "talking-picture", "image-to-video", "text-to-video", "text-to-image", "image-edit"
]
ProviderCatalogHost = Literal["kieai", "wivy"]
ProviderCatalogStatus = Literal["candidate", "validated", "unlisted", "retired"]


class ProviderCatalogPrice(BaseModel):
    """A published price; ``unit`` is what ``usd`` is charged per."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    usd: float
    unit: Literal["second", "image", "video", "request", "other"]
    resolution: Optional[str] = None
    duration_sec: Optional[float] = Field(default=None, alias="durationSec")
    label: str


class ProviderCatalogMode(BaseModel):
    """One way to call a model; ``fields`` maps a role (image, audio, prompt, …) to the provider's input field."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    mode: str
    use_cases: List[str] = Field(alias="useCases")
    fields: Dict[str, str]
    prices: List[ProviderCatalogPrice]


class ProviderCatalogModel(BaseModel):
    """A synced kie.ai or Wivy model. ``id`` is ``host/model``, also accepted as ``model``.

    ``status`` ``candidate`` runs only when named, ``validated`` may be routed
    to, ``unlisted`` is no longer listed by the provider, ``retired`` never runs.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    host: ProviderCatalogHost
    model: str
    title: Optional[str] = None
    modality: Optional[str] = None
    status: ProviderCatalogStatus
    canonical: Optional[str] = None
    use_cases: List[str] = Field(alias="useCases")
    modes: List[ProviderCatalogMode]
    source_url: Optional[str] = Field(default=None, alias="sourceUrl")
    synced_at: Optional[datetime] = Field(default=None, alias="syncedAt")


class ProviderCatalog(BaseModel):
    """Every synced kie.ai and Wivy model with use cases, fields and prices. Mirrors ``ProviderCatalog`` in @whizurai/types.

    Check ``version`` before trusting the rest.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    version: int
    use_cases: List[str] = Field(alias="useCases")
    use_case: Optional[str] = Field(default=None, alias="useCase")
    models: List[ProviderCatalogModel]


# ─── Outcome runs (/v1/outcomes) ────────────────────────────────────────────
#
# Mirrors ``@whizurai/types/outcomes`` 1.25.0. Only what interactive item runs
# need: start a run, quote one, read it, and the event trail. The workspace, command
# response and invocation detail are returned as plain dicts with the wire's
# camelCase keys (their shape: ``InteractiveWorkspace`` and friends in
# @whizurai/types, single source whizai-platform
# packages/capabilities/src/interactive/workspace.ts).

OutcomeExecutionPolicy = Literal["automatic", "review"]
"""``review`` authorizes only the first operation; later work needs a command."""


class OutcomeRunHandle(BaseModel):
    """``outcomeRun`` of ``POST /v1/outcomes/{slug}/runs`` (202 new, 200 idempotent replay)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    status: str
    outcome_slug: Optional[str] = Field(default=None, alias="outcomeSlug")
    outcome_version: Optional[str] = Field(default=None, alias="outcomeVersion")
    variant_slug: Optional[str] = Field(default=None, alias="variantSlug")
    estimated_acu: Optional[int] = Field(default=None, alias="estimatedACU")
    started_at: Optional[str] = Field(default=None, alias="startedAt")
    status_url: Optional[str] = Field(default=None, alias="statusUrl")


OutcomeQuoteSource = Literal["declared", "quoted", "free", "unquoted"]
"""Where a quote's ACU comes from; ``unquoted`` cannot be priced, so cannot start."""


class OutcomeQuoteRefusal(BaseModel):
    """Why a quoted run would not start now: ``INSUFFICIENT_BALANCE``,
    ``BILLING_NOT_PROVISIONED``, ``QUOTE_UNAVAILABLE`` or a tester-allowance code."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    code: str
    message: str


class OutcomeSummary(BaseModel):
    """One published outcome, as ``GET /v1/outcomes`` lists it."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    slug: str
    name: str
    tagline: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    visibility: str
    #: True when the caller's organization published it.
    owned: bool
    #: The newest published version label. A run without ``outcome_version`` uses it.
    latest_version: Optional[str] = Field(default=None, alias="latestVersion")
    published_at: Optional[str] = Field(default=None, alias="publishedAt")
    #: The author's estimate. Ask for a quote for the price of a specific run.
    estimated_acu: Optional[float] = Field(default=None, alias="estimatedACU")


class OutcomeList(BaseModel):
    """One page of ``GET /v1/outcomes``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    outcomes: List[OutcomeSummary] = Field(default_factory=list)
    next_cursor: Optional[str] = Field(default=None, alias="nextCursor")


class OutcomeInputs(BaseModel):
    """What a run of an outcome asks of its caller."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    #: Inputs to supply, each a dict with ``fieldKey`` (the key in ``inputs``), ``type``, ``required``.
    fields: List[Dict[str, Any]] = Field(default_factory=list)
    #: Inputs already decided: ``{"field", "source": "upstream" | "configured", "value"?}``.
    satisfied: List[Dict[str, Any]] = Field(default_factory=list)
    #: The values the author fixed, keyed by field.
    execution_values: Dict[str, Any] = Field(default_factory=dict, alias="executionValues")


class OutcomeDetail(OutcomeSummary):
    """``outcome`` of ``GET /v1/outcomes/{slug}`` and of one version of it."""

    #: The version this description is of.
    version: str
    long_description: Optional[str] = Field(default=None, alias="longDescription")
    estimated_duration: Optional[float] = Field(default=None, alias="estimatedDuration")
    inputs: OutcomeInputs
    #: What a successful run returns: ``{"key", "label"}``, keyed as in the run's ``result``.
    results: List[Dict[str, Any]] = Field(default_factory=list)
    variants: List[Dict[str, Any]] = Field(default_factory=list)


class OutcomeVersionSummary(BaseModel):
    """One row of ``GET /v1/outcomes/{slug}/versions`` (newest first)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    version: str
    published_at: str = Field(alias="publishedAt")
    #: Present only for the organization that published the outcome.
    published_by_id: Optional[str] = Field(default=None, alias="publishedById")


class OutcomeDraft(BaseModel):
    """An outcome draft. ``composition`` is the authored form (steps, fields, results), as
    the API takes it; ``revision`` is sent back as ``expected_revision`` to change or
    publish the draft."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    slug: str
    name: str
    #: The label this draft publishes as.
    version: str
    status: str
    revision: int
    tagline: Optional[str] = None
    description: Optional[str] = None
    long_description: Optional[str] = Field(default=None, alias="longDescription")
    category: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    visibility: Optional[str] = None
    #: The authored form. A draft the dashboard builder last wrote is read back from what
    #: it compiled to. None when that draft holds something a composition cannot carry;
    #: sending a composition replaces what it does. A field may carry ``type``,
    #: ``validation`` and ``semanticHints``.
    composition: Optional[Dict[str, Any]] = None
    created_at: Optional[str] = Field(default=None, alias="createdAt")
    updated_at: Optional[str] = Field(default=None, alias="updatedAt")


class OutcomeDraftList(BaseModel):
    """One page of ``GET /v1/outcome-drafts``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    drafts: List[OutcomeDraft] = Field(default_factory=list)
    next_cursor: Optional[str] = Field(default=None, alias="nextCursor")


class OutcomeDraftIssue(BaseModel):
    """One reason a draft cannot be published."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    code: str
    message: str
    step_id: Optional[str] = Field(default=None, alias="stepId")
    input_key: Optional[str] = Field(default=None, alias="inputKey")
    result_key: Optional[str] = Field(default=None, alias="resultKey")


class OutcomeDraftValidation(BaseModel):
    """Answer of ``POST /v1/outcome-drafts/{id}/validate``. Nothing is written."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    #: The revision that was checked.
    revision: int
    publishable: bool
    issues: List[OutcomeDraftIssue] = Field(default_factory=list)


class PublishedOutcomeVersion(BaseModel):
    """``published`` of ``POST /v1/outcome-drafts/{id}/publish``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    slug: str
    #: Pass it as ``outcome_version`` to run or quote exactly this version.
    version: str
    published_at: str = Field(alias="publishedAt")
    #: The outcome runs attach to. For a next-version draft it is the published outcome.
    outcome_id: str = Field(alias="outcomeId")
    #: The draft revision that was published.
    revision: int


class GeneratedOutcomeDraft(BaseModel):
    """The draft a generation operation made. Read it whole with ``outcomes.get_draft``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    slug: str
    revision: int
    #: Whether the draft passes the publish check as it stands.
    publishable: bool


class OutcomeOperationResult(BaseModel):
    """``result`` of an operation that ``succeeded``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    draft: GeneratedOutcomeDraft
    #: What stops the draft from being published, in sentences. Empty when it is publishable.
    problems: List[str] = Field(default_factory=list)
    #: What the description asked for that no available capability does. Empty when nothing.
    missing: str = ""


class OutcomeOperationError(BaseModel):
    """``error`` of an operation that ``failed`` or was ``cancelled``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    #: ``PLANNING_FAILED`` or ``CANCELLED``.
    code: str
    message: str


#: Statuses at which an operation is finished and will not change further.
TERMINAL_OUTCOME_OPERATION_STATUSES = frozenset({"succeeded", "failed", "cancelled"})


class OutcomeOperation(BaseModel):
    """A long-running operation (``GET /v1/operations/{id}``). The only kind today is
    ``outcome_draft_generation``. It never publishes and never runs anything."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    kind: str
    #: ``pending``, ``running``, ``succeeded``, ``failed`` or ``cancelled``.
    status: str
    created_at: str = Field(alias="createdAt")
    completed_at: Optional[str] = Field(default=None, alias="completedAt")
    result: Optional[OutcomeOperationResult] = None
    error: Optional[OutcomeOperationError] = None


class OutcomeRunQuote(BaseModel):
    """``quote`` of ``POST /v1/outcomes/{slug}/quote``: what a run with these inputs would
    hold from the balance, and whether it would start now. Nothing is started; one credit is
    one ACU. ``can_start`` false is still a 200, with ``refusal`` saying why."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    #: The published version that was priced. None from a gateway older than this field.
    outcome_version: Optional[str] = Field(default=None, alias="outcomeVersion")
    estimated_acu: float = Field(alias="estimatedACU")
    source: OutcomeQuoteSource
    unlimited: bool
    available_acu: Optional[float] = Field(default=None, alias="availableACU")
    can_start: bool = Field(alias="canStart")
    refusal: Optional[OutcomeQuoteRefusal] = None


class OutcomeRunRevisionRef(BaseModel):
    """A revision started from a finished run (``OutcomeRun.revisions``)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    run_id: str = Field(alias="runId")
    status: str
    created_at: str = Field(alias="createdAt")


class OutcomeOutputContract(BaseModel):
    """Which declared results a finished run delivered. An empty list or string is a value;
    null and an absent key are not."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    #: ``satisfied``, ``partial`` (some results have no value; the run still succeeded),
    #: ``unsatisfied`` (none has; the run is ``FAILED`` with ``OUTPUT_CONTRACT_UNSATISFIED``)
    #: or ``undeclared`` (the version declares no results).
    status: str
    declared: List[str] = Field(default_factory=list)
    produced: List[str] = Field(default_factory=list)
    missing: List[str] = Field(default_factory=list)


class OutcomeRun(BaseModel):
    """``outcomeRun`` of ``GET /v1/outcomes/runs/{id}``. ``interactive`` marks an item run.

    ``revision_of_run_id`` is set on a revision of a finished run (the run it started from);
    ``revisions`` lists the revisions started from this run, newest first (at most 20);
    ``revisable`` is true for a finished interactive run where the deployment enables
    revisions. All three keep their defaults against a platform that does not send them.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    app_id: Optional[str] = Field(default=None, alias="appId")
    status: str
    interactive: bool = False
    revision_of_run_id: Optional[str] = Field(default=None, alias="revisionOfRunId")
    revisions: List[OutcomeRunRevisionRef] = Field(default_factory=list)
    revisable: bool = False
    outcome_slug: Optional[str] = Field(default=None, alias="outcomeSlug")
    outcome_version: Optional[str] = Field(default=None, alias="outcomeVersion")
    variant_slug: Optional[str] = Field(default=None, alias="variantSlug")
    inputs: Dict[str, Any] = Field(default_factory=dict)
    result: Optional[Dict[str, Any]] = None
    #: None while there is nothing to report (unfinished, failed earlier, or interactive).
    output_contract: Optional[OutcomeOutputContract] = Field(default=None, alias="outputContract")
    error_message: Optional[str] = Field(default=None, alias="errorMessage")
    error_code: Optional[str] = Field(default=None, alias="errorCode")
    estimated_acu: Optional[int] = Field(default=None, alias="estimatedACU")
    acu_consumed: Optional[float] = Field(default=None, alias="acuConsumed")
    started_at: Optional[str] = Field(default=None, alias="startedAt")
    completed_at: Optional[str] = Field(default=None, alias="completedAt")


class OutcomeRunResult(BaseModel):
    """One result of a successful run (``GET /v1/outcomes/runs/{id}/results``)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    key: str
    label: str
    kind: str
    value: Any = None
    auto_save: bool = Field(default=False, alias="autoSave")
    artifact_id: Optional[str] = Field(default=None, alias="artifactId")


class SavedOutcomeResult(BaseModel):
    """A result saved to Assets; repeats return the same ``artifact_id``."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    artifact_id: str = Field(alias="artifactId")
    app_id: str = Field(alias="appId")
    created: bool


#: Outcome run statuses at which the run is finished (matches sdk-js
#: ``TERMINAL_OUTCOME_RUN_STATUSES``). ``FAILED`` is terminal, not an error.
TERMINAL_OUTCOME_RUN_STATUSES = frozenset({"SUCCEEDED", "FAILED", "CANCELLED"})


class OutcomeRunEvent(BaseModel):
    """One entry of an interactive run's durable trail (``GET /v1/outcomes/runs/{id}/events``)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str
    type: str
    actor_type: str = Field(alias="actorType")
    actor_id: Optional[str] = Field(default=None, alias="actorId")
    item_id: Optional[str] = Field(default=None, alias="itemId")
    data: Optional[Dict[str, Any]] = None
    created_at: str = Field(alias="createdAt")


# ─── Error hierarchy ────────────────────────────────────────────────────────


class WhizuraiError(Exception):
    """Base exception for the Whizurai SDK."""



class AuthenticationError(WhizuraiError):
    """Authentication or authorization failure (401/403)."""



class NotFoundError(WhizuraiError):
    """Requested resource was not found (404)."""



class RateLimitError(WhizuraiError):
    """Rate limit exceeded (429)."""



class ValidationError(WhizuraiError):
    """Request validation error (400/422). ``response`` is the error body when the
    server sent one, e.g. ``response["details"]["issues"]`` for a draft that does not
    pass the publish check."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        response: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.response = response



class APIError(WhizuraiError):
    """General API error carrying status code and response body."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        response: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.response = response


class NetworkError(WhizuraiError):
    """Network connectivity error."""



class TimeoutError(WhizuraiError):
    """Request timeout error."""



# ─── video:multi-shot@v1 ────────────────────────────────────────────────────
#
# One continuous video generated from an ordered list of shots, optionally
# holding named subjects consistent across every shot. It is not several clips
# stitched together, and it is billed as one task.
#
# These models are provider-neutral. Nothing here names a model or a provider's
# field vocabulary — a caller that writes provider reference syntax into a shot
# prompt has leaked the provider into product code, and will break the first
# time routing picks a different one.

#: Capability slug, for ``client.capabilities.run(...)``.
VIDEO_MULTI_SHOT = "video:multi-shot"


class VideoShot(BaseModel):
    """One shot of a multi-shot generation.

    List order IS shot order, all the way to the provider. Nothing re-sorts it.
    """

    prompt: str = Field(
        ...,
        description=(
            "What happens in this shot. May address a registered subject by its "
            "bare token (e.g. 'hero_pet'); the platform applies provider syntax."
        ),
    )
    duration_seconds: float = Field(
        ..., alias="durationSeconds", description="Length of this shot in seconds"
    )

    model_config = ConfigDict(populate_by_name=True)


class SubjectReference(BaseModel):
    """A named subject whose identity must survive the whole generation."""

    token: str = Field(
        ..., description="How shot prompts address this subject, e.g. 'hero_pet'"
    )
    description: Optional[str] = Field(
        default=None, description="Short factual description of the subject"
    )
    image_urls: List[str] = Field(
        ...,
        alias="imageUrls",
        description=(
            "Images establishing this subject's appearance. The routed model "
            "declares how many it needs (Kling 3.0 requires 2-4) and the platform "
            "refuses an out-of-range set before the task is billed."
        ),
    )

    model_config = ConfigDict(populate_by_name=True)


class VideoMultiShotInput(BaseModel):
    """Input for ``video:multi-shot@v1``."""

    start_image_url: Optional[str] = Field(
        default=None,
        alias="startImageUrl",
        description="The frame the sequence opens on",
    )
    shots: List[VideoShot] = Field(
        ..., description="Ordered shots; the routed model declares the maximum"
    )
    subject_references: Optional[List[SubjectReference]] = Field(
        default=None,
        alias="subjectReferences",
        description="Named subjects to keep consistent across shots",
    )
    aspect_ratio: Optional[str] = Field(default=None, alias="aspectRatio")
    resolution: Optional[str] = Field(default=None)
    audio: Optional[bool] = Field(
        default=None, description="Generate audio with the video; defaults to false"
    )

    model_config = ConfigDict(populate_by_name=True)


class VideoMultiShotOutput(BaseModel):
    """Output of ``video:multi-shot@v1``."""

    video: str = Field(..., description="The single sequenced video")

    model_config = ConfigDict(extra="allow")


def total_duration_seconds(shots: List[VideoShot]) -> float:
    """Seconds the request will bill for: the sum of the shot durations.

    Providers bill per second of generated output, so this is the number that
    decides cost — not the shot count.
    """
    return sum(shot.duration_seconds for shot in shots)


# ─── speech:synthesize ───────────────────────────────────────────────────────
#
# Text to speech on the local fleet. Asynchronous: ``capabilities.run`` returns
# a run and the audio is an artifact. No new endpoint. The capability is
# flag-gated on the platform (``ENABLE_SPEECH_SYNTHESIS``) and ships as draft.
# Shapes are flat and camelCase on the wire; the platform rejects unknown
# fields, so serialize with ``model_dump(by_alias=True, exclude_none=True)``.

#: Capability slug, for ``client.capabilities.run(...)``.
SPEECH_SYNTHESIZE = "speech:synthesize"

#: ``qwen3-tts`` (Qwen3-TTS 1.7B Base) clones a voice from a reference
#: recording plus its exact transcript; it has no preset voices.
#: ``qwen3-tts-design`` (Qwen3-TTS 1.7B VoiceDesign, capability v3) makes a
#: voice from a description in words and reads no recording. ``chatterbox-vc``
#: (Chatterbox voice conversion, capability v4) is speech to speech: it
#: re-voices a recorded performance in the voice of a reference recording and
#: reads no text aloud.
SpeechEngine = Literal[
    "kokoro", "chatterbox", "chatterbox-vc", "qwen3-tts", "qwen3-tts-design"
]

#: ``interactive`` is deliberately absent: a call over this capability is never
#: one a person is waiting on inside a request.
SpeechPriority = Literal["production", "batch", "backfill"]


class SpeechSynthesizeInput(BaseModel):
    """Input for ``speech:synthesize@v4``."""

    text: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description=(
            "Plain UTF-8 text, no SSML. Each engine has a tighter cap (see the "
            "capability's experienceMeta); over the cap is refused, never truncated. "
            "chatterbox-vc: the words spoken in the performance; nothing reads "
            "them aloud, they are what the word timing is measured against."
        ),
    )
    engine: SpeechEngine
    voice: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=64,
        description=(
            "kokoro: REQUIRED preset id, e.g. 'af_heart'. Every other engine: "
            "not accepted."
        ),
    )
    voice_description: Optional[str] = Field(
        default=None,
        alias="voiceDescription",
        min_length=1,
        max_length=600,
        description=(
            "qwen3-tts-design: REQUIRED, and the only voice option it takes. The "
            "voice in words (register, age, pace, accent, attitude). Another seed "
            "gives another speaker. Every other engine: not accepted."
        ),
    )
    reference_audio_artifact_id: Optional[str] = Field(
        default=None,
        alias="referenceAudioArtifactId",
        min_length=1,
        max_length=64,
        description=(
            "Reference voice, an artifact owned by the calling app. chatterbox: "
            "optional. qwen3-tts, chatterbox-vc: REQUIRED (for chatterbox-vc it is "
            "the voice the performance is re-spoken in). kokoro, qwen3-tts-design: "
            "not accepted."
        ),
    )
    performance_audio_artifact_id: Optional[str] = Field(
        default=None,
        alias="performanceAudioArtifactId",
        min_length=1,
        max_length=64,
        description=(
            "chatterbox-vc: REQUIRED. The recorded performance to re-voice, an "
            "artifact owned by the calling app (PCM WAV, 1 to 30 seconds by "
            "default). The result keeps its timing and delivery. Must not be the "
            "same artifact as the reference. Every other engine: not accepted."
        ),
    )
    reference_text: Optional[str] = Field(
        default=None,
        alias="referenceText",
        min_length=1,
        max_length=2000,
        description=(
            "qwen3-tts: REQUIRED. The exact transcript of the reference recording "
            "(NFC-normalised by the platform). Every other engine: not accepted."
        ),
    )
    speed: Optional[float] = Field(
        default=None, ge=0.5, le=2, description="kokoro only (not qwen3-tts)"
    )
    exaggeration: Optional[float] = Field(
        default=None, ge=0.25, le=2, description="chatterbox only (not qwen3-tts)"
    )
    cfg_weight: Optional[float] = Field(
        default=None, alias="cfgWeight", ge=0, le=1, description="chatterbox only (not qwen3-tts)"
    )
    seed: Optional[int] = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
        description="Best effort; the result reports seedApplied",
    )
    priority: Optional[SpeechPriority] = Field(
        default=None, description="Fleet class; the platform default is 'batch'"
    )

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class SpeechWarning(BaseModel):
    """A non-fatal note on a successful synthesis. Never changes success."""

    code: str
    message: str

    model_config = ConfigDict(extra="allow")


class SpeechWordTiming(BaseModel):
    """One spoken word of the synthesized audio.

    ``[char_start, char_end)`` is the word's span in the text as sent (NFC,
    trimmed). There is no word text: the result never echoes the input.
    """

    start_ms: int = Field(..., alias="startMs")
    end_ms: int = Field(..., alias="endMs")
    char_start: int = Field(..., alias="charStart")
    char_end: int = Field(..., alias="charEnd")

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class SpeechTimingProvenance(BaseModel):
    """How ``words`` was established.

    ``engine``: the engine's own timestamps (kokoro). ``aligned``: a forced
    alignment of the text to the audio.
    """

    source: Literal["engine", "aligned"]
    #: The aligner model for ``aligned``; ``None`` for engine timing.
    model: Optional[str] = None
    #: Mean per-character alignment probability; ``None`` when not measured.
    confidence: Optional[float] = None

    model_config = ConfigDict(extra="allow")


class SpeechSynthesizeResult(BaseModel):
    """Output of ``speech:synthesize@v4`` (the audio artifact's metadata).

    Everything under "what actually served" comes from the executing worker,
    never from the request or the alias. There is no worker name and no echo of
    the text.
    """

    url: str = Field(
        ..., description="Storage URL; a bearer capability, do not forward credentials"
    )
    storage_key: str = Field(..., alias="storageKey")
    content_type: Literal["audio/wav"] = Field(..., alias="contentType")
    size_bytes: int = Field(..., alias="sizeBytes")
    sha256: str

    duration_ms: int = Field(..., alias="durationMs")
    sample_rate: int = Field(
        ..., alias="sampleRate", description="Reported, not promised: read it"
    )
    channels: Literal[1]
    bit_depth: Literal[16] = Field(..., alias="bitDepth")

    served_engine: SpeechEngine = Field(..., alias="servedEngine")
    #: Preset id, ``chatterbox-default``, ``reference`` (chatterbox with a
    #: reference, and always for qwen3-tts and chatterbox-vc) or ``designed``
    #: (always for qwen3-tts-design).
    served_voice: str = Field(..., alias="servedVoice")
    served_model: str = Field(..., alias="servedModel")
    model_revision: Optional[str] = Field(default=None, alias="modelRevision")
    runtime: str
    device_observed: Optional[str] = Field(default=None, alias="deviceObserved")
    #: ``perth`` for chatterbox and chatterbox-vc; ``None`` for kokoro and both
    #: qwen engines.
    watermark: Optional[Literal["perth"]] = None
    seed_applied: Optional[int] = Field(default=None, alias="seedApplied")
    attributable: bool
    #: Lowercase hex SHA-256 of the reference audio the worker conditioned on.
    #: ``None`` when no reference was used (or an older worker); never ``None``
    #: for qwen3-tts or chatterbox-vc (the platform refuses that commit as
    #: output_unverifiable).
    reference_audio_sha256: Optional[str] = Field(default=None, alias="referenceAudioSha256")
    #: SHA-256 of the UTF-8 reference transcript (after NFC). ``None`` when none.
    reference_text_sha256: Optional[str] = Field(default=None, alias="referenceTextSha256")

    job_id: str = Field(..., alias="jobId")
    input_chars: int = Field(..., alias="inputChars")
    wall_ms: Optional[int] = Field(default=None, alias="wallMs")
    warnings: List[SpeechWarning] = Field(default_factory=list)
    #: Word timing for read-along. ``None`` (or absent, from an older
    #: platform) when no timing was established.
    words: Optional[List[SpeechWordTiming]] = None
    #: How ``words`` was established; ``None`` exactly when ``words`` is.
    timing: Optional[SpeechTimingProvenance] = None

    model_config = ConfigDict(populate_by_name=True, extra="allow")


# ─── Direct inference: embeddings + rerank ──────────────────────────────────
#
# Wire shapes for ``POST /v1/embeddings`` and ``POST /v1/rerank``; field names
# match the wire (snake_case) and mirror ``@whizurai/types/inference``.
#
# Provenance (``whizai``) is optional everywhere: older, non-fleet embedding
# models (e.g. ``nomic-embed-text``) answer without it. Treat a missing
# ``embedding_space`` as "comparable with nothing", never as a wildcard.

#: Pinned alias for the recommended fleet embedding model.
RECOMMENDED_EMBEDDING_MODEL = "embedding-qwen3-0.6b-v1"
#: Pinned alias for the recommended fleet rerank model.
RECOMMENDED_RERANK_MODEL = "rerank-qwen3-0.6b-v1"
#: Maximum inputs per ``POST /v1/embeddings`` call.
EMBEDDINGS_MAX_INPUTS = 128
#: Maximum documents per ``POST /v1/rerank`` call.
RERANK_MAX_DOCUMENTS = 64


class InferenceWorker(BaseModel):
    """The worker that executed a request, when attributable."""

    model_config = ConfigDict(extra="allow")

    id: str
    name: str


class InferenceProvenance(BaseModel):
    """Execution attribution shared by embeddings and rerank responses."""

    model_config = ConfigDict(extra="allow", protected_namespaces=())

    provider: Optional[str] = None
    runtime: Optional[str] = None
    execution: Optional[str] = None
    worker: Optional[InferenceWorker] = None
    model: Optional[str] = None
    model_revision: Optional[str] = None
    prompt_contract: Optional[str] = None
    #: ``False`` when the gateway could not establish which worker/model served it.
    attributable: Optional[bool] = None


class EmbeddingProvenance(InferenceProvenance):
    """Embedding provenance; ``embedding_space`` identifies the vector space."""

    dimensions: Optional[int] = None
    normalized: Optional[bool] = None
    #: ``model:revision:dimensions:normalization:prompt_contract``. Vectors are
    #: comparable only when these strings are identical.
    embedding_space: Optional[str] = None


class EmbeddingData(BaseModel):
    model_config = ConfigDict(extra="allow")

    object: str = "embedding"
    index: int
    embedding: List[float]


class EmbeddingsResponse(BaseModel):
    """Response of ``POST /v1/embeddings``."""

    model_config = ConfigDict(extra="allow")

    object: str = "list"
    data: List[EmbeddingData]
    model: str
    usage: Optional[Dict[str, Any]] = None
    whizai: Optional[EmbeddingProvenance] = None

    @property
    def embedding_space(self) -> Optional[str]:
        """Shortcut for ``whizai.embedding_space`` (``None`` when absent)."""
        return self.whizai.embedding_space if self.whizai else None


class RerankResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    index: int
    #: ``None`` only in a degraded (fallback) response.
    relevance_score: Optional[float] = None


class RerankResponse(BaseModel):
    """Response of ``POST /v1/rerank``, or a degraded fallback.

    ``degraded`` is ``True`` only when ``fallback="original-order"`` was used
    and the reranker was unavailable; then ``results`` are in original order
    with ``relevance_score=None`` and ``reason``/``error`` explain why.
    """

    model_config = ConfigDict(extra="allow", arbitrary_types_allowed=True)

    id: Optional[str] = None
    model: str
    results: List[RerankResult]
    usage: Optional[Dict[str, Any]] = None
    whizai: Optional[InferenceProvenance] = None
    degraded: bool = False
    #: ``timeout``, ``network_error`` or ``http_<status>`` when degraded.
    reason: Optional[str] = None
    #: The underlying exception when degraded (excluded from serialization).
    error: Optional[Exception] = Field(default=None, exclude=True)


# ─── Direct inference: audio transcription ──────────────────────────────────
#
# Wire shape of model-router ``POST /v1/audio/transcriptions``
# (``AudioTranscriptionResponse`` in services/model-router/src/models.py).
# There is no ``whizai`` block: attribution is ``provider`` and ``model``.

#: Output formats; the server default is ``verbose_json`` (with segments).
TranscriptionResponseFormat = Literal["json", "text", "srt", "verbose_json", "vtt"]


class TranscriptionSegment(BaseModel):
    model_config = ConfigDict(extra="allow")

    text: str
    #: Seconds.
    start: float
    #: Seconds.
    end: float
    #: 0..1 (converted from Whisper's avg_logprob), ``None`` when unknown.
    confidence: Optional[float] = None


class AudioEvent(BaseModel):
    """One laugh heard in a recording."""

    model_config = ConfigDict(extra="allow")

    #: ``laughter`` is the only kind today.
    kind: str
    #: Seconds from the start of the recording.
    start: float
    #: Seconds.
    end: float
    #: 0..1: the peak within the event.
    confidence: float


class AudioEventsResponse(BaseModel):
    """Response of ``POST /v1/audio/events``. No laughs is an empty ``events``."""

    model_config = ConfigDict(extra="allow", protected_namespaces=())

    events: List[AudioEvent]
    #: Length of the recording in seconds.
    duration: float
    provider: str
    model: str
    processing_seconds: Optional[float] = None


class AudioTranscriptionResponse(BaseModel):
    """Response of ``POST /v1/audio/transcriptions``."""

    model_config = ConfigDict(extra="allow", protected_namespaces=())

    text: str
    language: Optional[str] = None
    #: Audio duration in seconds.
    duration: Optional[float] = None
    #: Present for ``verbose_json``.
    segments: Optional[List[TranscriptionSegment]] = None
    #: Provider that served it (e.g. ``vllm``, ``openai``).
    provider: str
    #: Model that served it.
    model: str
    request_id: Optional[str] = None


# ─── Gateway inference: POST /v1/generate/text, POST /v1/images/describe ────
# Mirrors @whizurai/types/gateway-inference; keep the two in lockstep.


ExecutionPolicy = Literal["fleet-required", "fleet-preferred", "fleet-disabled", "fleet-then-hosted", "hosted-first"]
"""Where a text request may run (``metadata["executionPolicy"]`` / ``x-execution-policy``).

``fleet-then-hosted`` runs on the fleet as ``fleet-required``. After a fleet
decline, an app opted in on WhizAI's side may have an ``interactive``,
non-streamed text request answered by a hosted model; ``execution["execution"]``
is then ``"hosted"`` with ``provider``, ``served_model``,
``fleet_declined_reason``, ``hosted_fallback`` and ``cost_usd`` (``None`` when
unknown). An opt-in may also name ``production``, and ``describe_image`` honours it
under its own opt-in. For any other app or class it is exactly ``fleet-required``.
"""


class GenerateTextChoice(BaseModel):
    """One choice of ``POST /v1/generate/text``."""

    model_config = ConfigDict(extra="allow")

    text: str
    index: int = 0
    #: The runtime's reason; ``length`` means the answer was truncated.
    finish_reason: Optional[str] = None


class GenerateTextResponse(BaseModel):
    """Response of the gateway's ``POST /v1/generate/text``."""

    model_config = ConfigDict(extra="allow", protected_namespaces=())

    id: Optional[str] = None
    object: Optional[str] = None
    created: Optional[int] = None
    #: The model that served the request, not necessarily the one requested.
    model: str
    provider: Optional[str] = None
    choices: List[GenerateTextChoice]
    usage: Optional[Dict[str, int]] = None
    #: Where it executed (``execution`` fleet|direct|hosted, ``runtime``, ``fleet_job_id``;
    #: a hosted answer adds ``provider``, ``served_model``, ``fleet_declined_reason``,
    #: ``hosted_fallback``, ``cost_usd``, ``provider_credits``; ``provider`` is e.g.
    #: ``openai`` or ``kieai``). ``None`` means unattributed: do not infer a
    #: tier from its absence.
    execution: Optional[Dict[str, Any]] = None


class DescribeImageResponse(BaseModel):
    """Response of the gateway's ``POST /v1/images/describe``."""

    model_config = ConfigDict(extra="allow", protected_namespaces=(), populate_by_name=True)

    description: str
    #: Provider adapter that served the request (e.g. ``ollama``).
    provider: str
    #: The model that served the request.
    model: str
    request_id: Optional[str] = Field(None, alias="requestId")
    #: Wall-clock seconds.
    response_time: Optional[float] = Field(None, alias="responseTime")
    usage: Optional[Dict[str, int]] = None
    #: Execution attribution (endpoint, runtime, fleet job, worker) where known. With
    #: ``metadata={"executionPolicy": "fleet-then-hosted"}`` from an app opted in on
    #: WhizAI's side (``HOSTED_VISION_FALLBACK_BY_APP``), a hosted answer carries the same
    #: fields as ``GenerateTextResponse.execution`` and ``provider``/``model`` name it.
    metadata: Optional[Dict[str, Any]] = None


class TranscriptionPendingError(WhizuraiError):
    """A ``202 {jobId, state}`` answer: the transcription is still owed.

    Only possible with ``metadata={"idempotencyKey": ...}``. Re-send the same
    request to re-attach.
    """

    def __init__(self, job_id: Optional[str], state: Optional[str]):
        super().__init__(
            f"Transcription still running (job {job_id}, state {state}); "
            "re-send the same request to re-attach."
        )
        self.job_id = job_id
        self.state = state


class EmbeddingSpaceError(WhizuraiError):
    """Two embedding spaces differ, or one is missing/not fully attributed."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def embedding_space_of(source: Any) -> Optional[str]:
    """Extract ``embedding_space`` from a string, provenance, response or dict."""
    if source is None:
        return None
    if isinstance(source, str):
        return source
    if isinstance(source, EmbeddingsResponse):
        return source.embedding_space
    if isinstance(source, EmbeddingProvenance):
        return source.embedding_space
    if isinstance(source, dict):
        if "whizai" in source:
            whizai = source.get("whizai") or {}
            return whizai.get("embedding_space") if isinstance(whizai, dict) else None
        return source.get("embedding_space")
    return None


def _known_space(space: Optional[str], label: str) -> str:
    if not isinstance(space, str) or not space.strip():
        raise EmbeddingSpaceError(
            f"Embedding space {label} is missing; refusing to compare vectors of unknown origin.",
            "EMBEDDING_SPACE_UNKNOWN",
        )
    if "unknown" in space.lower():
        raise EmbeddingSpaceError(
            f"Embedding space {label} is not fully attributed ({space}); refusing to compare.",
            "EMBEDDING_SPACE_UNKNOWN",
        )
    return space


def assert_same_embedding_space(a: Any, b: Any) -> str:
    """Raise :class:`EmbeddingSpaceError` unless ``a`` and ``b`` name the same,
    fully-known embedding space. Returns the shared space string.

    Never compare vectors across ``embedding_space`` values.
    """
    left = _known_space(embedding_space_of(a), "A")
    right = _known_space(embedding_space_of(b), "B")
    if left != right:
        raise EmbeddingSpaceError(
            f"Embedding spaces differ: {left!r} vs {right!r}. "
            "Vectors from different spaces are not comparable.",
            "EMBEDDING_SPACE_MISMATCH",
        )
    return left


# ── image:generate@v4 ───────────────────────────────────────────────────────
#
# Images from a prompt. Run it with ``client.capabilities.run(IMAGE_GENERATE, ...)``;
# the images are artifacts. v4 adds an optional reference image, honoured only where
# the app's images run on the local fleet: the render STARTS from it (img2img,
# denoise = 1 - strength). About 0.3 borrows its palette, light and mood for a new
# picture; about 0.6 keeps its composition. Anywhere else it is refused, never
# ignored. Serialize with ``model_dump(by_alias=True, exclude_none=True)``.

#: Capability slug, for ``client.capabilities.run(...)``.
IMAGE_GENERATE = "image:generate"

ImageGenerateSize = Literal["1024x1024", "1024x1792", "1792x1024", "512x512", "256x256"]
ImageGenerateReferenceContentType = Literal["image/png", "image/jpeg", "image/webp"]


class ImageGenerateInput(BaseModel):
    """Input for ``image:generate@v4``. Send at most one reference source, always with ``reference_strength``."""

    prompt: str = Field(..., min_length=1, max_length=2000)
    size: Optional[ImageGenerateSize] = None
    quality: Optional[Literal["standard", "hd"]] = Field(
        default=None, description="'hd' is refused on the fleet"
    )
    n: Optional[int] = Field(default=None, ge=1, le=4)
    seed: Optional[int] = Field(default=None, ge=0, le=4_294_967_295)
    # A catalogue id from GET /v1/model-router/catalog (operation image_generate); None: the default.
    model: Optional[str] = None
    provider: Optional[str] = None
    reference_image_url: Optional[str] = Field(
        default=None, alias="referenceImageUrl", max_length=2048,
        description="An http(s) link the platform copies into its own storage",
    )
    reference_image_artifact_id: Optional[str] = Field(
        default=None, alias="referenceImageArtifactId", min_length=1, max_length=64,
        description="An image artifact owned by the calling app",
    )
    reference_image_base64: Optional[str] = Field(
        default=None, alias="referenceImageBase64", max_length=11_184_812,
        description="Base64 of a PNG, JPEG or WebP, at most 8 MiB decoded",
    )
    reference_image_content_type: Optional[ImageGenerateReferenceContentType] = Field(
        default=None, alias="referenceImageContentType",
    )
    reference_strength: Optional[float] = Field(
        default=None, alias="referenceStrength", ge=0.05, le=0.95,
        description="How much of the reference survives; required with a reference",
    )

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    @model_validator(mode="after")
    def _one_reference(self) -> "ImageGenerateInput":
        sources = [v for v in (self.reference_image_url, self.reference_image_artifact_id, self.reference_image_base64) if v is not None]
        if len(sources) > 1:
            raise ValueError("send one reference image source")
        if sources and self.reference_strength is None:
            raise ValueError("reference_strength is required with a reference image")
        if not sources and self.reference_strength is not None:
            raise ValueError("reference_strength needs a reference image")
        if (self.reference_image_base64 is None) != (self.reference_image_content_type is None):
            raise ValueError("reference_image_base64 and reference_image_content_type go together")
        return self


class ImageGenerateReference(BaseModel):
    """What a referenced image started from, as the runtime reported it (artifact ``metadata.reference``)."""

    sha256: str
    strength: float

    model_config = ConfigDict(extra="allow")


class PrivateStorageDetails(BaseModel):
    access: Literal["private-signed-v1"]
    ready: Literal[True]
    grant_seconds: int = Field(alias="grantSeconds")


class PrivateStoragePolicy(BaseModel):
    """Verified private storage for the API key's application; unavailable storage raises."""
    storage: PrivateStorageDetails
