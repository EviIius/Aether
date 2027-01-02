from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    field_validator,
    model_validator,
)

from .config import VERSION


class ImageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: str = Field(pattern=r"^[A-Za-z0-9_-]{8,100}$")
    prompt: str = Field(min_length=1, max_length=4000)
    seed: int = Field(ge=0, le=4294967295)
    parent_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")


class ImageReference(BaseModel):
    id: str
    chat_id: str
    available: bool
    original_bytes: int
    working_bytes: int
    width: int
    height: int
    original_format: str
    created_at: str


class ImageReferenceFromJob(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_job_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class ImageJob(BaseModel):
    id: str
    parent_id: str | None = None
    prompt: str
    seed: int
    state: Literal[
        "queued",
        "preparing",
        "running",
        "cancelling",
        "cancelled",
        "complete",
        "failed",
        "interrupted",
    ]
    stage: str
    completed_steps: int
    steps: int = 4
    error: str | None = None
    created_at: str
    updated_at: str
    image_bytes: int = 0
    metadata_bytes: int = 0
    sha256: str | None = None
    origin: "ImageOrigin | None" = None
    elapsed_seconds: float | None = None
    mode: Literal["generate", "edit"] = "generate"
    reference: ImageReference | None = None
    export_bytes: int = 0


class ImageOrigin(BaseModel):
    chat_id: str
    message_id: str
    title: str | None = None
    deleted: bool = False


class ChatImageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: str = Field(pattern=r"^[A-Za-z0-9_-]{8,100}$")
    prompt: str = Field(min_length=1, max_length=4000)
    count: int = Field(ge=1, le=3)
    seeds: list[Annotated[int, Field(strict=True, ge=0, le=4294967295)]] = Field(
        min_length=1, max_length=3
    )
    parent_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")
    source_job_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")
    reference_id: str | None = Field(None, pattern=r"^[a-f0-9]{32}$")

    @model_validator(mode="after")
    def valid_images(self) -> "ChatImageCreate":
        if len(self.seeds) != self.count or not self.prompt.strip():
            raise ValueError("Provide a prompt and one seed for each image.")
        if self.reference_id and self.count != 1:
            raise ValueError("An edit uses one reference and creates one image.")
        return self


class ChatImageRetry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: str = Field(pattern=r"^[A-Za-z0-9_-]{8,100}$")
    seeds: list[Annotated[int, Field(strict=True, ge=0, le=4294967295)]] = Field(
        min_length=1, max_length=3
    )


class ChatImageResponse(BaseModel):
    user: "Message | None" = None
    assistant: "Message"


class ImageStorage(BaseModel):
    outputs: int
    versions: int
    image_bytes: int
    metadata_bytes: int
    manifest_bytes: int
    database_bytes: int
    backup_bytes: int
    free_bytes: int
    references: int = 0
    reference_bytes: int = 0
    reference_metadata_bytes: int = 0
    export_bytes: int = 0
    measurement_bytes: int = 0


class ImageStatus(BaseModel):
    available: bool
    reason: str | None = None
    model: str = "FLUX.2 klein 4B"
    width: int = 1024
    height: int = 1024
    steps: int = 4
    quantization: int = 8
    cache_limit_bytes: int = 1073741824
    editing_available: bool = False


class ImageSnapshot(BaseModel):
    jobs: list[ImageJob]
    storage: ImageStorage


class ImageChange(BaseModel):
    job: ImageJob
    storage: ImageStorage


class ImageClear(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: Literal[True]


class Health(BaseModel):
    ok: bool = True
    version: str = VERSION


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Parameters(Input):
    temperature: float | None = Field(None, ge=0, le=2)
    top_p: float | None = Field(None, ge=0, le=1)
    top_k: int | None = Field(None, ge=1, le=200)
    max_tokens: int | None = Field(None, ge=1, le=32768)
    seed: int | None = None
    reasoning: str | None = None


class ConnectionCreate(Input):
    kind: Literal["ollama"] = "ollama"
    name: str = "Ollama on this Mac"
    base_url: str = "http://127.0.0.1:11434"
    api_key: str | None = None
    force: bool = False


class ConnectionPatch(Input):
    name: str | None = None
    base_url: str | None = None
    enabled: bool | None = None
    max_concurrent: int | None = Field(None, ge=1, le=8)
    keep_alive: str | None = None


class Connection(BaseModel):
    id: str
    kind: Literal["ollama"] = "ollama"
    name: str
    base_url: str
    enabled: bool = True
    has_api_key: bool = False
    max_concurrent: int = 1
    keep_alive: str = "30m"
    reachable: bool | None = None
    model_count: int | None = None
    latency_ms: float | None = None


class Detection(BaseModel):
    kind: Literal["ollama"] = "ollama"
    base_url: str
    reachable: bool
    model_count: int = 0
    error: str | None = None


class ReasoningCaps(BaseModel):
    options: list[str]
    default: str | None = None


class ModelInfo(BaseModel):
    connection_id: str
    model_id: str
    display_name: str
    family: str | None = None
    params: str | None = None
    quant: str | None = None
    size_bytes: int | None = None
    context_max: int | None = None
    context_limit: int | None = None
    context_length: int | None = None
    context_grows: bool | None = None  # Whether it takes memory only as a chat fills it.
    vision: bool | None = None
    tools: bool | None = None
    reasoning: ReasoningCaps | None = None
    loaded: bool | None = None
    loaded_bytes: int | None = None
    chat_capable: bool = True
    hidden: bool = False
    embedding: bool = False
    speech: bool | None = None  # Reads text aloud, in one of its voices.
    voices: list[str] | None = None
    params_defaults: dict[str, Any] = Field(default_factory=dict)


class ModelAction(Input):
    connection_id: str
    model_id: str
    context_length: int | None = Field(None, ge=1024)


class ModelPrefs(ModelAction):
    display_name: str | None = None
    params: Parameters | None = None
    vision_override: bool | None = None
    hidden: bool | None = None


class PresetCreate(Input):
    name: str = Field(min_length=1, max_length=80)
    system_prompt: str | None = None
    params: Parameters = Field(default_factory=lambda: Parameters.model_validate({}))


class PresetPatch(Input):
    name: str | None = Field(None, min_length=1, max_length=80)
    system_prompt: str | None = None
    params: Parameters | None = None
    position: int | None = Field(None, ge=0)


class Preset(BaseModel):
    id: str
    name: str
    system_prompt: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    position: int
    created_at: str
    updated_at: str


ProjectIcon = Literal[
    "folder",
    "briefcase",
    "home",
    "book",
    "school",
    "code",
    "chart",
    "money",
    "plane",
    "car",
    "health",
    "fitness",
    "food",
    "garden",
    "tools",
    "art",
    "music",
    "game",
    "people",
    "notes",
]
ProjectColor = Literal["gray", "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink"]


class FolderCreate(Input):
    name: str = Field(min_length=1, max_length=80)
    instructions: str = Field(default="", max_length=8000)
    icon: ProjectIcon | None = None
    color: ProjectColor | None = None


class FolderPatch(Input):
    name: str | None = Field(None, min_length=1, max_length=80)
    position: int | None = Field(None, ge=0)
    instructions: str | None = Field(None, max_length=8000)
    icon: ProjectIcon | None = None
    color: ProjectColor | None = None


class Folder(BaseModel):
    """A project (SPEC §F22): chats, with the instructions and files that go along with them.
    A folder is one that has neither."""

    id: str
    name: str
    position: int
    count: int = 0
    files: int = 0
    instructions: str = ""
    icon: ProjectIcon | None = None
    color: ProjectColor | None = None
    created_at: str
    updated_at: str


class ProjectFile(BaseModel):
    """A file of a project: a Library document, as its chats have it."""

    id: str
    filename: str
    mime_type: str
    bytes: int
    pages: int | None = None
    tokens: int = 0
    status: Literal["reading", "ready", "failed"]
    problem: str | None = None  # Why it couldn't be read.
    along: bool = False  # In full with every message. Otherwise it's looked up when needed.
    shared: bool = False  # In the Library too, for every chat.
    created_at: str


class Project(Folder):
    """A project's own page: its folder with its files."""

    documents: list[ProjectFile] = Field(default_factory=list)
    tokens: int = 0  # What goes along with every message: the instructions and short files.
    looked_up: bool = True  # Long files can be searched by meaning, not only by their words.


class ProjectAdd(Input):
    """Files of the Library that a project uses too."""

    document_ids: list[str] = Field(min_length=1, max_length=100)


class ProjectText(Input):
    """Words typed or pasted into a project, kept as a file."""

    title: str = Field(default="", max_length=120)
    text: str = Field(min_length=1, max_length=400_000)


class BackupStatus(BaseModel):
    last_at: str | None = None
    count: int = 0
    bytes: int = 0
    warning: str | None = None


class LibraryScope(Input):
    collection_ids: list[str] = Field(default_factory=list, max_length=100)


class ChatCreate(Input):
    folder_id: str | None = None  # The project it starts in.
    preset_id: str | None = None
    connection_id: str | None = None
    model_id: str | None = None
    web_enabled: bool | None = None


class ReadAhead(ChatCreate):
    """A chat he begins to type or talk in: one that's there, or how a new one would be."""

    chat_id: str | None = None
    system_prompt: str | None = None  # Of a new chat, when he has changed it already.
    spoken: bool = False  # He talks: his message will ask for no thinking.


class ChatPatch(Input):
    library_enabled: bool | None = None
    library_scope: LibraryScope | None = None
    folder_id: str | None = None
    title: str | None = Field(None, min_length=1, max_length=200)
    pinned: bool | None = None
    current_leaf_id: str | None = None
    connection_id: str | None = None
    model_id: str | None = None
    system_prompt: str | None = None
    params: Parameters | None = None
    web_enabled: bool | None = None


class Chat(BaseModel):
    library_enabled: bool = False
    library_scope: LibraryScope | None = None
    folder_id: str | None = None
    folder_name: str | None = None
    id: str
    title: str
    title_source: str = "fallback"
    connection_id: str | None = None
    model_id: str | None = None
    system_prompt: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    web_enabled: bool = False
    current_leaf_id: str | None = None
    pinned: bool = False
    created_at: str
    updated_at: str
    snippet: str | None = None


class ChatList(BaseModel):
    items: list[Chat]
    next_cursor: str | None = None


class DocumentInfo(BaseModel):
    source: Literal["pdf", "docx", "xlsx", "pptx"]
    pages: int | None
    chars: int
    token_estimate: int
    # A fillable PDF keeps its original so the form filler can fill a copy.
    form_fields: int = 0
    # Scanned pages whose text came from text recognition rather than the PDF itself.
    recognized_pages: int = 0


class DocumentText(BaseModel):
    text: str


class AttachmentExtensions(BaseModel):
    text: list[str] = Field(default_factory=list)
    document: list[str] = Field(default_factory=list)


class Attachment(BaseModel):
    id: str
    kind: Literal["image", "text", "audio"]
    filename: str
    mime_type: str
    bytes: int
    transcript: "TranscriptInfo | None" = None
    audio_available: bool = True
    document: DocumentInfo | None = None
    origin: str | None = None  # Picked by name: the file it is, for the reader ("doc:…").


class MessageModel(BaseModel):
    connection_id: str
    model_id: str
    display_name: str


class CleanupInfo(BaseModel):
    status: Literal["running", "ready", "failed"]
    model: MessageModel | None = None
    chunks: int = 0
    done: int = 0
    kept_original: int = 0
    changed_words: int = 0
    elapsed_seconds: float | None = None
    error: ErrorDetail | None = None


class TranscriptInfo(BaseModel):
    status: Literal["queued", "transcribing", "ready", "failed", "cancelled"]
    channels: Literal["mix", "split"] = "mix"
    started_at: str | None = None
    error: ErrorDetail | None = None
    duration_seconds: float | None = None
    word_count: int | None = None
    token_estimate: int | None = None
    elapsed_seconds: float | None = None
    speed_x_realtime: float | None = None
    engine_model: str | None = None
    warnings: list[str] = Field(default_factory=list)
    correction_count: int = 0
    cleanup: CleanupInfo | None = None


class TranscriptSegment(BaseModel):
    start: float
    end: float
    speaker: str | None = None
    text: str
    raw_text: str


class Correction(BaseModel):
    found: str
    replaced_with: str
    count: int


class Transcript(BaseModel):
    attachment: Attachment
    text: str
    raw_text: str
    cleaned_text: str | None = None
    segments: list[TranscriptSegment]
    corrections: list[Correction]


class AudioStorage(BaseModel):
    files: int = 0
    bytes: int = 0
    active_files: int = 0


class TranscribeRequest(Input):
    channels: Literal["mix", "split"] = "mix"


class CleanupRequest(Input):
    connection_id: str
    model_id: str


class GlossaryRequest(Input):
    text: str


class Glossary(BaseModel):
    text: str
    terms: list[str]


class EngineCheck(BaseModel):
    name: str
    ok: bool
    detail: str
    blocking: bool


class TranscriptionStatus(BaseModel):
    configured: bool
    ready: bool
    version: str | None = None
    checks: list[EngineCheck] = Field(default_factory=list)
    glossary_terms: int = 0
    audio_extensions: list[str] = Field(default_factory=list)


class TranscriptionStartedData(BaseModel):
    started_at: str


class TranscriptionAttachmentData(BaseModel):
    attachment: Attachment


class CleanupProgressData(BaseModel):
    done: int
    total: int


class TranscriptionQueuedEvent(BaseModel):
    type: Literal["transcription.queued"]
    data: "QueuedData"


class TranscriptionStartedEvent(BaseModel):
    type: Literal["transcription.started"]
    data: TranscriptionStartedData


class TranscriptionAttachmentEvent(BaseModel):
    type: Literal[
        "transcription.done",
        "transcription.failed",
        "transcription.cancelled",
        "cleanup.started",
        "cleanup.done",
        "cleanup.failed",
    ]
    data: TranscriptionAttachmentData


class CleanupProgressEvent(BaseModel):
    type: Literal["cleanup.progress"]
    data: CleanupProgressData


class TranscriptionClosedEvent(BaseModel):
    type: Literal["stream.closed"]
    data: dict[str, Any]


class TranscriptionEvent(
    RootModel[
        Annotated[
            TranscriptionQueuedEvent
            | TranscriptionStartedEvent
            | TranscriptionAttachmentEvent
            | CleanupProgressEvent
            | TranscriptionClosedEvent,
            Field(discriminator="type"),
        ]
    ]
):
    @property
    def type(self) -> str:
        return self.root.type

    @property
    def data(self) -> dict[str, Any]:
        return dict(self.root.model_dump()["data"])


class Stats(BaseModel):
    reasoning_ms: float | None = None
    ttft_ms: float | None = None
    total_ms: float = 0
    prompt_tokens: int | None = None
    completion_tokens: int = 0
    tokens_per_sec: float = 0
    tokens_estimated: bool = True
    load_ms: float | None = None
    finish_reason: Literal["stop", "length", "stopped", "error"] = "stop"
    context_length: int = 8192
    dropped_message_count: int = 0
    params: dict[str, Any] = Field(default_factory=dict)


class Passage(BaseModel):
    page_start: int | None = None
    page_end: int | None = None
    source_url: str
    heading: str = ""
    ord: int
    text: str
    selection_applied: bool = False
    start: float | None = None  # Of a recording: when it was said, in seconds.
    end: float | None = None


class Source(BaseModel):
    n: int
    url: str
    title: str
    site_name: str
    domain: str
    published_at: str | None = None
    fetched_at: str
    kind: Literal["page", "snippet", "document", "recording"] = "page"
    document_id: str | None = None  # A file's, or a recording's.
    page_start: int | None = None
    page_end: int | None = None
    passages: list[Passage]
    cited: bool = False


class SelectionCondition(Input):
    property_word: str = Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z]+$")
    operator: Literal["gt", "gte", "lt", "lte", "eq", "ne", "occurred", "not_occurred"]
    value: float | None = Field(default=None, allow_inf_nan=False)


class WebInfo(BaseModel):
    status: Literal["used", "skipped", "failed"]
    freshness: Literal["any", "day", "week", "month", "year"] | None = None
    notice: ErrorDetail | None = None
    queries: list[str] = Field(default_factory=list)
    timings: dict[str, float] = Field(default_factory=dict)
    source_count: int = 0
    plan_fallback: bool = False
    providers: list[str] = Field(default_factory=list)
    ranking: str = "keyword"
    selection_condition: SelectionCondition | None = None


class WebRead(BaseModel):
    url: str
    title: str | None = None
    site_name: str | None = None
    status: Literal["used", "unused", "failed"]
    reason: str | None = None


class LibraryInfo(BaseModel):
    status: Literal["used", "skipped", "failed"]
    notice: ErrorDetail | None = None
    queries: list[str] = Field(default_factory=list)
    timings: dict[str, float] = Field(default_factory=dict)
    source_count: int = 0
    passage_count: int = 0


class AgentStep(BaseModel):
    """One host-run tool call, shown inline under the answer and kept with the message."""

    tool: str
    kind: Literal[
        "search",
        "read",
        "calculate",
        "time",
        "invalid",
        "limit",
        "note",
        "library",
        "transcript",
        "memory",
        "weather",
        "form",
        "page",
        "news",
        "project",
        "edit",
    ]
    label: str
    detail: str = ""
    status: Literal["running", "done", "failed", "skipped"] = "running"
    result: str = ""
    ms: float | None = None
    offset: int = 0
    sources: list[int] = Field(default_factory=list)
    code: str | None = None  # What a spreadsheet was asked, in SQL.


class AgentThought(BaseModel):
    """One stretch of thinking in an agent answer, placed so the app can show it where it
    happened: between the paragraphs and steps around it."""

    start: int = 0  # Where it begins in the message's reasoning.
    offset: int = 0  # How much of the answer was written before it.
    step: int = 0  # How many tool steps came before it.
    ms: float | None = None  # None while it lasts.
    findings: bool = False  # What a close reading put down, in Markdown, not what it thought.


class AgentInfo(BaseModel):
    tools: list[str] = Field(default_factory=list)
    steps: list[AgentStep] = Field(default_factory=list)
    thoughts: list[AgentThought] = Field(default_factory=list)
    model_calls: int = 0
    searches: int = 0
    reads: int = 0
    calculations: int = 0
    library_searches: int = 0
    project_calls: int = 0
    transcript_calls: int = 0
    recordings: bool = False  # What a project's chats said about a recording was read.
    invalid_calls: int = 0
    limit_reached: Literal["steps", "searches", "reads", "time", "context"] | None = None
    answered_early: bool = False
    loop_ms: float = 0


ResearchDepth = Literal["quick", "standard", "thorough"]
# What a message was sent with: picked by name in the message box, for that message alone.
MessageTool = Literal[
    "research", "search", "library", "recordings", "word", "excel", "powerpoint", "watch"
]


class ResearchQuestion(BaseModel):
    """One thing a research run looks into."""

    text: str
    state: Literal["waiting", "searching", "reading", "noting", "done", "skipped"] = "waiting"
    finding: str = ""  # The main thing learned, in a sentence.
    pages: int = 0
    sources: list[int] = Field(default_factory=list)
    added: bool = False  # Not in the plan: the notes showed it was missing.


class ResearchInfo(BaseModel):
    """Where a deep research answer stands, kept with it."""

    title: str = ""
    depth: ResearchDepth = "standard"
    state: Literal["planning", "planned", "looking", "checking", "writing", "proving", "done"] = (
        "planning"
    )
    starts_at: str | None = None  # When the plan starts by itself; none while it's changed.
    started_at: str | None = None
    finished_at: str | None = None
    questions: list[ResearchQuestion] = Field(default_factory=list)
    searches: int = 0
    pages: int = 0
    checked: int = 0  # Sentences checked against their sources, and how many were corrected.
    corrected: int = 0


class WatchInfo(BaseModel):
    """What a watch says in its chat: that it has begun, or that it happened."""

    first: bool = False
    what: str = ""
    now: str = ""


class RecordingRef(BaseModel):
    """A recording a message carries by reference (meeting notes), or asks about."""

    id: str
    filename: str
    title: str | None = None  # What its notes are titled, when it has some.
    duration_seconds: float | None = None
    chat_id: str | None = None  # The chat the recording itself was sent in, if any.


class AnswerDocument(BaseModel):
    """An answer that's a document: what its files are called, without an ending, and whether
    it's notes, which can be changed by asking."""

    name: str
    notes: bool = False


class MeetingAction(BaseModel):
    owner: str
    what: str
    when: str = ""


class MeetingNotes(BaseModel):
    """What was written down about a recording, and what stands in it."""

    chat_id: str
    message_id: str
    gist: str = ""
    decisions: list[str] = Field(default_factory=list)
    actions: list[MeetingAction] = Field(default_factory=list)


class Meeting(BaseModel):
    """A recording as the Meetings page shows it (SPEC §F24)."""

    id: str
    title: str  # Its notes' title, or its file name.
    filename: str
    at: str  # When it was recorded, or added when its name doesn't say.
    timed: bool = True  # False when only the day is known.
    added: bool = False  # `at` is when it reached Aether.
    duration_seconds: float | None = None
    words: int | None = None
    status: Literal["queued", "transcribing", "ready", "failed", "cancelled", "none"]
    chat_id: str | None = None
    message_id: str | None = None
    chat_title: str | None = None
    notes: MeetingNotes | None = None
    writing: bool = False  # Aether is writing its notes now.


class MeetingLine(BaseModel):
    n: int
    text: str
    speaker: str = ""
    start: float | None = None
    end: float | None = None


class MeetingDetail(Meeting):
    lines: list[MeetingLine] = Field(default_factory=list)
    written: str = ""  # The notes themselves, in Markdown.
    cleaned: bool = False  # The lines are of the cleaned-up version.


class MeetingFound(BaseModel):
    """Where something was said, for the search on the Meetings page."""

    id: str
    moments: list[MeetingLine] = Field(default_factory=list)


class MeetingNote(BaseModel):
    attachment_id: str
    filename: str = ""
    name: str | None = None  # What the finished notes are called.
    chat_id: str | None = None
    message_id: str | None = None
    status: Literal["skipped", "running", "ready", "failed"]
    detail: str | None = None
    created_at: str
    updated_at: str
    seen_at: str | None = None  # Opened or dismissed; until then the notes wait on Home.


class InboxItem(BaseModel):
    """Something waiting for the user: a memory to save, form values or changes to a file to
    review, meeting notes to read, or what a watch has to tell."""

    kind: Literal["memory", "form", "edit", "notes", "watch"]
    id: str  # The memory, the draft, the recording the notes are from, or the watch.
    text: str  # The fact, the file's name, the recording's name, or what happened.
    chat_id: str | None = None
    chat_title: str | None = None
    message_id: str | None = None
    values: int = 0  # A draft: how many values or changes wait for review.
    failed: str | None = None  # Meeting notes that couldn't be written: why.
    now: str | None = None  # How it stands with what a watch told: it can be over again.
    created_at: str


class Inbox(BaseModel):
    items: list[InboxItem]
    count: int  # Everything waiting, including any past the listed items.


Sky = Literal["sun", "partly", "cloud", "fog", "rain", "storm", "sleet", "snow"]


class BriefHour(BaseModel):
    at: str  # The place's own time, "2026-12-22T15:00".
    celsius: float
    sky: Sky


class BriefWeather(BaseModel):
    """The weather a brief opens with, as the service gave it: the model never retypes it."""

    place: str
    source: str  # "Apple Weather"
    fahrenheit: bool = True  # The unit the place reads.
    now: float  # °C, like every temperature here.
    feels: float | None = None
    high: float | None = None
    low: float | None = None
    condition: str = ""  # "light snow"
    sky: Sky = "cloud"
    note: str = ""  # "Snow until 2 PM"
    hours: list[BriefHour] = Field(default_factory=list)


class BriefTopic(BaseModel):
    topic: str
    sources: list[int] = Field(default_factory=list)  # The stories the brief was given.
    problem: str = ""  # Why there are none: "Nothing new", or that the search failed.


class BriefInfo(BaseModel):
    """What the host gathered for one daily brief, kept with the answer written from it."""

    day: str  # The date in the schedule's time zone, "2026-12-22".
    place: str = ""  # Asked for; `weather` stays None when no service answered.
    weather: BriefWeather | None = None
    topics: list[BriefTopic] = Field(default_factory=list)
    seen_at: str | None = None  # Read or closed on Home; until then it's shown in full.


class Message(BaseModel):
    id: str
    chat_id: str
    parent_id: str | None = None
    role: Literal["user", "assistant"]
    content: str
    reasoning: str | None = None
    status: Literal["complete", "streaming", "stopped", "error", "interrupted"]
    error: ErrorDetail | None = None
    model: MessageModel | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    stats: Stats | None = None
    web: WebInfo | None = None
    library: LibraryInfo | None = None
    agent: AgentInfo | None = None
    created_at: str
    kind: Literal["text", "image"] = "text"
    images: list[ImageJob] | None = None
    # Word or Excel files the user's message asked for; made from the answer on download.
    files: list[Literal["docx", "xlsx", "pptx"]] = Field(default_factory=list)
    document: AnswerDocument | None = None  # On notes, and answers with files.
    # A recording whose transcript this message carries (meeting notes).
    transcript_of: str | None = None
    recording: RecordingRef | None = None
    recordings: list[RecordingRef] = Field(default_factory=list)  # The ones it asks about.
    brief: BriefInfo | None = None  # Set on a daily brief.
    research: ResearchInfo | None = None  # Set on a deep research answer.
    watch: WatchInfo | None = None  # Set on what a watch says.
    tool: MessageTool | None = None  # On the user's message: what it was sent with.


class ChatDetail(BaseModel):
    chat: Chat
    messages: list[Message]
    sources: dict[str, list[Source]] = Field(default_factory=dict)
    reads: dict[str, list[WebRead]] = Field(default_factory=dict)


class Send(Input):
    content: str = Field(min_length=1, max_length=500000)
    parent_id: str | None = None
    attachment_ids: list[str] = Field(default_factory=list, max_length=8)
    # Carry a transcribed recording by reference instead of attaching it (meeting notes).
    transcript_of: str | None = Field(default=None, max_length=64)
    # Recordings the message asks about: the model reads them with its tools (SPEC §F24).
    recordings: list[str] = Field(default_factory=list, max_length=5)
    web: bool | None = None
    library: bool | None = None
    tool: MessageTool | None = None
    depth: ResearchDepth = "standard"  # Of deep research.
    spoken: bool = False  # Said aloud, and its answer is heard (SPEC §F26).
    # The last they heard of the answer before, when they broke in.
    heard: str | None = Field(default=None, max_length=400)
    # What the answer's run is called, for a page that listens for it already.
    run_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class ResearchPlan(Input):
    """Changes to a research plan before it starts: hold it, change it, or start it now."""

    questions: list[str] | None = Field(default=None, min_length=1, max_length=10)
    depth: ResearchDepth | None = None
    hold: bool = False
    start: bool = False

    @field_validator("questions")
    @classmethod
    def worded(cls, questions: list[str] | None) -> list[str] | None:
        if questions is None:
            return None
        found = [" ".join(q.split())[:300] for q in questions]
        found = [q for q in dict.fromkeys(found) if q]
        if not found:
            raise ValueError("Write at least one question.")
        return found


class Regenerate(Input):
    connection_id: str | None = None
    model_id: str | None = None
    force_web: bool = False


class RunResponse(BaseModel):
    run_id: str
    assistant_message: Message
    user_message: Message | None = None


class ActiveRun(BaseModel):
    run_id: str
    chat_id: str
    assistant_message_id: str


class ContextInfo(BaseModel):
    used_tokens: int
    context_length: int
    dropped_message_count: int


class Bootstrap(BaseModel):
    attachment_extensions: AttachmentExtensions = Field(default_factory=AttachmentExtensions)
    app_name: str
    version: str
    data_dir: str
    settings: dict[str, Any]
    connections: list[Connection]
    features: dict[str, bool]


class DeleteChats(Input):
    confirmation: Literal["DELETE"]


class QueuedData(BaseModel):
    position: int


class StartedData(BaseModel):
    assistant_message_id: str
    connection_id: str
    model_id: str
    model_loaded: bool | None
    input_tokens: int = 0  # About how much the model reads before its first word.
    sources: list[Source] | None = None  # From earlier answers, for the labels it keeps.


class DeltaData(BaseModel):
    text: str


class DoneData(BaseModel):
    message: Message


class MessageErrorData(ErrorDetail):
    message_snapshot: Message


class TitleData(BaseModel):
    chat_id: str
    title: str


class QueuedEvent(BaseModel):
    type: Literal["run.queued"]
    data: QueuedData


class StartedEvent(BaseModel):
    type: Literal["run.started"]
    data: StartedData


class DeltaEvent(BaseModel):
    type: Literal["reasoning.delta", "text.delta"]
    data: DeltaData


class DoneEvent(BaseModel):
    type: Literal["message.done"]
    data: DoneData


class ErrorEvent(BaseModel):
    type: Literal["message.error"]
    data: MessageErrorData


class TitleEvent(BaseModel):
    type: Literal["chat.title"]
    data: TitleData


class ClosedEvent(BaseModel):
    type: Literal["run.closed"]
    data: dict[str, Any]


class ToolEvent(BaseModel):
    """What an agent answer does between its words: a tool, a stretch of thinking, a daily
    brief's material being in before the model writes it up, or research moving on. Before its
    first word, which files are made from it."""

    type: Literal[
        "tool.started",
        "tool.finished",
        "thought.started",
        "thought.finished",
        "brief.gathered",
        "research.updated",
        "answer.files",
    ]
    # {index, step, agent[, sources]}, {index, thought}, {brief}, {research} or {files}.
    data: dict[str, Any]


class SearchEvent(BaseModel):
    type: Literal[
        "search.planning",
        "search.queries",
        "search.skipped",
        "search.results",
        "search.reading",
        "search.read",
        "search.done",
        "search.failed",
        "library.searching",
        "library.results",
        "library.done",
        "library.failed",
    ]
    data: dict[str, Any]


class RunEvent(
    RootModel[
        Annotated[
            QueuedEvent
            | StartedEvent
            | DeltaEvent
            | DoneEvent
            | ErrorEvent
            | TitleEvent
            | ClosedEvent
            | ToolEvent
            | SearchEvent,
            Field(discriminator="type"),
        ]
    ]
):
    @property
    def type(self) -> str:
        return self.root.type

    @property
    def data(self) -> dict[str, Any]:
        return dict(self.root.model_dump()["data"])


class SearchTest(Input):
    provider: Literal["ollama", "searxng", "exa", "ddgs", "brave"]


class SearchResult(BaseModel):
    url: str
    title: str
    snippet: str = ""
    provider: str = ""
    published_at: str | None = None
    site_name: str = ""  # The publisher, when a news engine names it.


class SearchStatus(BaseModel):
    provider: str
    configured: bool
    reachable: bool
    error: str | None = None


class SearchTestResult(BaseModel):
    ok: bool
    results: list[SearchResult]
    ms: float
    error: str | None = None


class LegacyStatus(BaseModel):
    available: bool


class LegacyImport(BaseModel):
    imported: int
    skipped: int


class LibraryEmbedding(Input):
    connection_id: str
    model_id: str


class LibrarySelection(Input):
    embedding: LibraryEmbedding | None = None


class LibraryCollection(Input):
    name: str = Field(min_length=1, max_length=120)


class LibraryMove(Input):
    collection_id: str | None = None


class LibrarySiteInput(Input):
    """A site to read into the Library (same host, robots.txt respected), or a feed."""

    kind: Literal["site", "feed"] = "site"
    url: str = Field(min_length=8, max_length=2000)
    collection_id: str | None = None
    max_pages: int = Field(default=50, ge=1, le=200)
    refresh_days: int | None = Field(default=7, ge=1, le=90)


class LibrarySite(BaseModel):
    id: str
    kind: Literal["site", "feed"]
    url: str
    title: str
    collection_id: str | None = None
    max_pages: int
    refresh_days: int | None = None
    status: Literal["queued", "reading", "ready", "failed"]
    detail: str | None = None
    pages: int = 0
    last_read_at: str | None = None
    next_read_at: str | None = None
    created_at: str


class LibrarySave(Input):
    """Save an answer, or one of its web sources by number, into the Library, or into a
    project's files."""

    message_id: str = Field(min_length=1, max_length=64)
    source: int | None = Field(default=None, ge=1, le=500)
    collection_id: str | None = None
    folder_id: str | None = None


class LibraryDelete(Input):
    confirmation: str


class LibraryDocument(BaseModel):
    id: str
    collection_id: str | None = None
    filename: str
    mime_type: str
    bytes: int
    status: Literal["queued", "extracting", "embedding", "ready", "failed", "stale"]
    error: dict[str, str] | None = None
    pages: int | None = None
    chunk_count: int = 0
    token_estimate: int | None = None
    embedding_model: str | None = None
    progress_done: int = 0
    progress_total: int = 0
    projects: list[str] = Field(default_factory=list)  # The names of those that use it.
    created_at: str
    updated_at: str


class LibraryCollectionInfo(BaseModel):
    id: str
    name: str
    created_at: str
    updated_at: str


class LibraryIndex(BaseModel):
    available: bool
    embedding: dict[str, Any] | None = None
    requires_local: bool
    agent_tool: bool = True  # Settings "agent.library": the model may search the Library itself.
    query_prefix: str
    document_prefix: str
    counts: dict[str, int]
    bytes: int
    documents: list[LibraryDocument]
    collections: list[LibraryCollectionInfo]
    event_id: int


class LibraryText(BaseModel):
    text: str


class ActivityItem(BaseModel):
    id: str
    created_at: str
    chat_id: str | None = None
    chat_title: str | None = None
    message_id: str | None = None
    tool: str
    tier: Literal["read", "write", "act"]
    summary: str
    status: Literal["done", "failed", "refused", "skipped"]
    detail: str | None = None
    ms: float | None = None
    client: str | None = None  # A connected app (MCP), by its self-reported name.


class ActivityPage(BaseModel):
    items: list[ActivityItem]
    next: str | None = None


class PushKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSubscribe(BaseModel):
    """What the browser's PushManager.subscribe() returns, plus a name for the device."""

    model_config = ConfigDict(extra="ignore")
    endpoint: str = Field(min_length=12, max_length=1000)
    keys: PushKeys
    label: str = Field(default="", max_length=80)


class PushDevice(BaseModel):
    id: str
    label: str
    service: str
    created_at: str
    last_sent_at: str | None = None
    last_error: str | None = None


class PushState(BaseModel):
    public_key: str
    devices: list[PushDevice]


class PushPresence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=1, max_length=64)
    visible: bool


