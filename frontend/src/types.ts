export interface Department {
  department_id: string;
  name: string;
  zone: string;
  categories: string[];
  keywords: string[];
  sla_hours: number;
  contact_channel: string;
  related_units?: string;
  source_url?: string;
  verification_note?: string;
}

export interface ExtractedEntities {
  building: string | null;
  building_source: 'csv' | 'text' | 'none';
  room: string | null;
  room_source: 'csv' | 'text' | 'none';
  floor: number | null;
  pair_number: number | null;
  services: string[];
  keywords: string[];
}

export interface AppealRecord {
  id: string;
  date: string;
  created_at?: string | null;
  text_masked: string;
  building_raw: string | null;
  room_raw: string | null;
  channel: string;
  author_role?: string | null;
  pii_count: number;
  pii_types: Record<string, number>;
  entities: ExtractedEntities;
  department: string;
  category: string;
  classification_confidence: number;
  incident_id: string | null;
  photo_url?: string | null;
}

export interface ProblemTribunal {
  verdict: 'confirmed' | 'partial' | 'needs_review';
  prosecutor_ru: string;
  defender_ru: string;
  judge_ru: string;
  disputed_appeal_ids: string[];
  source: string;
}

export interface ClusterEvidence {
  avg_semantic_similarity: number;
  min_semantic_similarity: number;
  matched_building: string | null;
  matched_room: string | null;
  recovered_locations_count: number;
  date_span_days: number;
  shared_services: string[];
  shared_terms: string[];
  causal_link_ru?: string;
  explanation_ru: string;
}

export type IncidentStatus =
  | 'new'
  | 'confirmed'
  | 'routed'
  | 'in_progress'
  | 'resolved'
  | 'rejected';

export interface IncidentCard {
  incident_id: string;
  scope: 'local' | 'building_systemic' | 'campus_systemic';
  title: string;
  summary: string;
  hypothesis_note: string;
  severity: 'critical' | 'high' | 'medium' | 'low';
  priority_score: number;
  confidence: number;
  department: string;
  category: string;
  recommended_action: string;
  next_step: string;
  building: string | null;
  room: string | null;
  date_first: string;
  date_last: string;
  updated_at?: string;
  is_live_updated?: boolean;
  appeal_ids: string[];
  cited_ids: string[];
  appeals_count: number;
  evidence: ClusterEvidence;
  tribunal?: ProblemTribunal;
  status: IncidentStatus;
  resolution_eta?: string;
  public_status_message?: string;
  operator_note: string;
  updated_by?: string;
  photo_urls?: string[];
  verified_ok_count?: number;
  reopened_count?: number;
  generation_mode: string;
  hallucination_check_passed: boolean;
  pii_redacted_in_cluster: number;
}

export interface PulsePoint {
  date: string;
  total_appeals: number;
  z_score: number;
  is_anomaly: boolean;
  top_incident_id: string | null;
  top_incident_title: string | null;
  top_department: string | null;
}

export interface AnalysisSummary {
  total_appeals: number;
  total_incidents: number;
  systemic_incidents: number;
  largest_incident_size: number;
  grouped_appeals_count: number;
  singleton_appeals_count: number;
  pii_total_redacted: number;
  pii_by_type: Record<string, number>;
  recovered_locations_count: number;
  processing_seconds: number;
  manual_estimate_minutes: number;
  time_saved_percent: number;
  llm_mode_used: string;
  embedding_model_used: string;
}

export interface BuildingStat {
  building: string;
  appeals_count: number;
  incidents_count: number;
  critical_count: number;
  top_incident_id: string | null;
  top_incident_title: string | null;
}

export interface DepartmentStat {
  department: string;
  appeals_count: number;
  incidents_count: number;
  sla_hours: number;
}

export interface AnalysisResult {
  dataset_name: string;
  created_at: string;
  csv_meta: {
    encoding?: string;
    delimiter?: string;
    original_columns?: string[];
    mapped_columns?: Record<string, string | null>;
    rows_loaded?: number;
  };
  summary: AnalysisSummary;
  departments: Department[];
  building_stats: BuildingStat[];
  department_stats: DepartmentStat[];
  incidents: IncidentCard[];
  singletons: AppealRecord[];
  appeals: AppealRecord[];
  pulse: PulsePoint[];
}

export interface AnalystChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export type AdminId = '111' | '222';
export type AdminChatRoom = 'general' | 'dm';

export interface AdminAccount {
  admin_id: AdminId;
  name: AdminId;
  label: string;
}

export interface AdminChatMessage {
  id: string;
  room: AdminChatRoom;
  sender: AdminId;
  text: string;
  source: string;
  incident_id?: string | null;
  created_at: string;
}

export interface ReporterEntry {
  tg_id?: number | null;
  username?: string;
  name?: string;
  appeal_id: string;
  channel: string;
  message?: string;
  created_at: string;
}

export interface CommunityChatMessage {
  id: string;
  author_name: string;
  text: string;
  incident_id?: string | null;
  pii_redacted?: number;
  created_at: string;
}

export interface OfficialMemoResponse {
  memo_number: string;
  date: string;
  addressee: string;
  from_unit: string;
  subject: string;
  body: string;
  incident_id: string;
  department: string;
  sla_hours: number;
  appeals_count: number;
  cited_ids: string[];
  provider_used: string;
}

export interface AnalystChatResponse {
  answer: string;
  cited_incident_ids: string[];
  provider_used: string;
  latency_ms: number;
}

export interface CreatedAppealItem {
  appeal_id: string;
  text_masked: string;
  department: string;
  pii_count: number;
  incident_id: string | null;
  incident_title: string | null;
  appeals_count: number;
  status: IncidentStatus;
  resolution_eta: string;
  status_notice: string;
  causal_link_ru: string;
  created_new_incident: boolean;
}

export interface BotSupportResponse {
  intent: 'chat' | 'incident_report' | 'clarify' | 'attach_photo';
  reply: string;
  cited_incident_ids: string[];
  created_appeal_id: string | null;
  matched_incident: IncidentCard | null;
  created_items?: CreatedAppealItem[];
  target_incident_id?: string | null;
  status_notice?: string;
  pii_redacted_count: number;
  provider_used: string;
  latency_ms: number;
}

export interface StressTestResult {
  name: string;
  passed: boolean;
  score: number;
  details: string;
}

export interface EvaluationReport {
  dataset_name: string;
  total_samples: number;
  classification_accuracy: number;
  classification_macro_f1: number;
  clustering_ari: number;
  clustering_v_measure: number;
  pairwise_precision: number;
  pairwise_recall: number;
  pairwise_f1: number;
  false_merge_rate: number;
  processing_seconds: number;
  manual_estimate_minutes: number;
  speedup_factor: number;
  stress_tests: StressTestResult[];
  embedding_model: string;
  threshold: number;
}

export type LLMProvider = 'cloud_api' | 'strata_local' | 'embedded_local' | 'extractive_fallback';

export interface LLMSettingsPublic {
  profile: 'lite' | 'full';
  provider: LLMProvider;
  cloud_api_base_url: string;
  cloud_api_key: string;
  cloud_api_key_set: boolean;
  cloud_api_model: string;
  strata_api_base_url: string;
  strata_api_key: string;
  strata_api_key_set: boolean;
  strata_api_model: string;
  embedded_gguf_path: string;
  embedding_model: string;
  pii_ner_model: string;
  cluster_threshold: number;
  time_window_days: number;
  auto_fallback: boolean;
}
