"""Pydantic-схемы данных UniPulse."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class Department(BaseModel):
    department_id: str
    name: str
    zone: str
    categories: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    sla_hours: int = 24
    contact_channel: str = ""
    related_units: str = ""
    source_url: str = ""
    verification_note: str = ""


class PIIMatch(BaseModel):
    entity_type: Literal["FIO", "PHONE", "EMAIL", "STUDENT_ID", "PASSPORT", "URL_HANDLE"]
    placeholder: str
    source: Literal["regex", "ner"]


class ExtractedEntities(BaseModel):
    building: str | None = None
    building_source: Literal["csv", "text", "none"] = "none"
    room: str | None = None
    room_source: Literal["csv", "text", "none"] = "none"
    floor: int | None = None
    pair_number: int | None = None
    services: list[str] = Field(default_factory=list)
    causal_domains: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)


class AppealRecord(BaseModel):
    id: str
    date: str
    created_at: str = ""
    text_masked: str
    building_raw: str | None = None
    room_raw: str | None = None
    channel: str = "csv"
    author_role: str = ""
    pii_count: int = 0
    pii_types: dict[str, int] = Field(default_factory=dict)
    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)
    department: str = "Требует уточнения"
    category: str = "Общее"
    classification_confidence: float = 0.0
    incident_id: str | None = None
    photo_url: str | None = None


class ProblemTribunal(BaseModel):
    verdict: Literal["confirmed", "partial", "needs_review"] = "confirmed"
    prosecutor_ru: str = ""
    defender_ru: str = ""
    judge_ru: str = ""
    disputed_appeal_ids: list[str] = Field(default_factory=list)
    source: str = "algorithmic"


class ClusterEvidence(BaseModel):
    avg_semantic_similarity: float = 0.0
    min_semantic_similarity: float = 0.0
    matched_building: str | None = None
    matched_room: str | None = None
    recovered_locations_count: int = 0
    date_span_days: int = 0
    shared_services: list[str] = Field(default_factory=list)
    shared_terms: list[str] = Field(default_factory=list)
    causal_link_ru: str = ""
    explanation_ru: str = ""


IncidentStatus = Literal["new", "confirmed", "routed", "in_progress", "resolved", "rejected"]


class IncidentCard(BaseModel):
    incident_id: str
    scope: Literal["local", "building_systemic", "campus_systemic"] = "local"
    title: str
    summary: str
    hypothesis_note: str = "Гипотеза ИИ — связь требует подтверждения специалистом"
    severity: Literal["critical", "high", "medium", "low"] = "medium"
    priority_score: float = 0.0
    confidence: float = 0.0
    department: str
    category: str
    recommended_action: str
    next_step: str
    building: str | None = None
    room: str | None = None
    date_first: str
    date_last: str
    updated_at: str = ""
    is_live_updated: bool = False
    appeal_ids: list[str] = Field(default_factory=list)
    cited_ids: list[str] = Field(default_factory=list)
    appeals_count: int = 0
    evidence: ClusterEvidence = Field(default_factory=ClusterEvidence)
    tribunal: ProblemTribunal = Field(default_factory=ProblemTribunal)
    status: IncidentStatus = "new"
    resolution_eta: str = ""
    public_status_message: str = ""
    operator_note: str = ""
    updated_by: str = ""
    photo_urls: list[str] = Field(default_factory=list)
    verified_ok_count: int = 0
    reopened_count: int = 0
    generation_mode: str = "extractive_fallback"
    hallucination_check_passed: bool = True
    pii_redacted_in_cluster: int = 0


class PulsePoint(BaseModel):
    date: str
    total_appeals: int
    z_score: float = 0.0
    is_anomaly: bool = False
    top_incident_id: str | None = None
    top_incident_title: str | None = None
    top_department: str | None = None


class AnalysisMetricsSummary(BaseModel):
    total_appeals: int
    total_incidents: int
    systemic_incidents: int
    largest_incident_size: int
    grouped_appeals_count: int
    singleton_appeals_count: int
    pii_total_redacted: int
    pii_by_type: dict[str, int] = Field(default_factory=dict)
    recovered_locations_count: int
    processing_seconds: float
    manual_estimate_minutes: float
    time_saved_percent: float
    llm_mode_used: str
    embedding_model_used: str


class BuildingStat(BaseModel):
    building: str
    appeals_count: int
    incidents_count: int
    critical_count: int
    top_incident_id: str | None = None
    top_incident_title: str | None = None


class DepartmentStat(BaseModel):
    department: str
    appeals_count: int
    incidents_count: int
    sla_hours: int = 24


class AnalysisResult(BaseModel):
    dataset_name: str
    created_at: str
    csv_meta: dict = Field(default_factory=dict)
    summary: AnalysisMetricsSummary
    departments: list[Department] = Field(default_factory=list)
    building_stats: list[BuildingStat] = Field(default_factory=list)
    department_stats: list[DepartmentStat] = Field(default_factory=list)
    incidents: list[IncidentCard] = Field(default_factory=list)
    singletons: list[AppealRecord] = Field(default_factory=list)
    appeals: list[AppealRecord] = Field(default_factory=list)
    pulse: list[PulsePoint] = Field(default_factory=list)


class AnalystChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AnalystChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1500)
    history: list[AnalystChatMessage] = Field(default_factory=list)


class AnalystChatResponse(BaseModel):
    answer: str
    cited_incident_ids: list[str] = Field(default_factory=list)
    provider_used: str
    latency_ms: int = 0


class BotSupportRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[AnalystChatMessage] = Field(default_factory=list)
    channel: str = "telegram"
    user_name: str | None = None
    reporter_tg_id: int | None = None
    reporter_username: str | None = None
    photo_url: str | None = None
    last_incident_id: str | None = None


class CreatedAppealItem(BaseModel):
    appeal_id: str
    text_masked: str
    department: str
    pii_count: int = 0
    incident_id: str | None = None
    incident_title: str | None = None
    appeals_count: int = 1
    status: IncidentStatus = "new"
    resolution_eta: str = ""
    status_notice: str = ""
    causal_link_ru: str = ""
    created_new_incident: bool = False


class BotSupportResponse(BaseModel):
    intent: Literal["chat", "incident_report", "clarify", "attach_photo"]
    reply: str
    cited_incident_ids: list[str] = Field(default_factory=list)
    created_appeal_id: str | None = None
    matched_incident: IncidentCard | None = None
    created_items: list[CreatedAppealItem] = Field(default_factory=list)
    target_incident_id: str | None = None
    status_notice: str = ""
    pii_redacted_count: int = 0
    provider_used: str
    latency_ms: int = 0


class StressTestResult(BaseModel):
    name: str
    passed: bool
    score: float
    details: str


class EvaluationReport(BaseModel):
    dataset_name: str
    total_samples: int
    classification_accuracy: float
    classification_macro_f1: float
    clustering_ari: float
    clustering_v_measure: float
    pairwise_precision: float
    pairwise_recall: float
    pairwise_f1: float
    false_merge_rate: float
    processing_seconds: float
    manual_estimate_minutes: float
    speedup_factor: float
    stress_tests: list[StressTestResult] = Field(default_factory=list)
    embedding_model: str = ""
    threshold: float = 0.46


class LiveAppealInput(BaseModel):
    text: str = Field(..., min_length=3, max_length=2000)
    building: str | None = None
    room: str | None = None
    date: str | None = None
    channel: str = "telegram"
    photo_url: str | None = None
    reporter_tg_id: int | None = None
    reporter_username: str | None = None
    reporter_name: str | None = None


class IncidentVerifyRequest(BaseModel):
    ok: bool
    reporter_tg_id: int | None = None
    reporter_username: str | None = None
    reporter_name: str | None = None
    comment: str | None = None


class CommunityChatMessage(BaseModel):
    id: str
    author_name: str
    text: str
    incident_id: str | None = None
    pii_redacted: int = 0
    created_at: str


class CommunityChatPostRequest(BaseModel):
    author_name: str = Field(default="Студент", min_length=1, max_length=60)
    text: str = Field(..., min_length=1, max_length=1500)
    incident_id: str | None = None


class OfficialMemoResponse(BaseModel):
    memo_number: str
    date: str
    addressee: str
    from_unit: str
    subject: str
    body: str
    incident_id: str
    department: str
    sla_hours: int
    appeals_count: int
    cited_ids: list[str] = Field(default_factory=list)
    provider_used: str = "extractive_fallback"


class OperatorActionRequest(BaseModel):
    status: IncidentStatus | None = None
    department: str | None = None
    operator_note: str | None = None
    resolution_eta: str | None = None
    public_status_message: str | None = None
    updated_by: str | None = None


class AdminChatMessage(BaseModel):
    id: str
    room: Literal["general", "dm"] = "dm"
    sender: Literal["111", "222"]
    text: str
    source: str = "web"
    incident_id: str | None = None
    created_at: str


class AdminChatPostRequest(BaseModel):
    room: Literal["general", "dm"] = "dm"
    sender: Literal["111", "222"]
    text: str = Field(..., min_length=1, max_length=2000)
    source: str = "web"
    incident_id: str | None = None


class MergeIncidentsRequest(BaseModel):
    source_incident_id: str
    target_incident_id: str


class DetachAppealRequest(BaseModel):
    incident_id: str
    appeal_id: str


class SettingsUpdateRequest(BaseModel):
    provider: Literal["cloud_api", "strata_local", "embedded_local", "extractive_fallback"] | None = None
    cloud_api_base_url: str | None = None
    cloud_api_key: str | None = None
    cloud_api_model: str | None = None
    strata_api_base_url: str | None = None
    strata_api_key: str | None = None
    strata_api_model: str | None = None
    embedding_model: str | None = None
    cluster_threshold: float | None = None
    time_window_days: int | None = None
    auto_fallback: bool | None = None