class PushTest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str | None = Field(default=None, max_length=64)


class PushResult(BaseModel):
    sent: int
    failed: list[str] = Field(default_factory=list)


class RoutineSchedule(BaseModel):
    """When a scheduled task runs: these weekdays (0 = Monday) at this local time, in this
    zone; or once, on `date`."""

    model_config = ConfigDict(extra="forbid")
    days: list[int] = Field(min_length=1, max_length=7)
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    tz: str = Field(default="UTC", min_length=1, max_length=64)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    every: int | None = Field(default=None, ge=15, le=1440)  # Minutes, for a watch.

    @model_validator(mode="after")
    def check(self) -> "RoutineSchedule":
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        if len(set(self.days)) != len(self.days) or any(d < 0 or d > 6 for d in self.days):
            raise ValueError("Days are 0 (Monday) to 6 (Sunday), each once")
        self.days = sorted(self.days)
        if self.date:
            from datetime import date

            try:
                self.days = [date.fromisoformat(self.date).weekday()]
            except ValueError as exc:
                raise ValueError("That isn't a date") from exc
        try:
            ZoneInfo(self.tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown time zone") from exc
        return self


class WatchSettings(BaseModel):
    """What a watch looks for: on one page, or without an address in the news."""

    model_config = ConfigDict(extra="forbid")
    what: str = Field(min_length=3, max_length=400)
    url: str | None = Field(default=None, max_length=2000)
    once: bool = False  # Off after it has told.

    @field_validator("what")
    @classmethod
    def worded(cls, what: str) -> str:
        return " ".join(what.split())


class WatchAlert(BaseModel):
    """What a watch told, until it's been seen."""

    head: str  # "Back in stock".
    message_id: str
    at: str


class WatchState(WatchSettings):
    """A watch with what it saw last, for the Scheduled page."""

    model_config = ConfigDict(extra="ignore")
    title: str = ""  # What's watched, in a few words.
    now: str = ""  # How it stands: "Out of stock, $449".
    alert: WatchAlert | None = None  # Waits on Home until it's opened.
    checked_at: str | None = None
    told_at: str | None = None
    problem: str | None = None  # Why the last look didn't work.
    looking: bool = False  # One is under way.


class WatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: WatchSettings
    every: int = Field(default=60, ge=15, le=1440)
    tz: str = Field(default="UTC", min_length=1, max_length=64)
    enabled: bool = True


class RoutineInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=4000)
    schedule: RoutineSchedule
    enabled: bool = True
    web: bool = True
    library: bool = False  # File each result into the Library…
    collection_id: str | None = None  # …into this collection, or unfiled.


