export type FlagStatus = "normal" | "high" | "low" | "borderline" | "abnormal" | "unscored";
export type RowDecision = "approved" | "needs_review" | "rejected";
export type SourceKind = "full_report" | "trend_restatement";

export interface HealthInfo {
  status: string;
  provider: string;
  model: string;
  registry_version: string;
  reports_count: number;
  observations_count: number;
}

export interface RegistryAssay {
  code: string;
  display_name: string;
  category: string;
  canonical_unit: string;
  value_kind: string;
  anti_collision_group: string | null;
  supported_units: string[];
}

export interface FixtureItem {
  filename: string;
  size_bytes: number;
  description: string;
  is_failure_fixture: boolean;
}

export interface VerificationIssue {
  code: string;
  severity: "warning" | "blocking";
  message: string;
  candidates: string[];
}

export interface StagedObservation {
  row_id: string;
  observation_date: string;
  source_kind: SourceKind;
  raw_test_name: string;
  canonical_code: string | null;
  display_name: string | null;
  category: string | null;
  raw_value: string;
  numeric_value: number | null;
  value_comparator: string | null;
  raw_unit: string;
  canonical_value: number | null;
  canonical_unit: string;
  unit_converted: boolean;
  raw_ref_interval: string | null;
  canonical_ref_low: number | null;
  canonical_ref_high: number | null;
  flag_status: FlagStatus;
  flag_reason: string;
  source_page: number;
  evidence_snippet: string;
  evidence_verified: boolean;
  confidence: number;
  issues: VerificationIssue[];
  decision: RowDecision;
}

export interface StagedImportResponse {
  stage_id: string;
  filename: string;
  lab_name: string;
  package_name: string;
  collection_date: string;
  status: "pending_review" | "committed";
  provider: string;
  model: string;
  redaction: {
    total_redactions: number;
    fields_redacted: Record<string, number>;
  };
  total_rows: number;
  auto_approved_count: number;
  needs_review_count: number;
  rows: StagedObservation[];
}

export interface RowOverride {
  row_id: string;
  decision: RowDecision;
  canonical_code?: string | null;
  raw_unit?: string | null;
  raw_ref_interval?: string | null;
}

export interface CommitSummary {
  stage_id: string;
  reports_upserted: string[];
  observations_inserted: number;
  observations_upgraded: number;
  observations_preserved_from_overwrite: number;
  observations_duplicates_skipped?: number;
  observations_skipped: number;
}

export interface LongitudinalPoint {
  report_id: string;
  collection_date: string;
  lab_name: string;
  package_name: string;
  source_kind: SourceKind;
  raw_value: string;
  canonical_value: number | null;
  raw_unit: string;
  canonical_unit: string;
  unit_converted: boolean;
  raw_ref_interval: string | null;
  canonical_ref_low: number | null;
  canonical_ref_high: number | null;
  flag_status: FlagStatus;
  flag_reason: string;
  evidence_snippet: string;
  source_page: number;
}

export interface AssaySeries {
  canonical_code: string;
  display_name: string;
  category: string;
  canonical_unit: string;
  value_kind: "numeric" | "qualitative";
  anti_collision_group: string | null;
  points: LongitudinalPoint[];
  latest_flag: FlagStatus;
  persistent_out_of_range: boolean;
  out_of_range_count: number;
  measured_count: number;
  not_measured_in_latest: boolean;
  has_interval_drift: boolean;
}

export interface IntervalDriftEvent {
  canonical_code: string;
  display_name: string;
  earlier_date: string;
  earlier_interval: string;
  later_date: string;
  later_interval: string;
  retroactive_flip_prevented: boolean;
  example_detail: string;
}

export interface LongitudinalSnapshot {
  report_dates: string[];
  reports: Array<{
    report_id: string;
    collection_date: string;
    lab_name: string;
    package_name: string;
    source_kind: SourceKind;
    filename: string;
  }>;
  series: AssaySeries[];
  persistent_flags: Array<{
    canonical_code: string;
    display_name: string;
    category: string;
    out_of_range_count: number;
    measured_count: number;
    latest_date: string;
    latest_value: string;
    latest_unit: string;
    latest_interval: string;
    latest_flag: FlagStatus;
  }>;
  interval_drift_events: IntervalDriftEvent[];
  assay_splits_preserved: Array<{
    group: string;
    separate_series: string[];
    reason: string;
  }>;
  not_measured_in_latest: Array<{
    canonical_code: string;
    display_name: string;
    category: string;
    last_measured_date: string;
    last_value: string;
    last_unit: string;
    latest_report_date: string;
  }>;
  unscored_observations: Array<{
    canonical_code: string;
    display_name: string;
    collection_date: string;
    raw_value: string;
    raw_unit: string;
    reason: string;
  }>;
}

export interface Citation {
  report_date: string;
  canonical_code: string;
  display_name: string;
  quoted_value: string;
  verified: boolean;
}

export interface GroundedAnswer {
  answer: string;
  doctor_questions: string[];
  citations: Citation[];
  refused: boolean;
  abstained: boolean;
  verification_passed: boolean;
  verification_warnings: string[];
  provider: string;
  model: string;
  latency_ms: number;
}

export interface TelemetrySummary {
  total_events: number;
  avg_latency_ms: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_pii_redactions: number;
  failed_ingests: number;
  review_flags_count?: number;
  citation_warnings_count?: number;
  verification_warnings_count: number;
  recent_events: Array<{
    event_id: string;
    timestamp: string;
    event_type: string;
    status: string;
    provider: string;
    model: string;
    latency_ms: number;
    prompt_tokens: number;
    completion_tokens: number;
    pii_redactions: number;
    warnings_count: number;
    detail: Record<string, unknown>;
  }>;
}