class RoutineCreate(RoutineInput):
    """A scheduled task made on its own page: it gets a chat of its own."""

    title: str | None = Field(default=None, min_length=1, max_length=120)


class RoutinePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str | None = Field(default=None, min_length=1, max_length=4000)
    schedule: RoutineSchedule | None = None
    enabled: bool | None = None
    web: bool | None = None
    library: bool | None = None
    collection_id: str | None = None  # Sent as null: unfiled; left out: unchanged.


class RoutineRun(BaseModel):
    """One run of a scheduled task: when it was due, when it ran and how it went."""

    id: str
    scheduled_for: str | None = None  # None for Run now.
    started_at: str
    finished_at: str | None = None
    status: Literal["running", "complete", "error", "stopped", "skipped"]
    detail: str | None = None
    message_id: str | None = None  # The answer it wrote.


class BriefSettings(BaseModel):
    """What the daily brief covers: the weather in one place, and news on some topics."""

    model_config = ConfigDict(extra="forbid")
    place: str = Field(default="", max_length=80)
    topics: list[str] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def check(self) -> "BriefSettings":
        self.place = " ".join(self.place.split())
        topics: list[str] = []
        for topic in (" ".join(t.split()) for t in self.topics):
            if len(topic) > 80:
                raise ValueError("Keep each topic under 80 characters")
            if topic and topic.casefold() not in {t.casefold() for t in topics}:
                topics.append(topic)
        self.topics = topics
        if not self.place and not self.topics:
            raise ValueError("Add a place for the weather or something to follow")
        return self


class Routine(BaseModel):
    id: str
    chat_id: str
    chat_title: str
    prompt: str
    schedule: RoutineSchedule
    enabled: bool
    web: bool = True
    library: bool = False
    collection_id: str | None = None
    next_run_at: str | None = None
    last_run_at: str | None = None
    last_status: str | None = None
    created_at: str
    run_message_ids: list[str] = Field(default_factory=list)
    kind: Literal["chat", "brief", "watch"] = "chat"
    brief: BriefSettings | None = None  # The daily brief's place and topics.
    watch: WatchState | None = None
    retrying: bool = False  # The last run failed; `next_run_at` is its one more try.
    runs: list[RoutineRun] = Field(default_factory=list)  # The last few, newest first.


class BriefInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schedule: RoutineSchedule
    settings: BriefSettings
    enabled: bool = True


class BriefEdition(BaseModel):
    """The newest brief: the answer, with what was gathered for it, and its sources."""

    message: Message
    sources: list[Source] = Field(default_factory=list)


class Brief(BaseModel):
    """The daily brief for Home and its settings. Without a routine, `place` is where the user
    last asked the weather for, to start from."""

    routine: Routine | None = None
    place: str = ""
    topics: list[str] = Field(default_factory=list)
    latest: BriefEdition | None = None


class BackgroundTask(BaseModel):
    """Something else Aether does by itself: a site or feed it reads again, the nightly
    backup, notes from recordings."""

    id: str
    kind: Literal["site", "feed", "backup", "notes"]
    title: str
    every: str  # "Every 7 days", "Every night", "When a recording is transcribed"
    state: Literal["ok", "running", "failed", "off"]
    detail: str = ""  # "24 pages", or what went wrong.
    next_run_at: str | None = None
    last_run_at: str | None = None


class MemoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=2, max_length=500)


class FormDraftField(BaseModel):
    """One field of a form draft: what the form calls it and what the model proposes."""

    number: int
    name: str
    label: str
    kind: Literal["text", "checkbox", "radio", "choice"]
    page: int
    value: str = ""
    source: str = ""
    options: list[str] = Field(default_factory=list)
    # The words printed beside each option on the form ("Yes" for option "1"); "" if none.
    option_labels: list[str] = Field(default_factory=list)
    max_length: int | None = None
    # A reason to look at the value again, from checks that don't trust the model
    # (forms/checks.py): "not found in w2.pdf", "an SSN has 9 digits"; "" when none.
    check: str = ""
    # What the user has made of it on the card and not saved yet: another value, or unticked.
    mine: str | None = None
    keep: bool = True


class FormDraft(BaseModel):
    """Values the model drafted for a fillable PDF. Nothing is filled until the user saves."""

    id: str
    attachment_id: str
    filename: str
    message_id: str | None = None
    status: Literal["pending", "saved", "dismissed"]
    fields: list[FormDraftField]
    filled: int = 0
    base: str | None = None  # The draft whose filled copy this one adds to.
    next: str | None = None  # The later draft that took over these values, never saved here.
    created_at: str
    updated_at: str


class PageDraftField(BaseModel):
    """One field of a web page draft: what the page calls it and what the model proposes."""

    number: int
    label: str
    kind: str  # text, textarea, select, checkbox, radio, date, email, tel, number…
    section: str = ""
    value: str = ""
    source: str = ""
    options: list[str] = Field(default_factory=list)
    option_labels: list[str] = Field(default_factory=list)
    max_length: int | None = None
    check: str = ""  # A reason to look again, from checks that don't trust the model.
    mine: str | None = None  # What the user has made of it on the card, not typed yet.
    keep: bool = True


class PageSensitive(BaseModel):
    """A field on the page that only the user types, and why."""

    number: int
    label: str
    why: str


class PageTypedField(BaseModel):
    number: int
    label: str
    ok: bool
    problem: str = ""


class PageDraft(BaseModel):
    """Values the model drafted for the page in Aether's browser. Nothing is typed until the
    user taps Type into page, and Aether never submits."""

    id: str
    message_id: str | None = None
    url: str
    title: str
    fingerprint: str
    status: Literal["pending", "typed", "dismissed"]
    fields: list[PageDraftField]
    sensitive: list[PageSensitive] = Field(default_factory=list)
    typed: list[PageTypedField] = Field(default_factory=list)
    created_at: str
    updated_at: str


class PageValue(Input):
    number: int = Field(ge=1, le=2000)
    value: str = Field(max_length=2000)


class PageType(Input):
    """The values the user kept, as they edited them on the review card."""

    values: list[PageValue] = Field(max_length=500)


class BrowserSite(Input):
    host: str = Field(min_length=1, max_length=253)
    start: str = Field(min_length=1, max_length=2048)


class BrowserState(BaseModel):
    """Aether's browser as the app shows it. The page's picture is fetched separately."""

    enabled: bool
    running: bool
    window: bool = False  # Also shown in a window on the Mac (Settings › Websites).
    url: str = ""
    loading: bool = False  # A new address is loading.
    agent: str = ""  # What the model is doing with the page now ("Looking at the page").
    blocked: str = ""  # The last host a navigation was refused for.
    notice: str = ""  # A dialog cancelled, a window closed, a press that didn't move on.
    # "desktop": the browser is the Aether app's own view on the Mac; "launch": Aether starts one.
    mode: Literal["desktop", "launch"] = "launch"
    app: bool = True  # In desktop mode, whether the Aether app is open on the Mac now.
    sites: list[BrowserSite] = Field(default_factory=list)


class PageAction(BaseModel):
    id: str
    kind: Literal["button", "link"]
    name: str
    host: str = ""
    blocked: str | None = None
    final: bool = False  # Finishes something: the app asks before pressing it.


class PageView(BaseModel):
    """The page now: its address, fingerprint, fields in brief, and its buttons and links."""

    url: str
    title: str
    fingerprint: str
    fields: int
    sensitive: list[PageSensitive] = Field(default_factory=list)
    actions: list[PageAction]
    frames: int = 0


class BrowserOpen(Input):
    url: str = Field(min_length=1, max_length=2048)


class BrowserPress(Input):
    fingerprint: str = Field(min_length=1, max_length=64)
    action_id: str = Field(min_length=1, max_length=20)
    name: str = Field(max_length=200)
    confirmed: bool = False  # The user said yes to pressing a button that finishes something.


class BrowserTap(Input):
    """A tap on the live view, in the page's own pixels. `confirm` repeats the name of a
    button that finishes something, once the user said yes to it."""

    x: float = Field(ge=0, le=10_000)
    y: float = Field(ge=0, le=10_000)
    confirm: str = Field(default="", max_length=200)


class BrowserScroll(Input):
    x: float = Field(ge=0, le=10_000)
    y: float = Field(ge=0, le=10_000)
    dy: float = Field(ge=-20_000, le=20_000)


class BrowserText(Input):
    """What the user typed, for the field that has the keyboard. Never stored or logged."""

    text: str = Field(min_length=1, max_length=2000)


class BrowserKey(Input):
    key: str = Field(min_length=1, max_length=20)
    confirm: str = Field(default="", max_length=200)


class BrowserFocus(BaseModel):
    """The field that has the keyboard on the page."""

    label: str
    secret: bool = False  # A password or other secret: the app hides what's typed.
    send: str = ""  # The button Enter would press there.


class BrowserInput(BaseModel):
    """What came of a tap, a key, a scroll or typing in the live view."""

    done: bool
    scroll: float | None = None  # After a scroll: the page's scroll position.
    inner: bool = False  # After a scroll: a box inside the page scrolled, not the page.
    confirm: str = ""  # Not pressed: this button finishes something; ask first.
    pressed: str = ""
    note: str = ""
    focus: BrowserFocus | None = None


class FormValue(Input):
    name: str = Field(min_length=1, max_length=1000)
    value: str = Field(max_length=2000)


class FormSave(Input):
    """The values the user kept, as they edited them on the review card."""

    values: list[FormValue] = Field(max_length=2000)


class CardRow(Input):
    """A row of a review card as the user has it now."""

    value: str = Field(max_length=2000)
    keep: bool = True


class FormRow(CardRow):
    name: str = Field(min_length=1, max_length=1000)


class FormRows(Input):
    """The rows the user has changed, kept while they look at something else."""

    rows: list[FormRow] = Field(min_length=1, max_length=2000)


class PageRow(CardRow):
    number: int


class PageRows(Input):
    rows: list[PageRow] = Field(min_length=1, max_length=2000)


class Memory(BaseModel):
    id: str
    text: str
    source: Literal["you", "chat"]
    # A fact the model suggested waits for the user's Save; only saved facts reach a prompt.
    status: Literal["pending", "saved"] = "saved"
    chat_id: str | None = None
    chat_title: str | None = None
    message_id: str | None = None
    created_at: str
    updated_at: str


class FileInfo(BaseModel):
    """A file open in Aether's reader: the original, or Jake's edited copy of it."""

    ref: str
    name: str
    kind: Literal["word", "sheet", "slides", "pdf", "image", "text", "other"]
    mime: str
    bytes: int
    version: str
    edited: bool
    updated_at: str | None = None
    editable: bool
    download: str
    # One of Aether's own files (Files): saved in place, with no separate original.
    owned: bool = False


class Doc(BaseModel):
    """A file in Aether's Files."""

    id: str
    ref: str
    name: str
    kind: Literal["word", "sheet", "slides", "pdf", "image", "text", "other"]
    bytes: int
    created_at: str
    updated_at: str


class DocCreate(Input):
    kind: Literal["word", "sheet", "slides"]
    name: str = Field(default="", max_length=120)


class DeckDesign(BaseModel):
    """The deck whose design new presentations have."""

    name: str
    taken_at: str


class DeckDesigned(BaseModel):
    design: DeckDesign | None  # None: Aether's own.


class DeckDesignFrom(Input):
    ref: str = Field(min_length=1, max_length=120)


class DocCopy(Input):
    """Keep a copy of a file the reader opened (an attachment, a Library file, an answer's
    file or a filled form) in Files, as it is now (with Jake's edits). Of a file in Files,
    also what it was before (`version`)."""

    ref: str = Field(min_length=3, max_length=120)
    version: str | None = Field(default=None, max_length=64)


class DocVersion(BaseModel):
    """What a file in Files was before it was changed."""

    version: str
    saved_at: str
    bytes: int


class CraftLarge(BaseModel):
    """A file an editor needs: the page around it fetches it and keeps it."""

    path: str
    address: str
    bytes: int
    packed: bool


class CraftSlot(BaseModel):
    """Where an editor has its own font: what that begins with, and how large it is."""

    starts: str
    bytes: int


class CraftApp(BaseModel):
    """A full editor that's on this Mac (SPEC §F28)."""

    id: str
    name: str
    version: str
    opens: list[str]
    page: str
    # It's given files by the page around it, and says itself whether something isn't saved.
    hosted: bool
    # What it's asked with to do one of its commands (nothing: it can't be), and whether it's asked
    # to save as he works.
    ask: str
    itself: bool
    # The command that makes it dark, if it doesn't go by the page it's in.
    dark: str = ""
    # What it starts with the first time, as it writes its settings down.
    settings: dict[str, str] = {}
    large: list[CraftLarge]
    # Fonts it's given, and how: as `files` that are opened in it, with a command to `add` them, or
    # in the place of its `own`.
    fonts: list[CraftLarge] = []
    fonts_as: str = ""
    slot: CraftSlot | None = None


class CraftFontFile(BaseModel):
    id: str
    bytes: int


class CraftFont(BaseModel):
    """A font that's installed on this Mac, as a document names it: "Avenir Next Medium"."""

    name: str
    # The one it's a kind of: "Avenir Next".
    family: str
    files: list[CraftFontFile]


class CraftLost(BaseModel):
    """What an editor can't keep of a file, in words: "2 charts"."""

    lost: list[str]


class DocRename(Input):
    name: str = Field(min_length=1, max_length=120)


class FileEdit(Input):
    """Changes to a file in the reader, against the version that was opened. Word: `ops`
    on paragraphs; spreadsheets: `edits` by cell; slides: `ops` on paragraphs in shapes;
    text: the whole `text`."""

    ref: str = Field(min_length=3, max_length=120)
    version: str = Field(min_length=8, max_length=64)
    # What the reader opened, where it's a file in Files that has been saved since. The changes
    # are all of those since then, made to that: paragraphs are named as they were.
    base: str | None = Field(default=None, max_length=64)
    # It was changed somewhere else as well, and Jake chose his. What's there is kept.
    over: bool = False
    ops: list[dict[str, Any]] = Field(default_factory=list, max_length=20_000)
    edits: list[dict[str, Any]] = Field(default_factory=list, max_length=20_000)
    text: str | None = Field(default=None, max_length=2_000_000)


class FilePicture(BaseModel):
    """A picture that was taken in to be put into a document: what it's called in the changes that
    do that ("+" and its name), and how large it is by itself, in points."""

    name: str
    width: float
    height: float


class TableAsked(Input):
    """A table of a Word document that's being changed: how it will look with the changes so far,
    which are made to what the reader opened and aren't saved by this."""

    ref: str = Field(min_length=3, max_length=120)
    base: str = Field(min_length=8, max_length=64)
    ops: list[dict[str, Any]] = Field(default_factory=list, max_length=20_000)
    # Which one it is on the page then, counted from its first, those in others with them.
    table: int = Field(ge=0, le=20_000)


class ThingsAsked(Input):
    """What's moved, made larger or put on the slides of a deck, or new slides of it: how that will
    look with the changes to it so far, which are made to what the reader opened and aren't saved by
    this."""

    ref: str = Field(min_length=3, max_length=120)
    base: str = Field(min_length=8, max_length=64)
    ops: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)


FileLook = Literal["", "heading", "bullet"]


class FilePiece(BaseModel):
    """A stretch of words in a drafted change: as it was, gone, or new."""

    kind: Literal["same", "out", "in"]
    text: str


class FileCell(BaseModel):
    """A cell in a drafted change, as it's shown before and after."""

    cell: str
    label: str = ""  # Its row and its column, in the sheet's own words: "Mar 2026, Rent".
    head: str = ""  # Its column alone: "Rent".
    before: str = ""
    after: str = ""
    formula: str = ""  # What was typed, where that's a formula.


class FileChange(BaseModel):
    """One change a model drafted to a file. Nothing is changed until Jake applies it."""

    id: int
    kind: Literal["change", "add", "remove"]
    place: str = ""  # Where it is: the heading above it, "Slide 3", "Budget, row 14".
    pieces: list[FilePiece] = Field(default_factory=list)
    # What each line of the words is, where they're whole paragraphs that come or go.
    looks: list[FileLook] = Field(default_factory=list)
    cells: list[FileCell] = Field(default_factory=list)
    text: str = ""  # A step in words: "Delete page 3", "Sort by Amount, largest first".
    needs: list[int] = Field(default_factory=list)  # Changes that it can't do without.
    applied: bool | None = None  # Once the draft was applied: whether this was among them.


class FileResultPage(BaseModel):
    """A page of a PDF that's different, or new."""

    n: int
    was: int | None = None  # Its number in the file as it is. Nothing: it comes from another.


class FileResult(BaseModel):
    """What comes of steps on a picture or a PDF (SPEC §F28), to look at before anything changes, or
    the workbook that's made of a CSV for what that can't hold."""

    ref: str  # To open and download it. Nothing for a workbook, which is made when it's saved.
    name: str
    bytes: int
    # Of the same kind as the file, whose place it can take. A see-through JPG can't be.
    same: bool = True
    fresh: bool = False  # A new file: a PDF put together from files, or a workbook of a CSV.
    width: int = 0
    height: int = 0
    still: bool = False  # Everything in the picture is where it was: the two can be laid over.
    count: int = 0  # Pages.
    pages: list[FileResultPage] = Field(default_factory=list)
    note: str = ""  # What's to be known about it: a signature that no longer holds.


class FileDraft(BaseModel):
    """The changes an answer drafted to one file (SPEC §F23)."""

    id: str
    ref: str
    filename: str
    kind: Literal["word", "sheet", "slides", "text", "image", "pdf"]
    message_id: str
    status: Literal["pending", "applied", "dismissed"]
    changes: list[FileChange]
    # Totals and other results that come out differently with every change applied.
    effects: list[FileCell] = Field(default_factory=list)
    undoable: bool = False
    # A picture, a PDF or a CSV that becomes a workbook: what comes of all the steps, and whether
    # it's one of his own files, which can be changed itself. Once it was kept as a new file in
    # Files, that one and its name (nothing if it's gone again). And whether a later answer went on
    # from here, which has its changes too.
    result: FileResult | None = None
    owned: bool = False
    made: str = ""
    made_name: str = ""
    went_on: bool = False
    goes_on_from: str | None = None  # The draft of an earlier answer whose changes are in it.
    created_at: str
    updated_at: str


class FileMark(BaseModel):
    """A paragraph (or a line of a text file) that's new or says something else."""

    id: str
    new: bool = False
    pieces: list[FilePiece]
    changes: list[int]  # Which changes make it so.


class FileGone(BaseModel):
    """A paragraph that goes, and the one it stood after (or before, at the top)."""

    text: str
    change: int
    after: str | None = None
    before: str | None = None


class FileCellMark(BaseModel):
    """A cell that's typed into, or a result that comes out differently with it."""

    sheet: int
    r: int
    c: int
    kind: Literal["add", "change", "result"]
    before: str = ""


class FileView(BaseModel):
    """A part of a sheet where it's to be seen what a draft does: a chart, a pivot table, or a table
    that looks otherwise."""

    sheet: int
    area: tuple[int, int, int, int]  # Top, left, bottom, right, from 0.
    kind: Literal["chart", "pivot", "cells"]
    changes: list[int]
    more: bool = False  # It goes on below.


class FilePreview(BaseModel):
    """A file as a draft would leave it (SPEC §F23), with what's different marked."""

    model: dict[str, Any]  # As GET /api/files/model gives the file itself.
    marks: list[FileMark] = Field(default_factory=list)
    gone: list[FileGone] = Field(default_factory=list)
    cells: list[FileCellMark] = Field(default_factory=list)
    # Where each change is to be seen: a paragraph's id, or "sheet:row:column".
    places: dict[int, str] = Field(default_factory=dict)
    effects: list[FileCell] = Field(default_factory=list)
    views: list[FileView] = Field(default_factory=list)


class AttachmentFrom(Input):
    """A file Aether has: picked by name (one of its own, the Library's or a project's), or the
    one that's open in the reader."""

    ref: str = Field(
        max_length=120, pattern=r"^(doc|library|attachment|form|answer):[A-Za-z0-9_-]+(:\w+)?$"
    )


class FileDraftApply(Input):
    keep: list[int] = Field(min_length=1, max_length=2000)
    new_file: bool = False  # A picture or a PDF is kept as a new file in Files.


class FileDraftPreview(Input):
    brief: bool = False  # For the card: of a spreadsheet only the parts its steps are about.
    keep: list[int] = Field(default_factory=list, max_length=2000)


class SpeechOffer(BaseModel):
    """A voice that Ollama could download."""

    name: str
    megabytes: int


class SpeechVoice(BaseModel):
    id: str  # "phonon/Hadley"
    name: str
    about: str = ""  # How it sounds, in a few words.
    group: Literal["best", "everyday", "character", "own"] = "everyday"


class SpeechWish(Input):
    """How a voice of his own should sound, and which take of it."""

    sounds: str = Field(min_length=10, max_length=300)
    take: int = Field(1, ge=1, le=999)
    id: str = Field(pattern=r"^own-[0-9a-f]{8}$")  # The same one for another try.


class SpeechName(Input):
    name: str = Field(min_length=1, max_length=40, pattern=r"\S")


class SpeechState(BaseModel):
    """Whether answers can be read aloud, and in which voices (SPEC §F25)."""

    ready: bool
    voice: str = ""  # The id of the one that reads.
    voices: list[SpeechVoice] = []
    hears: bool = False  # Whether this Mac can write down what's said in a conversation.
    makes: bool = False  # Whether he can make voices of his own.
    offer: SpeechOffer | None = None
    downloading: float | None = None  # From 0 to 1, while a voice comes in.
    problem: str | None = None  # Why the last download didn't work.


class SpeechPassage(Input):
    text: str = Field(min_length=1, max_length=1_500)
    rest: int = Field(200, ge=0, le=2_000)  # Milliseconds of quiet after it.


class SpeechAsk(Input):
    passages: list[SpeechPassage] = Field(min_length=1, max_length=2_000)
    voice: str | None = Field(None, max_length=80)


class SpeechMade(BaseModel):
    ids: list[str | None]  # One a passage; none where there is nothing to say.


class SpeechSay(Input):
    """A sentence of a conversation, said at once."""

    text: str = Field(min_length=1, max_length=1_500)
    voice: str | None = Field(None, max_length=80)
    soon: bool = False  # Someone waits for its first word.


class SpeechHeard(BaseModel):
    text: str  # Empty when nobody said a word.


class TalkTurn(Input):
    """One thing he said, in milliseconds after his last word."""

    heard: int = Field(0, ge=0, le=600_000)  # Until his words were back from the Mac,
    written: int = Field(0, ge=0, le=600_000)  # it was clear that he's done,
    sent: int = Field(0, ge=0, le=600_000)  # the message was with the server,
    word: int = Field(0, ge=0, le=600_000)  # the answer's first word was on the screen,
    line: int = Field(0, ge=0, le=600_000)  # its first sentence was given to the voice,
    first: int = Field(0, ge=0, le=600_000)  # and it was heard.
    broke_in: bool = False


class TalkNumbers(Input):
    """How a conversation went, in numbers only: what was said isn't in here (SPEC §F26)."""

    seconds: int = Field(ge=0, le=86_400)
    turns: list[TalkTurn] = Field(default_factory=list, max_length=500)
    soft: int = 0  # How often something was heard over Aether's voice,
    nods: int = 0  # and it went on,
    echoes: int = 0  # because it had heard itself.
    nothing: int = 0  # A cough, a chair.
    late: int = 0  # How often the voice wasn't made in time, and it paused.
    noise: float = 0  # How loud the room was, from 0 to 1,
    echo: float = 0  # and how much of Aether's voice came back.
    voice: str = Field("", max_length=80)
    device: str = Field("", max_length=300)


class ShareReply(BaseModel):
    """What a Shortcut on the phone says after something was shared (SPEC §F27)."""

    ok: bool = True
    said: str


class ShareShortcut(BaseModel):
    id: Literal["files", "links"]
    name: str  # As it stands in the share sheet.
    question: str


class ShareState(BaseModel):
    ready: bool  # Whether this computer can make the Shortcuts. Only a Mac can.
    address: str  # Where they send things.
    notifies: bool  # Whether a phone hears about the answers.
    shortcuts: list[ShareShortcut]
